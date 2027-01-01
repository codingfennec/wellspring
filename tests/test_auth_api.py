"""API integration tests for session auth: login/logout, role gating, expiry.

Covers: demo account logins (editor + viewer), credential rejection without
enumeration, 401 for anonymous writes, 403 for viewer writes, editor writes
passing through, logout invalidating the session, expired sessions rejected,
tampered and foreign-secret cookies rejected, and GET endpoints staying open
to viewers.
"""

import pytest
from fastapi.testclient import TestClient

from backend.auth import DEMO_PASSWORD, sign_cookie_value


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
        yield c


def _login(client, username, password=DEMO_PASSWORD):
    return client.post("/api/auth/login", json={"username": username, "password": password})


# --- login / logout / me --------------------------------------------------------


def test_demo_editor_login_returns_user_and_sets_cookie(client):
    res = _login(client, "worldsmith")
    assert res.status_code == 200
    assert res.json()["user"] == {"username": "worldsmith", "role": "editor"}
    assert auth_cookie_present(client)

    me = client.get("/api/auth/me")
    assert me.json()["user"] == {"username": "worldsmith", "role": "editor"}


def test_demo_viewer_login_is_viewer_role(client):
    res = _login(client, "scout")
    assert res.status_code == 200
    assert res.json()["user"]["role"] == "viewer"


def test_bad_credentials_rejected_without_enumeration(client):
    wrong = _login(client, "worldsmith", "not-the-password")
    unknown = _login(client, "nobody", DEMO_PASSWORD)
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "invalid username or password"}


def test_login_validation(client):
    assert client.post("/api/auth/login", json={"username": "worldsmith"}).status_code == 422
    assert client.post("/api/auth/login", json={"password": "x"}).status_code == 422
    assert client.post("/api/auth/login", json="not-a-dict").status_code == 422


def test_logout_invalidates_session(client):
    _login(client, "worldsmith")
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").json()["user"] is None
    # The session row is gone: the old cookie no longer authenticates writes.
    assert client.post("/api/events", json={"events": []}).status_code == 401


def test_logout_without_session_is_idempotent(client):
    assert client.post("/api/auth/logout").status_code == 200


def auth_cookie_present(client) -> bool:
    return any(c.name == "ws_session" for c in client.cookies.jar)


# --- role gating on write endpoints ---------------------------------------------


def test_anonymous_writes_rejected_with_401(client):
    assert client.post("/api/events", json={"events": []}).status_code == 401
    assert client.post("/api/simulations", json={}).status_code == 401
    assert client.post("/api/events/csv", content=b"timestamp,actor,resource,delta\n").status_code == 401


def test_viewer_writes_rejected_with_403(client):
    _login(client, "scout")
    res = client.post("/api/events", json={"events": []})
    assert res.status_code == 403
    assert res.json()["detail"] == "editor role required for write operations"
    assert client.post("/api/simulations", json={"shard": "x", "start": 0, "end": 1}).status_code == 403
    assert client.post("/api/events/csv", content=b"timestamp,actor,resource,delta\n").status_code == 403


def test_editor_write_passes_gating(client, tmp_path):
    import sqlite3

    db_path = tmp_path / "data" / "wellspring.db"
    con = sqlite3.connect(db_path)
    shard_id = con.execute("INSERT INTO shards (key, name) VALUES ('emberfall', 'Emberfall Reach')").lastrowid
    con.execute(
        "INSERT INTO resources (shard_id, key, name, category, unit) VALUES (?, 'iron_ore', 'Iron Ore', 'raw', 'kg')",
        (shard_id,),
    )
    con.commit()
    con.close()

    _login(client, "worldsmith")
    res = client.post(
        "/api/events",
        json={
            "shard": "emberfall",
            "events": [{"timestamp": "2026-01-15T08:30:00Z", "actor": "guild", "resource": "iron_ore", "delta": 12}],
        },
    )
    assert res.status_code == 200
    assert res.json()["inserted"] == 1


def test_viewer_reads_stay_open(client):
    _login(client, "scout")
    assert client.get("/api/shards").status_code == 200
    assert client.get("/api/events").status_code == 200
    assert client.get("/api/auth/me").status_code == 200


# --- expired / forged sessions ----------------------------------------------------


def _seed_expired_session(client, tmp_path):
    """A correctly-signed cookie whose session row already expired."""
    import sqlite3

    db_path = tmp_path / "data" / "wellspring.db"
    con = sqlite3.connect(db_path)
    user_id = con.execute("SELECT id FROM users WHERE username = 'worldsmith'").fetchone()[0]
    con.execute(
        "INSERT INTO sessions (token, user_id, expires_at) "
        "VALUES ('expired-token', ?, datetime('now', '-1 hour'))",
        (user_id,),
    )
    con.commit()
    con.close()
    return sign_cookie_value("expired-token")


def test_expired_session_rejected_with_401(client, tmp_path):
    cookie = _seed_expired_session(client, tmp_path)
    client.cookies.set("ws_session", cookie)
    res = client.post("/api/events", json={"events": []})
    assert res.status_code == 401
    assert client.get("/api/auth/me").json()["user"] is None


def test_tampered_cookie_rejected_with_401(client):
    _login(client, "worldsmith")
    client.cookies.set("ws_session", client.cookies.get("ws_session") + "x")
    assert client.post("/api/events", json={"events": []}).status_code == 401


def test_cookie_signed_with_foreign_secret_rejected(client, monkeypatch):
    _login(client, "worldsmith")  # signed with "test-secret"
    monkeypatch.setenv("WELLSPRING_SESSION_SECRET", "rotated-secret")
    assert client.post("/api/events", json={"events": []}).status_code == 401
    assert client.get("/api/auth/me").json()["user"] is None