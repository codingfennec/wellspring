"""Unit tests for the pure flow-graph builder (known expected values)."""

import pytest

from backend.engine.flowgraph import build_flow_graph

SHARD = {"key": "test", "name": "Test World", "description": ""}

RESOURCES = [
    {"key": "wheat", "name": "Wheat", "category": "raw", "unit": "kg"},
    {"key": "bread", "name": "Bread", "category": "food", "unit": "unit"},
]
FAUCETS = [{"key": "field", "name": "Wheat Field", "resource": "wheat"}]
SINKS = [{"key": "eat", "name": "Eating", "resource": "bread"}]
RECIPES = [
    {
        "key": "bake_bread",
        "name": "Bake Bread",
        "inputs": [{"resource": "wheat", "quantity": 3.0}],
        "outputs": [{"resource": "bread", "quantity": 1.0}],
    }
]


def _edge(graph, edge_id):
    return next(e for e in graph["edges"] if e["id"] == edge_id)


def test_known_throughput_per_edge():
    events = [
        {"kind": "faucet", "resource": "wheat", "delta": 15.0},
        {"kind": "faucet", "resource": "wheat", "delta": 15.0},
        {"kind": "sink", "resource": "bread", "delta": -8.0},
        {"kind": "recipe", "resource": "wheat", "delta": -3.0},
        {"kind": "recipe", "resource": "bread", "delta": 1.0},
    ]
    graph = build_flow_graph(SHARD, RESOURCES, FAUCETS, SINKS, RECIPES, events)
    assert _edge(graph, "gather:faucet:field>resource:wheat")["throughput"] == 30.0
    assert _edge(graph, "gather:faucet:field>resource:wheat")["events"] == 2
    assert _edge(graph, "craft:resource:wheat>recipe:bake_bread")["throughput"] == 3.0
    assert _edge(graph, "craft:recipe:bake_bread>resource:bread")["throughput"] == 1.0
    assert _edge(graph, "consume:resource:bread>sink:eat")["throughput"] == 8.0
    assert graph["totals"] == {"events": 5, "faucet": 30.0, "sink": 8.0, "net": 22.0}


def test_no_events_means_zero_throughput_and_empty_totals():
    graph = build_flow_graph(SHARD, RESOURCES, FAUCETS, SINKS, RECIPES, [])
    assert graph["totals"]["events"] == 0
    assert all(edge["throughput"] == 0 and edge["events"] == 0 for edge in graph["edges"])
    # Model edges still exist: the UI renders the explicit empty state.
    assert len(graph["edges"]) == 4
    assert len(graph["nodes"]) == 5


def test_actor_disambiguates_shared_resource():
    # iron_ingot is both smelt_iron's output and forge_steel's input; the
    # actor field keeps the two craft edges separate.
    resources = [
        {"key": "iron_ingot", "name": "Iron Ingot", "category": "refined", "unit": "unit"},
    ]
    recipes = [
        {"key": "smelt", "name": "Smelt", "inputs": [], "outputs": [{"resource": "iron_ingot", "quantity": 1.0}]},
        {"key": "forge", "name": "Forge", "inputs": [{"resource": "iron_ingot", "quantity": 1.0}], "outputs": []},
    ]
    events = [
        {"kind": "recipe", "resource": "iron_ingot", "delta": 1.0, "actor": "smelt"},
        {"kind": "recipe", "resource": "iron_ingot", "delta": -1.0, "actor": "forge"},
    ]
    graph = build_flow_graph({"key": "t", "name": "T"}, resources, [], [], recipes, events)
    edges = {e["id"]: e for e in graph["edges"]}
    assert edges["craft:recipe:smelt>resource:iron_ingot"]["throughput"] == 1.0
    assert edges["craft:resource:iron_ingot>recipe:forge"]["throughput"] == 1.0
    assert edges["craft:recipe:smelt>resource:iron_ingot"]["events"] == 1


def test_node_layers_and_ids():
    graph = build_flow_graph(SHARD, RESOURCES, FAUCETS, SINKS, RECIPES, [])
    layers = {node["id"]: node["layer"] for node in graph["nodes"]}
    assert layers["faucet:field"] == 0
    assert layers["resource:wheat"] == 1
    assert layers["recipe:bake_bread"] == 2
    assert layers["sink:eat"] == 3
    # Nodes are grouped by layer; resources within a layer follow category order.
    assert [n["layer"] for n in graph["nodes"]] == sorted(n["layer"] for n in graph["nodes"])


def test_unknown_resource_reference_raises():
    bad_faucets = [{"key": "ghost", "name": "Ghost Well", "resource": "ghost_wheat"}]
    with pytest.raises(ValueError, match="unknown resource 'ghost_wheat'"):
        build_flow_graph(SHARD, RESOURCES, bad_faucets, SINKS, RECIPES, [])
    bad_recipe = [{
        "key": "bad",
        "name": "Bad",
        "inputs": [{"resource": "nothing", "quantity": 1.0}],
        "outputs": [{"resource": "bread", "quantity": 1.0}],
    }]
    with pytest.raises(ValueError, match="unknown resource 'nothing'"):
        build_flow_graph(SHARD, RESOURCES, FAUCETS, SINKS, bad_recipe, [])


def test_output_is_deterministic():
    events = [{"kind": "faucet", "resource": "wheat", "delta": 15.0}]
    a = build_flow_graph(SHARD, RESOURCES, FAUCETS, SINKS, RECIPES, events)
    b = build_flow_graph(SHARD, RESOURCES, FAUCETS, SINKS, RECIPES, events)
    assert a == b