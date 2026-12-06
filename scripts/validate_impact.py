"""Validate `axiomtrace impact` (reverse USES reachability computed in Relate) against
sources that do not use the graph:

1. every one of the 126 axioms: the set of dependent theorems in the graph must equal
   the set of theorems whose client-side closure (bitset DP, build/closure.jsonl)
   contains the axiom;
2. a sample of theorems and definitions: the dependent set must equal a client-side
   reverse breadth-first search over the USES edges from the parser
   (build/parsed.jsonl), with no store involved.

Needs build/ (from a rebuild: scripts/build_all.*) and the store. Read-only. Writes
validation/impact_check.csv and the summary to data/meta.json (`impactValidation`).

Run: python scripts/validate_impact.py [--sample 20] [--no-record]
"""
import argparse
import collections
import csv
import datetime
import platform
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from axiomtrace import CLOSURE_PATH, PARSED_PATH, VALIDATION_DIR, report  # noqa: E402
from axiomtrace import query as Q  # noqa: E402
from axiomtrace.closure import read_records, read_rows  # noqa: E402
from axiomtrace.meta import update_meta  # noqa: E402

SEED = 20261207
NOTABLE = ["zorn", "syl", "numth3", "axac3"]          # well known / heavily used


def reverse_bfs(rev, start):
    seen, todo = set(), collections.deque([start])
    while todo:
        for t in rev.get(todo.popleft(), ()):
            if t not in seen:
                seen.add(t)
                todo.append(t)
    return seen


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sample", type=int, default=20, help="theorems to sample (incl. 4 notable)")
    ap.add_argument("--no-record", action="store_true")
    args = ap.parse_args()
    for p in (PARSED_PATH, CLOSURE_PATH):
        if not p.exists():
            sys.exit(f"{p} missing: run a rebuild first (scripts/build_all.*)")
    records = read_records(PARSED_PATH)
    closure = read_rows(CLOSURE_PATH)
    theorems = [r for r in records if r["cls"] == "Theorem"]
    rev = collections.defaultdict(list)                 # used label -> theorems using it
    for r in theorems:
        for u in r["uses"]:
            rev[u].append(r["label"])
    axioms = sorted(r["label"] for r in records if r["cls"] == "Axiom")
    dp_users = collections.defaultdict(set)
    for lab, row in closure.items():
        for ax in row["axioms"]:
            dp_users[ax].add(lab)

    rng = random.Random(SEED)
    pool = sorted(r["label"] for r in theorems)
    used = [lab for lab in pool if rev.get(lab)]
    n_rand = max(0, args.sample - len(NOTABLE))
    picks = NOTABLE + rng.sample(pool, n_rand // 2) + rng.sample(used, n_rand - n_rand // 2)
    defs = sorted(r["label"] for r in records if r["cls"] == "Definition")
    def_picks = ["df-ac", "df-cnv"] + rng.sample(defs, 1)

    import relate
    from axiomtrace import STORE_PATH
    conn = relate.connect(str(STORE_PATH), read_only=True)
    rows, t_all = [], time.perf_counter()
    try:
        for kind, labels in (("Axiom", axioms), ("Theorem", picks), ("Definition", def_picks)):
            for lab in labels:
                graph, secs = Q.impact_labels(conn, lab)
                if kind == "Axiom":
                    ref, ref_name = dp_users[lab], "client closure DP (build/closure.jsonl)"
                else:
                    ref, ref_name = reverse_bfs(rev, lab), "client reverse BFS over parsed USES"
                rows.append({"kind": kind, "label": lab, "graph": len(graph), "reference": len(ref),
                             "identical": graph == ref, "onlyGraph": len(graph - ref),
                             "onlyReference": len(ref - graph), "seconds": round(secs, 4),
                             "referenceSource": ref_name})
    finally:
        conn.close()
    total = round(time.perf_counter() - t_all, 1)

    with open(VALIDATION_DIR / "impact_check.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    def part(kind):
        rs = [r for r in rows if r["kind"] == kind]
        return {"checked": len(rs), "identical": sum(r["identical"] for r in rs),
                "dependentsTotal": sum(r["graph"] for r in rs),
                "maxSeconds": max(r["seconds"] for r in rs),
                "labels": [r["label"] for r in rs] if kind != "Axiom" else None,
                "mismatched": [r["label"] for r in rs if not r["identical"]],
                "referenceSource": rs[0]["referenceSource"]}
    summary = {"axioms": part("Axiom"), "theorems": part("Theorem"), "definitions": part("Definition"),
               "seed": SEED, "totalSeconds": total,
               "measuredAt": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
               "platform": platform.platform(),
               "graphQuery": Q.IMPACT_LABELS_CYPHER,
               "metamathExe": "not run: metamath-exe is not installed on this Windows machine; "
                              "`show usage <label> /recursive` would be a third source"}
    for k in ("axioms", "theorems", "definitions"):
        s = summary[k]
        print(f"{k}: {s['identical']}/{s['checked']} identical vs {s['referenceSource']} "
              f"({s['dependentsTotal']:,} dependents in total; slowest query {s['maxSeconds']} s)"
              + (f"; MISMATCHED: {s['mismatched']}" if s["mismatched"] else ""))
    print(f"total {total} s; details in validation/impact_check.csv")
    if not args.no_record:
        update_meta(impactValidation=summary)
        report.write()
    ok = all(summary[k]["identical"] == summary[k]["checked"] for k in ("axioms", "theorems", "definitions"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
