"""Snapshot version endpoints: pairwise diff + chronological change log.

Snapshots are the productized replacement for a hand-written build log:

- ``GET /api/snapshots/diff?from=<id>&to=<id>`` — structured change log
  between any two completed snapshots of the same shard (``after − before``
  deltas, deterministic ordering). Unknown snapshot → 404; cross-shard,
  missing params, or an unfinished version → 422.
- ``GET /api/shards/{key}/changelog`` — every completed snapshot of a shard
  in chronological order (oldest first), each carrying its diff against the
  previous version and a compact metric summary, so a world's history reads
  like a release log. Unknown shard → 404.

Identical versions diff to zero entries with ``identical: true``; no-data
metrics diff to null deltas, never invented numbers.
"""

from __future__ import annotations

import json

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .db import db
from .engine.snapshotdiff import diff_snapshots

MAX_CHANGELOG_VERSIONS = 200

_SUMMARY_METRICS = ("faucet_total", "sink_total", "net_total", "inflation_index", "sink_to_faucet_ratio")


def _version_summary(row) -> dict:
    """Compact version metadata (no bulky resources payload)."""
    out = {
        "id": row["id"],
        "name": row["name"],
        "status": row["status"],
        "start": row["start"],
        "end": row["end"],
        "bucket_size": row["bucket_size"],
        "created_at": row["created_at"],
        "error": row["error"],
    }
    if row["perturbations"]:
        out["perturbations"] = json.loads(row["perturbations"])
    if row["result"]:
        result = json.loads(row["result"])
        out["metrics"] = {key: result.get(key) for key in _SUMMARY_METRICS}
        out["dead_count"] = len(result.get("dead") or [])
    return out


def _parse_id(raw: object, label: str) -> int | JSONResponse:
    try:
        value = int(str(raw))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return JSONResponse({"detail": f"{label} must be a snapshot id (integer)"}, status_code=422)
    return value


def register_snapshot_routes(app: FastAPI) -> None:
    @app.get("/api/snapshots/diff")
    def snapshot_diff(request: Request):
        raw_from = request.query_params.get("from")
        raw_to = request.query_params.get("to")
        if raw_from is None or raw_to is None:
            return JSONResponse({"detail": "from and to query params are required"}, status_code=422)
        from_id = _parse_id(raw_from, "from")
        to_id = _parse_id(raw_to, "to")
        if isinstance(from_id, JSONResponse):
            return from_id
        if isinstance(to_id, JSONResponse):
            return to_id

        sql = (
            "SELECT sn.id, sn.shard_id, sn.name, sn.status, sn.start, sn.end, sn.bucket_size, "
            "sn.result, sn.error, sn.perturbations, sn.created_at, s.key AS shard "
            "FROM snapshots sn JOIN shards s ON s.id = sn.shard_id WHERE sn.id IN (?, ?)"
        )
        with db() as con:
            rows = {row["id"]: row for row in con.execute(sql, (from_id, to_id))}

        for snapshot_id, label in ((from_id, "from"), (to_id, "to")):
            if snapshot_id not in rows:
                return JSONResponse({"detail": f"unknown snapshot {snapshot_id} ({label})"}, status_code=404)
        before_row, after_row = rows[from_id], rows[to_id]
        if before_row["shard_id"] != after_row["shard_id"]:
            return JSONResponse({"detail": "snapshots belong to different shards"}, status_code=422)
        for row, label in ((before_row, "from"), (after_row, "to")):
            if row["status"] != "done" or not row["result"]:
                return JSONResponse(
                    {"detail": f"snapshot {row['id']} ({label}) is not a completed version (status: done required)"},
                    status_code=422,
                )

        diff = diff_snapshots(json.loads(before_row["result"]), json.loads(after_row["result"]))
        return JSONResponse({"from": _version_summary(before_row), "to": _version_summary(after_row), "diff": diff})

    @app.get("/api/shards/{key}/changelog")
    def shard_changelog(key: str):
        with db() as con:
            shard = con.execute(
                "SELECT id, key, name, description FROM shards WHERE key = ?", (key.strip(),)
            ).fetchone()
            if shard is None:
                return JSONResponse({"detail": f"unknown shard '{key}'"}, status_code=404)
            rows = con.execute(
                "SELECT sn.id, sn.name, sn.status, sn.start, sn.end, sn.bucket_size, sn.result, "
                "sn.error, sn.perturbations, sn.created_at FROM snapshots sn "
                "WHERE sn.shard_id = ? AND sn.status = 'done' AND sn.result IS NOT NULL "
                "ORDER BY sn.id ASC LIMIT ?",
                (shard["id"], MAX_CHANGELOG_VERSIONS),
            ).fetchall()

        versions: list[dict] = []
        previous = None  # sqlite3.Row of the prior version (None for the first)
        for row in rows:
            version = _version_summary(row)
            if previous is None:
                version["changes"] = None
                version["note"] = "Initial version — no earlier snapshot to compare."
            else:
                version["changes"] = diff_snapshots(json.loads(previous["result"]), json.loads(row["result"]))
                version["note"] = (
                    f"Identical to version #{previous['id']}"
                    if version["changes"]["identical"]
                    else f"Compared against version #{previous['id']}"
                )
            versions.append(version)
            previous = row
        return JSONResponse({"shard": dict(shard), "versions": versions})