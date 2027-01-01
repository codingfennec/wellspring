"""HTTP routes for event ingest and querying.

- ``POST /api/events``      JSON body: a list of events, or ``{events, shard}``.
- ``POST /api/events/csv``  multipart file upload, or raw ``text/csv`` body.
- ``GET  /api/events``      query persisted events (shard/resource filters).

Both POST endpoints are editor-only (``require_editor``: 401 without a valid
session, 403 for viewers). Payloads above MAX_BODY_BYTES are rejected with 413
before parsing; row-level problems are reported per line without aborting the
batch.
"""

from __future__ import annotations

import json

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from .auth import require_editor
from .db import db
from .ingest import IngestError, MAX_BODY_BYTES, ingest_csv, ingest_json_rows


async def _read_limited(request: Request) -> bytes | None:
    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        return None
    return body


def _json_summary(summary: dict) -> JSONResponse:
    return JSONResponse(summary, status_code=200)


def register_event_routes(app: FastAPI) -> None:
    # Writes are editor-only: missing session → 401, viewer → 403.
    editor = [Depends(require_editor)]

    @app.post("/api/events", dependencies=editor)
    async def post_events(request: Request):
        body = await _read_limited(request)
        if body is None:
            return JSONResponse({"detail": f"payload exceeds {MAX_BODY_BYTES} bytes"}, status_code=413)
        try:
            payload = json.loads(body or b"null")
        except json.JSONDecodeError as exc:
            return JSONResponse({"detail": f"invalid JSON: {exc.msg}"}, status_code=422)

        shard_key = None
        if isinstance(payload, dict):
            shard_key = payload.get("shard")
            items = payload.get("events")
        else:
            items = payload
        if not isinstance(items, list):
            return JSONResponse(
                {"detail": "expected a JSON array of events or {events: [...], shard?}"}, status_code=422
            )
        if not items:
            return JSONResponse({"detail": "no events provided"}, status_code=422)
        if len(items) > 5000:
            return JSONResponse({"detail": "batch exceeds 5000 events"}, status_code=413)


        with db() as con:
            try:
                summary = ingest_json_rows(con, shard_key, items)
            except IngestError as exc:
                return JSONResponse({"detail": str(exc)}, status_code=exc.status)
        return _json_summary(summary)

    @app.post("/api/events/csv", dependencies=editor)
    async def post_events_csv(request: Request):
        content_type = request.headers.get("content-type", "")
        filename = ""
        if content_type.startswith("multipart/form-data"):
            form = await request.form()
            upload = form.get("file")
            if upload is None:
                return JSONResponse({"detail": "missing 'file' field"}, status_code=422)
            body = await upload.read()
            filename = getattr(upload, "filename", "") or ""
            shard_key = form.get("shard") or None
        else:
            body = await _read_limited(request)
            if body is None:
                return JSONResponse({"detail": f"payload exceeds {MAX_BODY_BYTES} bytes"}, status_code=413)
            shard_key = request.query_params.get("shard")

        if len(body) > MAX_BODY_BYTES:
            return JSONResponse({"detail": f"payload exceeds {MAX_BODY_BYTES} bytes"}, status_code=413)
        text = body.decode("utf-8-sig", errors="replace")


        with db() as con:
            try:
                summary = ingest_csv(con, shard_key, text, filename=filename)
            except IngestError as exc:
                return JSONResponse({"detail": str(exc)}, status_code=exc.status)
        return _json_summary(summary)

    @app.get("/api/events")
    def list_events(shard: str | None = None, resource: str | None = None, limit: int = 100):
        limit = max(1, min(limit, 500))
        clauses: list[str] = []
        params: list = []
        if shard:
            clauses.append("s.key = ?")
            params.append(shard)
        if resource:
            clauses.append("r.key = ?")
            params.append(resource)
        params.append(limit)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            "SELECT e.id, s.key AS shard, e.timestamp, e.actor, r.key AS resource, r.name AS resource_name, "
            "r.unit, e.delta, e.note AS reason, e.kind, e.tick, e.source, e.created_at "
            "FROM events e JOIN shards s ON s.id = e.shard_id JOIN resources r ON r.id = e.resource_id "
            f"{where} ORDER BY e.id DESC LIMIT ?"
        )

        with db() as con:
            rows = [dict(row) for row in con.execute(sql, params)]
        return JSONResponse({"events": rows, "limit": limit})