# AGENTS.md — Wellspring workspace conventions

Stack and conventions for every milestone. Read DESIGN.md for the art
direction; it is binding.

## Stack

- Backend: FastAPI + uvicorn, SQLite under `data/` (gitignored), pytest +
  httpx for tests. Python venv at `.venv`.
- Frontend: React 18 + Vite + Tailwind v4 (`@tailwindcss/vite`), TypeScript
  strict. Theme tokens live in `frontend/src/index.css` (`--color-*`,
  `--font-*`).
- Production: one process. `./start.sh` builds the SPA if needed and serves
  API + SPA from FastAPI on `0.0.0.0:$PORT`. Dev: vite proxies `/api` to :8000.

## Module map

| Path | Role |
| --- | --- |
| `backend/main.py` | app factory, health/config routes, SPA static serving |
| `backend/db.py` | SQLite connections, migration runner, `ping()` |
| `backend/migrations.py` | explicit up/down migration scripts (v2 = domain schema) |
| `backend/seed.py` | demo-world seed (`python -m backend.seed [--reset]`) |
| `backend/paths.py` | data dir, DB path, dist dir, version |
| `frontend/src/App.tsx` | shell: rail + canvas + inspector, view state |
| `frontend/src/nav.ts` | view registry (id, label, icon) |
| `frontend/src/api.ts` | typed fetch helpers |
| `frontend/src/hooks/useHealth.ts` | health probe state machine |
| `frontend/src/components/` | TopBar, Rail, Inspector, ui primitives, icons |
| `frontend/src/views/` | Overview, Placeholder (empty states) |
| `tests/test_api.py` | API integration (health 200, db_ok, 404) |
| `tests/test_schema.py` | migration reversibility, FK/unique/CHECK, seed |
| `scripts/smoke.cjs` | Playwright smoke: health + rendered shell, both widths |

## Conventions

- Keep files compact (~200–350 lines). Split routes / DB / UI by concern.
- Numbers always render in IBM Plex Mono; palette only via Tailwind tokens.
- Every control is intentionally styled; no browser defaults.
- Mobile ≤390px: rail collapses, zero horizontal overflow, touch targets ≥36px.
- No dead buttons: every control either works or is absent.
- Commit incrementally; verify with build + pytest + Playwright before done.

## Planned engine milestones

Schema + demo seed are done (v2 migrations, `backend.seed`). Next: event
ingest (CSV/JSON) → simulation (conservation invariant, bucket accumulation)
→ analytics → counterfactual diff → export round-trip, each with UI. Engine
code goes in `backend/` (`engine/` subpackage) with unit tests in `tests/`.