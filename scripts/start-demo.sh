#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

if [[ ! -x ".venv/bin/python" ]]; then
  echo "Python environment missing. Run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi

DEMO_FILE="${APEX_DEMO_FILE:-demo/demo-10-lap.ndjson.gz}"
if [[ -n "${APEX_DEMO_SOURCE_RECORDING:-}" ]]; then
  .venv/bin/python scripts/build-demo-replay.py \
    --output "$DEMO_FILE" \
    --source-recording "$APEX_DEMO_SOURCE_RECORDING"
else
  .venv/bin/python scripts/build-demo-replay.py \
    --output "$DEMO_FILE"
fi

echo "Starting APEX DEMO: 10 synthetic laps, Charles Leclerc wins."
echo "Open http://localhost:3000 — Ctrl+C stops the demo."

APEX_DEMO_MODE=true \
APEX_ENABLE_CONTEXT_HISTORY=false \
APEX_ENABLE_HISTORY_DATABASE=false \
APEX_REPLAY_FILE="$DEMO_FILE" \
APEX_REPLAY_LOOP=false \
APEX_REPLAY_SPEED="${APEX_DEMO_SPEED:-1.5}" \
./scripts/start-local.sh
