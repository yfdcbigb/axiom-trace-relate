"""Live viewer for the MCP shot: a REAL headless Claude Code session calling the axiomtrace
MCP tools, rendered readably in the terminal.

Capture path (--live): writes a temporary project-scoped `.mcp.json` in the repository with
the two servers exactly as in docs/mcp-hosts.md (absolute paths; the file is git-ignored),
runs

  claude -p "<prompt from docs/claude-code-session.md>" --allowedTools <the 8 axiomtrace
         MCP tools> --output-format stream-json --verbose

from the repository root, and renders the stream as it arrives: header with the actual
command, each tool call (name + arguments), a trimmed result line per call, and the final
answer (rich Markdown, revealed line by line). The raw stream is saved as
<out>/mcp_live.jsonl. `.mcp.json` is removed in a finally block and checked to be gone (a
pre-existing `.mcp.json` is moved aside first and restored afterwards).

Test path only (--replay LOG --test): renders an existing stream-json log. --replay is
refused without --test so the capture can never show a replay by accident.

  python video/mcp_viewer.py --live --out DIR [--events FILE]
  python video/mcp_viewer.py --replay ../docs/mcp_t3.jsonl --test [--fast]
"""
import argparse
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
# CODE = this checkout (video/, docs/); REPO = the checkout whose
# .venv, data/ and build/ the commands use: $AXT_REPO (set by record_all.ps1 -Repo), else CODE.
CODE = HERE.parent
REPO = Path(os.environ.get("AXT_REPO") or CODE).resolve()
SESSION_DOC = CODE / "docs" / "claude-code-session.md"
MCP_JSON = REPO / ".mcp.json"   # claude runs in REPO (the setup validated in the headless runs)
TOOLS = [
    "mcp__axiomtrace__get_schema",
    "mcp__axiomtrace__read_cypher",
    "mcp__axiomtrace-plus__search_theorems",
    "mcp__axiomtrace-plus__axiom_footprint",
    "mcp__axiomtrace-plus__why_axiom",
    "mcp__axiomtrace-plus__compare_footprints",
    "mcp__axiomtrace-plus__alternatives_without",
    "mcp__axiomtrace-plus__validation_status",
]
WAIT_MIN = 0.8   # a gap longer than this while waiting for claude is logged as speedable


def session_prompt():
    lines = SESSION_DOC.read_text(encoding="utf-8").splitlines()
    i = lines.index("## Prompt")
    for ln in lines[i + 1:]:
        if ln.startswith("> "):
            return ln[2:].strip()
    raise SystemExit(f"no prompt found in {SESSION_DOC}")


def find_claude():
    found = shutil.which("claude")
    if found:
        return found
    cand = Path.home() / ".local" / "bin" / "claude.exe"
    if cand.exists():
        return str(cand)
    raise SystemExit("claude executable not found")


def find_relate():
    found = shutil.which("relate")
    if found:
        return found
    cand = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "relate" / "relate.exe"
    if cand.exists():
        return str(cand)
    raise SystemExit("relate CLI not found")


def mcp_config():
    """The two servers of docs/mcp-hosts.md, with absolute paths (as `claude mcp add
    --scope project` writes them)."""
    store = str(REPO / "data" / "axiomtrace")
    wrapper = REPO / ".venv" / "Scripts" / "axiomtrace-mcp.exe"
    if not wrapper.exists():
        wrapper = REPO / ".venv" / "bin" / "axiomtrace-mcp"
    return {"mcpServers": {
        "axiomtrace": {"type": "stdio", "command": find_relate(),
                       "args": ["serve", "--database", store, "--mcp", "stdio", "--read-only"],
                       "env": {}},
        "axiomtrace-plus": {"type": "stdio", "command": str(wrapper),
                            "args": ["--store", store],
                            "env": {"AXIOMTRACE_HOME": str(REPO)}},
    }}


class Scrub:
    def __init__(self):
        pats = []
        for p, r in ((str(REPO), "<repo>"), (str(CODE), "<repo>"), (str(Path.home()), "~")):
            for v in {p, p.replace("\\", "/"), p.replace("\\", "\\\\")}:
                pats.append((v, r))
        pats.sort(key=lambda x: -len(x[0]))
        self.rx = re.compile("|".join(re.escape(v) for v, _ in pats), re.I)
        self.m = {v.lower(): r for v, r in pats}

    def __call__(self, s):
        return self.rx.sub(lambda m: self.m[m.group(0).lower()], s) if isinstance(s, str) else s


def result_text(content):
    if isinstance(content, str):
        return content
    out = []
    for c in content or []:
        if c.get("type") == "text":
            out.append(c.get("text", ""))
        elif c.get("type") == "tool_reference":
            out.append(f"[tool] {c.get('tool_name')}")
    return "\n".join(out)


def summarize(text, width):
    """One trimmed, readable line for a tool result."""
    try:
        d = json.loads(text)
    except (ValueError, TypeError):
        one = " ".join(text.split())
        tools = re.findall(r"\[tool\] (\S+)", text)
        if tools:
            one = "loaded " + ", ".join(t.split("__")[-1] for t in tools)
        return one[:width]
    parts = []
    if isinstance(d, dict):
        if "answer" in d:
            parts.append(f"answer: {d['answer']}")
        if d.get("chains"):
            c = d["chains"][0]
            parts.append(" -> ".join(h["label"] for h in c["chain"]) + f"  ({c['hops']} hops)")
        if d.get("chain") and isinstance(d["chain"], list) and isinstance(d["chain"][0], dict):
            parts.append(" -> ".join(h.get("label", "?") for h in d["chain"]))
        if "axiom_count" in d:
            parts.append(f"axiom_count {d['axiom_count']}")
        if "results" in d and isinstance(d["results"], list):
            parts.append(", ".join(f"{r.get('label')} {r.get('score', '')}".strip()
                                   + (" (no choice)" if r.get("uses_choice") is False else "")
                                   for r in d["results"][:3]))
        if "rows" in d:
            parts.append(json.dumps(d["rows"][:2], ensure_ascii=False, separators=(",", ":")))
        if "verifyAll" in d:
            v = d["verifyAll"]
            parts.append(f"all theorems: {v.get('ax_equal')}/{v.get('checked')} ax equal, "
                         f"{v.get('df_equal')}/{v.get('checked')} df equal")
        ev = d.get("evidence") or {}
        if ev.get("oracle_match"):
            parts.append(f"oracle_match: {ev['oracle_match']}")
        if not parts:   # e.g. get_schema
            keys = list(d.keys())
            parts.append("{" + ", ".join(keys[:6]) + (", ..." if len(keys) > 6 else "") + "}")
    else:
        parts.append(json.dumps(d, ensure_ascii=False)[:width])
    return " | ".join(parts)[:width]


class Viewer:
    def __init__(self, a):
        from rich.console import Console
        self.a = a
        self.console = Console(highlight=False, soft_wrap=False)
        self.width = max(60, self.console.width - 6)
        self.scrub = Scrub()
        self.q = queue.Queue()
        self.waits, self.calls, self.errors = [], {}, 0
        self.events = {}
        self.raw = None

    def pause(self, s):
        if not self.a.fast:
            time.sleep(s)

    # -- sources --------------------------------------------------------------
    def feed_replay(self, path):
        def run():
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        if not self.a.fast:
                            time.sleep(0.4)
                        self.q.put(line)
            self.q.put(None)
        threading.Thread(target=run, daemon=True).start()

    def feed_live(self, argv, err_path):
        self.err = open(err_path, "w", encoding="utf-8")
        self.proc = subprocess.Popen(argv, cwd=REPO, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=self.err, text=True, encoding="utf-8",
                                     errors="replace", bufsize=1)

        def run():
            for line in self.proc.stdout:
                self.q.put(line)
            self.q.put(None)
        threading.Thread(target=run, daemon=True).start()

    # -- rendering ------------------------------------------------------------
    def header(self, prompt):
        from rich.panel import Panel
        from rich.text import Text
        short = prompt if len(prompt) <= 90 else prompt[:87].rstrip() + "..."
        t = Text()
        t.append("$ claude -p ", style="bold green")
        t.append(f'"{short}"', style="yellow")
        t.append(" --allowedTools ", style="bold green")
        t.append("<8 axiomtrace MCP tools>", style="cyan")
        t.append(" --output-format stream-json --verbose", style="bold green")
        self.console.print(Panel(t, title="real Claude Code session (headless)", title_align="left",
                                 border_style="grey50"))
        self.console.print("[grey62]allowed tools:[/] [cyan]" + ", ".join(
            x.replace("mcp__", "").replace("__", ".") for x in TOOLS) + "[/]")

    def on_event(self, e):
        t = e.get("type")
        if t == "system" and e.get("subtype") == "init":
            srv = [s for s in e.get("mcp_servers", []) if s.get("name", "").startswith("axiomtrace")]
            self.console.print(f"[grey62]Claude Code {e.get('claude_code_version', '?')} · model "
                               f"{e.get('model', '?')} · MCP servers: " +
                               ", ".join(f"{s['name']} ({s.get('status')})" for s in srv) + "[/]")
            self.console.print("[grey62]waiting for the model ...[/]")
            return
        if t == "assistant":
            content = e.get("message", {}).get("content") or []
            has_tool = any(c.get("type") == "tool_use" for c in content)
            for c in content:
                if c.get("type") == "text" and has_tool and c.get("text", "").strip():
                    line = " ".join(c["text"].split())
                    self.console.print(f"[italic grey62]  {line[:self.width]}[/]")
                elif c.get("type") == "tool_use":
                    self.tool_call(c)
            return
        if t == "user":
            content = e.get("message", {}).get("content")
            for c in content if isinstance(content, list) else []:
                if c.get("type") == "tool_result":
                    self.tool_result(c)
            return
        if t == "result":
            self.final(e)

    def tool_call(self, c):
        name = c.get("name", "?")
        n = len(self.calls) + 1
        self.calls[c.get("id")] = (n, name)
        args = self.scrub(json.dumps(c.get("input", {}), ensure_ascii=False, separators=(", ", ": ")))
        if name.startswith("mcp__"):
            server, tool = name[5:].split("__", 1)
            label = f"[bold cyan]{tool}[/] [grey50]({server})[/]"
        else:
            label = f"[grey62]{name} (Claude Code built-in: loads tool schemas)[/]"
        room = max(20, self.width - len(name) - 8)
        args = args if len(args) <= room else args[:room - 3] + "..."
        self.console.print(f"[bold]-> call {n}[/] {label} [white]{args}[/]", overflow="ellipsis",
                           no_wrap=True)
        self.pause(0.25)

    def tool_result(self, c):
        n, name = self.calls.get(c.get("tool_use_id"), ("?", "?"))
        text = self.scrub(result_text(c.get("content")))
        if c.get("is_error"):
            self.errors += 1
            self.console.print(f"   [bold red]<- {n} error:[/] {' '.join(text.split())[:self.width]}")
        else:
            self.console.print(f"   [green]<- {n}[/] [grey85]{summarize(text, self.width - 8)}[/]",
                               overflow="ellipsis", no_wrap=True)
        self.pause(0.25)

    def final(self, e):
        from rich.markdown import Markdown
        from rich.rule import Rule
        self.events["answer_start"] = time.time()
        self.console.print()
        self.console.print(Rule("[bold]final answer[/]", style="grey50", align="left"))
        text = self.scrub(e.get("result", "(no result)"))
        with self.console.capture() as cap:
            self.console.print(Markdown(text, code_theme="monokai"))
        for line in cap.get().splitlines():
            sys.stdout.write(line + "\n")
            sys.stdout.flush()
            self.pause(self.a.line_delay)
        dur = e.get("duration_ms")
        self.console.print(Rule(style="grey50"))
        self.console.print(
            f"[grey62]claude -p finished: {e.get('subtype', '?')} · "
            + (f"{dur / 1000:.1f} s · " if dur is not None else "")
            + f"{e.get('num_turns', '?')} turns · {len(self.calls)} tool calls · "
              f"{self.errors} tool errors[/]")
        self.events["answer_end"] = time.time()
        self.events.update({"result": e.get("subtype"), "duration_ms": dur,
                            "tool_calls": len(self.calls), "tool_errors": self.errors})

    def consume(self):
        last = time.time()
        while True:
            try:
                line = self.q.get(timeout=self.a.timeout)
            except queue.Empty:
                self.console.print("[bold red]no output from claude within timeout[/]")
                return False
            got = time.time()
            if got - last >= WAIT_MIN:
                self.waits.append([round(last, 3), round(got, 3)])
            if line is None:
                return True
            if self.raw:
                self.raw.write(line)
                self.raw.flush()
            try:
                e = json.loads(line)
            except ValueError:
                continue
            self.on_event(e)
            last = time.time()

    def write_events(self, extra):
        if not self.a.events:
            return
        data = {"waits": self.waits, **self.events, **extra}
        Path(self.a.events).parent.mkdir(parents=True, exist_ok=True)
        Path(self.a.events).write_text(json.dumps(data, indent=1), encoding="utf-8")


def run_live(a, v):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    prompt = session_prompt()
    argv = [find_claude(), "-p", prompt, "--allowedTools", ",".join(TOOLS),
            "--output-format", "stream-json", "--verbose"]
    (out / "mcp_command.json").write_text(json.dumps({"argv": argv[1:], "cwd": str(REPO), "code": str(CODE)}, indent=1),
                                          encoding="utf-8")
    backup = REPO / ".mcp.json.video-backup"
    moved = False
    rc = None
    try:
        if MCP_JSON.exists():
            if backup.exists():
                raise SystemExit(f"{backup} exists from an earlier run; restore it by hand first")
            MCP_JSON.replace(backup)
            moved = True
        MCP_JSON.write_text(json.dumps(mcp_config(), indent=2), encoding="utf-8")
        v.header(prompt)
        v.raw = open(out / "mcp_live.jsonl", "w", encoding="utf-8")
        v.feed_live(argv, out / "mcp_claude.err")
        ok = v.consume()
        try:
            rc = v.proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            v.proc.kill()      # the exact claude process we started, never by name
            rc = v.proc.wait()
        if not ok and rc is None:
            rc = 1
    finally:
        if v.raw:
            v.raw.close()
        if MCP_JSON.exists():
            MCP_JSON.unlink()
        if moved:
            backup.replace(MCP_JSON)
        gone = moved or not MCP_JSON.exists()
        v.write_events({"exit_code": rc, "mcp_json_removed": gone, "mode": "live"})
        if not gone:
            print("WARNING: .mcp.json still present", file=sys.stderr)
    return 0 if rc == 0 else (rc or 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    m = ap.add_mutually_exclusive_group(required=True)
    m.add_argument("--live", action="store_true", help="capture path: real claude -p run")
    m.add_argument("--replay", help="TEST ONLY: render an existing stream-json log (needs --test)")
    ap.add_argument("--test", action="store_true", help="explicitly allow --replay")
    ap.add_argument("--out", default=r"D:\makefun\relate2026\video\mcp_test")
    ap.add_argument("--events", help="write wait intervals / answer timing (epochs) here")
    ap.add_argument("--fast", action="store_true", help="no pacing delays (tests)")
    ap.add_argument("--line-delay", type=float, default=0.07, help="seconds per answer line")
    ap.add_argument("--timeout", type=float, default=240, help="max seconds without stream output")
    a = ap.parse_args()
    if a.replay and not a.test:
        ap.error("--replay is test-only and refused without --test; the capture uses --live")
    if a.live and a.test:
        ap.error("--test is only for --replay")
    v = Viewer(a)
    if a.live:
        sys.exit(run_live(a, v))
    v.header(session_prompt())
    v.console.print("[bold magenta]TEST REPLAY of a saved log - not for the video[/]")
    v.feed_replay(a.replay)
    v.consume()
    v.write_events({"mode": "replay-test"})


if __name__ == "__main__":
    main()
