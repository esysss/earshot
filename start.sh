#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[ -f .env ] && { set -a; . ./.env; set +a; }
command -v ffmpeg >/dev/null || { echo "ffmpeg is missing. See README.md"; exit 1; }
[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install -q -r backend/requirements.txt
[ -d frontend/dist ] || (cd frontend && npm ci && npm run build)
cd backend
exec ../.venv/bin/python -m uvicorn app.main:app --host "${EARSHOT_HOST:-127.0.0.1}" --port "${EARSHOT_PORT:-8000}"
