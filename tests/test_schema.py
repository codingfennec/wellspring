"""Schema tests: reversible migrations, FKs, unique/CHECK constraints, seed.

Every test runs against a throwaway DB file under ``tmp_path`` — the app DB
is never touched.
"""

import sqlite3

import pytest

from backend import db
from backend.migrations import DOMAIN_TABLES
from backend.seed import DEMO_SHARD, seed_demo_world


@pytest.fixture()
def path(tmp_path):
    return tmp_path / "schema.db"


@pytest.fixture()
def con(path):
    db.init_db(path)
    connection = db.connect(path)
    yield connection
    connection.close()


def _table_names(connection) -> set[str]:
    rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row["name"] for row in rows}


def _snapshot(connection) -> dict[str, list]:
    """Full row dump of every domain table, ordered by rowid."""
    return {
        table: [tuple(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY rowid")]
        for table in DOMAIN_TABLES
    }


# --- migration reversibility -------------------------------------------------


def test_up_is_idempotent(path):
    assert db.migrate_up(path) == 5
    assert db.migrate_up(path) == 0  # second run applies nothing
    connection = db.connect(path)
    try:
        assert db.current_version(path) == 5
        assert set(DOMAIN_TABLES) <= _table_names(connection)
    finally:
        connection.close()


def test_down_without_schema_is_noop(path):
    assert db.migrate_down(path, target=0) == 0
    assert db.current_version(path) == 0


def test_up_down_up_cycle_is_lossless(path):
    db.init_db(path)
    connection = db.connect(path)
    seed_demo_world(connection)
    before = _snapshot(connection)
    connection.close()

    assert db.migrate_down(path, target=0) == 5
    connection = db.connect(path)
    try:
        assert not set(DOMAIN_TABLES) & _table_names(connection)  # domain gone
        assert db.current_version(path) == 0
    finally:
        connection.close()

    db.init_db(path)
    connection = db.connect(path)
    try:
        assert db.migrate_up(path) == 0  # already up, nothing re-applied
        seed_demo_world(connection)
        assert _snapshot(connection) == before  # identical state after the cycle
    finally:
        connection.close()

# --- foreign keys -------------------------------------------------------------


def test_event_requires_valid_shard_and_resource(con):
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO events (shard_id, tick, kind, resource_id, delta) VALUES (999, 0, 'faucet', 1, 1.0)"
        )


def test_recipe_input_requires_valid_recipe(con):
    con.execute("INSERT INTO shards (key, name) VALUES ('x', 'X')")
    shard_id = con.execute("SELECT id FROM shards").fetchone()[0]
    con.execute("INSERT INTO resources (shard_id, key, name) VALUES (?, 'r', 'R')", (shard_id,))
    resource_id = con.execute("SELECT id FROM resources").fetchone()[0]
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO recipe_inputs (recipe_id, resource_id, quantity) VALUES (999, ?, 1)",
            (resource_id,),
        )


def test_deleting_a_shard_cascades(con):
    seed_demo_world(con)
    for world_key in (DEMO_SHARD["key"], "tidewall"):
        con.execute("DELETE FROM shards WHERE key = ?", (world_key,))
    for table in DOMAIN_TABLES:
        assert con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


# --- unique constraints -------------------------------------------------------


def test_resource_key_unique_per_shard(con):
    seed_demo_world(con)
    shard_id = con.execute("SELECT id FROM shards").fetchone()[0]
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO resources (shard_id, key, name) VALUES (?, 'iron_ore', 'Dupe')",
            (shard_id,),
        )
    con.execute("INSERT INTO shards (key, name) VALUES ('second', 'Second')")
    other_shard = con.execute("SELECT id FROM shards WHERE key = 'second'").fetchone()[0]
    con.execute(
        "INSERT INTO resources (shard_id, key, name) VALUES (?, 'iron_ore', 'Other world')",
        (other_shard,),
    )  # same key in another shard is fine


def test_faucet_key_unique_per_shard(con):
    seed_demo_world(con)
    row = con.execute("SELECT shard_id, resource_id FROM faucets LIMIT 1").fetchone()
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO faucets (shard_id, resource_id, key, name, rate) VALUES (?, ?, 'iron_mine', 'Dupe', 1.0)",
            tuple(row),
        )


def test_events_dedupe_on_reingest(con):
    seed_demo_world(con)
    row = con.execute(
        "SELECT shard_id, tick, resource_id FROM events WHERE kind = 'faucet' LIMIT 1"
    ).fetchone()
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO events (shard_id, tick, kind, resource_id, delta, actor) "
            "VALUES (?, ?, 'faucet', ?, 1.0, 'iron_mine')",
            tuple(row),
        )


# --- CHECK guards -------------------------------------------------------------


def test_check_constraints_reject_bad_values(con):
    seed_demo_world(con)
    row = con.execute("SELECT shard_id, resource_id FROM faucets LIMIT 1").fetchone()
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO faucets (shard_id, resource_id, key, name, rate) VALUES (?, ?, 'zero', 'Zero', 0)",
            tuple(row),
        )
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO events (shard_id, tick, kind, resource_id, delta) VALUES (?, 0, 'adjust', ?, 0)",
            tuple(row),
        )
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO events (shard_id, kind, resource_id, delta) VALUES (?, 'nope', ?, 1)",
            tuple(row),
        )
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO resources (shard_id, key, name, category) VALUES (?, 'x', 'X', 'exotic')",
            (row["shard_id"],),
        )


# --- seed ---------------------------------------------------------------------


def test_seed_produces_non_empty_demo_worlds(con):
    counts = seed_demo_world(con)
    assert counts["shards"] == 2
    assert counts["resources"] == 12  # 8 emberfall + 4 tidewall, disjoint keys
    assert counts["faucets"] == 7
    assert counts["sinks"] == 6
    assert counts["recipes"] == 6
    assert counts["events"] > 0
    shard = con.execute(
        "SELECT key, name FROM shards WHERE key = ?", (DEMO_SHARD["key"],)
    ).fetchone()
    assert (shard["key"], shard["name"]) == (DEMO_SHARD["key"], DEMO_SHARD["name"])

    faucets_in = con.execute("SELECT COALESCE(SUM(delta), 0) FROM events WHERE kind = 'faucet'").fetchone()[0]
    sinks_out = con.execute("SELECT COALESCE(SUM(delta), 0) FROM events WHERE kind = 'sink'").fetchone()[0]
    assert faucets_in > 0
    assert sinks_out < 0  # sinks destroy, faucets create


def test_seed_is_idempotent(con):
    first = seed_demo_world(con)
    second = seed_demo_world(con)
    assert second == first  # no duplicate rows on re-run
    assert con.execute("SELECT COUNT(*) FROM shards").fetchone()[0] == 2


def test_seed_reset_rebuilds_identically(con):
    seed_demo_world(con)
    snapshot = _snapshot(con)
    seed_demo_world(con, reset=True)
    assert _snapshot(con) == snapshot
