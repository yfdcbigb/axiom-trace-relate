# Phase C notes: README, FR-36 on screen, video script

Measured on the development PC (Windows 10, Python 3.11.9, relate CLI 1.5.0) on
2026-12-05 (UTC+8). No search tuning, no store rebuild: every Phase A/B number is
unchanged, so `docs/phaseB-notes.md`, `eval/results.md`, `validation/report.md` and
`data/meta.json` were not modified.

## What was added

| Piece | File(s) | Notes |
|---|---|---|
| README | `README.md` | Replaces the stub; spec 13's 11-section outline; capability → command → output table; FR-43 commands; G2 in-graph check; results with file pointers; FR-36 section with limits; MCP (hosts marked UNVERIFIED); disclosures; license (set.mm header: CC0 1.0 public-domain dedication). |
| FR-36 command | `axiomtrace/constraint.py`, `axiomtrace/cli.py` (`constraint-demo`) | Runs the 10 `eval/constraint_questions.jsonl` questions live: search only vs search + `usesChoice = false`; each result's choice mark comes from a separate `MATCH` on the store, not from the search row. Options `--mode` (default vector), `--question cNN` (top k side by side), `--k`, `--without <ax>`, `--json`. No cached eval data is used. |
| Tests | `tests/test_search.py` | +2 tests (tiny store: filter removes all violations in all 3 modes, summary line format; constraint file has c01–c10). 51 tests total, all pass. |
| Video | `docs/video-script.md`, `docs/demo-commands.txt` | Spec 11 timings, demo theorem `zorn`; MCP segment scripted for the user to record. |

## Commands run and measured outputs

- `axiomtrace constraint-demo --mode {fulltext,vector,hybrid} --json`: search only
  33/100, 29/100, 32/100 choice-using results; with the graph filter 0/100 in every mode;
  10/10 questions with ≥ 1 violation; expected choice-free label found 2/2, 5/5, 4/5 (of 6)
  — identical to `eval/results.md`. Time for 10 questions: vector 2.6 s, full-text 23.1 s,
  hybrid 24.3 s (two ~1.1 s SEARCHes per question).
- Fresh clone from GitHub (commit `76c6452`) into `%TEMP%`, Phase C code copied over:
  clone 6.1 s, venv 12.0 s, `pip install .` 69.4 s (pip cache warm), `stats` 6.1 s,
  `why zorn ax-ac2` 4.6 s, first `search` 12.5 s (model download ~3 s), second 6.2 s,
  `constraint-demo` 7.0 s (29/100 → 0/100), `axioms 2p2e4 --json` 4.6 s, unit tests
  51 OK. `git status` after the run showed only the copied files (no tracked file changed).
- FR-43 relate commands on the clone (~3.9–4.7 s each): 48,591 / 126 / 1,480 / 922,775;
  `2p2e4` 15 axioms, no choice; `zorn → numth3 → cardeqv → axac3 → ax-ac2`, 4 hops.
- G2 query (zorn vs all 126 axioms): agree 126/126, reachable 22 = stored 22.
- `relate info`: 65,298,298 bytes, 52,364 nodes, 975,116 relationships, 5 indexes.
- `axiomtrace verify --stratified --no-checks --skip-graph`: 500/500 ax and df, 3.8 s,
  no tracked file changed.
- `docs/demo-commands.txt`: all 9 command lines exit 0 (durations in the file);
  `python scripts/mcp_demo.py --wrapper --no-save` exit 0 in 11.1 s.
- `https://us.metamath.org/mpeuni/zorn.html` (fetched 2026-12-05): "This proof depends on
  axioms:" lists 22 axioms including `ax-ac2`, the same 22 as the store.
- Demo theorem choice: hops to `ax-ac2` — `zorn` 4, `ttukey` 4, `weth`/`numth3`/`ac5` 3,
  `lbsex`/`ptcmp` 2. `zorn` chosen (well known, clean chain, `alt zorn` → `zorng` 0.9906,
  `zorn2g` 0.9203, both choice-free). Search phrasing "Zorn's lemma: every chain has an
  upper bound, so there is a maximal element" returns `zorng` (no), `zorn` (yes), `zorn2` (yes).

## Left for the user

- Review the 30 + 10 AI-written evaluation questions (spec 16).
- Record the video; the MCP segment (0:55–1:15) needs a real Claude Code session —
  Claude Code is now verified headless (see the end of this file); Claude Desktop and
  Cursor are still untested (README marks them UNVERIFIED).
- Telemetry decision for the relate CLI (unchanged; README only states the notice
  exists and how to turn it off).
- Optional: a `NOTICE` file (spec 13); attributions are in README §11 for now. The
  embedding model's license (MIT per its model card) was not re-checked here.
- Spec 19 G9 `scripts/check_clean_clone.ps1` was not added; the fresh-clone run above
  was done by hand and its timings are in README §4.
- Commit and push (not done by the AI).

## MCP host bug: parallel tool calls broke the wrapper (fixed)

- **Seen in:** a headless Claude Code session (`claude -p`, stream-json log) with both
  servers in a project `.mcp.json`. The host sent `why_axiom`, `axiom_footprint` and
  `alternatives_without` in parallel; only `why_axiom` succeeded, the others returned
  "Error executing tool <name>" (no detail), and every later wrapper call failed too,
  even one at a time. `scripts/mcp_demo.py` (one call at a time) had not shown it.
- **Root cause:** a Relate connection is thread-affine (DB-API `threadsafety = 1`:
  `ProgrammingError: Relate connection ... Create the connection on the thread that
  uses it`). The wrapper opened one connection lazily inside `anyio.to_thread` and
  reused it from whatever pool thread ran the next call. Sequential calls happened to
  reuse the same idle thread; parallel calls spawned more threads, and from then on
  calls landed on threads that did not own the connection. The SDK hides unexpected
  exceptions, hence the bare error text. (The arguments the host sent were valid;
  none of the failures was a schema error.)
- **Fix (`axiomtrace/mcp_server.py`):** `StorePool` — a dedicated store thread opens
  its own read-only connection and runs every call from a FIFO queue. The 10 s
  timeout counts only a call's execution; on timeout the call returns an error at
  once, that thread is retired (finishes its query, closes its connection) and a new
  thread with a fresh connection takes over the queue, so nothing is left half-used.
  The store is opened at startup (~3.7 s) and the embedding model is preloaded in a
  background thread (1.4 s; `embed.get_model` is now thread-safe); query embedding
  runs off the store thread. Queue wait (≤ 60 s) and first model load (≤ 120 s) have
  their own budgets. Errors come back as tool errors with a one-line reason, paths
  stripped; tracebacks go to stderr.
- **Stress (`python scripts/mcp_stress.py`, wrapper launched like the host:
  `.venv\Scripts\axiomtrace-mcp.exe --store data/axiomtrace`, `AXIOMTRACE_HOME` set;
  8 calls per round incl. the host's exact argument shapes):**
  before the fix concurrent 1/24 ok, sequential 0/8 ok; after the fix concurrent
  24/24, sequential 8/8, bad-argument calls 3/3 clear errors with the server still
  answering. Round 1 max 5.3 s (store open and model load at startup), rounds 2–3
  max 1.31 s (filtered hybrid search), sequential max 1.17 s.
- **Other checks:** 54 unit tests OK (3 new: concurrent calls with a check that the
  connection is only used on its own thread, timeout recovery, fast clear error when
  the store cannot open); `python scripts/mcp_demo.py --all` exit 0, output unchanged
  apart from timings, so `docs/mcp-session.md` was not regenerated.
- **Also added:** `scripts/claude_code_transcript.py` (stream-json log → Markdown, repo
  path → `<repo>`, home → `~`); `claude mcp add` syntax fixed in README and
  `docs/mcp-hosts.md`; `.mcp.json` git-ignored. Claude Code stayed UNVERIFIED until the
  host session was re-run (see below).

**Host verification (2026-12-05, Windows 10, Claude Code 2.1.336, headless `claude -p`, both servers, only the 8 axiomtrace tools allowed):** 9 tool calls (why_axiom, alternatives_without, validation_status in parallel; axiom_footprint; native get_schema + read_cypher SHORTEST), 0 errors, 18.9 s — README and `docs/mcp-hosts.md` now mark Claude Code VERIFIED.
Answers: zorn → numth3 → cardeqv → axac3 → ax-ac2 (4 hops), same chain from native read_cypher; alternative zorng (no choice, 21 axioms); oracle match 48,591/48,591. Transcript: `docs/claude-code-session.md`.
Not tested: interactive approval prompt for project servers, Linux/macOS paths; Claude Desktop and Cursor remain UNVERIFIED.
