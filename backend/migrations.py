"""Explicit, reversible schema migrations for Wellspring.

Every migration carries both an ``up`` and a ``down`` script. ``backend.db``
applies them in version order and records applied versions in the
``schema_migrations`` registry; ``migrate_down`` reverses them in reverse
order. Scripts use ``IF (NOT) EXISTS`` everywhere so a partially applied
migration converges when retried, and every domain table cascades on shard
deletion so a shard can always be removed cleanly.

Domain vocabulary (see AGENTS.md):

- **shard** — a persistent world instance everything else hangs off.
- **resource** — a stockable thing with a key, category, and unit.
- **faucet / sink** — a per-tick source (delta > 0) or drain (delta < 0)
  bound to one resource.
- **recipe** — a conversion; inputs and outputs are separate rows so the
  engine can expand them and check conservation.
- **event** — an immutable flow record: signed ``delta`` per resource per
  tick. Summing deltas per resource yields net stock (the conservation
  invariant the simulation milestone asserts).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Migration:
    version: int
    up: str
    down: str


_DOMAIN_UP = """
CREATE TABLE IF NOT EXISTS shards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS resources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shard_id INTEGER NOT NULL REFERENCES shards(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'other' CHECK (category IN ('raw', 'refined', 'fuel', 'food', 'other')),
    unit TEXT NOT NULL DEFAULT 'unit',
    UNIQUE (shard_id, key)
);

CREATE TABLE IF NOT EXISTS faucets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shard_id INTEGER NOT NULL REFERENCES shards(id) ON DELETE CASCADE,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    name TEXT NOT NULL,
    rate REAL NOT NULL CHECK (rate > 0),
    UNIQUE (shard_id, key)
);

CREATE TABLE IF NOT EXISTS sinks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shard_id INTEGER NOT NULL REFERENCES shards(id) ON DELETE CASCADE,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    name TEXT NOT NULL,
    rate REAL NOT NULL CHECK (rate > 0),
    UNIQUE (shard_id, key)
);

CREATE TABLE IF NOT EXISTS recipes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shard_id INTEGER NOT NULL REFERENCES shards(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    name TEXT NOT NULL,
    UNIQUE (shard_id, key)
);

CREATE TABLE IF NOT EXISTS recipe_inputs (
    recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    quantity REAL NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (recipe_id, resource_id)
);

CREATE TABLE IF NOT EXISTS recipe_outputs (
    recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    quantity REAL NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (recipe_id, resource_id)
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shard_id INTEGER NOT NULL REFERENCES shards(id) ON DELETE CASCADE,
    tick INTEGER NOT NULL CHECK (tick >= 0),
    kind TEXT NOT NULL CHECK (kind IN ('faucet', 'sink', 'recipe', 'adjust')),
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    delta REAL NOT NULL CHECK (delta <> 0),
    actor TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (shard_id, tick, kind, resource_id, actor)
);

CREATE INDEX IF NOT EXISTS idx_events_shard_tick ON events (shard_id, tick);
CREATE INDEX IF NOT EXISTS idx_events_resource_tick ON events (resource_id, tick);
"""

_DOMAIN_DOWN = """
DROP TABLE IF EXISTS events;
DROP TABLE IF EXISTS recipe_outputs;
DROP TABLE IF EXISTS recipe_inputs;
DROP TABLE IF EXISTS recipes;
DROP TABLE IF EXISTS sinks;
DROP TABLE IF EXISTS faucets;
DROP TABLE IF EXISTS resources;
DROP TABLE IF EXISTS shards;
"""

# v3: event ingest. ``events`` gains ``timestamp``/``source`` and ``tick``
# becomes nullable (imported events are timestamp-driven, not tick-driven);
# an ``imports`` table records one row per ingest batch. The events rebuild
# copies existing seed rows verbatim, so no seed data is lost on upgrade.
_IMPORT_UP = """
CREATE TABLE events_v3 (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shard_id INTEGER NOT NULL REFERENCES shards(id) ON DELETE CASCADE,
    tick INTEGER,
    kind TEXT NOT NULL CHECK (kind IN ('faucet', 'sink', 'recipe', 'adjust')),
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    delta REAL NOT NULL CHECK (delta <> 0),
    actor TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    timestamp TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'seed',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (shard_id, tick, kind, resource_id, actor)
);
INSERT INTO events_v3 (id, shard_id, tick, kind, resource_id, delta, actor, note, created_at)
    SELECT id, shard_id, tick, kind, resource_id, delta, actor, note, created_at FROM events;
DROP TABLE events;
ALTER TABLE events_v3 RENAME TO events;
CREATE INDEX IF NOT EXISTS idx_events_shard_tick ON events (shard_id, tick);
CREATE INDEX IF NOT EXISTS idx_events_resource_tick ON events (resource_id, tick);
CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events (shard_id, timestamp);

CREATE TABLE IF NOT EXISTS imports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shard_id INTEGER NOT NULL REFERENCES shards(id) ON DELETE CASCADE,
    source TEXT NOT NULL CHECK (source IN ('json', 'csv')),
    filename TEXT NOT NULL DEFAULT '',
    total_rows INTEGER NOT NULL DEFAULT 0,
    inserted_rows INTEGER NOT NULL DEFAULT 0,
    error_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

# Downgrade note: the original events table requires a non-null tick, so
# imported (timestamp-driven) rows are discarded on downgrade; seed rows
# keep their ticks and survive untouched.
_IMPORT_DOWN = """
DROP TABLE IF EXISTS imports;
CREATE TABLE events_v2 (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shard_id INTEGER NOT NULL REFERENCES shards(id) ON DELETE CASCADE,
    tick INTEGER NOT NULL CHECK (tick >= 0),
    kind TEXT NOT NULL CHECK (kind IN ('faucet', 'sink', 'recipe', 'adjust')),
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    delta REAL NOT NULL CHECK (delta <> 0),
    actor TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (shard_id, tick, kind, resource_id, actor)
);
INSERT INTO events_v2 (id, shard_id, tick, kind, resource_id, delta, actor, note, created_at)
    SELECT id, shard_id, tick, kind, resource_id, delta, actor, note, created_at
    FROM events WHERE tick IS NOT NULL;
DROP TABLE events;
ALTER TABLE events_v2 RENAME TO events;
CREATE INDEX IF NOT EXISTS idx_events_shard_tick ON events (shard_id, tick);
CREATE INDEX IF NOT EXISTS idx_events_resource_tick ON events (resource_id, tick);
"""

# v4: simulation snapshots. A ``snapshots`` row records one simulation run:
# the chosen shard, time range, bucket size, lifecycle status
# (``running`` → ``done``/``failed``), the serialized result, and the error
# message when a run fails. Cascades on shard deletion like every domain table.
_SNAPSHOTS_UP = """
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shard_id INTEGER NOT NULL REFERENCES shards(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'done', 'failed')),
    start REAL NOT NULL,
    end REAL NOT NULL,
    bucket_size REAL NOT NULL,
    result TEXT,
    error TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_snapshots_shard ON snapshots (shard_id, id);
"""

_SNAPSHOTS_DOWN = "DROP TABLE IF EXISTS snapshots;"

# v5: counterfactual runs. A snapshot may carry the perturbations it was run
# with (JSON: faucet/sink/recipe key → multiplier) and point at the baseline
# snapshot it diffs against. Both columns are nullable — plain runs are
# unaffected, and the baseline reference is dropped if the baseline is
# deleted. SQLite ≥3.35 supports DROP COLUMN, so the down script reverses
# this without a table rebuild.
_COUNTERFACTUAL_UP = """
ALTER TABLE snapshots ADD COLUMN perturbations TEXT;
ALTER TABLE snapshots ADD COLUMN baseline_id INTEGER REFERENCES snapshots(id) ON DELETE SET NULL;
"""

_COUNTERFACTUAL_DOWN = """
ALTER TABLE snapshots DROP COLUMN baseline_id;
ALTER TABLE snapshots DROP COLUMN perturbations;
"""

# v6: session auth. ``users`` carries hashed passwords (PBKDF2, never
# plaintext) and a role (``editor`` / ``viewer``); ``sessions`` rows carry the
# server-side session token and its expiry, cascading when the user is deleted.
# Auth tables are deliberately outside DOMAIN_TABLES so ``seed --reset`` never
# touches accounts or live sessions.
_AUTH_UP = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'viewer' CHECK (role IN ('editor', 'viewer')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions (user_id);
"""

_AUTH_DOWN = """
DROP TABLE IF EXISTS sessions;
DROP TABLE IF EXISTS users;
"""

MIGRATIONS: list[Migration] = [
    Migration(
        version=1,
        up=(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version INTEGER PRIMARY KEY, "
            "applied_at TEXT NOT NULL DEFAULT (datetime('now')))"
        ),
        down="DROP TABLE IF EXISTS schema_migrations;",
    ),
    Migration(version=2, up=_DOMAIN_UP, down=_DOMAIN_DOWN),
    Migration(version=3, up=_IMPORT_UP, down=_IMPORT_DOWN),
    Migration(version=4, up=_SNAPSHOTS_UP, down=_SNAPSHOTS_DOWN),
    Migration(version=5, up=_COUNTERFACTUAL_UP, down=_COUNTERFACTUAL_DOWN),
    Migration(version=6, up=_AUTH_UP, down=_AUTH_DOWN),
]

# Tables in dependency-safe order (children first) for wipes and snapshots.
DOMAIN_TABLES = [
    "snapshots",
    "imports",
    "events",
    "recipe_outputs",
    "recipe_inputs",
    "recipes",
    "sinks",
    "faucets",
    "resources",
    "shards",
]
