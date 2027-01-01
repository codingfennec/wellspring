"""Dashboard endpoint: the five metric groups for one shard, in one call.

``GET /api/shards/{key}/dashboard`` bundles everything the Metrics view and
the resource inspector need:

- ``metrics`` — the balance metric set (inflation index, sink/faucet ratio,
  per-resource velocity, dead resources) computed by accumulating each event
  as a unit flow (``delta`` over ``[t, t+1)``; tick for seed rows, epoch
  timestamp for ingested rows) through the time-weighted flow engine.
- ``top_edges`` — the highest-throughput edges of the shard's flow graph,
  from :mod:`backend.engine.flowgraph`.
- ``resources`` — per-resource model detail (name, category, unit, faucets,
  sinks, recipe roles) merged with its metric row, so selecting a resource
  in the UI opens the inspector without further fetches.
- ``faucets``/``sinks``/``recipes`` — the shard's raw model lists, so the
  counterfactual editor can offer faucet, sink, and recipe pickers without
  another round trip.

Unknown shard → 404; a shard with no events returns the model with explicit
no-data metrics (never a crash).
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from .db import db
from .engine.flows import accumulate
from .engine.flowgraph import build_flow_graph
from .engine.metrics import balance_metrics

MAX_DASHBOARD_EVENTS = 20000
TOP_EDGES = 5


def _load_shard(con, shard_key: str) -> dict | None:
    """Load model + events for one shard; None when the shard is unknown."""
    shard = con.execute(
        "SELECT id, key, name, description FROM shards WHERE key = ?", (shard_key,)
    ).fetchone()
    if shard is None:
        return None
    resources = [dict(r) for r in con.execute(
        "SELECT id, key, name, category, unit FROM resources WHERE shard_id = ? "
        "ORDER BY key", (shard["id"],))]
    faucets = [dict(r) for r in con.execute(
        "SELECT f.key, f.name, f.rate, r.key AS resource FROM faucets f "
        "JOIN resources r ON r.id = f.resource_id WHERE f.shard_id = ? ORDER BY f.key",
        (shard["id"],))]
    sinks = [dict(r) for r in con.execute(
        "SELECT s.key, s.name, s.rate, r.key AS resource FROM sinks s "
        "JOIN resources r ON r.id = s.resource_id WHERE s.shard_id = ? ORDER BY s.key",
        (shard["id"],))]
    recipes: dict[int, dict] = {}
    for row in con.execute(
        "SELECT id, key, name FROM recipes WHERE shard_id = ? ORDER BY key", (shard["id"],)
    ):
        recipes[row["id"]] = {"key": row["key"], "name": row["name"], "inputs": [], "outputs": []}
    for row in con.execute(
        "SELECT ri.recipe_id, r.key AS resource, ri.quantity FROM recipe_inputs ri "
        "JOIN resources r ON r.id = ri.resource_id ORDER BY ri.recipe_id, r.key"
    ):
        if row["recipe_id"] in recipes:
            recipes[row["recipe_id"]]["inputs"].append(
                {"resource": row["resource"], "quantity": row["quantity"]})
    for row in con.execute(
        "SELECT ro.recipe_id, r.key AS resource, ro.quantity FROM recipe_outputs ro "
        "JOIN resources r ON r.id = ro.resource_id ORDER BY ro.recipe_id, r.key"
    ):
        if row["recipe_id"] in recipes:
            recipes[row["recipe_id"]]["outputs"].append(
                {"resource": row["resource"], "quantity": row["quantity"]})
    events = [dict(e) for e in con.execute(
        "SELECT e.tick, e.kind, r.key AS resource, e.delta, e.timestamp, e.actor FROM events e "
        "JOIN resources r ON r.id = e.resource_id WHERE e.shard_id = ? "
        "ORDER BY e.id LIMIT ?", (shard["id"], MAX_DASHBOARD_EVENTS))]
    return {
        "shard": dict(shard),
        "resources": resources,
        "faucets": faucets,
        "sinks": sinks,
        "recipes": list(recipes.values()),
        "events": events,
    }


def _event_time(event: dict) -> float | None:
    """Time origin for one event: its tick, else its epoch timestamp."""
    if event.get("tick") is not None:
        return float(event["tick"])
    timestamp = event.get("timestamp")
    if isinstance(timestamp, str) and timestamp.strip():
        try:
            dt = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    return None


def _build_dashboard(data: dict) -> dict:
    resources = data["resources"]
    keys = [r["key"] for r in resources]

    # Keep all flow start times in one compact domain so accumulate(..., 1.0)
    # never spans from tick=0 to an epoch timestamp (~1.8e9 seconds → OOM).
    timed_events: list[tuple[dict, float]] = []
    tick_values = [float(e["tick"]) for e in data["events"] if e.get("tick") is not None]
    next_tick = (max(tick_values) + 1.0) if tick_values else 0.0
    for event in data["events"]:
        if event.get("tick") is not None:
            timed_events.append((event, float(event["tick"])))
        else:
            start = _event_time(event)
            if start is None:
                continue
            timed_events.append((event, next_tick))
            next_tick += 1.0

    flows = []
    for event, start in timed_events:
        flows.append({"resource": event["resource"], "rate": event["delta"],
                      "start": start, "end": start + 1.0})
    bucket_size = 1.0
    if flows:
        min_start = min(f["start"] for f in flows)
        max_end = max(f["end"] for f in flows)
        span = max_end - min_start
        if span > 10000:
            bucket_size = span / 10000.0
    accumulation = accumulate(flows, bucket_size, resources=keys)
    metrics = balance_metrics(accumulation)
    metric_rows = {row.resource: asdict(row) for row in metrics.resources}

    try:
        graph = build_flow_graph(data["shard"], resources, data["faucets"],
                                 data["sinks"], data["recipes"], data["events"])
    except ValueError:
        graph = {"edges": []}
    top_edges = sorted(graph["edges"], key=lambda e: (-e["throughput"], e["id"]))[:TOP_EDGES]

    faucet_by_resource: dict[str, list[dict]] = {}
    for faucet in data["faucets"]:
        faucet_by_resource.setdefault(faucet["resource"], []).append(
            {"key": faucet["key"], "name": faucet["name"], "rate": faucet["rate"]})
    sink_by_resource: dict[str, list[dict]] = {}
    for sink in data["sinks"]:
        sink_by_resource.setdefault(sink["resource"], []).append(
            {"key": sink["key"], "name": sink["name"], "rate": sink["rate"]})

    resource_details = []
    for resource in resources:
        key = resource["key"]
        roles = []
        for recipe in data["recipes"]:
            for item in recipe["inputs"]:
                if item["resource"] == key:
                    roles.append({"recipe": recipe["key"], "name": recipe["name"],
                                  "role": "input", "quantity": item["quantity"]})
            for item in recipe["outputs"]:
                if item["resource"] == key:
                    roles.append({"recipe": recipe["key"], "name": recipe["name"],
                                  "role": "output", "quantity": item["quantity"]})
        resource_details.append({
            "key": key,
            "name": resource["name"],
            "category": resource["category"],
            "unit": resource["unit"],
            "faucets": faucet_by_resource.get(key, []),
            "sinks": sink_by_resource.get(key, []),
            "recipes": roles,
            "metrics": metric_rows.get(key),
        })

    return {
        "shard": {
            "key": data["shard"]["key"],
            "name": data["shard"]["name"],
            "description": data["shard"].get("description", ""),
        },
        "faucets": data["faucets"],
        "sinks": data["sinks"],
        "recipes": data["recipes"],
        "metrics": {
            "faucet_total": metrics.faucet_total,
            "sink_total": metrics.sink_total,
            "net_total": metrics.net_total,
            "inflation_index": metrics.inflation_index,
            "sink_to_faucet_ratio": metrics.sink_to_faucet_ratio,
            "duration": metrics.duration,
            "bucket_size": accumulation.bucket_size,
            "dead": list(metrics.dead),
            "resources": [asdict(row) for row in metrics.resources],
        },
        "top_edges": top_edges,
        "resources": resource_details,
        "events": len(data["events"]),
    }


def register_dashboard_routes(app: FastAPI) -> None:
    @app.get("/api/shards/{shard_key}/dashboard")
    def shard_dashboard(shard_key: str):
        with db() as con:
            data = _load_shard(con, shard_key)
        if data is None:
            return JSONResponse({"detail": f"unknown shard '{shard_key}'"}, status_code=404)
        return JSONResponse(_build_dashboard(data))
