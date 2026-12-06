"""Convert a Cursor CLI `cursor-agent -p ... --output-format stream-json` log into
readable Markdown: model, prompt, every tool call (MCP discovery and MCP tool calls)
with its arguments and (trimmed) result, interaction queries, the final answer and
duration. Thinking deltas are left out. Local paths are redacted as in
`scripts/claude_code_transcript.py` (`<repo>`, `~`, plus `<scratch>` for --scratch).

  python scripts/cursor_transcript.py LOG.jsonl [-o OUT.md] [--repo PATH]
         [--scratch PATH] [--max-result 1500]
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from claude_code_transcript import ROOT, Scrubber, trim  # noqa: E402


def mcp_result_text(result):
    if "success" not in result:
        return "REJECTED/ERROR: " + json.dumps(result, ensure_ascii=False)
    content = result["success"].get("content")
    if isinstance(content, str):
        return content
    parts = []
    for c in content or []:
        t = c.get("text")
        parts.append(t.get("text", "") if isinstance(t, dict) else str(t))
    return "\n".join(parts)


def pretty(text):
    try:
        return json.dumps(json.loads(text), indent=1, ensure_ascii=False), "json"
    except (ValueError, TypeError):
        return text, ""


def convert(lines, scrub, max_result):
    out, n, errors, mcp_calls = [], 0, 0, 0
    head, final = {}, None
    for line in lines:
        line = line.strip()
        if not line:
            continue
        d = json.loads(line)
        t, sub = d.get("type"), d.get("subtype")
        if t == "system" and sub == "init":
            head = d
        elif t == "user":
            text = "".join(c.get("text", "") for c in d["message"]["content"])
            out += ["## Prompt", "", "> " + scrub(text), "", "## Turns", ""]
        elif t == "tool_call" and sub == "completed":
            n += 1
            kind = next(k for k in d["tool_call"] if k.endswith("ToolCall"))
            call = d["tool_call"][kind]
            args = dict(call.get("args", {}))
            args.pop("toolCallId", None)
            if kind == "mcpToolCall":
                mcp_calls += 1
                name = f"{args.get('serverIdentifier')} / {args.get('toolName')}"
                shown = args.get("args", {})
            else:
                name, shown = kind, args
            res = call.get("result", {})
            ok = "success" in res
            errors += 0 if ok else 1
            body, lang = pretty(mcp_result_text(res))
            out += [f"### Call {n}: `{name}`" + ("" if ok else " (not successful)"), "",
                    "Arguments: `" + scrub(json.dumps(shown, ensure_ascii=False)) + "`", "",
                    f"Result of call {n}:", "", f"```{lang}", trim(scrub(body), max_result), "```", ""]
        elif t == "interaction_query":
            out += [f"### Interaction query ({sub})", "", "```json",
                    scrub(json.dumps(d.get("query") or d.get("response"), ensure_ascii=False, indent=1)), "```", ""]
        elif t == "result":
            final = d
    top = ["# Cursor CLI session transcript", ""]
    if head:
        top += [f"- Model: `{head.get('model')}`, permission mode `{head.get('permissionMode')}`, "
                f"auth: `{head.get('apiKeySource')}`",
                f"- Working directory: `{scrub(head.get('cwd', ''))}`", ""]
    out = top + out
    if final:
        out += ["## Final answer", "", scrub(final.get("result", "")), "",
                f"Duration {final.get('duration_ms', 0) / 1000:.1f} s; {n} tool calls "
                f"({mcp_calls} MCP tool calls), {errors} not successful.", ""]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("-o", "--out")
    ap.add_argument("--repo", default=str(ROOT))
    ap.add_argument("--scratch")
    ap.add_argument("--max-result", type=int, default=1500)
    a = ap.parse_args()
    scrub = Scrubber(a.repo, os.path.expanduser("~"))
    if a.scratch:
        inner, s = scrub, Scrubber(a.scratch, None)
        scrub = lambda x: inner(s(x).replace("<repo>", "<scratch>")) if isinstance(x, str) else x  # noqa: E731
    with open(a.log, encoding="utf-8") as f:
        md = convert(f, scrub, a.max_result)
    if a.out:
        Path(a.out).write_text(md, encoding="utf-8")
    else:
        sys.stdout.write(md)


if __name__ == "__main__":
    main()
