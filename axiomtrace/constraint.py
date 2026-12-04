"""FR-36 on screen: "without the axiom of choice" questions, search only vs
search + graph filter, computed live from the store.

For each constraint question (eval/constraint_questions.jsonl) the same SEARCH
runs twice: once as is, once with the graph filter (`t.usesChoice = false`, or
`NOT <ax> IN t.axioms` for a single axiom). Every returned label is then looked
up again in the store with a separate MATCH, so the "uses choice" mark does not
come from the search rows themselves.
"""
import json
import time

from . import REPO_ROOT
from . import search as S

QUESTIONS_PATH = REPO_ROOT / "eval" / "constraint_questions.jsonl"
URL = S.URL


def read_questions(path=QUESTIONS_PATH):
    if not path.exists():
        raise SystemExit(f"constraint questions not found: {path}")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def _violations(conn, labels, without):
    """label -> True if the theorem uses the excluded axiom(s), from a fresh MATCH."""
    if not labels:
        return {}
    rows = conn.execute("MATCH (t:Theorem) WHERE t.label IN $labels "
                        "RETURN t.label AS label, t.usesChoice AS choice, t.axioms AS axioms",
                        {"labels": list(labels)}).fetchall()
    if without.lower() == "choice":
        return {r["label"]: bool(r["choice"]) for r in rows}
    return {r["label"]: without in (r["axioms"] or []) for r in rows}


def _hits(rows, marks):
    return [{"rank": r["rank"], "label": r["label"], "score": round(float(r["score"]), 4),
             "violates": marks[r["label"]], "url": r["url"]} for r in rows]


def run(conn, questions, mode="vector", k=10, without="choice", qvecs=None):
    """Returns a JSON-ready dict. qvecs: optional {id: query vector} (skips embedding)."""
    t0 = time.perf_counter()
    out = []
    for q in questions:
        qv = (qvecs or {}).get(q["id"])
        if qv is None and mode != "fulltext":
            qv = S.query_vector(q["question"])
        only, _ = S.search(conn, q["question"], mode, k, None, None, qvec=qv)
        filt, _ = S.search(conn, q["question"], mode, k, S.Filters(without=without), None, qvec=qv)
        marks = _violations(conn, {r["label"] for r in only + filt}, without)
        a, b = _hits(only, marks), _hits(filt, marks)
        expected = set(q.get("expected") or [])
        out.append({"id": q["id"], "question": q["question"], "expected": sorted(expected),
                    "search_only": a, "search_filtered": b,
                    "violations_only": sum(h["violates"] for h in a),
                    "violations_filtered": sum(h["violates"] for h in b),
                    "expected_found_only": bool(expected & {h["label"] for h in a}),
                    "expected_found_filtered": bool(expected & {h["label"] for h in b})})
    return {
        "mode": mode, "k": k, "without": without, "source": "live (read-only store)",
        "filter": ("t.usesChoice = false" if without.lower() == "choice"
                   else f"NOT '{without}' IN t.axioms"),
        "questions": out,
        "totals": {"questions": len(out),
                   "results_only": sum(len(r["search_only"]) for r in out),
                   "results_filtered": sum(len(r["search_filtered"]) for r in out),
                   "violations_only": sum(r["violations_only"] for r in out),
                   "violations_filtered": sum(r["violations_filtered"] for r in out),
                   "questions_with_violation_only": sum(1 for r in out if r["violations_only"]),
                   "with_expected": sum(1 for r in out if r["expected"]),
                   "expected_found_only": sum(r["expected_found_only"] for r in out),
                   "expected_found_filtered": sum(r["expected_found_filtered"] for r in out)},
        "seconds": round(time.perf_counter() - t0, 2),
    }


def summary_line(res):
    t = res["totals"]
    what = "a choice axiom" if res["without"].lower() == "choice" else res["without"]
    return (f"search only: {t['violations_only']}/{t['results_only']} use {what} · "
            f"search + graph filter: {t['violations_filtered']}/{t['results_filtered']}")
