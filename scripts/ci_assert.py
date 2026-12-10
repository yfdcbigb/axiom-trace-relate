"""Assertions for the CI quickstart (.github/workflows/ci.yml).

Reads the JSON output of one command on stdin and checks the values the README promises.
`relate ... --jsonl` prints one JSON object per row; `axiomtrace ... --json` prints one
JSON document. Exits 1 with a message on the first failed check.

Usage: <command> | python scripts/ci_assert.py <check>
"""
import json
import sys

ZORN_CHAIN = ["zorn", "numth3", "cardeqv", "axac3", "ax-ac2"]
TWO_P_TWO = ["ax-mp", "ax-1", "ax-2", "ax-3", "ax-gen", "ax-4", "ax-5", "ax-6", "ax-7",
             "ax-8", "ax-9", "ax-ext", "ax-1cn", "ax-addcl", "ax-addass"]


def rows(text):
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def relate_counts(text):
    (r,) = rows(text)
    return r == {"theorems": 48591, "axioms": 126, "definitions": 1480, "uses_edges": 922775}, r


def relate_2p2e4(text):
    (r,) = rows(text)
    return (r["n"] == 15 and r["choice"] is False and sorted(r["axioms"]) == sorted(TWO_P_TWO)), r


def relate_zorn_chain(text):
    (r,) = rows(text)
    return (r["chain"] == ZORN_CHAIN and r["hops"] == 4), r


def relate_zorn_closure(text):
    (r,) = rows(text)
    return (r["in_graph"] == 22 and r["stored"] == 22 and r["same_set"] is True
            and "ax-ac2" in r["axioms"]), {k: r[k] for k in ("in_graph", "stored", "same_set")}


def why(text):
    d = json.loads(text)
    chain = [n["label"] for n in d["chains"][0]["chain"]]
    return (d["uses_axiom"] is True and chain == ZORN_CHAIN), chain


def axioms(text):
    d = json.loads(text)
    g = d["in_graph"]
    return (d["axiom_count"] == 22 and g["axiom_count"] == 22 and g["matches_stored"] is True
            and d["choice_axioms"] == ["ax-ac2"]), {"stored": d["axiom_count"], "in_graph": g["axiom_count"]}


def impact(text):
    d = json.loads(text)
    return (d["dependents_count"] == 339 and d["direct_dependents"] == 3), d["answer"]


def search(text):
    d = json.loads(text)
    top = [r["label"] for r in d["results"]]
    return (len(top) == 5 and top[0] == "lbsex"), top


def verify_store(text):
    d = json.loads(text)
    return (d["allMatch"] is True and d["theorems"] == 48591 and d["axMatch"] == 48591
            and d["dfCountMatch"] == 48591 and d["mismatches"] == []
            and d["missingInOracleCount"] == 0), \
        {k: d[k] for k in ("theorems", "axMatch", "dfCountMatch", "axMismatchCount", "seconds")}


def explore(text):
    """`axiomtrace explore --html F --json`: the views' numbers, and F is self-contained."""
    import re
    d = json.loads(text)
    v = {x["id"]: x["stats"] for x in d["views"]}
    page = open(d["html"], encoding="utf-8").read()
    urls = re.findall(r"https?://[^\s\"'<>)]+", page)
    foreign = [u for u in urls if not re.match(r"https://(us\.metamath\.org/mpeuni/|github\.com/)", u)]
    ok = (len(v) == 9
          and v["zorn"]["chain"] == ZORN_CHAIN and v["zorn"]["hops"] == 4
          and (v["zorn"]["nodes"], v["zorn"]["edges"]) == (5, 4)
          and v["impact-ax-ac2"]["dependents"] == 339 and v["impact-ax-ac2"]["direct"] == 3
          and v["impact-ax-ac2"]["stored"] == 339 and v["impact-ax-ac2"]["nodes"] == 340
          and v["zorn-axioms"]["axioms"] == 22 and v["zorn-axioms"]["same"] is True
          and v["2p2e4"]["axioms"] == 15 and v["2p2e4"]["choice"] == []
          and (v["dimval"]["nodes"], v["dimval"]["edges"]) == (21, 26)
          and (v["zorn-vs-zorng"]["a"], v["zorn-vs-zorng"]["b"]) == (22, 21)
          and v["zorn-vs-zorng"]["only_a"] == ["ax-ac2"]
          and v["hlathil"]["depth"] == 464 and v["hlathil"]["checked"] == 464
          and v["impact-ax-groth"]["dependents"] == 22
          and d["bytes"] < 1_500_000 and urls and not foreign)
    return ok, {"views": len(v), "zorn_hops": v.get("zorn", {}).get("hops"),
                "ax-ac2_dependents": v.get("impact-ax-ac2", {}).get("dependents"),
                "bytes": d["bytes"], "foreign_urls": foreign[:3], "seconds": d.get("seconds")}


def audit_claims(text):
    """`axiomtrace audit-claims --json`: claim counts (eval/claims-audit.md) and the live
    re-check. Chains are not asserted (SHORTEST 1 may pick either of two equal paths)."""
    d = json.loads(text)
    c, lv = d["counts"], d["liveCheck"]
    want = {"claims": 1886, "audited": 1740, "consistent": 1716, "inconsistent": 24,
            "ambiguous": 66, "hypothetical": 74}
    got = {k: c[k] for k in want}
    ok = (got == want and len(d["inconsistent"]) == 24 and lv["disagree"] == []
          and lv["agree"] == lv["subjects"] > 0)
    return ok, {**got, "live": f"{lv['agree']}/{lv['subjects']}",
                "seconds": d["seconds"]["total"]}


CHECKS = {f.__name__: f for f in (relate_counts, relate_2p2e4, relate_zorn_chain,
                                  relate_zorn_closure, why, axioms, impact, search, verify_store,
                                  explore, audit_claims)}


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in CHECKS:
        sys.exit(f"usage: ... | python {sys.argv[0]} {{{','.join(CHECKS)}}}")
    text = sys.stdin.read()
    try:
        ok, shown = CHECKS[sys.argv[1]](text)
    except Exception as e:                       # malformed output counts as a failure
        ok, shown = False, f"{type(e).__name__}: {e}; output was: {text[:500]!r}"
    print(f"{'PASS' if ok else 'FAIL'} {sys.argv[1]}: {shown}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
