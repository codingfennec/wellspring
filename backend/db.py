"""SQLite persistence for Wellspring.

Keeps the connection handling in one place so the API never touches SQL
directly. The vertical slice only needs the health probe and a schema
migrations table for later steps.
"""

import sqlite3
from contextlib import contextmanager

from .paths import DB_PATH, DATA_DIR

SCHEMA_VERSION = 1

_MIGRATIONS = [
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """,
    ),
]


def _connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


@contextmanager
def db():
    con = _connect()
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def init_db() -> None:
    """Apply any pending migrations (idempotent)."""
    with db() as con:
        con.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version INTEGER PRIMARY KEY, "
            "applied_at TEXT NOT NULL DEFAULT (datetime('now')))"
        )
        applied = {row["version"] for row in con.execute("SELECT version FROM schema_migrations")}
        for version, sql in _MIGRATIONS:
            if version in applied:
                continue
            con.executescript(sql)
            con.execute("INSERT INTO schema_migrations (version) VALUES (?)", (version,))


def ping() -> bool:
    """Return True when the database answers a trivial query."""
    try:
        with db() as con:
            con.execute("SELECT 1")
        return True
    except sqlite3.Error:
        return False