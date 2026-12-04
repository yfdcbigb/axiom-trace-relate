#!/usr/bin/env sh
# Rebuild everything from the pinned set.mm commit (macOS/Linux/Git Bash).
#   fetch -> parse -> closure -> embed -> load (store + full-text/vector indexes) -> verify
# `embed` reuses .cache/embeddings-<model>-<sha8>.npy and only embeds changed texts;
# the first run downloads the model (~65 MB) into .cache/fastembed/.
# Usage: [PYTHON=python3] scripts/build_all.sh
set -eu
cd "$(dirname "$0")/.."
if [ -z "${PYTHON:-}" ]; then
  for cand in python3 python; do
    if "$cand" -c "import sys; sys.exit(sys.version_info < (3, 10))" >/dev/null 2>&1; then
      PYTHON="$cand"; break
    fi
  done
fi
: "${PYTHON:?no Python >= 3.10 found; set PYTHON=...}"
echo "== using $PYTHON ($("$PYTHON" --version 2>&1))"
start=$(date +%s)
for step in fetch parse closure embed load verify; do
  echo "== axiomtrace $step"
  t0=$(date +%s)
  "$PYTHON" -m axiomtrace "$step"
  echo "== $step done in $(( $(date +%s) - t0 )) s"
done
echo "== done in $(( $(date +%s) - start )) s; see validation/report.md and data/meta.json"
