"""Unit tests for the simulation runner (backend/engine/simulate.py)."""

import pytest

from backend.engine.simulate import run_simulation


def test_known_values_with_model_flows_and_events():
    # Faucet a +4/s and sink a -2/s over [0,30), bucket 10 → 3 buckets.
    # Event a +5 at t=10 (bucket 1); event b -3 at t=20 (bucket 2).
    result = run_simulation(
        resources=["a", "b", "dust"],
        faucets=[{"resource": "a", "rate": 4.0}],
        sinks=[{"resource": "a", "rate": 2.0}],
        events=[
            {"resource": "a", "delta": 5.0, "timestamp": "1970-01-01T00:00:10Z"},
            {"resource": "b", "delta": -3.0, "timestamp": 20},
        ],
        start=0,
        end=30,
        bucket_size=10,
    )
    totals = result.accumulation.totals
    assert totals["a"].inflow == pytest.approx(125.0)  # 4*30 + 5
    assert totals["a"].outflow == pytest.approx(60.0)  # 2*30
    assert totals["a"].net == pytest.approx(65.0)
    assert totals["b"].outflow == pytest.approx(3.0)
    assert totals["b"].net == pytest.approx(-3.0)
    assert totals["dust"].net == 0.0  # declared, zero-volume
    assert result.metrics.faucet_total == pytest.approx(125.0)
    assert result.metrics.sink_total == pytest.approx(63.0)
    assert result.metrics.net_total == pytest.approx(62.0)
    assert result.metrics.inflation_index == pytest.approx(62.0 / 125.0)
    assert result.conservation is True
    assert result.events_applied == 2
    assert result.events_skipped == 0
    assert [r.resource for r in result.metrics.resources] == ["a", "b", "dust"]


def test_events_outside_range_and_without_timestamp_are_skipped():
    result = run_simulation(
        resources=[],
        faucets=[{"resource": "a", "rate": 1.0}],
        sinks=[],
        events=[
            {"resource": "a", "delta": 10.0, "timestamp": -5},        # before start
            {"resource": "a", "delta": 10.0, "timestamp": 100},       # at/after end
            {"resource": "a", "delta": 10.0, "timestamp": ""},        # seed row, no ts
            {"resource": "a", "delta": 10.0},                         # missing ts
            {"resource": "a", "delta": 10.0, "timestamp": "not-a-date"},
        ],
        start=0,
        end=10,
        bucket_size=10,
    )
    assert result.events_applied == 0
    assert result.events_skipped == 5
    assert result.accumulation.totals["a"].net == pytest.approx(10.0)  # faucet only


def test_empty_shard_reports_no_data_not_crash():
    result = run_simulation(resources=[], faucets=[], sinks=[], events=[], start=0, end=60, bucket_size=60)
    assert result.accumulation.buckets == {}
    assert result.metrics.inflation_index is None
    assert result.metrics.sink_to_faucet_ratio is None
    assert result.metrics.duration is None
    assert result.conservation is True
    assert result.metrics.resources == ()


def test_conservation_holds_when_events_neutralize():
    # a: faucet 2/s in, event -60 out over 30s → net 0, stable.
    result = run_simulation(
        resources=["a"],
        faucets=[{"resource": "a", "rate": 2.0}],
        sinks=[],
        events=[{"resource": "a", "delta": -60.0, "timestamp": 15}],
        start=0,
        end=30,
        bucket_size=30,
    )
    row = result.metrics.resources[0]
    assert row.net == pytest.approx(0.0)
    assert row.status == "stable"
    assert result.conservation is True


def test_invalid_ranges_and_buckets_raise():
    with pytest.raises(ValueError, match="end must be after start"):
        run_simulation([], [], [], [], 10, 10, 10)
    with pytest.raises(ValueError, match="bucket_size"):
        run_simulation([], [], [], [], 0, 10, 0)
    with pytest.raises(ValueError, match="start"):
        run_simulation([], [], [], [], "x", 10, 10)


def test_malformed_faucet_raises():
    with pytest.raises(ValueError, match="faucet.rate"):
        run_simulation([], [{"resource": "a", "rate": "high"}], [], [], 0, 10, 10)


def test_deterministic_output_order():
    kwargs = dict(
        resources=["b", "a"],
        faucets=[{"resource": "b", "rate": 1.0}, {"resource": "a", "rate": 2.0}],
        sinks=[],
        events=[],
        start=0,
        end=20,
        bucket_size=20,
    )
    first = run_simulation(**kwargs)
    second = run_simulation(
        resources=list(reversed(kwargs["resources"])),
        faucets=list(reversed(kwargs["faucets"])),
        sinks=[],
        events=[],
        start=0,
        end=20,
        bucket_size=20,
    )
    assert list(first.accumulation.buckets) == list(second.accumulation.buckets) == ["a", "b"]
    assert first.metrics.resources == second.metrics.resources