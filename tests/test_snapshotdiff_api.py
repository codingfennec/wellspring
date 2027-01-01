"""API integration tests for snapshot diffing + the chronological changelog.

Known-value assertions come from the seeded Emberfall world: faucets total
42/s and sinks 11.5/s, so a [0, 600) run creates 25200 and a [0, 300) run
creates 12600 — the diff deltas are exact. Covers identical diffs, empty
(no-data) shard diffs, ordering, and every structured error path.
"""

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("WELLSPRING_DB_DIR", str(tmp_path / "data"))
    import importlib

    import backend.paths as paths_mod

    importlib.reload(paths_mod)
    importlib.reload(__import__("backend.db", fromlist=["db"]))
    app_mod = importlib.reload(__import__("backend.main", fromlist=["create_app"]))
    from backend.db import db
    from backend.seed import seed_demo_world

    with TestClient(app_mod.create_app()) as c:
        with db() as con:
            seed_demo_world(con)
        # Write endpoints are editor-gated, so the client logs in first.
        from backend.auth import DEMO_PASSWORD

        login = c.post("/api/auth/login", json={"username": "worldsmith", "password": DEMO_PASSWORD})
        assert login.status_code == 200
        yield c


def _run_and_poll(client, **payload):
    res = client.post("/api/simulations", json=payload)
    assert res.status_code == 202, res.text
    poll = client.get(f"/api/simulations/{res.json()['id']}")
    assert poll.status_code == 200
    return poll.json()


def _diff(client, from_id: int, to_id: int):
    res = client.get(f"/api/snapshots/diff?from={from_id}&to={to_id}")
    assert res.status_code == 200, res.text
    return res.json()


# --- pairwise diff -------------------------------------------------------------


def test_pairwise_diff_reports_known_deltas(client):
    long = _run_and_poll(client, shard="emberfall", start=0, end=600, name="long")
    short = _run_and_poll(client, shard="emberfall", start=0, end=300, name="short")
    body = _diff(client, long["id"], short["id"])
    diff = body["diff"]
    assert diff["identical"] is False
    metrics = {e["key"]: e for e in diff["entries"] if e["kind"] == "metric"}
    # 42/s * 300s = 12600 created over the shorter range; delta = after - before.
    assert metrics["faucet_total"]["delta"] == pytest.approx(-12600.0)
    assert metrics["sink_total"]["delta"] == pytest.approx(-3450.0)
    assert metrics["net_total"]["delta"] == pytest.approx(-9150.0)
    assert diff["summary"]["metrics_changed"] == 3
    # Inflation index and sink→faucet ratio scale identically with the range:
    # unchanged metrics emit no entries (and neither does per-resource velocity).
    assert "inflation_index" not in metrics
    assert "sink_to_faucet_ratio" not in metrics
    assert all(e["field"] != "velocity" for e in diff["entries"])


def test_pairwise_diff_has_known_per_resource_deltas(client):
    long = _run_and_poll(client, shard="emberfall", start=0, end=600)
    short = _run_and_poll(client, shard="emberfall", start=0, end=300)
    diff = _diff(client, long["id"], short["id"])["diff"]
    fields = {(e["key"], e["field"]): e["delta"] for e in diff["entries"] if e["kind"] == "resource_field"}
    assert fields[("coal", "inflow")] == pytest.approx(-2700.0)   # 9/s * 300s less
    assert fields[("coal", "net")] == pytest.approx(-2700.0)      # coal has no sink
    assert fields[("bread", "net")] == pytest.approx(2400.0)      # sink-only: less drained
    assert fields[("iron_ore", "outflow")] == pytest.approx(-450.0)  # 1.5/s * 300s


def test_identical_runs_diff_to_no_entries(client):
    first = _run_and_poll(client, shard="emberfall", start=0, end=600, name="first")
    second = _run_and_poll(client, shard="emberfall", start=0, end=600, name="second")
    diff = _diff(client, first["id"], second["id"])["diff"]
    assert diff["identical"] is True
    assert diff["entries"] == []
    assert diff["summary"]["entries"] == 0
    # The response still carries both version summaries for the UI header.
    body = _diff(client, first["id"], second["id"])
    assert body["from"]["id"] == first["id"]
    assert body["to"]["id"] == second["id"]
    assert body["to"]["name"] == "second"


def test_diff_response_includes_version_summaries(client):
    first = _run_and_poll(client, shard="emberfall", start=0, end=600, name="alpha")
    second = _run_and_poll(client, shard="emberfall", start=0, end=120, name="beta")
    body = _diff(client, first["id"], second["id"])
    assert body["from"]["metrics"]["faucet_total"] == pytest.approx(25200.0)
    assert body["to"]["metrics"]["net_total"] == pytest.approx(3660.0)  # (42-11.5)*120
    assert body["to"]["dead_count"] == 2


# --- changelog -----------------------------------------------------------------


def test_changelog_is_chronological_with_per_version_diff(client):
    first = _run_and_poll(client, shard="emberfall", start=0, end=600, name="v1")
    second = _run_and_poll(client, shard="emberfall", start=0, end=300, name="v2")
    third = _run_and_poll(client, shard="emberfall", start=0, end=300, name="v3")
    res = client.get("/api/shards/emberfall/changelog")
    assert res.status_code == 200
    versions = res.json()["versions"]
    assert [v["id"] for v in versions] == [first["id"], second["id"], third["id"]]
    # First version has nothing to compare against; the rest carry the diff
    # against the *previous* version (v3 repeats v2's range → identical).
    assert versions[0]["changes"] is None
    assert versions[0]["note"].startswith("Initial version")
    assert versions[1]["changes"]["identical"] is False
    assert versions[1]["note"] == f"Compared against version #{first['id']}"
    assert versions[2]["changes"]["identical"] is True
    assert versions[2]["note"] == f"Identical to version #{second['id']}"
    assert versions[1]["metrics"]["faucet_total"] == pytest.approx(12600.0)


def test_changelog_unknown_shard_is_404(client):
    res = client.get("/api/shards/nowhere/changelog")
    assert res.status_code == 404
    assert "nowhere" in res.json()["detail"]


def test_changelog_skips_unfinished_and_failed_versions(client):
    from backend.db import db

    done = _run_and_poll(client, shard="emberfall", start=0, end=60)
    with db() as con:
        shard_id = con.execute("SELECT id FROM shards WHERE key = 'emberfall'").fetchone()["id"]
        con.execute(
            "INSERT INTO snapshots (shard_id, name, status, start, end, bucket_size, error) "
            "VALUES (?, 'boom', 'failed', 0, 60, 60, 'engine exploded')",
            (shard_id,),
        )
    versions = client.get("/api/shards/emberfall/changelog").json()["versions"]
    assert [v["id"] for v in versions] == [done["id"]]
    assert versions[0]["changes"] is None


# --- structured errors ---------------------------------------------------------


def test_diff_unknown_snapshot_is_404(client):
    snap = _run_and_poll(client, shard="emberfall", start=0, end=60)
    res = client.get(f"/api/snapshots/diff?from={snap['id']}&to=999")
    assert res.status_code == 404
    assert "999" in res.json()["detail"]


def test_diff_requires_both_params_and_integers(client):
    snap = _run_and_poll(client, shard="emberfall", start=0, end=60)
    assert client.get("/api/snapshots/diff").status_code == 422
    assert client.get(f"/api/snapshots/diff?from={snap['id']}").status_code == 422
    assert client.get(f"/api/snapshots/diff?from=abc&to={snap['id']}").status_code == 422


def test_diff_cross_shard_is_422(client):
    from backend.db import db

    ember = _run_and_poll(client, shard="emberfall", start=0, end=60)
    with db() as con:
        shard_id = con.execute(
            "INSERT INTO shards (key, name) VALUES ('voidreach', 'Void Reach')"
        ).lastrowid
        con.execute(
            "INSERT INTO resources (shard_id, key, name) VALUES (?, ?, ?)",
            (shard_id, "nullstone", "Nullstone"),
        )
    void = _run_and_poll(client, shard="voidreach", start=0, end=60)
    res = client.get(f"/api/snapshots/diff?from={ember['id']}&to={void['id']}")
    assert res.status_code == 422
    assert "different shards" in res.json()["detail"]


def test_diff_rejects_unfinished_versions(client):
    from backend.db import db

    done = _run_and_poll(client, shard="emberfall", start=0, end=60)
    with db() as con:
        shard_id = con.execute("SELECT id FROM shards WHERE key = 'emberfall'").fetchone()["id"]
        failed_id = con.execute(
            "INSERT INTO snapshots (shard_id, name, status, start, end, bucket_size, error) "
            "VALUES (?, 'boom', 'failed', 0, 60, 60, 'engine exploded')",
            (shard_id,),
        ).lastrowid
    res = client.get(f"/api/snapshots/diff?from={done['id']}&to={failed_id}")
    assert res.status_code == 422
    assert "not a completed version" in res.json()["detail"]


def test_empty_shard_versions_diff_gracefully(client):
    from backend.db import db

    # No-data world: identical no-data versions diff to zero entries, and the
    # null ratios never turn into invented numbers.
    with db() as con:
        shard_id = con.execute(
            "INSERT INTO shards (key, name) VALUES ('voidreach', 'Void Reach')"
        ).lastrowid
        con.execute(
            "INSERT INTO resources (shard_id, key, name) VALUES (?, ?, ?)",
            (shard_id, "nullstone", "Nullstone"),
        )
    first = _run_and_poll(client, shard="voidreach", start=0, end=60)
    second = _run_and_poll(client, shard="voidreach", start=0, end=60)
    diff = _diff(client, first["id"], second["id"])["diff"]
    assert diff["identical"] is True
    assert diff["entries"] == []
    assert first["result"]["inflation_index"] is None
    assert second["result"]["inflation_index"] is None