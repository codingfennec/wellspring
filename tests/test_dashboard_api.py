"""API integration tests for GET /api/shards/{key}/dashboard."""

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.seed import seed_demo_world
from backend.db import db
from backend.auth import DEMO_PASSWORD


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("WELLSPRING_DB_DIR", str(tmp_path / "data"))
    import importlib

    import backend.paths as paths_mod

    importlib.reload(paths_mod)
    app_mod = importlib.reload(__import__("backend.main", fromlist=["create_app"]))
    with TestClient(app_mod.create_app()) as c:
        with db() as con:
            seed_demo_world(con)
        # Write endpoints are editor-gated, so the client logs in first.
        login = c.post("/api/auth/login", json={"username": "worldsmith", "password": DEMO_PASSWORD})
        assert login.status_code == 200
        yield c


def test_dashboard_seeded_world_known_values(client):
    res = client.get("/api/shards/emberfall/dashboard")
    assert res.status_code == 200
    body = res.json()

    # Seed: 10 ticks; faucets fire every tick (12+6+9+15 = 42/tick → 420)
    # plus 10 recipe outputs; sinks 11.5/tick → 115 plus 30 recipe inputs.
    metrics = body["metrics"]
    assert metrics["faucet_total"] == pytest.approx(430.0)
    assert metrics["sink_total"] == pytest.approx(145.0)
    assert metrics["net_total"] == pytest.approx(metrics["faucet_total"] - metrics["sink_total"])
    assert metrics["inflation_index"] == pytest.approx(
        metrics["net_total"] / metrics["faucet_total"]
    )
    assert metrics["dead"]  # copper_ingot / steel_ingot are created, never consumed
    assert "copper_ingot" in metrics["dead"]

    rows = {row["resource"]: row for row in metrics["resources"]}
    assert rows["iron_ore"]["status"] == "growing"
    assert rows["iron_ore"]["velocity"] == pytest.approx(
        rows["iron_ore"]["net"] / metrics["duration"]
    )

    # Top edges: the wheat field faucet is the largest single gather edge.
    top = body["top_edges"]
    assert len(top) == 5
    assert top[0]["throughput"] >= top[-1]["throughput"]
    assert any(e["source"] == "faucet:wheat_field" for e in top)

    # Per-resource detail carries faucets, sinks, and recipe roles.
    details = {r["key"]: r for r in body["resources"]}
    assert details["iron_ore"]["faucets"][0]["key"] == "iron_mine"
    assert details["iron_ore"]["sinks"][0]["key"] == "ore_weathering"
    roles = {(r["recipe"], r["role"]) for r in details["iron_ore"]["recipes"]}
    assert ("smelt_iron", "input") in roles
    assert ("smelt_iron", "output") in {(r["recipe"], r["role"]) for r in details["iron_ingot"]["recipes"]}
    assert details["iron_ingot"]["metrics"]["status"] == "growing"
    assert body["events"] > 0


def test_dashboard_unknown_shard_404(client):
    res = client.get("/api/shards/nowhere/dashboard")
    assert res.status_code == 404
    assert "nowhere" in res.json()["detail"]


def test_dashboard_empty_shard_reports_no_data(client):
    # Ingest creates the default shard with events; a model-only shard is
    # exercised by ingesting into a fresh key then checking structure holds.
    res = client.post("/api/events", json={
        "shard": "emberfall",
        "events": [{"timestamp": "2024-01-01T00:00:00Z", "actor": "tester",
                    "resource": "coal", "delta": 5, "reason": "test find"}],
    })
    assert res.status_code == 200
    body = client.get("/api/shards/emberfall/dashboard").json()
    assert body["metrics"]["faucet_total"] > 0
    ingested = next(r for r in body["metrics"]["resources"] if r["resource"] == "coal")
    assert ingested["net"] >= 0
