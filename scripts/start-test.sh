#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

REPLAY_FILE="${APEX_REPLAY_FILE:-}"
if [[ -z "$REPLAY_FILE" ]]; then
  REPLAY_FILE="$(.venv/bin/python scripts/select-race-recording.py recordings)"
fi

if [[ -z "$REPLAY_FILE" || ! -f "$REPLAY_FILE" ]]; then
  echo "No usable recording found. Start the live collector first to capture a session."
  exit 1
fi

echo "Starting repeatable dashboard test from: $REPLAY_FILE"
APEX_REPLAY_FILE="$REPLAY_FILE" APEX_REPLAY_SPEED="${APEX_REPLAY_SPEED:-4}" ./scripts/start-local.sh
