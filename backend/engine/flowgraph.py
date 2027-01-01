"""Flow graph builder: the shard's gather → craft → consume network.

Where ``recipes.expand`` answers "what raw demand backs this finished good?",
``build_flow_graph`` answers "what actually moves in this world?". It takes
the shard model (resources, faucets, sinks, recipes) plus its events and
produces a directed graph the canvas view renders:

- **nodes** — every faucet (layer 0, gather), resource (layer 1, stock),
  recipe (layer 2, craft), and sink (layer 3, consume), each with a stable
  id ``kind:key``.
- **edges** — one edge per model connection: faucet → resource (``gather``),
  resource → recipe and recipe → resource (``craft``), resource → sink
  (``consume``). ``throughput`` is the summed magnitude of matching events;
  a connection with no events simply reads 0.
- **totals** — event count and faucet/sink/net sums for the header chips.

The module is pure: plain lists of dicts in, one JSON-ready dict out, with
deterministic ordering (nodes by layer/key, edges by id) so identical input
always yields byte-identical output. Model references to unknown resources
raise ``ValueError`` with a precise message.
"""

from __future__ import annotations

from typing import Iterable

# Same rounding convention as the flow engine so numbers never drift.
ROUND_DIGITS = 9

LAYER_NAMES = ("gather", "stock", "craft", "consume")

# Resources render in category order so the gather → craft → consume story
# reads top-to-bottom: raws and fuel first, then refined, then food.
CATEGORY_RANK = {"raw": 0, "fuel": 1, "refined": 2, "food": 3, "other": 4}


def _sort_key(node: dict) -> tuple:
    if node["kind"] == "resource":
        return (node["layer"], CATEGORY_RANK.get(node["category"], 4), node["key"])
    return (node["layer"], -1, node["key"])


def _round(value: float) -> float:
    return round(value, ROUND_DIGITS)


def _resource_index(resources: Iterable[dict]) -> dict[str, dict]:
    index: dict[str, dict] = {}
    for resource in resources:
        key = resource["key"]
        if key in index:
            raise ValueError(f"duplicate resource '{key}'")
        index[key] = resource
    return index


def _aggregate_events(
    events: Iterable[dict],
) -> dict[tuple[str, str, str], dict[str, float]]:
    """(kind, resource, actor) → positive/negative magnitude and event count.

    ``actor`` disambiguates a resource that is an output of one recipe and an
    input of another (e.g. iron ingots); events with an empty actor apply to
    every matching model entity, so seed and ingested data both resolve.
    """
    totals: dict[tuple[str, str, str], dict[str, float]] = {}
    for event in events:
        key = (event["kind"], event["resource"], event.get("actor", ""))
        bucket = totals.setdefault(key, {"pos": 0.0, "neg": 0.0, "count": 0.0})
        delta = event["delta"]
        if delta > 0:
            bucket["pos"] += delta
        else:
            bucket["neg"] += -delta
        bucket["count"] += 1
    return totals


def _magnitude(
    agg: dict[tuple[str, str, str], dict[str, float]],
    kind: str,
    resource: str,
    actor: str | None,
    sign: str | None,
) -> tuple[float, int]:
    """Sum matching events; ``sign`` filters 'pos', 'neg', or None (both)."""
    pos = neg = 0.0
    count = 0
    for (k, r, a), bucket in agg.items():
        if k != kind or r != resource:
            continue
        if actor is not None and a and a != actor:
            continue
        if sign == "pos":
            pos += bucket["pos"]
        elif sign == "neg":
            neg += bucket["neg"]
        else:
            pos += bucket["pos"]
            neg += bucket["neg"]
        count += int(bucket["count"])
    return pos + neg, count


def build_flow_graph(
    shard: dict,
    resources: Iterable[dict],
    faucets: Iterable[dict],
    sinks: Iterable[dict],
    recipes: Iterable[dict],
    events: Iterable[dict],
) -> dict:
    """Build the renderable flow graph for one shard.

    ``faucets``/``sinks`` carry ``key``, ``name``, ``resource``; ``recipes``
    carry ``key``, ``name``, ``inputs``/``outputs`` lists of
    ``{resource, quantity}``; ``events`` carry ``kind``, ``resource``,
    ``delta``. Raises ``ValueError`` on unknown resource references.
    """
    resource_index = _resource_index(resources)
    agg = _aggregate_events(events)

    def require_resource(key: str, context: str) -> None:
        if key not in resource_index:
            raise ValueError(f"{context} references unknown resource '{key}'")

    nodes: list[dict] = []
    edges: list[dict] = []

    for faucet in faucets:
        require_resource(faucet["resource"], f"faucet '{faucet['key']}'")
        nodes.append({
            "id": f"faucet:{faucet['key']}",
            "kind": "faucet",
            "key": faucet["key"],
            "name": faucet["name"],
            "layer": 0,
        })
    for recipe in recipes:
        for side in ("inputs", "outputs"):
            for item in recipe[side]:
                require_resource(item["resource"], f"recipe '{recipe['key']}' {side}")
        nodes.append({
            "id": f"recipe:{recipe['key']}",
            "kind": "recipe",
            "key": recipe["key"],
            "name": recipe["name"],
            "layer": 2,
        })
    for resource in resources:
        nodes.append({
            "id": f"resource:{resource['key']}",
            "kind": "resource",
            "key": resource["key"],
            "name": resource["name"],
            "layer": 1,
            "unit": resource.get("unit", "unit"),
            "category": resource.get("category", "other"),
        })
    for sink in sinks:
        require_resource(sink["resource"], f"sink '{sink['key']}'")
        nodes.append({
            "id": f"sink:{sink['key']}",
            "kind": "sink",
            "key": sink["key"],
            "name": sink["name"],
            "layer": 3,
        })

    def add_edge(kind: str, source: str, target: str, match: tuple | None) -> None:
        magnitude, count = _magnitude(agg, *match) if match else (0.0, 0)
        edges.append({
            "id": f"{kind}:{source}>{target}",
            "kind": kind,
            "source": source,
            "target": target,
            "throughput": _round(magnitude),
            "events": count,
        })

    for faucet in faucets:
        add_edge("gather", f"faucet:{faucet['key']}", f"resource:{faucet['resource']}",
                 ("faucet", faucet["resource"], faucet["key"], None))
    for recipe in recipes:
        for item in recipe["inputs"]:
            add_edge("craft", f"resource:{item['resource']}", f"recipe:{recipe['key']}",
                     ("recipe", item["resource"], recipe["key"], "neg"))
        for item in recipe["outputs"]:
            add_edge("craft", f"recipe:{recipe['key']}", f"resource:{item['resource']}",
                     ("recipe", item["resource"], recipe["key"], "pos"))
    for sink in sinks:
        add_edge("consume", f"resource:{sink['resource']}", f"sink:{sink['key']}",
                 ("sink", sink["resource"], sink["key"], None))

    nodes.sort(key=_sort_key)
    edges.sort(key=lambda e: e["id"])

    faucet_total = sum(
        b["pos"] + b["neg"] for (k, _, _), b in agg.items() if k == "faucet"
    )
    sink_total = sum(
        b["pos"] + b["neg"] for (k, _, _), b in agg.items() if k == "sink"
    )
    event_count = sum(int(b["count"]) for b in agg.values())
    return {
        "shard": {
            "key": shard["key"],
            "name": shard["name"],
            "description": shard.get("description", ""),
        },
        "layers": list(LAYER_NAMES),
        "nodes": nodes,
        "edges": edges,
        "totals": {
            "events": event_count,
            "faucet": _round(faucet_total),
            "sink": _round(sink_total),
            "net": _round(faucet_total - sink_total),
        },
    }