"""API integration tests for the simulation endpoints + seeded world run."""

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
    # backend.db / backend.seed import fresh here so they bind the tmp DB path.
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
    body = res.json()
    assert body["status"] == "running"
    poll = client.get(f"/api/simulations/{body['id']}")
    assert poll.status_code == 200
    return poll.json()


def test_shards_list_includes_seeded_world(client):
    res = client.get("/api/shards")
    assert res.status_code == 200
    shards = res.json()["shards"]
    assert len(shards) == 2
    by_key = {s["key"]: s for s in shards}
    ember = by_key["emberfall"]
    assert ember["resources"] == 8
    assert ember["faucets"] == 4
    assert ember["sinks"] == 3
    assert ember["events"] > 0
    tide = by_key["tidewall"]
    assert tide["resources"] == 4
    assert tide["events"] > 0


def test_simulation_on_seeded_world_returns_snapshot(client):
    # Emberfall over [0, 600): faucets 42/s → 25200 created; sinks 11.5/s → 6900
    # destroyed; seed events are tick-driven (no timestamps) so all are skipped.
    snap = _run_and_poll(client, shard="emberfall", start=0, end=600, bucket_size=60)
    assert snap["status"] == "done"
    result = snap["result"]
    assert result["conservation"] is True
    assert result["faucet_total"] == pytest.approx(25200.0)
    assert result["sink_total"] == pytest.approx(6900.0)
    assert result["net_total"] == pytest.approx(18300.0)
    assert result["inflation_index"] == pytest.approx(18300.0 / 25200.0)
    assert result["sink_to_faucet_ratio"] == pytest.approx(6900.0 / 25200.0)
    assert result["duration"] == pytest.approx(600.0)
    assert result["events_applied"] == 0
    assert result["events_skipped"] > 0  # seed events carry no timestamps
    assert result["dead"] == ["coal", "copper_ore"]  # faucet-only, no sink
    rows = {r["resource"]: r for r in result["resources"]}
    assert rows["iron_ore"]["status"] == "growing"
    assert rows["copper_ore"]["status"] == "dead"
    assert rows["coal"]["status"] == "dead"
    assert rows["bread"]["status"] == "shrinking"  # sink-only: stock drains
    assert rows["iron_ingot"]["status"] == "idle"  # model flow never touches it


def test_simulation_snapshot_is_listed(client):
    snap = _run_and_poll(client, shard="emberfall", start=0, end=120, name="quick check")
    assert snap["name"] == "quick check"
    listing = client.get("/api/simulations?shard=emberfall")
    assert listing.status_code == 200
    sims = listing.json()["simulations"]
    assert len(sims) == 1
    assert sims[0]["id"] == snap["id"]
    assert sims[0]["status"] == "done"
    assert "result" not in sims[0]  # list omits the bulky payload


def test_simulation_defaults_name_and_bucket(client):
    snap = _run_and_poll(client, shard="emberfall", start=0, end=60)
    assert snap["bucket_size"] == 60.0
    assert snap["name"].startswith("emberfall")


def test_unknown_shard_is_structured_404(client):
    res = client.post("/api/simulations", json={"shard": "nowhere", "start": 0, "end": 60})
    assert res.status_code == 404
    assert "nowhere" in res.json()["detail"]


def test_malformed_simulation_input_is_422(client):
    assert client.post("/api/simulations", json={"start": 0, "end": 60}).status_code == 422
    assert client.post("/api/simulations", json={"shard": "emberfall", "start": 60, "end": 60}).status_code == 422
    assert client.post("/api/simulations", json={"shard": "emberfall", "start": 0, "end": 60, "bucket_size": 0}).status_code == 422
    assert client.post("/api/simulations", json=["emberfall"]).status_code == 422


def test_unknown_snapshot_is_404(client):
    res = client.get("/api/simulations/999")
    assert res.status_code == 404
    assert "detail" in res.json()


def test_empty_shard_simulation_reports_no_data(client):
    # A shard with no faucets/sinks/events still yields a done snapshot with
    # explicit no-data ratios, never a crash.
    from backend.db import db

    with db() as con:
        shard_id = con.execute(
            "INSERT INTO shards (key, name) VALUES ('voidreach', 'Void Reach')"
        ).lastrowid
        con.execute(
            "INSERT INTO resources (shard_id, key, name) VALUES (?, ?, ?)",
            (shard_id, "nullstone", "Nullstone"),
        )
    snap = _run_and_poll(client, shard="voidreach", start=0, end=60)
    result = snap["result"]
    assert result["inflation_index"] is None
    assert result["sink_to_faucet_ratio"] is None
    assert result["conservation"] is True
    assert [r["resource"] for r in result["resources"]] == ["nullstone"]
    assert result["resources"][0]["status"] == "idle"