"""Session auth: hashed passwords, signed session cookies, role gating.

Design:

- **Passwords** are stored as PBKDF2-HMAC-SHA256 digests
  (``pbkdf2_sha256$rounds$salt$hash``) — never plaintext — and verified in
  constant time.
- **Sessions** are rows in ``sessions`` (user id + expiry). The cookie carries
  a random token signed with HMAC-SHA256 under ``WELLSPRING_SESSION_SECRET``
  (read from the environment; when unset an ephemeral per-process secret is
  generated and a warning is logged), so a forged or stale cookie is rejected
  before the DB lookup even matters.
- **Roles** gate writes: ``editor`` may ingest events and run simulations,
  ``viewer`` is read-only. Write routes declare ``Depends(require_editor)`` —
  missing/invalid session → 401, wrong role → 403.

Demo accounts (``worldsmith`` editor, ``scout`` viewer) are seeded with the
shared demo password on first ``init_db`` so the studio is usable out of the
box; ``seed --reset`` never touches accounts.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import sys

from fastapi import HTTPException, Request, Response

COOKIE_NAME = "ws_session"
SESSION_TTL_SECONDS = 24 * 3600
PBKDF2_ROUNDS = 200_000
DEMO_PASSWORD = "wellspring-demo"
MAX_USERNAME_LEN = 64

_EDITOR = "worldsmith"
_VIEWER = "scout"

# --- password hashing ---------------------------------------------------------


def hash_password(password: str) -> str:
    """PBKDF2-HMAC-SHA256 digest with a random salt; never returns plaintext."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time verification of ``password`` against a stored digest."""
    try:
        algorithm, rounds, salt_hex, hash_hex = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(rounds)
        )
        return hmac.compare_digest(digest.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


# --- session secret + cookie signing -------------------------------------------

_ephemeral_secret: bytes | None = None
_warned = False


def session_secret() -> bytes:
    """HMAC key for session cookies, read from ``WELLSPRING_SESSION_SECRET``.

    When the env var is unset an ephemeral per-process secret is generated
    (never a hardcoded value) and a warning is logged once — sessions then die
    with the process, which is fine for development but not for production.
    """
    global _ephemeral_secret, _warned
    configured = os.environ.get("WELLSPRING_SESSION_SECRET", "")
    if configured:
        return configured.encode("utf-8")
    if _ephemeral_secret is None:
        _ephemeral_secret = secrets.token_bytes(32)
        if not _warned:
            _warned = True
            print(
                "warning: WELLSPRING_SESSION_SECRET is unset — using an ephemeral "
                "session secret (sessions die on restart); set it for production.",
                file=sys.stderr,
            )
    return _ephemeral_secret


def sign_cookie_value(token: str) -> str:
    """``token.signature`` — HMAC-SHA256 under the session secret."""
    signature = hmac.new(session_secret(), token.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{token}.{signature}"


def unsign_cookie_value(value: str) -> str | None:
    """Return the token when the signature is valid, else None (tampered/stale)."""
    if not value or "." not in value:
        return None
    token, _, signature = value.rpartition(".")
    if not token:
        return None
    expected = hmac.new(session_secret(), token.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        return None
    return token


# --- session rows ---------------------------------------------------------------


def create_session(con: sqlite3.Connection, user_id: int, ttl: int = SESSION_TTL_SECONDS) -> str:
    """Insert a session row and return the raw (unsigned) token."""
    token = secrets.token_urlsafe(32)
    con.execute(
        "INSERT INTO sessions (token, user_id, expires_at) "
        "VALUES (?, ?, datetime('now', ?))",
        (token, user_id, f"+{int(ttl)} seconds"),
    )
    return token


def resolve_session(con: sqlite3.Connection, cookie_value: str | None) -> sqlite3.Row | None:
    """Join the cookie to a live, unexpired session row; None when invalid."""
    if not cookie_value:
        return None
    token = unsign_cookie_value(cookie_value)
    if token is None:
        return None
    row = con.execute(
        "SELECT u.id AS user_id, u.username, u.role, s.expires_at "
        "FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token = ? AND s.expires_at > datetime('now')",
        (token,),
    ).fetchone()
    return row


def drop_session(con: sqlite3.Connection, cookie_value: str | None) -> bool:
    """Delete the session behind a cookie (logout); True when one existed."""
    if not cookie_value:
        return False
    token = unsign_cookie_value(cookie_value)
    if token is None:
        return False
    cur = con.execute("DELETE FROM sessions WHERE token = ?", (token,))
    return cur.rowcount > 0


def set_session_cookie(response: Response, cookie_value: str, ttl: int = SESSION_TTL_SECONDS) -> None:
    response.set_cookie(
        COOKIE_NAME,
        cookie_value,
        max_age=ttl,
        httponly=True,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")


def public_user(row: sqlite3.Row) -> dict:
    return {"username": row["username"], "role": row["role"]}


# --- demo accounts --------------------------------------------------------------


def ensure_default_users(con: sqlite3.Connection) -> int:
    """Seed the demo editor/viewer when no accounts exist; returns how many."""
    if con.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        return 0
    con.execute(
        "INSERT INTO users (username, password_hash, role) VALUES (?, ?, 'editor')",
        (_EDITOR, hash_password(DEMO_PASSWORD)),
    )
    con.execute(
        "INSERT INTO users (username, password_hash, role) VALUES (?, ?, 'viewer')",
        (_VIEWER, hash_password(DEMO_PASSWORD)),
    )
    return 2


# --- FastAPI gating dependency ---------------------------------------------------


def require_editor(request: Request) -> sqlite3.Row:
    """Dependency for write endpoints: valid session + ``editor`` role.

    401 when the request carries no valid (unexpired, correctly signed)
    session; 403 when the session belongs to a viewer.
    """
    from .db import db  # lazy: auth stays importable without db at module level

    with db() as con:
        row = resolve_session(con, request.cookies.get(COOKIE_NAME))
    if row is None:
        raise HTTPException(status_code=401, detail="authentication required")
    if row["role"] != "editor":
        raise HTTPException(status_code=403, detail="editor role required for write operations")
    return row