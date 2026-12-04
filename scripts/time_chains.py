"""Go/No-Go step 4: time `SHORTEST 1` chains to ax-ac2 for 20 theorems.

Picks 20 theorems whose axiom set contains ax-ac2 (fixed seed), runs the `why`
query read-only through the Python client, checks that every hop is a USES
edge produced by the parser, and writes validation/chains.csv.
Optionally (--cli) runs the same query through the relate CLI for timing.
"""
import argparse
import csv
import random
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from axiomtrace import CLOSURE_PATH, PARSED_PATH, STORE_PATH, VALIDATION_DIR  # noqa: E402
from axiomtrace import report  # noqa: E402
from axiomtrace.closure import read_records, read_rows  # noqa: E402
from axiomtrace.meta import update_meta  # noqa: E402
from axiomtrace.query import WHY_CYPHER, open_store  # noqa: E402

SEED = 20261207
RELATE_EXE = Path.home() / "AppData/Local/Programs/relate/relate.exe"


def cli_time(theorem, axiom):
    query = WHY_CYPHER.replace("$t", f"'{theorem}'").replace("$a", f"'{axiom}'")
    t0 = time.perf_counter()
    proc = subprocess.run([str(RELATE_EXE), "--database", str(STORE_PATH), "--read-only", query],
                          capture_output=True, text=True, timeout=600)
    return round(time.perf_counter() - t0, 3), proc.returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--axiom", default="ax-ac2")
    ap.add_argument("-n", type=int, default=20)
    ap.add_argument("--cli", action="store_true", help="also time the relate CLI")
    args = ap.parse_args()

    records = read_records(PARSED_PATH)
    uses = {r["label"]: set(r["uses"]) for r in records if r["cls"] == "Theorem"}
    closure = read_rows(CLOSURE_PATH)
    pool = sorted(lab for lab, c in closure.items() if args.axiom in c["axioms"])
    picked = random.Random(SEED).sample(pool, args.n)

    conn = open_store()
    rows = []
    try:
        for lab in picked:
            t0 = time.perf_counter()
            res = conn.execute(WHY_CYPHER, {"t": lab, "a": args.axiom}).fetchall()
            secs = round(time.perf_counter() - t0, 3)
            chain = res[0]["chain"] if res else []
            hops_ok = bool(chain) and all(b in uses.get(a, ()) for a, b in zip(chain, chain[1:]))
            row = {"theorem": lab, "axiom": args.axiom, "seconds": secs,
                   "hops": len(chain) - 1 if chain else "", "depth": closure[lab]["depth"],
                   "hopsVerified": hops_ok, "chain": " ".join(chain)}
            if args.cli:
                row["cliSeconds"], row["cliExit"] = cli_time(lab, args.axiom)
            rows.append(row)
            print(row["theorem"], secs, "s", row["hops"], "hops", "ok" if hops_ok else "BAD")
    finally:
        conn.close()

    with open(VALIDATION_DIR / "chains.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    times = [r["seconds"] for r in rows]
    summary = {"axiom": args.axiom, "queries": len(rows), "found": sum(1 for r in rows if r["hops"] != ""),
               "under5s": sum(t < 5 for t in times), "maxSeconds": max(times),
               "meanSeconds": round(sum(times) / len(times), 3),
               "maxHops": max((r["hops"] for r in rows if r["hops"] != ""), default=0),
               "hopsVerified": all(r["hopsVerified"] for r in rows)}
    if args.cli:
        summary["cliMaxSeconds"] = max(r["cliSeconds"] for r in rows)
    print(summary)
    update_meta(chains=summary)
    report.write()


if __name__ == "__main__":
    main()
