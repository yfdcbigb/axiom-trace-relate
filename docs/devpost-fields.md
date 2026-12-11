# Devpost fields (draft for the owner to paste)

Draft written 2026-12-06, updated 2026-12-11 (graph explorer, `verify --store`,
`audit-claims`, vector index wording, relate 1.6.0, video V2 link). Every number is from `README.md` /
`validation/report.md` / `eval/results.md` / `eval/claims-audit.md`. Items marked
**[CHECK]** need the owner's confirmation before submitting.

### 60-second try (paste at the top of the description)

```sh
curl -fsSL https://relatedb.ai/install.sh | sh    # relate CLI; Windows: irm https://relatedb.ai/install.ps1 | iex
git clone https://github.com/yfdcbigb/axiom-trace-relate.git && cd axiom-trace-relate
relate --read-only --database data/axiomtrace --timeout 60 "MATCH p = SHORTEST 1 (t:Theorem {label: 'zorn'})-[:USES]->+(a:Axiom {label: 'ax-ac2'}) RETURN [n IN nodes(p) | n.label] AS chain, length(p) AS hops"
```

Expected: `["zorn", "numth3", "cardeqv", "axac3", "ax-ac2"]`, 4 hops (about 4 s, mostly
opening the store; 33 ms in the engine). Built with relate CLI 1.5.0; the installer has no
version pin, and 1.6.0 gives the same results. No install at all: the graph explorer,
https://yfdcbigb.github.io/axiom-trace-relate/explorer/

---

## Project title

Axiom Trace

## Tagline (≤ 200 characters)

Which axioms does this theorem really need? 48,591 machine-checked Metamath proofs as a
Relate graph: axiom closures, proof chains and "what depends on X", verified against
Metamath's own program.

## Description

### The problem

Metamath's `set.mm` holds 48,591 machine-checked theorems. A question readers actually
ask, such as *does Zorn's lemma need the axiom of choice, and where does it come in?*,
is answered only implicitly, by the transitive closure of about 10 million proof steps.
Theorems that read almost the same can rest on different axioms: `zorn` uses the axiom
of choice, `zorng` does not. The Metamath site lists a theorem's axioms, but not which
lemma brings each one in, and there is no query interface.

### What it does

- **Which axioms?** `axiomtrace axioms zorn` computes the axiom set live in the graph
  (a quantified path pattern over `USES`) and compares it with the stored set.
- **Why?** `axiomtrace why zorn ax-ac2` prints the shortest proof chain
  `zorn → numth3 → cardeqv → axac3 → ax-ac2`, with a Metamath Proof Explorer link per
  hop; every hop is re-checked as a `USES` edge.
- **What depends on it?** `axiomtrace impact ax-ac2` lists the 339 theorems whose
  proofs depend on the axiom, directly or transitively (they would need a new proof if
  it were removed), with the most-used ones and a section breakdown, computed in the
  graph in 8 ms. Checked against the client-side closure for all 126 axioms and against
  a client-side reverse search for 20 sampled theorems: all identical; and against
  metamath-exe's own `show usage <label> /recursive` for all 126 axioms and 37
  theorems: 163/163 identical (1,566,514 dependent pairs).
- **Without it?** `axiomtrace alt zorn` and `search ... --without choice` find similar
  theorems that avoid an axiom, by filtering vector search on the graph-derived closure.
  On 10 "without choice" questions, search alone returned 29/100 choice-dependent
  results in the top 10; with the graph filter 0/100.
- **For AI assistants:** two read-only MCP servers over the same store (Relate's native
  `relate serve --mcp --read-only`, and a wrapper with seven task tools whose answers carry
  labels, URLs and evidence). Verified in a headless Claude Code session.
- **See it without installing:** `axiomtrace explore` writes a self-contained HTML graph
  explorer (inline SVG, no CDN) with 9 subgraphs computed by Cypher in the committed store,
  e.g. the 339 theorems that depend on `ax-ac2`, and zorn vs zorng. Online:
  https://yfdcbigb.github.io/axiom-trace-relate/explorer/ ; offline:
  `docs/explorer/index.html`.
- **Audit set.mm's own comments:** set.mm comments make axiom claims in English ("This
  theorem does not depend on the Axiom of Choice.", "Avoid ax-13."). `axiomtrace
  audit-claims` extracts them with rules and checks them against the graph: 1,886 claims
  extracted, 1,740 audited, 1,716 consistent with the graph, 24 inconsistent; for every
  contradicted "does not require" claim it shows the SHORTEST `USES` chain to the axiom. The 24 were classified by an AI assistant
  (10 wording or scope cases, 14 where the comment and the current proof disagree) and have
  not been reviewed by a human (`eval/claims-audit.md`). We do not claim that set.mm has
  errors.

### What connects to what

Nodes: 48,591 `Theorem`, 126 `Axiom`, 1,480 `Definition`, 1,966 `Section`, plus
provenance (`Build`, `Check`). Edges: 922,775 `USES` (the proof of A uses B),
`IN_SECTION`, `CHILD_OF`, `CHECKS`. The closure of `USES` down to `Axiom` nodes is the
answer to "which axioms"; a path in it is the answer to "why".

### Is it correct?

The axiom set of every one of the 48,591 theorems equals the output of the official
`metamath-exe show trace_back /axioms /essential` (48,591/48,591). Anyone can re-run this
on a fresh clone with `axiomtrace verify --store` (store and committed oracle output only,
read-only, ~9 s; asserted in CI on Ubuntu and macOS). Inside Relate, one
Cypher statement recomputes the closure of every theorem from the 126 axioms and finds
all 1,362,649 theorem–axiom pairs identical to the stored sets (126/126 axioms).

### Honest limits

Search recall is modest: vector search finds an acceptable theorem in the top 10 for
57% of 30 AI-written questions; full-text search missed the threshold we set before
measuring (5/10 < 7/10).
The audience is narrow: Metamath contributors and readers, set-theory teachers, and AI
tools that work with formal libraries.

## Prior work

Prior work: none. The project was started on 2026-12-05 for this hackathon (first commit
2026-12-05 00:39 UTC+8), and all code in this repository was written after that. Only the
open-source libraries, the Metamath set.mm dataset and the embedding model listed in the
third-party table are reused.

---

## Built with

Relate (relate CLI 1.5.0, quickstart re-checked with 1.6.0; `relate-db` 1.5.0 Python package), Python 3.11, Cypher,
fastembed + BAAI/bge-small-en-v1.5, MCP (official Python SDK), rich, numpy, Metamath
`set.mm`, metamath-exe (validation only).

## Statement of Relate Product capabilities used (required)

| Capability | Where |
|---|---|
| **Directory store** (persistent, committed to the repo: `data/axiomtrace/`, 65.3 MB Parquet), opened read-only by several processes at once | everything |
| **Embedded Python API** (`relate-db` 1.5.0, `relate.connect(..., read_only=True)`) | the `axiomtrace` CLI and MCP wrapper |
| **relate CLI** (`relate --read-only --database ... "<Cypher>"`, `relate info`, `relate clone` for compaction during the build) | README commands, build |
| **Cypher**: `MATCH`, `COUNT {}`, `CALL (x) { ... }` subqueries, **quantified path patterns** (`-[:USES]->+`) for forward and reverse reachability, **`SHORTEST 1`** paths | closure, `why`, `impact`, in-graph verification, `explore`, `audit-claims` |
| **Full-text index** (BM25, english analyzer) and `SEARCH` | `search --mode fulltext` |
| **Vector index** `theorem_vec` (HNSW, cosine, BINARY quantization: Relate's default, see `data/axiomtrace/manifest.json`) over a 384-d INT8 `embedding` property, with an in-index `WHERE` filter on graph-derived node properties | default search, `alt`, `constraint-demo` |
| **Hybrid search** `COMBINE ... USING WRRF` (preview feature `hybrid-search`) | `search --mode hybrid` |
| **MCP server** `relate serve --mcp stdio --read-only` (tools `get_schema`, `read_cypher`; writes refused) | AI assistant access |

Not used: Bolt/HTTP server, WebAssembly, Neo4j/Aura connection, `relate pull/push`.

## Third-party tools, datasets and models

Licenses as declared in package metadata / repository license files, checked
2026-12-06.

| Item | Use | License |
|---|---|---|
| Metamath `set.mm`, commit `e8e63547` | the dataset | CC0 1.0 (stated in the `set.mm` header; GitHub reports "NOASSERTION" for the repo) |
| metamath-exe, commit `580b4bd5` | validation oracle only, built from source on Linux | GPL-2.0 (GitHub license API) |
| relate CLI 1.5.0 (quickstart also checked with 1.6.0) / `relate-db` 1.5.0 | database | Apache-2.0 (CLI `--version`; package classifier) |
| fastembed 0.9.1 | embeddings | Apache-2.0 |
| BAAI/bge-small-en-v1.5 (ONNX `Qdrant/bge-small-en-v1.5-onnx-Q`) | embedding model | MIT (Hugging Face model card metadata, both repos) |
| onnxruntime 1.32.0 | model runtime (fastembed dependency) | MIT |
| tokenizers 0.23.3, huggingface-hub 1.33.0 | fastembed dependencies | Apache-2.0 |
| mcp 2.3.0 | MCP server/client | MIT |
| rich 15.0.0 | terminal tables | MIT |
| numpy 2.4.6 | vectors | BSD-3-Clause and others |
| ffmpeg 9.1 (gyan.dev "full" Windows build) | demo video assembly (not distributed) | GPL-3.0 build (`--enable-gpl --enable-version3`) |

No paid service, no LLM and no API key is needed to run the project (only re-running the
optional LLM study in `eval/llm-study/` needs Anthropic access).

## AI tools used (required)

Code, documentation, the evaluation questions and the audit of the 30 search questions
were written with Claude Code (Anthropic) under the author's direction. So were the graph
explorer (`axiomtrace explore`; the page is generated from the store, not drawn by hand)
and the claim audit (`axiomtrace audit-claims`); the classification of the audit's 24
inconsistencies (`eval/claims-audit.md`) is an AI judgment that has not been reviewed by a
human. The 30 + 10
evaluation questions are AI-written and were not reviewed by a human; the question
audit was a separate AI pass (`eval/question-audit.md`). The demo video's subtitles
were written with AI help. Every frame of the demo video is real output of the project
running; the recording and editing were directed by the author (Jun Yin), with Claude Code
writing the capture and edit scripts. No AI voice is used.

**LLM as a test subject (usefulness study, `eval/llm-study/`).** We ran Anthropic's
`claude-sonnet-5-5` through headless Claude Code 80 times: 20 oracle-generated questions,
2 runs each, once with no tools and once with only the axiomtrace MCP tools. Answers were
scored by script against the metamath-exe oracle and the store (no AI judge). Results:
choice yes/no 8/10 without tools vs 10/10 with; exact axiom count 0/10 vs 10/10; a lemma on
a real proof chain 5/10 vs 10/10; invented set.mm labels in 5/30 scored answers without tools
vs 0/30 with. The tool arm is advantaged by construction (the tools serve the
oracle-checked data); the study measures the no-tool error and invented-label rate on
dependency questions, not general usefulness. Same vendor as our coding assistant;
author-designed task types; n small. All transcripts are committed. The 20 control answers
("what does X state?") were checked against the set.mm statements by an AI assistant at the
author's request, not by a human: arm A 4 correct, 3 partly, 1 wrong, 2 declined; arm B 6
correct, 2 partly, 2 wrong, 0 declined (`eval/llm-study/control-check.md`).
The demo video is subtitles only: no voiceover, no synthetic voice, no music (the edge-tts
step was removed from `video/` on 2026-12-06).

## One-line AI disclosure for the video description

Built, documented and scripted for screen capture with an AI coding assistant (Claude
Code) under the author's direction; subtitles written with AI help; all footage is output
of the project (terminal shots live; two image cards are screenshots of its own graph
explorer); no AI voice.

## Links

- Repository: https://github.com/yfdcbigb/axiom-trace-relate (public; topics `relate` and
  `relate-neo4j-hackathon` confirmed with `gh repo view` on 2026-12-06)
- Single-file store (no clone): https://github.com/yfdcbigb/axiom-trace-relate/releases/tag/store-v1
- Graph explorer (GitHub Pages, no install): https://yfdcbigb.github.io/axiom-trace-relate/explorer/
  (live since 2026-12-11, served from `/docs` on `main`)
- CI (Ubuntu + macOS quickstart, including `verify --store`): https://github.com/yfdcbigb/axiom-trace-relate/actions
- Video (under 2 minutes, 1:52): https://youtu.be/0VURagKWWUA (V2, uploaded 2026-12-11;
  YouTube description and chapters in `docs/video-description.md`)
- Screenshots (frames of the first demo video cut (V1), 1920×1080, in `docs/screenshots/`):
  `1-why-zorn-ax-ac2.png`, `2-axioms-zorn-in-graph.png`, `3-claude-code-mcp.png`,
  `4-constraint-demo-without-choice.png`, `5-verify-metamath-exe.png` (screenshot 5 shows a
  500-proof stratified sample; the full 48,591/48,591 result is in `validation/report.md`)
