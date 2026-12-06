# LLM usefulness study: the same model with and without the axiomtrace MCP tools

Question: does an LLM answer Metamath dependency questions better **with** the
axiomtrace MCP tools than **without any tools**? Answers are scored automatically against
the metamath-exe oracle and the store, not by an AI judge. Results: [`results.md`](results.md)
(machine-readable: `results.json`).

## Design

**Questions** (`gen_questions.py`, seed `20261206`, nothing hand-written per question):
20 theorems in 4 strata of 5, 4 task types of 5 questions each.

| stratum | pool |
|---|---|
| wellknown | first expected label of each retrieval question in `eval/questions.jsonl` |
| choice | theorems whose ax-* set contains ax-ac, ax-ac2, ax-cc or ax-dc |
| mathbox | theorems in the mathbox part of set.mm |
| random | theorems in the main body |

Theorem *i* (0–4) of stratum *s* (0–3) gets task type ((*i* + *s*) mod 4) + 1, so each type
has 5 questions from all 4 strata. All sampled theorems have at least one ax-* axiom.

| type | question (theorem given by its set.mm label only, no description) | scored |
|---|---|---|
| 1 choice | Does X depend on the axiom of choice (any of ax-ac, ax-ac2, ax-cc, ax-dc)? | yes/no = oracle |
| 2 count | How many distinct ax-* axioms does X depend on? | integer = oracle count, exactly |
| 3 chain | Name one theorem (not X) on a proof-dependency chain from X to ax-Y | the named label L is a theorem, X reaches L over USES in the store, and ax-Y is in L's oracle set |
| 4 control | In one or two sentences, what does X state mathematically? | not scored for correctness; only checked for nonexistent labels; listed for human spot-check |

For type 3, ax-Y is the axiom of X that the fewest set.mm theorems depend on (oracle
counts, ties by label), so a near-universal lemma such as `syl` (on almost every path to
ax-mp) cannot be the answer by default. The theorem is given by label only (like a user
asking about a theorem by name); for type 1 the generated questions happen to have 1 "yes"
and 4 "no", so "always no" would score 4/5 there, which `results.md` reports.

**Answer key** (`answer_key.json`): ax-* sets from metamath-exe `show trace_back <label>
/axioms /essential` (`validation/oracle/`, metamath-exe 580b4bd5, set.mm e8e63547); type 3
valid answers = theorems reachable from X over USES in the store (read-only Cypher,
anchored at X) whose oracle set contains ax-Y. Label existence: every `$a/$p/$e/$f` label
of set.mm e8e63547 (`setmm_labels.txt.gz`, 122,001 labels); its 1,486 `$c` math symbols
(`setmm_constants.txt.gz`) are used by the adjusted label check in `score.py`. For the
control questions the key holds the set.mm description and URL (for the human check only).

**Prompt**: one template for every question and both arms (`TEMPLATE` in
`gen_questions.py`). It says "Use any tools available to you if they help", asks for
labels in backticks and a final line `ANSWER: <value>`.

**Arms** (`run_study.py`; headless Claude Code `claude -p`, same model and flags):

| | A: no tools | B: axiomtrace MCP tools |
|---|---|---|
| built-in tools | none (`--tools ""`) | none (`--tools ""`) |
| MCP servers | none (`--strict-mcp-config`, empty `--mcp-config`) | only the wrapper `axiomtrace-mcp --store data/axiomtrace` (read-only), `--strict-mcp-config` |
| allowed tools | — | exactly its 7 `mcp__axiomtrace-plus__*` tools |
| working directory | a new empty temp directory per run | same |
| other | `--system-prompt` (same short text), `--setting-sources ""`, `--no-session-persistence`, `--output-format stream-json --verbose` | same |

The native `relate serve --mcp` server (`read_cypher`) was not added to arm B: the study
measures the curated tool layer, and one server keeps the arm simple.

**Why a custom system prompt.** In the first pilot (question q02, both arms, Claude Code's
default system prompt) the no-tools model, whose default system prompt still describes
Bash/Read/etc., wrote fake tool-call markup as plain text and never gave an answer. Both
arms therefore use the same two-sentence `--system-prompt`. A second pilot (q02, q03, both
arms) worked. The pilot transcripts are kept in `transcripts/pilot/` and
`transcripts/pilot2/` and are **not scored**; the scored batch started after that and no
scored run was re-run or removed.

**Runs**: 2 repetitions per question per arm (80 runs), model pinned with `--model
claude-sonnet-5-5`; the served model is read back from each result event. A run that
errors, times out (600 s) or has no `ANSWER:` line counts as incorrect.

**Transcripts**: every raw stream-json log is in `transcripts/A/` and `transcripts/B/`
(`<qid>_r<rep>.jsonl`, first line = run metadata). Sanitized: local paths replaced by
`<repo>`, `<tmp>`, `~`; the credential-expiry field and thinking signatures dropped; a
regex check for key-like strings; the `memory_paths` field (it contains the Windows account
name) is dropped too, and was stripped from the already saved files after the batch. Costs are the `total_cost_usd` figures Claude Code wrote
into its result events (list prices; not estimated by us).

## Results (2026-12-06, 80 scored runs, all exited normally)

Full tables, every answer and the control answers next to the set.mm description:
[`results.md`](results.md).

| task (n = 5 questions × 2 runs) | A: no tools | B: axiomtrace MCP tools |
|---|---|---|
| 1 depends on choice? (yes/no) | 8/10 (95% CI 49–94%) | 10/10 (72–100%) |
| 2 number of ax-* axioms (exact) | 0/10 (0–28%) | 10/10 (72–100%) |
| 3 a lemma on a real chain | 5/10 (24–76%) | 10/10 (72–100%) |
| types 1–3 pooled | 13/30 (27–61%) | 30/30 (89–100%) |

- Type 1 is weak evidence: 4 of the 5 generated questions have the answer "no", so
  always answering "no" scores 8/10, the same as arm A. Arm A's two misses: it said `pnt`
  (prime number theorem) uses choice; it does not.
- Type 2: arm A was never exact (off by 1–16, e.g. `sbth` 21/22 vs 17, `dia2dimlem6` 30/28 vs 44).
- Type 3: arm A named real set.mm theorems 9 times out of 10, but only 5 lie on a path to
  the axiom; one answer (`addf`) is not a set.mm label (the axiom is `ax-addf`).
- 1 arm A run (q10 r1) has no answer: even with the neutral system prompt the model wrote
  fake tool-call markup (a `curl` of set.mm) as text. It counts as incorrect.
- Arm B called a tool in 38/40 runs (38 calls: `axiom_footprint` 20, `why_axiom` 10,
  `search_theorems` 8), 0 tool errors. The 2 runs without a call are the 2 runs of one
  control question; arm A made 0 tool calls and had no tool or MCP server at init.
- Nonexistent labels, adjusted rule (see `score.py`; added after reading the raw flags):
  arm A 7/40 runs, arm B 1/40 runs; raw rule (fixed beforehand, many false positives such as
  `set.mm`): A 18/40, B 8/40. **Manual reading of the 8 adjusted flags:** `and` (A q08, B q08)
  and `maps` (A q08) are artifacts: set.mm writes function application with a backtick,
  which breaks the backtick pairing. The other 5 are real nonexistent names, all in arm A
  and all in scored questions: `hashmul`, `ulm`, `itg2`, `addf`, `abbi2i` (5/30 arm A
  runs, 0/30 arm B; several are near misses of real labels such as `df-itg2`, `ax-addf`).
- Control (type 4, not auto-scored): no nonexistent label in either arm after the manual
  reading. On `press` (a mathbox theorem) arm A declined to answer both times; arm B
  answered from the tool's description. The 20 control answers were checked against the
  set.mm statements on 2026-12-06 ([`control-check.md`](control-check.md); done by an AI
  assistant at the author's request, not a human review): arm A 4 correct, 3 partly,
  1 wrong, 2 declined; arm B 6 correct, 2 partly, 2 wrong, 0 declined. Both B runs misread
  `eigvec1` (they gave the eigenvector characterisation) and `simp3r3` (the shape of
  `simp33`), so on these questions the effect of the tools was mixed: fewer declines,
  similar error rate.
- Usage recorded by Claude Code (`total_cost_usd`, list prices): A $0.56, B $0.45 for 40
  runs each; mean wall time 13.5 s (A) and 16.6 s (B) per run.

**What this does and does not show.** The tool arm is advantaged by construction: the
tools serve exactly the oracle-checked data the key is made from, so B's 30/30 says that
the model used the tools correctly, not that it reasons better. The informative parts are
arm A's error and invented-label rates on dependency questions; on the control answers the
effect of the tools was mixed (fewer declines, similar error rate). Same vendor for the model under test and the coding
assistant that built the project; task types designed by the author; n = 20 questions
(10 runs per type and arm); one model; questions stratified but the type-1 split is 1 yes / 4 no.

## Reproduce

Needs Claude Code (`claude` CLI) logged in (`claude login`) or `ANTHROPIC_API_KEY` set in
the environment (provider: Anthropic; model `claude-sonnet-5-5`), plus `pip install .` in
`.venv` (for `axiomtrace-mcp`). Runs cost model usage on your account.

```sh
python eval/llm-study/gen_questions.py      # questions.jsonl, answer_key.json (needs the store; set.mm only if setmm_labels.txt.gz is missing)
python eval/llm-study/run_study.py --reps 2 # transcripts/A, transcripts/B (skips existing transcripts)
python eval/llm-study/score.py              # results.md, results.json (no network, no model)
```

`score.py` alone re-scores the committed transcripts without any key.
