"""FR-10/11: axiom and definition closure for every theorem.

Metamath requires every referenced statement to appear earlier in the file, so
file order is a topological order of the USES graph.  One pass in file order
with Python ints as bitsets gives, for each `|-` assertion, the set of
`|-` $a statements (ax-*, df-*, other) it ultimately rests on.  This is the
client-side implementation; its result is written back as node properties (a
materialized cache: the in-index vector WHERE filter can only use node
properties).  Relate computes the same closure in the graph with a quantified
path pattern (query.CLOSURE_CYPHER, query.VERIFY_IN_GRAPH_CYPHER; `axiomtrace
axioms`, `axiomtrace verify --in-graph`); the two implementations agree on every
theorem-axiom pair, and both agree with metamath-exe.
"""
import json
import time

CHOICE_AXIOMS = ("ax-ac", "ax-ac2", "ax-cc", "ax-dc")   # usesChoice
STRONG_AXIOMS = ("ax-groth",)                           # flagged separately


def compute(records):
    """Return (rows, info).  rows: label -> closure dict for `|-` assertions."""
    t0 = time.perf_counter()
    provable = [r for r in records if r["typecode"] == "|-"]
    base = [r["label"] for r in provable if r["keyword"] == "$a"]   # ax-*, df-*, other
    bit_of = {lab: 1 << i for i, lab in enumerate(base)}
    bits, depth = {}, {}
    for r in provable:                                  # file order = topological order
        lab = r["label"]
        if r["keyword"] == "$a":
            bits[lab], depth[lab] = bit_of[lab], 0
            continue
        acc, d = 0, -1
        for u in r["uses"]:                             # every u is earlier: KeyError = bug
            acc |= bits[u]
            if depth[u] > d:
                d = depth[u]
        bits[lab], depth[lab] = acc, d + 1
    dp_seconds = time.perf_counter() - t0

    def members(mask):
        out, i = [], 0
        while mask:
            if mask & 1:
                out.append(base[i])
            mask >>= 1
            i += 1
        return out

    rows = {}
    for r in provable:
        if r["keyword"] != "$p":
            continue
        labs = members(bits[r["label"]])
        axioms = [x for x in labs if x.startswith("ax-")]
        defs = [x for x in labs if x.startswith("df-")]
        other = [x for x in labs if not x.startswith(("ax-", "df-"))]
        choice = [x for x in axioms if x in CHOICE_AXIOMS]
        rows[r["label"]] = {
            "label": r["label"], "axioms": axioms, "definitions": defs, "otherAxioms": other,
            "axiomCount": len(axioms), "defCount": len(defs),
            "usesChoice": bool(choice), "choiceAxioms": choice,
            "usesGroth": any(x in STRONG_AXIOMS for x in axioms),
            "depth": depth[r["label"]],
        }
    all_ax = sorted(x for x in base if x.startswith("ax-"))
    info = {
        "closureSeconds": round(time.perf_counter() - t0, 2),
        "closureDpSeconds": round(dp_seconds, 2),
        "axiomLabels": all_ax,
        "choiceAxiomsPresent": [x for x in CHOICE_AXIOMS if x in bit_of],
        "strongAxiomsPresent": [x for x in STRONG_AXIOMS if x in bit_of],
        "maxDepth": max((v["depth"] for v in rows.values()), default=0),
        "theoremsUsingChoice": sum(v["usesChoice"] for v in rows.values()),
        "theoremsUsingGroth": sum(v["usesGroth"] for v in rows.values()),
    }
    return rows, info


def read_records(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def write_rows(rows, path):
    with open(path, "w", encoding="utf-8") as f:
        for row in rows.values():
            f.write(json.dumps(row) + "\n")


def read_rows(path):
    rows = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            rows[row["label"]] = row
    return rows
