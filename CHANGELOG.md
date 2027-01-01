# Changelog

## 0.2.0 — domain schema + demo seed

- Explicit up/down migrations (`backend/migrations.py`); v2 models shards,
  resources, faucets, sinks, recipes (+ inputs/outputs), and events with FK
  cascades, per-shard unique keys, and CHECK guards. `schema_migrations`
  registry makes `init_db` idempotent and `migrate_down` reversible.
- `backend/db.py` grows the migration runner (`migrate_up` / `migrate_down` /
  `current_version`) on autocommit connections with FK enforcement.
- `python -m backend.seed [--reset]` loads the Emberfall Reach demo world:
  8 resources, 4 faucets, 3 sinks, 4 recipes, 97 events over 10 ticks.
- `tests/test_schema.py`: up/down/up cycle is lossless, FK + unique + CHECK
  enforcement, seed idempotency and reset determinism.

## 0.1.0 — vertical slice scaffold

- FastAPI + SQLite backend; `GET /api/health` returns `{status, version, db_ok}`.
- Migration table foundation for future schema steps (idempotent `init_db`).
- Vite + React + Tailwind v4 SPA: left rail nav, data canvas, inspector
  drawer, health-driven Overview with loading/error/empty states.
- `start.sh` builds the SPA and serves API + SPA together on `0.0.0.0:$PORT`.
- `DESIGN.md` fixes palette, typography, layout archetype, and tone.
- pytest API integration tests + Playwright smoke script.
- run #102: Domain schema with reversible migrations
