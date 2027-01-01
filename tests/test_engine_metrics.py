"""Unit tests for the pure balance-metrics module.

Every metric is checked against hand-computed expected values on a fixture
world with known flows, plus edge cases (empty world, zero-volume resources,
sink-only resources, determinism, validation).
"""

import pytest

from backend.engine.flows import accumulate
from backend.engine.metrics import (
    STATUS_DEAD,
    STATUS_GROWING,
    STATUS_IDLE,
    STATUS_SHRINKING,
    STATUS_STABLE,
    balance_metrics,
)

BUCKET = 10.0
SPAN = 30.0  # every fixture flow covers [0, 30)


def _fixture():
    """Three resources with known totals + one declared-but-unused resource.

    iron_ore: faucet 4/s, sink 2/s   -> inflow 120, outflow 60,  net 60
    wheat:     faucet 6/s, sink 6/s  -> inflow 180, outflow 180, net 0
    ash:       faucet 3/s, no sink   -> inflow 90,  outflow 0,   net 90 (dead)
    dust:      declared, no flows    -> all zeros (idle)
    """
    flows = [
        {"resource": "iron_ore", "rate": 4.0, "start": 0.0, "end": SPAN},
        {"resource": "iron_ore", "rate": -2.0, "start": 0.0, "end": SPAN},
        {"resource": "wheat", "rate": 6.0, "start": 0.0, "end": SPAN},
        {"resource": "wheat", "rate": -6.0, "start": 0.0, "end": SPAN},
        {"resource": "ash", "rate": 3.0, "start": 0.0, "end": SPAN},
    ]
    acc = accumulate(flows, BUCKET, resources=["iron_ore", "wheat", "ash", "dust"])
    return balance_metrics(acc)


def test_fixture_world_known_values():
    m = _fixture()
    # faucet_total = (4+6+3)*30 = 390; sink_total = (2+6)*30 = 240; net = 150.
    assert m.faucet_total == 390.0
    assert m.sink_total == 240.0
    assert m.net_total == 150.0
    # sink/faucet = 240/390 = 8/13; inflation = 150/390 = 5/13.
    assert m.sink_to_faucet_ratio == pytest.approx(8 / 13)
    assert m.inflation_index == pytest.approx(5 / 13)
    assert m.duration == 30.0
    # Dead-resource detection: only "ash" is created without a sink.
    assert m.dead == ("ash",)


def test_fixture_world_per_resource_rows():
    m = _fixture()
    rows = {r.resource: r for r in m.resources}
    assert set(rows) == {"ash", "dust", "iron_ore", "wheat"}

    iron = rows["iron_ore"]
    assert (iron.inflow, iron.outflow, iron.net) == (120.0, 60.0, 60.0)
    assert iron.velocity == pytest.approx(2.0)  # net 60 over a 30s span
    assert iron.status == STATUS_GROWING

    wheat = rows["wheat"]
    assert (wheat.inflow, wheat.outflow, wheat.net) == (180.0, 180.0, 0.0)
    assert wheat.velocity == 0.0
    assert wheat.status == STATUS_STABLE

    ash = rows["ash"]
    assert (ash.inflow, ash.outflow, ash.net) == (90.0, 0.0, 90.0)
    assert ash.velocity == pytest.approx(3.0)
    assert ash.status == STATUS_DEAD

    dust = rows["dust"]
    assert (dust.inflow, dust.outflow, dust.net) == (0.0, 0.0, 0.0)
    assert dust.velocity == 0.0
    assert dust.status == STATUS_IDLE


def test_balanced_world_has_ratio_one_and_zero_inflation():
    acc = accumulate(
        [
            {"resource": "wheat", "rate": 6.0, "start": 0.0, "end": SPAN},
            {"resource": "wheat", "rate": -6.0, "start": 0.0, "end": SPAN},
            {"resource": "bread", "rate": 3.0, "start": 0.0, "end": SPAN},
            {"resource": "bread", "rate": -3.0, "start": 0.0, "end": SPAN},
        ],
        BUCKET,
    )
    m = balance_metrics(acc)
    assert m.sink_to_faucet_ratio == 1.0
    assert m.inflation_index == 0.0
    assert m.net_total == 0.0
    assert m.dead == ()
    assert all(r.status == STATUS_STABLE for r in m.resources)


def test_deflation_world_has_ratio_above_one_and_negative_inflation():
    acc = accumulate(
        [
            {"resource": "gold", "rate": 2.0, "start": 0.0, "end": SPAN},
            {"resource": "gold", "rate": -5.0, "start": 0.0, "end": SPAN},
        ],
        BUCKET,
    )
    m = balance_metrics(acc)
    # inflow 60, outflow 150: ratio 2.5, inflation -90/60 = -1.5.
    assert m.sink_to_faucet_ratio == pytest.approx(2.5)
    assert m.inflation_index == pytest.approx(-1.5)
    gold = m.resources[0]
    assert gold.status == STATUS_SHRINKING
    assert gold.velocity == pytest.approx(-3.0)


def test_empty_world_is_explicit_no_data():
    m = balance_metrics(accumulate([], BUCKET))
    assert m.faucet_total == 0.0
    assert m.sink_total == 0.0
    assert m.net_total == 0.0
    assert m.inflation_index is None  # no creation baseline
    assert m.sink_to_faucet_ratio is None
    assert m.duration is None
    assert m.resources == ()
    assert m.dead == ()


def test_zero_volume_declared_resource_is_idle_not_dead():
    acc = accumulate([], BUCKET, resources=["ghost", "phantom"])
    m = balance_metrics(acc)
    # Declared but never created/destroyed: idle, and NOT flagged dead.
    assert {r.resource for r in m.resources} == {"ghost", "phantom"}
    assert all(r.status == STATUS_IDLE for r in m.resources)
    assert m.dead == ()
    assert m.inflation_index is None
    assert m.duration is None


def test_sink_only_resource_is_shrinking_not_dead():
    # Consumed without being created: draining, not a dead resource.
    acc = accumulate([{"resource": "ice", "rate": -4.0, "start": 0.0, "end": SPAN}], BUCKET)
    m = balance_metrics(acc)
    ice = m.resources[0]
    assert ice.status == STATUS_SHRINKING
    assert m.dead == ()
    assert m.inflation_index is None  # no creation baseline
    assert m.sink_to_faucet_ratio is None


def test_velocity_uses_observed_span_not_per_resource_span():
    acc = accumulate(
        [
            {"resource": "iron", "rate": 4.0, "start": 0.0, "end": 60.0},   # net 240
            {"resource": "coal", "rate": 2.0, "start": 10.0, "end": 40.0},  # net 60
        ],
        BUCKET,
    )
    m = balance_metrics(acc)
    assert m.duration == 60.0
    rows = {r.resource: r for r in m.resources}
    assert rows["iron"].velocity == pytest.approx(4.0)  # 240 / 60
    assert rows["coal"].velocity == pytest.approx(1.0)  # 60 / 60, not / 30


def test_deterministic_under_shuffled_input():
    flows = [
        {"resource": "iron", "rate": 3.0, "start": 0.0, "end": 25.0},
        {"resource": "iron", "rate": -1.0, "start": 5.0, "end": 15.0},
        {"resource": "coal", "rate": 2.0, "start": 12.0, "end": 22.0},
    ]
    a = balance_metrics(accumulate(flows, BUCKET))
    b = balance_metrics(accumulate(list(reversed(flows)), BUCKET))
    assert a == b
    assert [r.resource for r in a.resources] == ["coal", "iron"]  # sorted


def test_values_are_rounded_to_nine_digits():
    # 1/3 must not leak float noise: faucet 3, sink 1 over the same span.
    acc = accumulate(
        [
            {"resource": "ore", "rate": 3.0, "start": 0.0, "end": SPAN},
            {"resource": "ore", "rate": -1.0, "start": 0.0, "end": SPAN},
        ],
        BUCKET,
    )
    m = balance_metrics(acc)
    assert m.sink_to_faucet_ratio == round(1 / 3, 9)
    assert m.inflation_index == round(2 / 3, 9)


def test_invalid_inputs_raise_clear_errors():
    with pytest.raises(ValueError):
        balance_metrics("not an accumulation")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        balance_metrics(accumulate([], BUCKET), epsilon=-1)