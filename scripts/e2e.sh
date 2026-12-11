#!/usr/bin/env bash
# Start AURELIS on a throwaway database file, run the browser smoke test, stop the server.
# Usage: scripts/e2e.sh [screenshotDir]
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data
rm -f data/e2e.db
PORT=${PORT:-8765}
AURELIS_DB_URL="sqlite:///data/e2e.db" AURELIS_TODAY=${AURELIS_TODAY:-2027-01-04} \
  .venv/bin/python -m uvicorn backend.app.main:app --port "$PORT" --log-level warning &
PID=$!
trap 'kill $PID 2>/dev/null; rm -f data/e2e.db' EXIT
for i in $(seq 1 40); do curl -sf "http://127.0.0.1:$PORT/api/meta" >/dev/null && break; sleep 0.25; done
NODE_PATH=${NODE_PATH:-$(npm root -g)} BASE="http://127.0.0.1:$PORT" node tests/e2e/smoke.cjs "${1:-}"
