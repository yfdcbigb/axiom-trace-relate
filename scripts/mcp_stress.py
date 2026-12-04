"""Stress test for the `axiomtrace-mcp` wrapper: concurrent + sequential tool calls.

Launches the wrapper exactly like a host's project `.mcp.json` does
(`.venv/Scripts/axiomtrace-mcp.exe --store data/axiomtrace` with AXIOMTRACE_HOME set),
then fires the six tools concurrently (asyncio.gather, several rounds) and
sequentially, including the exact argument shapes a Claude Code host session sent.
Prints per-call ok/error with the full error text; the wrapper's stderr goes to a
log file (default: %TEMP%/axiomtrace-mcp-stress.log) so tracebacks can be read.

  python scripts/mcp_stress.py [--exe PATH] [--rounds 3] [--stderr FILE]
Exit code 0 only if every call succeeded.
"""
import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent
STORE = "data/axiomtrace"

# the six tools, with the argument shapes seen in the real host session
CALLS = [
    ("why_axiom", {"label": "zorn", "axiom": "ax-ac2"}),
    ("axiom_footprint", {"label": "zorn"}),
    ("alternatives_without", {"label": "zorn"}),
    ("alternatives_without", {"label": "zorn", "k": 5, "axiom": "choice"}),
    ("validation_status", {}),
    ("search_theorems", {"query": "Zorn's lemma: a partial order where every chain has an upper "
                                  "bound has a maximal element", "without_axiom": "choice", "k": 5,
                         "mode": "hybrid"}),
    ("search_theorems", {"query": "every vector space has a basis", "k": 5}),
    ("compare_footprints", {"a": "canth", "b": "fta"}),
]
# argument errors must come back as clear tool errors (and not break later calls)
BAD_CALLS = [
    ("search_theorems", {"query": "basis", "mode": "semantic"}),
    ("axiom_footprint", {"label": "no-such-label"}),
    ("why_axiom", {"label": "zorn"}),
]


def default_exe():
    win = ROOT / ".venv" / "Scripts" / "axiomtrace-mcp.exe"
    return str(win if win.exists() else ROOT / ".venv" / "bin" / "axiomtrace-mcp")


def text_of(res):
    return "\n".join(getattr(c, "text", str(c)) for c in res.content)


def is_error(res):
    if getattr(res, "isError", getattr(res, "is_error", False)):
        return True
    try:
        return "error" in json.loads(text_of(res))
    except (ValueError, TypeError):
        return False


async def one(s, tool, args, tag):
    t0 = time.perf_counter()
    try:
        res = await s.call_tool(tool, args)
        err, text = is_error(res), text_of(res)
    except Exception as e:  # transport / protocol failure
        err, text = True, f"{type(e).__name__}: {e}"
    secs = time.perf_counter() - t0
    shown = text if err else text[:100].replace("\n", " ") + ("..." if len(text) > 100 else "")
    print(f"  [{tag}] {'ERROR' if err else 'ok   '} {secs:6.2f}s {tool}"
          f"({json.dumps(args, ensure_ascii=False)[:70]}) -> {shown}", flush=True)
    return not err, secs


async def run(exe, rounds, errlog_path):
    env = {**os.environ, "AXIOMTRACE_HOME": str(ROOT)}
    params = StdioServerParameters(command=exe, args=["--store", STORE], env=env, cwd=str(ROOT))
    stats = {"concurrent": [0, 0], "sequential": [0, 0], "bad_args": [0, 0]}
    times = []
    with open(errlog_path, "w", encoding="utf-8") as errlog:
        async with stdio_client(params, errlog=errlog) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                for i in range(rounds):
                    print(f"== concurrent round {i + 1}: {len(CALLS)} calls via asyncio.gather")
                    res = await asyncio.gather(*(one(s, t, a, f"c{i + 1}") for t, a in CALLS))
                    stats["concurrent"][0] += sum(ok for ok, _ in res)
                    stats["concurrent"][1] += len(res)
                    times += [t for _, t in res]
                print("== bad arguments (each must be a clear error; the server must survive)")
                for t, a in BAD_CALLS:
                    ok, _ = await one(s, t, a, "bad")
                    stats["bad_args"][0] += (not ok)
                    stats["bad_args"][1] += 1
                print("== sequential round")
                for t, a in CALLS:
                    ok, secs = await one(s, t, a, "seq")
                    stats["sequential"][0] += ok
                    stats["sequential"][1] += 1
                    times.append(secs)
    print("\n== summary")
    for k, (good, n) in stats.items():
        label = "clear errors" if k == "bad_args" else "ok"
        print(f"  {k:<11} {good}/{n} {label}")
    print(f"  max call time {max(times):.2f}s; wrapper stderr: {errlog_path}")
    return all(g == n for g, n in stats.values())


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--exe", default=default_exe())
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--stderr", default=os.path.join(tempfile.gettempdir(),
                                                     "axiomtrace-mcp-stress.log"))
    args = ap.parse_args()
    ok = asyncio.run(run(args.exe, args.rounds, args.stderr))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
