"""API integration tests for counterfactual runs + baseline diffs.

Covers: a perturbed run against a stored baseline (known signed deltas),
recipe-yield perturbation through ingested events, null-ratio diffs, and
structured errors for bad multipliers and invalid baseline references.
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
    body = res.json()
    poll = client.get(f"/api/simulations/{body['id']}")
    assert poll.status_code == 200
    snap = poll.json()
    assert snap["status"] == "done", snap.get("error")
    return snap


def test_baseline_run_then_perturbed_faucet_run(client):
    # Emberfall over [0, 600): iron_mine faucet 12/s → 7200 created for iron_ore.
    baseline = _run_and_poll(client, shard="emberfall", start=0, end=600, name="baseline")
    # iron_mine at 0.8×: 9.6/s → 5760; every other faucet unchanged.
    cf = _run_and_poll(
        client,
        shard="emberfall",
        start=0,
        end=600,
        name="iron −20%",
        perturbations={"faucets": {"iron_mine": 0.8}},
        baseline=baseline["id"],
    )
    assert cf["perturbations"] == {"faucets": {"iron_mine": 0.8}}
    assert cf["baseline_id"] == baseline["id"]
    result = cf["result"]
    diff = result["diff"]
    assert result["conservation"] is True
    assert diff["metrics"]["faucet_total"]["delta"] == pytest.approx(-1440.0)  # −2.4/s × 600
    assert diff["metrics"]["net_total"]["delta"] == pytest.approx(-1440.0)
    assert diff["metrics"]["sink_total"]["delta"] == pytest.approx(0.0)
    assert diff["metrics"]["inflation_index"]["delta"] is not None
    rows = {row["resource"]: row for row in diff["resources"]}
    assert rows["iron_ore"]["delta"]["inflow"] == pytest.approx(-1440.0)
    assert rows["iron_ore"]["delta"]["net"] == pytest.approx(-1440.0)
    assert rows["copper_ore"]["delta"]["net"] == pytest.approx(0.0)
    assert diff["dead"]["gained"] == [] and diff["dead"]["lost"] == []


def test_recipe_yield_perturbation_on_ingested_events(client):
    """−20% smelt_iron yield on a tiny foundry shard: exact downstream deltas."""
    from backend.db import db

    with db() as con:
        shard_id = con.execute(
            "INSERT INTO shards (key, name) VALUES ('foundry', 'Foundry Shard')"
        ).lastrowid
        for key, name in [("iron_ore", "Iron Ore"), ("iron_ingot", "Iron Ingot")]:
            con.execute(
                "INSERT INTO resources (shard_id, key, name) VALUES (?, ?, ?)",
                (shard_id, key, name),
            )
    # One recipe run attributed to smelt_iron: consumes 2 ore, yields 1 ingot.
    ingested = client.post("/api/events", json={
        "shard": "foundry",
        "events": [
            {"timestamp": 0, "actor": "smelt_iron", "resource": "iron_ore", "delta": -2},
            {"timestamp": 0, "actor": "smelt_iron", "resource": "iron_ingot", "delta": 1},
        ],
    })
    assert ingested.status_code == 200, ingested.text

    baseline = _run_and_poll(client, shard="foundry", start=0, end=100, bucket_size=100)
    base_rows = {r["resource"]: r for r in baseline["result"]["resources"]}
    assert base_rows["iron_ore"]["net"] == pytest.approx(-2.0)
    assert base_rows["iron_ingot"]["net"] == pytest.approx(1.0)

    cf = _run_and_poll(
        client,
        shard="foundry",
        start=0,
        end=100,
        bucket_size=100,
        perturbations={"recipes": {"smelt_iron": 0.8}},
        baseline=baseline["id"],
    )
    diff = cf["result"]["diff"]
    rows = {row["resource"]: row for row in diff["resources"]}
    assert rows["iron_ore"]["delta"]["net"] == pytest.approx(0.4)    # −2 → −1.6
    assert rows["iron_ingot"]["delta"]["net"] == pytest.approx(-0.2)  # +1 → +0.8
    # Both sides scale proportionally, so the inflation index is unchanged:
    # baseline net −1 / inflow 1 = −1.0; counterfactual −0.8 / 0.8 = −1.0.
    assert diff["metrics"]["inflation_index"]["baseline"] == pytest.approx(-1.0)
    assert diff["metrics"]["inflation_index"]["delta"] == pytest.approx(0.0)


def test_plain_run_has_no_diff_or_baseline(client):
    snap = _run_and_poll(client, shard="emberfall", start=0, end=60)
    assert snap["baseline_id"] is None
    assert "perturbations" not in snap
    assert "diff" not in snap["result"]


def test_invalid_perturbations_are_422(client):
    assert client.post(
        "/api/simulations",
        json={"shard": "emberfall", "start": 0, "end": 60, "perturbations": {"faucets": {"iron_mine": 0}}},
    ).status_code == 422
    assert client.post(
        "/api/simulations",
        json={"shard": "emberfall", "start": 0, "end": 60, "perturbations": {"faucets": {"iron_mine": -1}}},
    ).status_code == 422
    assert client.post(
        "/api/simulations",
        json={"shard": "emberfall", "start": 0, "end": 60, "perturbations": {}},
    ).status_code == 422  # nothing to perturb
    assert client.post(
        "/api/simulations",
        json={"shard": "emberfall", "start": 0, "end": 60, "perturbations": "nope"},
    ).status_code == 422


def test_invalid_baseline_references_are_structured(client):
    assert client.post(
        "/api/simulations",
        json={"shard": "emberfall", "start": 0, "end": 60, "perturbations": {"faucets": {"iron_mine": 0.8}},
              "baseline": 999},
    ).status_code == 404
    assert client.post(
        "/api/simulations",
        json={"shard": "emberfall", "start": 0, "end": 60, "perturbations": {"faucets": {"iron_mine": 0.8}},
              "baseline": "abc"},
    ).status_code == 422

    # Baseline from a different shard → 422.
    from backend.db import db

    with db() as con:
        other = con.execute("INSERT INTO shards (key, name) VALUES ('elsewhere', 'Elsewhere')").lastrowid
        con.execute("INSERT INTO resources (shard_id, key, name) VALUES (?, 'nullstone', 'Nullstone')", (other,))
    foreign = _run_and_poll(client, shard="elsewhere", start=0, end=60)
    res = client.post(
        "/api/simulations",
        json={"shard": "emberfall", "start": 0, "end": 60,
              "perturbations": {"faucets": {"iron_mine": 0.8}}, "baseline": foreign["id"]},
    )
    assert res.status_code == 422
    assert "different shard" in res.json()["detail"]


def test_baseline_must_be_complete(client):
    from backend.db import db

    with db() as con:
        pending = con.execute(
            "INSERT INTO snapshots (shard_id, name, status, start, end, bucket_size) "
            "VALUES ((SELECT id FROM shards WHERE key = 'emberfall'), 'stuck', 'running', 0, 60, 60)"
        ).lastrowid
    res = client.post(
        "/api/simulations",
        json={"shard": "emberfall", "start": 0, "end": 60,
              "perturbations": {"faucets": {"iron_mine": 0.8}}, "baseline": pending},
    )
    assert res.status_code == 422
    assert "not complete" in res.json()["detail"]


def test_dashboard_exposes_model_lists_for_perturbation_editors(client):
    res = client.get("/api/shards/emberfall/dashboard")
    assert res.status_code == 200
    body = res.json()
    faucet_keys = {f["key"] for f in body["faucets"]}
    assert faucet_keys == {"iron_mine", "copper_pit", "coal_seam", "wheat_field"}
    assert {s["key"] for s in body["sinks"]} == {"ore_weathering", "wheat_spoilage", "bread_consumption"}
    assert {r["key"] for r in body["recipes"]} == {"smelt_iron", "smelt_copper", "forge_steel", "bake_bread"}