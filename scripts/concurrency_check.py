"""Go/No-Go step 5(d), spec 6.3: can several read-only processes open the
directory store data/axiomtrace at the same time?

While BOTH MCP servers hold the store open (native `relate serve --mcp stdio
--read-only` and the wrapper `python -m axiomtrace.mcp_server`), this script
  1. calls a tool on each server,
  2. starts two Python processes that open the store read-only, query it and keep it
     open for HOLD_S seconds, overlapping each other,
  3. runs the relate CLI read-only against the store,
  4. calls a tool on each server again (still alive and answering?).
Results are printed and stored in data/meta.json under `concurrency`.
"""
import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from mcp_demo import relate_exe, server_params  # noqa: E402
from axiomtrace.meta import update_meta  # noqa: E402

HOLD_S = 4
READER = (
    "import relate, sys, time\n"
    "t0 = time.perf_counter()\n"
    "c = relate.connect(sys.argv[1], read_only=True)\n"
    "n = c.execute('MATCH (t:Theorem) WHERE t.usesChoice RETURN count(t) AS n').fetchall()[0]['n']\n"
    "opened = time.perf_counter() - t0\n"
    "time.sleep(float(sys.argv[2]))\n"
    "n2 = c.execute('MATCH (t:Theorem {label: \"zorn\"}) RETURN t.axiomCount AS n').fetchall()[0]['n']\n"
    "c.close()\n"
    "print(f'{n} {n2} {opened:.2f}')\n")


def text_of(res):
    return "\n".join(getattr(c, "text", str(c)) for c in res.content)


async def main():
    store = str(ROOT / "data" / "axiomtrace")
    out = {}
    pn, _ = server_params("native")
    pw, _ = server_params("wrapper")
    devnull = open(subprocess.os.devnull, "w")
    async with stdio_client(pn, errlog=devnull) as sn, stdio_client(pw, errlog=devnull) as sw:
        async with ClientSession(sn[0], sn[1]) as native, ClientSession(sw[0], sw[1]) as wrapper:
            await native.initialize()
            await wrapper.initialize()
            r1 = await native.call_tool("read_cypher", {"statement":
                                        "MATCH (t:Theorem) RETURN count(t) AS n"})
            r2 = await wrapper.call_tool("axiom_footprint", {"label": "zorn"})
            out["nativeBefore"] = '"n":48591' in text_of(r1).replace(" ", "")
            out["wrapperBefore"] = '"answer": "yes"' in text_of(r2)

            procs = [subprocess.Popen([sys.executable, "-c", READER, store, str(HOLD_S)],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                     for _ in range(2)]
            t0 = time.perf_counter()
            # while both Python readers hold the store: relate CLI + both servers
            await asyncio.sleep(2.5)
            cli = subprocess.run([relate_exe(), "--read-only", "-d", store, "--json",
                                  "MATCH (t:Theorem) RETURN count(t) AS n"],
                                 capture_output=True, text=True, timeout=60)
            out["relateCli"] = {"exit": cli.returncode, "ok": '"n":48591' in cli.stdout}
            r3 = await native.call_tool("read_cypher", {"statement":
                                        "MATCH (t:Theorem {label: 'zorn'}) RETURN t.usesChoice AS c"})
            r4 = await wrapper.call_tool("why_axiom", {"label": "zorn", "axiom": "ax-ac2"})
            readers = []
            for p in procs:
                so, se = p.communicate(timeout=120)
                readers.append({"exit": p.returncode, "stdout": so.strip(),
                                "stderr": se.strip()[-300:]})
            out["pythonReaders"] = readers
            out["readersWallSeconds"] = round(time.perf_counter() - t0, 1)
            out["nativeDuring"] = not getattr(r3, "isError", False) and "true" in text_of(r3)
            out["wrapperDuring"] = '"answer": "yes"' in text_of(r4)
    out["allOk"] = (out["nativeBefore"] and out["wrapperBefore"] and out["nativeDuring"]
                    and out["wrapperDuring"] and out["relateCli"]["ok"]
                    and all(r["exit"] == 0 for r in readers))
    out["setup"] = ("native relate serve --mcp stdio --read-only + axiomtrace-mcp wrapper open; "
                    f"2 Python read-only processes holding the store {HOLD_S} s each (overlapping); "
                    "relate CLI --read-only query during the overlap")
    print(json.dumps(out, indent=1))
    update_meta(concurrency=out)


if __name__ == "__main__":
    asyncio.run(main())
