"""SQLite persistence for Wellspring.

Owns connections, the migration runner, and the health probe so the API and
seed scripts never touch SQL directly. Migration scripts live in
``migrations.py``; connections run in autocommit mode, so callers manage
transactions explicitly (``BEGIN``/``COMMIT``/``ROLLBACK``) when they need
atomicity — the seed script does exactly that.
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .migrations import MIGRATIONS
from .paths import DB_PATH

_REGISTRY_DDL = (
    "CREATE TABLE IF NOT EXISTS schema_migrations ("
    "version INTEGER PRIMARY KEY, "
    "applied_at TEXT NOT NULL DEFAULT (datetime('now')))"
)


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    """Open a connection with FK enforcement; ``path`` defaults to the app DB."""
    target = Path(path) if path is not None else DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(target, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


@contextmanager
def db(path: Path | str | None = None):
    """Connection context; closes on exit (autocommit — no implicit commit)."""
    con = connect(path)
    try:
        yield con
    finally:
        con.close()


def _registry_exists(con: sqlite3.Connection) -> bool:
    row = con.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'"
    ).fetchone()
    return row is not None


def _applied_versions(con: sqlite3.Connection) -> set[int]:
    if not _registry_exists(con):
        return set()
    return {row["version"] for row in con.execute("SELECT version FROM schema_migrations")}


def current_version(path: Path | str | None = None) -> int:
    """Highest applied migration version (0 when the DB is untouched)."""
    with db(path) as con:
        applied = _applied_versions(con)
        return max(applied) if applied else 0


def migrate_up(path: Path | str | None = None) -> int:
    """Apply pending migrations in order; returns how many were applied."""
    with db(path) as con:
        con.execute(_REGISTRY_DDL)
        applied = _applied_versions(con)
        count = 0
        for migration in MIGRATIONS:
            if migration.version in applied:
                continue
            con.executescript(migration.up)
            con.execute(
                "INSERT INTO schema_migrations (version) VALUES (?)", (migration.version,)
            )
            count += 1
        return count


def migrate_down(path: Path | str | None = None, target: int = 0) -> int:
    """Reverse migrations above ``target`` (newest first); returns how many ran."""
    with db(path) as con:
        if not _registry_exists(con):
            return 0
        applied = _applied_versions(con)
        pending = [m for m in MIGRATIONS if m.version in applied and m.version > target]
        count = 0
        for migration in sorted(pending, key=lambda m: -m.version):
            con.execute("DELETE FROM schema_migrations WHERE version = ?", (migration.version,))
            con.executescript(migration.down)
            count += 1
        return count


def init_db(path: Path | str | None = None) -> None:
    """Bring the database up to the latest schema and seed demo accounts.

    Idempotent: migrations are version-tracked and ``ensure_default_users``
    only inserts when no accounts exist, so re-running never duplicates rows.
    """
    migrate_up(path)
    with db(path) as con:
        from .auth import ensure_default_users

        ensure_default_users(con)


def ping() -> bool:
    """Return True when the database answers a trivial query."""
    try:
        with db() as con:
            con.execute("SELECT 1")
        return True
    except sqlite3.Error:
        return False
