"""Unit tests for the pure recipe engine: expansion, cycles, depth cap.

All expected values are hand-computed from the recipe definitions below.
"""

import pytest

from backend.engine.recipes import Recipe, expand


# --- fixtures ---------------------------------------------------------------

def recipe(name, inputs, outputs):
    return Recipe(name=name, inputs=inputs, outputs=outputs)


LINEAR = [
    recipe("bake_bread", {"flour": 2}, {"bread": 1}),
    recipe("mill_flour", {"wheat": 3}, {"flour": 1}),
]

BRANCHING = [
    recipe("feast", {"bread": 2, "cheese": 1}, {"feast": 1}),
    recipe("bake_bread", {"wheat": 2}, {"bread": 1}),
    recipe("mature_cheese", {"milk": 2}, {"cheese": 1}),
]

SPLIT_PRODUCERS = [
    recipe("mine_iron", {"iron_ore": 2}, {"iron": 1}),
    recipe("refine_steel", {"scrap": 3}, {"iron": 1}),
]

CYCLIC = [
    recipe("smelt", {"iron": 1}, {"steel": 1}),
    recipe("forge", {"steel": 1}, {"iron": 1}),
]


# --- linear chains ----------------------------------------------------------

def test_linear_chain_expands_to_raw_demand():
    # Demand 4 bread: bake_bread scale 4 consumes 2 flour each -> 8 flour;
    # mill_flour scale 8 consumes 3 wheat each -> 24 wheat.
    result = expand(LINEAR, {"bread": 4})
    assert result.effective_demand == {"wheat": 24.0}
    assert [(e.source, e.target, e.recipe, e.throughput) for e in result.edges] == [
        ("flour", "bread", "bake_bread", 8.0),
        ("wheat", "flour", "mill_flour", 24.0),
    ]
    assert result.cycles == []
    assert result.truncated == []


def test_linear_chain_demand_on_intermediate_stops_at_leaf():
    # Demand 6 flour directly: mill_flour scale 6 -> 18 wheat, no bread edge.
    result = expand(LINEAR, {"flour": 6})
    assert result.effective_demand == {"wheat": 18.0}
    assert [(e.source, e.target, e.throughput) for e in result.edges] == [("wheat", "flour", 18.0)]


def test_output_quantity_scales_throughput():
    # ingot: 4 ore -> 2 ingot. Demand 5 ingot -> scale 2.5 -> 10 ore, edge 10.
    result = expand([recipe("ingot", {"ore": 4}, {"ingot": 2})], {"ingot": 5})
    assert result.effective_demand == {"ore": 10.0}
    assert result.edges[0].throughput == 10.0


# --- branching recipes ------------------------------------------------------

def test_branching_recipe_scales_both_inputs():
    # Demand 1 feast: scale 1 -> 2 bread + 1 cheese; then wheat 4, milk 2.
    result = expand(BRANCHING, {"feast": 1})
    assert result.effective_demand == {"milk": 2.0, "wheat": 4.0}
    throughput = {(e.source, e.target): e.throughput for e in result.edges}
    assert throughput == {
        ("bread", "feast"): 2.0,
        ("cheese", "feast"): 1.0,
        ("wheat", "bread"): 4.0,
        ("milk", "cheese"): 2.0,
    }


def test_multiple_producers_of_same_resource_both_expand():
    # Demand 2 iron: mine_iron scale 2 -> 4 iron_ore; refine_steel scale 2 -> 6 scrap.
    result = expand(SPLIT_PRODUCERS, {"iron": 2})
    assert result.effective_demand == {"iron_ore": 4.0, "scrap": 6.0}
    throughput = {(e.source, e.target): e.throughput for e in result.edges}
    assert throughput == {("iron_ore", "iron"): 4.0, ("scrap", "iron"): 6.0}


# --- cycles -----------------------------------------------------------------

def test_cyclic_recipe_is_flagged_and_terminates():
    # iron -> steel -> iron loops; both edges exist once, then the branch stops.
    result = expand(CYCLIC, {"iron": 5})
    assert result.cycles == [["iron", "steel", "iron"]]
    assert result.truncated == []
    # No leaf demand: every resource is part of the loop.
    assert result.effective_demand == {}
    throughput = {(e.source, e.target): e.throughput for e in result.edges}
    assert throughput == {("iron", "steel"): 5.0, ("steel", "iron"): 5.0}


def test_self_loop_recipe_flags_cycle():
    # A recipe that consumes and produces the same resource loops on itself.
    result = expand([Recipe("eternal", {"iron": 1}, {"iron": 1})], {"iron": 3})
    assert result.cycles == [["iron", "iron"]]
    assert result.effective_demand == {}


def test_cycle_detected_from_any_entry_point():
    # Starting at steel: steel -> iron -> steel loops; both resources are
    # intermediates, so no raw demand remains.
    result = expand(CYCLIC, {"steel": 5})
    assert result.effective_demand == {}
    assert result.cycles == [["steel", "iron", "steel"]]


# --- depth cap --------------------------------------------------------------

def test_depth_cap_truncates_long_chain():
    # Chain: d10 <- d9 <- ... <- d1 <- d0 (each recipe consumes the next).
    chain = [Recipe(f"step_{i}", {f"res_{i - 1}": 1}, {f"res_{i}": 1}) for i in range(1, 11)]
    result = expand(chain, {"res_10": 1}, max_depth=3)
    # Depth 0: res_10. Depth 1: res_9. Depth 2: res_8. Depth 3 == cap -> truncate.
    assert result.truncated == [{"resource": "res_7", "depth": 3}]
    assert result.cycles == []
    assert result.effective_demand == {}


def test_depth_cap_counts_every_truncated_branch():
    chain = [Recipe(f"step_{i}", {f"res_{i - 1}": 1}, {f"res_{i}": 1}) for i in range(1, 6)]
    result = expand(chain, {"res_5": 1}, max_depth=2)
    assert [t["resource"] for t in result.truncated] == ["res_3"]
    assert result.effective_demand == {}


# --- validation & edge cases -------------------------------------------------

def test_empty_demand_yields_empty_expansion():
    result = expand(LINEAR, {})
    assert result.effective_demand == {}
    assert result.edges == []


def test_zero_demand_is_skipped():
    result = expand(LINEAR, {"bread": 0})
    assert result.effective_demand == {}


def test_duplicate_recipe_names_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        expand([recipe("a", {"x": 1}, {"y": 1}), recipe("a", {"y": 1}, {"z": 1})], {"z": 1})


def test_non_positive_quantities_rejected():
    with pytest.raises(ValueError, match="positive"):
        expand([recipe("a", {"x": -1}, {"y": 1})], {"y": 1})
    with pytest.raises(ValueError, match="positive"):
        expand([recipe("a", {"x": 1}, {"y": 0})], {"y": 1})


def test_negative_demand_rejected():
    with pytest.raises(ValueError, match="positive"):
        expand(LINEAR, {"bread": -2})


def test_missing_recipe_name_rejected():
    with pytest.raises(ValueError, match="name"):
        expand([{"inputs": {"x": 1}, "outputs": {"y": 1}}], {"y": 1})


def test_recipe_without_outputs_rejected():
    with pytest.raises(ValueError, match="produce"):
        expand([recipe("a", {"x": 1}, {})], {"y": 1})


def test_bad_max_depth_rejected():
    with pytest.raises(ValueError, match="max_depth"):
        expand(LINEAR, {"bread": 1}, max_depth=0)


def test_edges_are_sorted_deterministically():
    result = expand(BRANCHING, {"feast": 1})
    keys = [(e.source, e.target, e.recipe) for e in result.edges]
    assert keys == sorted(keys)


def test_fractional_demand_rounds_cleanly():
    # Demand 0.5 bread -> 1 flour -> 3 wheat; no float noise.
    result = expand(LINEAR, {"bread": 0.5})
    assert result.effective_demand == {"wheat": 3.0}