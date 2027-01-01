"""API integration tests for event ingest: valid, invalid, empty, oversized."""

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("WELLSPRING_DB_DIR", str(tmp_path / "data"))
    import importlib

    import backend.db as db_mod
    import backend.paths as paths_mod

    importlib.reload(paths_mod)
    importlib.reload(db_mod)
    app_mod = importlib.reload(__import__("backend.main", fromlist=["create_app"]))
    with TestClient(app_mod.create_app()) as c:
        with db_mod.db() as con:
            shard_id = con.execute(
                "INSERT INTO shards (key, name) VALUES ('emberfall', 'Emberfall Reach')"
            ).lastrowid
            for key, name in [("iron_ore", "Iron Ore"), ("bread", "Bread")]:
                con.execute(
                    "INSERT INTO resources (shard_id, key, name, category, unit) "
                    "VALUES (?, ?, ?, 'raw', 'unit')",
                    (shard_id, key, name),
                )
        # Write endpoints are editor-gated, so the client logs in first.
        from backend.auth import DEMO_PASSWORD

        login = c.post("/api/auth/login", json={"username": "worldsmith", "password": DEMO_PASSWORD})
        assert login.status_code == 200
        yield c


VALID_EVENT = {
    "timestamp": "2026-01-15T08:30:00Z",
    "actor": "guild",
    "resource": "iron_ore",
    "delta": 12,
    "reason": "shipment",
}


def test_valid_json_ingest_then_queryable(client):
    res = client.post("/api/events", json={"shard": "emberfall", "events": [VALID_EVENT]})
    assert res.status_code == 200
    body = res.json()
    assert body["inserted"] == 1
    assert body["errors"] == []
    assert body["shard"] == "emberfall"

    listed = client.get("/api/events", params={"shard": "emberfall", "resource": "iron_ore"})
    rows = listed.json()["events"]
    assert len(rows) == 1
    assert rows[0]["delta"] == 12
    assert rows[0]["timestamp"] == "2026-01-15 08:30:00"
    assert rows[0]["reason"] == "shipment"
    assert rows[0]["kind"] == "adjust"


def test_malformed_rows_reported_per_field_without_abort(client):
    events = [
        VALID_EVENT,
        {"timestamp": "garbage", "actor": "x", "resource": "ghost", "delta": 0},
    ]
    res = client.post("/api/events", json={"shard": "emberfall", "events": events})
    assert res.status_code == 200
    body = res.json()
    assert body["inserted"] == 1
    assert {e["field"] for e in body["errors"]} == {"timestamp", "resource", "delta"}
    listed = client.get("/api/events", params={"shard": "emberfall"})
    assert len(listed.json()["events"]) == 1


def test_empty_payload_rejected(client):
    assert client.post("/api/events", json=[]).status_code == 422
    assert client.post("/api/events", json={"events": []}).status_code == 422
    assert client.post("/api/events", content=b"not json").status_code == 422


def test_oversized_payload_rejected(client):
    big = {"events": [dict(VALID_EVENT, actor=f"a{i}") for i in range(6000)]}
    assert client.post("/api/events", json=big).status_code == 413
    huge = b'{"events": [' + b"x" * 1_100_000 + b"]}"
    assert client.post("/api/events", content=huge, headers={"content-type": "application/json"}).status_code == 413


def test_unknown_shard_is_404(client):
    res = client.post("/api/events", json={"shard": "nope", "events": [VALID_EVENT]})
    assert res.status_code == 404


def test_csv_multipart_upload(client):
    csv_text = (
        "timestamp,actor,resource,delta,reason\n"
        "2026-01-15T08:00:00Z,mine,iron_ore,10,shipment\n"
        "broken,mine,iron_ore,4,bad\n"
    ).encode()
    res = client.post(
        "/api/events/csv",
        files={"file": ("flows.csv", csv_text, "text/csv")},
        data={"shard": "emberfall"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["inserted"] == 1
    assert body["errors"] == [{"line": 2, "field": "timestamp", "message": "timestamp must be ISO-8601 or epoch seconds"}]
    assert body["filename"] == "flows.csv"


def test_csv_raw_body_and_missing_file(client):
    csv_text = "timestamp,actor,resource,delta\n2026-01-15T08:00:00Z,mill,bread,-2,eaten\n"
    res = client.post(
        "/api/events/csv?shard=emberfall",
        content=csv_text.encode(),
        headers={"content-type": "text/csv"},
    )
    assert res.status_code == 200
    assert res.json()["inserted"] == 1

    empty = client.post("/api/events/csv", files={"file": ("empty.csv", b"", "text/csv")})
    assert empty.status_code == 422