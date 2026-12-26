#!/usr/bin/env bash
# Start Chess Coach and open it in the browser. The first time, it sets up what it needs; after a change to the code
# it builds the page again. Ctrl+C (or closing the window) stops it. To work on the code, use dev.sh instead.
set -euo pipefail
cd "$(dirname "$0")"
page="http://127.0.0.1:8000"

say() { printf '\n%s\n' "$1"; }
running() { curl -fs --max-time 2 "$page/api/health" >/dev/null 2>&1; }
# COACH_NO_BROWSER=1 starts it without opening a window (for trying it out from a script).
show() { [ -n "${COACH_NO_BROWSER:-}" ] || open "$page" 2>/dev/null || xdg-open "$page" 2>/dev/null || say "Open $page"; }

if running; then
  say "Chess Coach is already running."
  show
  exit 0
fi

for tool in node npm python3; do
  command -v "$tool" >/dev/null || { say "Chess Coach needs $tool, and it isn't installed. See Setup in README.md."; exit 1; }
done
if ! command -v stockfish >/dev/null && [ ! -x engine/stockfish ] && [ -z "${STOCKFISH_PATH:-}" ] && ! grep -qs STOCKFISH_PATH .env; then
  say "The chess engine, Stockfish, isn't installed. On a Mac: brew install stockfish"
  exit 1
fi

if [ ! -x backend/.venv/bin/uvicorn ] && [ ! -x backend/.venv/Scripts/uvicorn.exe ]; then
  say "Setting up the coach (once)..."
  python3 -m venv backend/.venv
  python="backend/.venv/bin/python"; [ -x "$python" ] || python="backend/.venv/Scripts/python"
  "$python" -m pip install -q -r backend/requirements.txt
fi
# npm records what it installed; if package.json asks for something newer, install again.
if [ ! -f frontend/node_modules/.package-lock.json ] || [ frontend/package-lock.json -nt frontend/node_modules/.package-lock.json ]; then
  say "Getting the page's libraries..."
  npm --prefix frontend install --no-fund --no-audit --loglevel=error
fi
if [ ! -f frontend/dist/index.html ] ||
  [ -n "$(find frontend/src frontend/public frontend/index.html frontend/package.json -newer frontend/dist/index.html -print -quit)" ]; then
  say "Building the page..."
  npm --prefix frontend run build --silent
fi

node backend.mjs &
server=$!
trap 'kill "$server" 2>/dev/null || true; wait "$server" 2>/dev/null || true' EXIT INT TERM HUP
for _ in $(seq 1 60); do
  running && break
  kill -0 "$server" 2>/dev/null || { say "The coach stopped before it was ready. The lines above say why."; exit 1; }
  sleep 0.5
done
running || { say "The coach didn't start in time. The lines above may say why."; exit 1; }
say "Chess Coach is running at $page. Close this window or press Ctrl+C to stop it."
show
wait "$server"
