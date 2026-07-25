#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

if [[ ! -x ".venv/bin/python" ]]; then
  echo "Python environment missing. Run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi

.venv/bin/python -m uvicorn collector.api:app --host 127.0.0.1 --port 8000 &
BACKEND_PID=$!

cleanup() {
  kill "$BACKEND_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

if command -v pnpm >/dev/null 2>&1; then
  pnpm dev
elif command -v npm >/dev/null 2>&1; then
  npm run dev
else
  echo "Node.js package manager missing. Install Node.js 22+ or launch from Codex."
  exit 1
fi

