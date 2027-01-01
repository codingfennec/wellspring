"""Cross-shard comparison endpoint: two ecologies, one document.

``GET /api/shards/compare?a=<key>&b=<key>`` builds the dashboard payload for
each shard (same metric computation as ``/dashboard``) and hands both sides to
:func:`backend.engine.compare.compare_shards`, returning world-level metric
deltas, the union resource table with signed net deltas, dead-set gained/lost,
and the explicit mismatch lists for divergent resource sets.

Missing or identical keys → 422; unknown shard → 404 (naming the offending
key). A shard with no events compares with explicit no-data nulls, never a
crash.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from .db import db
from .engine.compare import compare_shards
from .routes_dashboard import _build_dashboard, _load_shard


def register_compare_routes(app: FastAPI) -> None:
    @app.get("/api/shards/compare")
    def compare_shards_endpoint(a: str | None = None, b: str | None = None):
        if not a or not a.strip():
            return JSONResponse({"detail": "a is required (shard key string)"}, status_code=422)
        if not b or not b.strip():
            return JSONResponse({"detail": "b is required (shard key string)"}, status_code=422)
        a, b = a.strip(), b.strip()
        if a == b:
            return JSONResponse({"detail": "compare two distinct shards (a and b must differ)"}, status_code=422)

        with db() as con:
            left = _load_shard(con, a)
            right = _load_shard(con, b)
        if left is None:
            return JSONResponse({"detail": f"unknown shard '{a}'"}, status_code=404)
        if right is None:
            return JSONResponse({"detail": f"unknown shard '{b}'"}, status_code=404)

        try:
            comparison = compare_shards(_build_dashboard(left), _build_dashboard(right))
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=500)
        return JSONResponse(comparison)