# Phase A notes (Day 1–2): parse → closure → Relate store → verify

All numbers below were measured on the development PC (Windows 10, Xeon E5-2686 v4,
Python 3.11.9, relate-db 1.5.0, relate CLI 1.5.0) on 2026-12-05 (UTC+8).
The machine-readable copy is `data/meta.json`; the human-readable report is
`validation/report.md` (both generated).

## What was built

| Piece | File(s) | Notes |
|---|---|---|
| Fetch (FR-01) | `axiomtrace/fetch.py` | Pinned set.mm commit `e8e63547…`; verifies size 52,294,133 B and SHA-256 `dc5ae229…`; refuses a mismatch; writes `data/meta.json`. File goes to `.cache/` (ignored). |
| Parser (FR-02/03/04) | `axiomtrace/parse.py` | Pure Python. Comments, `$c $v $f $e $d $a $p ${ $}`, refuses `$[ $]`, decorated section headers (4 levels), mathbox detection, preceding description comment, normal + compressed proofs. Compressed proofs are fully decoded (letters, `Z` saves, back-references) and checked with a stack simulation that uses each assertion's mandatory-hypothesis count; every label must be an earlier assertion or an in-scope hypothesis. It does not unify formulas (not a proof verifier). |
| Closure (FR-10/11) | `axiomtrace/closure.py` | One pass in file order with Python-int bitsets over all `\|-` `$a`; ax-*/df-* sets, `depth`, `usesChoice` (ax-ac, ax-ac2, ax-cc, ax-dc), `usesGroth` (ax-groth flagged separately). |
| Load (FR-05/06/71) | `axiomtrace/load.py` | Directory store built in `build/staging/axiomtrace/`, count-checked, compacted with `relate clone`, then swapped into `data/axiomtrace/`. Batched `UNWIND $rows` (5,000 rows), uniqueness constraints first. |
| Verify (FR-20/21/22) | `axiomtrace/verify.py`, `axiomtrace/report.py` | Oracle parser for raw `show trace_back … /axioms /essential` output (reads `.txt` or `.gz`), 200 random (seed 20261207) / stratified 500 / `--all`, ax-* and df-* compared separately, `validation/sample.csv`, `(:Check)` nodes, FR-21 in-graph cross-check. |
| Queries / CLI | `axiomtrace/query.py`, `axiomtrace/cli.py` | `axiomtrace fetch|parse|closure|load|stats|axioms <label>|why <label> <axiom>|verify` (`python -m axiomtrace …` works without installing). |
| Chain timing | `scripts/time_chains.py` | 20 theorems that use ax-ac2 (seed 20261207), Python client + optional relate CLI, `validation/chains.csv`. |
| Build scripts | `scripts/build_all.ps1`, `scripts/build_all.sh` | fetch → parse → closure → load → verify. `build_all.ps1` ran end to end: exit 0 in 148 s (set.mm already cached). |
| Tests | `tests/` | 24 `unittest` tests on a hand-written `tiny.mm` (normal proof, compressed proof with `Z`, `$e` hypothesis in a compressed proof, `${ $}` scope, comments, part/chapter/section/subsection headers, a mathbox header, classification, closure, decoder and error cases) and on the 2-block oracle fixture. Run: `python -m unittest discover -s tests -t .` |

## Measured numbers

### Go/No-Go step 1: parse — PASS
| Item | Value |
|---|---|
| `$a` / `$p` | 3,094 / 48,595; diff vs metamath-exe reference **0 / 0** |
| Classes | Axiom 126, Definition 1,480, OtherAxiom 0, Syntax 1,488, Theorem 48,591, SyntaxTheorem 4 (`weq`, `wel`, `bj-0`, `sn-wcdeq`) |
| Typecodes of `$a`/`$p` | `\|-` 50,197; `class` 1,388; `wff` 104 (no `setvar` `$a`) |
| Proofs | 48,595 compressed, 0 normal; 9,952,790 proof steps; 1,064,061 `Z` markers |
| Decode errors / unresolved references / `?` steps | **0 / 0 / 0** |
| USES edges (Theorem → `\|-` assertion, deduplicated) | 922,775 (syntax references, not loaded: 616,262) |
| Sections | 1,966 (21 parts); mathboxes 58 owners; 17,248 mathbox theorems |
| Empty description comments | 0 theorems |
| Parse time | ~14 s |

### Closure
| Item | Value |
|---|---|
| Time | 7.7 s total (bitset DP itself 0.33 s; the rest is set extraction) |
| ax-* labels in the file | 126 (full list in `validation/report.md`) |
| Choice axioms present | ax-ac, ax-ac2, ax-cc, ax-dc; ax-groth present |
| Theorems using choice / ax-groth | 1,423 / 22 |
| Deepest USES chain (`depth` max) | 464 (`hlathil`), below the 500 default traversal limit; FR-14 fallback not needed so far |

### Go/No-Go step 2: store — PASS
| Item | Value |
|---|---|
| Nodes / relationships | 50,197 Assertion (48,591 Theorem, 126 Axiom, 1,480 Definition) + 1,966 Section + 1 Build (+200 Check); USES 922,775, IN_SECTION 50,197, CHILD_OF 1,944 (+200 CHECKS) — all equal to parser counts |
| Load time | ~93 s (USES edges ~64 s, ~14k edges/s) + `relate clone` compaction ~5 s |
| Store size | 13.7 MB in 10 files; largest file 7.5 MB (`relationships/*.parquet`) |
| Read-only open | 1.8 s (Python client, open + first query) |

### Go/No-Go step 3: oracle — PASS
Oracle: metamath-exe commit `580b4bd5…` ("Metamath - Version 0.200.pre 17-Aug-2026"),
`show trace_back <label> /axioms /essential` for every `$p`, same set.mm commit.

| Sample | ax-* equal | df-* equal |
|---|---|---|
| random 200 (seed 20261207) | **200/200** | **200/200** |
| stratified 500 (200 random + 100 choice + 100 mathbox + 100 deepest) | 500/500 | 500/500 |
| all theorems in the oracle file | **48,591/48,591** | **48,591/48,591** |
| `2p2e4` smoke test (FR-23) | 15 ax-* (ax-mp ax-1 ax-2 ax-3 ax-gen ax-4 ax-5 ax-6 ax-7 ax-8 ax-9 ax-ext ax-1cn ax-addcl ax-addass), 29 df-* — equal | |

The `/essential` question is settled empirically: closure over references to
`|-`-typed assertions only (ignoring syntax `$a`/`$p` and `$f`/`$e`) reproduces
metamath's `/axioms /essential` list exactly for every theorem. Before the oracle
arrived, 5 Metamath Proof Explorer pages (`2p2e4`, `zorn`, `canth`, `fta`,
`friendship`, "This proof depends on axioms/definitions") were also spot-checked and
matched exactly (informational only; those pages may come from another set.mm version).

`(:Check)` nodes: `MATCH (c:Check) RETURN c.match, count(*)` → `true, 200`.

### FR-21 in-graph cross-check — PASS
50 reachable + 50 unreachable (theorem, axiom) pairs per our closure, checked with
`MATCH p = SHORTEST 1 (t:Theorem {label:$t})-[:USES]->+(a:Axiom {label:$a})`:
**100/100 agree**; mean 0.002 s, max 0.13 s (first query on a fresh connection);
unreachable pairs max 0.002 s. Extra manual negatives where both sides are large
(e.g. `hlathil` → ax-pre-sup, used by 8,433 theorems) also agree and return in < 0.15 s.

### Go/No-Go step 4: `why` chains — PASS
20 theorems using ax-ac2 (seed 20261207): 20/20 chains found, all < 5 s
(Python client max 0.13 s, mean 0.008 s; relate CLI max ~2.2 s including process
start-up and store open); chain length max 10 hops; every hop is a USES edge from the
parser. Example: `zorn → numth3 → cardeqv → axac3 → ax-ac2` (4 hops).

## Deviations from the spec

- `(:Check)` stores `ours`/`official` as ax-* **counts** plus `axMatch`, `dfMatch`,
  `match`, `oracle`, `oracleVersion`; an extra `(:Check)-[:CHECKS]->(:Theorem)` edge
  links it to the theorem. Full per-label diffs live in `validation/sample.csv`.
- Theorem nodes carry `defCount` but not the df-* list (size); the full df-* sets
  are in `build/closure.jsonl` (not committed) and were compared with the oracle.
- `t.section` is the innermost section title; the full path is on the `:Section`
  node (`path`) reachable via `IN_SECTION`. No `rawComment` property yet; `text` is
  the whitespace-collapsed description (full cleaning is FR-30, Phase B).
- Extra properties: `seq` (file order), `sid`, `mathboxOwner`, `usesGroth`,
  `usesCount`; Axiom nodes have `group` (logic/ZF/choice/TG/real/mathbox/other)
  and `isChoice`.
- New step: after building and after writing Check nodes the store is compacted with
  `relate clone` (later writes leave superseded parquet files behind: the store had
  grown from 23 MB to 68 MB after a few verify runs; compacted it is 13.7 MB).
  This needs the relate CLI; without it a warning is printed and the step is skipped.
- `build_all` stops at verify (no index/embed yet — Phase B).
- `validation/oracle/metamath_trace_back_raw.txt` (40.5 MB) is git-ignored; its
  `.gz` copy (0.8 MB) is meant to be committed and `verify` reads it when the raw
  file is absent.
- Spec 7.1 estimated ~48k theorems: measured 48,591 `|-` theorems + 4 syntax `$p`.

## Open issues

- The store directory must be committed with its marker files `.relate.lock`,
  `.relate.writer` (also under `wal/`): a copy without them fails to open
  ("read-only open requires an existing database"). The checkpointed WAL segment
  `wal/00000001.log` is not needed to open, but `.gitignore`'s global `*.log` rule
  is overridden for `data/axiomtrace/wal/*.log` so the store is committed exactly as built.
- The relate CLI prints "relate collects anonymous usage metrics; disable anytime:
  relate telemetry off". Whether to turn telemetry off (and to mention it in the
  README) is the user's decision; nothing was changed.
- Not tested yet: several read-only processes on the same directory store at once
  (Go/No-Go step 5), `relate serve --mcp`, full-text index/SEARCH, `pip install .`
  of `pyproject.toml`, and `build_all.sh` (only `sh -n` syntax-checked; the
  `.ps1` was run end to end).
- `data/meta.json` contains timestamps (`fetchedAt`, `builtAt`), so every rebuild
  changes it; the store's parquet file names change on every rebuild as well.
- Rebuilding the store drops `(:Check)` nodes until `verify` runs again
  (`build_all` does run it).
