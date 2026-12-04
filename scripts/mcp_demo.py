"""FR-51: scripted MCP client (no API key, no LLM) for Axiom Trace.

  python scripts/mcp_demo.py             native server:  relate serve --database data/axiomtrace
                                         --mcp stdio --read-only  (tools get_schema, read_cypher)
  python scripts/mcp_demo.py --wrapper   thin wrapper:   python -m axiomtrace.mcp_server
  python scripts/mcp_demo.py --all       both

Uses the official Python `mcp` SDK client over stdio, lists the tools, asks the
spec 10.5 questions, prints each call and its result, and writes a readable
transcript to docs/mcp-session.md (native section first, wrapper section after
it; re-running a mode replaces only its own section).
"""
import argparse
import asyncio
import json
import os
import shutil
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent
STORE = "data/axiomtrace"
SESSION = ROOT / "docs" / "mcp-session.md"
MAX_SHOW = 2500
MARK = {"native": "<!-- native-begin -->", "wrapper": "<!-- wrapper-begin -->"}

NATIVE_STEPS = [
    ("Schema discovery (an assistant starts here)", "get_schema", {"sample_size": 200}),
    ("A2: Which axioms does 2+2=4 (`2p2e4`) rest on?", "read_cypher", {"statement":
        "MATCH (t:Theorem {label: '2p2e4'}) RETURN t.axiomCount AS axioms, t.defCount AS definitions, "
        "t.axioms AS axiomList, t.url AS url"}),
    ("Which axioms does Zorn's lemma (`zorn`) use, and does it use choice?", "read_cypher", {"statement":
        "MATCH (t:Theorem {label: 'zorn'}) RETURN t.usesChoice AS usesChoice, t.choiceAxioms AS choiceAxioms, "
        "t.axiomCount AS axiomCount, t.axioms AS axioms"}),
    ("The proof chain from `zorn` to `ax-ac2` (SHORTEST 1 over USES)", "read_cypher", {"statement":
        "MATCH p = SHORTEST 1 (t:Theorem {label: 'zorn'})-[:USES]->+(a:Axiom {label: 'ax-ac2'}) "
        "RETURN [n IN nodes(p) | n.label] AS chain, length(p) AS hops"}),
    ("How many theorems use a choice axiom (ax-ac, ax-ac2, ax-cc, ax-dc)?", "read_cypher", {"statement":
        "MATCH (t:Theorem) RETURN count(t) AS theorems, "
        "count(CASE WHEN t.usesChoice THEN 1 END) AS usingChoice"}),
    ("A5: How many theorems depend on `ax-groth`, and in which sections?", "read_cypher", {"statement":
        "MATCH (t:Theorem) WHERE 'ax-groth' IN t.axioms MATCH (t)-[:IN_SECTION]->(s:Section) "
        "RETURN s.title AS section, count(t) AS theorems ORDER BY theorems DESC, section LIMIT 10"}),
    ("Keyword search through the native server (full-text SEARCH)", "read_cypher", {"statement":
        "MATCH (t:Theorem) SEARCH t IN (FULLTEXT INDEX theorem_text FOR $q LIMIT 5) SCORE AS s "
        "RETURN t.label AS label, round(s, 3) AS score, t.usesChoice AS usesChoice",
        "parameters": {"q": "vector space basis"}}),
    ("Validation: oracle checks stored in the graph", "read_cypher", {"statement":
        "MATCH (c:Check) RETURN c.oracle AS oracle, c.match AS match, count(*) AS n"}),
    ("Safety: a write statement sent to read_cypher must be refused", "read_cypher", {"statement":
        "CREATE (x:Note {text: 'should not be written'}) RETURN x"}),
    ("Safety: a write hidden behind MATCH (MATCH ... SET) must be refused", "read_cypher", {"statement":
        "MATCH (t:Theorem {label: 'zorn'}) SET t.text = 'overwritten' RETURN t.label"}),
    ("Safety: a schema (DDL) statement must be refused", "read_cypher", {"statement":
        "CREATE INDEX evil IF NOT EXISTS FOR (t:Theorem) ON (t.text)"}),
]

WRAPPER_STEPS = [
    ("A1 (step 1): find the theorem 'every vector space has a basis'", "search_theorems",
     {"query": "every vector space has a basis", "k": 5}),
    ("A1 (step 2): does `lbsex` use the axiom of choice? Show the proof path", "why_axiom",
     {"label": "lbsex", "axiom": "ax-ac2"}),
    ("A2: Which axioms does `2p2e4` rest on?", "axiom_footprint", {"label": "2p2e4"}),
    ("Verifiable answer for `zorn`", "axiom_footprint", {"label": "zorn"}),
    ("A3: Find a Zorn-type lemma that does not need choice", "alternatives_without",
     {"label": "zorn", "axiom": "choice", "k": 5}),
    ("A4: Compare the axiom footprints of `canth` and `fta`", "compare_footprints",
     {"a": "canth", "b": "fta"}),
    ("Search with a graph filter: Tychonoff without choice", "search_theorems",
     {"query": "product of compact spaces is compact", "k": 5, "without_axiom": "choice"}),
    ("Validation status", "validation_status", {}),
    ("Hostile input: special characters in a full-text query", "search_theorems",
     {"query": "x^2 ~ \"power set\" (a:b) \\ AND", "k": 3, "mode": "fulltext"}),
]


def relate_exe():
    exe = shutil.which("relate")
    default = os.path.expanduser("~/AppData/Local/Programs/relate/relate.exe")
    return exe or (default if os.path.exists(default) else "relate")


def server_params(mode):
    if mode == "native":
        return (StdioServerParameters(command=relate_exe(), cwd=str(ROOT),
                                      args=["serve", "--database", STORE, "--mcp", "stdio", "--read-only"]),
                f"relate serve --database {STORE} --mcp stdio --read-only")
    return (StdioServerParameters(command=sys.executable, cwd=str(ROOT),
                                  args=["-m", "axiomtrace.mcp_server", "--store", STORE]),
            f"python -m axiomtrace.mcp_server --store {STORE}")


def text_of(result):
    parts = [getattr(c, "text", str(c)) for c in result.content]
    return "\n".join(parts)


def pretty(text):
    try:
        return json.dumps(json.loads(text), indent=1, ensure_ascii=False)
    except ValueError:
        return text


def is_error(result):
    return bool(getattr(result, "isError", getattr(result, "is_error", False)))


async def run(mode):
    params, cmd = server_params(mode)
    steps = NATIVE_STEPS if mode == "native" else WRAPPER_STEPS
    log = []
    async with stdio_client(params, errlog=open(os.devnull, "w")) as streams:
        async with ClientSession(streams[0], streams[1]) as s:
            t0 = time.perf_counter()
            init = await s.initialize()
            info = getattr(init, "serverInfo", None) or getattr(init, "server_info", None)
            tools = (await s.list_tools()).tools
            log.append({"kind": "init", "server": f"{info.name} {info.version}", "command": cmd,
                        "seconds": round(time.perf_counter() - t0, 2),
                        "tools": [(t.name, (t.description or "").split(". ")[0]) for t in tools]})
            print(f"== {mode}: {cmd}\n   server {info.name} {info.version}; tools: "
                  + ", ".join(t.name for t in tools))
            for title, tool, args in steps:
                t1 = time.perf_counter()
                res = await s.call_tool(tool, args)
                secs = round(time.perf_counter() - t1, 2)
                out = text_of(res)
                log.append({"kind": "call", "title": title, "tool": tool, "args": args,
                            "error": is_error(res), "seconds": secs, "result": out})
                print(f"\n-- {title}\n   {tool}({json.dumps(args, ensure_ascii=False)})  "
                      f"[{secs} s{', ERROR' if is_error(res) else ''}]")
                print("   " + pretty(out)[:1200].replace("\n", "\n   "))
    return log


def render(mode, log):
    init = log[0]
    title = ("Layer 1: native `relate serve --mcp stdio --read-only`" if mode == "native"
             else "Layer 2: thin wrapper `axiomtrace-mcp`")
    lines = [MARK[mode], f"## {title}", "",
             f"- Command: `{init['command']}`",
             f"- Server: `{init['server']}`; initialize + list_tools: {init['seconds']} s",
             "- Tools exposed: " + ", ".join(f"`{n}`" for n, _ in init["tools"]), ""]
    if mode == "native":
        names = [n for n, _ in init["tools"]]
        lines += [f"- `write_cypher` exposed: **{'write_cypher' in names}** (read-only mode)", ""]
    for e in log[1:]:
        shown = pretty(e["result"])
        if len(shown) > MAX_SHOW:
            shown = shown[:MAX_SHOW] + f"\n... ({len(shown) - MAX_SHOW} more characters)"
        lines += [f"### {e['title']}", "",
                  f"Call: `{e['tool']}` {json.dumps(e['args'], ensure_ascii=False)}  "
                  f"— {e['seconds']} s{' — **isError: true**' if e['error'] else ''}", "",
                  "```json" if shown.lstrip().startswith(("{", "[")) else "```", shown, "```", ""]
    return "\n".join(lines) + "\n"


def write_session(mode, log):
    head = ["# Axiom Trace — MCP session transcript", "",
            "Generated by `python scripts/mcp_demo.py --all` (official Python `mcp` SDK client over "
            "stdio, no API key, no LLM). Every result below is the server's real output; long "
            "results are truncated for reading.", ""]
    sections = {}
    if SESSION.exists():
        text = SESSION.read_text(encoding="utf-8")
        for m in ("native", "wrapper"):
            if MARK[m] in text:
                start = text.index(MARK[m])
                other = [text.index(MARK[o]) for o in MARK if o != m and MARK[o] in text
                         and text.index(MARK[o]) > start]
                sections[m] = text[start:min(other) if other else len(text)]
    sections[mode] = render(mode, log)
    body = "\n".join(sections[m] for m in ("native", "wrapper") if m in sections)
    SESSION.write_text("\n".join(head) + "\n" + body, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--wrapper", action="store_true")
    g.add_argument("--all", action="store_true")
    ap.add_argument("--no-save", action="store_true", help="do not write docs/mcp-session.md")
    args = ap.parse_args()
    modes = ["native", "wrapper"] if args.all else ["wrapper"] if args.wrapper else ["native"]
    for mode in modes:
        log = asyncio.run(run(mode))
        if not args.no_save:
            write_session(mode, log)
    if not args.no_save:
        print(f"\ntranscript: {SESSION.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
