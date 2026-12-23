#!/usr/bin/env bash
# Start the backend (port 8765) and front-end (port 5173) together. Ctrl-C stops both.
set -euo pipefail
cd "$(dirname "$0")"

[ -f .env ] || cp .env.example .env
[ -d frontend/node_modules ] || (cd frontend && npm install)

(cd backend && uv run uvicorn app.main:app --port 8765) &
backend=$!
trap 'kill $backend 2>/dev/null' EXIT

cd frontend && npm run dev
