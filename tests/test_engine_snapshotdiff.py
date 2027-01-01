"""Snapshot diff engine unit tests: known deltas, ordering, identical + empty diffs.

Payloads mirror the shape the simulation worker stores (metric totals,
per-resource rows, dead set, conservation verdict). Tests pin exact deltas,
entry ordering, null-safe ratio handling, and the identical/empty cases the
change log must never render as changes.
"""

import pytest

from backend.engine.snapshotdiff import diff_snapshots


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
            {"resource": "coal", "inflow": 100.0, "outflow": 0.0, "net": 100.0, "velocity": 1.0, "status": "dead"},
            {"resource": "iron_ore", "inflow": 50.0, "outflow": 40.0, "net": 10.0, "velocity": 0.1, "status": "growing"},
        ],
    }
    base.update(overrides)
    return base


# --- identical and empty diffs -------------------------------------------------


def test_identical_payloads_produce_no_entries():
    diff = diff_snapshots(_payload(), _payload())
    assert diff["identical"] is True
    assert diff["entries"] == []
    assert diff["summary"]["entries"] == 0
    assert all(count == 0 for count in diff["summary"].values())


def test_empty_payloads_diff_as_identical_no_data():
    # Two no-data payloads (no resources, null ratios) are identical, never a crash.
    empty = {"faucet_total": 0.0, "sink_total": 0.0, "net_total": 0.0,
             "inflation_index": None, "sink_to_faucet_ratio": None,
             "conservation": True, "dead": [], "resources": []}
    diff = diff_snapshots(empty, empty)
    assert diff["identical"] is True
    assert diff["entries"] == []


def test_missing_keys_treated_as_empty():
    diff = diff_snapshots({}, _payload())
    assert diff["identical"] is False
    kinds = {e["kind"] for e in diff["entries"]}
    assert "resource_added" in kinds  # every resource of `after` is new
    assert diff["summary"]["resources_added"] == 2


# --- world metrics -------------------------------------------------------------


def test_metric_delta_is_signed_after_minus_before():
    after = _payload(faucet_total=150.0, net_total=110.0, sink_to_faucet_ratio=None)
    diff = diff_snapshots(_payload(), after)
    entries = {e["key"]: e for e in diff["entries"] if e["kind"] == "metric"}
    assert entries["faucet_total"]["delta"] == pytest.approx(50.0)
    assert entries["net_total"]["delta"] == pytest.approx(50.0)
    # ratio dropped to no-data: entry exists, delta stays null (never invented)
    assert entries["sink_to_faucet_ratio"]["delta"] is None
    assert entries["sink_to_faucet_ratio"]["after"] is None
    assert "sink_total" not in entries  # unchanged metric emits no entry


def test_both_null_ratio_emits_no_entry():
    payload = _payload(inflation_index=None, sink_to_faucet_ratio=None)
    diff = diff_snapshots(payload, payload)
    assert diff["identical"] is True


# --- resource rows -------------------------------------------------------------


def test_resource_field_change_emits_signed_delta():
    after = _payload(resources=[
        {"resource": "coal", "inflow": 100.0, "outflow": 0.0, "net": 100.0, "velocity": 1.0, "status": "dead"},
        {"resource": "iron_ore", "inflow": 80.0, "outflow": 40.0, "net": 40.0, "velocity": 0.4, "status": "growing"},
    ])
    diff = diff_snapshots(_payload(), after)
    fields = {e["field"]: e for e in diff["entries"] if e["key"] == "iron_ore" and e["kind"] == "resource_field"}
    assert fields["inflow"]["delta"] == pytest.approx(30.0)
    assert fields["net"]["delta"] == pytest.approx(30.0)
    assert fields["velocity"]["delta"] == pytest.approx(0.3)
    assert "outflow" not in fields  # unchanged


def test_resource_added_and_removed():
    after = _payload(resources=[
        {"resource": "iron_ore", "inflow": 50.0, "outflow": 40.0, "net": 10.0, "velocity": 0.1, "status": "growing"},
        {"resource": "silver", "inflow": 5.0, "outflow": 0.0, "net": 5.0, "velocity": 0.05, "status": "dead"},
    ])
    diff = diff_snapshots(_payload(), after)
    kinds = {(e["kind"], e["key"]) for e in diff["entries"]}
    assert ("resource_removed", "coal") in kinds
    assert ("resource_added", "silver") in kinds
    assert diff["summary"]["resources_added"] == 1
    assert diff["summary"]["resources_removed"] == 1


def test_status_change_emits_entry_without_delta():
    after = _payload(resources=[
        {"resource": "coal", "inflow": 100.0, "outflow": 10.0, "net": 90.0, "velocity": 0.9, "status": "growing"},
        {"resource": "iron_ore", "inflow": 50.0, "outflow": 40.0, "net": 10.0, "velocity": 0.1, "status": "growing"},
    ])
    diff = diff_snapshots(_payload(), after)
    status = [e for e in diff["entries"] if e["kind"] == "status"]
    assert len(status) == 1
    assert status[0]["key"] == "coal"
    assert status[0]["before"] == "dead" and status[0]["after"] == "growing"
    assert status[0]["delta"] is None


# --- dead set and conservation -------------------------------------------------


def test_dead_set_gained_and_lost():
    after = _payload(dead=["coal", "silver"])
    diff = diff_snapshots(_payload(), after)
    dead = {(e["kind"], e["key"]) for e in diff["entries"] if e["kind"].startswith("dead_")}
    assert ("dead_gained", "silver") in dead
    assert diff["summary"]["dead_changed"] == 1


def test_conservation_flip_is_reported():
    diff = diff_snapshots(_payload(), _payload(conservation=False))
    cons = [e for e in diff["entries"] if e["kind"] == "conservation"]
    assert len(cons) == 1
    assert cons[0]["before"] is True and cons[0]["after"] is False
    assert diff["summary"]["conservation_changed"] == 1


# --- ordering, determinism, validation -----------------------------------------


def test_entries_are_ordered_metrics_then_resources_then_dead_then_conservation():
    # coal gains inflow/net/velocity (3 field entries); aaa_new is added;
    # iron_ore joins the dead set; conservation flips. Input order is shuffled
    # on purpose — the diff must sort deterministically.
    after = _payload(
        faucet_total=200.0,
        dead=["iron_ore", "coal"],
        conservation=False,
        resources=[
            {"resource": "aaa_new", "inflow": 1.0, "outflow": 0.0, "net": 1.0, "velocity": 0.01, "status": "dead"},
            {"resource": "iron_ore", "inflow": 50.0, "outflow": 40.0, "net": 10.0, "velocity": 0.1, "status": "growing"},
            {"resource": "coal", "inflow": 200.0, "outflow": 0.0, "net": 200.0, "velocity": 2.0, "status": "dead"},
        ],
    )
    diff = diff_snapshots(_payload(), after)
    kinds = [e["kind"] for e in diff["entries"]]
    assert kinds[0] == "metric"  # world metrics first
    assert kinds[-1] == "conservation"  # verdict flip last
    # resource-scope entries sorted by key: aaa_new (added) before coal (3 fields)
    resource_keys = [e["key"] for e in diff["entries"] if e["kind"] in
                     ("resource_field", "status", "resource_added", "resource_removed")]
    assert resource_keys == ["aaa_new", "coal", "coal", "coal"]
    # dead set entry sits after resource rows, before conservation
    assert kinds.index("dead_gained") > kinds.index("resource_added")


def test_float_noise_is_rounded_not_flagged():
    payload = _payload(faucet_total=0.1 + 0.2)
    diff = diff_snapshots(_payload(faucet_total=0.3), payload)
    # round(0.30000000000000004 - 0.3, 9) == 0 → identical
    assert diff["identical"] is True


def test_deterministic_output_for_shuffled_input():
    before = _payload()
    after = _payload()
    after["resources"] = list(reversed(after["resources"]))
    first = diff_snapshots(before, after)
    second = diff_snapshots(before, _payload())
    assert first == second


def test_malformed_payloads_raise_value_error():
    with pytest.raises(ValueError):
        diff_snapshots("nope", _payload())
    with pytest.raises(ValueError):
        diff_snapshots(_payload(), None)