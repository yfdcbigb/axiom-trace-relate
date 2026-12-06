# Video script — Axiom Trace (planned 1:53, limit 2:00)

**Subtitles only** — no voiceover, no music, no audio track. Every shot is live output of
the project, captured and cut by `video/record_all.ps1` (see `video/README.md`); the plan
and the subtitle texts live in `video/segments.json`, the timing rule in `video/timing.py`,
commands in `docs/demo-commands.txt` in the same order. Every number on screen is checked
against `README.md`, `eval/results.md` and `validation/report.md` by
`video/tests/test_video.py`.

Demo theorem: **`zorn`** (Zorn's lemma) — a clean 4-hop chain to `ax-ac2`, its Metamath
page lists `ax-ac2`, and search shows choice-free look-alikes (`zorng`). (Checked
alternatives: `lbsex` is 2 hops, `weth`/`numth3`/`ac5` 3 hops, `ttukey` 4 hops; 5–6 hop
theorems such as `ufileu` or `alephreg` are less recognisable.)

## Timing rule

Each segment shows one subtitle for its whole length. Terminal shot = typing + the
command's runtime (waits while the store opens played at 4x) + a reading hold of
max(1.5 s, words / 2.5 + 0.6 s) on the finished output; card = max(4 s, reading hold) +
0.4 s. Times below are the plan (`python video/timing.py`); the real cut follows the
captured runtimes.

## Segments

| Time | Screen | Command (typed exactly) | On-screen numbers (real) | Subtitle |
|---|---|---|---|---|
| 0:00–0:06 | Title card | — | "Which axioms does this theorem really need?" · `set.mm @ e8e6354` · 48,591 theorems · 126 axioms | Metamath machine-checks every proof. But which axioms does a theorem really rest on? |
| 0:06–0:19 | Terminal | `relate --read-only --database data/axiomtrace "RETURN COUNT { (:Theorem) } AS theorems, COUNT { (:Axiom) } AS axioms, COUNT { ()-[:USES]->() } AS uses_edges"` | theorems 48591 · axioms 126 · uses_edges 922775 | One Relate graph store in the repo. The relate CLI opens it: no Python needed. |
| 0:19–0:30 | Terminal | `axiomtrace search "Zorn's lemma: every chain has an upper bound, so there is a maximal element" --k 5` | top 3: `zorng` (choice: no), `zorn` (choice: **yes**), `zorn2` (choice: **yes**) | Plain-English search finds Zorn's lemma. Look-alikes differ: zorng needs no choice, zorn does. |
| 0:30–0:40 | Terminal | `axiomtrace why zorn ax-ac2` | `zorn -> numth3 -> cardeqv -> axac3 -> ax-ac2`: **4 hops**, each hop re-checked as a USES edge, one URL per hop | Where does choice come in? The graph gives the path: zorn to ax-ac2 in 4 proof steps. |
| 0:40–0:44 | Image card | — (`docs/img/zorn-ax-ac2-chain.png`, rendered from the store by `scripts/render_chain_png.py`) | the same 4-hop chain as boxes and arrows | The same chain, drawn from the store. |
| 0:44–0:55 | Terminal | `axiomtrace axioms zorn` | **`in-graph: 22 axioms (6–10 ms) = stored: 22 (match)`** (quantified path pattern `-[:USES]->+`, live); oracle line: all 48,591 compared. The 45 s all-theorem `verify --in-graph` is *not* shown. | Recomputed live in the graph by one path query: 22 axioms, equal to the stored set. |
| 0:55–1:03 | Terminal | `axiomtrace impact ax-ac2 --limit 5 --sections 3` | **339 theorems depend on ax-ac2**, computed in the graph (8–15 ms); stored closure 339 (match); top dependents `numth3`, `ac6`, `dimval` | The reverse: 339 theorems depend on ax-ac2, found in milliseconds. |
| 1:03–1:25 | Terminal: live Claude Code (headless) | `python video/mcp_viewer.py --live` | prompt of `docs/claude-code-session.md`; tool calls (`why_axiom` / `axiom_footprint`, Cypher on the native server, `validation_status`) and the answer, streamed live | A real AI host: Claude Code calls the axiomtrace MCP tools and gets the same chain, with evidence. |
| 1:25–1:35 | Terminal | `axiomtrace constraint-demo` | bottom line: **"search only: 29/100 use a choice axiom · search + graph filter: 0/100"** (vector, 10 questions) | 10 questions asking for 'without choice': search alone, 29/100 hits use choice. With the graph filter: 0/100. |
| 1:35–1:46 | Terminal | `axiomtrace verify --stratified --no-checks --skip-graph` | `axMatch 500`, `dfMatch 500` of 500 (`validation/report.md`: full run 48,591/48,591) | Ground truth is Metamath's own program: 500 sampled theorems match here, all 48,591 in the full run. |
| 1:46–1:53 | End card | — | Vector search recall@10 57% · hybrid 47% (30 questions, trend only; `eval/results.md`) · `github.com/yfdcbigb/axiom-trace-relate` · "No API key needed" | Search recall is modest; the graph answers are exact and checked. No API key needed. |

Notes on the numbers:
- Spec 11 asked for the *hybrid* recall@10 on the end card. The measured best mode is vector
  (57%); hybrid is 47%. Both are shown rather than only the better one.
- The ms figures of `axioms` and `impact` vary per run (README: 9–10 ms and 8 ms; seen
  6 ms and 15 ms); the subtitles therefore say "in milliseconds", not a number.
- `verify --stratified` (200 random + 100 choice + 100 mathbox + 100 deepest, seed
  20261207) needs `build/` from `scripts/build_all` (present on the development PC). From a
  fresh clone use the store-only `(:Check)` query in `docs/demo-commands.txt`.
- The FR-36 line is computed live (vector mode, ~3 s for the 10 questions after model
  load) and equals `eval/results.md` (29/100 → 0/100). Its limits are in the README
  ("without choice" section): 10 AI-written questions, small sample.
- Dropped for time (still in `docs/demo-commands.txt` as comments): `axiomtrace alt zorn`
  and the live Metamath web-page check (`video/web_check.py`).

## MCP segment

Recorded live by `video/mcp_viewer.py --live` inside the capture: a headless
`claude -p "<prompt>" --allowedTools <the 8 axiomtrace tools> --output-format stream-json`
with both servers of `docs/mcp-hosts.md` in a temporary `.mcp.json`; the viewer renders
the stream as it arrives and saves it as `mcp_live.jsonl`. Only the waits for Claude Code
(gaps ≥ 0.8 s) are shortened. Prompt (from `docs/claude-code-session.md`):

> Using the axiomtrace-plus MCP tools: does Zorn's lemma (set.mm label `zorn`) use the axiom of choice? Show the proof path to the choice axiom with a link for every step, and say whether this answer was checked against metamath-exe.

Expected content (identical to `axiomtrace axioms zorn --json`): `"answer": "yes"`,
`"choice_axioms": ["ax-ac2"]`, `"axiom_count": 22`, chain
`zorn → numth3 → cardeqv → axac3 → ax-ac2` with a URL per hop,
`"evidence": {"chain_each_hop_in_proof": true, "oracle_match": "match", ...}`.
The answer wording differs between runs; it is never edited. If a run fails
(`assemble.py` warns on a non-live or failed MCP run), re-capture.

## Recording checklist

- [ ] `python -m unittest discover -s video\tests` OK; `python video\timing.py` ≤ 115 s.
- [ ] Notifications off; PC unlocked; nobody touches it for ~5 minutes (`video/README.md`).
- [ ] The `-Repo` checkout has `.venv`, `data\axiomtrace` and `build\` in their committed state.
- [ ] No API keys, tokens, `.env` files or account e-mails visible (the viewer scrubs the
      repository path and home directory).
- [ ] After assembly: watch the mp4 once; check `axiom-trace-demo.report.json` for warnings
      (duration, exit codes, MCP run, audio streams = 0).
- [ ] Upload with `axiom-trace-demo.srt` as caption track; description from
      `docs/video-description.md`; public or unlisted, no login needed to view.
