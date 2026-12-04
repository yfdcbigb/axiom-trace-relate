"""Command line: axiomtrace fetch|parse|closure|load|stats|axioms|why|verify."""
import argparse
import json
import sys

from . import (BUILD_DIR, CLOSURE_PATH, PARSED_PATH, SETMM_PATH, STAGING_PATH, STORE_PATH,
               VALIDATION_DIR)
from . import closure as closure_mod
from . import report
from .meta import load_meta, update_meta

URL = "https://us.metamath.org/mpeuni/{}.html"


def cmd_fetch(args):
    from .fetch import fetch
    fetch(force=args.force)


def cmd_parse(args):
    from .parse import run
    summary, parser = run(SETMM_PATH, BUILD_DIR, VALIDATION_DIR / "reference_counts.json")
    print(json.dumps(summary, indent=1))
    update_meta(parse=summary)
    report.write()
    diff = summary.get("referenceDiff", {})
    problems = []
    if diff.get("dollarA") or diff.get("dollarP"):
        problems.append(f"$a/$p counts differ from metamath-exe: {diff}")
    if summary["decodeErrors"] or summary["unresolvedRefs"]:
        problems.append(f"{summary['decodeErrors']} decode errors, "
                        f"{summary['unresolvedRefs']} unresolved refs (see build/parse_errors.txt)")
    if problems:
        sys.exit("PARSE CHECK FAILED: " + "; ".join(problems))
    print("parse check passed: $a/$p equal metamath-exe, 0 decode errors, 0 unresolved references")


def cmd_closure(args):
    records = closure_mod.read_records(PARSED_PATH)
    rows, info = closure_mod.compute(records)
    closure_mod.write_rows(rows, CLOSURE_PATH)
    print(json.dumps({k: v for k, v in info.items() if k != "axiomLabels"}, indent=1))
    print("ax-* labels:", " ".join(info["axiomLabels"]))
    update_meta(closure=info)
    report.write()


def cmd_load(args):
    from . import load
    records = closure_mod.read_records(PARSED_PATH)
    closure = closure_mod.read_rows(CLOSURE_PATH)
    sections = json.loads((BUILD_DIR / "sections.json").read_text(encoding="utf-8"))
    expected = load.expected_counts(records, sections)
    props = load.build_props(load_meta(), expected)
    timings = load.build_store(STAGING_PATH, records, closure, sections, props)
    timings["compact"] = load.compact(STAGING_PATH)
    got, open_s, first_s = load.store_counts(STAGING_PATH)
    equal = all(got.get(k) == v for k, v in expected.items())
    print("expected:", expected)
    print("store:   ", got)
    if not equal:
        sys.exit("LOAD CHECK FAILED: store counts differ from parser counts; staging kept at "
                 f"{STAGING_PATH}")
    load.publish(STAGING_PATH, STORE_PATH)
    got2, open2, first2 = load.store_counts(STORE_PATH)
    size, largest = load.dir_size(STORE_PATH)
    equal2 = all(got2.get(k) == v for k, v in expected.items())
    info = {"expected": expected, "store": got2, "countsEqual": equal2, "timings": timings,
            "openSeconds": open2, "firstQuerySeconds": first2, "sizeBytes": size,
            "largestFile": list(largest), "storePath": "data/axiomtrace"}
    update_meta(load=info)
    report.write()
    print(f"published {STORE_PATH}: {size:,} bytes, largest {largest}, load {timings['total']} s, "
          f"read-only open {open2} s")


def record_store_size(compacted=False):
    """Compact the published store after a write and refresh its size in meta.json."""
    from . import load
    secs = load.compact(STORE_PATH) if compacted else None
    size, largest = load.dir_size(STORE_PATH)
    info = load_meta().get("load", {})
    info.update(sizeBytes=size, largestFile=list(largest), lastCompactSeconds=secs)
    update_meta(load=info)
    print(f"store size {size:,} bytes, largest file {largest}")


def cmd_stats(args):
    from .query import open_store, stats
    conn = open_store()
    try:
        print(json.dumps(stats(conn), indent=1))
    finally:
        conn.close()


def cmd_axioms(args):
    from .query import axioms, open_store
    conn = open_store()
    try:
        row = axioms(conn, args.label)
    finally:
        conn.close()
    if row is None:
        sys.exit(f"no theorem {args.label}")
    if args.json:
        print(json.dumps(row, indent=1))
        return
    print(f"{args.label}: {row['n']} axioms, {row['defs']} definitions, depth {row['depth']}, "
          f"uses choice: {row['choice']}\n  {row['url']}")
    for ax in row["axioms"]:
        print(f"  {ax:<14} {URL.format(ax)}")


def cmd_why(args):
    from .query import open_store, why
    conn = open_store()
    try:
        chain, secs = why(conn, args.label, args.axiom)
    finally:
        conn.close()
    if not chain:
        print(f"{args.label} does not use {args.axiom} ({secs:.2f} s)")
        return
    print(f"{args.label} -> {args.axiom}: {len(chain) - 1} hops ({secs:.2f} s)")
    for lab in chain:
        print(f"  {lab:<20} {URL.format(lab)}")


def cmd_verify(args):
    from . import verify
    from .query import open_store
    records = closure_mod.read_records(PARSED_PATH)
    closure = closure_mod.read_rows(CLOSURE_PATH)
    theorems = [r for r in records if r["cls"] == "Theorem"]
    prov = verify.oracle_provenance()
    if args.all:
        labels, mode = None, "all $p labels in the oracle file"
    elif args.stratified:
        labels, mode = verify.sample_stratified(theorems, closure), "stratified 500"
    else:
        labels, mode = verify.sample_random(theorems, args.sample), f"random {args.sample}"

    text = verify.read_oracle_text()
    if text is None:
        verify.SAMPLE_LABELS.parent.mkdir(parents=True, exist_ok=True)
        if labels:
            verify.SAMPLE_LABELS.write_text("\n".join(labels) + "\n", encoding="utf-8")
        msg = (f"Oracle file {verify.ORACLE_RAW.relative_to(VALIDATION_DIR.parent).as_posix()} "
               f"(or .gz) not present yet; wrote the {mode} sample to "
               "validation/oracle/sample_labels.txt. Comparison not run.")
        print(msg)
        update_meta(verifyPending=msg)
    else:
        oracle = verify.parse_oracle(text)
        extra = {}
        if labels is None:
            labels = [lab for lab in oracle if lab in closure]
            # oracle labels without a closure row are the non-|- (syntax) $p statements
            extra["oracleBlocks"] = len(oracle)
            extra["oracleSkippedNonTheorem"] = sorted(lab for lab in oracle if lab not in closure)
        rows = verify.compare(labels, closure, oracle)
        summary = verify.summarize(rows)
        bad = [r for r in rows if r["status"] != "ok"]
        key = "verifyAll" if args.all else "verifyStratified" if args.stratified else "verify"
        if args.all:
            verify.write_sample_csv(bad, VALIDATION_DIR / "all_mismatches.csv")
        elif args.stratified:
            verify.write_sample_csv(rows, VALIDATION_DIR / "sample_stratified.csv")
        else:
            verify.write_sample_csv(rows, VALIDATION_DIR / "sample.csv")
        smoke = verify.compare(["2p2e4"], closure, oracle)[0]
        summary.update(prov, **extra, mode=mode, seed=verify.SEED,
                       smoke2p2e4=smoke.get("status", "missing") + f" ({smoke.get('oursAx')} ax)",
                       mismatches=[r for r in rows if r["status"] == "mismatch"][:50])
        print(json.dumps({k: v for k, v in summary.items() if k != "mismatches"}, indent=1))
        update_meta(**{key: summary}, drop=("verifyPending",))
        if not args.no_checks and key == "verify":
            conn = open_store(read_only=False)
            try:
                n = verify.write_checks(conn, rows, prov["oracle"], prov["oracleVersion"])
            finally:
                conn.close()
            print(f"wrote {n} (:Check) nodes")
            record_store_size(compacted=True)

    if not args.skip_graph:
        axiom_labels = load_meta()["closure"]["axiomLabels"]
        conn = open_store()
        try:
            gsum, gres = verify.graph_crosscheck(conn, theorems, closure, axiom_labels)
        finally:
            conn.close()
        with open(VALIDATION_DIR / "graph_check.csv", "w", encoding="utf-8") as f:
            f.write("theorem,axiom,expected,graph,agree,hops,seconds\n")
            for r in gres:
                f.write(f"{r['theorem']},{r['axiom']},{r['expected']},{r['graph']},{r['agree']},"
                        f"{r['hops'] if r['hops'] is not None else ''},{r['seconds']}\n")
        print("FR-21 graph cross-check:", gsum)
        update_meta(graphCheck=gsum)
    report.write()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="axiomtrace", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("fetch", help="download pinned set.mm to .cache/ and verify it")
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_fetch)
    sub.add_parser("parse", help="parse set.mm, check counts").set_defaults(fn=cmd_parse)
    sub.add_parser("closure", help="compute axiom/definition closure").set_defaults(fn=cmd_closure)
    sub.add_parser("load", help="build the Relate store").set_defaults(fn=cmd_load)
    sub.add_parser("stats", help="node/edge counts of the store").set_defaults(fn=cmd_stats)
    p = sub.add_parser("axioms", help="axioms a theorem depends on")
    p.add_argument("label")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_axioms)
    p = sub.add_parser("why", help="shortest USES chain from a theorem to an axiom")
    p.add_argument("label")
    p.add_argument("axiom")
    p.set_defaults(fn=cmd_why)
    p = sub.add_parser("verify", help="compare with metamath-exe trace_back output")
    p.add_argument("--sample", type=int, default=200)
    p.add_argument("--stratified", action="store_true", help="500 stratified sample (spec 12)")
    p.add_argument("--all", action="store_true", help="every $p label in the oracle file")
    p.add_argument("--no-checks", action="store_true", help="do not write (:Check) nodes")
    p.add_argument("--skip-graph", action="store_true", help="skip FR-21 in-graph cross-check")
    p.set_defaults(fn=cmd_verify)
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
