# Linux reproduction (clean clone)

Run on 2026-12-06 by the author's AI assistant on a Linux VM, from a fresh
`git clone` of the public repository (commit `7d163cf`), with the script
`scripts/linux_check.sh` (included). Raw log: `docs/linux-check-log.txt`.

| | |
|---|---|
| OS | Debian GNU/Linux 13 (trixie), kernel 6.12, x86_64 |
| glibc | 2.41 |
| CPU / RAM | 8 vCPU / 15 GB |
| relate CLI | v1.5.0, installed with `curl -sSfL https://relatedb.ai/install.sh \| bash` (0.9 s; installs to `~/.local/bin`, add it to PATH) |
| Python | 3.11.18 (venv via uv; plain `python -m venv` + `pip install .` also tested: 13 s) |

## Results (wall-clock per command, new process each time, store open included)

| Step | Result | Time |
|---|---|---|
| `git clone` | 38 MB .git, 63 MB store | 2.8 s |
| relate 1: counts | 48,591 / 126 / 1,480 / 922,775 | 2.7 s |
| relate 2: axioms of 2p2e4 | 15, no choice | 2.4 s |
| relate 3: SHORTEST zorn → ax-ac2 | zorn → numth3 → cardeqv → axac3 → ax-ac2 (4 hops) | 2.4 s |
| relate 4: zorn closure in the graph | in_graph 22, stored 22, same_set true | 2.3 s |
| `uv pip install .` | ok | 1.5 s |
| `axiomtrace why zorn ax-ac2` | 4 hops, every hop re-checked | 2.9 s |
| `axiomtrace axioms zorn` | in-graph 22 (4 ms) = stored 22; oracle match | 2.6 s |
| `axiomtrace impact ax-ac2` | 339 theorems (4 ms in the graph) = stored closure | 2.5 s |
| `axiomtrace search ...` first run | ok (downloads the 65 MB model) | 5.4 s |
| `axiomtrace search ...` warm | ok | 3.4 s |
| `axiomtrace constraint-demo --question c01` | ok | 3.3 s |
| `scripts/mcp_demo.py --all` (both MCP servers over stdio) | ok | 8.6 s |
| unit tests | 66 run, OK (1 slow test skipped) | 3.5 s |

## Full rebuild from set.mm on Linux

`PYTHON=.venv/bin/python sh scripts/build_all.sh` in a second fresh clone:
fetch 1 s, parse 6 s, closure 3 s, embed 124 s, load 81 s, verify 14 s — **229 s total**.
The rebuilt store has the same counts (48,591 theorems, 126 axioms, 922,775 USES edges,
1,423 theorems using choice); `verify`: 200/200 random theorems match metamath-exe,
FR-21 graph cross-check 100/100. (Parquet file names differ from the committed store,
as expected for a new build.)

## Not verified here

- macOS: covered only by the GitHub Actions workflow (see the README badge).
- Claude Desktop has no Linux build; the Claude Code MCP host was verified on Windows only.
