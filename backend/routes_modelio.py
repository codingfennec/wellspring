"""HTTP routes for model export and import.

- ``GET  /api/shards/{key}/export?format=json|yaml`` downloads the shard's
  full model as a JSON or YAML file (attachment disposition). Unknown shard →
  404, unknown format → 422. Reads are open to every session.
- ``POST /api/models/import`` takes ``{format, text, shard_key?}``, validates
  strictly, and lands the model in a fresh shard (editor-only: 401 without a
  session, 403 for viewers). Malformed documents → 422 with the validation
  message(s); an existing target key → 409.

Bodies are capped at MAX_BODY_BYTES before parsing so a huge payload never
reaches the parser.
"""

from __future__ import annotations

import json

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse

from .auth import require_editor
from .db import db
from .ingest import MAX_BODY_BYTES
from .modelio import FORMATS, ModelError, export_model, import_model, parse_model, render


def register_model_routes(app: FastAPI) -> None:
    editor = [Depends(require_editor)]

    @app.get("/api/shards/{shard_key}/export")
    def export(shard_key: str, format: str = "json"):
        fmt = (format or "json").strip().lower()
        if fmt not in FORMATS:
            return JSONResponse(
                {"detail": f"format must be one of {', '.join(FORMATS)}"}, status_code=422
            )
        with db() as con:
            try:
                model = export_model(con, shard_key)
                text = render(model, fmt)
            except ModelError as exc:
                return JSONResponse({"detail": str(exc)}, status_code=exc.status)
        media_type = "application/json" if fmt == "json" else "application/yaml"
        extension = "yaml" if fmt == "yaml" else "json"
        filename = f"{shard_key}_model.{extension}"
        return Response(
            content=text,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.post("/api/models/import", dependencies=editor)
    async def import_body(request: Request):
        body = await request.body()
        if len(body) > MAX_BODY_BYTES:
            return JSONResponse({"detail": f"payload exceeds {MAX_BODY_BYTES} bytes"}, status_code=413)
        try:
            payload = json.loads(body or b"null")
        except json.JSONDecodeError as exc:
            return JSONResponse({"detail": f"invalid JSON body: {exc.msg}"}, status_code=422)
        if not isinstance(payload, dict):
            return JSONResponse(
                {"detail": "expected {format, text, shard_key?}"}, status_code=422
            )

        fmt = payload.get("format")
        text = payload.get("text")
        if not isinstance(fmt, str) or fmt.strip().lower() not in FORMATS:
            return JSONResponse(
                {"detail": f"format must be one of {', '.join(FORMATS)}"}, status_code=422
            )
        if not isinstance(text, str) or not text.strip():
            return JSONResponse({"detail": "text is required and must be a non-empty string"}, status_code=422)

        try:
            model = parse_model(text, fmt.strip().lower())
        except ModelError as exc:
            return JSONResponse({"detail": str(exc), "errors": exc.errors}, status_code=exc.status)

        target = payload.get("shard_key")
        if target is not None and (not isinstance(target, str) or not target.strip()):
            return JSONResponse({"detail": "shard_key must be a non-empty string when provided"}, status_code=422)

        with db() as con:
            try:
                summary = import_model(con, model, target_key=target.strip() if isinstance(target, str) else None)
            except ModelError as exc:
                return JSONResponse({"detail": str(exc), "errors": exc.errors}, status_code=exc.status)
        return JSONResponse(summary)