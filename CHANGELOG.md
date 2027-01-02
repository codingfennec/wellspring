# Changelog

## Unreleased

- `start.sh` now bootstraps `.venv` + `requirements.txt` when the venv is
  missing, so the preview server can always come up on a fresh checkout
  (fixes transient connection-refused on `/api/health` probes).

## 0.15.0 — polish pass: states, mobile, a11y

- Shared state primitives in `components/ui.tsx`: `LoadingState` (pulsing
  accent dot + terse label, compact inline variant) and `ErrorState` (exact
  message in `bad` + styled Retry). Canvas, Metrics, Compare, Changelog,
  Simulations, Flows, Counterfactual, and Ingest now all use them — every
  view has a defined empty/loading/error state.
- Keyboard a11y: flow-graph nodes and edges are focusable (`tabIndex`,
  Enter/Space pins, focus highlights, aria labels); SVG root is a `group`
  with an instruction label. Resource-table rows open the inspector via
  keyboard; sortable headers (`ResourceTable`, `CompareTable`) expose
  `aria-sort`; changelog expand toggles expose `aria-expanded` + labels.
- Docs: DESIGN.md gains "States" and "Accessibility" sections; smoke
  selector updated for the graph aria-label prefix.
- Verified: 236 pytest tests, full Playwright smoke (login-first, both
  widths, zero overflow, no console errors), QA harness at 390/1280, and a
  targeted burger-drawer + keyboard-focus check.

## 0.14.0 — model export/import with round-trip

- Backend (`backend/modelio.py`, pure): serializes a shard's full model —
  resources, faucets, sinks, recipes (inputs/outputs), and shard metadata —
  as JSON or YAML; import validates strictly (missing fields, wrong types,
  unknown keys, negative rates → 422 with field-level errors), rejects name
  collisions (409), and creates a fresh shard on success.
- API (`backend/routes_modelio.py`): `GET /api/shards/{key}/export?format=`
  (404 unknown shard), `POST /api/models/import` (editor-gated: 401/403).
- SPA **Transfer** view: shard picker + JSON/YAML export (download/copy),
  file-picker or paste import into a fresh shard with inline validation
  errors; viewer sees a read-only note.
- Tests: 14 modelio unit tests + 14 API tests; committed fixtures
  `tests/fixtures/emberfall_model.json`/`.yaml` prove byte-equivalent
  export→import round-trips at the model level in both formats.
- Smoke covers export + malformed-import at both widths; `docs/demo.webm`
  records the ~10s core walkthrough, embedded in README.

## 0.13.0 — session auth + role gating

- Backend (`backend/auth.py`, v6 users/sessions migration): PBKDF2-HMAC-SHA256
  password digests (200k rounds, random salt, constant-time verify — never
  plaintext), cookie sessions signed with HMAC-SHA256 under
  `WELLSPRING_SESSION_SECRET` (env var; unset → ephemeral per-process secret +
  warning), server-side session rows with 24h TTL. Demo accounts
  `worldsmith` (editor) / `scout` (viewer) seed idempotently on `init_db`;
  `seed --reset` never touches accounts.
- API (`backend/routes_auth.py`): `POST /api/auth/login` (identical 401 for
  wrong credentials and unknown users — no enumeration), `POST /api/auth/logout`
  (idempotent, deletes the session row), `GET /api/auth/me` (public user or
  null). Write endpoints (`POST /api/events`, `POST /api/events/csv`,
  `POST /api/simulations`) declare `require_editor`: 401 without a valid
  session, 403 for viewers; reads stay open.
- SPA: `useSession` hook probes `/api/auth/me` on load; new **Login** view
  gates the studio (styled form, exact server error message, demo-credentials
  block); top bar carries the role chip (editor teal / viewer muted) + sign-out;
  Ingest and Simulations swap write forms for read-only notes for viewers.
- Tests: 12 auth unit tests (hashing, sign/unsign, expired/tampered/foreign-
  secret cookies) + 12 API tests (login/logout/me, 401/403 gating, expired
  session, rotated secret). Smoke adds login-first navigation at both widths,
  a reload-persistence check (sign in → ingest → reload → event + session
  survive), and viewer-gating + sign-out checks.

## 0.12.0 — multi-shard comparison

- Seed: a second demo ecology, **Tidewall Haven** (coastal delta: fish,
  kelp, salt, pearl; dry_salt + pearl_dive recipes) with a resource set
  disjoint from Emberfall Reach — the seed now loads two worlds in one
  transaction, still idempotent and resettable.
- Engine (`backend/engine/compare.py`, pure): `compare_shards(left, right)`
  produces signed world-metric deltas (`right − left`; null when either side
  has no data), a union resource table with per-side metric rows, net deltas,
  and `only_in` mismatch markers, dead-set gained/lost, and explicit
  only-left/only-right lists (12 new unit tests, incl. mismatched sets,
  null-ratio sides, identical shards, determinism, malformed inputs).
- API (`backend/routes_compare.py`): `GET /api/shards/compare?a=&b=` builds
  both dashboard payloads and compares them — missing/identical keys → 422,
  unknown shard → 404 naming the key, event-free shards compare with
  explicit nulls (5 new API tests pin seeded totals 430/209 and the disjoint
  resource sets).
- SPA: new **Compare** view (`frontend/src/views/Compare.tsx`) — two shard
  pickers with a swap button, five metric delta cards (amber/teal signed
  deltas), mismatch chips, dead-resource gained/lost panel, inflation
  verdict, and a sortable union resource table; loading/empty/error states,
  verified at 1280px and 390px (zero overflow, swap re-renders with flipped
  deltas).

## 0.11.0 — snapshot diffing + change log

- Engine (`backend/engine/snapshotdiff.py`, pure): `diff_snapshots(before,
  after)` turns any two stored result payloads into a deterministic ordered
  change log — world metric moves (`created`, `destroyed`, `net stock`,
  inflation index, sink→faucet ratio), resource add/remove, per-resource
  field deltas (`inflow`, `outflow`, `net`, `velocity`, signed
  `after − before`), status flips, dead-set gained/lost, and conservation
  verdict flips. Identical versions yield zero entries with `identical:
  true`; no-data ratios diff to null deltas, never invented numbers
  (26 new tests: known-value entry pins, ordering, identical + empty diffs).
- API (`backend/routes_snapshots.py`): `GET /api/snapshots/diff?from=&to=`
  diffs any two completed snapshots of one shard (unknown → 404, cross-shard
  / missing params / unfinished version → 422);
  `GET /api/shards/{key}/changelog` lists every completed version of a shard
  oldest-first, each carrying its diff against the previous version plus a
  compact metric summary — a world's history reads like a release log.
- SPA: new **Change log** view (`frontend/src/views/Changelog.tsx`) —
  shard picker, chronological version history with expandable per-version
  change rows (kind chip, what moved, before → after, signed delta),
  summary chips for the change categories that fired, and a "compare any two
  versions" panel defaulting to the two newest. Empty states for shards
  without versions; verified at 1280px and 390px (zero overflow, hamburger
  drawer, pairwise delta table renders).

## 0.10.0 — counterfactual simulation + baseline diff

- Engine (`backend/engine/counterfactual.py`, pure): `parse_perturbations`
  validates faucet/sink/recipe key → positive-multiplier maps;
  `apply_perturbations` returns *scaled copies* of the model (faucets/sinks
  match by key, events by `actor` = recipe key) so the stored world is never
  mutated; `diff_results` produces signed deltas (`counterfactual − baseline`)
  per world metric and per resource, plus dead-resource gained/lost sets, with
  null ratios diffing to null. Known-value tests pin the exact downstream
  deltas of a −20% recipe yield and a −20% faucet rate (22 new tests).
- API: v5 migration adds `snapshots.perturbations` + `snapshots.baseline_id`
  (reversible). `POST /api/simulations` accepts optional `perturbations` and
  `baseline`; the worker scales a copy of the model, runs the engine, and
  stores the diff against the referenced baseline payload. Unknown shard →
  404, malformed perturbation/baseline → 422, mid-flight failure persists as
  `status: failed`. Dashboard response now includes raw model
  `faucets`/`sinks`/`recipes` for the picker.
- SPA: the **Simulations** view gains a counterfactual panel — shard +
  baseline pickers, faucet/sink/recipe perturbation rows with multipliers,
  run + poll — and a `DiffCard` showing baseline vs counterfactual side by
  side with signed deltas (amber = growth, teal = contraction), perturbation
  chips, conservation verdict, and dead-resource gained/lost chips. The
  baseline picker prefers an unperturbed snapshot so diffs show real deltas.
  Verified at 1280px and 390px (zero overflow, hamburger drawer opens/closes).

## 0.9.0 — metrics dashboard + resource inspector

- API (`backend/routes_dashboard.py`): `GET /api/shards/{key}/dashboard`
  bundles all five metric groups for one shard in a single call — the balance
  metric set (inflation index, sink/faucet ratio, per-resource velocity, dead
  resources) computed by accumulating each event through the time-weighted
  flow engine, the top-5 throughput edges of the shard's flow graph, and
  per-resource model detail (faucets, sinks, recipe roles) merged with its
  metric row so the inspector needs no further fetches. Tick-based seed
  events and epoch-timestamped ingested events share one compact time domain
  (no epoch-scale spans → no OOM); unknown shard → 404, a shard with no
  events returns the model with explicit no-data metrics.
- SPA: the **Metrics** view is now the live dashboard — shard picker,
  balance verdict banner (inflationary / balanced / deflationary / no-data),
  dead-resource alert, stat tiles, top flow edges list, and a sortable
  per-resource table (resource, status, inflow, outflow, net, velocity,
  out/in). Selecting a row opens the **inspector drawer** with that
  resource's faucets (+rate/tick), sinks (−rate/tick), recipe roles, metric
  row, and live system stats; the drawer collapses to a bottom sheet below
  `md`. Verified at 1280px and 390px with zero overflow.
- Tests: `tests/test_dashboard_api.py` (seeded-world totals, per-resource
  detail with faucets/sinks/recipes, top edges, unknown shard 404, empty
  shard no-data). Smoke script exercises the dashboard at both widths,
  including row-select → inspector open/close and overflow checks.

## 0.8.0 — flow canvas view

- New pure module `backend/engine/flowgraph.py`: builds the shard's live
  gather → craft → consume network — nodes per layer (faucet, resource,
  recipe, sink) and one edge per model connection with throughput aggregated
  from events. Aggregation is keyed by (kind, resource, actor) and craft edges
  filter by delta sign, so a resource that is one recipe's output and another's
  input (iron ingots) never double-counts. Empty actor falls back to matching
  every model entity, so seed and ingested events both resolve.
- API (`backend/routes_graph.py`): `GET /api/shards/{key}/graph` returns the
  renderable graph + totals; unknown shard → 404, unknown resource reference →
  422, a shard with no events returns the full model with zero throughput so
  the UI shows its explicit empty state.
- SPA: the **Canvas** view — shard picker, stat tiles (events, created,
  drained, net), SVG graph with throughput labels on every edge (width ∝
  throughput, dashed = no events yet), hover focus with neighbour dimming,
  click-to-pin inspect strip, and the no-events empty state. Backwards
  craft edges route through a bottom lane and consume edges arc over a top
  lane so the graph stays readable; on narrow screens the graph scrolls inside
  its panel with zero page overflow. Verified at 1280px and 390px.
- Tests: `tests/test_flowgraph.py` (6 unit tests: known per-edge throughput,
  actor disambiguation, empty events, layer ordering, unknown-resource errors,
  determinism) and `tests/test_flowgraph_api.py` (seeded-world graph: 19 nodes,
  18 edges, gather/craft/consume throughputs, totals 420/115/305 over 97
  events, unknown shard 404). Smoke script now exercises the Canvas view at
  both widths, including node click → inspect.

## 0.7.0 — simulation runner + snapshots API

- New pure module `backend/engine/simulate.py`: runs the engine over a shard
  model in a chosen `[start, end)` range — faucets and sinks contribute
  time-weighted flows across the whole range, and timestamped events land in
  the bucket containing their timestamp (events without timestamps or outside
  the range are counted as skipped, never silently dropped). Returns the
  accumulation, the balance metric set, the conservation check, and event
  accounting.
- Migration v4 adds a reversible `snapshots` table (shard, name, status
  `running`/`done`/`failed`, range, bucket size, serialized result, error).
- API (`backend/routes_simulations.py`): `GET /api/shards` lists shards with
  model/event counts; `POST /api/simulations` queues a run and persists a
  `running` snapshot (202); `GET /api/simulations/{id}` polls status + result;
  `GET /api/simulations` lists snapshots. Unknown shard → structured 404,
  malformed input → 422, and a run that throws mid-flight is persisted as
  `failed` with its error message instead of vanishing.
- SPA: the **Simulations** view — shard picker, optional snapshot name, epoch
  range and bucket controls, trigger + poll loop with status chips,
  conservation verdict, dead-resource alert, stat tiles, per-resource cards,
  and a snapshot history list. Verified at 1280px and 390px.
- Tests: `tests/test_engine_simulate.py` (7 unit tests against hand-computed
  values: known totals with mixed flows + events, skipped events, empty
  shard, neutralizing event, invalid ranges, malformed faucets, determinism)
  and `tests/test_simulations_api.py` (8 integration tests: seeded-world run
  with known totals `25200/6900/18300`, dead-resource detection, listing,
  defaults, 404/422 errors, empty-shard no-data snapshot). Schema tests
  updated for the v4 migration.

## 0.6.0 — balance metrics module

- New pure module `backend/engine/metrics.py`: from an accumulated flow
  result it computes the world instrument set — **inflation index** (net
  stock divided by total creation), **sink-to-faucet ratio** (outflow /
  inflow; 1.0 balanced, <1 inflationary, >1 deflationary), **per-resource
  velocity** (net per second over the observed span), and **dead-resource
  detection** (resources created with zero outflow — stock grows forever).
  Per-resource rows carry status (`dead`/`growing`/`shrinking`/`stable`/
  `idle`); zero-volume declared resources are idle, not dead. Worlds with no
  creation report explicit `null` ratios — no-data, never a crash.
- API: `POST /api/metrics/balance` (`backend/routes_metrics.py`) accepts
  `{flows, resources?, bucket_size?}` and returns the metric set; malformed
  input gets 422 with a clear message.
- SPA: the **Metrics** view replaces its placeholder — scenario picker
  (Emberfall mining economy with dead refined metals, balanced village,
  silver-panic deflation), bucket-size control, balance verdict banner,
  stat tiles (inflation, ratio, net, created, destroyed, window), and
  per-resource cards with inflow/outflow bars and status chips. Verified at
  1280px and 390px.
- Tests: `tests/test_engine_metrics.py` (11 unit tests, all against
  hand-computed values: fixture world totals/ratios/velocities, balanced and
  deflationary worlds, empty world, zero-volume and sink-only edge cases,
  span-based velocity, determinism, rounding, validation) and
  `tests/test_metrics_api.py` (7 integration tests). Smoke script now
  exercises the Metrics view at both widths, including dead-resource and
  balanced verdicts.

## 0.5.0 — recipe graph expansion with cycle safety

- New pure module `backend/engine/recipes.py`: `expand(recipes, demand,
  max_depth)` walks the recipe graph backwards, converting demanded goods into
  raw resource demand (leaves with no producing recipe), emitting per-edge
  throughput `(source → target, via recipe)` for the flow view, flagging
  cycles (a resource revisited on a branch path) and capping recursion depth
  with explicit truncation records. Multiple producers of one resource all
  expand; ordering is deterministic and quantities must be positive.
- API: `POST /api/recipes/expand` (`backend/routes_recipes.py`) accepts
  `{recipes, demand, max_depth?}` and returns effective demand, edges, cycles,
  and truncations; malformed graphs get 422 with a clear message.
- SPA: the **Flows** view replaces its placeholder — scenario picker (linear
  chain, branching feast, split producers, smelt↔forge cycle), editable demand
  rate and depth cap, and result cards for raw demand, per-edge throughput,
  cycle warnings, and cap notices. Verified at 1280px and 390px.
- Tests: `tests/test_engine_recipes.py` (20 unit tests: linear chains,
  branching, split producers, cycles from any entry point, self-loops, depth
  cap, hand-computed throughput, validation) and `tests/test_recipes_api.py`
  (6 integration tests). Smoke script now exercises the Flows view at both
  widths, including the cyclic scenario.

## 0.4.0 — flow engine: time-weighted bucket accumulation

- New pure engine package `backend/engine/` (no framework or DB deps):
  `flows.accumulate` distributes signed faucet/sink rates across fixed time
  buckets weighted by overlap duration, with inflow/outflow/net per bucket
  and per-resource totals. Buckets align to the grid from epoch zero; output
  ordering is deterministic (resources sorted, buckets chronological), so
  out-of-order or shuffled input yields identical results.
- Timestamps accept epoch seconds or ISO-8601; zero-volume resources (declared
  without flows, or exactly cancelling) appear with explicit zero totals.
  `conservation_check` asserts bucket nets reconcile with totals.
- `tests/test_engine_flows.py`: 10 unit tests covering full/partial bucket
  weighting, multi-bucket splits, sinks, out-of-order timestamps, zero-volume
  resources, determinism, and invalid input.

## 0.3.0 — event ingest (CSV/JSON)

- Migration v3: `events` gains `timestamp`/`source` with a nullable `tick`
  (imported events are timestamp-driven); an `imports` table records one row
  per ingest batch. Down migration restores the v2 shape losslessly for seed
  rows.
- `backend/ingest.py` validates the minimal schema (timestamp, actor,
  resource, delta, reason) per row: ISO-8601 or epoch timestamps normalize to
  UTC, unknown resources and zero deltas are field-level errors, and one bad
  row never aborts the batch.
- API: `POST /api/events` (JSON body), `POST /api/events/csv` (multipart or
  raw `text/csv`), `GET /api/events` (shard/resource filters). Payloads over
  1 MB or 5000 rows are rejected with 413; unknown shards 404; empty payloads
  422. Omitted shard auto-creates the `default` shard.
- `backend/adapters.py`: outbound adapter fetches carry an explicit timeout
  (`FETCH_TIMEOUT_SECONDS = 10`), with AdapterTimeout/AdapterError wrapping.
- SPA **Ingest** view: JSON paste + CSV upload, shard selector, per-line error
  list, batch summary, recent-events table; verified at 390px and 1280px.
- Tests: `tests/test_ingest.py` (unit), `tests/test_events_api.py`
  (valid/invalid/empty/oversized, multipart CSV), `tests/test_adapters.py`
  (timeout enforcement).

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
- run #103: Event ingest API with CSV/JSON import
- run #104: Flow engine: time-weighted faucet/sink accumulation
- run #105: Recipe graph expansion with cycle safety
- run #106: Balance metrics module
- run #107: Simulation runner + snapshots API
- run #108: Flow canvas view (graph engine + API + Canvas view)
- run #109: Metrics dashboard + resource inspector drawer
- run #114: Metrics dashboard + inspector drawer
- run #116: Counterfactual simulation with baseline diff
- run #118: Snapshot diffing and change log
- run #119: Multi-shard comparison
- run #120: Session auth + role gating
- run #121: Auth and permissions
- run #123: Model import/export with round-trip
- run #124: Polish pass — shared loading/error states, keyboard a11y, aria-sort
- run #125: Record demo and finalize docs — docs/demo.webm re-recorded
  (ingest → simulation → canvas → counterfactual → comparison), README demo
  section aligned, snapshot auto-names render epoch ranges as integers
- run #126: start.sh bootstraps .venv + requirements on fresh checkouts
  (fixes preview connection-refused); verified via pytest (236) + QA harness
  at both widths + Playwright smoke
