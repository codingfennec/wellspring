"""Unit tests for the cross-shard comparison engine (pure)."""

import pytest

from backend.engine.compare import compare_shards


def _side(key, name, *, faucet_total, sink_total, net_total, inflation, ratio,
          resources, dead=()):
    return {
        "shard": {"key": key, "name": name},
        "metrics": {
            "faucet_total": faucet_total,
            "sink_total": sink_total,
            "net_total": net_total,
            "inflation_index": inflation,
            "sink_to_faucet_ratio": ratio,
            "dead": list(dead),
            "resources": resources,
        },
        "resources": [{"key": r["resource"], "name": r["resource"].title(),
                       "category": "raw", "unit": "kg"} for r in resources],
    }


def _row(resource, inflow, outflow, status="growing", velocity=1.0):
    return {"resource": resource, "inflow": inflow, "outflow": outflow,
            "net": round(inflow - outflow, 9), "velocity": velocity, "status": status}


LEFT = _side("emberfall", "Emberfall Reach",
             faucet_total=100.0, sink_total=25.0, net_total=75.0,
             inflation=0.75, ratio=0.25,
             resources=[_row("iron", 100.0, 25.0)], dead=["copper"])
RIGHT = _side("tidewall", "Tidewall Haven",
              faucet_total=200.0, sink_total=100.0, net_total=100.0,
              inflation=0.5, ratio=0.5,
              resources=[_row("iron", 200.0, 100.0), _row("salt", 50.0, 0.0, status="dead")],
              dead=["salt", "zinc"])


def test_metric_deltas_are_right_minus_left():
    out = compare_shards(LEFT, RIGHT)
    m = out["metrics"]
    assert m["faucet_total"] == {"left": 100.0, "right": 200.0, "delta": 100.0}
    assert m["sink_total"] == {"left": 25.0, "right": 100.0, "delta": 75.0}
    assert m["net_total"] == {"left": 75.0, "right": 100.0, "delta": 25.0}
    assert m["inflation_index"]["delta"] == pytest.approx(-0.25)
    assert m["sink_to_faucet_ratio"]["delta"] == pytest.approx(0.25)


def test_mismatched_resource_sets_are_union_with_markers():
    out = compare_shards(LEFT, RIGHT)
    rows = {r["key"]: r for r in out["resources"]}
    assert set(rows) == {"iron", "salt"}  # union of both ecologies
    assert rows["iron"]["only_in"] is None
    assert rows["iron"]["delta"] == pytest.approx(25.0)  # net 100 − 75
    assert rows["salt"]["left"] is None  # absent on the left side
    assert rows["salt"]["right"]["status"] == "dead"
    assert rows["salt"]["delta"] is None  # no left net → no delta
    assert out["mismatch"] == {"only_left": [], "only_right": ["salt"], "shared": 1}


def test_dead_sets_report_gained_and_lost():
    out = compare_shards(LEFT, RIGHT)
    dead = out["dead"]
    assert dead["left"] == ["copper"]
    assert dead["right"] == ["salt", "zinc"]
    assert dead["gained"] == ["salt", "zinc"]
    assert dead["lost"] == ["copper"]


def test_no_data_ratios_diff_to_null_never_invented():
    empty = _side("ghost", "Ghost Shard", faucet_total=0.0, sink_total=0.0,
                  net_total=0.0, inflation=None, ratio=None, resources=[])
    out = compare_shards(empty, RIGHT)
    assert out["metrics"]["inflation_index"]["left"] is None
    assert out["metrics"]["inflation_index"]["delta"] is None
    assert out["metrics"]["faucet_total"]["delta"] == pytest.approx(200.0)


def test_identical_shards_yield_zero_deltas():
    out = compare_shards(LEFT, LEFT)
    for field, triple in out["metrics"].items():
        assert triple["delta"] == pytest.approx(0.0)
    assert all(r["delta"] == pytest.approx(0.0) for r in out["resources"])
    assert out["mismatch"]["shared"] == 1
    assert out["dead"]["gained"] == [] and out["dead"]["lost"] == []


def test_resource_rows_are_sorted_by_key():
    out = compare_shards(RIGHT, LEFT)
    keys = [r["key"] for r in out["resources"]]
    assert keys == sorted(keys)
    # Direction flips: right − left becomes left − right.
    assert next(r for r in out["resources"] if r["key"] == "iron")["delta"] == pytest.approx(-25.0)


@pytest.mark.parametrize("broken", [
    {},
    {"shard": {}, "metrics": {}, "resources": []},
    {"shard": {"key": "x"}, "resources": []},
    {"shard": {"key": "x"}, "metrics": {}, "resources": "nope"},
])
def test_malformed_sides_raise_clear_errors(broken):
    with pytest.raises(ValueError):
        compare_shards(broken, RIGHT)
    with pytest.raises(ValueError):
        compare_shards(LEFT, broken)


def test_output_is_deterministic():
    assert compare_shards(LEFT, RIGHT) == compare_shards(LEFT, RIGHT)