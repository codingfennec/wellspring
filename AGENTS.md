# AGENTS.md — Wellspring workspace conventions

Stack and conventions for every milestone. Read DESIGN.md for the art
direction; it is binding.

## Stack

- Backend: FastAPI + uvicorn, SQLite under `data/` (gitignored), PyYAML for
  model export, pytest + httpx for tests. Python venv at `.venv`
  (`requirements.txt` pins the deps).
- Frontend: React 18 + Vite + Tailwind v4 (`@tailwindcss/vite`), TypeScript
  strict. Theme tokens live in `frontend/src/index.css` (`--color-*`,
  `--font-*`).
- Production: one process. `./start.sh` builds the SPA if needed and serves
  API + SPA from FastAPI on `0.0.0.0:$PORT`. Dev: vite proxies `/api` to :8000.

## Module map

| Path | Role |
| --- | --- |
| `backend/main.py` | app factory, health/config routes, SPA static serving |
| `backend/db.py` | SQLite connections, migration runner, `ping()`, demo-account seeding |
| `backend/auth.py` | PBKDF2 password hashing, HMAC-signed cookie sessions, `require_editor` gating |
| `backend/migrations.py` | explicit up/down migration scripts (v2 domain, v3 ingest, v4 snapshots, v5 counterfactual, v6 auth) |
| `backend/ingest.py` | event validation + CSV/JSON batch persistence |
| `backend/engine/flows.py` | pure time-weighted faucet/sink bucket accumulation |
| `backend/engine/flowgraph.py` | pure flow-graph builder: nodes per layer, per-edge throughput from events (actor-disambiguated) |
| `backend/engine/recipes.py` | pure recipe-graph expansion: demand, edges, cycles, depth cap |
| `backend/engine/metrics.py` | pure balance metrics: inflation index, sink/faucet ratio, velocity, dead resources |
| `backend/engine/simulate.py` | pure simulation runner: model flows + timestamped events → accumulation, metrics, conservation |
| `backend/engine/counterfactual.py` | pure perturbation scaling (model copies) + signed baseline diff |
| `backend/engine/compare.py` | pure cross-shard comparison: signed metric deltas, union resource rows, mismatch + dead-set diffs |
| `backend/engine/snapshotdiff.py` | pure pairwise snapshot diff: ordered change-log entries (metrics, resources, dead set, conservation) |
| `backend/routes.py` | `POST /api/events`, `POST /api/events/csv` (editor-gated), `GET /api/events` |
| `backend/routes_auth.py` | `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me` |
| `backend/routes_compare.py` | `GET /api/shards/compare?a=&b=` (two-shard comparison document) |
| `backend/routes_dashboard.py` | `GET /api/shards/{key}/dashboard` (metrics + top edges + resource detail) |
| `backend/routes_graph.py` | `GET /api/shards/{key}/graph` (renderable flow graph) |
| `backend/routes_recipes.py` | `POST /api/recipes/expand` (pure graph expansion) |
| `backend/routes_metrics.py` | `POST /api/metrics/balance` (balance metric set) |
| `backend/modelio.py` | pure model export/import: JSON/YAML serialization, strict validation, fresh-shard import |
| `backend/routes_modelio.py` | `GET /api/shards/{key}/export?format=`, `POST /api/models/import` (editor-gated) |
| `backend/routes_simulations.py` | `GET /api/shards`, `POST /api/simulations` (editor-gated), `GET /api/simulations(/{id})` |
| `backend/routes_snapshots.py` | `GET /api/snapshots/diff` (pairwise), `GET /api/shards/{key}/changelog` (chronological versions) |
| `backend/adapters.py` | outbound fetch with explicit timeout (future adapters) |
| `backend/seed.py` | demo-world seed, two ecologies (Emberfall Reach + Tidewall Haven; `python -m backend.seed [--reset]`) |
| `backend/paths.py` | data dir, DB path, dist dir, version |
| `frontend/src/App.tsx` | shell: rail + canvas + inspector, view state |
| `frontend/src/nav.ts` | view registry (id, label, icon) |
| `frontend/src/api.ts` | typed fetch helpers (health, auth, ingest, events, simulations, graph, metrics, compare) |
| `frontend/src/hooks/useHealth.ts` | health probe state machine |
| `frontend/src/hooks/useSession.ts` | session state machine: probe `/api/auth/me`, sign in/out |
| `frontend/src/components/` | TopBar, Rail, Inspector, ui primitives (Button/Chip/Stat/EmptyState/LoadingState/ErrorState), icons |
| `frontend/src/views/` | Login (auth gate), Overview, Flows (recipe expansion), Canvas (flow graph SVG), Metrics (balance), Compare (shard vs shard), Simulations (runs + snapshots + counterfactual panel), Changelog (version history + pairwise diff), Ingest, Transfer (model export/import), Placeholder |
| `frontend/src/views/Transfer.tsx` | model transfer: shard picker + JSON/YAML export (download/copy), file/paste import into a fresh shard, validation errors |
| `frontend/src/views/Compare.tsx` | two-shard comparison: pickers + swap, metric delta cards, mismatch chips, union resource table |
| `frontend/src/views/Counterfactual.tsx` | what-if editor: perturbation rows, baseline picker, run + poll |
| `frontend/src/views/DiffCard.tsx` | baseline vs counterfactual side-by-side, signed deltas |
| `frontend/src/views/canvas/` | column layout + SVG renderer for the flow graph |
| `frontend/src/views/metrics/` | sortable per-resource table (rows open the inspector) |
| `tests/test_api.py` | API integration (health 200, db_ok, 404) |
| `tests/test_schema.py` | migration reversibility, FK/unique/CHECK, seed |
| `tests/test_ingest.py` | ingest validation unit tests |
| `tests/test_events_api.py` | ingest API: valid/invalid/empty/oversized |
| `tests/test_engine_flows.py` | flow engine unit tests (buckets, overlap, determinism) |
| `tests/test_flowgraph.py` | flow-graph builder unit tests (throughput, actor disambiguation, empty events) |
| `tests/test_flowgraph_api.py` | graph API: seeded-world edges + totals, unknown shard 404 |
| `tests/test_engine_recipes.py` | recipe expansion unit tests (chains, branches, cycles, depth cap) |
| `tests/test_engine_metrics.py` | balance metrics unit tests (known values, dead resources, edge cases) |
| `tests/test_engine_simulate.py` | simulation runner unit tests (known values, skipped events, empty shard, determinism) |
| `tests/test_simulations_api.py` | simulation API: seeded-world run, polling, listing, structured errors |
| `tests/test_engine_counterfactual.py` | counterfactual unit tests (−20% known deltas, diff signs, nulls) |
| `tests/test_counterfactual_api.py` | counterfactual API: perturbed run + diff, validation, baseline refs |
| `tests/test_engine_snapshotdiff.py` | snapshot diff unit tests (metric/resource/dead/conservation entries, identical + empty diffs) |
| `tests/test_engine_compare.py` | cross-shard comparison unit tests (deltas, mismatched sets, null ratios, determinism) |
| `tests/test_snapshotdiff_api.py` | snapshot API: pairwise diff, chronological changelog, 404/422 validation |
| `tests/test_compare_api.py` | compare API: seeded ecologies known values, mismatch sets, 404/422, no-data shard |
| `tests/test_recipes_api.py` | recipe expand API: valid, cyclic, capped, malformed |
| `tests/test_metrics_api.py` | balance metrics API: known values, null ratios, malformed |
| `tests/test_modelio.py` | model export/import unit tests: fixture round-trips (byte-equivalent), validation errors, collisions |
| `tests/test_modelio_api.py` | model transfer API: export formats, import round-trip, 401/403/404/409/422 |
| `tests/test_dashboard_api.py` | shard dashboard API: seeded totals, resource detail, top edges, 404, empty shard |
| `tests/test_auth.py` | auth unit tests: hashing round-trip, cookie sign/unsign, expired/tampered sessions |
| `tests/test_auth_api.py` | auth API: demo logins, 401/403 gating, logout, expired + forged cookies |
| `tests/fixtures/` | committed model export fixtures (`emberfall_model.json`/`.yaml`) for round-trip tests |
| `tests/test_adapters.py` | adapter timeout enforcement |
| `scripts/smoke.cjs` | Playwright smoke: login gate, role gating, core flows at both widths, reload persistence |
| `scripts/demo.cjs` | records `docs/demo.webm` (~10s core walkthrough) via Playwright video capture |
| `docs/demo.webm` | committed demo recording, embedded in README |

## Conventions

- Keep files compact (~200–350 lines). Split routes / DB / UI by concern.
- Numbers always render in IBM Plex Mono; palette only via Tailwind tokens.
- Every control is intentionally styled; no browser defaults.
- Mobile ≤390px: rail collapses, zero horizontal overflow, touch targets ≥36px.
- No dead buttons: every control either works or is absent.
- Commit incrementally; verify with build + pytest + Playwright before done.

## Planned engine milestones

Schema + demo seed + event ingest are done (v2/v3 migrations, `backend.seed`,
`backend/ingest.py`, Ingest view). Flow engine accumulation is done
(`backend/engine/flows.py`, pure, unit-tested). Recipe graph expansion is done
(`backend/engine/recipes.py`, `POST /api/recipes/expand`, Flows view). Balance
metrics are done (`backend/engine/metrics.py`, `POST /api/metrics/balance`,
Metrics view: inflation index, sink/faucet ratio, velocity, dead resources).
Simulation is done (`backend/engine/simulate.py`, v4 snapshots migration,
`POST /api/simulations` + status polling, Simulations view). The flow canvas is
done (`backend/engine/flowgraph.py`, `GET /api/shards/{key}/graph`, Canvas view:
gather → craft → consume SVG graph, per-edge throughput, hover/inspect, empty
state). The metrics dashboard is done (`backend/routes_dashboard.py`,
`GET /api/shards/{key}/dashboard`, Metrics view: five metric groups, sortable
resource table, inspector drawer with faucets/sinks/recipes). The
counterfactual simulation is done (`backend/engine/counterfactual.py`, v5
perturbations/baseline columns, `POST /api/simulations` with
`perturbations`+`baseline`, Simulations view: perturbation rows + DiffCard
side-by-side signed deltas). Snapshot diffing and the change log are done
(`backend/engine/snapshotdiff.py`, `GET /api/snapshots/diff` pairwise diff,
`GET /api/shards/{key}/changelog` chronological versions, Changelog view:
version history with expandable diffs + any-two-version compare). Multi-shard
comparison is done (`backend/engine/compare.py`, v2-seed two ecologies,
`GET /api/shards/compare?a=&b=`, Compare view: shard pickers + swap, metric
delta cards, mismatch chips, union resource table). Session auth is done
(`backend/auth.py`, v6 users/sessions migration, PBKDF2 hashing, HMAC-signed
cookie sessions from `WELLSPRING_SESSION_SECRET`, `require_editor` gating on
events + simulations writes; Login view, `useSession` hook, role chip + sign-out
in the top bar, viewer read-only notes in Ingest/Simulations).
Model export/import is done
(`backend/modelio.py`, `GET /api/shards/{key}/export?format=json|yaml`,
`POST /api/models/import` editor-gated; Transfer view: export download/copy +
import into a fresh shard; committed fixtures prove byte-equivalent
round-trips). The polish pass is done (shared `LoadingState`/`ErrorState`
primitives in `components/ui.tsx` — every view has a defined empty/loading/
error state with retry; keyboard a11y: focusable graph nodes/edges, `aria-sort`
on sortable tables, `aria-expanded` toggles; DESIGN.md "States" +
"Accessibility" sections are binding). Engine code goes in
`backend/engine/` with unit tests in `tests/`. Any outbound fetch used by adapters must go through
`backend/adapters.fetch_json`, which enforces an explicit timeout.