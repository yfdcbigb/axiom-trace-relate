#!/usr/bin/env sh
# Rebuild everything from the pinned set.mm commit (macOS/Linux/Git Bash).
# Usage: PYTHON=python3 scripts/build_all.sh
set -eu
cd "$(dirname "$0")/.."
PYTHON="${PYTHON:-python3}"
for step in fetch parse closure load verify; do
  echo "== axiomtrace $step"
  "$PYTHON" -m axiomtrace "$step"
done
echo "== done; see validation/report.md and data/meta.json"
