"""Balance metrics endpoint.

``POST /api/metrics/balance`` takes ``{flows: [...], resources?: [...],
bucket_size?}`` — the same shape the flow engine consumes — and returns the
balance metric set: inflation index, sink/faucet ratio, per-resource velocity
and status, and dead-resource detection. Malformed input is rejected with 422
and a clear message; worlds with no creation report explicit ``null`` ratios
rather than crashing or inventing numbers.
"""

from __future__ import annotations

import json
from dataclasses import asdict

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .engine.flows import accumulate
from .engine.metrics import balance_metrics
from .routes import _read_limited

DEFAULT_BUCKET_SIZE = 60.0
MAX_FLOWS = 5000


def register_metrics_routes(app: FastAPI) -> None:
    @app.post("/api/metrics/balance")
    async def post_balance(request: Request):
        body = await _read_limited(request)
        if body is None:
            return JSONResponse({"detail": "payload too large"}, status_code=413)
        try:
            payload = json.loads(body or b"null")
        except json.JSONDecodeError as exc:
            return JSONResponse({"detail": f"invalid JSON: {exc.msg}"}, status_code=422)

        if not isinstance(payload, dict):
            return JSONResponse(
                {"detail": "expected {flows: [...], resources?: [...], bucket_size?}"},
                status_code=422,
            )
        flows = payload.get("flows")
        if not isinstance(flows, list):
            return JSONResponse({"detail": "flows must be a list"}, status_code=422)
        if len(flows) > MAX_FLOWS:
            return JSONResponse({"detail": f"too many flows (max {MAX_FLOWS})"}, status_code=413)

        resources = payload.get("resources")
        if resources is not None and not isinstance(resources, list):
            return JSONResponse({"detail": "resources must be a list of resource keys"}, status_code=422)

        bucket_size = payload.get("bucket_size", DEFAULT_BUCKET_SIZE)
        try:
            accumulation = accumulate(flows, bucket_size, resources=resources)
            metrics = balance_metrics(accumulation)
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=422)
        except TypeError as exc:
            return JSONResponse({"detail": f"invalid bucket_size: {exc}"}, status_code=422)

        return JSONResponse(
            {
                "faucet_total": metrics.faucet_total,
                "sink_total": metrics.sink_total,
                "net_total": metrics.net_total,
                "inflation_index": metrics.inflation_index,
                "sink_to_faucet_ratio": metrics.sink_to_faucet_ratio,
                "duration": metrics.duration,
                "bucket_size": accumulation.bucket_size,
                "dead": list(metrics.dead),
                "resources": [asdict(row) for row in metrics.resources],
            }
        )