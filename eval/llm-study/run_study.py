"""LLM usefulness study: run every question in both arms with headless Claude Code.

Arms (same model, same prompt, same flags otherwise):
  A  no tools : `--tools ""` (no built-in tool at all), `--strict-mcp-config` with an
               empty MCP config (no MCP server), run in an empty temporary directory.
  B  tools    : `--tools ""` and only the axiomtrace wrapper MCP server
               (`axiomtrace-mcp --store data/axiomtrace`, read-only) via --mcp-config +
               --strict-mcp-config; --allowedTools = exactly its 7 mcp__ tools.
Both: the same short `--system-prompt` (SYSTEM_PROMPT), `--setting-sources ""` (no user/project settings, hooks or CLAUDE.md),
`--no-session-persistence`, `--output-format stream-json --verbose`, stdin closed.

Each run's stream is sanitized (local paths -> <tmp>/<repo>/~, credential expiry and
thinking signatures dropped, then checked for key-like strings) and saved as
transcripts/<arm>/<qid>_r<k>.jsonl. A run whose transcript exists is skipped (resume).
Errors and timeouts are kept as transcripts too (they count as failures; never re-run).
Progress: progress.log.

  python eval/llm-study/run_study.py [--reps 2] [--model claude-sonnet-5-5] [--arms A,B]
                                     [--only q01,q02] [--timeout 600] [--workers 2]
"""
import argparse
import concurrent.futures as cf
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
TRANSCRIPTS = HERE / "transcripts"
PROGRESS = HERE / "progress.log"
MODEL = "claude-sonnet-5-5"
# Same short system prompt in both arms. With Claude Code's default system prompt the
# no-tools arm is told about Bash/Read/... that it does not have; in the pilot it wrote
# fake tool-call markup as text instead of an answer (transcripts/pilot/, not scored).
SYSTEM_PROMPT = ("You are a careful assistant answering questions about the Metamath set.mm "
                 "database. Answer the user's question directly.")
WRAPPER_TOOLS = ("search_theorems", "axiom_footprint", "why_axiom", "impact",
                 "compare_footprints", "alternatives_without", "validation_status")
SERVER = "axiomtrace-plus"
KEY_RE = re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}|ANTHROPIC_API_KEY\s*[=:]\s*\S+|"
                    r"Bearer\s+[A-Za-z0-9._\-]{20,}", re.I)
DROP_KEYS = {"credential_expires_at", "signature", "messaging_socket_path", "memory_paths"}
_lock = threading.Lock()


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg
    with _lock:
        with open(PROGRESS, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        print(line, flush=True)


def wrapper_exe():
    for p in (ROOT / ".venv" / "Scripts" / "axiomtrace-mcp.exe", ROOT / ".venv" / "bin" / "axiomtrace-mcp"):
        if p.exists():
            return p
    exe = shutil.which("axiomtrace-mcp")
    if exe:
        return Path(exe)
    raise SystemExit("axiomtrace-mcp not found (pip install . in a venv)")


def mcp_config(arm, cfg_dir):
    """Write the MCP config for an arm outside the repo (it holds absolute paths)."""
    if arm == "A":
        cfg = {"mcpServers": {}}
    else:
        cfg = {"mcpServers": {SERVER: {
            "command": wrapper_exe().as_posix(),
            "args": ["--store", (ROOT / "data" / "axiomtrace").as_posix()],
            "env": {"AXIOMTRACE_HOME": ROOT.as_posix()}}}}
    path = Path(cfg_dir) / f"mcp_{arm}.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    return path


def command(arm, model, prompt, cfg_path):
    cmd = ["claude", "-p", prompt, "--model", model, "--system-prompt", SYSTEM_PROMPT, "--tools", "",
           "--strict-mcp-config", "--mcp-config", str(cfg_path),
           "--setting-sources", "", "--no-session-persistence",
           "--output-format", "stream-json", "--verbose"]
    if arm == "B":
        cmd += ["--allowedTools", ",".join(f"mcp__{SERVER}__{t}" for t in WRAPPER_TOOLS)]
    return cmd


class Scrub:
    """Replace absolute local paths (all separator spellings) with placeholders."""

    def __init__(self, pairs):
        subs = []
        for path, repl in pairs:
            p = str(path).rstrip("\\/")
            for v in {p, p.replace("\\", "/"), p.replace("\\", "\\\\"), p.replace("/", "\\"),
                      p.replace("/", "\\\\")}:
                subs.append((v, repl))
        subs.sort(key=lambda x: -len(x[0]))
        self.rx = re.compile("|".join(re.escape(v) for v, _ in subs), re.I)
        self.map = {v.lower(): r for v, r in subs}

    def text(self, s):
        return self.rx.sub(lambda m: self.map[m.group(0).lower()], s)

    def obj(self, o):
        if isinstance(o, dict):
            return {k: self.obj(v) for k, v in o.items() if k not in DROP_KEYS}
        if isinstance(o, list):
            return [self.obj(v) for v in o]
        if isinstance(o, str):
            return self.text(o)
        return o


def sanitize(raw_lines, scrub):
    out = []
    for line in raw_lines:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            obj = {"type": "unparsed_line", "text": line[:2000]}
        s = json.dumps(scrub.obj(obj), ensure_ascii=False)
        s = KEY_RE.sub("<redacted>", s)
        out.append(s)
    return out


def run_one(q, arm, rep, model, cfg_path, timeout, scrub_base, out=TRANSCRIPTS):
    dest = Path(out) / arm / f"{q['id']}_r{rep}.jsonl"
    if dest.exists():
        return "skip"
    work = Path(tempfile.mkdtemp(prefix=f"llmstudy_{arm}_"))     # empty directory per run
    scrub = Scrub([(work, "<tmp>"), (work.resolve(), "<tmp>")] + scrub_base)
    t0 = time.time()
    status, lines, err = "ok", [], ""
    try:
        p = subprocess.run(command(arm, model, q["prompt"], cfg_path), cwd=work,
                           stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        lines = p.stdout.splitlines()
        err = p.stderr
        if p.returncode != 0:
            status = f"exit {p.returncode}"
    except subprocess.TimeoutExpired as e:
        status = "timeout"
        out = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        lines = out.splitlines()
    secs = round(time.time() - t0, 1)
    meta = {"type": "study_run", "id": q["id"], "arm": arm, "rep": rep, "model_requested": model,
            "system_prompt": SYSTEM_PROMPT,
            "status": status, "wall_seconds": secs,
            "stderr": scrub.text(err.strip())[-2000:] if err else ""}
    body = sanitize(lines, scrub)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    tmp.write_text("\n".join([json.dumps(meta, ensure_ascii=False)] + body) + "\n",
                   encoding="utf-8", newline="\n")
    tmp.replace(dest)
    shutil.rmtree(work, ignore_errors=True)
    log(f"{arm} {q['id']} r{rep} {status} {secs}s")
    return status


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--arms", default="A,B")
    ap.add_argument("--only", default="")
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--out", default=str(TRANSCRIPTS), help="transcript directory")
    a = ap.parse_args(argv)
    qs = [json.loads(x) for x in (HERE / "questions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    if a.only:
        keep = set(a.only.split(","))
        qs = [q for q in qs if q["id"] in keep]
    cfg_dir = tempfile.mkdtemp(prefix="llmstudy_cfg_")
    scrub_base = [(ROOT, "<repo>"), (Path(tempfile.gettempdir()), "<tmp>"),
                  (Path(tempfile.gettempdir()).resolve(), "<tmp>"), (Path.home(), "~")]
    arms = a.arms.split(",")
    cfgs = {arm: mcp_config(arm, cfg_dir) for arm in arms}
    # interleave arms and repetitions so a partial batch still covers both arms evenly
    jobs = [(q, arm, rep) for rep in range(1, a.reps + 1) for q in qs for arm in arms]
    log(f"start: {len(jobs)} runs, model {a.model}, arms {arms}, reps {a.reps}, workers {a.workers}")
    with cf.ThreadPoolExecutor(a.workers) as ex:
        futs = [ex.submit(run_one, q, arm, rep, a.model, cfgs[arm], a.timeout, scrub_base, a.out)
                for q, arm, rep in jobs]
        done = [f.result() for f in futs]
    log(f"done: {sum(d == 'ok' for d in done)} ok, {sum(d == 'skip' for d in done)} skipped, "
        f"{sum(d not in ('ok', 'skip') for d in done)} failed")
    shutil.rmtree(cfg_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
