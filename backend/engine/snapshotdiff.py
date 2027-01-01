"""Snapshot diffing: a structured change log between two stored result payloads.

Every completed simulation persists a snapshot — a *version* of the shard's
balance state (metric totals, per-resource rows, dead set, conservation
verdict). This module turns any two versions into an ordered change log:

- ``metric`` entries — world-level totals that moved (created, destroyed,
  net stock, inflation index, sink→faucet ratio).
- ``resource_added`` / ``resource_removed`` — a resource appeared or vanished
  between the two runs.
- ``resource_field`` — one resource's inflow/outflow/net/velocity changed,
  with the signed delta (``after − before``).
- ``status`` — a resource's health classification changed (e.g. growing → dead).
- ``dead_gained`` / ``dead_lost`` — dead-resource set membership changed.
- ``conservation`` — the conservation verdict flipped.

Ordering is deterministic: metrics first (fixed key order), then resources
sorted by key (field deltas in fixed order, then status), then the dead set,
then conservation. Identical versions produce zero entries and
``identical: true``; no-data ratios diff to null deltas, never invented
numbers. The module is pure: two stored payloads in, one dict out.
"""

from __future__ import annotations

from .flows import ROUND_DIGITS

#: World-level metrics compared in fixed order.
METRIC_KEYS = ("faucet_total", "sink_total", "net_total", "inflation_index", "sink_to_faucet_ratio")
METRIC_LABELS = {
    "faucet_total": "Created",
    "sink_total": "Destroyed",
    "net_total": "Net stock",
    "inflation_index": "Inflation index",
    "sink_to_faucet_ratio": "Sink → faucet",
}
#: Per-resource numeric fields compared in fixed order.
RESOURCE_FIELDS = ("inflow", "outflow", "net", "velocity")


def _rows(payload: dict) -> dict[str, dict]:
    """Resource key → row, skipping malformed entries (never crashes a diff)."""
    out: dict[str, dict] = {}
    for row in payload.get("resources") or []:
        if isinstance(row, dict) and isinstance(row.get("resource"), str) and row["resource"].strip():
            out[row["resource"].strip()] = row
    return out


def _entry(kind: str, scope: str, key: str, label: str, before, after, delta, field: str | None = None) -> dict:
    return {"kind": kind, "scope": scope, "key": key, "field": field, "label": label,
            "before": before, "after": after, "delta": delta}


def _numeric_delta(before, after) -> tuple[bool, float | None]:
    """(changed?, delta) for two values; None-safe, never invents a number."""
    if isinstance(before, bool) or isinstance(after, bool):
        return (before != after, None)
    if isinstance(before, (int, float)) and isinstance(after, (int, float)):
        delta = round(float(after) - float(before), ROUND_DIGITS)
        return (delta != 0.0, delta)
    return (before != after, None)  # at least one side is no-data


def diff_snapshots(before: dict, after: dict) -> dict:
    """Structured change log of ``before`` → ``after`` (both result payloads).

    Raises ``ValueError`` when either payload is not a dict. Missing keys are
    treated as empty (a payload without ``resources`` diffs as if it had none).
    The result carries ``identical``, a ``summary`` of change counts, and the
    ordered ``entries`` list described in the module docstring.
    """
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise ValueError("snapshot payloads must be objects")

    entries: list[dict] = []

    # 1. World-level metrics, fixed key order.
    for key in METRIC_KEYS:
        changed, delta = _numeric_delta(before.get(key), after.get(key))
        if changed:
            entries.append(_entry("metric", "world", key, METRIC_LABELS[key],
                                  before.get(key), after.get(key), delta))

    # 2. Resources, sorted by key; fields then status per resource.
    before_rows, after_rows = _rows(before), _rows(after)
    for name in sorted(set(before_rows) | set(after_rows)):
        b_row, a_row = before_rows.get(name), after_rows.get(name)
        if b_row is None:
            entries.append(_entry("resource_added", "resource", name, name, None, a_row, None))
            continue
        if a_row is None:
            entries.append(_entry("resource_removed", "resource", name, name, b_row, None, None))
            continue
        for field in RESOURCE_FIELDS:
            changed, delta = _numeric_delta(b_row.get(field), a_row.get(field))
            if changed:
                entries.append(_entry("resource_field", "resource", name, field,
                                      b_row.get(field), a_row.get(field), delta, field))
        b_status, a_status = b_row.get("status"), a_row.get("status")
        if b_status != a_status:
            entries.append(_entry("status", "resource", name, "status", b_status, a_status, None))

    # 3. Dead-resource set membership.
    before_dead = {d for d in (before.get("dead") or []) if isinstance(d, str)}
    after_dead = {d for d in (after.get("dead") or []) if isinstance(d, str)}
    for key in sorted(after_dead - before_dead):
        entries.append(_entry("dead_gained", "resource", key, key, False, True, None))
    for key in sorted(before_dead - after_dead):
        entries.append(_entry("dead_lost", "resource", key, key, True, False, None))

    # 4. Conservation verdict flip.
    b_cons = bool(before.get("conservation", False))
    a_cons = bool(after.get("conservation", False))
    if b_cons != a_cons:
        entries.append(_entry("conservation", "world", "conservation", "Conservation", b_cons, a_cons, None))

    summary = {
        "entries": len(entries),
        "metrics_changed": sum(1 for e in entries if e["kind"] == "metric"),
        "resources_added": sum(1 for e in entries if e["kind"] == "resource_added"),
        "resources_removed": sum(1 for e in entries if e["kind"] == "resource_removed"),
        "resources_changed": sum(1 for e in entries if e["kind"] == "resource_field"),
        "status_changed": sum(1 for e in entries if e["kind"] == "status"),
        "dead_changed": sum(1 for e in entries if e["kind"] in ("dead_gained", "dead_lost")),
        "conservation_changed": sum(1 for e in entries if e["kind"] == "conservation"),
    }
    return {"identical": not entries, "summary": summary, "entries": entries}