#!/usr/bin/env bash
# The README "Try it in 5 minutes" commands, with their key outputs asserted
# (scripts/ci_assert.py). Used by .github/workflows/ci.yml; runs locally too:
#   bash scripts/ci_quickstart.sh relate      # (i) the 4 relate CLI commands
#   bash scripts/ci_quickstart.sh python      # (ii) axiomtrace commands (after pip install .)
# RELATE (default: relate) and PYTHON (default: python) name the executables.
set -euo pipefail
cd "$(dirname "$0")/.."
RELATE=${RELATE:-relate}
PYTHON=${PYTHON:-python}
check() { "$PYTHON" scripts/ci_assert.py "$1"; }
q() {   # run one README query (rows as JSON lines), time it, show and return the output
  local start=$SECONDS out
  out=$("$RELATE" --read-only --database data/axiomtrace --timeout 60 --jsonl "$1")
  echo "\$ relate ... \"$1\"  ($((SECONDS - start)) s)" >&2
  echo "$out" >&2
  echo "$out"
}

case "${1:-}" in
relate)
  q "RETURN COUNT { (:Theorem) } AS theorems, COUNT { (:Axiom) } AS axioms, COUNT { (:Definition) } AS definitions, COUNT { ()-[:USES]->() } AS uses_edges" | check relate_counts
  q "MATCH (t:Theorem {label: '2p2e4'}) RETURN t.axiomCount AS n, t.usesChoice AS choice, t.axioms AS axioms" | check relate_2p2e4
  q "MATCH p = SHORTEST 1 (t:Theorem {label: 'zorn'})-[:USES]->+(a:Axiom {label: 'ax-ac2'}) RETURN [n IN nodes(p) | n.label] AS chain, length(p) AS hops" | check relate_zorn_chain
  q "MATCH (t:Theorem {label: 'zorn'})-[:USES]->+(a:Axiom) WITH t, collect(DISTINCT a.label) AS live RETURN size(live) AS in_graph, t.axiomCount AS stored, all(x IN live WHERE x IN t.axioms) AS same_set, live AS axioms" | check relate_zorn_closure
  ;;
python)
  AXIOMTRACE=${AXIOMTRACE:-axiomtrace}
  run() {  # show the human-readable output once, then assert on --json
    local start=$SECONDS
    echo "\$ axiomtrace $*" >&2
    "$AXIOMTRACE" "$@" >&2
    echo "($((SECONDS - start)) s)" >&2
  }
  run why zorn ax-ac2
  "$AXIOMTRACE" why zorn ax-ac2 --json | check why
  run axioms zorn
  "$AXIOMTRACE" axioms zorn --json | check axioms
  run impact ax-ac2 --limit 5 --sections 5
  "$AXIOMTRACE" impact ax-ac2 --json | check impact
  run search "every vector space has a basis" --k 5
  "$AXIOMTRACE" search "every vector space has a basis" --k 5 --json | check search
  # fresh-clone oracle check: every theorem's stored ax-* set vs the committed .gz oracle
  run verify --store
  "$AXIOMTRACE" verify --store --json | check verify_store
  # the HTML graph explorer (docs/explorer/index.html), regenerated into a temp file
  start=$SECONDS
  explorer="${TMPDIR:-/tmp}/axiomtrace-explorer.html"
  echo "\$ axiomtrace explore --html $explorer --json" >&2
  "$AXIOMTRACE" explore --html "$explorer" --json | check explore
  echo "($((SECONDS - start)) s)" >&2
  # set.mm's own axiom claims ("Avoid ax-13", "does not depend on AC") vs the graph
  run audit-claims --limit 5
  "$AXIOMTRACE" audit-claims --json | check audit_claims
  ;;
*)
  echo "usage: $0 relate|python" >&2
  exit 2
  ;;
esac
echo "quickstart ($1): all checks passed" >&2
