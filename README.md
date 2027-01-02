# Wellspring

Resource-flow balance studio for persistent game worlds: model faucets, sinks,
and crafting recipes, ingest events, simulate, and read flows and metrics.

## Vertical slice 0.15.0

- FastAPI + SQLite backend with `GET /api/health` → `{status, version, db_ok}`.
- Reversible schema migrations (v2 domain schema, v3 ingest: timestamped
  events + `imports` batches) and a two-world demo seed:
  `.venv/bin/python -m backend.seed [--reset]` loads **Emberfall Reach**
  (8 resources, 4 faucets, 3 sinks, 4 recipes, 97 events) and **Tidewall
  Haven** (4 resources, 3 faucets, 3 sinks, 2 recipes, 92 events) — a coastal
  fishing ecology whose resource set is disjoint from Emberfall's, so the two
  worlds are a genuine mismatched comparison.
- Event ingest: `POST /api/events` (JSON) and `POST /api/events/csv`
  (multipart or raw CSV) validate the minimal schema
  (timestamp, actor, resource, delta, reason) per row — malformed rows are
  reported with line/field errors and valid rows still persist.
  `GET /api/events` queries ingested flows; the SPA gains an **Ingest** view
  with JSON paste, CSV upload, batch results, and a recent-events table.
- Recipe graph expansion: `backend/engine/recipes.py` converts a demand for
  finished goods into raw resource demand across the graph — per-edge
  throughput, cycle detection (flagged, never followed forever), and a depth
  cap with explicit truncations. `POST /api/recipes/expand` serves it, and
  the SPA **Flows** view renders scenarios, raw demand, and edge throughput.
- Balance metrics: `backend/engine/metrics.py` derives the world instrument
  set from accumulated flows — inflation index (`net / created`), sink-to-
  faucet ratio, per-resource velocity (net per second over the observed
  span), and dead-resource detection (created but never consumed). Worlds
  without creation report explicit no-data instead of inventing ratios.
  `POST /api/metrics/balance` serves it, and the SPA **Metrics** view reads
  scenarios, balance verdicts, stat tiles, and per-resource breakdowns.
- Simulation runner: `backend/engine/simulate.py` executes the engine over a
  shard model in a chosen time range — time-weighted faucet/sink flows plus
  timestamped events bucketed by timestamp — and persists each run as a named
  snapshot (reversible v4 migration, `running` → `done`/`failed`).
  `POST /api/simulations` triggers a run, `GET /api/simulations/{id}` polls
  its status, `GET /api/shards` lists worlds; the SPA **Simulations** view
  triggers, polls, and renders the conservation verdict, dead-resource
  alerts, stat tiles, and snapshot history.
- Flow canvas: `backend/engine/flowgraph.py` builds the shard's live
  gather → craft → consume network (per-edge throughput aggregated from
  events, actor-disambiguated). `GET /api/shards/{key}/graph` serves it, and
  the SPA **Canvas** view renders the SVG graph with throughput labels, hover
  focus + click-to-pin inspection, stat tiles, and an explicit empty state
  for shards with no events.
- Metrics dashboard: `GET /api/shards/{key}/dashboard` bundles the balance
  metric set, top-5 flow edges, and per-resource detail (faucets, sinks,
  recipe roles) in one call. The SPA **Metrics** view renders the verdict
  banner, stat tiles, top edges, and a sortable resource table; selecting a
  row opens the **inspector drawer** with that resource's faucets, sinks, and
  recipes (bottom sheet on mobile).
- Counterfactual simulation: `backend/engine/counterfactual.py` scales a
  *copy* of the model (faucet/sink rates by key, recipe yields by event
  actor) and diffs the re-run against a stored baseline snapshot — signed
  deltas per metric and per resource, dead-resource gained/lost, null-safe
  ratios. `POST /api/simulations` accepts `perturbations` + `baseline`; the
  SPA **Simulations** view shows baseline vs counterfactual side by side with
  amber/teal signed-delta styling.
- Snapshot diffing: `backend/engine/snapshotdiff.py` turns any two stored
  versions into an ordered change log (metric moves, resource add/remove and
  field deltas, status flips, dead-set changes, conservation verdict).
  `GET /api/snapshots/diff?from=&to=` diffs any two completed snapshots of a
  shard; `GET /api/shards/{key}/changelog` lists every version oldest-first
  with its diff against the previous one. The SPA **Change log** view renders
  the version history with expandable change rows and an any-two-version
  compare table — the productized replacement for a hand-written build log.
- Multi-shard comparison: `backend/engine/compare.py` (pure) sides two
  dashboard payloads against each other — signed world-metric deltas
  (right − left, null-safe), a union resource table with per-side nets and
  mismatch markers, dead-set gained/lost, and explicit only-left/only-right
  lists. `GET /api/shards/compare?a=&b=` serves it; the SPA **Compare** view
  picks two shards (with swap), shows metric delta cards, a verdict line, and
  a sortable union table that surfaces divergent ecologies in one view.
- Session auth: `backend/auth.py` stores PBKDF2-HMAC-SHA256 password digests
  (never plaintext) and issues cookie sessions signed with HMAC-SHA256 under
  `WELLSPRING_SESSION_SECRET` (read from the environment; unset falls back to
  an ephemeral per-process secret with a warning — nothing hardcoded). Demo
  accounts seed idempotently: `worldsmith` (editor) and `scout` (viewer),
  shared demo password `wellspring-demo`. Write endpoints (`POST /api/events`,
  `POST /api/events/csv`, `POST /api/simulations`) answer 401 without a valid
  session and 403 for viewers; reads stay open. The SPA gates behind a Login
  view, shows the role chip + sign-out in the top bar, and swaps write forms
  for read-only notes when signed in as a viewer.
- Model transfer: `backend/modelio.py` exports a shard's full model —
  resources, faucets, sinks, recipes, and their relationships — as JSON or
  YAML (`GET /api/shards/{key}/export?format=json|yaml`) and re-imports it
  into a fresh shard (`POST /api/models/import`, editor-gated) with strict
  validation: malformed payloads get 422 with field-level errors, name
  collisions get 409. The SPA **Transfer** view offers shard pickers, export
  download/copy, and file/paste import; committed fixtures
  (`tests/fixtures/emberfall_model.json`/`.yaml`) prove byte-equivalent
  round-trips in both formats.
- Polish pass (0.15.0): shared `LoadingState` / `ErrorState` primitives give
  every view a defined loading (pulsing dot + terse label) and error state
  (exact message + retry); graph nodes/edges are keyboard-focusable
  (Enter pins inspection) and sortable tables expose `aria-sort` — verified
  at 390px and 1280px with zero overflow.
- React + Vite + Tailwind v4 SPA implementing the DESIGN.md art direction
  (ink-slate canvas, teal accent, Space Grotesk + IBM Plex Mono).
- One start script boots both from a single origin.

## Run

```bash
./start.sh            # builds SPA if needed, serves on $PORT (default 8000)
```

Set `WELLSPRING_SESSION_SECRET` in the environment for production (sessions
then survive restarts); unset uses an ephemeral per-process secret and logs a
warning. `WELLSPRING_DB_DIR` overrides the SQLite data directory.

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

## Demo

A ~10s headless-browser walkthrough: sign in as the editor, ingest a
timestamped event, run a simulation to a conservation verdict, read the flow
canvas, diff a counterfactual (a faucet scaled ×0.8) against the baseline
snapshot, and compare the two seeded ecologies side by side.

![Wellspring demo](docs/demo.webm)

Recorded with `scripts/demo.cjs` (Playwright video capture); re-record after
changing the core flow.