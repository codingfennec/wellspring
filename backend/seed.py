"""Seed a small demo world so later UI tasks have real data to render.

The demo shard is **Emberfall Reach**: a volcanic frontier world with a
mining economy (iron, copper, coal), a forge chain (ore → ingots → steel),
and a bread supply line (wheat → bread). Ten ticks of faucet, sink, and
recipe events are generated from the model itself, so flows stay
self-consistent.

Run directly:

    .venv/bin/python -m backend.seed            # seed once (no-op if present)
    .venv/bin/python -m backend.seed --reset    # wipe and reseed
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .db import connect, init_db
from .migrations import DOMAIN_TABLES

DEMO_SHARD = {
    "key": "emberfall",
    "name": "Emberfall Reach",
    "description": "Volcanic frontier world: mining economy with a forge chain and a bread supply line.",
}

DEMO_RESOURCES = [
    {"key": "iron_ore", "name": "Iron Ore", "category": "raw", "unit": "kg"},
    {"key": "copper_ore", "name": "Copper Ore", "category": "raw", "unit": "kg"},
    {"key": "coal", "name": "Coal", "category": "fuel", "unit": "kg"},
    {"key": "wheat", "name": "Wheat", "category": "raw", "unit": "kg"},
    {"key": "iron_ingot", "name": "Iron Ingot", "category": "refined", "unit": "unit"},
    {"key": "copper_ingot", "name": "Copper Ingot", "category": "refined", "unit": "unit"},
    {"key": "steel_ingot", "name": "Steel Ingot", "category": "refined", "unit": "unit"},
    {"key": "bread", "name": "Bread", "category": "food", "unit": "unit"},
]

DEMO_FAUCETS = [
    {"key": "iron_mine", "name": "Iron Mine", "resource": "iron_ore", "rate": 12.0},
    {"key": "copper_pit", "name": "Copper Pit", "resource": "copper_ore", "rate": 6.0},
    {"key": "coal_seam", "name": "Coal Seam", "resource": "coal", "rate": 9.0},
    {"key": "wheat_field", "name": "Wheat Field", "resource": "wheat", "rate": 15.0},
]

DEMO_SINKS = [
    {"key": "ore_weathering", "name": "Ore Weathering", "resource": "iron_ore", "rate": 1.5},
    {"key": "wheat_spoilage", "name": "Wheat Spoilage", "resource": "wheat", "rate": 2.0},
    {"key": "bread_consumption", "name": "Bread Consumption", "resource": "bread", "rate": 8.0},
]

DEMO_RECIPES = [
    {"key": "smelt_iron", "name": "Smelt Iron", "inputs": {"iron_ore": 2.0, "coal": 1.0}, "outputs": {"iron_ingot": 1.0}},
    {"key": "smelt_copper", "name": "Smelt Copper", "inputs": {"copper_ore": 2.0, "coal": 1.0}, "outputs": {"copper_ingot": 1.0}},
    {"key": "forge_steel", "name": "Forge Steel", "inputs": {"iron_ingot": 1.0, "coal": 2.0}, "outputs": {"steel_ingot": 1.0}},
    {"key": "bake_bread", "name": "Bake Bread", "inputs": {"wheat": 3.0}, "outputs": {"bread": 1.0}},
]

# Recipe runs per tick, 0..9. Faucets and sinks fire every tick.
DEMO_TICKS = 10
DEMO_SCHEDULE: dict[int, list[str]] = {
    1: ["bake_bread"],
    2: ["smelt_iron"],
    3: ["smelt_copper"],
    4: ["bake_bread"],
    5: ["smelt_iron"],
    6: ["forge_steel"],
    7: ["smelt_copper", "bake_bread"],
    8: ["smelt_iron"],
    9: ["forge_steel"],
}

_RECIPES_BY_KEY = {recipe["key"]: recipe for recipe in DEMO_RECIPES}


def _counts(con) -> dict[str, int]:
    return {
        table: con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ["shards", "resources", "faucets", "sinks", "recipes", "events"]
    }


def seed_demo_world(con, *, reset: bool = False) -> dict[str, int]:
    """Insert the demo world inside one transaction; returns row counts.

    Idempotent: with ``reset=False`` an existing demo shard short-circuits
    and current counts are returned. With ``reset=True`` every domain table
    is wiped first (children before parents).
    """
    con.execute("BEGIN")
    try:
        if reset:
            for table in DOMAIN_TABLES:
                con.execute(f"DELETE FROM {table}")
            # Restart autoincrement counters so reseeding is deterministic.
            if con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'sqlite_sequence'"
            ).fetchone():
                con.execute("DELETE FROM sqlite_sequence")
        existing = con.execute(
            "SELECT id FROM shards WHERE key = ?", (DEMO_SHARD["key"],)
        ).fetchone()
        if existing:
            counts = _counts(con)
            con.execute("COMMIT")
            return counts

        shard_id = con.execute(
            "INSERT INTO shards (key, name, description) VALUES (?, ?, ?)",
            (DEMO_SHARD["key"], DEMO_SHARD["name"], DEMO_SHARD["description"]),
        ).lastrowid

        resource_ids: dict[str, int] = {}
        for resource in DEMO_RESOURCES:
            resource_ids[resource["key"]] = con.execute(
                "INSERT INTO resources (shard_id, key, name, category, unit) VALUES (?, ?, ?, ?, ?)",
                (shard_id, resource["key"], resource["name"], resource["category"], resource["unit"]),
            ).lastrowid

        for faucet in DEMO_FAUCETS:
            con.execute(
                "INSERT INTO faucets (shard_id, resource_id, key, name, rate) VALUES (?, ?, ?, ?, ?)",
                (shard_id, resource_ids[faucet["resource"]], faucet["key"], faucet["name"], faucet["rate"]),
            )
        for sink in DEMO_SINKS:
            con.execute(
                "INSERT INTO sinks (shard_id, resource_id, key, name, rate) VALUES (?, ?, ?, ?, ?)",
                (shard_id, resource_ids[sink["resource"]], sink["key"], sink["name"], sink["rate"]),
            )

        for recipe in DEMO_RECIPES:
            recipe_id = con.execute(
                "INSERT INTO recipes (shard_id, key, name) VALUES (?, ?, ?)",
                (shard_id, recipe["key"], recipe["name"]),
            ).lastrowid
            for resource_key, quantity in recipe["inputs"].items():
                con.execute(
                    "INSERT INTO recipe_inputs (recipe_id, resource_id, quantity) VALUES (?, ?, ?)",
                    (recipe_id, resource_ids[resource_key], quantity),
                )
            for resource_key, quantity in recipe["outputs"].items():
                con.execute(
                    "INSERT INTO recipe_outputs (recipe_id, resource_id, quantity) VALUES (?, ?, ?)",
                    (recipe_id, resource_ids[resource_key], quantity),
                )

        for tick in range(DEMO_TICKS):
            for faucet in DEMO_FAUCETS:
                con.execute(
                    "INSERT INTO events (shard_id, tick, kind, resource_id, delta, actor, note) "
                    "VALUES (?, ?, 'faucet', ?, ?, ?, ?)",
                    (shard_id, tick, resource_ids[faucet["resource"]], faucet["rate"],
                     faucet["key"], f"{faucet['name']} output"),
                )
            for sink in DEMO_SINKS:
                con.execute(
                    "INSERT INTO events (shard_id, tick, kind, resource_id, delta, actor, note) "
                    "VALUES (?, ?, 'sink', ?, ?, ?, ?)",
                    (shard_id, tick, resource_ids[sink["resource"]], -sink["rate"],
                     sink["key"], f"{sink['name']} loss"),
                )
            for recipe_key in DEMO_SCHEDULE.get(tick, []):
                recipe = _RECIPES_BY_KEY[recipe_key]
                for resource_key, quantity in recipe["inputs"].items():
                    con.execute(
                        "INSERT INTO events (shard_id, tick, kind, resource_id, delta, actor, note) "
                        "VALUES (?, ?, 'recipe', ?, ?, ?, ?)",
                        (shard_id, tick, resource_ids[resource_key], -quantity,
                         recipe_key, f"{recipe['name']} consumes"),
                    )
                for resource_key, quantity in recipe["outputs"].items():
                    con.execute(
                        "INSERT INTO events (shard_id, tick, kind, resource_id, delta, actor, note) "
                        "VALUES (?, ?, 'recipe', ?, ?, ?, ?)",
                        (shard_id, tick, resource_ids[resource_key], quantity,
                         recipe_key, f"{recipe['name']} yields"),
                    )

        counts = _counts(con)
        con.execute("COMMIT")
        return counts
    except Exception:
        con.execute("ROLLBACK")
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed the Wellspring demo world")
    parser.add_argument("--reset", action="store_true", help="wipe domain tables before seeding")
    parser.add_argument("--db", type=Path, default=None, help="database path (default: data/wellspring.db)")
    args = parser.parse_args(argv)

    init_db(args.db)
    con = connect(args.db)
    try:
        counts = seed_demo_world(con, reset=args.reset)
    finally:
        con.close()
    print("seeded demo world:", ", ".join(f"{k}={v}" for k, v in counts.items() if v))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
