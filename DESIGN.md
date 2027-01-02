# Wellspring — DESIGN.md

Resource-flow balance studio for persistent game worlds. One art direction,
enforced everywhere; every milestone must comply.

## Palette

| Token | Hex | Use |
| --- | --- | --- |
| canvas | `#0E1116` | app background, page shell |
| panel | `#161B22` | cards, rails, drawers, top bar |
| panel-2 | `#1C2330` | nested surfaces (stats, inputs) |
| edge | `#232B36` | 1px borders, dividers, scrollbars |
| ink | `#E6EDF3` | primary text |
| muted | `#8B949E` | secondary text, labels |
| accent | `#2DD4BF` (teal) | primary actions, active nav, healthy states, focus rings |
| warn | `#F59E0B` (amber) | warnings, degraded states |
| bad | `#F87171` | errors, offline states (derived, used sparingly) |

No gradients, no marketing hero sections, no decorative imagery. Color carries
meaning: teal = nominal/primary, amber = attention, red = failure.

Signed deltas (counterfactual diffs) follow the same logic: positive delta
(stock grows → inflation pressure) renders amber `warn`, negative delta
(contraction) renders teal `accent`, zero/no-data renders muted.

## Typography

- **Space Grotesk** — all headings, nav labels, body copy.
- **IBM Plex Mono** — *every* numeric value: versions, ports, counts, rates,
  timestamps, chips showing metrics. If a string is a number, it is mono.
- Loaded via Google Fonts in `index.html`; fallbacks: system sans / mono.

## Layout archetype

Left rail nav (640px, overlay drawer below `lg`) + dense data canvas (main
scroll region) + right inspector drawer (max 360px sheet, toggled from the top
bar). Top bar carries brand, version, health chip, inspector toggle.

- Desktop ≥1024px: rail static, canvas fills, inspector overlays as a sheet.
- Mobile ≤390px: rail collapses behind a menu button, zero horizontal
  overflow, touch targets ≥36px.

## Tone

Precise instrument panel. Labels are terse and technical; zero marketing
filler, zero hype copy. Empty states state what is missing and what lands next.
Loading states say "probing…". Errors surface the exact message plus a retry.

## States (every view)

- **Loading** — `LoadingState` primitive: pulsing accent dot + terse label
  ("Probing… computing metrics for…"). Compact variant inlines inside panels.
- **Empty** — `EmptyState` primitive: dashed border, icon, what is missing and
  what lands next. Never a blank canvas.
- **Error** — `ErrorState` primitive: exact server message in `bad` with a
  `role="alert"`, plus a styled Retry button whenever a retry is possible.

## Accessibility

- Teal `focus-visible` ring on every control (global, never browser default).
- Keyboard reaches all primary actions: graph nodes/edges are focusable
  (`tabIndex`, Enter/Space pins, focus highlights), table rows open the
  inspector via keyboard, sortable headers expose `aria-sort`, expand toggles
  expose `aria-expanded`.
- Data elements carry aria labels: format toggle groups, remove buttons,
  version rows, health/role chips convey state through color + text.

## Component rules

- No raw browser defaults: every `button`, `input`, `select`, `textarea` is
  styled (height 36px, radius 6–8px, 1px `edge` border, teal focus ring).
- Cards: `bg-panel`, `border-edge`, `rounded-lg`. Stats: `bg-panel-2` tiles.
- Tailwind v4 theme tokens in `src/index.css` (`--color-*`, `--font-*`) are the
  single source of truth — never hardcode hex in components.

## Auth surface

The studio mounts behind a session. The **login gate** is a centered card
(`bg-panel`, `border-edge`) on the bare canvas: brand dot + name, one short
sentence, username/password inputs (36px, teal focus ring), a primary teal
sign-in button, and a `bg-panel-2` demo-credentials block in IBM Plex Mono —
credentials are numbers/strings, so they are mono, never marketing copy.
Wrong credentials answer with the exact server message in a `bad` alert.

Once signed in, the top bar carries a role chip: `editor` renders teal `accent`
(action-capable), `viewer` renders muted (read-only) — color carries meaning,
same rule as deltas. Sign-out is a 36px icon button with a `bad` hover.
Viewer role replaces write forms with a terse read-only note; no dead buttons.

## Stack

FastAPI + SQLite backend (`backend/`), React 18 + Vite + Tailwind v4 SPA
(`frontend/`), one process in production: FastAPI serves `/api/*` and the
built SPA. Dev mode proxies `/api` to uvicorn on :8000.