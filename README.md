# Axiom Trace

**Which axioms does this theorem really need, and why?** Axiom Trace turns the 48,591 machine-checked
theorems of Metamath's `set.mm` into a [Relate](https://relatedb.ai) graph and answers with Cypher,
checked against Metamath's own program for every theorem.

[![CI](https://github.com/yfdcbigb/axiom-trace-relate/actions/workflows/ci.yml/badge.svg)](https://github.com/yfdcbigb/axiom-trace-relate/actions/workflows/ci.yml)
· **Demo video, under 2 minutes (1:52):** https://youtu.be/0VURagKWWUA

### In one minute

- **The question.** For any theorem: which axioms its proof rests on, *why* (the shortest proof chain
  to that axiom), what depends on an axiom or lemma, and which look-alike theorems avoid it.
  Zorn's lemma gets choice via `zorn → numth3 → cardeqv → axac3 → ax-ac2` (4 hops).
- **What Relate does.** It holds the whole proof graph (48,591 `:Theorem`, 126 `:Axiom`, 1,480
  `:Definition` nodes, 922,775 `USES` edges) and does the work: closures with `-[:USES]->+`, chains
  with `SHORTEST`, "what depends on X" by reverse reachability, vector `SEARCH` filtered by the graph.
- **Proof it's right.** Every theorem's axiom set equals `metamath-exe show trace_back` (48,591/48,591;
  `axiomtrace verify --store` re-checks it on a fresh clone, in CI), and one Cypher statement
  recomputes all 1,362,649 theorem–axiom pairs in the graph: all identical.

### See the graph (no install)

**[Graph explorer](https://yfdcbigb.github.io/axiom-trace-relate/explorer/)** (GitHub Pages, no install;
offline: open [`docs/explorer/index.html`](docs/explorer/index.html)): one self-contained page (inline
SVG, no CDN) with 9 subgraphs that `axiomtrace explore` computed by Cypher in the committed store —
e.g. the 339 theorems that depend on `ax-ac2`, zorn vs zorng — each with its Cypher and numbers.

![Graph explorer: zorn vs zorng](docs/img/explorer-zorn-vs-zorng.png)

### 60-second try

```sh
curl -fsSL https://relatedb.ai/install.sh | sh    # relate CLI; Windows: irm https://relatedb.ai/install.ps1 | iex
git clone https://github.com/yfdcbigb/axiom-trace-relate.git && cd axiom-trace-relate
relate --read-only --database data/axiomtrace --timeout 60 "MATCH p = SHORTEST 1 (t:Theorem {label: 'zorn'})-[:USES]->+(a:Axiom {label: 'ax-ac2'}) RETURN [n IN nodes(p) | n.label] AS chain, length(p) AS hops"
```

```text
| chain                                            | hops |
| ["zorn", "numth3", "cardeqv", "axac3", "ax-ac2"] | 4    |
```

About 4 s, mostly opening the store (33 ms in the engine). Built with relate CLI 1.5.0; the installer
has no version pin, and 1.6.0 gives the same results. On Linux/macOS it installs to `~/.local/bin`.

## Use case

**Who benefits.** *Metamath readers and maintainers*: "does this use choice or `ax-groth`, and through
which lemma?", "what needs a new proof if I retire this lemma?" — the Metamath site lists a theorem's
axioms, but not which lemma brings each one in, and has no query interface. *AI assistants for formal
math*: real lemma names and checkable answers over MCP instead of guesses
([study](#2-use-case-details-and-evidence)).

**Evidence from set.mm itself.** Its comments make axiom claims in English ("This theorem does not
depend on the Axiom of Choice.", "Avoid ax-13."). `axiomtrace audit-claims` checked **1,886 such
claims** against the graph: 1,716 of the 1,740 it could audit agree, **24 disagree** with the current
proofs; for a wrong "does not require" it prints the `USES` chain that brings the axiom in
([`eval/claims-audit.md`](eval/claims-audit.md); AI-classified, not reviewed by a human).

## How it uses Relate

- **Mode: directory store**, `data/axiomtrace/` (65.3 MB Parquet, committed to git).
- **Why this mode:** the finished graph comes with the clone (no set.mm download, no build, no API
  key); every file is < 50 MB, so it fits in plain git; several read-only processes (relate CLI,
  Python, two MCP servers) open it at once (tested).
- **What the graph models:** "the proof of A uses B" as a `USES` edge between theorems, axioms and
  definitions, plus sections and provenance. "Which axioms" is the closure of `USES` down to `:Axiom`
  nodes, "why" is a path in it; similarity search alone cannot say which look-alikes avoid an axiom.

More: [section 3](#3-how-it-uses-relate-details) (capability → command → measured output),
[`docs/graph-model.md`](docs/graph-model.md) (schema, diagrams). Honest limits: search recall is
modest (best: vector, 57% recall@10 on 30 AI-written questions); full-text search missed the
threshold we set before measuring (5/10 < 7/10) — [section 7](#7-search-evaluation).

### Try it in 5 minutes

**(i) relate CLI only, no Python.** With the relate CLI installed as above (the project was
built with 1.5.0; these 4 commands give the same results with 1.5.0 and 1.6.0), clone and run:

```sh
git clone https://github.com/yfdcbigb/axiom-trace-relate.git && cd axiom-trace-relate
# 1. node and edge counts
relate --read-only --database data/axiomtrace --timeout 60 "RETURN COUNT { (:Theorem) } AS theorems, COUNT { (:Axiom) } AS axioms, COUNT { (:Definition) } AS definitions, COUNT { ()-[:USES]->() } AS uses_edges"
# 2. the stored axioms of 2 + 2 = 4
relate --read-only --database data/axiomtrace --timeout 60 "MATCH (t:Theorem {label: '2p2e4'}) RETURN t.axiomCount AS n, t.usesChoice AS choice, t.axioms AS axioms"
# 3. the shortest proof chain from Zorn's lemma to the axiom of choice
relate --read-only --database data/axiomtrace --timeout 60 "MATCH p = SHORTEST 1 (t:Theorem {label: 'zorn'})-[:USES]->+(a:Axiom {label: 'ax-ac2'}) RETURN [n IN nodes(p) | n.label] AS chain, length(p) AS hops"
# 4. compute Zorn's axioms live in the graph and compare with the stored set
relate --read-only --database data/axiomtrace --timeout 60 "MATCH (t:Theorem {label: 'zorn'})-[:USES]->+(a:Axiom) WITH t, collect(DISTINCT a.label) AS live RETURN size(live) AS in_graph, t.axiomCount AS stored, all(x IN live WHERE x IN t.axioms) AS same_set, live AS axioms"
```

Expected: 48,591 / 126 / 1,480 / 922,775; 15 axioms, no choice;
`zorn → numth3 → cardeqv → axac3 → ax-ac2` (4 hops); `in_graph 22, stored 22,
same_set true`. Measured on Windows 10 (each is a new process, ~4 s of which is
opening the store): 5.2–5.7 s, 4.4 s, 4.3 s (33 ms in the engine), 4.2–4.3 s
(37 ms in the engine).

**No clone at all:** the same store as one 65 MB file is attached to the GitHub release
[`store-v1`](https://github.com/yfdcbigb/axiom-trace-relate/releases/tag/store-v1)
(made with `relate clone`; SHA-256 `f4684584…e59043c8`):
`curl -sSfL -O https://github.com/yfdcbigb/axiom-trace-relate/releases/download/store-v1/axiomtrace.rl`
, then any command above with `--database axiomtrace.rl`. On Linux: download 0.9 s, the
zorn → ax-ac2 query 2.8 s. (`relate --load` refuses a GitHub *releases* URL in 1.5.0, so
download first.)

**(ii) Python** (3.11; `pip install .` pulls relate-db (pinned to 1.5.0), fastembed, mcp, rich):

```sh
python -m venv .venv && .venv\Scripts\activate     # Linux/macOS: source .venv/bin/activate
pip install .
axiomtrace why zorn ax-ac2                         # 5.1 s (query 0.17 s)
axiomtrace axioms zorn       # 6.4-7.7 s; prints: in-graph: 22 axioms (10 ms) = stored: 22 (match)
axiomtrace impact ax-ac2     # 7.3 s; 339 theorems depend on ax-ac2 (8 ms in the graph)
axiomtrace search "every vector space has a basis" --k 5   # 7.5 s; first run downloads a 65 MB model
axiomtrace verify --store    # 9.4 s; every theorem's stored ax-* set vs the committed metamath-exe output: 48,591/48,591
axiomtrace explore           # 5.7 s; regenerates the graph explorer docs/explorer/index.html (--html <file> for elsewhere)
```

Times are wall-clock per command on Windows 10 (Xeon E5-2686 v4), store open included.
Details and real output: [4 Setup and run](#4-setup-and-run).

Contents: [1 Pitch](#1-axiom-trace-in-one-paragraph) · [2 Use case: details and evidence](#2-use-case-details-and-evidence) ·
[3 How it uses Relate: details](#3-how-it-uses-relate-details) · [4 Setup and run](#4-setup-and-run) ·
[5 Where the data lives](#5-where-the-data-lives) · [6 Validation](#6-validation) ·
[7 Search evaluation](#7-search-evaluation) · [8 MCP](#8-mcp-usage) ·
[9 Rebuild](#9-rebuild-from-scratch) · [10 Disclosures](#10-disclosures) ·
[11 License](#11-license-and-attribution)

## 1. Axiom Trace in one paragraph

Every proof in `set.mm` is machine-checked, but the question a reader actually has —
*does Zorn's lemma need the axiom of choice, and where exactly does it come in?* — is
answered only implicitly, by the transitive closure of 9.95 million proof steps.
Axiom Trace parses `set.mm` (pinned commit `e8e63547`), stores every theorem, axiom
and definition as a node and every "proof of A uses B" as a `USES` edge in one Relate
store, writes the axiom set of every theorem back onto its node, and lets you walk the
graph: `axiomtrace why zorn ax-ac2` prints the 4-hop chain
`zorn → numth3 → cardeqv → axac3 → ax-ac2` with a Metamath Proof Explorer link per
hop. Similarity search finds theorems that *look* alike; only the graph can say which
of them avoid an axiom.

## 2. Use case: details and evidence

**The problem.** Theorems that read almost the same can rest on different axioms:
`zorn` uses the axiom of choice (`ax-ac2`), while `zorng` ("This version of zorn
avoids the Axiom of Choice by assuming that [the set] is well-orderable") does not.
In set.mm the answer is buried in the proof DAG; the Metamath site lists a theorem's
axioms but not which lemma brings each one in, and there is no query interface.

**Which relationships matter.** `(:Theorem)-[:USES]->(:Assertion)` — a label used in
a proof — and its transitive closure down to `(:Axiom)` nodes. Sections
(`IN_SECTION`, `CHILD_OF`) give context; the closure (`axioms`, `usesChoice`,
`depth`) is written back as node properties so it can be filtered inside `SEARCH`.

**Who needs this.**
- *Metamath contributors and readers*: "does this use choice / `ax-groth`, and via
  which lemma?" — e.g. 1,423 theorems use a choice axiom, 22 use `ax-groth`
  (`validation/report.md`). *Maintainers* refactoring or retiring a lemma: "what would
  need a new proof if I removed it?" (`axiomtrace impact numth3`).
- *Teachers and students of set theory*: compare footprints (`axiomtrace compare canth fta`)
  and find choice-free variants (`axiomtrace alt zorn`).
- *AI assistants working with formal libraries*: they need real lemma names and
  checkable claims. Evidence that this matters, from other proof assistants (we did
  not measure it ourselves):
  - LLMs inventing library lemma names is reported by users as a common cause of failed
    proofs ([Lean Zulip "hallucination" thread](https://leanprover-community.github.io/archive/stream/219941-Machine-Learning-for-Theorem-Proving/topic/hallucination.html); forum anecdote, not a study).
  - In the LeanDojo paper, the retrieval-augmented prover ReProver proved 51.2% vs 47.6%
    without retrieval (and 29.0% for GPT-4 zero-shot) on their benchmark
    ([arXiv 2306.15626](https://arxiv.org/pdf/2306.15626)).
  - Lean has an MCP server with a search tool ([lean-lsp-mcp](https://github.com/project-numina/lean-lsp-mcp));
    we did not find a Metamath MCP server (not finding one does not prove none exists).

  Axiom Trace answers in a verifiable format: labels, one URL per proof hop, and
  whether the answer matches metamath-exe.

**Measured, not argued** ([`eval/llm-study/`](eval/llm-study/README.md)). We asked the same
model (`claude-sonnet-5-5`, headless Claude Code) 20 questions twice each, once **without any
tools** and once with **only the axiomtrace MCP tools**. The questions were generated from the
oracle with a fixed seed: 4 strata of theorems (well-known, uses choice, mathbox, random),
named by set.mm label only, no description. Answers were scored by script against the
metamath-exe oracle and the store, not by an AI judge. All 80 raw transcripts are committed.

| task (10 runs per cell) | no tools | axiomtrace MCP tools |
|---|---|---|
| Does X depend on choice? (yes/no) | 8/10 (95% CI 49–94%) | 10/10 (72–100%) |
| How many ax-* axioms does X use? (exact) | 0/10 (0–28%) | 10/10 (72–100%) |
| Name a lemma on a chain from X to ax-Y (checked against the graph) | 5/10 (24–76%) | 10/10 (72–100%) |
| Answers naming a set.mm label that does not exist (scored questions, manual reading of the automatic flags) | 5/30 | 0/30 |
| Control: "what does X state?" (not auto-scored; checked against the set.mm statements) | 4 correct, 3 partly, 1 wrong, 2 declined; no invented label | 6 correct, 2 partly, 2 wrong, 0 declined; no invented label |

Caveats, plainly: the tool arm is advantaged by construction (the tools serve the same
oracle-checked data the answer key comes from), so 30/30 shows correct tool use, not better
reasoning. What is informative is the no-tool error rate (axiom counts were never exact) and
invented-label rate. On the control answers the effect of the tools was mixed: fewer declines,
similar error rate (checked against the set.mm statements by an AI assistant at the author's
request, not by a human: [`eval/llm-study/control-check.md`](eval/llm-study/control-check.md)). Type 1 is weak: 4 of
the 5 generated questions have the answer "no", so always saying "no" also scores 8/10.
Other limits: model from the same vendor as the coding assistant used to build the project;
task types designed by the author; small n (20 questions); the check of the 20 control
answers is not a human review. To reproduce, you need your own Anthropic access: a
logged-in Claude Code (`claude login`) or `ANTHROPIC_API_KEY` in the environment
(provider Anthropic, model ID `claude-sonnet-5-5`). Claude Code recorded $0.56 (no tools) +
$0.45 (tools) at list prices for the 80 runs. `python eval/llm-study/score.py` re-scores the
committed transcripts without a key.

**Auditing set.mm's own comments** ([`eval/claims-audit.md`](eval/claims-audit.md), experiment).
set.mm comments make axiom claims in English: "Avoid ax-13.", "Usage of this theorem is
discouraged because it depends on ax-13.", "This theorem does not depend on the Axiom of
Choice." `axiomtrace audit-claims` (~7 s, read-only, store only) extracts these claims with
rules, works out which theorem each claim is about, and checks it against the graph. Result:
**1,886 claims extracted, 1,740 audited, 1,716 consistent with the graph, 24 inconsistent.**
The other 146 were not audited: ambiguous subject, hedged wording, or not in the store.
For every contradicted "does not require" claim, the command also shows the SHORTEST
`USES` chain and the lemmas that every path to the axiom passes through. Of the 24, 10 are
wording or scope cases (for example "not used by the rederivation" when the axiom comes in
only through the theorem the rederivation starts from). In the other 14, the comment and
the current proof disagree (for example `elunirnALT`: "requires ax-pow (through eluniima,
funiunfv, ndmfv)", but none of them uses `ax-pow` today); 10 of these 14 are in set.mm's
legacy section. The parser rules were developed on this same data. The 24 were classified
by an AI assistant and have **not** been reviewed by a human.

## 3. How it uses Relate: details

**Mode: directory store** (`data/axiomtrace/`, Parquet). Why: it is committed to git
as-is (every file < 50 MB), and several read-only processes can open it at the same
time — tested: `relate serve --mcp --read-only`, the Python MCP wrapper, two Python
readers and a `relate --read-only` CLI query all at once (`scripts/concurrency_check.py`;
result in the concurrent-open section of `validation/report.md`).

**Graph model.** `(:Assertion:Theorem|Axiom|Definition {label, text, axioms,
axiomCount, usesChoice, choiceAxioms, depth, mathbox, embedding, url ...})`,
`(:Section)`, `(:Build)` (provenance), `(:Check)` (oracle results);
`USES` 922,775, `IN_SECTION` 50,197, `CHILD_OF` 1,944, `CHECKS` 200.
Schema diagram and more: [`docs/graph-model.md`](docs/graph-model.md).

**What is computed where.** Relate computes the axiom closure **in the graph**, with a
quantified path pattern over `USES`:

- one theorem: `MATCH (t:Theorem {label: 'zorn'})-[:USES]->+(a:Axiom)` — 22 axioms in
  37 ms in the engine (relate CLI, new process), 7–16 ms warm from Python; the deepest
  theorem `hlathil` (depth 464, 44 axioms) in 30–150 ms. `axiomtrace axioms <label>`
  runs this live and prints `in-graph: 22 axioms (9 ms) = stored: 22 (match)`.
- every theorem: **one Cypher statement** (`axiomtrace verify --in-graph`) walks back
  from each of the 126 axioms and compares with the stored sets: **126/126 axioms, all
  1,362,649 theorem–axiom pairs identical**, 45.7 s in the engine (relate CLI) or 60.4 s
  through Python (`validation/report.md`).

The axiom sets are **also written back as node properties** (`axioms`, `usesChoice`,
`depth`): a materialized cache, kept because the in-index vector `WHERE` filter
(`SEARCH ... WHERE t.usesChoice = false`) can only filter on node properties, and
because a property read is cheaper than a traversal. They are produced by a
client-side bitset dynamic program over the proof DAG in file order (7.7 s,
`axiomtrace/closure.py`), which we keep as an **independent second implementation**:
the in-graph closure and the client DP agree on every pair, and both agree with the
official metamath program for all 48,591 theorems. What is *not* done in the graph:
the build-time parsing of `set.mm`, and that DP.

| Relate feature | Command | Output (measured) |
|---|---|---|
| Directory store, read-only open | `relate info --database data/axiomtrace` | native directory, parquet, 65,298,298 bytes, 52,364 nodes, 975,116 relationships, 5 indexes |
| `USES` graph + `COUNT {}` | `relate --read-only --database data/axiomtrace "RETURN COUNT { (:Theorem) } AS theorems, ..."` | 48,591 theorems, 922,775 USES edges |
| Quantified path pattern `-[:USES]->+` (closure in the graph) | `axiomtrace axioms zorn`; `axiomtrace verify --in-graph` | `in-graph: 22 axioms (9 ms) = stored: 22 (match)`; all theorems: 126/126 axioms, 1,362,649 pairs identical, 45.7 s (engine) |
| `SHORTEST` path | `axiomtrace why zorn ax-ac2` | `zorn → numth3 → cardeqv → axac3 → ax-ac2`, 4 hops, each hop re-checked as a `USES` edge |
| Full-text `SEARCH` (BM25, english analyzer) | `axiomtrace search "..." --mode fulltext` | recall@10 40% on 30 questions; ~1.1 s/query |
| Vector `SEARCH` (index `theorem_vec`: HNSW, cosine, BINARY quantization, over 384-d INT8 embeddings), with in-index `WHERE t.usesChoice = false` | `axiomtrace search "every vector space has a basis"` | `lbsex` (choice: yes) first; recall@10 57%; 0.034 s/query |
| `COMBINE ... USING WRRF` (preview `hybrid-search`) + client RRF fallback | `axiomtrace search "..." --mode hybrid [--hybrid client]` | recall@10 47% (both); identical rankings |
| Graph filter inside search ("without choice" questions) | `axiomtrace constraint-demo` | search only 29/100 results use choice → with filter 0/100 |
| Read-only MCP server | `relate serve --database data/axiomtrace --mcp stdio --read-only` | tools `get_schema`, `read_cypher`; writes refused (`docs/mcp-session.md`) |

**Diagrams from the live store.** `axiomtrace why zorn ax-ac2 --mermaid --describe` and
`axiomtrace paths <theorem> <axiom> --mermaid` print Mermaid diagrams computed by Cypher in the
store. `axiomtrace paths zorn ax-ac2` finds the subgraph of *all* `USES` paths from `zorn` to
`ax-ac2` (5 nodes, 4 edges, 0.36 s): the same chain, so every proof route from Zorn's lemma to
choice goes through `numth3 → cardeqv → axac3`; `dimval` (vector space dimension) has 21 nodes
and 26 edges. The Mermaid output for both is in [`docs/graph-model.md`](docs/graph-model.md);
the interactive version is the [graph explorer](#see-the-graph-no-install). A static PNG of the
zorn chain, drawn by our own code from the same store
(`python scripts/render_chain_png.py zorn ax-ac2`, Pillow):

![zorn → ax-ac2 chain](docs/img/zorn-ax-ac2-chain.png)

## 4. Setup and run

Prerequisites: Python 3.11 (`pyproject.toml` allows 3.10+, but only 3.11.9 on
Windows 10 was tested), git.
The relate CLI is only needed for the plain-Cypher commands and the native MCP
server (`irm https://relatedb.ai/install.ps1 | iex` on Windows;
`curl -fsSL https://relatedb.ai/install.sh | sh` on Linux/macOS). The installer has no
version pin and installs the latest release; the project was built with relate CLI 1.5.0,
and the 4 quickstart commands were re-run with 1.6.0 (released 2026-12-08) on Linux against
an unchanged copy of the store with identical results. The Python side pins
`relate-db==1.5.0` (`pyproject.toml`).

**Linux, by hand:** a fresh clone on Debian 13 (glibc 2.41, Python 3.11) ran the 4 relate commands (2.3–2.7 s each), `pip install .`, `why / axioms / impact / search`, both MCP servers (`scripts/mcp_demo.py --all`) and the unit tests (66 at that commit, OK), plus a full rebuild from set.mm in 229 s with identical counts: [`docs/linux-check.md`](docs/linux-check.md) (script: `scripts/linux_check.sh`).

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs the quickstart on
Ubuntu and macOS on a fresh checkout: it installs the relate CLI with the official
installer (no version pin: it takes the latest release, v1.5.0 on 2026-12-06 and v1.6.0 from 2026-12-08; the version is printed, not asserted), runs the 4 relate commands above and `axiomtrace why / axioms / impact /
search / verify --store` after `pip install .`, asserts their key outputs (`scripts/ci_quickstart.sh`,
`scripts/ci_assert.py`: the counts, 2p2e4's 15 axioms, the zorn → ax-ac2 chain, zorn's
22 axioms in the graph = stored, 339 dependents of ax-ac2, `lbsex` first, 48,591/48,591
stored ax-* sets equal to the oracle), then the unit
tests. Both script modes passed locally on Windows (Git Bash), and the first GitHub-hosted run
(run 47614688005, commit 51784f1, 2026-12-06) passed on both ubuntu-latest and macos-latest.

```sh
git clone https://github.com/yfdcbigb/axiom-trace-relate.git
cd axiom-trace-relate
python -m venv .venv
.venv\Scripts\Activate.ps1          # PowerShell; Git Bash: source .venv/Scripts/activate; Linux/macOS: source .venv/bin/activate
pip install .                                       # or: pip install -r requirements.txt, then use `python -m axiomtrace`
axiomtrace stats
axiomtrace why zorn ax-ac2
axiomtrace search "every vector space has a basis" --k 5
```

The first natural-language search downloads the embedding model once (~65 MB, into
`.cache/fastembed/`); everything else, including later searches, runs offline.

Measured on a fresh clone in `%TEMP%` (Windows 10, pip cache warm; each line is a
separate process, so it includes the store open of ~3.6 s):

| Step | Wall time |
|---|---|
| `git clone` (store included) | 6.1 s |
| `python -m venv .venv` | 12.0 s |
| `pip install .` (pinned deps from the pip cache; a cold install took 11 s + 75 s, `docs/phaseB-notes.md`) | 69.4 s |
| `axiomtrace stats` | 6.1 s |
| `axiomtrace why zorn ax-ac2` | 4.6 s (query 0.17 s) |
| `axiomtrace search ...` first time (model download, 3 s of it) | 12.5 s |
| `axiomtrace search ...` again (offline) | 6.2 s |
| `axiomtrace constraint-demo` | 7.0 s |
| `python -m unittest discover -s tests -t .` | 86 tests OK (1 slow test skipped unless `AXIOMTRACE_SLOW=1`), 41 s (re-run 2026-12-06 in the dev checkout, after adding 10 fast LLM-study tests; the in-graph tests build small stores, the oracle and Mermaid CLI tests open the real store, ~5 s per open) |

Real output (trimmed):

```text
$ axiomtrace stats
│ Theorem    │ 48,591                                   │
│ Axiom      │ 126                                      │
│ Definition │ 1,480                                    │
│ OtherAxiom │ 0                                        │
│ Section    │ 1,966                                    │
│ Check      │ 200                                      │
│ USES       │ 922,775                                  │
│ IN_SECTION │ 50,197                                   │
│ CHILD_OF   │ 1,944                                    │
│ setmmSha   │ e8e63547b2f5c3f88ca1c484a13ea3e21efc1c33 │

$ axiomtrace why zorn ax-ac2
zorn -> ax-ac2: 4 hops (0.17 s; every hop re-checked as a USES
edge: True)
│ 0   │ zorn    │ https://us.metamath.org/mpeuni/zorn.html    │
│ 1   │ numth3  │ https://us.metamath.org/mpeuni/numth3.html  │
│ 2   │ cardeqv │ https://us.metamath.org/mpeuni/cardeqv.html │
│ 3   │ axac3   │ https://us.metamath.org/mpeuni/axac3.html   │
│ 4   │ ax-ac2  │ https://us.metamath.org/mpeuni/ax-ac2.html  │

$ axiomtrace search "every vector space has a basis" --k 5
vector search "every vector space has a basis" (8.07 s incl. query embedding)   [first run]
│ # │ label   │ score  │ choice │ description
│ 1 │ lbsex   │ 0.9399 │ yes    │ Every vector space has a basis. This theorem is an AC equivalent.
│ 2 │ lbsexg  │ 0.9368 │ no     │ Every vector space has a basis. This theorem is an AC equivalent; this is the forward impl...
│ 3 │ lbsss   │ 0.9217 │ no     │ A basis is a set of vectors.
│ 4 │ exsslsb │ 0.9189 │ no     │ Any finite generating set of a vector space contains a basis.
│ 5 │ islbs2  │ 0.9062 │ no     │ An equivalent formulation of the basis predicate in a vector space: ...
```

### Impact analysis: what depends on X

`axiomtrace impact <label>` lists the theorems whose proofs in set.mm depend on an axiom,
definition or theorem **directly or transitively** — the theorems that would need a new
proof if it were removed (not theorems that would become false). Relate computes it in
the graph, walking `USES` backwards from the label:
`MATCH (x:Assertion {label: $l})<-[:USES]-+(t:Theorem)`.

```text
$ axiomtrace impact ax-ac2 --limit 5 --sections 5
ax-ac2 (Axiom): 339 theorems depend on it, computed in the graph (8 ms); 3 use it directly; main body 154, mathboxes 185
stored closure: 339 theorems have ax-ac2 in t.axioms (match)
most-used dependents (ranked by direct uses): numth3 27, ac6 16, dimval 16, lbsex 12, axac3 10
dependents by section: Cardinal number theorems using Axiom of Choice 29 · AC equivalents: well-ordering,
  Zorn's lemma 28 · Introduce the Axiom of Choice 28 · Vector Space Dimension (mathbox) 23 · Field Extensions (mathbox) 18
total 0.05 s
```

(Tables trimmed to one line each here.) Other measured runs: `ax-groth` 22 dependents
(2 ms), `zorn` 3 (1 ms), `ax-mp` 48,536 (1.1 s for the count, 7.3 s with the ranking and
sections). Options: `--limit` (most-used dependents, ≤ 50), `--sections` (≤ 50),
`--json`. **Validated** against sources that do not use the graph
(`python scripts/validate_impact.py`, needs `build/`): for all 126 axioms the dependent
set equals the set of theorems whose client-side closure contains the axiom (126/126,
1,362,649 theorem–axiom pairs); for 20 sampled theorems and 3 definitions it equals a
client-side reverse breadth-first search over the parser's `USES` edges (20/20, 3/3).
And against metamath-exe itself (`show usage <label> /recursive`, run on Linux with the
same build and set.mm commit, `validation/oracle/impact_usage_recursive.json.gz`;
`python scripts/validate_impact.py --oracle`, needs only the store, 79 s): **163/163
labels identical** as full sets (all 126 axioms and 37 theorems; 1,566,514 dependent
pairs). The 3 syntax `$a` in the file (`wcel`, `wceq`, `wi`) are not graph nodes and
are not compared.

More commands: `axiomtrace axioms 2p2e4` (15 axioms; computed live in the graph and compared
with the stored set, `--stored` skips the live query), `verify --in-graph` (all theorems,
about a minute), `compare canth fta`,
`alt zorn` (choice-free look-alikes: `zorng`, `zorn2g`), `constraint-demo`;
every query command takes `--json` (labels, URLs, chain, oracle status).

### Four commands without Python

Only the relate CLI and the cloned store; the commands are in
[Try it in 5 minutes](#try-it-in-5-minutes). (In a terminal the output is a table; when
piped, relate prints JSON lines — add `--mode table` to force the table. `--timeout`
is a safety net for your own variations: always anchor a path at the named theorem or
axiom, as these commands do.)

Real output from the fresh clone (~4 s each, including process start and store open):

```text
| theorems | axioms | definitions | uses_edges |
| 48591    | 126    | 1480        | 922775     |

| n  | choice | axioms                                                                                                 |
| 15 | false  | ["ax-mp", "ax-1", "ax-2", "ax-3", "ax-gen", "ax-4", "ax-5", "ax-6", "ax-7", "ax-8", "ax-9", "ax-ext",  |
|    |        | "ax-1cn", "ax-addcl", "ax-addass"]                                                                     |

| chain                                            | hops |
| ["zorn", "numth3", "cardeqv", "axac3", "ax-ac2"] | 4    |

| in_graph | stored | same_set | axioms                                              |
| 22       | 22     | true     | ["ax-mp", "ax-1", "ax-5", "ax-2", "ax-gen", ... ]   |
```

(Outputs 1–3 from the fresh clone; output 4 from the dev checkout, 2026-12-06, 4.2 s
wall, 37 ms in the engine.)

## 5. Where the data lives

- `data/axiomtrace/` — the Relate directory store, committed with its marker files
  (`.relate.lock`, `.relate.writer`) and checkpointed WAL segment; 65,298,298 bytes in
  4 Parquet files, largest 35,502,512 bytes. `relate info --database data/axiomtrace`:
  layout native directory, codec parquet, format version 5, 52,364 nodes,
  975,116 relationships, indexes `assertion_label`, `section_sid`, `theorem_choice`,
  `theorem_text` (full-text), `theorem_vec` (vector), 2 uniqueness constraints.
- Read-only open: 3.56 s (`validation/report.md`).
- Source: `set.mm` commit `e8e63547b2f5c3f88ca1c484a13ea3e21efc1c33`, SHA-256
  `dc5ae229…ddf6ed4b0`, 52,294,133 bytes — recorded in `data/meta.json` and in the
  store's `(:Build)` node. `set.mm` itself is **not** in the repo (`.cache/`, ignored).
- `data/meta.json`: every measured number (parse, closure, load, oracle, search eval).
- `validation/`: oracle output (`oracle/metamath_trace_back_raw.txt.gz`), samples, report.
- `eval/`: question sets and results.

## 6. Validation

All numbers from `validation/report.md` / `data/meta.json`.

| Check | Result |
|---|---|
| Parser vs metamath-exe statement counts | `$a` 3,094 / 3,094, `$p` 48,595 / 48,595: **diff 0**; 0 decode errors, 0 unresolved references |
| Store counts vs parser | all equal (48,591 Theorem, 126 Axiom, 1,480 Definition, 922,775 USES, ...) |
| Oracle, random 200 (seed 20261207) | ax-* **200/200**, df-* **200/200** |
| Oracle, stratified 500 (200 random + 100 choice + 100 mathbox + 100 deepest) | ax-* **500/500**, df-* **500/500** |
| Oracle, every theorem | ax-* **48,591/48,591**, df-* **48,591/48,591** |
| Impact (reverse reachability in the graph) vs client closure / reverse BFS (`scripts/validate_impact.py`) | axioms **126/126**, sampled theorems **20/20**, definitions **3/3** identical sets |
| Impact vs metamath-exe `show usage <label> /recursive` (`scripts/validate_impact.py --oracle`) | **163/163** labels identical (126 axioms, 37 theorems; 1,566,514 dependent pairs), full sets |
| In-graph closure of every theorem vs stored sets (`axiomtrace verify --in-graph`, one Cypher statement) | **126/126** axioms, **1,362,649/1,362,649** theorem–axiom pairs identical; 45.7 s engine (relate CLI), 60.4 s via Python |
| In-graph cross-check of 100 sampled (theorem, axiom) pairs (50 reachable + 50 unreachable, Cypher `SHORTEST 1`) | **100/100** agree; mean 0.002 s, max 0.153 s |
| `why` chains for 20 theorems using `ax-ac2` (target: each < 5 s) | 20/20 found, all < 5 s (max 0.14 s); longest chain 10 hops; every hop a parser `USES` edge |
| `2p2e4` smoke test | 15 axioms, equal to oracle |

Oracle: metamath-exe commit `580b4bd5ae6f2a0d746398b0033cddccba1b418b`
("Metamath - Version 0.200.pre 17-Aug-2026"), `show trace_back <label> /axioms /essential`,
same set.mm commit (`scripts/oracle_metamath.sh`).

**Re-run the oracle comparison on a fresh clone** (needs only the committed store and the
committed oracle file `validation/oracle/metamath_trace_back_raw.txt.gz`; no `build/`,
no set.mm; opens the store read-only and writes nothing; exits non-zero on a mismatch;
asserted in CI):

```sh
axiomtrace verify --store
```

```text
ax-* sets: 48,591/48,591 theorems identical; 0 mismatches, 0 missing in the oracle; 4 oracle blocks not theorems in the store (non-|- $p syntax statements)
df-*: count only (the store keeps t.defCount, not the df-* labels): equal for 48,591/48,591; the df-* set comparison needs build/ (axiomtrace verify --all)
ALL MATCH; 8.9 s (oracle parse 0.8 s, store read 6.0 s); nothing written
```

It compares the full ax-* set of every theorem. Definitions can be compared only by count
from the store alone (the df-* labels are not stored); the df-* *set* rows above come from
the full pipeline: `axiomtrace verify --stratified --no-checks --skip-graph` (needs
`build/` from a rebuild) → 500/500 (3.8 s, run 2026-12-05).

**In-graph reachability check for one theorem.** The stored axiom set of a theorem can be checked
against the graph itself: for every one of the 126 axioms, is it reachable over `USES`
exactly when it is in `t.axioms`?

```sh
relate --read-only --database data/axiomtrace "MATCH (t:Theorem {label: 'zorn'}), (a:Axiom) OPTIONAL MATCH p = SHORTEST 1 (t)-[:USES]->+(a) WITH t, a, p IS NOT NULL AS reachable RETURN count(a) AS axioms_checked, sum(CASE WHEN reachable = (a.label IN t.axioms) THEN 1 ELSE 0 END) AS agree, sum(CASE WHEN reachable THEN 1 ELSE 0 END) AS reachable_in_graph, t.axiomCount AS stored"
```

```text
| axioms_checked | agree | reachable_in_graph | stored |
| 126            | 126   | 22                 | 22     |
```

(3.9 s on the fresh clone.) The same check on 100 random (theorem, axiom) pairs runs in
`axiomtrace verify` (the 100-pair row in the table above). **For all theorems at once** (needs only the
store, read-only, about a minute):

```sh
axiomtrace verify --in-graph
```

```text
126/126 axioms identical; theorem-axiom pairs: in graph 1,362,649, stored 1,362,649, in both 1,362,649; 60.4 s
```

The statement (also usable with plain `relate ... --timeout 300`; it is printed by
`axiomtrace verify --in-graph --json` and defined in `axiomtrace/query.py`) walks
*backwards* from each axiom — `MATCH (a)<-[:USES]-+(t:Theorem)` inside
`CALL (a) { ... }` — and compares with the stored sets. Anchor such queries at the
named axiom or theorem: the same reachability written from the unbound theorem side
(`MATCH (t:Theorem)-[:USES]->+(a {label: ...})`) timed out at 60 s in our tests.

## 7. Search evaluation

From `eval/results.md` (`python eval/run_eval.py`). 30 questions written by the AI
author, 1–6 acceptable labels each; recall@k = share of questions with an acceptable
label in the top k. **Small and AI-written: the numbers show a trend only.**

**Question audit** ([`eval/question-audit.md`](eval/question-audit.md)): a separate AI
pass (a fresh Claude Code session, i.e. the same tool that wrote them, which saw the
questions, expected labels and set.mm statements/comments, but no search results) checked each question for match,
ambiguity, name leaks and naturalness: **17 ok, 9 minor, 4 problem**. The 4 problems were
expected-label lists that missed an equally valid theorem or included a wrong one.
**Lists for q04, q17, q19 and q22 were fixed after this independent AI audit and
re-scored with no tuning** (same model, indexes, modes and parameters): q04 + `prminf`,
`prminf2`, `prmunb2`; q17 + `efipi` (the literal "e^(iπ) = −1"); q19 + `rucALT`
(identical statement); q22 − `ftc1` (FTC part 1, does not match the question) + `ftc2nc`,
`ftc2re`, `ftc2ditg`. Question wording and the 9 "minor" items were not changed. The added
labels turned no miss into a hit (q04 was already a hit; `prminf` also appears at rank
3-4, `efipi` and `rucALT` in no top 10). The only change in recall comes from q22:
the earlier vector hit (rank 2) and graph-filter hit (rank 8) were `ftc1`, so q22 is now
a miss in every mode. Vector recall@10 went from 60% to 57%, and hybrid + graph filter
from 57% to 53%. Full-text and hybrid are unchanged. The old numbers are kept in
`eval/question-audit.md` (changelog). No question leaks a label name. **Not
human-reviewed.**

| Mode | recall@1 | recall@5 | recall@10 | mean s/query |
|---|---|---|---|---|
| full-text (BM25) | 17% | 27% | 40% | 1.079 |
| **vector (default)** | 20% | 40% | **57%** | 0.034 |
| hybrid, native `COMBINE` | 20% | 40% | 47% | 1.103 |
| hybrid, client RRF | 20% | 40% | 47% | 1.068 |
| hybrid + graph filter (no mathbox) | 27% | 43% | 53% | 1.091 |

- **Full-text search missed the threshold we set before measuring:** it found an acceptable label in the top 10
  for **5 of the first 10 questions — below the 7/10 threshold.** Questions that
  paraphrase a statement rarely share words with the cleaned descriptions (math
  symbols removed). This is why **vector search is the default** in the CLI and the
  MCP wrapper. Search was not tuned further.
- Full-text and hybrid take ~1.1 s per query regardless of the query (Relate 1.5
  full-text cost on this index); the 1 s target is met by vector search only.
- The "no mathbox" row is favourable to the question set: every question has at least
  one expected label in the main body. Four of the labels added in the fix (`prminf2`,
  `prmunb2`, `ftc2nc`, `ftc2re`) are mathbox theorems and cannot be returned by this
  mode.

### "Without choice": what the graph adds

10 questions that ask for a result *without* the axiom of choice
(`eval/constraint_questions.jsonl`). Count the top-10 results that nevertheless use a
choice axiom (`ax-ac`, `ax-ac2`, `ax-cc`, `ax-dc`):

| Mode | search only | search + graph filter `usesChoice = false` | expected choice-free theorem found (of 6): only / filtered |
|---|---|---|---|
| full-text | 33/100 | **0/100** | 2 / 2 |
| vector | 29/100 | **0/100** | 5 / 5 |
| hybrid | 32/100 | **0/100** | 4 / 5 |

Live, from the store: `axiomtrace constraint-demo` (vector mode, ~2.6 s for the 10
questions after model load; `--question c01` shows one question side by side; `--json`):

```text
search only: 29/100 use a choice axiom · search + graph filter: 0/100   (vector, live from data/axiomtrace, 2.61 s)
```

What it shows: saying "without choice" in the query does not keep choice-dependent
theorems out — every one of the 10 questions had at least one in its top 10, in every
mode — while a one-line graph filter on the written-back closure removes all of them.
Limits: the 10 questions were written by the AI author around topics where well-known
choice-dependent theorems exist (Zorn, Tychonoff, Baire, ultrafilters, bases), so
violations in the unfiltered list are expected by design rather than a measured base
rate; 4 of the 10 have no known choice-free answer in set.mm; the "0/100" is guaranteed
by construction once the closure is correct — the closure's correctness is what the
oracle comparison (48,591/48,591) establishes.

## 8. MCP usage

Two read-only MCP servers over the same store (they can run at the same time).

| Server | Command | Tools |
|---|---|---|
| Native | `relate serve --database data/axiomtrace --mcp stdio --read-only` | `get_schema`, `read_cypher` (writes and DDL refused) |
| Wrapper | `axiomtrace-mcp --store data/axiomtrace` (after `pip install .`) | `search_theorems`, `axiom_footprint`, `why_axiom`, `impact` (30 s budget), `compare_footprints`, `alternatives_without`, `validation_status` — verifiable-answer JSON, k ≤ 50, 10 s timeout per call, theorem text marked as untrusted data |

**Cypher templates for the native `read_cypher` tool** (an AI host can compute
closures in the graph itself; replace the labels). Run through `relate serve --mcp
stdio --read-only` from the Python `mcp` client on 2026-12-06:

```cypher
// which axioms does a theorem use, computed live, and does it match the stored set? (0.51 s round trip)
MATCH (t:Theorem {label: 'zorn'})-[:USES]->+(a:Axiom)
WITH t, collect(DISTINCT a.label) AS live
RETURN size(live) AS in_graph, t.axiomCount AS stored, all(x IN live WHERE x IN t.axioms) AS same_set, live AS axioms
// why: one shortest proof chain to an axiom
MATCH p = SHORTEST 1 (t:Theorem {label: 'zorn'})-[:USES]->+(a:Axiom {label: 'ax-ac2'})
RETURN [n IN nodes(p) | n.label] AS chain
// impact: what depends on an axiom or lemma (walk backwards from it; 0.009 s round trip for ax-groth)
MATCH (x:Assertion {label: 'ax-groth'})<-[:USES]-+(t:Theorem)
WITH DISTINCT t RETURN count(t) AS dependents, collect(t.label)[0..10] AS sample
// impact by section (0.016 s for ax-ac2)
MATCH (x:Assertion {label: 'ax-ac2'})<-[:USES]-+(t:Theorem)
WITH DISTINCT t RETURN t.section AS section, count(*) AS n ORDER BY n DESC LIMIT 5
```

Anchor every path at a named node, and to ask "does X reach Y" use `SHORTEST 1`: a plain
`MATCH (x {label: 'zorn'})-[:USES]->+(y {label: 'ax-ac2'}) RETURN count(*)` enumerates
all paths and hit the server's 30 s timeout in our test.

**Verified path (no API key, no LLM):** `python scripts/mcp_demo.py --all` runs the
official Python `mcp` client against both servers over stdio and answers the example
questions (2p2e4: 15 axioms; zorn chain; 1,423 theorems use choice; writes refused);
the transcript is in [`docs/mcp-session.md`](docs/mcp-session.md).
`python scripts/mcp_stress.py` launches the wrapper the way a host does and sends the
six original tools concurrently (3 rounds × 8 calls) and then one at a time: 24/24 + 8/8 ok
(run before `impact` was added; `impact` was checked over stdio separately on 2026-12-06).
Hosts send parallel tool calls; an earlier wrapper version failed them (fixed, see
[`docs/phaseC-notes.md`](docs/phaseC-notes.md)).

**Host setup.** Replace `<ABS_PATH>` with your clone's absolute path (details in
[`docs/mcp-hosts.md`](docs/mcp-hosts.md)).

- Claude Code: VERIFIED (Windows 10, Claude Code 2.1.336, headless
  `claude -p`, both servers, 2026-12-05) — transcript:
  [`docs/claude-code-session.md`](docs/claude-code-session.md).
  Not tested: the interactive approval prompt for project servers (`claude`
  interactive), Linux/macOS paths. Options go after the server name and before `--`:
  ```sh
  claude mcp add --scope project axiomtrace -- relate serve --database <ABS_PATH>/data/axiomtrace --mcp stdio --read-only
  claude mcp add --scope project axiomtrace-plus -e AXIOMTRACE_HOME=<ABS_PATH> -- <ABS_PATH>/.venv/Scripts/axiomtrace-mcp.exe --store <ABS_PATH>/data/axiomtrace
  ```
  (Linux/macOS: `<ABS_PATH>/.venv/bin/axiomtrace-mcp`.) `--scope project` writes
  `.mcp.json` in the clone (git-ignored here: it holds absolute paths). Remove with
  `claude mcp remove axiomtrace-plus -s project`. `claude mcp list` shows project
  servers as "Pending approval" until approved in an interactive `claude` session; a
  headless `claude -p` run still loaded and used them.
- Cursor: **VERIFIED** headless via the Cursor CLI (Windows 10, `cursor-agent`
  2026.12.02-5c6ebdc, both servers, 2026-12-06): same prompt as the Claude Code run, 5 MCP tool calls,
  all successful, answer checked against the store —
  [`docs/cursor-session.md`](docs/cursor-session.md). Put the JSON below in
  `.cursor/mcp.json`; headless runs need `--approve-mcps` and a tool allowlist
  (`.cursor/cli.json`, see [`docs/mcp-hosts.md`](docs/mcp-hosts.md)). The Cursor editor
  itself was not tested.
- Claude Desktop (UNVERIFIED — not tested in a real host); same `mcpServers` JSON:
  ```json
  {"mcpServers": {
    "axiomtrace": {"command": "relate",
      "args": ["serve", "--database", "<ABS_PATH>/data/axiomtrace", "--mcp", "stdio", "--read-only"]},
    "axiomtrace-plus": {"command": "axiomtrace-mcp",
      "args": ["--store", "<ABS_PATH>/data/axiomtrace"], "env": {"AXIOMTRACE_HOME": "<ABS_PATH>"}}}}
  ```

Example questions: "Does the theorem that every vector space has a basis use the axiom
of choice? Show the proof path." · "Which axioms does 2+2=4 (`2p2e4`) rest on?" ·
"Find a Zorn-type lemma that does not need choice." · "Compare the axiom footprints of
`canth` and `fta`." · "How many theorems depend on `ax-groth`, and in which sections?"

## 9. Rebuild from scratch

```sh
powershell -ExecutionPolicy Bypass -File scripts/build_all.ps1   # Windows
bash scripts/build_all.sh                                        # Git Bash and Linux (Debian 13: 229 s, docs/linux-check.md)
```

Steps: fetch (pinned set.mm, size and SHA-256 checked) → parse → closure → embed →
load (store + indexes, count check, compaction with `relate clone`) → verify. Needs the
relate CLI for compaction. Measured: `build_all.sh` 213 s with the embedding cache
present (fetch 1, parse 15, closure 10, embed 4, load 155, verify 28); a cold
embedding run takes 163 s more (48,589 descriptions, `docs/phaseB-notes.md`).
Tests: `python -m unittest discover -s tests -t .` (130 tests, OK, 2 skipped by
default: the full in-graph verification of all theorems, about 1 min, and the check of every
stored theorem against the committed oracle, which CI runs as `axiomtrace verify --store` in
`scripts/ci_quickstart.sh`; both tests run with `AXIOMTRACE_SLOW=1`).
The oracle file is regenerated on Linux/macOS with `scripts/oracle_metamath.sh`
(needs a C compiler); Windows users use the committed `.gz`.

## 10. Disclosures

- **Prior work:** none. The project was started on 2026-12-05 for this hackathon (first
  commit 2026-12-05 00:39 UTC+8), and all code in this repository was written after that.
  Only the open-source libraries, the Metamath set.mm dataset and the embedding model
  listed in section 11 are reused.
- **AI use:** code, documentation, the evaluation questions and this README were
  written with an AI coding assistant (Claude Code) under the author's direction; so was the
  graph explorer (`axiomtrace explore`, `docs/explorer/index.html`), whose page is generated
  from the store, not drawn by hand. The claim audit (`axiomtrace audit-claims`) was also
  written with Claude Code, and the classification of its 24 inconsistencies
  (`eval/claims-audit.md`) is an AI judgment that has not been reviewed by a human. The
  30 + 10 evaluation questions are AI-written. The 30 search questions were audited by a
  separate AI pass (`eval/question-audit.md`: 17 ok, 9 minor, 4 problem). The expected
  labels of the 4 problem questions were then fixed and re-scored with no tuning (old
  numbers in the audit's changelog). The questions have **not** been reviewed by a
  human, and the 10 constraint questions were not audited.
- **AI in the LLM study and the demo video:** the usefulness study (`eval/llm-study/`) uses
  Anthropic's `claude-sonnet-5-5` as the test subject (scored by script, no AI judge); the
  video's subtitles were written with AI help, every frame is real output of the project
  running, and the recording and editing were directed by the author (Jun Yin), with Claude
  Code writing the capture and edit scripts; no AI voice.
- **Oracle provenance:** metamath-exe was built from source on Linux (commit
  `580b4bd5…`, "Metamath - Version 0.200.pre 17-Aug-2026"), not a Windows binary; its
  raw output is committed as `validation/oracle/metamath_trace_back_raw.txt.gz`.
- **Preview feature:** hybrid search uses Relate 1.5's preview `hybrid-search`
  (`COMBINE ... USING WRRF`), enabled in code via `relate.connect(..., preview=...)`;
  a client-side RRF fallback gives the same rankings.
- **Model:** `BAAI/bge-small-en-v1.5` through fastembed 0.9.1 (ONNX
  `Qdrant/bge-small-en-v1.5-onnx-Q`, revision `aa8f8b060edb00e03bfdd08813a2949946c8ba55`),
  384-d, stored as an INT8 `embedding` property; the vector index `theorem_vec` over it is HNSW,
  cosine, with BINARY quantization (Relate's default, `data/axiomtrace/manifest.json`); first
  use downloads ~65 MB.
- **Known gaps:** `SHORTEST k` with k > 1 returned a single path in Relate 1.5.0, so
  `why --k` shows one chain; full-text/hybrid ~1.1 s per query vs a 1 s target;
  full-text search below its own threshold, 5/10 < 7/10 (section 7); MCP host configuration for Claude Desktop
  untested (Claude Code and the Cursor CLI verified headless on Windows, see section 8).
- **Telemetry:** the relate CLI prints a notice that it collects anonymous usage
  metrics. This project does not change that setting; you can check or change it with
  `relate telemetry status` / `relate telemetry off`.
- **Sizes:** store 65.3 MB in git; fresh venv with dependencies ~294 MB
  (`docs/phaseB-notes.md`); model cache ~65 MB.
- **No Neo4j dependency**, so `relate pull/push` are not used. Not affiliated with or
  endorsed by Neo4j, Relate or the Metamath project.

## 11. License and attribution

- Code: Apache-2.0 (`LICENSE`).
- Data: derived from [set.mm](https://github.com/metamath/set.mm), whose header states:
  "This work is waived of all rights, including copyright, according to the CC0 Public
  Domain Dedication" (CC0 1.0). Thanks to the Metamath contributors.
- Oracle: [metamath-exe](https://github.com/metamath/metamath-exe).
- Libraries: relate-db 1.5.0 (Apache-2.0), fastembed 0.9.1 (Apache-2.0), mcp 2.3.0
  (MIT), rich 15.0.0 (MIT), numpy 2.4.6 (BSD-3-Clause and others), onnxruntime (MIT) —
  as declared in their package metadata. Embedding model `BAAI/bge-small-en-v1.5`:
  MIT (Hugging Face model card metadata, checked 2026-12-06).
