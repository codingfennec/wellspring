# Wellspring

Resource-flow balance studio for persistent game worlds: model faucets, sinks,
and crafting recipes, ingest events, simulate, and read flows and metrics.

## Vertical slice 0.1.0

- FastAPI + SQLite backend with `GET /api/health` → `{status, version, db_ok}`.
- React + Vite + Tailwind v4 SPA implementing the DESIGN.md art direction
  (ink-slate canvas, teal accent, Space Grotesk + IBM Plex Mono).
- One start script boots both from a single origin.

## Run

```bash
./start.sh            # builds SPA if needed, serves on $PORT (default 8000)
```

Dev: `.venv/bin/python -m uvicorn backend.main:app --port 8000` and
`npm --prefix frontend run dev`.

## Test

```bash
.venv/bin/python -m pytest tests/ -q          # API integration
node scripts/smoke.cjs                        # Playwright smoke (from /home/anas)
```

## Layout

- `backend/` — FastAPI app, SQLite layer
- `frontend/` — Vite React SPA
- `tests/` — pytest integration tests
- `scripts/smoke.cjs` — headless browser smoke test
- `DESIGN.md` — fixed art direction
- `AGENTS.md` — stack, conventions, module map

Engine (shards, resources, flows, simulation, analytics) lands in later
milestones; see CHANGELOG.md.