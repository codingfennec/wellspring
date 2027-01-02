#!/usr/bin/env bash
# Boots the Wellspring vertical slice: builds the SPA if needed, then serves
# the FastAPI API and the built SPA from one origin on 0.0.0.0:$PORT.
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8000}"

# Ensure the Python venv exists (fresh checkouts have no deps installed).
if [ ! -x .venv/bin/python ]; then
  echo "[start] creating Python venv…"
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi

if [ ! -d frontend/dist ]; then
  echo "[start] building SPA…"
  npm --prefix frontend install -q --no-audit --no-fund
  npm --prefix frontend run build
fi

exec .venv/bin/python -m uvicorn backend.main:app --host 0.0.0.0 --port "$PORT"