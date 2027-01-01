"""Cross-shard ecology comparison: a pure side-by-side of two shard payloads.

``compare_shards(left, right)`` takes two dashboard-shaped payloads (``shard``
identity, ``metrics`` balance set, ``resources`` detail rows) and returns one
deterministic comparison document:

- ``metrics`` — world-level deltas for faucet total, sink total, net stock,
  inflation index, and sink→faucet ratio (``right − left``, signed; null when
  either side has no data — never an invented ratio).
- ``resources`` — one row per resource key in the **union** of both ecologies,
  carrying each side's metric row (null when the resource is absent there),
  the signed net delta, and an ``only_in`` marker for mismatched sets.
- ``dead`` — each side's dead-resource set plus gained/lost between them.
- ``mismatch`` — the explicit only-left/only-right resource lists and the
  shared count, so a UI can surface divergent ecologies without re-deriving.

Pure function: plain dicts in, a plain dict out; ordering is deterministic
(resources sorted by key). Raises ``ValueError`` with a clear message on
malformed sides.
"""

from __future__ import annotations

from .flows import ROUND_DIGITS

#: World-level metrics that get a left/right/delta triple.
METRIC_FIELDS = (
    "faucet_total",
    "sink_total",
    "net_total",
    "inflation_index",
    "sink_to_faucet_ratio",
)


def _validate_side(side: object, label: str) -> tuple[dict, dict, list]:
    if not isinstance(side, dict):
        raise ValueError(f"{label} must be an object with shard, metrics, and resources")
    shard = side.get("shard")
    if not isinstance(shard, dict) or not isinstance(shard.get("key"), str) or not shard["key"].strip():
        raise ValueError(f"{label}.shard.key is required")
    metrics = side.get("metrics")
    if not isinstance(metrics, dict):
        raise ValueError(f"{label}.metrics is required")
    resources = side.get("resources")
    if not isinstance(resources, list):
        raise ValueError(f"{label}.resources must be a list")
    return shard, metrics, resources


def _num(metrics: dict, field: str) -> float | None:
    value = metrics.get(field)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return sorted({item for item in value if isinstance(item, str) and item.strip()})


def _resource_row(side_resource: dict | None, metric_row: dict | None) -> dict | None:
    """One side's metric row for a resource, or None when the side lacks it."""
    if side_resource is None and metric_row is None:
        return None
    row = metric_row if isinstance(metric_row, dict) else {}
    return {
        "inflow": row.get("inflow"),
        "outflow": row.get("outflow"),
        "net": row.get("net"),
        "velocity": row.get("velocity"),
        "status": row.get("status"),
    }


def compare_shards(left: dict, right: dict) -> dict:
    """Compare two dashboard-shaped shard payloads; delta = right − left."""
    lshard, lmetrics, lresources = _validate_side(left, "left")
    rshard, rmetrics, rresources = _validate_side(right, "right")

    metrics: dict[str, dict] = {}
    for field in METRIC_FIELDS:
        lv, rv = _num(lmetrics, field), _num(rmetrics, field)
        delta = round(rv - lv, ROUND_DIGITS) if lv is not None and rv is not None else None
        metrics[field] = {"left": lv, "right": rv, "delta": delta}

    # Model metadata per side (name/category/unit) and metric rows per resource.
    lmeta = {r["key"]: r for r in lresources if isinstance(r, dict) and isinstance(r.get("key"), str)}
    rmeta = {r["key"]: r for r in rresources if isinstance(r, dict) and isinstance(r.get("key"), str)}
    lrows = {r["resource"]: r for r in lmetrics.get("resources", [])
             if isinstance(r, dict) and isinstance(r.get("resource"), str)}
    rrows = {r["resource"]: r for r in rmetrics.get("resources", [])
             if isinstance(r, dict) and isinstance(r.get("resource"), str)}

    keys = sorted(set(lmeta) | set(rmeta) | set(lrows) | set(rrows))
    resources: list[dict] = []
    only_left: list[str] = []
    only_right: list[str] = []
    shared = 0
    for key in keys:
        left_row = _resource_row(lmeta.get(key), lrows.get(key))
        right_row = _resource_row(rmeta.get(key), rrows.get(key))
        in_left = key in lmeta or key in lrows
        in_right = key in rmeta or key in rrows
        if in_left and in_right:
            shared += 1
            only_in = None
        elif in_left:
            only_left.append(key)
            only_in = "left"
        else:
            only_right.append(key)
            only_in = "right"
        meta = lmeta.get(key) or rmeta.get(key) or {}
        lnet = left_row["net"] if left_row else None
        rnet = right_row["net"] if right_row else None
        delta = round(float(rnet) - float(lnet), ROUND_DIGITS) if lnet is not None and rnet is not None else None
        resources.append({
            "key": key,
            "name": meta.get("name") or key,
            "category": meta.get("category") or "other",
            "unit": meta.get("unit") or "",
            "left": left_row,
            "right": right_row,
            "delta": delta,
            "only_in": only_in,
        })

    ldead = _string_list(lmetrics.get("dead"))
    rdead = _string_list(rmetrics.get("dead"))
    dead = {
        "left": ldead,
        "right": rdead,
        "gained": [key for key in rdead if key not in ldead],
        "lost": [key for key in ldead if key not in rdead],
    }

    return {
        "left": {"key": lshard["key"], "name": lshard.get("name") or lshard["key"]},
        "right": {"key": rshard["key"], "name": rshard.get("name") or rshard["key"]},
        "metrics": metrics,
        "resources": resources,
        "dead": dead,
        "mismatch": {"only_left": only_left, "only_right": only_right, "shared": shared},
    }