"""Counterfactual engine unit tests: perturbation math and baseline diffs.

Known-value tests pin the exact downstream deltas of a −20% recipe yield and
a −20% faucet rate, plus diff sign conventions, null handling, and the
dead-resource gained/lost sets.
"""

import pytest

from backend.engine.counterfactual import (
    Perturbations,
    apply_perturbations,
    diff_results,
    parse_perturbations,
)
from backend.engine.simulate import run_simulation


# --- parse_perturbations ------------------------------------------------------


def test_parse_accepts_subsets_and_normalizes():
    pert = parse_perturbations({"faucets": {"iron_mine": 0.8}, "recipes": {"smelt_iron": 1.2}})
    assert pert.faucets == {"iron_mine": 0.8}
    assert pert.sinks == {}
    assert pert.recipes == {"smelt_iron": 1.2}
    assert pert.as_dict() == {"faucets": {"iron_mine": 0.8}, "recipes": {"smelt_iron": 1.2}}


def test_parse_rejects_bad_shapes_and_multipliers():
    with pytest.raises(ValueError):
        parse_perturbations("nope")
    with pytest.raises(ValueError):
        parse_perturbations({"faucets": {"iron_mine": 0}})          # not positive
    with pytest.raises(ValueError):
        parse_perturbations({"faucets": {"iron_mine": -0.2}})       # negative
    with pytest.raises(ValueError):
        parse_perturbations({"faucets": {"iron_mine": True}})       # bool
    with pytest.raises(ValueError):
        parse_perturbations({"faucets": {"iron_mine": "0.8"}})      # string
    with pytest.raises(ValueError):
        parse_perturbations({"sinks": []})                          # wrong shape


def test_empty_perturbations_flag():
    assert parse_perturbations({}).empty


# --- apply_perturbations ------------------------------------------------------


FAUCETS = [
    {"key": "iron_mine", "resource": "iron_ore", "rate": 12.0},
    {"key": "coal_seam", "resource": "coal", "rate": 9.0},
]
SINKS = [{"key": "wheat_spoilage", "resource": "wheat", "rate": 2.0}]


def test_apply_scales_matched_faucets_and_sinks_only():
    pert = parse_perturbations({"faucets": {"iron_mine": 0.8}, "sinks": {"wheat_spoilage": 1.5}})
    faucets, sinks, _ = apply_perturbations(FAUCETS, SINKS, [], pert)
    assert faucets[0] == {"key": "iron_mine", "resource": "iron_ore", "rate": 9.6}
    assert faucets[1]["rate"] == 9.0  # untouched
    assert sinks[0]["rate"] == 3.0
    # inputs never mutated
    assert FAUCETS[0]["rate"] == 12.0


def test_apply_scales_recipe_events_by_actor():
    events = [
        {"resource": "iron_ore", "delta": -2.0, "timestamp": "", "actor": "smelt_iron"},
        {"resource": "iron_ingot", "delta": 1.0, "timestamp": "", "actor": "smelt_iron"},
        {"resource": "iron_ore", "delta": 12.0, "timestamp": "", "actor": "iron_mine"},
    ]
    pert = parse_perturbations({"recipes": {"smelt_iron": 0.8}})
    _, _, scaled = apply_perturbations([], [], events, pert)
    assert scaled[0]["delta"] == -1.6
    assert scaled[1]["delta"] == 0.8
    assert scaled[2]["delta"] == 12.0  # non-recipe actor untouched
    assert events[0]["delta"] == -2.0  # inputs never mutated


def test_apply_unknown_keys_are_ignored():
    pert = parse_perturbations({"faucets": {"ghost_mine": 0.5}, "recipes": {"ghost_recipe": 0.5}})
    faucets, _, events = apply_perturbations(
        FAUCETS, SINKS, [{"resource": "x", "delta": 1.0, "actor": "ghost"}], pert)
    assert faucets == FAUCETS
    assert events[0]["delta"] == 1.0


# --- −20% recipe yield end to end ----------------------------------------------


def test_minus_20_percent_yield_produces_expected_downstream_deltas():
    """A recipe run at 0.8× shrinks its inputs and outputs proportionally.

    Baseline model over [0, 10): iron_mine faucet 10/s (iron_ore +100), one
    smelt_iron run (iron_ore −2, coal −1, iron_ingot +1) at t=0.
    At 0.8× the run becomes iron_ore −1.6, coal −0.8, iron_ingot +0.8, so
    iron_ore net rises 98 → 98.4 (+0.4), coal −1 → −0.8 (+0.2), iron_ingot
    +1 → +0.8 (−0.2), and created/destroyed totals shrink to 100.8 / 2.4.
    """
    resources = ["iron_ore", "coal", "iron_ingot"]
    faucets = [{"resource": "iron_ore", "rate": 10.0}]
    sinks = []
    events = [
        {"resource": "iron_ore", "delta": -2.0, "timestamp": 0, "actor": "smelt_iron"},
        {"resource": "coal", "delta": -1.0, "timestamp": 0, "actor": "smelt_iron"},
        {"resource": "iron_ingot", "delta": 1.0, "timestamp": 0, "actor": "smelt_iron"},
    ]
    baseline = run_simulation(resources, faucets, sinks, events, 0, 10, 10)

    pert = parse_perturbations({"recipes": {"smelt_iron": 0.8}})
    f2, s2, e2 = apply_perturbations(faucets, sinks, events, pert)
    counterfactual = run_simulation(resources, f2, s2, e2, 0, 10, 10)

    b_rows = {r.resource: r for r in baseline.metrics.resources}
    c_rows = {r.resource: r for r in counterfactual.metrics.resources}
    assert b_rows["iron_ore"].net == pytest.approx(98.0)
    assert c_rows["iron_ore"].net == pytest.approx(98.4)
    assert c_rows["iron_ore"].net - b_rows["iron_ore"].net == pytest.approx(0.4)
    assert c_rows["coal"].net == pytest.approx(-0.8)
    assert c_rows["iron_ingot"].net == pytest.approx(0.8)
    # Baseline: created 100 (faucet) + 1 (ingot) = 101, destroyed 2 + 1 = 3.
    # Counterfactual: created 100 + 0.8 = 100.8, destroyed 1.6 + 0.8 = 2.4.
    assert counterfactual.metrics.faucet_total == pytest.approx(100.8)
    assert counterfactual.metrics.sink_total == pytest.approx(2.4)
    assert counterfactual.metrics.net_total == pytest.approx(98.4)
    assert counterfactual.conservation is True


def test_minus_20_percent_faucet_rate_produces_expected_delta():
    pert = parse_perturbations({"faucets": {"iron_mine": 0.8}})
    faucets, _, events = apply_perturbations(
        [{"key": "iron_mine", "resource": "iron_ore", "rate": 12.0}], [], [], pert)
    result = run_simulation(["iron_ore"], faucets, [], events, 0, 600, 60)
    # 12/s → 9.6/s over 600s: 7200 → 5760 created.
    assert result.metrics.faucet_total == pytest.approx(5760.0)
    assert result.metrics.net_total == pytest.approx(5760.0)


# --- diff_results ---------------------------------------------------------------


def _payload(**overrides):
    base = {
        "faucet_total": 100.0,
        "sink_total": 40.0,
        "net_total": 60.0,
        "inflation_index": 0.6,
        "sink_to_faucet_ratio": 0.4,
        "conservation": True,
        "dead": ["coal"],
        "resources": [
            {"resource": "iron_ore", "inflow": 100.0, "outflow": 2.0, "net": 98.0,
             "velocity": 9.8, "status": "growing"},
            {"resource": "coal", "inflow": 9.0, "outflow": 0.0, "net": 9.0,
             "velocity": 0.9, "status": "dead"},
        ],
    }
    base.update(overrides)
    return base


def test_diff_signs_and_metric_triples():
    baseline = _payload()
    counterfactual = _payload(faucet_total=80.0, sink_total=40.0, net_total=40.0,
                              inflation_index=0.5, sink_to_faucet_ratio=0.5)
    diff = diff_results(baseline, counterfactual)
    assert diff["metrics"]["faucet_total"] == {"baseline": 100.0, "counterfactual": 80.0, "delta": -20.0}
    assert diff["metrics"]["net_total"]["delta"] == -20.0
    assert diff["metrics"]["sink_total"]["delta"] == 0.0
    assert diff["conservation"] is True


def test_diff_null_ratios_stay_null():
    baseline = _payload(inflation_index=None, sink_to_faucet_ratio=None)
    counterfactual = _payload(inflation_index=None, sink_to_faucet_ratio=None, faucet_total=0.0)
    diff = diff_results(baseline, counterfactual)
    assert diff["metrics"]["inflation_index"]["delta"] is None
    assert diff["metrics"]["sink_to_faucet_ratio"]["delta"] is None


def test_diff_resource_rows_union_sorted_with_status_change():
    baseline = _payload()
    counterfactual = _payload(
        resources=[
            {"resource": "iron_ore", "inflow": 100.0, "outflow": 2.0, "net": 98.0,
             "velocity": 9.8, "status": "growing"},
            {"resource": "coal", "inflow": 0.0, "outflow": 1.0, "net": -1.0,
             "velocity": -0.1, "status": "shrinking"},
            {"resource": "new_thing", "inflow": 5.0, "outflow": 0.0, "net": 5.0,
             "velocity": 0.5, "status": "dead"},
        ],
        dead=["coal", "new_thing"],
    )
    diff = diff_results(baseline, counterfactual)
    names = [row["resource"] for row in diff["resources"]]
    assert names == ["coal", "iron_ore", "new_thing"]  # union, sorted
    coal = next(r for r in diff["resources"] if r["resource"] == "coal")
    assert coal["delta"]["net"] == pytest.approx(-10.0)
    assert coal["status_changed"] is True
    assert coal["delta"]["inflow"] == pytest.approx(-9.0)
    new = next(r for r in diff["resources"] if r["resource"] == "new_thing")
    assert new["baseline"] is None
    assert new["delta"] is None
    assert diff["dead"]["gained"] == ["new_thing"]
    assert diff["dead"]["lost"] == []


def test_diff_is_deterministic():
    a = diff_results(_payload(), _payload(net_total=61.0))
    b = diff_results(_payload(), _payload(net_total=61.0))
    assert a == b


def test_perturbations_dataclass_roundtrip():
    pert = Perturbations(faucets={"f": 1.0}, sinks={}, recipes={"r": 2.0})
    assert pert.as_dict() == {"faucets": {"f": 1.0}, "recipes": {"r": 2.0}}
    assert parse_perturbations(pert.as_dict()) == pert