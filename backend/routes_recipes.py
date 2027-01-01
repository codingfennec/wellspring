"""Recipe graph expansion endpoint.

``POST /api/recipes/expand`` takes ``{recipes, demand, max_depth?}`` and returns
the pure engine result: effective raw demand, per-edge throughput, cycles, and
depth-cap truncations. Malformed graphs are rejected with 422 and a clear
message — never a crash.
"""

from __future__ import annotations

import json
from dataclasses import asdict

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .engine.recipes import DEFAULT_MAX_DEPTH, expand
from .routes import _read_limited


def register_recipe_routes(app: FastAPI) -> None:
    @app.post("/api/recipes/expand")
    async def post_expand(request: Request):
        body = await _read_limited(request)
        if body is None:
            return JSONResponse({"detail": "payload too large"}, status_code=413)
        try:
            payload = json.loads(body or b"null")
        except json.JSONDecodeError as exc:
            return JSONResponse({"detail": f"invalid JSON: {exc.msg}"}, status_code=422)

        if not isinstance(payload, dict):
            return JSONResponse(
                {"detail": "expected {recipes: [...], demand: {...}, max_depth?}"}, status_code=422
            )
        recipes = payload.get("recipes")
        demand = payload.get("demand")
        if not isinstance(recipes, list):
            return JSONResponse({"detail": "recipes must be a list"}, status_code=422)
        if len(recipes) > 200:
            return JSONResponse({"detail": "too many recipes (max 200)"}, status_code=413)
        max_depth = payload.get("max_depth", DEFAULT_MAX_DEPTH)

        try:
            result = expand(recipes, demand if isinstance(demand, dict) else {}, max_depth=max_depth)
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=422)
        except TypeError as exc:
            return JSONResponse({"detail": f"invalid max_depth: {exc}"}, status_code=422)

        return JSONResponse(
            {
                "effective_demand": result.effective_demand,
                "edges": [asdict(edge) for edge in result.edges],
                "cycles": result.cycles,
                "truncated": result.truncated,
                "max_depth": max_depth,
            }
        )