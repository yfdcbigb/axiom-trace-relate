# Video script — Axiom Trace (target 1:45)

Follows spec section 11. Every on-screen number below was measured on the
development PC on 2026-12-05 and points to a file; commands are in
`docs/demo-commands.txt` in the same order. Demo theorem: **`zorn`** (Zorn's
lemma) — chosen because it gives a clean 4-hop chain to `ax-ac2`, its Metamath
page lists `ax-ac2`, and `alt zorn` returns the choice-free versions `zorng` and
`zorn2g` at the top. (Checked alternatives: `lbsex` is 2 hops, `weth`/`numth3`/`ac5`
3 hops, `ttukey` 4 hops; 5–6 hop theorems such as `ufileu` or `alephreg` are less
recognisable.)

## Segments

| Time | Screen | Command (type exactly) | On-screen numbers (real) | Subtitle (English) |
|---|---|---|---|---|
| 0:00–0:10 | Title card | — | "Which axioms does this theorem really need?" · `set.mm @ e8e6354` · 48,591 theorems · 126 axioms (`validation/report.md`) | Metamath: every proof is machine-checked. But which axioms does a theorem really rest on? |
| 0:10–0:20 | Terminal | `relate --read-only --database data/axiomtrace "RETURN COUNT { (:Theorem) } AS theorems, COUNT { (:Axiom) } AS axioms, COUNT { ()-[:USES]->() } AS uses_edges"` | theorems 48591 · axioms 126 · uses_edges 922775 (4.9 s wall) | One Relate store in the repo. You can open it yourself — no Python needed. |
| 0:20–0:35 | Terminal | `axiomtrace search "Zorn's lemma: every chain has an upper bound, so there is a maximal element" --k 5` | top 3: `zorng` (choice: no), `zorn` (choice: **yes**), `zorn2` (choice: **yes**) — vector search, 1.67 s incl. query embedding (6.2 s wall) | Natural-language search over the same store: look-alike theorems, different axioms. |
| 0:35–0:55 | Terminal | `axiomtrace why zorn ax-ac2` | `zorn -> numth3 -> cardeqv -> axac3 -> ax-ac2`: **4 hops**, every hop re-checked as a USES edge, one URL per hop | A table says "uses choice". The graph says where from. |
| 0:55–1:15 | **Claude Code (recorded by the user)** → browser | see "MCP segment" below | tool call `axiom_footprint` / `why_axiom`; JSON `"answer": "yes"`, chain of 4 hops, `"oracle_match": "match"`; browser: zorn page, "This proof depends on axioms:" list contains `ax-ac2` (22 axioms, same as our 22) | A verifiable answer for an AI assistant — checked against Metamath's own page. |
| 1:15–1:25 | Terminal | `axiomtrace alt zorn` then `axiomtrace constraint-demo` (show only its last line, or overlay it) | `zorng` 0.9906, `zorn2g` 0.9203 (both choice: no); bottom line: **"search only: 29/100 use a choice axiom · search + graph filter: 0/100"** | What does it NOT need? Similarity alone can't tell; the graph can. |
| 1:25–1:37 | Terminal | `axiomtrace verify --stratified --no-checks --skip-graph` | `axMatch 500`, `dfMatch 500` of 500; caption: all 48,591 theorems: 48,591/48,591 equal (`validation/report.md`) | Ground truth comes from Metamath's own program, not from us. |
| 1:37–1:45 | End card | — | Vector search recall@10 60% · hybrid 47% (30 questions, trend only; `eval/results.md`) · `github.com/yfdcbigb/axiom-trace-relate` · "No API key needed" | Clone, install, run three commands. |

Notes on the numbers:
- Spec 11 asked for the *hybrid* recall@10 on the end card. The measured best mode is vector
  (60%); hybrid is 47%. Show both, as above, rather than only the better one.
- Spec 11 wrote `verify --sample 500`; the implemented equivalent is `--stratified`
  (200 random + 100 choice + 100 mathbox + 100 deepest, seed 20261207). It needs `build/`
  from `scripts/build_all` (present on the development PC). If recording from a fresh clone,
  use the store-only query from `docs/demo-commands.txt` instead (`(:Check)` nodes:
  200 theorems, ax/df equal = true) and keep the 48,591/48,591 caption.
- The FR-36 line is computed live (vector mode, ~2.7 s for the 10 questions after model load);
  it equals `eval/results.md` (29/100 → 0/100). Its limits are in the README ("without choice"
  section): 10 AI-written questions, small sample.

## MCP segment (0:55–1:15) — to be recorded by the user

Setup (once, from the repository root; see README "MCP"):

```sh
claude mcp add axiomtrace-plus -- axiomtrace-mcp --store <ABS_PATH>/data/axiomtrace
```

Prompt to paste into Claude Code:

> Using the axiomtrace-plus MCP tools: does Zorn's lemma (set.mm label `zorn`) use the axiom of choice? Show the proof path to the choice axiom with a link for every step, and say whether this answer was checked against metamath-exe.

Expected tool calls (one or both): `axiom_footprint {"label": "zorn"}` and/or
`why_axiom {"label": "zorn", "axiom": "ax-ac2"}`. Expected content (identical to
`axiomtrace axioms zorn --json` run on 2026-12-05):

- `"answer": "yes"`, `"choice_axioms": ["ax-ac2"]`, `"axiom_count": 22`
- chain `zorn → numth3 → cardeqv → axac3 → ax-ac2` with `https://us.metamath.org/mpeuni/<label>.html` per hop
- `"evidence": {"chain_each_hop_in_proof": true, "oracle_match": "match", ...}`

Then switch to the pre-opened browser tab `https://us.metamath.org/mpeuni/zorn.html`,
scroll to "This proof depends on axioms:" and highlight `ax-ac2` (fetched 2026-12-05:
22 axioms listed, the same 22 as `axiomtrace axioms zorn`; the web page may come from a
newer set.mm than our pinned commit).

Honest fallbacks if the host's wording varies:
- Record several takes; keep one where the tool-call names and the chain are visible.
  Do not edit the answer text; cutting between takes is fine, rewriting is not.
- If the assistant answers without calling a tool, re-ask: "Please use the axiom_footprint tool."
- If the assistant paraphrases the chain, cut to the tool-result panel (raw JSON) instead.
- If no host is available at recording time, show `python scripts/mcp_demo.py --wrapper --no-save`
  (scripted MCP client, real server, no LLM) and say so in the subtitle:
  "Scripted MCP client — no AI host in this shot."
- The host configuration is documented but was not tested in a real host by the author
  before this script was written (README marks it UNVERIFIED).

## Recording checklist

- [ ] Warm-up run of the first block in `docs/demo-commands.txt` (store open and model load are slower the first time; the first vector search ever also downloads ~65 MB).
- [ ] Terminal font ≥ 18 pt, window wide enough (≥ 120 columns) so rich tables do not wrap; dark theme, clean prompt (no user name/path visible if possible).
- [ ] No API keys, tokens, `.env` files or account e-mails visible; Claude Code account banner cropped.
- [ ] Browser tab pre-opened on `https://us.metamath.org/mpeuni/zorn.html`, scrolled near "This proof depends on axioms:".
- [ ] The relate CLI may print a one-line telemetry notice; crop it or record after it scrolled away (telemetry setting unchanged — user decision pending).
- [ ] 1080p, OBS or Windows recorder; no third-party music; English subtitles burned in or as SRT.
- [ ] Total ≤ 1:45; cut command typing to the result where needed (commands are visible in the first frame).
