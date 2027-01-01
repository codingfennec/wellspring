"""Unit tests for the pure flow engine: time-weighted bucket accumulation."""

from backend.engine.flows import accumulate, conservation_check


BUCKET = 10.0


def test_full_bucket_gets_full_weight():
    # Flow covers exactly one whole bucket: volume = rate * bucket_size.
    result = accumulate([{"resource": "iron", "rate": 5.0, "start": 0.0, "end": 10.0}], BUCKET)
    buckets = result.buckets["iron"]
    assert len(buckets) == 1
    assert buckets[0].inflow == 50.0
    assert buckets[0].net == 50.0
    assert result.totals["iron"].net == 50.0


def test_partial_bucket_weighted_by_overlap():
    # Flow covers only the second half of one bucket: weight = 0.5.
    result = accumulate([{"resource": "iron", "rate": 4.0, "start": 5.0, "end": 10.0}], BUCKET)
    buckets = result.buckets["iron"]
    assert len(buckets) == 1
    assert buckets[0].inflow == 20.0  # 4 * 5s overlap


def test_flow_spanning_multiple_buckets_splits_correctly():
    # 12s flow at rate 2 over 10s buckets: 20 in bucket 0, 4 in bucket 1.
    result = accumulate([{"resource": "iron", "rate": 2.0, "start": 0.0, "end": 12.0}], BUCKET)
    buckets = result.buckets["iron"]
    assert [b.net for b in buckets] == [20.0, 4.0]
    assert result.totals["iron"].net == 24.0


def test_sink_is_negative_and_splits_inflow_outflow():
    result = accumulate([{"resource": "coal", "rate": -3.0, "start": 0.0, "end": 10.0}], BUCKET)
    bucket = result.buckets["coal"][0]
    assert bucket.inflow == 0.0
    assert bucket.outflow == 30.0
    assert bucket.net == -30.0
    assert result.totals["coal"].outflow == 30.0


def test_out_of_order_timestamps_are_normalized():
    # Same flows given in shuffled order (and with ISO strings) yield the
    # identical chronological bucket series.
    flows = [
        {"resource": "water", "rate": 2.0, "start": 20.0, "end": 30.0},
        {"resource": "water", "rate": 1.0, "start": 0.0, "end": 10.0},
        {"resource": "water", "rate": 0.5, "start": 10.0, "end": 20.0},
    ]
    shuffled = [
        {"resource": "water", "rate": 0.5, "start": "1970-01-01 00:00:10", "end": "1970-01-01 00:00:20"},
        {"resource": "water", "rate": 2.0, "start": "1970-01-01 00:00:20", "end": "1970-01-01 00:00:30"},
        {"resource": "water", "rate": 1.0, "start": "1970-01-01 00:00:00", "end": "1970-01-01 00:00:10"},
    ]
    a = accumulate(flows, BUCKET)
    b = accumulate(shuffled, BUCKET)
    assert a.buckets == b.buckets
    assert [bk.start for bk in a.buckets["water"]] == [0.0, 10.0, 20.0]
    assert [bk.net for bk in a.buckets["water"]] == [10.0, 5.0, 20.0]


def test_zero_volume_resource_still_reported():
    # Cancelling flows: inflow == outflow, net zero, resource still present.
    result = accumulate(
        [
            {"resource": "steam", "rate": 4.0, "start": 0.0, "end": 10.0},
            {"resource": "steam", "rate": -4.0, "start": 0.0, "end": 10.0},
        ],
        BUCKET,
    )
    totals = result.totals["steam"]
    assert totals.inflow == 40.0
    assert totals.outflow == 40.0
    assert totals.net == 0.0
    assert conservation_check(result)


def test_declared_resource_without_flows_appears_with_zeros():
    result = accumulate([], BUCKET, resources=["iron", "coal"])
    assert set(result.buckets) == {"coal", "iron"}
    for name in ("iron", "coal"):
        assert result.buckets[name] == []  # no time span -> no buckets
        assert result.totals[name].net == 0.0


def test_deterministic_for_fixed_input_set():
    flows = [
        {"resource": "iron", "rate": 3.0, "start": 0.0, "end": 25.0},
        {"resource": "iron", "rate": -1.0, "start": 5.0, "end": 15.0},
        {"resource": "coal", "rate": 2.0, "start": 12.0, "end": 22.0},
    ]
    a = accumulate(flows, BUCKET)
    b = accumulate(list(reversed(flows)), BUCKET)
    assert a == b
    # Totals: iron net = 3*25 - 1*10 = 65; coal = 2*10 = 20.
    assert a.totals["iron"].net == 65.0
    assert a.totals["coal"].net == 20.0
    assert conservation_check(a)


def test_bucket_boundaries_align_to_grid():
    # A flow at [12, 18) lands in the [10, 20) bucket only.
    result = accumulate([{"resource": "iron", "rate": 1.0, "start": 12.0, "end": 18.0}], BUCKET)
    buckets = result.buckets["iron"]
    assert len(buckets) == 1
    assert (buckets[0].start, buckets[0].end) == (10.0, 20.0)
    assert buckets[0].net == 6.0


def test_invalid_inputs_raise_clear_errors():
    import pytest

    with pytest.raises(ValueError):
        accumulate([{"resource": "iron", "rate": 1.0, "start": 10.0, "end": 5.0}], BUCKET)
    with pytest.raises(ValueError):
        accumulate([], 0)
    with pytest.raises(ValueError):
        accumulate([{"resource": "", "rate": 1.0, "start": 0.0, "end": 1.0}], BUCKET)