"""API integration tests for the flow-graph endpoint on the seeded world."""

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
        yield c


def test_seeded_world_graph_renders_all_edges(client):
    res = client.get("/api/shards/emberfall/graph")
    assert res.status_code == 200
    graph = res.json()

    # 4 faucets + 8 resources + 4 recipes + 3 sinks nodes; 4 gather + 7 craft-in
    # + 4 craft-out + 3 consume edges.
    assert len(graph["nodes"]) == 19
    assert len(graph["edges"]) == 18

    edges = {e["id"]: e for e in graph["edges"]}

    # Gather throughput: each faucet fires every tick (10 ticks).
    assert edges["gather:faucet:iron_mine>resource:iron_ore"]["throughput"] == pytest.approx(120.0)
    assert edges["gather:faucet:copper_pit>resource:copper_ore"]["throughput"] == pytest.approx(60.0)
    assert edges["gather:faucet:coal_seam>resource:coal"]["throughput"] == pytest.approx(90.0)
    assert edges["gather:faucet:wheat_field>resource:wheat"]["throughput"] == pytest.approx(150.0)

    # Consume throughput: sinks fire every tick.
    assert edges["consume:resource:iron_ore>sink:ore_weathering"]["throughput"] == pytest.approx(15.0)
    assert edges["consume:resource:wheat>sink:wheat_spoilage"]["throughput"] == pytest.approx(20.0)
    assert edges["consume:resource:bread>sink:bread_consumption"]["throughput"] == pytest.approx(80.0)

    # Craft throughput: smelt_iron x3, smelt_copper x2, forge_steel x2, bake x3.
    assert edges["craft:resource:iron_ore>recipe:smelt_iron"]["throughput"] == pytest.approx(6.0)
    assert edges["craft:recipe:smelt_iron>resource:iron_ingot"]["throughput"] == pytest.approx(3.0)
    assert edges["craft:resource:copper_ore>recipe:smelt_copper"]["throughput"] == pytest.approx(4.0)
    assert edges["craft:resource:iron_ingot>recipe:forge_steel"]["throughput"] == pytest.approx(2.0)
    assert edges["craft:recipe:forge_steel>resource:steel_ingot"]["throughput"] == pytest.approx(2.0)
    assert edges["craft:resource:wheat>recipe:bake_bread"]["throughput"] == pytest.approx(9.0)
    assert edges["craft:recipe:bake_bread>resource:bread"]["throughput"] == pytest.approx(3.0)
    # Coal feeds three recipes: 3 + 2 + 4 = 9.
    coal_in = sum(e["throughput"] for e in graph["edges"]
                  if e["source"] == "resource:coal" and e["kind"] == "craft")
    assert coal_in == pytest.approx(9.0)

    # Totals: 40 faucet + 30 sink + 27 recipe events; faucets 42/s * 10 ticks.
    totals = graph["totals"]
    assert totals["events"] == 97
    assert totals["faucet"] == pytest.approx(420.0)
    assert totals["sink"] == pytest.approx(115.0)
    assert totals["net"] == pytest.approx(305.0)
    assert graph["shard"]["name"] == "Emberfall Reach"


def test_unknown_shard_is_404(client):
    res = client.get("/api/shards/nowhere/graph")
    assert res.status_code == 404
    assert "nowhere" in res.json()["detail"]