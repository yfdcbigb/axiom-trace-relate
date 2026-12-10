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


# ---- impact: what depends on X (reverse reachability, anchored at X) ------------------
# Theorems whose proofs use X directly or through other theorems. Anchored at the named
# node and walked backwards over USES (ax-ac2: 339 theorems in ~7 ms; ax-mp: 48,536 in ~1 s).
_IMPACT_MATCH = "MATCH (x:Assertion {label: $l})<-[:USES]-+(t:Theorem) WITH DISTINCT t "
IMPACT_COUNT_CYPHER = (_IMPACT_MATCH + "RETURN count(t) AS n, "
                       "sum(CASE WHEN t.mathbox = true THEN 1 ELSE 0 END) AS mathbox")
IMPACT_LABELS_CYPHER = _IMPACT_MATCH + "RETURN t.label AS label"
IMPACT_SECTIONS_CYPHER = (_IMPACT_MATCH + "RETURN t.section AS section, t.mathbox AS mathbox, "
                          "count(*) AS n ORDER BY n DESC, section LIMIT $k")
IMPACT_TOP_CYPHER = (_IMPACT_MATCH + "RETURN t.label AS label, t.section AS section, "
                     "COUNT { (t)<-[:USES]-(:Theorem) } AS usedBy ORDER BY usedBy DESC, label LIMIT $k")
TARGET_CYPHER = ("MATCH (x:Assertion {label: $l}) RETURN x.label AS label, labels(x) AS labels, "
                 "x.section AS section, x.mathbox AS mathbox, "
                 "COUNT { (x)<-[:USES]-(:Theorem) } AS direct")
STORED_AXIOM_USERS_CYPHER = "MATCH (t:Theorem) WHERE $l IN t.axioms RETURN count(t) AS n"


def impact_labels(conn, label):
    """All theorems that depend on `label` (set of labels), and seconds."""
    t0 = time.perf_counter()
    rows = conn.execute(IMPACT_LABELS_CYPHER, {"l": label}).fetchall()
    return {r["label"] for r in rows}, time.perf_counter() - t0


# ---- paths: every USES path from a theorem to an axiom (or any assertion) -------------
# A node lies on a path s ->+ x iff s reaches it and it reaches x. Relate computes the
# second set (reverse reachability anchored at x, as in impact) and returns the USES
# edges among those nodes; the client then keeps what s reaches inside that small
# induced subgraph (every node after s on such a path reaches x, so no path leaves it).
# Anchoring both ends in one MATCH with EXISTS {(s)-[:USES]->+(n)} per node did not
# finish within 100 s in our tests. zorn -> ax-ac2: 339 candidates, 4 path edges, ~0.3 s.
PATHS_EDGES_CYPHER = (
    "MATCH (x:Assertion {label: $x})<-[:USES]-+(n:Theorem) WITH x, collect(DISTINCT n) AS ns "
    "WITH [n IN ns | n.label] + [x.label] AS keep, ns "
    "UNWIND ns AS a MATCH (a)-[:USES]->(b:Assertion) WHERE b.label IN keep "
    "RETURN a.label AS a, b.label AS b"
)


def paths_subgraph(conn, source, target):
    """USES edges on paths source ->+ target, as a sorted list of (a, b); and seconds."""
    import collections
    t0 = time.perf_counter()
    edges = [(r["a"], r["b"]) for r in conn.execute(PATHS_EDGES_CYPHER, {"x": target}).fetchall()]
    adj = collections.defaultdict(list)
    for a, b in edges:
        adj[a].append(b)
    seen, todo = {source}, [source]
    while todo:
        for b in adj[todo.pop()]:
            if b not in seen:
                seen.add(b)
                todo.append(b)
    sub = sorted((a, b) for a, b in edges if a in seen and b in seen)
    return sub, time.perf_counter() - t0


# ---- forward subgraph: every USES edge below a theorem -------------------------------
# Anchored at the theorem: Relate walks forward to every theorem its proof rests on and
# returns their outgoing USES edges (bj-spcimdvv: ~0.8 s). Used by audit-claims to find
# the assertions that lie on EVERY path to an axiom.
FORWARD_EDGES_CYPHER = (
    "MATCH (s:Theorem {label: $l})-[:USES]->+(n:Theorem) WITH s, collect(DISTINCT n) AS ns "
    "UNWIND ([s] + ns) AS a MATCH (a)-[:USES]->(b:Assertion) RETURN a.label AS a, b.label AS b"
)


def on_every_path(conn, source, target):
    """Assertions (other than the ends) that every USES path source ->+ target passes
    through, nearest first; None if there is no path."""
    import collections
    edges = [(r["a"], r["b"]) for r in conn.execute(FORWARD_EDGES_CYPHER, {"l": source}).fetchall()]
    adj, radj = collections.defaultdict(set), collections.defaultdict(set)
    for a, b in edges:
        adj[a].add(b)
        radj[b].add(a)
    good, todo = {target}, [target]          # nodes that reach the target
    while todo:
        for a in radj[todo.pop()]:
            if a not in good:
                good.add(a)
                todo.append(a)
    if source not in good:
        return None

    def depth_without(block):
        """BFS distance from source to target avoiding `block` (None if cut)."""
        dist, todo = {source: 0}, collections.deque([source])
        while todo:
            x = todo.popleft()
            for b in adj[x]:
                if b == block or b in dist or b not in good:
                    continue
                dist[b] = dist[x] + 1
                todo.append(b)
        return dist

    base = depth_without(None)
    cut = [n for n in good if n not in (source, target) and target not in depth_without(n)]
    return sorted(cut, key=lambda n: (base.get(n, 0), n))


def texts(conn, labels):
    """label -> description text for the given assertions."""
    rows = conn.execute("MATCH (n:Assertion) WHERE n.label IN $ls RETURN n.label AS l, n.text AS t",
                        {"ls": list(labels)}).fetchall()
    return {r["l"]: r["t"] or "" for r in rows}
