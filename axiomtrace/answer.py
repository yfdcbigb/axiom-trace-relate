""""Verifiable answer" builders (spec 10.3), shared by the CLI (--json) and the
MCP wrapper (mcp_server.py). Every function takes an open read-only connection.

Evidence fields:
  chain_each_hop_in_proof  every hop (a -> b) of a returned chain is re-checked with a
                           separate `MATCH (a)-[:USES]->(b)` query (USES edges are the
                           labels referenced in a's proof, from the parser)
  oracle / oracle_match    from data/meta.json: the full metamath-exe comparison
                           (`verifyAll`) covers every theorem; a theorem listed as a
                           mismatch there would get "mismatch"; without that record the
                           (:Check) node for the theorem is used, else "unchecked"
"""
import json

from . import META_PATH
from .closure import CHOICE_AXIOMS

URL = "https://us.metamath.org/mpeuni/{}.html"
HOW_TO_VERIFY = ("Open each url; every next label appears in the proof of the previous one. "
                 "The theorem page lists the axioms it was proved from.")


def url(label):
    return URL.format(label)


def _meta():
    try:
        return json.loads(META_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def oracle_status(conn, label, meta=None):
    meta = meta if meta is not None else _meta()
    va = meta.get("verifyAll")
    if va and va.get("checked"):
        bad = {m["label"] for m in va.get("mismatches", [])}
        status = "mismatch" if label in bad else "match"
        return {"oracle": f"{va['oracle']} ({va['oracleVersion']}), all {va['checked']:,} theorems "
                          f"compared, {va['axMatch']:,} ax-* sets equal",
                "oracle_match": status}
    rows = conn.execute("MATCH (c:Check {label: $l}) RETURN c.match AS m, c.oracle AS o",
                        {"l": label}).fetchall()
    if rows:
        return {"oracle": rows[0]["o"], "oracle_match": "match" if rows[0]["m"] else "mismatch"}
    return {"oracle": "none", "oracle_match": "unchecked"}


def theorem(conn, label):
    rows = conn.execute(
        "MATCH (t:Theorem {label: $l}) RETURN t.label AS label, t.text AS text, t.axioms AS axioms, "
        "t.axiomCount AS axiomCount, t.defCount AS defCount, t.usesChoice AS usesChoice, "
        "t.choiceAxioms AS choiceAxioms, t.usesGroth AS usesGroth, t.depth AS depth, "
        "t.section AS section, t.mathbox AS mathbox", {"l": label}).fetchall()
    return dict(rows[0]) if rows else None


def chain(conn, label, axiom, k=1):
    """Up to k shortest USES chains label -> axiom, each hop re-checked."""
    k = max(1, min(int(k), 5))
    rows = conn.execute(
        f"MATCH p = SHORTEST {k} (t:Theorem {{label: $t}})-[:USES]->+(a:Assertion {{label: $a}}) "
        "RETURN [n IN nodes(p) | n.label] AS chain", {"t": label, "a": axiom}).fetchall()
    chains = [r["chain"] for r in rows]
    checked = all(hops_checked(conn, c) for c in chains) if chains else False
    return chains, checked


def hops_checked(conn, labels):
    pairs = [{"a": a, "b": b} for a, b in zip(labels, labels[1:])]
    n = conn.execute("UNWIND $pairs AS p MATCH (x:Assertion {label: p.a})-[:USES]->"
                     "(y:Assertion {label: p.b}) RETURN count(*) AS n", {"pairs": pairs}).fetchall()
    return n[0]["n"] == len(pairs)


def hop_list(labels):
    return [{"label": lab, "url": url(lab)} for lab in labels]


def in_graph(conn, label, stored):
    """The axiom set computed live in Relate (forward USES reachability), compared with
    the stored (materialized) set."""
    from .query import CLOSURE_CYPHER, closure_in_graph
    live, secs = closure_in_graph(conn, label)
    stored = sorted(stored or [])
    return {"axioms": live, "axiom_count": len(live), "seconds": round(secs, 4),
            "stored_count": len(stored), "matches_stored": live == stored,
            "only_in_graph": sorted(set(live) - set(stored)),
            "only_stored": sorted(set(stored) - set(live)),
            "cypher": CLOSURE_CYPHER.replace("$l", repr(label))}


def footprint(conn, label, live=True):
    """Axiom footprint of a theorem + (if it uses choice) one chain to a choice axiom.
    live: also compute the axiom set in the graph and compare (key `in_graph`)."""
    t = theorem(conn, label)
    meta = _meta()
    if t is None:
        return {"error": f"no theorem labelled {label!r}"}
    choice = t["choiceAxioms"] or []
    out = {"question": f"Which axioms does {label} use? Does it use the axiom of choice?",
           "answer": "yes" if t["usesChoice"] else "no",
           "theorem": {"label": label, "url": url(label), "text": t["text"]},
           "axioms": t["axioms"], "axiom_count": t["axiomCount"], "definition_count": t["defCount"],
           "choice_axioms": choice, "uses_ax_groth": t["usesGroth"], "chain": []}
    if live:          # first, so its timing is not warmed by the chain query below
        out["in_graph"] = in_graph(conn, label, t["axioms"])
    hops_ok = None
    if choice:
        chains, hops_ok = chain(conn, label, choice[0])
        if chains:
            out["chain"] = hop_list(chains[0])
    out["evidence"] = {"chain_each_hop_in_proof": hops_ok, **oracle_status(conn, label, meta),
                       "setmm_sha": meta.get("setmmSha")}
    if live:
        out["evidence"]["in_graph_matches_stored"] = out["in_graph"]["matches_stored"]
    out["how_to_verify"] = HOW_TO_VERIFY
    return out


def why(conn, label, axiom, k=1):
    t = theorem(conn, label)
    meta = _meta()
    if t is None:
        return {"error": f"no theorem labelled {label!r}"}
    chains, ok = chain(conn, label, axiom, k)
    return {"question": f"Why does {label} depend on {axiom}?",
            "answer": "yes" if chains else "no",
            "theorem": {"label": label, "url": url(label)},
            "axiom": {"label": axiom, "url": url(axiom)},
            "uses_axiom": axiom in (t["axioms"] or []),
            "chains": [{"hops": len(c) - 1, "chain": hop_list(c)} for c in chains],
            "evidence": {"chain_each_hop_in_proof": ok if chains else None,
                         **oracle_status(conn, label, meta), "setmm_sha": meta.get("setmmSha")},
            "how_to_verify": HOW_TO_VERIFY}


def compare(conn, a, b):
    ta, tb = theorem(conn, a), theorem(conn, b)
    if ta is None or tb is None:
        return {"error": f"no theorem labelled {a if ta is None else b!r}"}
    sa, sb = set(ta["axioms"] or []), set(tb["axioms"] or [])
    only_a, only_b = sorted(sa - sb), sorted(sb - sa)
    chains, all_ok = {}, True
    for src, axs in ((a, only_a), (b, only_b)):
        for ax in axs:
            c, ok = chain(conn, src, ax)
            all_ok = all_ok and ok
            chains[f"{src}->{ax}"] = hop_list(c[0]) if c else []
    meta = _meta()
    return {"question": f"Compare the axiom footprints of {a} and {b}.",
            "a": {"label": a, "url": url(a), "axiom_count": len(sa), "uses_choice": ta["usesChoice"]},
            "b": {"label": b, "url": url(b), "axiom_count": len(sb), "uses_choice": tb["usesChoice"]},
            "only_a": only_a, "only_b": only_b, "both": sorted(sa & sb), "chains": chains,
            "evidence": {"chain_each_hop_in_proof": all_ok if chains else None,
                         "a_" + "oracle_match": oracle_status(conn, a, meta)["oracle_match"],
                         "b_" + "oracle_match": oracle_status(conn, b, meta)["oracle_match"],
                         "setmm_sha": meta.get("setmmSha")},
            "how_to_verify": HOW_TO_VERIFY}


def alternatives(conn, label, axiom="choice", k=5):
    """Theorems semantically close to `label` (its own stored embedding as the query)
    that do not depend on `axiom` ('choice' = none of ax-ac/ac2/cc/dc)."""
    from . import search as S
    from .embed import dequantize
    rows = conn.execute("MATCH (t:Theorem {label: $l}) RETURN t.embedding AS e", {"l": label}).fetchall()
    if not rows:
        return {"error": f"no theorem labelled {label!r}"}
    if rows[0]["e"] is None:
        return {"error": f"{label} has no embedding (vector-less store or empty description)"}
    e = rows[0]["e"]
    vals = getattr(e, "values", e)
    q = [float(x) for x in dequantize([vals])[0]]
    flt = S.Filters(without=axiom)
    res = S.vector(conn, None, k + 1, flt, qvec=q)
    res = [r for r in res if r["label"] != label][:k]
    t = theorem(conn, label)
    return {"question": f"Theorems similar to {label} that do not use {axiom}",
            "theorem": {"label": label, "url": url(label), "uses_choice": t["usesChoice"],
                        "uses_axiom": (t["usesChoice"] if axiom.lower() == "choice"
                                       else axiom in (t["axioms"] or []))},
            "without": axiom,
            "results": [{"label": r["label"], "url": url(r["label"]), "score": round(r["score"], 4),
                         "uses_choice": r["usesChoice"], "text": r["text"]} for r in res],
            "evidence": {"filter": ("t.usesChoice = false" if axiom.lower() == "choice"
                                    else f"NOT '{axiom}' IN t.axioms"),
                         "note": "similarity = cosine of stored bge-small INT8 embeddings"},
            "how_to_verify": "Open each url; the axiom list on the page must not contain the excluded axiom."}


def validation_status(conn):
    meta = _meta()
    checks = conn.execute("MATCH (c:Check) RETURN c.match AS m, count(*) AS n").fetchall()
    out = {"setmm_sha": meta.get("setmmSha"), "setmm_sha256": meta.get("setmmSha256"),
           "check_nodes": {str(r["m"]): r["n"] for r in checks}}
    for key in ("verify", "verifyStratified", "verifyAll"):
        v = meta.get(key)
        if v:
            out[key] = {"mode": v.get("mode"), "checked": v.get("checked"),
                        "ax_equal": v.get("axMatch"), "df_equal": v.get("dfMatch"),
                        "oracle": v.get("oracle"), "oracle_version": v.get("oracleVersion")}
    g = meta.get("graphCheck")
    if g:
        out["graph_crosscheck"] = {"pairs": g.get("pairs"), "agree": g.get("agree")}
    return out


IMPACT_SEMANTICS = ("Theorems whose proofs in set.mm use {x} directly or transitively (through "
                    "other theorems). If {x} were removed, each of them would need a new proof; "
                    "this does not mean they would be false.")


def impact(conn, label, limit=10, sections=8):
    """What depends on `label` (an axiom, definition or theorem): reverse USES reachability
    in the graph, anchored at the label. Count, most-used dependents, section breakdown."""
    import time
    from . import query as Q
    rows = conn.execute(Q.TARGET_CYPHER, {"l": label}).fetchall()
    if not rows:
        return {"error": f"no axiom, definition or theorem labelled {label!r}"}
    x = dict(rows[0])
    kind = next((k for k in ("Axiom", "Definition", "Theorem", "OtherAxiom") if k in x["labels"]),
                "Assertion")
    limit, sections = max(0, min(int(limit), 50)), max(0, min(int(sections), 50))
    t0 = time.perf_counter()
    c = conn.execute(Q.IMPACT_COUNT_CYPHER, {"l": label}).fetchall()[0]
    count_secs = time.perf_counter() - t0
    secs_rows = (conn.execute(Q.IMPACT_SECTIONS_CYPHER, {"l": label, "k": sections}).fetchall()
                 if sections and c["n"] else [])
    top = (conn.execute(Q.IMPACT_TOP_CYPHER, {"l": label, "k": limit}).fetchall()
           if limit and c["n"] else [])
    total_secs = time.perf_counter() - t0
    evidence = {"cypher": Q.IMPACT_COUNT_CYPHER.replace("$l", repr(label)),
                "computed": "in the graph (reverse USES reachability anchored at the label)"}
    if kind == "Axiom":
        stored = conn.execute(Q.STORED_AXIOM_USERS_CYPHER, {"l": label}).fetchall()[0]["n"]
        evidence.update(stored_closure_count=stored, matches_stored_closure=stored == c["n"])
    n = c["n"]
    return {"question": f"Which theorems would lose their proof if {label} were removed?",
            "answer": f"{n:,} theorems depend on {label}",
            "semantics": IMPACT_SEMANTICS.format(x=label),
            "target": {"label": label, "kind": kind, "url": url(label), "section": x["section"],
                       "mathbox": x["mathbox"]},
            "dependents_count": n, "direct_dependents": x["direct"],
            "mathbox_dependents": c["mathbox"] or 0, "main_body_dependents": n - (c["mathbox"] or 0),
            "seconds": round(count_secs, 4), "total_seconds": round(total_secs, 3),
            "most_used_dependents": [{"label": r["label"], "url": url(r["label"]),
                                      "used_by": r["usedBy"], "section": r["section"]} for r in top],
            "sections": [{"section": r["section"], "mathbox": r["mathbox"], "theorems": r["n"]}
                         for r in secs_rows],
            "evidence": evidence,
            "how_to_verify": ("Each dependent's Metamath Proof Explorer page lists, under "
                              "'This theorem is referenced by', the theorems that use it; for an "
                              "axiom, its page's usage list and each dependent's axiom list "
                              "contain it. most_used_dependents are ranked by direct uses.")}
