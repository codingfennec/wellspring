"""Seed the demo worlds so the UI has real data to render.

Two ecologies are seeded so cross-shard comparison has meaningful input:

- **Emberfall Reach** — volcanic frontier: mining economy (iron, copper,
  coal), a forge chain (ore → ingots → steel), and a bread supply line.
- **Tidewall Haven** — coastal delta: fishing economy with salt evaporation
  and a pearl-diving trade. Its resource set is disjoint from Emberfall's,
  which makes the two ecologies a genuine mismatched comparison.

Events are generated from each model (faucets/sinks fire every tick, recipes
follow a per-shard schedule), so flows stay self-consistent.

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

TIDE_SHARD = {
    "key": "tidewall",
    "name": "Tidewall Haven",
    "description": "Coastal delta world: fishing economy with salt evaporation and a pearl-diving trade.",
}

# Disjoint from Emberfall's resource set — a genuine mismatched comparison.
TIDE_RESOURCES = [
    {"key": "fish", "name": "Fish", "category": "raw", "unit": "kg"},
    {"key": "kelp", "name": "Kelp", "category": "raw", "unit": "kg"},
    {"key": "salt", "name": "Salt", "category": "refined", "unit": "kg"},
    {"key": "pearl", "name": "Pearl", "category": "other", "unit": "unit"},
]

TIDE_FAUCETS = [
    {"key": "fish_school", "name": "Fish School", "resource": "fish", "rate": 10.0},
    {"key": "kelp_bed", "name": "Kelp Bed", "resource": "kelp", "rate": 6.0},
    {"key": "brine_seep", "name": "Brine Seep", "resource": "salt", "rate": 3.0},
]

TIDE_SINKS = [
    {"key": "fish_predation", "name": "Fish Predation", "resource": "fish", "rate": 4.0},
    {"key": "kelp_rot", "name": "Kelp Rot", "resource": "kelp", "rate": 2.0},
    {"key": "pearl_trade", "name": "Pearl Trade", "resource": "pearl", "rate": 1.0},
]

TIDE_RECIPES = [
    {"key": "dry_salt", "name": "Dry Salt", "inputs": {"kelp": 2.0}, "outputs": {"salt": 3.0}},
    {"key": "pearl_dive", "name": "Pearl Dive", "inputs": {"kelp": 1.0, "fish": 1.0}, "outputs": {"pearl": 1.0}},
]

TIDE_SCHEDULE: dict[int, list[str]] = {
    1: ["dry_salt"],
    2: ["pearl_dive"],
    3: ["dry_salt"],
    4: ["pearl_dive"],
    5: ["dry_salt"],
    6: ["pearl_dive"],
    7: ["dry_salt"],
    8: ["pearl_dive"],
    9: ["dry_salt"],
}

DEMO_TICKS = 10

World = dict  # shard + resources + faucets + sinks + recipes + schedule bundle
WORLDS: list[World] = [
    {"shard": DEMO_SHARD, "resources": DEMO_RESOURCES, "faucets": DEMO_FAUCETS,
     "sinks": DEMO_SINKS, "recipes": DEMO_RECIPES, "schedule": DEMO_SCHEDULE},
    {"shard": TIDE_SHARD, "resources": TIDE_RESOURCES, "faucets": TIDE_FAUCETS,
     "sinks": TIDE_SINKS, "recipes": TIDE_RECIPES, "schedule": TIDE_SCHEDULE},
]


def _counts(con) -> dict[str, int]:
    return {
        table: con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ["shards", "resources", "faucets", "sinks", "recipes", "events"]
    }


def _seed_world(con, world: dict) -> None:
    """Insert one world inside the current transaction; skip if present."""
    shard = world["shard"]
    existing = con.execute("SELECT id FROM shards WHERE key = ?", (shard["key"],)).fetchone()
    if existing:
        return

    shard_id = con.execute(
        "INSERT INTO shards (key, name, description) VALUES (?, ?, ?)",
        (shard["key"], shard["name"], shard["description"]),
    ).lastrowid

    resource_ids: dict[str, int] = {}
    for resource in world["resources"]:
        resource_ids[resource["key"]] = con.execute(
            "INSERT INTO resources (shard_id, key, name, category, unit) VALUES (?, ?, ?, ?, ?)",
            (shard_id, resource["key"], resource["name"], resource["category"], resource["unit"]),
        ).lastrowid

    for faucet in world["faucets"]:
        con.execute(
            "INSERT INTO faucets (shard_id, resource_id, key, name, rate) VALUES (?, ?, ?, ?, ?)",
            (shard_id, resource_ids[faucet["resource"]], faucet["key"], faucet["name"], faucet["rate"]),
        )
    for sink in world["sinks"]:
        con.execute(
            "INSERT INTO sinks (shard_id, resource_id, key, name, rate) VALUES (?, ?, ?, ?, ?)",
            (shard_id, resource_ids[sink["resource"]], sink["key"], sink["name"], sink["rate"]),
        )

    recipes_by_key = {recipe["key"]: recipe for recipe in world["recipes"]}
    for recipe in world["recipes"]:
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
        for faucet in world["faucets"]:
            con.execute(
                "INSERT INTO events (shard_id, tick, kind, resource_id, delta, actor, note) "
                "VALUES (?, ?, 'faucet', ?, ?, ?, ?)",
                (shard_id, tick, resource_ids[faucet["resource"]], faucet["rate"],
                 faucet["key"], f"{faucet['name']} output"),
            )
        for sink in world["sinks"]:
            con.execute(
                "INSERT INTO events (shard_id, tick, kind, resource_id, delta, actor, note) "
                "VALUES (?, ?, 'sink', ?, ?, ?, ?)",
                (shard_id, tick, resource_ids[sink["resource"]], -sink["rate"],
                 sink["key"], f"{sink['name']} loss"),
            )
        for recipe_key in world["schedule"].get(tick, []):
            recipe = recipes_by_key[recipe_key]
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


def seed_demo_world(con, *, reset: bool = False) -> dict[str, int]:
    """Insert all demo worlds inside one transaction; returns row counts.

    Idempotent: a world whose shard key already exists is skipped, so
    re-running never duplicates rows. With ``reset=True`` every domain table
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
        for world in WORLDS:
            _seed_world(con, world)
        counts = _counts(con)
        con.execute("COMMIT")
        return counts
    except Exception:
        con.execute("ROLLBACK")
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed the Wellspring demo worlds")
    parser.add_argument("--reset", action="store_true", help="wipe domain tables before seeding")
    parser.add_argument("--db", type=Path, default=None, help="database path (default: data/wellspring.db)")
    args = parser.parse_args(argv)

    init_db(args.db)
    con = connect(args.db)
    try:
        counts = seed_demo_world(con, reset=args.reset)
    finally:
        con.close()
    print("seeded demo worlds:", ", ".join(f"{k}={v}" for k, v in counts.items() if v))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())