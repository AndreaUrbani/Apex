#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

REPLAY_FILE="${APEX_REPLAY_FILE:-}"
if [[ -z "$REPLAY_FILE" && -f "recordings/hungary-2025-race.ndjson.gz" ]]; then
  REPLAY_FILE="recordings/hungary-2025-race.ndjson.gz"
fi
if [[ -z "$REPLAY_FILE" ]]; then
  BEST_SIZE=0
  while IFS= read -r -d '' CANDIDATE; do
    if gzip -t "$CANDIDATE" 2>/dev/null; then
      CANDIDATE_SIZE=$(stat -f%z "$CANDIDATE")
      if (( CANDIDATE_SIZE > BEST_SIZE )); then
        REPLAY_FILE="$CANDIDATE"
        BEST_SIZE="$CANDIDATE_SIZE"
      fi
    fi
  done < <(find recordings -type f -name '*.ndjson.gz' -size +1k -print0)
fi

if [[ -z "$REPLAY_FILE" || ! -f "$REPLAY_FILE" ]]; then
  echo "No usable recording found. Start the live collector first to capture a session."
  exit 1
fi

echo "Starting repeatable dashboard test from: $REPLAY_FILE"
APEX_REPLAY_FILE="$REPLAY_FILE" APEX_REPLAY_SPEED="${APEX_REPLAY_SPEED:-4}" ./scripts/start-local.sh
