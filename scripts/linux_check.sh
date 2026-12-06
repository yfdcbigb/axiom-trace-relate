#!/usr/bin/env bash
# Clean-clone reproduction of axiom-trace-relate on Linux; writes timings to linux_check.log
set -u
export PATH=$HOME/.local/bin:$PATH
LOG=$PWD/linux_check.log; : > $LOG
t(){ local name=$1; shift; echo "### $name: $*" >>$LOG; local s=$(date +%s%N); "$@" >>$LOG 2>&1; local rc=$?; local e=$(date +%s%N); echo "rc=$rc wall=$(( (e-s)/1000000 )) ms" >>$LOG; echo "$name rc=$rc $(( (e-s)/1000000 ))ms"; }
{ echo "date: $(date -Is)"; uname -a; ldd --version | head -1; grep PRETTY /etc/os-release; nproc; free -g | sed -n 2p; relate --version | head -1; } >>$LOG 2>&1
rm -rf axiom-trace-relate
t clone git clone -q https://github.com/yfdcbigb/axiom-trace-relate.git
cd axiom-trace-relate; echo "commit: $(git rev-parse HEAD)" >>$LOG
R="relate --read-only --database data/axiomtrace --timeout 60 --mode table"
t relate1 $R "RETURN COUNT { (:Theorem) } AS theorems, COUNT { (:Axiom) } AS axioms, COUNT { (:Definition) } AS definitions, COUNT { ()-[:USES]->() } AS uses_edges"
t relate2 $R "MATCH (t:Theorem {label: '2p2e4'}) RETURN t.axiomCount AS n, t.usesChoice AS choice, t.axioms AS axioms"
t relate3 $R "MATCH p = SHORTEST 1 (t:Theorem {label: 'zorn'})-[:USES]->+(a:Axiom {label: 'ax-ac2'}) RETURN [n IN nodes(p) | n.label] AS chain, length(p) AS hops"
t relate4 $R "MATCH (t:Theorem {label: 'zorn'})-[:USES]->+(a:Axiom) WITH t, collect(DISTINCT a.label) AS live RETURN size(live) AS in_graph, t.axiomCount AS stored, all(x IN live WHERE x IN t.axioms) AS same_set, live AS axioms"
PY=${PYVER:-3.11}
t venv uv venv -q -p $PY .venv
source .venv/bin/activate; python --version >>$LOG
t pip_install uv pip install -q .
t why axiomtrace why zorn ax-ac2
t axioms axiomtrace axioms zorn
t impact axiomtrace impact ax-ac2
t search_first axiomtrace search "every vector space has a basis" --k 5
t search_warm axiomtrace search "every vector space has a basis" --k 5
t constraint axiomtrace constraint-demo --question c01
t mcp_demo python scripts/mcp_demo.py --all
t unittest python -m unittest discover -s tests
