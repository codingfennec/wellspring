"""Unit tests for the event ingest pipeline (no HTTP).

Covers validation of the minimal schema, per-row error isolation, CSV
parsing, default-shard creation, and batch accounting against a temp DB.
"""

import pytest

from backend.db import connect, migrate_up
from backend.ingest import (
    IngestError,
    ingest_csv,
    ingest_json_rows,
    normalize_timestamp,
    validate_row,
)


@pytest.fixture()
def con(tmp_path):
    path = tmp_path / "ingest.db"
    migrate_up(path)
    connection = connect(path)
    shard_id = connection.execute(
        "INSERT INTO shards (key, name) VALUES ('emberfall', 'Emberfall Reach')"
    ).lastrowid
    for key, name in [("iron_ore", "Iron Ore"), ("bread", "Bread")]:
        connection.execute(
            "INSERT INTO resources (shard_id, key, name, category, unit) VALUES (?, ?, ?, 'raw', 'unit')",
            (shard_id, key, name),
        )
    yield connection
    connection.close()


def test_normalize_timestamp_accepts_iso_and_epoch():
    assert normalize_timestamp("2026-01-15T08:30:00Z")[0] == "2026-01-15 08:30:00"
    assert normalize_timestamp(1_768_465_800)[0] == "2026-01-15 08:30:00"
    assert normalize_timestamp("garbage")[0] is None
    assert normalize_timestamp("")[0] is None


def test_validate_row_reports_every_bad_field_at_once():
    resource_ids = {"iron_ore": 1}
    row, errors = validate_row(
        {"timestamp": "nope", "actor": "", "resource": "ghost", "delta": 0}, resource_ids, 7
    )
    assert row is None
    assert {e["field"] for e in errors} == {"timestamp", "actor", "resource", "delta"}
    assert all(e["line"] == 7 for e in errors)


def test_valid_json_batch_persists_and_is_queryable(con):
    summary = ingest_json_rows(
        con,
        "emberfall",
        [{"timestamp": "2026-01-15T08:30:00Z", "actor": "guild", "resource": "iron_ore", "delta": 12, "reason": "shipment"}],
    )
    assert summary["inserted"] == 1
    assert summary["errors"] == []
    row = con.execute(
        "SELECT delta, actor, note, timestamp, kind, source, tick FROM events"
    ).fetchone()
    assert dict(row) == {
        "delta": 12.0, "actor": "guild", "note": "shipment",
        "timestamp": "2026-01-15 08:30:00", "kind": "adjust", "source": "json", "tick": None,
    }


def test_bad_rows_do_not_abort_the_batch(con):
    summary = ingest_json_rows(
        con,
        "emberfall",
        [
            {"timestamp": "2026-01-15T08:00:00Z", "actor": "mine", "resource": "iron_ore", "delta": 10},
            {"timestamp": "bad", "actor": "mine", "resource": "iron_ore", "delta": 5},
            {"timestamp": "2026-01-15T09:00:00Z", "actor": "", "resource": "ghost", "delta": 0},
        ],
    )
    assert summary["received"] == 3
    assert summary["inserted"] == 1
    assert len(summary["errors"]) == 4
    assert {e["line"] for e in summary["errors"]} == {2, 3}


def test_unknown_shard_is_rejected(con):
    with pytest.raises(IngestError) as exc:
        ingest_json_rows(con, "nope", [{"timestamp": 0, "actor": "a", "resource": "iron_ore", "delta": 1}])
    assert exc.value.status == 404


def test_default_shard_is_created_when_unspecified(con):
    summary = ingest_json_rows(
        con, None, [{"timestamp": "2026-01-15T08:00:00Z", "actor": "probe", "resource": "ghost", "delta": 1}]
    )
    assert summary["shard"] == "default"
    keys = [r["key"] for r in con.execute("SELECT key FROM shards")]
    assert "default" in keys


def test_csv_per_line_errors_and_batch_continues(con):
    text = (
        "timestamp,actor,resource,delta,reason\n"
        "2026-01-15T08:00:00Z,mine,iron_ore,10,shipment\n"
        "not-a-time,mine,iron_ore,4,broken\n"
        "2026-01-15T09:00:00Z,mine,bread,-3,consumed\n"
    )
    summary = ingest_csv(con, "emberfall", text, filename="flows.csv")
    assert summary["received"] == 3
    assert summary["inserted"] == 2
    assert summary["errors"] == [{"line": 2, "field": "timestamp", "message": "timestamp must be ISO-8601 or epoch seconds"}]
    assert summary["source"] == "csv"
    assert summary["filename"] == "flows.csv"


def test_csv_missing_header_columns_is_rejected(con):
    with pytest.raises(IngestError):
        ingest_csv(con, "emberfall", "timestamp,actor,delta\n2026-01-15T08:00:00Z,mine,3\n")


def test_imports_batch_row_recorded(con):
    ingest_json_rows(con, "emberfall", [{"timestamp": 0, "actor": "a", "resource": "bread", "delta": 1}])
    row = con.execute("SELECT source, total_rows, inserted_rows, error_count FROM imports").fetchone()
    assert dict(row) == {"source": "json", "total_rows": 1, "inserted_rows": 1, "error_count": 0}