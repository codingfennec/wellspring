"""API integration tests for POST /api/metrics/balance."""

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("WELLSPRING_DB_DIR", str(tmp_path / "data"))
    import importlib

    import backend.paths as paths_mod

    importlib.reload(paths_mod)
    app_mod = importlib.reload(__import__("backend.main", fromlist=["create_app"]))
    with TestClient(app_mod.create_app()) as c:
        yield c


# Fixture world (same as the engine unit tests): iron_ore faucet 4/s + sink
# 2/s, wheat 6/s in and out, ash faucet-only (orphan), dust declared unused.
# Span 30s, bucket 10s.
FIXTURE_FLOWS = [
    {"resource": "iron_ore", "rate": 4.0, "start": 0.0, "end": 30.0},
    {"resource": "iron_ore", "rate": -2.0, "start": 0.0, "end": 30.0},
    {"resource": "wheat", "rate": 6.0, "start": 0.0, "end": 30.0},
    {"resource": "wheat", "rate": -6.0, "start": 0.0, "end": 30.0},
    {"resource": "ash", "rate": 3.0, "start": 0.0, "end": 30.0},
]
FIXTURE_RESOURCES = ["iron_ore", "wheat", "ash", "dust"]


def test_balance_fixture_world_known_values(client):
    res = client.post(
        "/api/metrics/balance",
        json={"flows": FIXTURE_FLOWS, "resources": FIXTURE_RESOURCES, "bucket_size": 10},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["faucet_total"] == 390.0
    assert body["sink_total"] == 240.0
    assert body["net_total"] == 150.0
    assert body["inflation_index"] == pytest.approx(5 / 13)
    assert body["sink_to_faucet_ratio"] == pytest.approx(8 / 13)
    assert body["duration"] == 30.0
    assert body["bucket_size"] == 10.0
    assert body["dead"] == ["ash"]
    rows = {r["resource"]: r for r in body["resources"]}
    assert set(rows) == {"ash", "dust", "iron_ore", "wheat"}
    assert rows["iron_ore"]["velocity"] == pytest.approx(2.0)
    assert rows["iron_ore"]["status"] == "growing"
    assert rows["ash"]["status"] == "dead"
    assert rows["dust"]["status"] == "idle"
    assert rows["wheat"]["status"] == "stable"


def test_balance_empty_world_reports_null_ratios(client):
    res = client.post("/api/metrics/balance", json={"flows": []})
    assert res.status_code == 200
    body = res.json()
    assert body["inflation_index"] is None
    assert body["sink_to_faucet_ratio"] is None
    assert body["duration"] is None
    assert body["dead"] == []
    assert body["resources"] == []


def test_balance_rejects_non_list_flows(client):
    res = client.post("/api/metrics/balance", json={"flows": "nope"})
    assert res.status_code == 422
    assert "flows" in res.json()["detail"]


def test_balance_rejects_non_dict_payload(client):
    res = client.post("/api/metrics/balance", json=[{"resource": "iron"}])
    assert res.status_code == 422


def test_balance_rejects_bad_bucket_size(client):
    res = client.post("/api/metrics/balance", json={"flows": FIXTURE_FLOWS, "bucket_size": 0})
    assert res.status_code == 422
    assert "bucket_size" in res.json()["detail"]


def test_balance_rejects_malformed_flow_with_422(client):
    bad = [{"resource": "iron", "rate": 1.0, "start": 10.0, "end": 5.0}]
    res = client.post("/api/metrics/balance", json={"flows": bad})
    assert res.status_code == 422
    assert "end" in res.json()["detail"]


def test_balance_rejects_non_list_resources(client):
    res = client.post("/api/metrics/balance", json={"flows": FIXTURE_FLOWS, "resources": "iron"})
    assert res.status_code == 422
    assert "resources" in res.json()["detail"]