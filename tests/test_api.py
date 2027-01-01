"""API integration tests for the Wellspring vertical slice."""

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("WELLSPRING_DB_DIR", str(tmp_path / "data"))
    # Re-import paths-dependent modules so the temp DB dir takes effect.
    import importlib

    import backend.db as db_mod
    import backend.paths as paths_mod

    importlib.reload(paths_mod)
    importlib.reload(db_mod)
    app_mod = importlib.reload(__import__("backend.main", fromlist=["create_app"]))
    with TestClient(app_mod.create_app()) as c:
        yield c


def test_health_returns_200_and_db_ok(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["db_ok"] is True
    assert body["version"]


def test_unknown_api_route_is_404_not_spa(client):
    res = client.get("/api/nope")
    assert res.status_code == 404