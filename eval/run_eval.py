"""FR-35 / FR-36 / spec 9.4: search evaluation -> eval/results.md (+ results.json).

Metric: recall@k = share of questions with at least one expected label in the
top k (each question lists 1-4 acceptable labels, see questions.jsonl).

Columns (30 questions): fulltext, vector, hybrid (native COMBINE), hybrid
(client RRF), hybrid + graph filter (--no-mathbox; all expected labels are in
the main body of set.mm, so this filter is favourable by construction and is
reported as such).

FR-36 (10 constraint questions, "without the axiom of choice"): number of
top-10 results that use a choice axiom, search only vs search + graph filter
(usesChoice = false), per mode.

Options:
  --float32   also build a FLOAT32 copy of the store in %TEMP% and measure
              vector recall there (spec 5.3 decision), plus exact (numpy) recall
              for FLOAT32 and INT8 vectors to see what the index approximates.
  --experiments  numpy-only experiments: bge query instruction on/off and the
              spec 9.2 "[Section: ...]" prefix for the embedded text.
"""
import argparse
import json
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from axiomtrace import embed, search as S  # noqa: E402
from axiomtrace.meta import load_meta, update_meta  # noqa: E402

EVAL = ROOT / "eval"
KS = (1, 5, 10)


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def first_hit(labels, expected):
    for i, lab in enumerate(labels, start=1):
        if lab in expected:
            return i
    return None


def recall(ranks, k):
    return sum(1 for r in ranks if r is not None and r <= k) / len(ranks)


def pct(x):
    return f"{100 * x:.0f}%"


def run_mode(conn, questions, mode, qvecs, hybrid=None, filters=None):
    out = []
    for q in questions:
        rows, secs = S.search(conn, q["question"], mode, 10, filters, hybrid, qvec=qvecs[q["id"]])
        labels = [r["label"] for r in rows]
        out.append({"id": q["id"], "labels": labels, "rows": rows, "secs": secs,
                    "rank": first_hit(labels, q["expected"]) if q.get("expected") else None})
    return out


def summarize(res):
    ranks = [r["rank"] for r in res]
    secs = [r["secs"] for r in res]
    return {**{f"r@{k}": recall(ranks, k) for k in KS},
            "meanSeconds": round(statistics.mean(secs), 3), "maxSeconds": round(max(secs), 3)}


def determinism(conn, questions, qvecs, how):
    """Same query twice on a fresh run: number of questions whose order differs."""
    diff = 0
    for q in questions:
        a = [r["label"] for r in S.search(conn, q["question"], "hybrid", 10, None, how,
                                          qvec=qvecs[q["id"]])[0]]
        b = [r["label"] for r in S.search(conn, q["question"], "hybrid", 10, None, how,
                                          qvec=qvecs[q["id"]])[0]]
        diff += a != b
    return diff


def exact_ranks(questions, qmat, labels, mat):
    """Exact cosine top-10 with numpy; mat rows are unit vectors."""
    sims = qmat @ mat.T
    out = []
    for i, q in enumerate(questions):
        top = np.argsort(-sims[i], kind="stable")[:10]
        out.append(first_hit([labels[j] for j in top], q["expected"]))
    return out


def float32_store(cache_labels, cache_vecs):
    """Clone the store to %TEMP%, add FLOAT32 vectors + index. Returns (path, info)."""
    import relate
    from axiomtrace.load import dir_size, relate_exe
    from axiomtrace import STORE_PATH
    tmp = Path(tempfile.gettempdir()) / "axiomtrace-f32"
    if tmp.exists():
        shutil.rmtree(tmp)
    subprocess.run([relate_exe(), "clone", str(STORE_PATH), str(tmp)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    conn = relate.connect(str(tmp))
    t0 = time.perf_counter()
    rows = [{"l": lab, "v": [float(x) for x in v]} for lab, v in zip(cache_labels, cache_vecs)]
    for i in range(0, len(rows), 5000):
        conn.execute("UNWIND $rows AS r MATCH (t:Theorem {label: r.l}) "
                     "SET t.embedding32 = vector(r.v, 384, FLOAT32)", {"rows": rows[i:i + 5000]})
        conn.commit()
    conn.execute("CREATE VECTOR INDEX theorem_vec32 IF NOT EXISTS FOR (t:Theorem) ON (t.embedding32) "
                 "WITH [t.usesChoice, t.mathbox] OPTIONS {indexConfig: "
                 "{`vector.dimensions`: 384, `vector.similarity_function`: 'cosine'}}")
    conn.commit()
    # drop the INT8 vectors so the size difference is visible
    conn.execute("DROP INDEX theorem_vec")
    conn.execute("MATCH (t:Theorem) REMOVE t.embedding")
    conn.commit()
    conn.close()
    secs = round(time.perf_counter() - t0, 1)
    comp = tmp.with_name(tmp.name + "-c")
    if comp.exists():
        shutil.rmtree(comp)
    subprocess.run([relate_exe(), "clone", str(tmp), str(comp)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    size, largest = dir_size(comp)
    return comp, {"writeSeconds": secs, "sizeBytes": size, "largestFile": list(largest)}


def vector_f32(conn, questions, qvecs):
    out = []
    for q in questions:
        t0 = time.perf_counter()
        rows = conn.execute("MATCH (t:Theorem) SEARCH t IN (VECTOR INDEX theorem_vec32 FOR $v LIMIT 10) "
                            "SCORE AS s RETURN t.label AS label ORDER BY s DESC, label",
                            {"v": qvecs[q["id"]]}).fetchall()
        out.append({"rank": first_hit([r["label"] for r in rows], q["expected"]),
                    "secs": time.perf_counter() - t0})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--float32", action="store_true")
    ap.add_argument("--experiments", action="store_true")
    args = ap.parse_args()

    qs = read_jsonl(EVAL / "questions.jsonl")
    cqs = read_jsonl(EVAL / "constraint_questions.jsonl")
    nqs = read_jsonl(EVAL / "name_queries.jsonl")
    allq = qs + cqs + nqs
    qvecs = {q["id"]: [float(x) for x in embed.embed_query(q["question"])] for q in allq}

    conn = S.open_search()
    if not S.has_vectors(conn):
        sys.exit("store has no vector index; run `axiomtrace embed` and `axiomtrace load`")
    # warm-up (first query on a fresh connection is slower)
    S.search(conn, "warm up", "hybrid", 10, None, "native", qvec=qvecs[qs[0]["id"]])

    results, per_q = {}, {}
    configs = [("fulltext", "fulltext", None, None),
               ("vector", "vector", None, None),
               ("hybrid (native COMBINE)", "hybrid", "native", None),
               ("hybrid (client RRF)", "hybrid", "client", None),
               ("hybrid + graph filter (no mathbox)", "hybrid", None, S.Filters(no_mathbox=True))]
    errors = {}
    for name, mode, how, flt in configs:
        try:
            res = run_mode(conn, qs, mode, qvecs, how, flt)
            results[name] = summarize(res)
            per_q[name] = {r["id"]: (r["rank"], r["labels"][:10]) for r in res}
        except Exception as e:  # spec 9.3: any error on the eval set counts
            errors[name] = f"{type(e).__name__}: {e}"
    det = {how: determinism(conn, qs, qvecs, how) for how in ("native", "client")}

    # Go/No-Go step 5(a): full-text, pre-registered first 10 questions (q01-q10)
    ft10 = run_mode(conn, qs[:10], "fulltext", qvecs)
    gonogo = {"fulltextTop10": sum(1 for r in ft10 if r["rank"]), "of": 10, "threshold": 7}
    # supplementary (not the gate): questions that name the theorem
    names = {}
    for mode in ("fulltext", "vector", "hybrid"):
        res = run_mode(conn, nqs, mode, qvecs)
        names[mode] = summarize(res)
        names[mode]["ranks"] = {r["id"]: r["rank"] for r in res}

    # FR-36
    fr36 = {}
    for mode in ("fulltext", "vector", "hybrid"):
        only = run_mode(conn, cqs, mode, qvecs)
        filt = run_mode(conn, cqs, mode, qvecs, filters=S.Filters(without="choice"))
        rows = []
        for a, b, q in zip(only, filt, cqs):
            rows.append({"id": q["id"],
                         "violOnly": sum(1 for r in a["rows"] if r["usesChoice"]),
                         "violFiltered": sum(1 for r in b["rows"] if r["usesChoice"]),
                         "hitOnly": a["rank"], "hitFiltered": b["rank"],
                         "expected": bool(q["expected"])})
        fr36[mode] = rows
    conn.close()

    extra = {}
    meta = load_meta()
    cache = embed.load_cache(meta.get("setmmSha"))
    labels = list(cache)
    f32 = np.stack([cache[lab][1] for lab in labels])
    qmat = np.stack([np.array(qvecs[q["id"]], dtype=np.float32) for q in qs])
    i8 = embed.dequantize(embed.quantize(f32))
    extra["exact"] = {"FLOAT32": {f"r@{k}": recall(exact_ranks(qs, qmat, labels, f32), k) for k in KS},
                      "INT8": {f"r@{k}": recall(exact_ranks(qs, qmat, labels, i8), k) for k in KS}}
    if args.experiments:
        noinst = np.stack([embed.embed_query(q["question"], prefix=False) for q in qs])
        extra["noQueryInstruction"] = {f"r@{k}": recall(exact_ranks(qs, noinst, labels, f32), k)
                                       for k in KS}
        from axiomtrace import PARSED_PATH
        from axiomtrace.closure import read_records
        import json as _j
        from axiomtrace import BUILD_DIR
        secs = _j.loads((BUILD_DIR / "sections.json").read_text(encoding="utf-8"))
        recs = {r["label"]: r for r in read_records(PARSED_PATH)}
        items = dict(embed.theorem_items(recs.values()))
        texts = []
        for lab in labels:
            sid = recs[lab]["section"]
            title = secs[sid]["title"] if sid is not None else ""
            texts.append(f"[Section: {title}] {items[lab]}")
        t0 = time.perf_counter()
        pref = embed.embed_texts(texts, progress=False)
        extra["sectionPrefix"] = {f"r@{k}": recall(exact_ranks(qs, qmat, labels, pref), k) for k in KS}
        extra["sectionPrefix"]["embedSeconds"] = round(time.perf_counter() - t0, 1)
    if args.float32:
        import relate
        path, info = float32_store(labels, f32)
        c32 = relate.connect(str(path), read_only=True)
        c32.execute("MATCH (t:Theorem) SEARCH t IN (VECTOR INDEX theorem_vec32 FOR $v LIMIT 1) "
                    "SCORE AS s RETURN t.label", {"v": qvecs[qs[0]["id"]]}).fetchall()
        res = vector_f32(c32, qs, qvecs)
        c32.close()
        info.update({f"r@{k}": recall([r["rank"] for r in res], k) for k in KS})
        info["meanSeconds"] = round(statistics.mean(r["secs"] for r in res), 3)
        extra["float32Store"] = info
        shutil.rmtree(path, ignore_errors=True)
        shutil.rmtree(path.with_name("axiomtrace-f32"), ignore_errors=True)

    out = {"results": results, "errors": errors, "nondeterministic": det, "fr36": fr36,
           "goNoGo5a": gonogo, "nameQueries": names,
           "extra": extra, "perQuestion": per_q,
           "questions": len(qs), "constraintQuestions": len(cqs)}
    (EVAL / "results.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    (EVAL / "results.md").write_text(render(out, qs, cqs), encoding="utf-8")
    update_meta(searchEval={"results": results, "errors": errors, "nondeterministic": det,
                            "goNoGo5a": gonogo,
                            "nameQueries": {m: {k: v for k, v in r.items() if k != "ranks"}
                                            for m, r in names.items()},
                            "fr36": {m: {"violOnly": sum(r["violOnly"] for r in rows),
                                         "violFiltered": sum(r["violFiltered"] for r in rows)}
                                     for m, rows in fr36.items()},
                            "extra": extra})
    print((EVAL / "results.md").read_text(encoding="utf-8"))


def render(out, qs, cqs):
    res = out["results"]
    n_labels = [len(q["expected"]) for q in qs]
    lines = ["# Search evaluation: recall on 30 questions, and the "without choice" graph filter", "",
             "Generated by `python eval/run_eval.py`. Store: `data/axiomtrace` "
             "(full-text index `theorem_text`; vector index `theorem_vec`: HNSW, cosine, BINARY "
             "quantization (Relate's default, see `data/axiomtrace/manifest.json`) over the "
             "384-d INT8 `embedding` property; model "
             f"`{embed.MODEL}` via fastembed). {len(qs)} AI-written questions "
             "(written by the author's AI assistant; `eval/questions.jsonl`), each with "
             f"{min(n_labels)}-{max(n_labels)} acceptable labels; recall@k = share of "
             "questions with an acceptable label in the top k. The question set is small and "
             "AI-written, so the numbers only show a trend.", "",
             "## Recall (30 questions)", "",
             "| Mode | recall@1 | recall@5 | recall@10 | mean s | max s |", "|---|---|---|---|---|---|"]
    for name, r in res.items():
        lines.append(f"| {name} | {pct(r['r@1'])} | {pct(r['r@5'])} | {pct(r['r@10'])} | "
                     f"{r['meanSeconds']} | {r['maxSeconds']} |")
    for name, err in out["errors"].items():
        lines.append(f"| {name} | error: {err} | | | | |")
    ex = out["extra"]
    lines += ["", "Latency is per query on a warm read-only connection, including the "
              "query embedding for vector/hybrid modes only when not precomputed "
              "(here query vectors are precomputed, so the numbers are SEARCH time only).", ""]
    lines += ["Same query run twice, result order differs (determinism check): "
              f"native {out['nondeterministic']['native']}/30, client {out['nondeterministic']['client']}/30.", ""]
    g = out["goNoGo5a"]
    lines += ["### Full-text threshold set before measuring", "",
              f"Full-text SEARCH on the first 10 questions (q01-q10, fixed before running): "
              f"**{g['fulltextTop10']}/10** have an acceptable label in the top 10 "
              f"(threshold {g['threshold']}/10: **{'PASS' if g['fulltextTop10'] >= g['threshold'] else 'FAIL'}**).",
              "", "Supplementary, not the gate: 10 queries that *name* the theorem "
              "(`eval/name_queries.jsonl`, e.g. \"Wilson's theorem\"):", "",
              "| Mode | recall@1 | recall@5 | recall@10 |", "|---|---|---|---|"]
    for mode, r in out["nameQueries"].items():
        lines.append(f"| {mode} | {pct(r['r@1'])} | {pct(r['r@5'])} | {pct(r['r@10'])} |")
    lines += [""]
    lines += ["### Vector variants", "",
              "| Variant | recall@1 | recall@5 | recall@10 | note |", "|---|---|---|---|---|"]
    vr = res.get("vector")
    if vr:
        lines.append(f"| INT8 in store, Relate vector index | {pct(vr['r@1'])} | {pct(vr['r@5'])} | "
                     f"{pct(vr['r@10'])} | committed store |")
    f32 = ex.get("float32Store")
    if f32:
        lines.append(f"| FLOAT32 in a temp store, Relate vector index | {pct(f32['r@1'])} | "
                     f"{pct(f32['r@5'])} | {pct(f32['r@10'])} | store {f32['sizeBytes'] / 1e6:.1f} MB, "
                     f"largest file {f32['largestFile'][1] / 1e6:.1f} MB (not committed) |")
    for key, note in (("FLOAT32", "exact cosine (numpy)"), ("INT8", "exact cosine on dequantized INT8 (numpy)")):
        e = ex["exact"][key]
        lines.append(f"| {key} exact | {pct(e['r@1'])} | {pct(e['r@5'])} | {pct(e['r@10'])} | {note} |")
    if "noQueryInstruction" in ex:
        e = ex["noQueryInstruction"]
        lines.append(f"| FLOAT32 exact, no bge query instruction | {pct(e['r@1'])} | {pct(e['r@5'])} | "
                     f"{pct(e['r@10'])} | queries embedded without the instruction prefix |")
    if "sectionPrefix" in ex:
        e = ex["sectionPrefix"]
        lines.append(f"| FLOAT32 exact, `[Section: ...]` prefix on texts | {pct(e['r@1'])} | "
                     f"{pct(e['r@5'])} | {pct(e['r@10'])} | experiment, re-embedded in "
                     f"{e['embedSeconds']} s |")
    lines += ["", "## Graph filter: \"without the axiom of choice\" (10 constraint questions)", "",
              "Top-10 results that use a choice axiom (ax-ac, ax-ac2, ax-cc, ax-dc), summed over "
              "the 10 questions (100 results per cell). The query text itself says \"without "
              "choice\"; the graph filter is `t.usesChoice = false` (closure written back to the "
              "store, verified against metamath-exe).", "",
              "| Mode | search only | search + graph filter | questions with >= 1 violation (search only) | expected choice-free theorem in top 10: only / filtered (of " + str(sum(1 for q in cqs if q['expected'])) + ") |",
              "|---|---|---|---|---|"]
    for mode, rows in out["fr36"].items():
        vo = sum(r["violOnly"] for r in rows)
        vf = sum(r["violFiltered"] for r in rows)
        nq = sum(1 for r in rows if r["violOnly"])
        ho = sum(1 for r in rows if r["expected"] and r["hitOnly"] is not None and r["hitOnly"] <= 10)
        hf = sum(1 for r in rows if r["expected"] and r["hitFiltered"] is not None and r["hitFiltered"] <= 10)
        lines.append(f"| {mode} | {vo}/100 | {vf}/100 | {nq}/10 | {ho} / {hf} |")
    lines += ["", "Per question (hybrid): violations search-only -> filtered", ""]
    for r, q in zip(out["fr36"]["hybrid"], cqs):
        lines.append(f"- `{q['id']}` \"{q['question']}\": {r['violOnly']} -> {r['violFiltered']}")
    lines += ["", "## Per question: rank of the first acceptable label (- = not in top 10)", "",
              "| id | question | expected | " + " | ".join(res) + " |",
              "|---|---|---|" + "---|" * len(res)]
    for q in qs:
        cells = []
        for name in res:
            rank, top3 = out["perQuestion"][name][q["id"]]
            cells.append(str(rank) if rank else "-")
        lines.append(f"| {q['id']} | {q['question']} | {' '.join(q['expected'])} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
