"""Flow graph endpoint: the renderable gather → craft → consume network.

``GET /api/shards/{key}/graph`` returns the shard model plus per-edge
throughput aggregated from its events — everything the Canvas view draws.
Unknown shard → 404; a model referencing an unknown resource → 422 with the
precise message; a shard with no events returns the full graph with zero
throughput so the UI can render its explicit empty state.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from .db import db
from .engine.flowgraph import build_flow_graph

MAX_GRAPH_EVENTS = 20000


def register_graph_routes(app: FastAPI) -> None:
    @app.get("/api/shards/{shard_key}/graph")
    def shard_graph(shard_key: str):
        with db() as con:
            shard = con.execute(
                "SELECT id, key, name, description FROM shards WHERE key = ?", (shard_key,)
            ).fetchone()
            if shard is None:
                return JSONResponse({"detail": f"unknown shard '{shard_key}'"}, status_code=404)
            resources = [dict(r) for r in con.execute(
                "SELECT key, name, category, unit FROM resources WHERE shard_id = ? "
                "ORDER BY key", (shard["id"],))]
            faucets = [dict(r) for r in con.execute(
                "SELECT f.key, f.name, r.key AS resource FROM faucets f "
                "JOIN resources r ON r.id = f.resource_id WHERE f.shard_id = ? ORDER BY f.key",
                (shard["id"],))]
            sinks = [dict(r) for r in con.execute(
                "SELECT s.key, s.name, r.key AS resource FROM sinks s "
                "JOIN resources r ON r.id = s.resource_id WHERE s.shard_id = ? ORDER BY s.key",
                (shard["id"],))]
            recipes: dict[int, dict] = {}
            for row in con.execute(
                "SELECT id, key, name FROM recipes WHERE shard_id = ? ORDER BY key", (shard["id"],)
            ):
                recipes[row["id"]] = {"key": row["key"], "name": row["name"], "inputs": [], "outputs": []}
            for row in con.execute(
                "SELECT ri.recipe_id, r.key AS resource, ri.quantity FROM recipe_inputs ri "
                "JOIN resources r ON r.id = ri.resource_id ORDER BY ri.recipe_id, r.key",
            ):
                if row["recipe_id"] in recipes:
                    recipes[row["recipe_id"]]["inputs"].append(
                        {"resource": row["resource"], "quantity": row["quantity"]})
            for row in con.execute(
                "SELECT ro.recipe_id, r.key AS resource, ro.quantity FROM recipe_outputs ro "
                "JOIN resources r ON r.id = ro.resource_id ORDER BY ro.recipe_id, r.key",
            ):
                if row["recipe_id"] in recipes:
                    recipes[row["recipe_id"]]["outputs"].append(
                        {"resource": row["resource"], "quantity": row["quantity"]})
            events = [dict(e) for e in con.execute(
                "SELECT e.kind, r.key AS resource, e.delta, e.actor FROM events e "
                "JOIN resources r ON r.id = e.resource_id WHERE e.shard_id = ? ORDER BY e.id LIMIT ?",
                (shard["id"], MAX_GRAPH_EVENTS))]

        try:
            graph = build_flow_graph(dict(shard), resources, faucets, sinks,
                                     list(recipes.values()), events)
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=422)
        return JSONResponse(graph)