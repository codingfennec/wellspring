"""API integration tests for model export/import endpoints.

Covers: JSON/YAML export of seeded shards (byte-equivalence against the
committed fixtures), 404 unknown shard, 422 bad format, editor-gated import
(401 anonymous / 403 viewer), a full export → import → re-export round trip
through the API, 422 malformed documents with validation detail, and 409 key
collisions.
"""

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from backend.auth import DEMO_PASSWORD
from backend.db import db
from backend.seed import seed_demo_world

FIXTURES = Path(__file__).parent / "fixtures"
FIXTURE_JSON = (FIXTURES / "emberfall_model.json").read_text(encoding="utf-8")
FIXTURE_YAML = (FIXTURES / "emberfall_model.yaml").read_text(encoding="utf-8")
FIXTURE_DOC = __import__("json").loads(FIXTURE_JSON)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("WELLSPRING_SESSION_SECRET", "test-secret")
    monkeypatch.setenv("WELLSPRING_DB_DIR", str(tmp_path / "data"))
    import importlib

    import backend.paths as paths_mod

    importlib.reload(paths_mod)
    importlib.reload(__import__("backend.db", fromlist=["db"]))
    app_mod = importlib.reload(__import__("backend.main", fromlist=["create_app"]))
    with TestClient(app_mod.create_app()) as c:
        with db() as con:
            seed_demo_world(con)
        yield c


def _login(client, username="worldsmith"):
    client.post("/api/auth/login", json={"username": username, "password": DEMO_PASSWORD})


# --- export ----------------------------------------------------------------------


def test_export_json_matches_fixture_byte_for_byte(client):
    res = client.get("/api/shards/emberfall/export", params={"format": "json"})
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/json")
    assert "attachment" in res.headers.get("content-disposition", "")
    assert res.text == FIXTURE_JSON  # byte-equivalent to the committed fixture


def test_export_yaml_matches_fixture_and_json(client):
    res = client.get("/api/shards/emberfall/export", params={"format": "yaml"})
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/yaml")
    assert res.text == FIXTURE_YAML
    assert yaml.safe_load(res.text) == FIXTURE_DOC


def test_export_unknown_shard_404(client):
    assert client.get("/api/shards/nowhere/export").status_code == 404


def test_export_bad_format_422(client):
    res = client.get("/api/shards/emberfall/export", params={"format": "xml"})
    assert res.status_code == 422
    assert "format must be" in res.json()["detail"]


# --- import ------------------------------------------------------------------------


def test_import_round_trip_through_api(client):
    _login(client)
    res = client.post("/api/models/import", json={
        "format": "json", "text": FIXTURE_JSON, "shard_key": "emberfall_copy",
    })
    assert res.status_code == 200
    body = res.json()
    assert body["shard"]["key"] == "emberfall_copy"
    assert body["counts"] == {"resources": 8, "faucets": 4, "sinks": 3, "recipes": 4}

    # Re-export the imported shard: model-level equality with the original,
    # except the shard key (the import landed under the override key).
    expected = {**FIXTURE_DOC, "shard": {**FIXTURE_DOC["shard"], "key": "emberfall_copy"}}
    again = client.get("/api/shards/emberfall_copy/export", params={"format": "json"})
    assert again.status_code == 200
    assert again.json() == expected


def test_import_yaml_round_trip(client):
    _login(client)
    res = client.post("/api/models/import", json={
        "format": "yaml", "text": FIXTURE_YAML, "shard_key": "emberfall_yaml",
    })
    assert res.status_code == 200
    expected = {**FIXTURE_DOC, "shard": {**FIXTURE_DOC["shard"], "key": "emberfall_yaml"}}
    again = client.get("/api/shards/emberfall_yaml/export", params={"format": "json"})
    assert again.json() == expected


def test_import_malformed_json_422_with_detail(client):
    _login(client)
    res = client.post("/api/models/import", json={"format": "json", "text": "{oops"})
    assert res.status_code == 422
    assert "invalid JSON" in res.json()["detail"]


def test_import_malformed_yaml_422_with_detail(client):
    _login(client)
    res = client.post("/api/models/import", json={"format": "yaml", "text": "a: [1,\n\tbroken"})
    assert res.status_code == 422
    assert "invalid YAML" in res.json()["detail"]


def test_import_schema_violation_reports_field_errors(client):
    _login(client)
    doc = __import__("json").loads(FIXTURE_JSON)
    doc["faucets"][0]["rate"] = -5
    res = client.post("/api/models/import", json={"format": "json", "text": __import__("json").dumps(doc)})
    assert res.status_code == 422
    assert any("rate" in e for e in res.json()["errors"])


def test_import_collision_409(client):
    _login(client)
    res = client.post("/api/models/import", json={"format": "json", "text": FIXTURE_JSON})
    assert res.status_code == 409
    assert "already exists" in res.json()["detail"]


def test_import_requires_editor(client):
    # Anonymous → 401.
    assert client.post("/api/models/import", json={"format": "json", "text": FIXTURE_JSON}).status_code == 401
    # Viewer → 403, and nothing was written.
    _login(client, "scout")
    assert client.post("/api/models/import", json={"format": "json", "text": FIXTURE_JSON}).status_code == 403
    assert client.get("/api/shards/emberfall_copy/export").status_code == 404


def test_import_bad_payload_shapes_422(client):
    _login(client)
    assert client.post("/api/models/import", json={"format": "json"}).status_code == 422
    assert client.post("/api/models/import", json={"format": "csv", "text": FIXTURE_JSON}).status_code == 422
    assert client.post("/api/models/import", json="not-a-dict").status_code == 422