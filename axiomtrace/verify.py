"""FR-20/21/22: compare our axiom sets with Metamath's own `show trace_back`.

Oracle format (metamath-exe, `set width 9999`), one block per statement:
    MM> Statement "2p2e4" assumes the following axioms ($a statements):
      ax-mp ax-1 ... df-4
    MM> Statement "idi" assumes the following axioms ($a statements):
      (None)
We compare the ax-* sets and the df-* sets separately (spec 7.4).
"""
import csv
import gzip
import json
import random
import re
import time

from . import VALIDATION_DIR

ORACLE_RAW = VALIDATION_DIR / "oracle" / "metamath_trace_back_raw.txt"
ORACLE_GZ = ORACLE_RAW.with_name(ORACLE_RAW.name + ".gz")     # the committed copy
SAMPLE_LABELS = VALIDATION_DIR / "oracle" / "sample_labels.txt"
SEED = 20261207
HEADER_RE = re.compile(r'Statement "([^"]+)" assumes the following axioms')


def read_oracle_text():
    """Raw oracle output from the .txt file, else from its .gz copy; None if absent."""
    if ORACLE_RAW.exists():
        return ORACLE_RAW.read_text(encoding="utf-8", errors="replace")
    gz = ORACLE_RAW.with_name(ORACLE_RAW.name + ".gz")
    if gz.exists():
        with gzip.open(gz, "rt", encoding="utf-8", errors="replace") as f:
            return f.read()
    return None


def parse_oracle(text):
    """Return {label: [axiom labels]} from raw trace_back output."""
    out, current = {}, None
    for line in text.splitlines():
        m = HEADER_RE.search(line)
        if m:
            current = m.group(1)
            out[current] = []
            continue
        if line.startswith("MM>"):
            current = None                    # some other command's echo
            continue
        if current is not None and line.strip() and line.strip() != "(None)":
            out[current].extend(line.split())
    return out


def split_sets(labels):
    ax = {x for x in labels if x.startswith("ax-")}
    df = {x for x in labels if x.startswith("df-")}
    return ax, df


# ---- sampling ---------------------------------------------------------------
def sample_random(theorems, n=200, seed=SEED):
    labels = sorted(theorems, key=lambda r: r["seq"])
    return [r["label"] for r in random.Random(seed).sample(labels, n)]


def sample_stratified(theorems, closure, seed=SEED):
    """500 = 200 random + 100 usesChoice + 100 mathbox + 100 deepest (spec 12)."""
    rng = random.Random(seed)
    pool = sorted(theorems, key=lambda r: r["seq"])
    chosen, seen = [], set()

    def take(cands, k):
        cands = [c for c in cands if c not in seen]
        for lab in rng.sample(cands, min(k, len(cands))):
            seen.add(lab)
            chosen.append(lab)

    take([r["label"] for r in pool], 200)
    take([r["label"] for r in pool if closure[r["label"]]["usesChoice"]], 100)
    take([r["label"] for r in pool if r["mathbox"]], 100)
    deepest = sorted(pool, key=lambda r: (-closure[r["label"]]["depth"], r["seq"]))
    for r in deepest:
        if len(chosen) >= 500:
            break
        if r["label"] not in seen:
            seen.add(r["label"])
            chosen.append(r["label"])
    return chosen


# ---- comparison ---------------------------------------------------------------
def compare(labels, closure, oracle):
    rows = []
    for lab in labels:
        if lab not in oracle:
            rows.append({"label": lab, "status": "missing-in-oracle"})
            continue
        ours = closure[lab]
        off_ax, off_df = split_sets(oracle[lab])
        our_ax, our_df = set(ours["axioms"]), set(ours["definitions"])
        rows.append({
            "label": lab,
            "status": "ok" if (our_ax == off_ax and our_df == off_df) else "mismatch",
            "axMatch": our_ax == off_ax, "dfMatch": our_df == off_df,
            "oursAx": len(our_ax), "officialAx": len(off_ax),
            "oursDf": len(our_df), "officialDf": len(off_df),
            "axOnlyOurs": sorted(our_ax - off_ax), "axOnlyOfficial": sorted(off_ax - our_ax),
            "dfOnlyOurs": sorted(our_df - off_df), "dfOnlyOfficial": sorted(off_df - our_df),
        })
    return rows


def summarize(rows):
    checked = [r for r in rows if r["status"] != "missing-in-oracle"]
    return {
        "sampled": len(rows), "checked": len(checked),
        "missingInOracle": len(rows) - len(checked),
        "axMatch": sum(r["axMatch"] for r in checked),
        "dfMatch": sum(r["dfMatch"] for r in checked),
        "bothMatch": sum(r["status"] == "ok" for r in checked),
    }


def write_sample_csv(rows, path):
    cols = ["label", "status", "axMatch", "dfMatch", "oursAx", "officialAx", "oursDf",
            "officialDf", "axOnlyOurs", "axOnlyOfficial", "dfOnlyOurs", "dfOnlyOfficial"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: (" ".join(r[c]) if isinstance(r.get(c), list) else r.get(c, ""))
                        for c in cols})


def write_checks(conn, rows, oracle_name, oracle_version):
    """FR-22: (:Check) nodes for the sampled labels (replaces earlier checks)."""
    conn.execute("MATCH (c:Check) DETACH DELETE c")
    items = [{"label": r["label"], "ours": r["oursAx"], "official": r["officialAx"],
              "axMatch": r["axMatch"], "dfMatch": r["dfMatch"],
              "match": r["status"] == "ok", "oracle": oracle_name, "oracleVersion": oracle_version}
             for r in rows if r["status"] != "missing-in-oracle"]
    conn.execute("UNWIND $rows AS r CREATE (c:Check) SET c = r "
                 "WITH c MATCH (t:Theorem {label: c.label}) CREATE (c)-[:CHECKS]->(t)",
                 {"rows": items})
    conn.commit()
    return len(items)


# ---- FR-21: in-graph cross-check ------------------------------------------------
def graph_crosscheck(conn, theorems, closure, axiom_labels, n=50, seed=SEED):
    """For n reachable and n unreachable (theorem, axiom) pairs, ask Relate
    whether a USES path exists (SHORTEST 1) and compare with our closure."""
    rng = random.Random(seed + 21)
    pool = sorted((r["label"] for r in theorems if closure[r["label"]]["axioms"]))
    pos, neg = [], []
    while len(pos) < n:
        t = rng.choice(pool)
        pos.append((t, rng.choice(closure[t]["axioms"])))
    while len(neg) < n:
        t = rng.choice(pool)
        missing = sorted(set(axiom_labels) - set(closure[t]["axioms"]))
        if missing:
            neg.append((t, rng.choice(missing)))
    q = ("MATCH p = SHORTEST 1 (t:Theorem {label: $t})-[:USES]->+(a:Axiom {label: $a}) "
         "RETURN length(p) AS hops")
    results = []
    for expected, pairs in ((True, pos), (False, neg)):
        for t, a in pairs:
            t0 = time.perf_counter()
            rows = conn.execute(q, {"t": t, "a": a}).fetchall()
            secs = time.perf_counter() - t0
            got = bool(rows)
            results.append({"theorem": t, "axiom": a, "expected": expected, "graph": got,
                            "agree": got == expected, "hops": rows[0]["hops"] if rows else None,
                            "seconds": round(secs, 3)})
    times = [r["seconds"] for r in results]
    summary = {
        "pairs": len(results), "agree": sum(r["agree"] for r in results),
        "reachablePairs": n, "unreachablePairs": n,
        "maxSeconds": max(times), "meanSeconds": round(sum(times) / len(times), 3),
        "maxSecondsUnreachable": max(r["seconds"] for r in results if not r["expected"]),
    }
    return summary, results


# ---- store-only check (fresh clone: committed store + committed .gz oracle) ----------
STORE_AXIOMS_CYPHER = ("MATCH (t:Theorem) "
                       "RETURN t.label AS label, t.axioms AS axioms, t.defCount AS defCount")


def read_oracle_gz(path=None):
    """The committed oracle file (gzip; default ORACLE_GZ). Raises FileNotFoundError if absent."""
    with gzip.open(path or ORACLE_GZ, "rt", encoding="utf-8", errors="replace") as f:
        return f.read()


def read_store_axioms(conn):
    """{label: (stored ax-* labels, stored definition count)} for every :Theorem."""
    return {r["label"]: (list(r["axioms"] or []), r["defCount"])
            for r in conn.execute(STORE_AXIOMS_CYPHER).fetchall()}


def compare_store(stored, oracle, show=20):
    """Compare every stored theorem with the oracle. The store keeps the ax-* labels
    (t.axioms) but only the number of definitions (t.defCount), so df-* is compared by
    count, not as a set."""
    ax_bad, df_bad, missing = [], [], []
    for lab in sorted(stored):
        axioms, def_count = stored[lab]
        if lab not in oracle:
            missing.append(lab)
            continue
        off_ax, off_df = split_sets(oracle[lab])
        ours = set(axioms)
        if ours != off_ax:
            ax_bad.append({"label": lab, "axOnlyStore": sorted(ours - off_ax),
                           "axOnlyOracle": sorted(off_ax - ours)})
        if def_count != len(off_df):
            df_bad.append({"label": lab, "storeDefCount": def_count,
                           "oracleDfCount": len(off_df)})
    checked = len(stored) - len(missing)
    return {
        "theorems": len(stored), "checked": checked,
        "missingInOracle": missing[:show], "missingInOracleCount": len(missing),
        "axMatch": checked - len(ax_bad), "axMismatchCount": len(ax_bad),
        "dfCountMatch": checked - len(df_bad), "dfCountMismatchCount": len(df_bad),
        "oracleBlocks": len(oracle),
        "oracleOnly": sorted(lab for lab in oracle if lab not in stored),
        "mismatches": ax_bad[:show], "dfCountMismatches": df_bad[:show],
        "allMatch": not (ax_bad or df_bad or missing) and checked > 0,
    }


def oracle_provenance():
    ref = json.loads((VALIDATION_DIR / "reference_counts.json").read_text(encoding="utf-8"))
    return {"oracle": "metamath-exe show trace_back /axioms /essential",
            "oracleVersion": ref["toolVersion"], "oracleCommit": ref["toolCommit"],
            "setmmSha": ref["setmmSha"]}
