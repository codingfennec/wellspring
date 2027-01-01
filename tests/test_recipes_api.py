"""API integration tests for POST /api/recipes/expand."""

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


LINEAR = [
    {"name": "bake_bread", "inputs": {"flour": 2}, "outputs": {"bread": 1}},
    {"name": "mill_flour", "inputs": {"wheat": 3}, "outputs": {"flour": 1}},
]


def test_expand_linear_chain(client):
    res = client.post("/api/recipes/expand", json={"recipes": LINEAR, "demand": {"bread": 4}})
    assert res.status_code == 200
    body = res.json()
    assert body["effective_demand"] == {"wheat": 24.0}
    assert {(e["source"], e["target"], e["recipe"]): e["throughput"] for e in body["edges"]} == {
        ("flour", "bread", "bake_bread"): 8.0,
        ("wheat", "flour", "mill_flour"): 24.0,
    }
    assert body["cycles"] == []


def test_expand_flags_cycle(client):
    cyclic = [
        {"name": "smelt", "inputs": {"iron": 1}, "outputs": {"steel": 1}},
        {"name": "forge", "inputs": {"steel": 1}, "outputs": {"iron": 1}},
    ]
    res = client.post("/api/recipes/expand", json={"recipes": cyclic, "demand": {"iron": 5}})
    assert res.status_code == 200
    assert res.json()["cycles"] == [["iron", "steel", "iron"]]


def test_expand_respects_depth_cap(client):
    chain = [{"name": f"step_{i}", "inputs": {f"res_{i - 1}": 1}, "outputs": {f"res_{i}": 1}} for i in range(1, 8)]
    res = client.post("/api/recipes/expand", json={"recipes": chain, "demand": {"res_7": 1}, "max_depth": 2})
    assert res.status_code == 200
    assert res.json()["truncated"] == [{"resource": "res_5", "depth": 2}]


def test_expand_rejects_bad_graph_with_422(client):
    res = client.post("/api/recipes/expand", json={"recipes": [{"name": "x"}], "demand": {"a": 1}})
    assert res.status_code == 422
    assert "produce" in res.json()["detail"]


def test_expand_rejects_non_dict_payload(client):
    res = client.post("/api/recipes/expand", json=[{"name": "x"}])
    assert res.status_code == 422


def test_expand_empty_demand_is_valid(client):
    res = client.post("/api/recipes/expand", json={"recipes": LINEAR, "demand": {}})
    assert res.status_code == 200
    body = res.json()
    assert body["effective_demand"] == {}
    assert body["edges"] == []