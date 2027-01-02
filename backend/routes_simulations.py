"""Simulation endpoints: trigger a run, poll its status, read snapshots.

- ``GET /api/shards``            list shards with model/event counts.
- ``POST /api/simulations``      queue a run over a shard's time range and
  persist a ``running`` snapshot; the engine executes in the background.
  Optional ``perturbations`` (faucet/sink/recipe key → positive multiplier)
  scale the model before the run, and optional ``baseline`` (snapshot id)
  makes the worker diff the result against that stored snapshot.
- ``GET /api/simulations/{id}``  poll one snapshot (status + result/error).
- ``GET /api/simulations``       list snapshots (shard filter), without the
  bulky result payload.

Failures are structured: unknown shard → 404, malformed input or an invalid
baseline reference → 422, and a run that throws mid-flight is persisted as
``status: failed`` with the error message instead of vanishing. ``POST
/api/simulations`` is editor-only (``require_editor``: 401 without a valid
session, 403 for viewers); the GET endpoints stay open so viewers can watch.
"""

from __future__ import annotations

import json
from dataclasses import asdict

from fastapi import BackgroundTasks, Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from .auth import require_editor
from .db import db
from .engine.counterfactual import apply_perturbations, diff_results, parse_perturbations
from .engine.simulate import run_simulation
from .routes import _read_limited

DEFAULT_BUCKET_SIZE = 60.0
MAX_NAME_LEN = 120
MAX_EVENTS = 20000


def _snapshot_json(row, *, with_result: bool) -> dict:
    out = {
        "id": row["id"],
        "shard": row["shard"],
        "name": row["name"],
        "status": row["status"],
        "start": row["start"],
        "end": row["end"],
        "bucket_size": row["bucket_size"],
        "error": row["error"],
        "baseline_id": row["baseline_id"],
        "created_at": row["created_at"],
    }
    if row["perturbations"]:
        out["perturbations"] = json.loads(row["perturbations"])
    if with_result and row["result"]:
        out["result"] = json.loads(row["result"])
    return out


def _run_simulation(snapshot_id: int) -> None:
    """Background worker: execute the engine and persist the outcome."""
    with db() as con:
        row = con.execute(
            "SELECT shard_id, start, end, bucket_size, perturbations, baseline_id "
            "FROM snapshots WHERE id = ?",
            (snapshot_id,),
        ).fetchone()
        if row is None:
            return
        shard_id = row["shard_id"]
        try:
            resources = [r["key"] for r in con.execute(
                "SELECT key FROM resources WHERE shard_id = ? ORDER BY key", (shard_id,))]
            faucets = [dict(r) for r in con.execute(
                "SELECT f.key, r.key AS resource, f.rate FROM faucets f "
                "JOIN resources r ON r.id = f.resource_id WHERE f.shard_id = ?", (shard_id,))]
            sinks = [dict(r) for r in con.execute(
                "SELECT s.key, r.key AS resource, s.rate FROM sinks s "
                "JOIN resources r ON r.id = s.resource_id WHERE s.shard_id = ?", (shard_id,))]
            events = [dict(r) for r in con.execute(
                "SELECT r.key AS resource, e.delta, e.timestamp, e.actor FROM events e "
                "JOIN resources r ON r.id = e.resource_id WHERE e.shard_id = ? "
                "ORDER BY e.id LIMIT ?", (shard_id, MAX_EVENTS))]

            # Counterfactual: scale a *copy* of the model, never the stored rows.
            if row["perturbations"]:
                perturbations = parse_perturbations(json.loads(row["perturbations"]))
                faucets, sinks, events = apply_perturbations(faucets, sinks, events, perturbations)

            result = run_simulation(
                resources, faucets, sinks, events,
                row["start"], row["end"], row["bucket_size"],
            )
            payload = {
                "faucet_total": result.metrics.faucet_total,
                "sink_total": result.metrics.sink_total,
                "net_total": result.metrics.net_total,
                "inflation_index": result.metrics.inflation_index,
                "sink_to_faucet_ratio": result.metrics.sink_to_faucet_ratio,
                "duration": result.metrics.duration,
                "bucket_size": result.accumulation.bucket_size,
                "conservation": result.conservation,
                "events_applied": result.events_applied,
                "events_skipped": result.events_skipped,
                "dead": list(result.metrics.dead),
                "resources": [asdict(row) for row in result.metrics.resources],
            }
            # Counterfactual diff against the stored baseline snapshot.
            if row["baseline_id"] is not None:
                baseline_row = con.execute(
                    "SELECT result FROM snapshots WHERE id = ?", (row["baseline_id"],)
                ).fetchone()
                if baseline_row is not None and baseline_row["result"]:
                    payload["baseline_id"] = row["baseline_id"]
                    payload["diff"] = diff_results(json.loads(baseline_row["result"]), payload)
            con.execute(
                "UPDATE snapshots SET status = 'done', result = ?, error = NULL WHERE id = ?",
                (json.dumps(payload), snapshot_id),
            )
        except Exception as exc:  # structured failure, never a lost snapshot
            con.execute(
                "UPDATE snapshots SET status = 'failed', error = ? WHERE id = ?",
                (str(exc), snapshot_id),
            )


def register_simulation_routes(app: FastAPI) -> None:
    @app.get("/api/shards")
    def list_shards():
        sql = (
            "SELECT s.id, s.key, s.name, s.description, s.created_at, "
            "(SELECT COUNT(*) FROM resources r WHERE r.shard_id = s.id) AS resources, "
            "(SELECT COUNT(*) FROM faucets f WHERE f.shard_id = s.id) AS faucets, "
            "(SELECT COUNT(*) FROM sinks sk WHERE sk.shard_id = s.id) AS sinks, "
            "(SELECT COUNT(*) FROM events e WHERE e.shard_id = s.id) AS events "
            "FROM shards s ORDER BY s.key"
        )
        with db() as con:
            rows = [dict(row) for row in con.execute(sql)]
        return JSONResponse({"shards": rows})

    # Simulation runs persist snapshots: editor-only (401/403 for viewers).
    @app.post("/api/simulations", dependencies=[Depends(require_editor)])
    async def create_simulation(request: Request, background_tasks: BackgroundTasks):
        body = await _read_limited(request)
        if body is None:
            return JSONResponse({"detail": "payload too large"}, status_code=413)
        try:
            payload = json.loads(body or b"null")
        except json.JSONDecodeError as exc:
            return JSONResponse({"detail": f"invalid JSON: {exc.msg}"}, status_code=422)
        if not isinstance(payload, dict):
            return JSONResponse({"detail": "expected {shard, start, end, name?, bucket_size?}"},
                                status_code=422)

        shard_key = payload.get("shard")
        if not isinstance(shard_key, str) or not shard_key.strip():
            return JSONResponse({"detail": "shard is required (shard key string)"}, status_code=422)
        shard_key = shard_key.strip()

        start, end, bucket_size = payload.get("start"), payload.get("end"), payload.get("bucket_size", DEFAULT_BUCKET_SIZE)
        if isinstance(start, bool) or not isinstance(start, (int, float)):
            return JSONResponse({"detail": "start must be epoch seconds (number)"}, status_code=422)
        if isinstance(end, bool) or not isinstance(end, (int, float)):
            return JSONResponse({"detail": "end must be epoch seconds (number)"}, status_code=422)
        if float(end) <= float(start):
            return JSONResponse({"detail": "end must be after start"}, status_code=422)
        if isinstance(bucket_size, bool) or not isinstance(bucket_size, (int, float)) or bucket_size <= 0:
            return JSONResponse({"detail": "bucket_size must be a positive number of seconds"}, status_code=422)

        name = payload.get("name")
        if name is None:
            name = f"{shard_key} {int(float(start))}–{int(float(end))}"
        if not isinstance(name, str) or not name.strip():
            return JSONResponse({"detail": f"name must be a non-empty string (max {MAX_NAME_LEN})"}, status_code=422)
        name = name.strip()[:MAX_NAME_LEN]

        # Counterfactual knobs: optional positive multipliers per faucet/sink/recipe.
        perturbations_json = None
        if payload.get("perturbations") is not None:
            try:
                perturbations = parse_perturbations(payload["perturbations"])
            except ValueError as exc:
                return JSONResponse({"detail": str(exc)}, status_code=422)
            if perturbations.empty:
                return JSONResponse(
                    {"detail": "perturbations must include at least one faucet, sink, or recipe multiplier"},
                    status_code=422,
                )
            perturbations_json = json.dumps(perturbations.as_dict())

        # Optional baseline: the stored snapshot this run diffs against.
        baseline_id = payload.get("baseline")
        with db() as con:
            shard = con.execute("SELECT id FROM shards WHERE key = ?", (shard_key,)).fetchone()
            if shard is None:
                return JSONResponse({"detail": f"unknown shard '{shard_key}'"}, status_code=404)
            if baseline_id is not None:
                if isinstance(baseline_id, bool) or not isinstance(baseline_id, int):
                    return JSONResponse({"detail": "baseline must be a snapshot id (integer)"}, status_code=422)
                baseline = con.execute(
                    "SELECT shard_id, status FROM snapshots WHERE id = ?", (baseline_id,)
                ).fetchone()
                if baseline is None:
                    return JSONResponse({"detail": f"unknown baseline simulation {baseline_id}"}, status_code=404)
                if baseline["shard_id"] != shard["id"]:
                    return JSONResponse({"detail": "baseline simulation belongs to a different shard"}, status_code=422)
                if baseline["status"] != "done":
                    return JSONResponse({"detail": "baseline simulation is not complete (status: done required)"},
                                        status_code=422)
            snapshot_id = con.execute(
                "INSERT INTO snapshots (shard_id, name, status, start, end, bucket_size, "
                "perturbations, baseline_id) VALUES (?, ?, 'running', ?, ?, ?, ?, ?)",
                (shard["id"], name, float(start), float(end), float(bucket_size),
                 perturbations_json, baseline_id),
            ).lastrowid
        background_tasks.add_task(_run_simulation, snapshot_id)
        return JSONResponse(
            {"id": snapshot_id, "shard": shard_key, "name": name, "status": "running"},
            status_code=202,
        )

    @app.get("/api/simulations")
    def list_simulations(shard: str | None = None, limit: int = 20):
        limit = max(1, min(limit, 100))
        clauses: list[str] = []
        params: list = []
        if shard:
            clauses.append("s.key = ?")
            params.append(shard)
        params.append(limit)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            "SELECT sn.id, s.key AS shard, sn.name, sn.status, sn.start, sn.end, "
            "sn.bucket_size, sn.error, sn.baseline_id, sn.perturbations, sn.created_at "
            "FROM snapshots sn "
            f"JOIN shards s ON s.id = sn.shard_id {where} ORDER BY sn.id DESC LIMIT ?"
        )
        with db() as con:
            rows = [_snapshot_json(row, with_result=False)
                    for row in con.execute(sql, params)]
        return JSONResponse({"simulations": rows, "limit": limit})

    @app.get("/api/simulations/{snapshot_id}")
    def get_simulation(snapshot_id: int):
        with db() as con:
            row = con.execute(
                "SELECT sn.id, s.key AS shard, sn.name, sn.status, sn.start, sn.end, "
                "sn.bucket_size, sn.result, sn.error, sn.baseline_id, sn.perturbations, sn.created_at "
                "FROM snapshots sn JOIN shards s ON s.id = sn.shard_id WHERE sn.id = ?",
                (snapshot_id,),
            ).fetchone()
        if row is None:
            return JSONResponse({"detail": f"unknown simulation {snapshot_id}"}, status_code=404)
        return JSONResponse(_snapshot_json(row, with_result=True))