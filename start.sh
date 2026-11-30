#!/usr/bin/env bash
# Start repo-explainer locally.
#   ./start.sh          dev mode: uvicorn --reload on :8000 + Vite dev server (proxies /api)
#   ./start.sh --prod   build the SPA and serve API + SPA from uvicorn on 127.0.0.1:8000
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
VENV="$BACKEND/.venv"
PY="$VENV/bin/python"

PROD=0
case "${1:-}" in
  --prod|--production) PROD=1 ;;
  "") ;;
  -h|--help) sed -n '2,4p' "$0"; exit 0 ;;
  *) echo "Unknown option: $1" >&2; exit 2 ;;
esac

if [[ ! -x "$PY" ]]; then
  echo "==> Creating backend/.venv and installing requirements"
  python3 -m venv "$VENV"
  "$PY" -m pip install --upgrade pip
  "$PY" -m pip install -r "$BACKEND/requirements.txt"
fi

if [[ ! -d "$FRONTEND/node_modules" ]]; then
  echo "==> Installing frontend dependencies (npm ci)"
  npm --prefix "$FRONTEND" ci
fi

if [[ "$PROD" == 1 ]]; then
  # Always rebuild so the unified server never serves stale frontend assets.
  echo "==> Building frontend"
  npm --prefix "$FRONTEND" run build
  echo "==> Serving API + SPA on http://127.0.0.1:8000"
  cd "$BACKEND"
  exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
fi

BACKEND_PID=""
cleanup() {
  trap - EXIT INT TERM
  if [[ -n "$BACKEND_PID" ]] && kill -0 "$BACKEND_PID" 2>/dev/null; then
    echo "==> Stopping backend"
    kill "$BACKEND_PID" 2>/dev/null || true
    wait "$BACKEND_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "==> Starting backend on http://127.0.0.1:8000 (reload)"
(cd "$BACKEND" && exec "$PY" -m uvicorn app.main:app --reload --port 8000) &
BACKEND_PID=$!

echo "==> Starting frontend (Vite) - press Ctrl+C to stop both"
npm --prefix "$FRONTEND" run dev
