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
of set.mm e8e63547 (`setmm_labels.txt.gz`, 122,001 labels).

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
regex check for key-like strings. Costs are the `total_cost_usd` figures Claude Code wrote
into its result events (list prices; not estimated by us).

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
