# Phase B notes: search + MCP + Go/No-Go step 5

> **Search recall numbers below are historical and superseded by [`eval/results.md`](../eval/results.md)** (after the 2026-12-06 label fix of q04/q17/q19/q22: vector recall@10 57%, hybrid + graph filter 53%; see `eval/question-audit.md`).

All numbers were measured on the development PC (Windows 10, Xeon E5-2686 v4,
36 logical CPUs, Python 3.11.9, relate-db 1.5.0, relate CLI 1.5.0, fastembed 0.9.1,
mcp 2.3.0) on 2026-12-05 (UTC+8). Machine-readable copies: `data/meta.json`
(`embed`, `load`, `searchEval`, `concurrency`), `eval/results.json`; human-readable:
`eval/results.md`, `validation/report.md`, `docs/mcp-session.md`.

## What was built

| Piece | File(s) | Notes |
|---|---|---|
| Text cleaning (FR-30, spec 7.5) | `axiomtrace/clean.py` | Removes backtick math strings (counted in `mathStrings`), keeps `~ label` cross-references as the label, drops links, `[Author] p. N` -> `Author`, strips HTML/entities/`_italics_`, removes admin parentheticals (Contributed/Revised/Proof shortened/... with a date, and the two "discouraged" notes). Written to `text` of every Theorem/Axiom/Definition. |
| Full-text (FR-31) | `axiomtrace/load.py`, `axiomtrace/search.py` | Index `theorem_text` on Theorem `[text, label]`, `english` analyzer. User input is reduced to lower-cased alphanumeric terms (`sanitize`). |
| Embeddings (FR-32) | `axiomtrace/embed.py`, `axiomtrace embed` | fastembed + `BAAI/bge-small-en-v1.5` (384-d, HF revision `aa8f8b06…` of `Qdrant/bge-small-en-v1.5-onnx-Q`), length-sorted batches of 16, cache `.cache/embeddings-bge-small-en-v1.5-e8e63547.npy` + `.json` (labels + per-text SHA-1; only changed texts are re-embedded). Queries get the bge instruction prefix. |
| Vectors in the store | `axiomtrace/load.py` | INT8 `embedding` on Theorem, vector index `theorem_vec` (cosine, `WITH [t.usesChoice, t.mathbox]`). Written inside the same staging -> count check -> `relate clone` compaction -> swap path as Phase A. |
| Hybrid (FR-33) + filters (FR-34) | `axiomtrace/search.py` | Native `COMBINE ... USING WRRF` (preview `hybrid-search`, passed via `relate.connect(..., preview=...)`) and client-side RRF (k = 60, ties by label); `--hybrid native|client`. Filters `--without <ax>|choice`, `--section`, `--no-mathbox`. |
| Verifiable answers | `axiomtrace/answer.py` | Spec 10.3 format shared by CLI `--json` and the wrapper: labels, URLs, every chain hop re-checked with a separate `MATCH (a)-[:USES]->(b)`, oracle status from the full metamath-exe comparison. |
| CLI (FR-41/42/60/61) | `axiomtrace/cli.py` | New: `embed`, `search` (fulltext/vector/hybrid + filters), `alt <label> --without <ax>|choice`, `compare A B`, `why --k`; `--json` on stats/axioms/why/compare/search/alt; rich tables with Metamath Proof Explorer URLs. |
| Eval (FR-35/36) | `eval/questions.jsonl` (30), `eval/constraint_questions.jsonl` (10), `eval/name_queries.jsonl` (10, supplementary), `eval/run_eval.py` | -> `eval/results.md`, `eval/results.json`. |
| MCP layer 1 (FR-50/51/53) | `scripts/mcp_demo.py` | Official `mcp` SDK client over stdio against `relate serve --database data/axiomtrace --mcp stdio --read-only`. |
| MCP layer 2 (FR-52/53) | `axiomtrace/mcp_server.py`, console script `axiomtrace-mcp` | `MCPServer` (mcp 2.x) with the 6 tools of spec 10.2; read-only, k <= 50, chains <= 5, 10 s timeout per call, untrusted-text notice. `mcp_demo.py --wrapper`. |
| Host configs (spec 10.4) | `docs/mcp-hosts.md`, short README section | Not tried in a real host (no host configured here). |
| Concurrency check (step 5d) | `scripts/concurrency_check.py` | |
| Build scripts | `scripts/build_all.ps1`, `scripts/build_all.sh` | fetch -> parse -> closure -> **embed** -> load (store + both indexes) -> verify; `.sh` picks a working `python3`/`python` (on this PC `python3` is the Microsoft Store stub). |
| Packaging | `pyproject.toml`, `requirements.txt`, `axiomtrace/__init__.py` | Pinned deps; `axiomtrace-mcp` script; repo root = `$AXIOMTRACE_HOME`, else the source tree, else the current directory (needed after `pip install .`). |
| Tests | `tests/test_search.py` | 25 new unittest tests: cleaning, escaping, RRF, quantisation, and a real tiny Relate store (hostile full-text inputs, vector filters, native vs client hybrid, wrapper tool output shapes, read-only). Total 49 tests, all pass. |

## Relate 1.5.0 behaviour found empirically

- Full-text DDL: `CREATE FULLTEXT INDEX n FOR (t:L) ON EACH [t.a, t.b] OPTIONS {indexConfig: {`fulltext.analyzer`: 'english'}}`. `WITH ANALYZER 'english'` after `ON EACH` is a parse error. The english analyzer stems both text and query ("lemmas" finds "lemma").
- Full-text query parser: errors on `(`, `)`, trailing `\`, `/`, `&&`, `!`, standalone `-`, a capitalised `AND`/`OR`/`NOT` without operands, and **any quoted phrase** ("phrase is not supported"); `~`, `^`, `*`, `:` are silently reinterpreted (fuzzy, boost, wildcard, field). Hence `sanitize()` keeps only `[A-Za-z0-9]+` runs, lower-cased.
- `SEARCH ... SCORE AS s WHERE <pred>` on a full-text index behaves as a **pre-filter** (top-k among matching nodes); `WHERE` inside the full-text `SEARCH (...)` is rejected. Inside a vector `SEARCH (...)`, `WHERE` works on the index's `WITH` properties (`t.usesChoice = false AND t.mathbox = false`). The code over-fetches (400) and re-limits, which is correct under either semantics.
- INT8 vectors: `vector(list, 384, INT8)` + cosine vector index work; FLOAT32 query vectors can be passed as plain lists. Scores are `(1 + cos) / 2`.
- The vector index is stored as HNSW with `vector.quantization.type: 'BINARY'` and `default_search_expansion_factor: 3` (from `schema.cypher`), yet on all 30 eval questions its top 10 recall equals exact numpy cosine (both INT8 and FLOAT32).
- COMBINE: `SEARCH t IN (COMBINE (VECTOR INDEX v FOR $v LIMIT 40, FULLTEXT INDEX f FOR $q LIMIT 40) USING WRRF LIMIT 10)`; optional `WEIGHT w` after each source; no `CONSTANT` (k is fixed at 60: scores equal 1/(60+rank) sums exactly). Without the preview: "preview feature 'hybrid-search' is not enabled".
- Indexes survive `relate clone` (compaction).
- `SHORTEST k` for k > 1 returned a single path for `zorn -> ax-ac2` (also `ALL SHORTEST` = 1), so `why --k` does not yield longer alternative chains.
- Full-text latency grows with index size and does not depend on the query: ~4 ms on a 126-node index, ~0.5 s on 48.6k labels only, ~0.78 s on text (standard analyzer), ~1.05 s on text + label (english). Even a term with 0 hits takes ~1.06 s.

## Measured numbers

### Embeddings (FR-32, spec 9.1)
| Item | Value |
|---|---|
| 1k-theorem trial, file order, batch 256 | 79.1 s -> extrapolated 64.1 min (over the 40 min target, R10 trigger) |
| 1k trial, length-sorted, batch 16 / 64 | 3.9 s / 7.6 s -> extrapolated 3.2 / 6.1 min |
| Full run (48,589 theorems, sorted, batch 16) | **163 s** (2 theorems have no text after cleaning and get no vector) |
| Rebuild with cache | 4 s (all reused) |
| Model download | ~65 MB in `.cache/fastembed/` (model load 7 s first time) |
| INT8 vs FLOAT32 cosine (real vectors) | min 0.99884, mean 0.99901 |
| Query embedding in the CLI | `search` vector mode 1.7–1.8 s end to end incl. model load; wrapper first search 5.2 s, later 0.05 s |

### Store (spec 5.3) — 65,298,298 B total, every file < 50 MB
| File | Bytes |
|---|---|
| `nodes/0-32974-*.parquet` | 35,502,512 |
| `nodes/32974-262144-*.parquet` | 20,533,874 |
| `relationships/0-786432-*.parquet` | 7,500,810 |
| `relationships/786432-1048576-*.parquet` | 1,755,382 |
| manifest, schema, lock/marker files, WAL | 5,720 |

Phase A store was 13.7 MB; INT8 vectors (18.7 MB raw) cost ~51 MB on disk. FLOAT32 in a temp store: 311.2 MB, largest file 102.4 MB. Load time 131.5 s (vectors 13.7 s, full-text index 0.3 s, vector index 0.6 s, compaction 9.8 s); read-only open 3.6–3.7 s (Phase A 1.8 s).

### Vector decision (spec 5.3 table, in order)
Option 1 taken: **full INT8 vectors in the committed store**. Conditions: INT8 cosine index works (yes); recall@10 INT8 60% vs FLOAT32 57% on the 30 questions, i.e. not worse (requirement: at most 2 points worse); every file < 50 MB and total < 95 MB (35.5 MB / 65.3 MB). Quantisation: per-vector L2 normalisation, x127, round to nearest, clip to [-127, 127] (`embed.quantize`).

### SEARCH latency (warm read-only connection, query vector precomputed)
fulltext mean 1.09 s (max 1.17); vector 0.036 s (max 0.038); hybrid native 1.11 s; hybrid client 1.07 s. Spec 5.2 target < 1 s: met by vector, **missed by full-text/hybrid by ~0.1 s** (Relate-internal, see above).

### Recall (30 questions; recall@k = share with an acceptable label in the top k)
| Mode | @1 | @5 | @10 |
|---|---|---|---|
| fulltext | 17% | 27% | 40% |
| vector | 20% | 43% | **60%** |
| hybrid (native COMBINE) | 20% | 40% | 47% |
| hybrid (client RRF) | 20% | 40% | 47% |
| hybrid + graph filter (no mathbox) | 27% | 43% | 57% |

Experiments (exact numpy cosine, FLOAT32): without the bge query instruction recall@10 drops to 30%; adding the spec 9.2 `[Section: ...]` prefix to the embedded texts drops it to 47% -> neither adopted. Standard analyzer instead of english: same 12/30 full-text hits, 0.86 s instead of 1.03 s -> english kept. Name queries (supplementary, e.g. "Wilson's theorem"): fulltext 80%, vector 90%, hybrid 80% recall@10.

The "no mathbox" column is favourable by construction (every expected label is in the main body).

### FR-36 (10 "without the axiom of choice" questions, top 10 each)
| Mode | choice-using results, search only | with graph filter `usesChoice = false` | expected choice-free theorem found (of 6): only / filtered |
|---|---|---|---|
| fulltext | 33/100 | 0/100 | 2 / 2 |
| vector | 29/100 | 0/100 | 5 / 5 |
| hybrid | 32/100 | 0/100 | 4 / 5 |

Every one of the 10 questions had at least one choice-using result in its search-only top 10, in every mode.

### Hybrid choice (spec 9.3)
Native COMBINE kept as the hybrid implementation (`HYBRID_DEFAULT = "native"`): 0/30 errors, 0/30 order changes on a repeat run, max 1.20 s (< 2 s), recall identical to client RRF (rankings and scores agree in the unit test), enabled by `preview="hybrid-search"` in code (no extra user step; CLI users need `--preview hybrid-search`). Client RRF stays available via `--hybrid client`. The CLI and wrapper **default to `vector` mode**, because it measured best (60% vs 47% recall@10) and is 30x faster.

### MCP
- Native: `relate-mcp 1.5.0`, tools `read_cypher` (params `statement`, `parameters`, `timeout_seconds`) and `get_schema`; `write_cypher` not exposed with `--read-only`. initialize + list_tools 3.7 s. 9 questions answered (2p2e4: 15 axioms/29 definitions; zorn chain `zorn -> numth3 -> cardeqv -> axac3 -> ax-ac2`; 1,423 of 48,591 theorems use choice; ax-groth by section; full-text SEARCH; Check nodes). `CREATE ...`, `MATCH ... SET ...` and `CREATE INDEX ...` all refused with isError "Only MATCH queries are allowed for read-query".
- Wrapper: `axiomtrace 0.1.0`, 6 tools, initialize + list_tools 1.8 s; spec 10.5 A1–A4 + filtered search + validation status + hostile input all answered. Transcript: `docs/mcp-session.md`.

## Go/No-Go step 5
| Check | Result |
|---|---|
| (a) full-text SEARCH, 10 questions, >= 7/10 in top 10 | **FAIL: 5/10** (q01–q10, fixed before running; 12/30 over all 30). Questions that paraphrase a statement without the theorem's name rarely share words with the cleaned description (math removed). With names, full-text gets 8/10. |
| (b) vector SEARCH looks reasonable | Yes, on the full 48,589-vector store: e.g. "every vector space has a basis" -> lbsex, lbsexg, lbsss, exsslsb, islbs2; "Zorn's lemma" `alt` -> zorng, zorn2g; 60% recall@10 |
| (c) scripted MCP question/answer, native + wrapper | PASS (`python scripts/mcp_demo.py --all`, exit 0) |
| (d) several read-only processes at once | PASS: native `relate serve --read-only` + wrapper both open, 2 Python processes holding the store 4 s each (overlapping, open 5.5 s under contention), relate CLI `--read-only` query during the overlap; all answered correctly (`scripts/concurrency_check.py`). No single-process fallback needed. |

Spec 14 says step 5 does not switch projects; its listed fallbacks concern vector, wrapper and concurrency, all of which passed. The (a) shortfall is reported, not hidden: the decision to rely on vector search as default is the practical response.

## Phase A leftovers
- `pip install .`: fresh venv in %TEMP%: `--no-deps` install 11 s, then pinned deps (wheels only) 75 s, venv 294 MB, `pip check` clean; `axiomtrace stats`, `why zorn ax-ac2`, `search` and (from another cwd with `AXIOMTRACE_HOME`) `axioms 2p2e4 --json` all work. Bug found and fixed: data paths were derived from `__file__`, which points into site-packages after install.
- `scripts/build_all.sh` via `C:\Program Files\Git\bin\bash.exe`: exit 0 in 213 s (fetch 1, parse 15, closure 10, embed 4 with cache, load 155, verify 28). Rebuilt store counts equal Phase A (48,591 Theorem, 126 Axiom, 1,480 Definition, 1,966 Section, USES 922,775, IN_SECTION 50,197, CHILD_OF 1,944); verify random 200: ax 200/200, df 200/200; 2p2e4 15 ax; FR-21 100/100.

## Deviations from the spec
- `--without` accepts `choice` (none of ax-ac/ac2/cc/dc) besides a literal axiom; `alt` and `alternatives_without` default to `choice`, not `ax-ac2`: only 339 of the 1,423 choice-using theorems use ax-ac2 (1,016 use ax-cc, 88 ax-dc, 9 ax-ac), so "without ax-ac2" would still return choice-dependent theorems.
- Default search mode is `vector`, not hybrid (measured).
- The third eval column "hybrid + graph filter" uses `--no-mathbox` (no better general graph filter for unconstrained questions); FR-36 uses `usesChoice = false`.
- Questions are in `eval/questions.jsonl` (spec 9.4 said `.yaml`); written by the AI, not reviewed by the user yet (spec asks the user to check 10).
- No `rawComment`/`contributors` properties (store size); `mathStrings` count added.
- `read_cypher` pass-through is not in the wrapper (concurrency works, so spec 6.3 does not require it).
- `oracle_match` in answers comes from the full metamath-exe comparison recorded in `data/meta.json` (all 48,591 equal); only 200 `(:Check)` nodes are in the store.

## Open issues
- Full-text and hybrid SEARCH take ~1.1 s per query regardless of the query (Relate 1.5 implementation); spec target < 1 s missed.
- Go/No-Go 5(a) below threshold (5/10). Hybrid (47%) is worse than vector alone (60%) because the weak full-text list dilutes the fusion; weighting (`WEIGHT`) was not tuned, to avoid fitting the small question set.
- First vector search needs the ~65 MB model download (network once); afterwards everything runs offline.
- `why --k n` returns one chain (Relate `SHORTEST k` behaviour above).
- The question sets are small and author-written; numbers show a trend only.
- MCP host configs in `docs/mcp-hosts.md` were not tried in Claude Code/Desktop/Cursor.
- Telemetry: untouched (the relate CLI still prints its notice); user decision pending.
- Every rebuild renames the parquet files and changes `data/meta.json` timestamps.

## 20 random cleaned descriptions (seed 20261207)
| label | raw comment (whitespace-collapsed, cut at 300 chars) | cleaned `text` | math strings removed |
|---|---|---|---|
| `xp2dju` (Theorem) | Two times a cardinal number. Exercise 4.56(g) of [Mendelson] p. 258. (Contributed by NM, 27-Sep-2004.) (Revised by Mario Carneiro, 29-Apr-2015.) | Two times a cardinal number. Exercise 4.56(g) of Mendelson. | 0 |
| `fcod` (Theorem) | Composition of two mappings. (Contributed by Glauco Siliprandi, 26-Jun-2021.) | Composition of two mappings. | 0 |
| `icocncflimc` (Theorem) | Limit at the lower bound, of a continuous function defined on a left-closed right-open interval. (Contributed by Glauco Siliprandi, 11-Dec-2019.) | Limit at the lower bound, of a continuous function defined on a left-closed right-open interval. | 0 |
| `harndom` (Theorem) | The Hartogs number of a set does not inject into that set. (Contributed by Stefan O'Rear, 11-Feb-2015.) (Revised by Mario Carneiro, 15-May-2015.) | The Hartogs number of a set does not inject into that set. | 0 |
| `supeq3` (Theorem) | Equality theorem for supremum. (Contributed by Scott Fenton, 13-Jun-2018.) | Equality theorem for supremum. | 0 |
| `9ne0` (Theorem) | The number 9 is nonzero. (Contributed by SN, 22-Oct-2025.) | The number 9 is nonzero. | 0 |
| `ocv2ss` (Theorem) | Orthocomplements reverse subset inclusion. (Contributed by Mario Carneiro, 13-Oct-2015.) | Orthocomplements reverse subset inclusion. | 0 |
| `riclcl` (Theorem) | Ring isomorphism implies the left side is a ring. (Contributed by AV, 23-Jul-2026.) | Ring isomorphism implies the left side is a ring. | 0 |
| `frgpup3` (Theorem) | Universal property of the free monoid by existential uniqueness. (Contributed by Mario Carneiro, 2-Oct-2015.) (Revised by Mario Carneiro, 28-Feb-2016.) | Universal property of the free monoid by existential uniqueness. | 0 |
| `pwin` (Theorem) | The power class of the intersection of two classes is the intersection of their power classes. Exercise 4.12(j) of [Mendelson] p. 235. (Contributed by NM, 23-Nov-2003.) | The power class of the intersection of two classes is the intersection of their power classes. Exercise 4.12(j) of Mendelson. | 0 |
| `cadrot` (Theorem) | Rotation law for the adder carry. (Contributed by Mario Carneiro, 4-Sep-2016.) | Rotation law for the adder carry. | 0 |
| `rexxfr` (Theorem) | Transfer existence from a variable ` x ` to another variable ` y ` contained in expression ` A ` . (Contributed by NM, 10-Jun-2005.) (Revised by Mario Carneiro, 15-Aug-2014.) | Transfer existence from a variable to another variable contained in expression. | 3 |
| `dalemeea` (Theorem) | Lemma for ~ dath . Frequently-used utility lemma. (Contributed by NM, 11-Aug-2012.) | Lemma for dath. Frequently-used utility lemma. | 0 |
| `dfdisjALTV4` (Theorem) | Alternate definition of the disjoint relation predicate, cf. ~ dffunALTV4 . (Contributed by Peter Mazsa, 5-Sep-2021.) | Alternate definition of the disjoint relation predicate, cf. dffunALTV4. | 0 |
| `idlmhm` (Theorem) | The identity function on a module is linear. (Contributed by Stefan O'Rear, 4-Sep-2015.) | The identity function on a module is linear. | 0 |
| `hlhilsmul2` (Theorem) | Scalar multiplication for the final constructed Hilbert space. (Contributed by NM, 22-Jun-2015.) (Revised by Mario Carneiro, 28-Jun-2015.) | Scalar multiplication for the final constructed Hilbert space. | 0 |
| `frins2f` (Theorem) | Well-Founded Induction schema, using implicit substitution. (Contributed by Scott Fenton, 7-Feb-2011.) (Revised by Mario Carneiro, 11-Dec-2016.) | Well-Founded Induction schema, using implicit substitution. | 0 |
| `nn0ltp1ne` (Theorem) | Nonnegative integer ordering relation. (Contributed by BTernaryTau, 24-Sep-2023.) | Nonnegative integer ordering relation. | 0 |
| `wevsev` (Theorem) | If ` R ` is a well-ordering of the universe, then ` S ` is a set-like well-ordering of the universe. This is the ZFC version of (3 ` -> ` 4) in ~ https://tinyurl.com/hamkins-gblac . (Contributed by BTernaryTau, 18-Sep-2026.) | If is a well-ordering of the universe, then is a set-like well-ordering of the universe. This is the ZFC version of (3 4) in. | 3 |
| `lclkrs2` (Theorem) | The set of functionals with closed kernels and majorizing the orthocomplement of a given subspace ` Q ` is a subspace of the dual space containing functionals with closed kernels. Note that ` R ` is the value given by ~ mapdval . (Contributed by NM, 12-Mar-2015.) | The set of functionals with closed kernels and majorizing the orthocomplement of a given subspace is a subspace of the dual space containing functionals with closed kernels. Note that is the value given by mapdval. | 2 |
