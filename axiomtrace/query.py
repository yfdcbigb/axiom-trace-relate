"""Read-only queries against the published Relate store."""
import time

import relate

from . import STORE_PATH

WHY_CYPHER = (
    "MATCH p = SHORTEST 1 (t:Theorem {label: $t})-[:USES]->+(a:Assertion {label: $a}) "
    "RETURN [n IN nodes(p) | n.label] AS chain"
)


# In-graph closure (forward reachability), anchored at the named theorem: Relate walks
# every USES path down to the Axiom nodes. Single theorem: tens of ms (zorn ~37 ms).
CLOSURE_CYPHER = (
    "MATCH (t:Theorem {label: $l})-[:USES]->+(a:Axiom) "
    "RETURN collect(DISTINCT a.label) AS axioms"
)

# Every theorem's axiom set, recomputed in one statement and compared with the stored
# t.axioms. Anchored at each Axiom and walked in reverse (anchoring at the Theorem side,
# `MATCH (t:Theorem)-[:USES]->+(a {label: ...})`, timed out at 60 s in our tests).
# reach = theorems that reach the axiom in the graph; agree = those whose stored set
# contains it; stored = theorems whose stored set contains it. The two sets are equal
# exactly when reach = agree = stored. ~46 s for all 126 axioms (validation/report.md).
VERIFY_IN_GRAPH_CYPHER = (
    "MATCH (a:Axiom) "
    "CALL (a) { "
    "MATCH (a)<-[:USES]-+(t:Theorem) WITH DISTINCT t "
    "RETURN count(t) AS reach, sum(CASE WHEN a.label IN t.axioms THEN 1 ELSE 0 END) AS agree } "
    "WITH a, reach, agree, COUNT { MATCH (s:Theorem) WHERE a.label IN s.axioms } AS stored "
    "RETURN count(a) AS axioms, "
    "sum(CASE WHEN reach = stored AND agree = reach THEN 1 ELSE 0 END) AS identical, "
    "sum(reach) AS pairs_in_graph, sum(stored) AS pairs_stored, sum(agree) AS pairs_agree, "
    "collect(CASE WHEN NOT (reach = stored AND agree = reach) THEN a.label END) AS mismatched"
)


def open_store(path=STORE_PATH, read_only=True):
    if not path.exists():
        raise SystemExit(f"store not found: {path} (run `axiomtrace load` first)")
    return relate.connect(str(path), read_only=read_only)


def stats(conn):
    out = {}
    for lab in ("Theorem", "Axiom", "Definition", "OtherAxiom", "Section", "Check"):
        out[lab] = conn.execute(f"MATCH (n:{lab}) RETURN count(n) AS n").fetchall()[0]["n"]
    for rel in ("USES", "IN_SECTION", "CHILD_OF"):
        out[rel] = conn.execute(f"MATCH ()-[r:{rel}]->() RETURN count(r) AS n").fetchall()[0]["n"]
    b = conn.execute("MATCH (b:Build) RETURN b.setmmSha AS sha, b.builtAt AS at").fetchall()
    if b:
        out["setmmSha"], out["builtAt"] = b[0]["sha"], b[0]["at"]
    return out


def axioms(conn, label):
    rows = conn.execute(
        "MATCH (t:Theorem {label: $l}) RETURN t.axioms AS axioms, t.axiomCount AS n, "
        "t.defCount AS defs, t.usesChoice AS choice, t.depth AS depth, t.url AS url",
        {"l": label}).fetchall()
    return rows[0] if rows else None


def why(conn, theorem, target):
    """Shortest USES chain from a theorem to an axiom (or any assertion). (chain, seconds)"""
    t0 = time.perf_counter()
    rows = conn.execute(WHY_CYPHER, {"t": theorem, "a": target}).fetchall()
    return (rows[0]["chain"] if rows else None), time.perf_counter() - t0


def closure_in_graph(conn, label):
    """Axiom set of a theorem computed live in the graph. (sorted labels, seconds)"""
    t0 = time.perf_counter()
    rows = conn.execute(CLOSURE_CYPHER, {"l": label}).fetchall()
    secs = time.perf_counter() - t0
    return sorted(rows[0]["axioms"] if rows else []), secs


def verify_in_graph(conn):
    """Run VERIFY_IN_GRAPH_CYPHER. Returns a dict with the counts and seconds."""
    t0 = time.perf_counter()
    row = dict(conn.execute(VERIFY_IN_GRAPH_CYPHER).fetchall()[0])
    row["seconds"] = round(time.perf_counter() - t0, 1)
    row["mismatched"] = sorted(x for x in row["mismatched"] if x is not None)
    return row
