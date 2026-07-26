#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

RUN_AUDIT=false
if [[ "${1:-}" == "--audit" ]]; then
  RUN_AUDIT=true
elif [[ $# -gt 0 ]]; then
  echo "Usage: ./scripts/check-public-release.sh [--audit]" >&2
  exit 2
fi

if [[ ! -x ".venv/bin/python" ]]; then
  echo "Run ./scripts/setup.sh first." >&2
  exit 1
fi

if command -v pnpm >/dev/null 2>&1; then
  PNPM_COMMAND=(pnpm)
elif command -v corepack >/dev/null 2>&1; then
  PNPM_COMMAND=(corepack pnpm)
else
  echo "pnpm is required for release checks." >&2
  exit 1
fi

echo "Checking Git whitespace..."
git diff --check

echo "Checking that private runtime artifacts are not tracked..."
if git ls-files | rg -q \
  '(^|/)(recordings|diagnostics|node_modules|dist|\.venv|\.cache)/|\.ndjson(\.gz)?$|\.sqlite([.-].*)?$|(^|/)\.env$'; then
  echo "A private or generated runtime artifact is tracked by Git:" >&2
  git ls-files | rg \
    '(^|/)(recordings|diagnostics|node_modules|dist|\.venv|\.cache)/|\.ndjson(\.gz)?$|\.sqlite([.-].*)?$|(^|/)\.env$' >&2
  exit 1
fi

echo "Checking candidate files for accidental secrets..."
if rg -n --hidden \
  -g '!.git/**' \
  -g '!node_modules/**' \
  -g '!.venv/**' \
  -g '!.cache/**' \
  -g '!.pnpm-store/**' \
  -g '!.wrangler/**' \
  -g '!.vinext/**' \
  -g '!dist/**' \
  -g '!recordings/**' \
  -g '!diagnostics/**' \
  -g '!data/*.sqlite*' \
  '(gh[pousr]_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,}|BEGIN [A-Z ]*PRIVATE KEY)' \
  .; then
  echo "Potential secret detected. Review before publishing." >&2
  exit 1
fi

echo "Checking candidate file sizes..."
oversized=false
while IFS= read -r -d '' candidate_file; do
  if [[ -f "$candidate_file" ]]; then
    byte_count="$(wc -c < "$candidate_file" | tr -d ' ')"
    if (( byte_count > 10000000 )); then
      echo "File exceeds the 10 MB project limit: $candidate_file" >&2
      oversized=true
    fi
  fi
done < <(git ls-files --cached --others --exclude-standard -z)
if [[ "$oversized" == "true" ]]; then
  exit 1
fi

echo "Running Python tests..."
.venv/bin/python -m pytest

echo "Running frontend lint and build tests..."
"${PNPM_COMMAND[@]}" lint
"${PNPM_COMMAND[@]}" test

if [[ "$RUN_AUDIT" == "true" ]]; then
  echo "Querying the npm advisory database..."
  "${PNPM_COMMAND[@]}" audit --prod
fi

echo "Public release checks passed."
