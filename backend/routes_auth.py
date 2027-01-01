"""Session auth endpoints.

- ``POST /api/auth/login``   JSON ``{username, password}`` → sets the session
  cookie and returns the public user. Wrong credentials and unknown users both
  answer 401 with the same message (no account enumeration).
- ``POST /api/auth/logout``  deletes the session row and clears the cookie;
  idempotent (200 even when no session is present).
- ``GET  /api/auth/me``      the current public user, or ``null`` — the SPA
  probes this on load to decide between the login screen and the studio.

Passwords are never returned or logged; sessions expire server-side after
``SESSION_TTL_SECONDS`` and the cookie is HttpOnly + SameSite=Lax.
"""

from __future__ import annotations

import json

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .auth import (
    COOKIE_NAME,
    MAX_USERNAME_LEN,
    SESSION_TTL_SECONDS,
    clear_session_cookie,
    create_session,
    drop_session,
    public_user,
    resolve_session,
    set_session_cookie,
    sign_cookie_value,
    verify_password,
)
from .db import db

MAX_LOGIN_BODY = 4096


def register_auth_routes(app: FastAPI) -> None:
    @app.post("/api/auth/login")
    async def login(request: Request):
        body = await request.body()
        if len(body) > MAX_LOGIN_BODY:
            return JSONResponse({"detail": "payload too large"}, status_code=413)
        try:
            payload = json.loads(body or b"null")
        except json.JSONDecodeError as exc:
            return JSONResponse({"detail": f"invalid JSON: {exc.msg}"}, status_code=422)
        if not isinstance(payload, dict):
            return JSONResponse({"detail": "expected {username, password}"}, status_code=422)

        username = payload.get("username")
        password = payload.get("password")
        if not isinstance(username, str) or not username.strip():
            return JSONResponse({"detail": "username is required"}, status_code=422)
        if not isinstance(password, str) or not password:
            return JSONResponse({"detail": "password is required"}, status_code=422)
        username = username.strip()[:MAX_USERNAME_LEN]

        with db() as con:
            row = con.execute(
                "SELECT id, username, password_hash, role FROM users WHERE username = ?",
                (username,),
            ).fetchone()
            if row is None or not verify_password(password, row["password_hash"]):
                return JSONResponse(
                    {"detail": "invalid username or password"}, status_code=401
                )
            token = create_session(con, row["id"], SESSION_TTL_SECONDS)
            user = public_user(row)

        response = JSONResponse({"user": user})
        set_session_cookie(response, sign_cookie_value(token), SESSION_TTL_SECONDS)
        return response

    @app.post("/api/auth/logout")
    def logout(request: Request):
        cookie = request.cookies.get(COOKIE_NAME)
        with db() as con:
            drop_session(con, cookie)
        response = JSONResponse({"ok": True})
        clear_session_cookie(response)
        return response

    @app.get("/api/auth/me")
    def me(request: Request):
        with db() as con:
            row = resolve_session(con, request.cookies.get(COOKIE_NAME))
        return JSONResponse({"user": public_user(row) if row else None})