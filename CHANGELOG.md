# Changelog

## 0.1.0 — vertical slice scaffold (this milestone)

- FastAPI + SQLite backend; `GET /api/health` returns `{status, version, db_ok}`.
- Migration table foundation for future schema steps (idempotent `init_db`).
- Vite + React + Tailwind v4 SPA: left rail nav, data canvas, inspector
  drawer, health-driven Overview with loading/error/empty states.
- `start.sh` builds the SPA and serves API + SPA together on `0.0.0.0:$PORT`.
- `DESIGN.md` fixes palette, typography, layout archetype, and tone.
- pytest API integration tests + Playwright smoke script.