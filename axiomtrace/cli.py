"""Command line: axiomtrace fetch|parse|closure|embed|load|stats|axioms|why|paths|impact|compare|search|
alt|constraint-demo|verify|explore|audit-claims."""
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


def cmd_embed(args):
    """FR-32: embed cleaned theorem descriptions into the .cache vector cache."""
    from . import embed
    records = closure_mod.read_records(PARSED_PATH)
    items = embed.theorem_items(records)
    sha = load_meta().get("setmmSha")
    labels, vecs, info = embed.embed_items(items, sha, threads=args.threads)
    info.update(model=embed.MODEL, modelRevision=embed.model_revision(), vectors=len(labels),
                theoremsWithoutText=sum(1 for r in records if r["cls"] == "Theorem")
                - len(labels), dim=embed.DIM)
    print(json.dumps(info, indent=1))
    update_meta(embed=info)


def load_vectors(records, required=False):
    """INT8 vectors from the embedding cache, or None (vector-less store)."""
    from . import embed
    items = embed.theorem_items(records)
    cached = embed.load_cache(load_meta().get("setmmSha"))
    if cached is None:
        if required:
            sys.exit("no embedding cache; run `axiomtrace embed` first")
        print("warning: no embedding cache (run `axiomtrace embed`); building a vector-less store")
        return None
    missing = [lab for lab, text in items
               if lab not in cached or cached[lab][0] != embed.text_hash(text)]
    if missing:
        sys.exit(f"embedding cache is stale for {len(missing)} theorems (e.g. {missing[:3]}); "
                 "run `axiomtrace embed`")
    labels = [lab for lab, _ in items]
    q = embed.quantize([cached[lab][1] for lab in labels])
    return dict(zip(labels, q))


def cmd_load(args):
    from . import embed, load
    records = closure_mod.read_records(PARSED_PATH)
    closure = closure_mod.read_rows(CLOSURE_PATH)
    sections = json.loads((BUILD_DIR / "sections.json").read_text(encoding="utf-8"))
    vectors = None if args.no_vectors else load_vectors(records)
    expected = load.expected_counts(records, sections)
    model = (f"{embed.MODEL} (fastembed, rev {embed.model_revision()}, INT8 x127)"
             if vectors else "none (no embeddings in this store)")
    props = load.build_props(load_meta(), expected, model=model)
    expected["withEmbedding"] = len(vectors) if vectors else 0
    expected["indexes"] = sorted([load.FULLTEXT_INDEX] + ([load.VECTOR_INDEX] if vectors else []))
    timings = load.build_store(STAGING_PATH, records, closure, sections, props, vectors=vectors)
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


def _console():
    try:
        from rich.console import Console
        return Console(highlight=False)
    except ImportError:          # rich is optional for --json / plain use
        return None


def _print_json(obj):
    print(json.dumps(obj, indent=1, ensure_ascii=False, default=str))


def _table(title, columns, rows):
    """Render rows with rich if available, else plain text."""
    con = _console()
    if con is None:
        print(title)
        for r in rows:
            print("  " + "  ".join(str(x) for x in r))
        return
    from rich.table import Table
    t = Table(title=title, title_justify="left", show_lines=False)
    for c in columns:
        t.add_column(c, overflow="fold")
    for r in rows:
        t.add_row(*[str(x) for x in r])
    con.print(t)


def cmd_stats(args):
    from .query import open_store, stats
    conn = open_store()
    try:
        out = stats(conn)
    finally:
        conn.close()
    if args.json:
        _print_json(out)
        return
    _table("Axiom Trace store (data/axiomtrace)", ["item", "count"],
           [(k, f"{v:,}" if isinstance(v, int) else v) for k, v in out.items()])


def cmd_axioms(args):
    from . import answer
    from .query import open_store
    conn = open_store()
    try:
        out = answer.footprint(conn, args.label, live=not args.stored)
    finally:
        conn.close()
    if "error" in out:
        sys.exit(out["error"])
    if args.json:
        _print_json(out)
        return
    print(f"{args.label}: {out['axiom_count']} axioms, {out['definition_count']} definitions, "
          f"uses choice: {out['answer']}  {out['theorem']['url']}")
    g = out.get("in_graph")
    if g:
        ms = g["seconds"] * 1000
        if g["matches_stored"]:
            print(f"in-graph: {g['axiom_count']} axioms ({ms:.0f} ms) = stored: {g['stored_count']} (match)")
        else:
            print(f"in-graph: {g['axiom_count']} axioms ({ms:.0f} ms) != stored: {g['stored_count']} "
                  f"(MISMATCH; only in graph: {' '.join(g['only_in_graph']) or '-'}; "
                  f"only stored: {' '.join(g['only_stored']) or '-'})")
    print(f"oracle: {out['evidence']['oracle_match']} ({out['evidence']['oracle']})")
    _table(f"ax-* used by {args.label}", ["axiom", "url"], [(ax, URL.format(ax)) for ax in out["axioms"]])
    if out["chain"]:
        _table(f"one chain to {out['choice_axioms'][0]}", ["hop", "label", "url"],
               [(i, h["label"], h["url"]) for i, h in enumerate(out["chain"])])


def cmd_why(args):
    from . import answer
    from .query import open_store
    import time
    conn = open_store()
    try:
        t0 = time.perf_counter()
        out = answer.why(conn, args.label, args.axiom, args.k)
        secs = time.perf_counter() - t0
        if args.mermaid and out.get("chains"):
            from .mermaid import chain_edges
            chart = _mermaid(conn, chain_edges([[h["label"] for h in c["chain"]] for c in out["chains"]]),
                             args.label, args.axiom, args.describe)
    finally:
        conn.close()
    if "error" in out:
        sys.exit(out["error"])
    out["seconds"] = round(secs, 3)
    if args.mermaid:
        if not out["chains"]:
            sys.exit(f"{args.label} does not use {args.axiom}")
        print(chart, end="")
        return
    if args.json:
        _print_json(out)
        return
    if not out["chains"]:
        print(f"{args.label} does not use {args.axiom} ({secs:.2f} s)")
        return
    for c in out["chains"]:
        _table(f"{args.label} -> {args.axiom}: {c['hops']} hops ({secs:.2f} s; every hop re-checked as a "
               f"USES edge: {out['evidence']['chain_each_hop_in_proof']})",
               ["hop", "label", "url"], [(i, h["label"], h["url"]) for i, h in enumerate(c["chain"])])


def _mermaid(conn, edges, start, target, describe):
    from . import mermaid
    from .query import texts
    descs = texts(conn, {x for e in edges for x in e}) if describe else None
    return mermaid.flowchart(edges, descriptions=descs, start=start, target=target)


def cmd_paths(args):
    from . import mermaid
    from .query import PATHS_EDGES_CYPHER, open_store, paths_subgraph, why as shortest
    conn = open_store()
    try:
        edges, secs = paths_subgraph(conn, args.label, args.axiom)
        chain, _ = shortest(conn, args.label, args.axiom)
        kept, pruned = mermaid.prune(edges, args.label, args.axiom, args.max_edges)
        chart = _mermaid(conn, kept, args.label, args.axiom, args.describe) if args.mermaid else None
    finally:
        conn.close()
    if not edges:
        sys.exit(f"{args.label} does not use {args.axiom} ({secs:.2f} s)")
    nodes = sorted({x for e in edges for x in e})
    out = {"question": f"Where does {args.label} get {args.axiom}?",
           "source": args.label, "target": args.axiom,
           "nodes_on_paths": len(nodes), "edges_on_paths": len(edges),
           "edges_shown": len(kept), "pruned": pruned, "shortest_chain": chain,
           "edges": [list(e) for e in kept], "seconds": round(secs, 3),
           "method": "reverse USES reachability anchored at the target and the USES edges among "
                     "those nodes, computed in Relate; nodes the source reaches kept on the client",
           "cypher": PATHS_EDGES_CYPHER}
    if args.mermaid:
        print(chart, end="")
        return
    if args.json:
        _print_json(out)
        return
    print(f"{args.label} -> {args.axiom}: {len(nodes)} nodes and {len(edges)} USES edges lie on "
          f"paths ({secs:.2f} s)" + (f"; showing {len(kept)} (shortest path + first-hop "
                                     f"alternatives)" if pruned else ""))
    print("shortest: " + " -> ".join(chain or []))
    _table("edges (a's proof uses b)", ["a", "b"], kept)


def cmd_impact(args):
    from . import answer
    from .query import open_store
    conn = open_store()
    try:
        out = answer.impact(conn, args.label, args.limit, args.sections)
    finally:
        conn.close()
    if "error" in out:
        sys.exit(out["error"])
    if args.json:
        _print_json(out)
        return
    x, n, ev = out["target"], out["dependents_count"], out["evidence"]
    print(f"{x['label']} ({x['kind']}): {n:,} theorems depend on it, computed in the graph "
          f"({out['seconds'] * 1000:.0f} ms); {out['direct_dependents']:,} use it directly; "
          f"main body {out['main_body_dependents']:,}, mathboxes {out['mathbox_dependents']:,}  {x['url']}")
    if "stored_closure_count" in ev:
        print(f"stored closure: {ev['stored_closure_count']:,} theorems have {x['label']} in t.axioms "
              f"({'match' if ev['matches_stored_closure'] else 'MISMATCH'})")
    _say(f"meaning: {out['semantics']}")
    if out["most_used_dependents"]:
        _table(f"most-used dependents (ranked by direct uses), top {len(out['most_used_dependents'])}",
               ["label", "used by", "section", "url"],
               [(d["label"], f"{d['used_by']:,}", (d["section"] or "")[:50], d["url"])
                for d in out["most_used_dependents"]])
    if out["sections"]:
        _table(f"dependents by section, top {len(out['sections'])}", ["section", "mathbox", "theorems"],
               [(s["section"] or "-", "yes" if s["mathbox"] else "no", f"{s['theorems']:,}")
                for s in out["sections"]])
    print(f"total {out['total_seconds']:.2f} s")


def cmd_compare(args):
    from . import answer
    from .query import open_store
    conn = open_store()
    try:
        out = answer.compare(conn, args.a, args.b)
    finally:
        conn.close()
    if "error" in out:
        sys.exit(out["error"])
    if args.json:
        _print_json(out)
        return
    _table(f"axiom footprints: {args.a} vs {args.b}", ["set", "axioms"],
           [(f"only {args.a}", " ".join(out["only_a"]) or "-"),
            (f"only {args.b}", " ".join(out["only_b"]) or "-"),
            ("both", f"{len(out['both'])} axioms")])
    for key, hops in out["chains"].items():
        print(f"  {key}: " + " -> ".join(h["label"] for h in hops))


def _search_rows(rows):
    return [(r["rank"], r["label"], f"{r['score']:.4f}", "yes" if r["usesChoice"] else "no",
             (r["text"] or "")[:90], r["url"]) for r in rows]


def cmd_search(args):
    from . import search as S
    conn = S.open_search()
    try:
        flt = S.Filters(without=args.without, section=args.section, no_mathbox=args.no_mathbox)
        mode = args.mode
        if mode in ("vector", "hybrid") and not S.has_vectors(conn):
            print("note: store has no vector index; falling back to full-text", file=sys.stderr)
            mode = "fulltext"
        rows, secs = S.search(conn, args.query, mode, args.k, flt, args.hybrid)
    finally:
        conn.close()
    if args.json:
        _print_json({"query": args.query, "mode": mode,
                     "hybrid": (args.hybrid or S.HYBRID_DEFAULT) if mode == "hybrid" else None,
                     "filters": vars(flt), "seconds": round(secs, 3), "results": rows})
        return
    note = " incl. query embedding" if mode != "fulltext" else ""
    _table(f'{mode} search "{args.query}" ({secs:.2f} s{note})',
           ["#", "label", "score", "choice", "description", "url"], _search_rows(rows))


def cmd_alt(args):
    from . import answer, search as S
    conn = S.open_search()
    try:
        out = answer.alternatives(conn, args.label, args.without, args.k)
    finally:
        conn.close()
    if "error" in out:
        sys.exit(out["error"])
    if args.json:
        _print_json(out)
        return
    t = out["theorem"]
    print(f"{args.label} uses {args.without}: {t['uses_axiom']}  {t['url']}")
    _table(f"similar to {args.label}, without {args.without} ({out['evidence']['filter']})",
           ["label", "score", "choice", "description", "url"],
           [(r["label"], f"{r['score']:.4f}", "yes" if r["uses_choice"] else "no",
             (r["text"] or "")[:90], r["url"]) for r in out["results"]])


def _say(text):
    """print() that survives a console without UTF-8 (falls back to ASCII)."""
    try:
        print(text)
    except UnicodeEncodeError:
        print(text.replace("·", "|").encode("ascii", "replace").decode("ascii"))


def cmd_constraint_demo(args):
    """FR-36 on screen: search only vs search + graph filter, live from the store."""
    from . import constraint as C, search as S
    questions = C.read_questions()
    if args.question:
        questions = [q for q in questions if q["id"] == args.question]
        if not questions:
            sys.exit(f"no constraint question {args.question!r} in {C.QUESTIONS_PATH.name}")
    conn = S.open_search()
    try:
        mode = args.mode
        if mode in ("vector", "hybrid") and not S.has_vectors(conn):
            print("note: store has no vector index; falling back to full-text", file=sys.stderr)
            mode = "fulltext"
        res = C.run(conn, questions, mode, args.k, args.without)
    finally:
        conn.close()
    if args.json:
        res["summary"] = C.summary_line(res)
        _print_json(res)
        return
    mark = lambda h: f"{h['label']}*" if h["violates"] else h["label"]   # noqa: E731
    col = "uses choice" if args.without.lower() == "choice" else f"uses {args.without}"
    if args.question:
        q = res["questions"][0]
        print(f'{q["id"]}: "{q["question"]}"  ({mode} search, top {args.k}; YES = {col})')
        a, b = q["search_only"], q["search_filtered"]
        rows = []
        for i in range(max(len(a), len(b))):
            ha = a[i] if i < len(a) else None
            hb = b[i] if i < len(b) else None
            rows.append((i + 1, ha["label"] if ha else "", ("YES" if ha["violates"] else "no") if ha else "",
                         hb["label"] if hb else "", ("YES" if hb["violates"] else "no") if hb else ""))
        _table(f"search only vs search + graph filter ({res['filter']})",
               ["#", "search only", col, "search + graph filter", col], rows)
    else:
        rows = [(q["id"], q["question"][:46], f"{q['violations_only']}/{len(q['search_only'])}",
                 ", ".join(mark(h) for h in q["search_only"][:3]),
                 f"{q['violations_filtered']}/{len(q['search_filtered'])}",
                 ", ".join(mark(h) for h in q["search_filtered"][:3])) for q in res["questions"]]
        _table(f"FR-36: {len(rows)} \"without choice\" questions, {mode} search, top {args.k} "
               f"(* = {col}; filter {res['filter']})",
               ["id", "question", "only: choice", "search only (top 3)", "filtered: choice",
                "search + graph filter (top 3)"], rows)
    _say(f"{C.summary_line(res)}   ({mode}, live from data/axiomtrace, {res['seconds']} s)")


def cmd_verify_in_graph(args):
    """Recompute every theorem's axiom set inside Relate (one Cypher statement) and
    compare it pair by pair with the stored t.axioms. Read-only; ~50 s."""
    from .query import VERIFY_IN_GRAPH_CYPHER, open_store, verify_in_graph
    print("running one Cypher statement over all axioms (reverse USES reachability from each "
          "Axiom, compared with the stored t.axioms); takes about a minute ...", flush=True)
    conn = open_store()
    try:
        r = verify_in_graph(conn)
    finally:
        conn.close()
    ok = r["identical"] == r["axioms"] and r["pairs_in_graph"] == r["pairs_stored"] == r["pairs_agree"]
    r.update(allIdentical=ok, cypher=VERIFY_IN_GRAPH_CYPHER)
    if args.json:
        _print_json(r)
    else:
        print(f"{r['identical']}/{r['axioms']} axioms identical; theorem-axiom pairs: "
              f"in graph {r['pairs_in_graph']:,}, stored {r['pairs_stored']:,}, "
              f"in both {r['pairs_agree']:,}; {r['seconds']} s"
              + ("" if ok else f"; MISMATCHED axioms: {' '.join(r['mismatched'])}"))
    if not args.no_record:
        import datetime
        import platform
        rec = {k: r[k] for k in ("axioms", "identical", "pairs_in_graph", "pairs_stored",
                                 "pairs_agree", "mismatched", "seconds", "allIdentical")}
        rec.update(measuredAt=datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                   platform=platform.platform(), via="relate-db (Python, embedded, read-only)")
        update_meta(inGraphVerify=rec)
        report.write()
    if not ok:
        sys.exit(1)


def cmd_verify_store(args):
    """Fresh-clone check: the committed store against the committed oracle file
    (validation/oracle/metamath_trace_back_raw.txt.gz). Needs no build/ and no set.mm;
    opens the store read-only and writes nothing."""
    import time
    from . import verify
    from .query import open_store
    try:
        oracle_rel = verify.ORACLE_GZ.relative_to(VALIDATION_DIR.parent).as_posix()
    except ValueError:                       # a file outside the repository (tests)
        oracle_rel = str(verify.ORACLE_GZ)
    t0 = time.perf_counter()
    try:
        text = verify.read_oracle_gz()
    except FileNotFoundError:
        sys.exit(f"oracle file {oracle_rel} not found")
    oracle = verify.parse_oracle(text)
    del text
    t1 = time.perf_counter()
    conn = open_store()
    try:
        stored = verify.read_store_axioms(conn)
    finally:
        conn.close()
    t2 = time.perf_counter()
    r = verify.compare_store(stored, oracle)
    prov = verify.oracle_provenance()
    r.update(store="data/axiomtrace (read-only)", oracleFile=oracle_rel,
             oracle=prov["oracle"], oracleVersion=prov["oracleVersion"],
             definitions="compared by count only: the store keeps t.defCount, not the df-* "
                         "labels; the df-* set comparison needs build/ (axiomtrace verify --all)",
             seconds={"oracleParse": round(t1 - t0, 1), "storeRead": round(t2 - t1, 1),
                      "total": round(time.perf_counter() - t0, 1)})
    if args.json:
        _print_json(r)
    else:
        s = r["seconds"]
        print(f"store-only check: {r['store']} vs {oracle_rel} ({r['oracle']}, {r['oracleVersion']})")
        print(f"ax-* sets: {r['axMatch']:,}/{r['theorems']:,} theorems identical; "
              f"{r['axMismatchCount']} mismatches, {r['missingInOracleCount']} missing in the oracle"
              + (f" (e.g. {' '.join(r['missingInOracle'][:5])})" if r["missingInOracle"] else "")
              + f"; {len(r['oracleOnly'])} oracle blocks not theorems in the store "
                f"(non-|- $p syntax statements)")
        for m in r["mismatches"][:10]:
            print(f"  MISMATCH {m['label']}: only stored {' '.join(m['axOnlyStore']) or '-'}; "
                  f"only oracle {' '.join(m['axOnlyOracle']) or '-'}")
        print(f"df-*: count only (the store keeps t.defCount, not the df-* labels): equal for "
              f"{r['dfCountMatch']:,}/{r['checked']:,}; the df-* set comparison needs build/ "
              f"(axiomtrace verify --all)")
        for m in r["dfCountMismatches"][:10]:
            print(f"  DF COUNT MISMATCH {m['label']}: stored {m['storeDefCount']}, "
                  f"oracle {m['oracleDfCount']}")
        print(f"{'ALL MATCH' if r['allMatch'] else 'MISMATCH'}; {s['total']} s "
              f"(oracle parse {s['oracleParse']} s, store read {s['storeRead']} s); nothing written")
    if not r["allMatch"]:
        sys.exit(1)


def cmd_explore(args):
    """Pre-render the curated subgraphs into one self-contained HTML page."""
    import time
    from pathlib import Path
    from . import REPO_ROOT, explore
    from .query import open_store
    out = Path(args.html) if args.html else REPO_ROOT / "docs" / "explorer" / "index.html"
    t0 = time.perf_counter()
    conn = open_store()
    try:
        page, summary = explore.generate(conn, repo_root=REPO_ROOT,
                                         log=lambda m: print(m, file=sys.stderr))
    finally:
        conn.close()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8", newline="\n")
    summary.update(html=str(out), seconds=round(time.perf_counter() - t0, 1))
    if args.json:
        _print_json(summary)
        return
    for v in summary["views"]:
        nums = "; ".join(f"{k} {_num_text(x)}" for k, x in list(v["numbers"].items())[:4])
        _say(f"  {v['id']:<16} {v['nodes']:>4} nodes {v['edges']:>4} edges  {nums}")
    print(f"wrote {out} ({summary['bytes']:,} bytes, {len(summary['views'])} views, "
          f"{summary['seconds']} s); open it in a browser, no server needed")


def cmd_audit_claims(args):
    """Check the axiom claims in set.mm's own comments (t.text) against the graph."""
    from pathlib import Path
    from . import claims
    from .query import open_store
    conn = open_store()
    try:
        r = claims.audit(conn, live_sample=args.sample)
    finally:
        conn.close()
    if args.out:
        Path(args.out).write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n",
                                  encoding="utf-8", newline="\n")
    if not args.all_claims:
        r = {k: v for k, v in r.items() if k != "claims"}
    if args.json:
        _print_json(r)
        return
    c, lv = r["counts"], r["liveCheck"]
    print(f"{c['theorems']:,} theorem descriptions; {c['sentencesMentioningAxioms']:,} sentences name "
          f"an axiom; {c['claimSentences']:,} sentences carry an axiom claim")
    print(f"claims extracted (one per axiom): {c['claims']:,}")
    print(f"  audited: {c['audited']:,} = consistent with the graph {c['consistent']:,} + "
          f"inconsistent {c['inconsistent']:,}")
    print(f"  not audited: ambiguous subject {c['ambiguous']:,}, hedged/hypothetical wording "
          f"{c['hypothetical']:,}, documentation entries {c['doc']:,}, subject or axiom not in "
          f"the store {c['excluded']:,}; df-only lists skipped: {c['dfOnlyLists']:,}")
    print(f"live re-check in the graph (quantified path pattern): {lv['agree']}/{lv['subjects']} "
          f"subjects identical to the stored closure ({lv['inconsistentSubjects']} with an "
          f"inconsistency + {lv['sampledConsistentSubjects']} sampled; {lv['seconds']} s)"
          + (f"; DIFFERENT: {' '.join(lv['disagree'])}" if lv["disagree"] else ""))
    rows = r["inconsistent"][:args.limit] if args.limit else r["inconsistent"]
    _table(f"inconsistencies ({len(r['inconsistent'])}; claim vs. stored closure; chain = SHORTEST 1 "
           f"USES path that brings the axiom in)",
           ["theorem", "subject", "claim", "graph", "chain", "on every path", "sentence"],
           [(x["theorem"], x["subject"],
             f"{'requires' if x['polarity'] == 'requires' else 'does not require'} {x['axiom']}",
             x["fact"], " > ".join(x["chain"]) if x["chain"] else "-",
             " ".join(x["onEveryPath"]) if x["onEveryPath"] else "-",
             x["sentence"][:160] + ("..." if len(x["sentence"]) > 160 else "")) for x in rows])
    print(f"{r['seconds']['total']} s; read-only" + (f"; wrote {args.out}" if args.out else
                                                   "; nothing written"))


def _num_text(v):
    return f"{v:,}" if isinstance(v, int) and not isinstance(v, bool) else str(v)


def cmd_verify(args):
    from . import verify
    from .query import open_store
    if args.store:
        return cmd_verify_store(args)
    if args.in_graph:
        return cmd_verify_in_graph(args)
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
    p = sub.add_parser("embed", help="embed theorem descriptions (fastembed, cached in .cache/)")
    p.add_argument("--threads", type=int, default=None)
    p.set_defaults(fn=cmd_embed)
    p = sub.add_parser("load", help="build the Relate store (uses the embedding cache if present)")
    p.add_argument("--no-vectors", action="store_true", help="build without embeddings")
    p.set_defaults(fn=cmd_load)
    p = sub.add_parser("stats", help="node/edge counts of the store")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_stats)
    p = sub.add_parser("axioms", help="axioms a theorem depends on: computed live in the graph "
                                      "and compared with the stored set")
    p.add_argument("label")
    p.add_argument("--stored", action="store_true",
                   help="only read the stored (materialized) set; skip the live graph query")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_axioms)
    p = sub.add_parser("why", help="shortest USES chain(s) from a theorem to an axiom")
    p.add_argument("label")
    p.add_argument("axiom")
    p.add_argument("--k", type=int, default=1, help="number of shortest chains (max 5)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--mermaid", action="store_true", help="print the chain(s) as a Mermaid flowchart")
    p.add_argument("--describe", action="store_true",
                   help="with --mermaid: add the first words of each description")
    p.set_defaults(fn=cmd_why)
    p = sub.add_parser("paths", help="every USES path from a theorem to an axiom: the subgraph "
                                     "of nodes on such paths (where does X get axiom Y?)")
    p.add_argument("label")
    p.add_argument("axiom")
    p.add_argument("--max-edges", type=int, default=30,
                   help="larger subgraphs are pruned to a shortest path plus first-hop alternatives")
    p.add_argument("--mermaid", action="store_true", help="print a Mermaid flowchart")
    p.add_argument("--describe", action="store_true",
                   help="with --mermaid: add the first words of each description")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_paths)
    p = sub.add_parser("impact", help="theorems whose proofs depend on an axiom, definition or "
                                      "theorem, directly or transitively (they would need a new "
                                      "proof if it were removed)")
    p.add_argument("label")
    p.add_argument("--limit", type=int, default=10,
                   help="most-used dependents to list (0-50, default 10)")
    p.add_argument("--sections", type=int, default=8, help="sections to list (0-50, default 8)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_impact)
    p = sub.add_parser("compare", help="compare the axiom footprints of two theorems")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_compare)
    p = sub.add_parser("search", help="find theorems by natural language")
    p.add_argument("query")
    p.add_argument("--mode", choices=("fulltext", "vector", "hybrid"), default="vector",
                   help="default: vector (best recall@10 in eval/results.md)")
    p.add_argument("--hybrid", choices=("native", "client"), default=None,
                   help="hybrid fusion: native COMBINE (preview) or client-side RRF")
    p.add_argument("--k", type=int, default=10)
    p.add_argument("--without", help="exclude theorems using this axiom label, or 'choice'")
    p.add_argument("--section", help="only theorems whose section path contains this text")
    p.add_argument("--no-mathbox", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("alt", help="similar theorems that do not use an axiom")
    p.add_argument("label")
    p.add_argument("--without", default="choice",
                   help="axiom label or 'choice' (= none of ax-ac/ac2/cc/dc; default)")
    p.add_argument("--k", type=int, default=5)
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_alt)
    p = sub.add_parser("constraint-demo",
                       help="FR-36: 'without choice' questions, search only vs + graph filter")
    p.add_argument("--mode", choices=("fulltext", "vector", "hybrid"), default="vector")
    p.add_argument("--question", help="one question id (c01..c10): top k side by side")
    p.add_argument("--k", type=int, default=10)
    p.add_argument("--without", default="choice", help="'choice' (default) or an axiom label")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_constraint_demo)
    p = sub.add_parser("verify", help="compare with metamath-exe trace_back output")
    p.add_argument("--sample", type=int, default=200)
    p.add_argument("--stratified", action="store_true", help="500 stratified sample (spec 12)")
    p.add_argument("--all", action="store_true", help="every $p label in the oracle file")
    p.add_argument("--no-checks", action="store_true", help="do not write (:Check) nodes")
    p.add_argument("--skip-graph", action="store_true", help="skip FR-21 in-graph cross-check")
    p.add_argument("--in-graph", action="store_true",
                   help="recompute ALL axiom sets in Relate (one Cypher statement, ~1 min) and "
                        "compare with the stored sets; needs only the store")
    p.add_argument("--store", action="store_true",
                   help="fresh-clone check: compare the stored ax-* set of EVERY theorem with "
                        "the committed oracle file (.gz); needs only the store, writes nothing")
    p.add_argument("--no-record", action="store_true",
                   help="with --in-graph: do not write the result to data/meta.json")
    p.add_argument("--json", action="store_true", help="with --in-graph or --store: JSON output")
    p.set_defaults(fn=cmd_verify)
    p = sub.add_parser("explore", help="write a self-contained HTML graph explorer (inline SVG, "
                                       "no server) with subgraphs computed by Cypher in the store")
    p.add_argument("--html", help="output file (default: docs/explorer/index.html)")
    p.add_argument("--json", action="store_true", help="print a JSON summary of the views")
    p.set_defaults(fn=cmd_explore)
    p = sub.add_parser("audit-claims", help="check the axiom claims in set.mm's own comments "
                                            "('avoid ax-13', 'does not depend on AC', ...) "
                                            "against the graph; read-only")
    p.add_argument("--limit", type=int, default=0,
                   help="print at most N inconsistency rows (default: all)")
    p.add_argument("--sample", type=int, default=25,
                   help="consistent subjects re-checked live in the graph (default 25)")
    p.add_argument("--out", help="also write the full result (every claim) as JSON to this file")
    p.add_argument("--all-claims", action="store_true",
                   help="with --json: include every extracted claim, not only the inconsistencies")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_audit_claims)
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
