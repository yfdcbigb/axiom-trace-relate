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


CHECKS = {f.__name__: f for f in (relate_counts, relate_2p2e4, relate_zorn_chain,
                                  relate_zorn_closure, why, axioms, impact, search, verify_store)}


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
