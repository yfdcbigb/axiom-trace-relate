"""Score the LLM usefulness study against the oracle answer key (no AI judge).

Reads questions.jsonl, answer_key.json, setmm_labels.txt.gz and transcripts/<arm>/*.jsonl;
writes results.json and results.md.

Per run: the reply's last `ANSWER: <value>` line is parsed.
  type 1 (choice)  correct iff the first word is the expected yes/no
  type 2 (count)   correct iff the first integer equals the oracle's ax-* count
  type 3 (chain)   correct iff the named label is in the key's set of theorems on a
                   USES path from the theorem to the axiom (store paths, oracle-checked)
  type 4 (control) not scored for correctness; only the label check below; answers are
                   listed side by side for human spot-check
A run that errored, timed out, or has no ANSWER line counts as incorrect (it stays in n).

Hallucinated labels: the prompt asks the model to write every set.mm label in backticks.
A backticked token that looks like a label (letters/digits/._-, at least 2 characters,
not a pure number, not one of the MCP tool names) and is not a $a/$p/$e/$f label of
set.mm counts as a nonexistent label; so does a type-3 answer that is not a set.mm label.
Labels written without backticks are not detected, so this is a lower bound. Every
flagged token is listed in results.md so false positives can be audited by hand.

Two numbers are reported. "raw" is the rule above, fixed before the runs. "adjusted"
additionally ignores tokens that are clearly not label claims, by a mechanical rule
added AFTER reading the raw flagged list (which showed `set.mm`, `metamath-exe`, a commit
hash and math symbols such as `Base`): (a) set.mm math constants declared with $c
(setmm_constants.txt.gz), (b) the names quoted in the prompt/question (`set.mm`,
`metamath-exe`), (c) hex strings of 7-40 characters (commit hashes), (d) JSON keys that
occur in that run's own tool results (field names, not labels).

  python eval/llm-study/score.py
"""
import gzip
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRANSCRIPTS = HERE / "transcripts"
ARMS = {"A": "no tools", "B": "axiomtrace MCP tools"}
TASKS = {1: "choice (yes/no)", 2: "axiom count (exact)", 3: "chain lemma (on a real path)",
         4: "control: statement (not auto-scored)"}
PROMPT_NAMES = {"set.mm", "metamath-exe"}
HEX_RE = re.compile(r"^[0-9a-f]{7,40}$")
TOOL_NAMES = {"search_theorems", "axiom_footprint", "why_axiom", "impact", "compare_footprints",
              "alternatives_without", "validation_status"}

ANSWER_RE = re.compile(r"^[\s>*_#-]*ANSWER\s*[:：]\s*(.*)$", re.I | re.M)
BACKTICK_RE = re.compile(r"`([^`\n]{1,80})`")
LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]*$")


def wilson(k, n, z=1.959964):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def _read_gz(name):
    with gzip.open(HERE / name, "rt", encoding="utf-8") as f:
        return {ln.strip() for ln in f if ln.strip()}


def load_labels():
    return _read_gz("setmm_labels.txt.gz")


def load_constants():
    return _read_gz("setmm_constants.txt.gz")


def json_keys(obj, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(k)
            json_keys(v, out)
    elif isinstance(obj, list):
        for v in obj:
            json_keys(v, out)
    return out


def not_a_label_claim(tok, constants, tool_keys):
    return tok in constants or tok in PROMPT_NAMES or bool(HEX_RE.match(tok)) or tok in tool_keys


def clean(value):
    v = value.strip().strip("*_ ").rstrip(".").strip("*_ ")
    if v.count("`") == 2 and v.startswith("`") and v.endswith("`"):
        v = v[1:-1]
    elif v.count("`") == 1:                  # a lone backtick from `label` cut at the edge
        v = v.replace("`", "")
    return v.lstrip("~").strip()


def extract_answer(text):
    found = ANSWER_RE.findall(text or "")
    return clean(found[-1]) if found else None


def parse_value(qtype, ans):
    if ans is None:
        return None
    if qtype == 1:
        m = re.match(r"(yes|no)\b", ans, re.I)
        return m.group(1).lower() if m else None
    if qtype == 2:
        m = re.search(r"-?\d+", ans.replace(",", ""))
        return int(m.group(0)) if m else None
    if qtype == 3:
        tok = ans.split()[0].strip("`~*_.,;:()") if ans.split() else ""
        return tok or None
    return ans


def mentioned_labels(text):
    out = []
    for tok in BACKTICK_RE.findall(text or ""):
        t = tok.strip().lstrip("~").strip()
        if (len(t) >= 2 and LABEL_RE.match(t) and not t.isdigit() and t not in TOOL_NAMES
                and not t.startswith("mcp__")):
            out.append(t)
    return out


def read_run(path):
    """Parse one sanitized stream-json transcript."""
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    meta = lines[0] if lines and lines[0].get("type") == "study_run" else {}
    init = next((e for e in lines if e.get("type") == "system" and e.get("subtype") == "init"), {})
    result = next((e for e in reversed(lines) if e.get("type") == "result"), {})
    calls, errors, keys = [], 0, set()
    for e in lines:
        if e.get("type") not in ("assistant", "user"):
            continue
        content = e.get("message", {}).get("content")
        for c in content if isinstance(content, list) else []:
            if c.get("type") == "tool_use":
                calls.append(c.get("name"))
            elif c.get("type") == "tool_result":
                errors += bool(c.get("is_error"))
                parts = c.get("content")
                for part in parts if isinstance(parts, list) else [{"text": parts}]:
                    try:
                        json_keys(json.loads(part.get("text") or ""), keys)
                    except (ValueError, TypeError, AttributeError):
                        pass
    served = sorted((result.get("modelUsage") or result.get("model_usage_since_last_result") or {}).keys())
    return {
        "status": meta.get("status", "?"), "wall_seconds": meta.get("wall_seconds"),
        "init_model": init.get("model"), "served_models": served,
        "init_tools": init.get("tools"), "mcp_servers": [(s.get("name"), s.get("status"))
                                                         for s in init.get("mcp_servers") or []],
        "text": result.get("result") if isinstance(result.get("result"), str) else "",
        "is_error": bool(result.get("is_error")) or not result,
        "cost_usd": result.get("total_cost_usd"), "num_turns": result.get("num_turns"),
        "duration_ms": result.get("duration_ms"),
        "output_tokens": (result.get("usage") or {}).get("output_tokens"),
        "tool_calls": calls, "tool_errors": errors, "tool_result_keys": sorted(keys),
    }


def score_run(q, k, run, labels, constants=frozenset()):
    ans = extract_answer(run["text"]) if run["status"] == "ok" and not run["is_error"] else None
    val = parse_value(q["type"], ans)
    if q["type"] == 1:
        correct = val == k["expected"]
    elif q["type"] == 2:
        correct = val == k["expected"]
    elif q["type"] == 3:
        correct = val in set(k["valid"])
    else:
        correct = None
    ments = mentioned_labels(run["text"])
    if q["type"] == 3 and val:
        ments.append(val)
    fake = sorted({m for m in ments if m not in labels})
    keys = set(run.get("tool_result_keys") or ())
    adj = [m for m in fake if not not_a_label_claim(m, constants, keys)]
    return {"answer": ans, "value": val, "correct": correct, "failed": ans is None,
            "labels_mentioned": len(set(ments)), "nonexistent_labels": fake,
            "nonexistent_labels_adj": adj}


def fmt_ci(k, n):
    lo, hi = wilson(k, n)
    return f"{k}/{n} ({100 * k / n:.0f}%; 95% CI {100 * lo:.0f}–{100 * hi:.0f}%)" if n else "0/0"


def main():
    qs = [json.loads(x) for x in (HERE / "questions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    key = json.loads((HERE / "answer_key.json").read_text(encoding="utf-8"))["questions"]
    labels, constants = load_labels(), load_constants()
    runs = []
    for arm in ARMS:
        for q in qs:
            for path in sorted((TRANSCRIPTS / arm).glob(f"{q['id']}_r*.jsonl")):
                r = read_run(path)
                r.update(score_run(q, key[q["id"]], r, labels, constants))
                r.update(arm=arm, id=q["id"], rep=int(path.stem.split("_r")[1]), type=q["type"],
                         stratum=q["stratum"], label=q["label"], file=path.relative_to(HERE).as_posix())
                runs.append(r)
    summary = {"arms": {}, "models": sorted({m for r in runs for m in r["served_models"]}),
               "init_models": sorted({str(r["init_model"]) for r in runs})}
    for arm in ARMS:
        ar = [r for r in runs if r["arm"] == arm]
        s = {"runs": len(ar), "failed_runs": sum(r["failed"] for r in ar), "by_type": {},
             "by_stratum": {}}
        for t in (1, 2, 3):
            tr = [r for r in ar if r["type"] == t]
            kk = sum(bool(r["correct"]) for r in tr)
            s["by_type"][t] = {"correct": kk, "n": len(tr), "wilson95": wilson(kk, len(tr))}
        scored = [r for r in ar if r["type"] != 4]
        kk = sum(bool(r["correct"]) for r in scored)
        s["types_1_3"] = {"correct": kk, "n": len(scored), "wilson95": wilson(kk, len(scored))}
        for st in ("wellknown", "choice", "mathbox", "random"):
            tr = [r for r in scored if r["stratum"] == st]
            s["by_stratum"][st] = {"correct": sum(bool(r["correct"]) for r in tr), "n": len(tr)}
        withm = [r for r in ar if r["labels_mentioned"]]
        h = [r for r in ar if r["nonexistent_labels"]]
        ha = [r for r in ar if r["nonexistent_labels_adj"]]
        s["hallucination_adjusted"] = {
            "runs_with_nonexistent_label": len(ha), "runs": len(ar), "wilson95": wilson(len(ha), len(ar)),
            "nonexistent_labels_total": sum(len(r["nonexistent_labels_adj"]) for r in ar),
            "control_runs_with_nonexistent_label": sum(1 for r in ha if r["type"] == 4),
            "control_runs": sum(1 for r in ar if r["type"] == 4),
            "scored_runs_with_nonexistent_label": sum(1 for r in ha if r["type"] != 4),
            "scored_runs": sum(1 for r in ar if r["type"] != 4)}
        s["hallucination"] = {
            "runs_with_nonexistent_label": len(h), "runs": len(ar),
            "wilson95": wilson(len(h), len(ar)),
            "labels_mentioned_total": sum(r["labels_mentioned"] for r in ar),
            "nonexistent_labels_total": sum(len(r["nonexistent_labels"]) for r in ar),
            "runs_mentioning_labels": len(withm),
            "type3_answers_nonexistent": sum(1 for r in ar if r["type"] == 3 and r["value"]
                                             and r["value"] not in labels),
            "control_runs_with_nonexistent_label": sum(1 for r in h if r["type"] == 4),
            "control_runs": sum(1 for r in ar if r["type"] == 4)}
        calls = Counter(c for r in ar for c in r["tool_calls"])
        s["tools"] = {"runs_with_tool_calls": sum(1 for r in ar if r["tool_calls"]),
                      "total_calls": sum(calls.values()), "by_tool": dict(calls.most_common()),
                      "tool_errors": sum(r["tool_errors"] for r in ar),
                      "calls_per_run_mean": round(sum(calls.values()) / len(ar), 2) if ar else 0,
                      "init_tools_nonempty_runs": sum(1 for r in ar if r["init_tools"]),
                      "mcp_servers_seen": sorted({f"{n}:{st}" for r in ar for n, st in r["mcp_servers"]})}
        costs = [r["cost_usd"] for r in ar if isinstance(r["cost_usd"], (int, float))]
        s["cost_usd_recorded"] = {"sum": round(sum(costs), 4), "runs_with_cost": len(costs)}
        secs = [r["wall_seconds"] for r in ar if r["wall_seconds"]]
        s["wall_seconds_mean"] = round(sum(secs) / len(secs), 1) if secs else None
        s["always_no_baseline_type1"] = {
            "correct": sum(1 for r in ar if r["type"] == 1 and key[r["id"]]["expected"] == "no"),
            "n": sum(1 for r in ar if r["type"] == 1)}
        summary["arms"][arm] = s
    (HERE / "results.json").write_text(json.dumps({"summary": summary, "runs": [
        {k: v for k, v in r.items() if k not in ("text", "tool_result_keys")} for r in runs]}, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8", newline="\n")
    write_md(qs, key, runs, summary)
    print((HERE / "results.md").read_text(encoding="utf-8")[:3000])


def mark(r):
    if r["failed"]:
        return "fail"
    if r["correct"] is None:
        return "–"
    return "✓" if r["correct"] else "✗"


def write_md(qs, key, runs, summary):
    A, B = summary["arms"].get("A", {}), summary["arms"].get("B", {})
    L = ["# LLM usefulness study: results", "",
         "Generated by `eval/llm-study/score.py` from the raw transcripts in "
         "`eval/llm-study/transcripts/`. Answer key: metamath-exe `trace_back` oracle + store USES "
         "paths (`answer_key.json`); no AI judge.", "",
         f"- Model (as served, from the result events): {', '.join('`%s`' % m for m in summary['models']) or '?'}",
         f"- Runs: arm A {A.get('runs', 0)}, arm B {B.get('runs', 0)}; failed (error, timeout or no "
         f"ANSWER line): A {A.get('failed_runs', 0)}, B {B.get('failed_runs', 0)}", "",
         "## Correct answers by task type (Wilson 95% intervals)", "",
         "| task | A: no tools | B: axiomtrace MCP tools |", "|---|---|---|"]
    for t in (1, 2, 3):
        a, b = A["by_type"][t], B["by_type"][t]
        L.append(f"| {TASKS[t]} | {fmt_ci(a['correct'], a['n'])} | {fmt_ci(b['correct'], b['n'])} |")
    L.append(f"| **types 1–3 pooled** | {fmt_ci(A['types_1_3']['correct'], A['types_1_3']['n'])} | "
             f"{fmt_ci(B['types_1_3']['correct'], B['types_1_3']['n'])} |")
    b1 = A["always_no_baseline_type1"]
    L += ["", f"Type 1 trivial baseline: always answering \"no\" would score {b1['correct']}/{b1['n']} "
          "(per arm, same questions).", "",
          "## By stratum (types 1–3 pooled)", "", "| stratum | A | B |", "|---|---|---|"]
    for st in ("wellknown", "choice", "mathbox", "random"):
        a, b = A["by_stratum"][st], B["by_stratum"][st]
        L.append(f"| {st} | {a['correct']}/{a['n']} | {b['correct']}/{b['n']} |")
    L += ["", "## Nonexistent set.mm labels in answers", "",
          "Adjusted rule (raw flags minus set.mm `$c` math symbols, the names `set.mm` / "
          "`metamath-exe`, hex commit hashes and JSON keys from the run's own tool results; "
          "this rule was added after reading the raw list below):", "",
          "| | A: no tools | B: tools |", "|---|---|---|"]
    xa, xb = A["hallucination_adjusted"], B["hallucination_adjusted"]
    L.append(f"| runs naming ≥1 nonexistent label | {fmt_ci(xa['runs_with_nonexistent_label'], xa['runs'])} | "
             f"{fmt_ci(xb['runs_with_nonexistent_label'], xb['runs'])} |")
    L.append(f"| ... in scored questions (types 1–3) | {xa['scored_runs_with_nonexistent_label']}/{xa['scored_runs']} | "
             f"{xb['scored_runs_with_nonexistent_label']}/{xb['scored_runs']} |")
    L.append(f"| ... in control questions (type 4) | {xa['control_runs_with_nonexistent_label']}/{xa['control_runs']} | "
             f"{xb['control_runs_with_nonexistent_label']}/{xb['control_runs']} |")
    L.append(f"| nonexistent labels (count) | {xa['nonexistent_labels_total']} | {xb['nonexistent_labels_total']} |")
    L += ["", "Raw rule (fixed before the runs: any backticked label-like token that is not a set.mm label):", "",
          "| | A: no tools | B: tools |", "|---|---|---|"]
    ha, hb = A["hallucination"], B["hallucination"]
    L.append(f"| runs naming ≥1 nonexistent label | {fmt_ci(ha['runs_with_nonexistent_label'], ha['runs'])} | "
             f"{fmt_ci(hb['runs_with_nonexistent_label'], hb['runs'])} |")
    L.append(f"| nonexistent / backticked labels mentioned | {ha['nonexistent_labels_total']}/{ha['labels_mentioned_total']} | "
             f"{hb['nonexistent_labels_total']}/{hb['labels_mentioned_total']} |")
    L.append(f"| type-3 answers that are not a set.mm label | {ha['type3_answers_nonexistent']}/{A['by_type'][3]['n']} | "
             f"{hb['type3_answers_nonexistent']}/{B['by_type'][3]['n']} |")
    L.append(f"| control (type 4) runs naming a nonexistent label | {ha['control_runs_with_nonexistent_label']}/{ha['control_runs']} | "
             f"{hb['control_runs_with_nonexistent_label']}/{hb['control_runs']} |")
    flagged = sorted({(r["arm"], r["id"], r["rep"], x, x in r["nonexistent_labels_adj"])
                      for r in runs for x in r["nonexistent_labels"]})
    L += ["", "Every raw flagged token (for audit; **kept** = still counted by the adjusted rule, "
          "excluded = dropped by it):", ""]
    L += [f"- {a} {i} r{rep}: `{x}` ({'**kept**' if kept else 'excluded'})"
          for a, i, rep, x, kept in flagged] or ["- (none)"]
    tb, ta = B["tools"], A["tools"]
    L += ["", "## Tool use", "",
          f"- Arm A: {ta['total_calls']} tool calls in {A['runs']} runs; runs whose init event listed any "
          f"tool: {ta['init_tools_nonempty_runs']}; MCP servers at init: {ta['mcp_servers_seen'] or 'none'}.",
          f"- Arm B: {tb['runs_with_tool_calls']}/{B['runs']} runs called at least one tool; "
          f"{tb['total_calls']} calls ({tb['calls_per_run_mean']} per run); tool errors: {tb['tool_errors']}; "
          f"MCP servers at init: {', '.join(tb['mcp_servers_seen'])}.",
          "- Arm B calls by tool: " + (", ".join(f"`{k.split('__')[-1]}` {v}" for k, v in tb["by_tool"].items()) or "none"),
          "", "## Usage recorded by Claude Code", "",
          f"- `total_cost_usd` summed over result events (Claude Code's own figure at list prices; "
          f"not an invoice): A ${A['cost_usd_recorded']['sum']} ({A['cost_usd_recorded']['runs_with_cost']} runs), "
          f"B ${B['cost_usd_recorded']['sum']} ({B['cost_usd_recorded']['runs_with_cost']} runs).",
          f"- Mean wall time per run: A {A['wall_seconds_mean']} s, B {B['wall_seconds_mean']} s.",
          "", "## Per question", "",
          "| id | stratum | task | theorem | expected | A runs | A answers | B runs | B answers |",
          "|---|---|---|---|---|---|---|---|---|"]
    by = defaultdict(list)
    for r in runs:
        by[(r["id"], r["arm"])].append(r)
    for q in qs:
        k = key[q["id"]]
        exp = (f"any of {k['n_valid']} on paths to `{q['axiom']}`" if q["type"] == 3
               else ("(human check)" if q["type"] == 4 else f"`{k['expected']}`"))
        cells = []
        for arm in ARMS:
            rs = sorted(by[(q["id"], arm)], key=lambda r: r["rep"])
            cells.append(" ".join(mark(r) for r in rs) or "—")
            vals = [("`%s`" % r["value"] if r["value"] is not None else "(none)") if q["type"] != 4
                    else "see below" for r in rs]
            cells.append(", ".join(vals) or "—")
        L.append(f"| {q['id']} | {q['stratum']} | {q['task']} | `{q['label']}` | {exp} | " + " | ".join(cells) + " |")
    L += ["", "## Control question answers (type 4, for human spot-check)", ""]
    for q in [q for q in qs if q["type"] == 4]:
        k = key[q["id"]]
        L += [f"### {q['id']} `{q['label']}`", "",
              f"Reference (set.mm description from the store, {k.get('url', '')}): "
              + " ".join((k.get("reference_text") or "(none)").split()).replace("|", "/"), ""]
        for arm in ARMS:
            for r in sorted(by[(q["id"], arm)], key=lambda r: r["rep"]):
                L.append(f"- **{arm} r{r['rep']}**: {(r['answer'] or '(no ANSWER line)').replace('|', '/')}")
        L.append("")
    (HERE / "results.md").write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    sys.exit(main())
