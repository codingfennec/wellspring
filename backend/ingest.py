"""Event ingest: validate and persist CSV/JSON event rows.

The minimal event schema is ``timestamp, actor, resource, delta, reason``.
Rows are validated independently: one malformed row never aborts the batch —
it is reported with its line number and field, and every valid row still
lands. Timestamps accept ISO-8601 or epoch seconds and normalize to UTC.

Imported events persist with ``kind='adjust'``, a NULL ``tick`` (they are
timestamp-driven), and the ingest ``source`` ('json' or 'csv'); each batch
gets one row in ``imports``.
"""

from __future__ import annotations

import csv
import io
import math
from datetime import datetime, timezone

MAX_ROWS = 5000
MAX_BODY_BYTES = 1_000_000
REQUIRED_CSV_COLUMNS = ("timestamp", "actor", "resource", "delta")

DEFAULT_SHARD_KEY = "default"
DEFAULT_SHARD_NAME = "Default Shard"


class IngestError(Exception):
    """Payload-level failure (unknown shard, bad CSV header, empty body)."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def normalize_timestamp(value: object) -> tuple[str | None, str | None]:
    """Return (iso_utc, None) on success or (None, error message)."""
    if isinstance(value, bool) or value is None:
        return None, "timestamp is required"
    if isinstance(value, (int, float)):
        try:
            dt = datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None, "timestamp is not a valid epoch seconds value"
        return dt.strftime("%Y-%m-%d %H:%M:%S"), None
    text = str(value).strip()
    if not text:
        return None, "timestamp is required"
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        # Fall back to epoch-seconds-as-string.
        try:
            dt = datetime.fromtimestamp(float(text), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None, "timestamp must be ISO-8601 or epoch seconds"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), None


def validate_row(raw: dict, resource_ids: dict[str, int], line: int) -> tuple[dict | None, list[dict]]:
    """Validate one raw row against the minimal schema.

    Returns (row, []) on success, where row is ready for insertion, or
    (None, errors) with field-level messages tagged by line number.
    """
    errors: list[dict] = []
    if not isinstance(raw, dict):
        return None, [{"line": line, "field": "row", "message": "event must be an object"}]

    timestamp, err = normalize_timestamp(raw.get("timestamp"))
    if err:
        errors.append({"line": line, "field": "timestamp", "message": err})

    actor = raw.get("actor")
    actor = actor.strip() if isinstance(actor, str) else ""
    if not actor:
        errors.append({"line": line, "field": "actor", "message": "actor is required"})
    elif len(actor) > 120:
        errors.append({"line": line, "field": "actor", "message": "actor exceeds 120 characters"})

    resource = raw.get("resource")
    resource = resource.strip() if isinstance(resource, str) else ""
    if not resource:
        errors.append({"line": line, "field": "resource", "message": "resource is required"})
    elif resource not in resource_ids:
        errors.append({"line": line, "field": "resource", "message": f"unknown resource '{resource}'"})

    delta = raw.get("delta")
    if isinstance(delta, bool) or not isinstance(delta, (int, float, str)):
        errors.append({"line": line, "field": "delta", "message": "delta must be a number"})
    else:
        try:
            delta_value = float(delta)
        except ValueError:
            delta_value = math.nan
        if not math.isfinite(delta_value):
            errors.append({"line": line, "field": "delta", "message": "delta must be finite"})
        elif delta_value == 0:
            errors.append({"line": line, "field": "delta", "message": "delta must be non-zero"})
        else:
            delta = delta_value

    reason = raw.get("reason", "")
    if reason is None:
        reason = ""
    if not isinstance(reason, str):
        errors.append({"line": line, "field": "reason", "message": "reason must be a string"})
        reason = ""

    if errors:
        return None, errors
    return {"timestamp": timestamp, "resource_id": resource_ids[resource], "delta": delta, "actor": actor, "reason": reason}, []


def resolve_shard(con, shard_key: str | None) -> tuple[int, str]:
    """Resolve (or create) the target shard; unknown explicit keys are 404s."""
    if shard_key:
        row = con.execute("SELECT id FROM shards WHERE key = ?", (shard_key.strip(),)).fetchone()
        if row is None:
            raise IngestError(f"unknown shard '{shard_key}'", status=404)
        return row["id"], shard_key.strip()
    row = con.execute("SELECT id FROM shards WHERE key = ?", (DEFAULT_SHARD_KEY,)).fetchone()
    if row is not None:
        return row["id"], DEFAULT_SHARD_KEY
    shard_id = con.execute(
        "INSERT INTO shards (key, name, description) VALUES (?, ?, ?)",
        (DEFAULT_SHARD_KEY, DEFAULT_SHARD_NAME, "Auto-created shard for event ingest."),
    ).lastrowid
    return shard_id, DEFAULT_SHARD_KEY


def resource_index(con, shard_id: int) -> dict[str, int]:
    return {row["key"]: row["id"] for row in con.execute("SELECT id, key FROM resources WHERE shard_id = ?", (shard_id,))}


def ingest_batch(con, shard_id: int, shard_key: str, rows: list[dict], errors: list[dict], source: str, filename: str = "") -> dict:
    """Insert every valid row in one transaction and record the batch."""
    received = len(rows) + len({e["line"] for e in errors})
    inserted = 0
    con.execute("BEGIN")
    try:
        for row in rows:
            con.execute(
                "INSERT INTO events (shard_id, kind, resource_id, delta, actor, note, timestamp, source) "
                "VALUES (?, 'adjust', ?, ?, ?, ?, ?, ?)",
                (shard_id, row["resource_id"], row["delta"], row["actor"], row["reason"], row["timestamp"], source),
            )
            inserted += 1
        batch_id = con.execute(
            "INSERT INTO imports (shard_id, source, filename, total_rows, inserted_rows, error_count) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (shard_id, source, filename, received, inserted, len(errors)),
        ).lastrowid
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return {
        "batch_id": batch_id,
        "source": source,
        "shard": shard_key,
        "filename": filename,
        "received": received,
        "inserted": inserted,
        "errors": errors,
    }


def ingest_json_rows(con, shard_key: str | None, items: list, source: str = "json") -> dict:
    """Validate and persist a list of raw event dicts (already JSON-decoded)."""
    shard_id, shard_key = resolve_shard(con, shard_key)
    resource_ids = resource_index(con, shard_id)
    rows: list[dict] = []
    errors: list[dict] = []
    for index, item in enumerate(items):
        row, row_errors = validate_row(item, resource_ids, index + 1)
        if row is None:
            errors.extend(row_errors)
        else:
            rows.append(row)
    return ingest_batch(con, shard_id, shard_key, rows, errors, source)


def parse_csv(text: str) -> list[dict]:
    """Decode CSV text into raw row dicts; raises IngestError on bad headers."""
    if not text.strip():
        raise IngestError("CSV body is empty")
    reader = csv.DictReader(io.StringIO(text))
    header = [name.strip().lower() for name in (reader.fieldnames or [])]
    missing = [name for name in REQUIRED_CSV_COLUMNS if name not in header]
    if missing:
        raise IngestError(f"CSV header is missing required column(s): {', '.join(missing)}")
    items: list[dict] = []
    for raw in reader:
        items.append({(key or "").strip().lower(): value for key, value in raw.items() if key})
        if len(items) > MAX_ROWS:
            raise IngestError(f"CSV exceeds {MAX_ROWS} rows", status=413)
    if not items:
        raise IngestError("CSV has a header but no data rows")
    return items


def ingest_csv(con, shard_key: str | None, text: str, filename: str = "") -> dict:
    items = parse_csv(text)
    shard_id, shard_key = resolve_shard(con, shard_key)
    resource_ids = resource_index(con, shard_id)
    rows: list[dict] = []
    errors: list[dict] = []
    for index, item in enumerate(items):
        row, row_errors = validate_row(item, resource_ids, index + 1)
        if row is None:
            errors.extend(row_errors)
        else:
            rows.append(row)
    return ingest_batch(con, shard_id, shard_key, rows, errors, "csv", filename=filename)