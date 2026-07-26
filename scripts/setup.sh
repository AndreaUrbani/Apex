#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

RUN_CHECKS=false
RUNTIME_ONLY=false

usage() {
  cat <<'EOF'
Usage: ./scripts/setup.sh [--check] [--runtime-only]

Creates the Python virtual environment and installs reproducible Python and
Node.js dependencies.

Options:
  --check         Run the complete Python and frontend checks after setup.
  --runtime-only  Install runtime Python dependencies without pytest.
  -h, --help      Show this help.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --check)
      RUN_CHECKS=true
      ;;
    --runtime-only)
      RUNTIME_ONLY=true
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

if ! command -v node >/dev/null 2>&1; then
  echo "Missing required command: node" >&2
  exit 1
fi

if ! node -e \
  'const [major, minor] = process.versions.node.split(".").map(Number); process.exit(major > 22 || (major === 22 && minor >= 13) ? 0 : 1)'; then
  echo "Apex Live requires Node.js 22.13 or newer." >&2
  exit 1
fi

if command -v pnpm >/dev/null 2>&1; then
  PNPM_COMMAND=(pnpm)
elif command -v corepack >/dev/null 2>&1; then
  PNPM_COMMAND=(corepack pnpm)
else
  echo "pnpm is required. Install pnpm 11 or enable Node.js Corepack." >&2
  exit 1
fi

PNPM_MAJOR="$("${PNPM_COMMAND[@]}" --version | cut -d. -f1)"
if [[ ! "$PNPM_MAJOR" =~ ^[0-9]+$ ]] || (( PNPM_MAJOR < 11 )); then
  echo "Apex Live requires pnpm 11 or newer." >&2
  exit 1
fi

python_is_supported() {
  "$1" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)' \
    >/dev/null 2>&1
}

if [[ -x ".venv/bin/python" ]]; then
  if ! python_is_supported ".venv/bin/python"; then
    echo "The existing .venv uses Python older than 3.12." >&2
    echo "Remove or rename .venv, then run setup again with Python 3.12+." >&2
    exit 1
  fi
else
  BOOTSTRAP_PYTHON=""
  python_candidates=()
  if [[ -n "${APEX_PYTHON:-}" ]]; then
    python_candidates+=("$APEX_PYTHON")
  fi
  python_candidates+=(python3.14 python3.13 python3.12 python3)

  for candidate in "${python_candidates[@]}"; do
    if command -v "$candidate" >/dev/null 2>&1 && python_is_supported "$candidate"; then
      BOOTSTRAP_PYTHON="$candidate"
      break
    fi
  done

  if [[ -z "$BOOTSTRAP_PYTHON" ]]; then
    echo "Apex Live requires Python 3.12 or newer." >&2
    echo "Install it, or set APEX_PYTHON to a compatible interpreter." >&2
    exit 1
  fi

  echo "Creating Python virtual environment..."
  "$BOOTSTRAP_PYTHON" -m venv .venv
fi

PYTHON_REQUIREMENTS="requirements-dev.txt"
if [[ "$RUNTIME_ONLY" == "true" ]]; then
  PYTHON_REQUIREMENTS="requirements.txt"
fi

echo "Installing Python dependencies from $PYTHON_REQUIREMENTS..."
.venv/bin/python -m pip install --disable-pip-version-check -r "$PYTHON_REQUIREMENTS"

echo "Installing frontend dependencies from pnpm-lock.yaml..."
"${PNPM_COMMAND[@]}" install --frozen-lockfile

if [[ "$RUN_CHECKS" == "true" ]]; then
  echo "Running Python tests..."
  .venv/bin/python -m pytest
  echo "Running frontend lint and build tests..."
  "${PNPM_COMMAND[@]}" lint
  "${PNPM_COMMAND[@]}" test
fi

cat <<'EOF'

Apex Live is ready.

Demo:      ./scripts/start-demo.sh
Live:      ./scripts/check-live-source.py && ./scripts/start-local.sh
All tests: make check
EOF
