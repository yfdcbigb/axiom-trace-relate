"""Convert a Claude Code `claude -p ... --output-format stream-json --verbose` log into
readable Markdown: prompt, axiomtrace MCP server status at init, every tool call with
its arguments, every tool result (trimmed), the final answer, duration, turns and tool-call/error counts (no cost).

Absolute local paths are stripped: the repository path becomes `<repo>` and the
user's home directory becomes `~` (both with \\, \\\\ and / separators).

  python scripts/claude_code_transcript.py LOG.jsonl [-o OUT.md] [--prompt TEXT |
         --prompt-file FILE] [--repo PATH] [--servers axiomtrace] [--max-result 1500]

The prompt of a headless run is not part of the stream; pass it with --prompt or
--prompt-file (user text messages found in the stream are shown as well).
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Scrubber:
    def __init__(self, repo, home):
        pairs = []
        for path, repl in ((repo, "<repo>"), (home, "~")):
            if not path:
                continue
            p = str(Path(path)).rstrip("\\/")
            variants = {p, p.replace("\\", "/"), p.replace("\\", "\\\\"), p.replace("/", "\\"),
                        p.replace("/", "\\\\")}
            pairs += [(v, repl) for v in variants if v]
        pairs.sort(key=lambda x: -len(x[0]))          # longest (repo) before home
        self.rx = re.compile("|".join(re.escape(v) for v, _ in pairs), re.IGNORECASE) if pairs else None
        self.map = {v.lower(): r for v, r in pairs}

    def __call__(self, text):
        if self.rx is None or not isinstance(text, str):
            return text
        return self.rx.sub(lambda m: self.map[m.group(0).lower()], text)


def trim(text, limit):
    return text if len(text) <= limit else text[:limit] + f"\n... ({len(text) - limit} more characters)"


def result_text(content):
    if isinstance(content, str):
        return content
    parts = []
    for c in content or []:
        if c.get("type") == "text":
            parts.append(c.get("text", ""))
        elif c.get("type") == "tool_reference":
            parts.append(f"[tool] {c.get('tool_name')}")
        else:
            parts.append(json.dumps(c, ensure_ascii=False))
    return "\n".join(parts)


def pretty(text):
    try:
        return json.dumps(json.loads(text), indent=1, ensure_ascii=False)
    except (ValueError, TypeError):
        return text


def fence(text, is_json):
    return ["```json" if is_json else "```", text.replace("```", "`​``"), "```"]


def convert(lines, scrub, servers, max_result, prompt=None):
    events = [json.loads(line) for line in lines if line.strip()]
    out = ["# Claude Code session transcript", ""]
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
    result = next((e for e in reversed(events) if e.get("type") == "result"), {})
    if init:
        out += [f"- Claude Code `{init.get('claude_code_version', '?')}`, model `{init.get('model', '?')}`, "
                f"permission mode `{init.get('permissionMode', '?')}`",
                f"- Working directory: `{scrub(init.get('cwd', '?'))}`", ""]
        mcp = [s for s in init.get("mcp_servers", [])
               if any(s.get("name", "").startswith(p) for p in servers)]
        out += ["## MCP servers at init", "", "| server | status | source |", "|---|---|---|"]
        out += [f"| `{s.get('name')}` | {s.get('status')} | {s.get('source', '')} |" for s in mcp]
        if not mcp:
            out.append("| (none matching " + ", ".join(servers) + ") | | |")
        out.append("")
    if prompt:
        out += ["## Prompt", "", *(["> " + ln for ln in scrub(prompt).strip().splitlines()]), ""]
    out += ["## Turns", ""]
    calls, n = {}, 0
    for e in events:
        t = e.get("type")
        if t not in ("assistant", "user"):
            continue
        content = e.get("message", {}).get("content")
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        for c in content or []:
            ct = c.get("type")
            if t == "assistant" and ct == "text" and c.get("text", "").strip():
                out += ["**Assistant:** " + scrub(c["text"]).strip(), ""]
            elif t == "user" and ct == "text" and c.get("text", "").strip():
                out += ["**User:**", "", *["> " + ln for ln in scrub(c["text"]).strip().splitlines()], ""]
            elif ct == "tool_use":
                n += 1
                calls[c.get("id")] = (n, c.get("name"))
                args = scrub(json.dumps(c.get("input", {}), ensure_ascii=False))
                out += [f"### Call {n}: `{c.get('name')}`", "", f"Arguments: `{args}`", ""]
            elif ct == "tool_result":
                num, name = calls.get(c.get("tool_use_id"), ("?", "?"))
                err = " — **is_error: true**" if c.get("is_error") else ""
                raw = scrub(result_text(c.get("content")))
                shown = pretty(raw)
                text = trim(shown, max_result)
                out += [f"Result of call {num} (`{name}`){err}:", "",
                        *fence(text, shown is not raw), ""]
    out += ["## Final answer", "", scrub(result.get("result", "(no result event)")).strip(), ""]
    if result:
        dur = result.get("duration_ms")
        api = result.get("duration_api_ms")
        out += ["## Run", "",
                f"- Duration: {dur / 1000:.1f} s" + (f" (API {api / 1000:.1f} s)" if api else "")
                if dur is not None else "- Duration: ?",
                f"- Turns: {result.get('num_turns', '?')}; tool calls: {n}; "
                f"errors in tool results: {sum(1 for ln in out if 'is_error: true' in ln)}",
                f"- Outcome: {result.get('subtype', '?')}", ""]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("log")
    ap.add_argument("-o", "--out", help="output .md (default: stdout)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--prompt")
    g.add_argument("--prompt-file")
    ap.add_argument("--repo", default=str(ROOT), help="path replaced by <repo> (default: this repo)")
    ap.add_argument("--servers", nargs="+", default=["axiomtrace"],
                    help="MCP server name prefixes to show at init")
    ap.add_argument("--max-result", type=int, default=1500)
    args = ap.parse_args()
    prompt = args.prompt
    if args.prompt_file:
        prompt = Path(args.prompt_file).read_text(encoding="utf-8")
    scrub = Scrubber(args.repo, os.path.expanduser("~"))
    with open(args.log, encoding="utf-8") as f:
        md = convert(f, scrub, args.servers, args.max_result, prompt)
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"wrote {args.out} ({len(md)} characters)")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(md)


if __name__ == "__main__":
    main()
