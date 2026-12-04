"""Read-only queries against the published Relate store (minimal Phase A set)."""
import time

import relate

from . import STORE_PATH

WHY_CYPHER = (
    "MATCH p = SHORTEST 1 (t:Theorem {label: $t})-[:USES]->+(a:Assertion {label: $a}) "
    "RETURN [n IN nodes(p) | n.label] AS chain"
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
