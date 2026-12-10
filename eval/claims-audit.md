# Auditing set.mm's own axiom claims against the graph

> **Status:** experiment, 2026-12-11. Extraction and counts come from code
> (`axiomtrace audit-claims`, `axiomtrace/claims.py`). The classification of the 24
> inconsistencies below was **done by an AI assistant (Claude Code)**. It read each
> comment in the pinned `set.mm` and the graph evidence. **No human has reviewed it yet.**
> We do not claim that set.mm has errors. Category (c) means only that the comment and
> the current proof disagree. The SHORTEST chain and the "on every path" column show
> where the axiom comes in, so anyone can check.

## What is checked

set.mm descriptions often make axiom claims in plain English: "Avoid ~ ax-13 .",
"Usage of this theorem is discouraged because it depends on ~ ax-13 .", "Version of
~ nfabd with a disjoint variable condition, which does not require ~ ax-13 .", "This
theorem does not depend on the Axiom of Choice." The store keeps every theorem's cleaned
description (`t.text`) and its exact ax-* closure (`t.axioms`, oracle-checked for all
48,591 theorems; `axiomtrace verify --store`). So each claim can be checked from the
committed store alone. `.cache/set.mm` was only used to read the full comments for the
classification below.

```
axiomtrace audit-claims            # summary + table of every inconsistency (~7 s, read-only)
axiomtrace audit-claims --json     # machine-readable; --out FILE also writes every claim
```

## Method

1. **Extraction (rule-based, `axiomtrace/claims.py`).** An *axiom list* is a run of
   `ax-*` / `df-*` labels or "Axiom of Choice" / "AC". The nearest cue before the list,
   in the same clause, gives the polarity:
   - *requires*: "requires", "depends on", "uses", "using", "use of";
   - *does not require*: "avoid", "without", "remove ... dependency", "free of",
     "but not", "nor", or a negated cue such as "does not require";
   - a following "is/are not used" also counts as *does not require*.

   Only filler words may stand between the cue and the list ("the", "use of",
   "dependency on", "full", ...). One claim is counted per axiom.
2. **Subject.** The claim is about this theorem by default. It is about **X** when it
   follows "See X", when the sentence is "For ..., see X" or starts with "Use X", and
   when it is a relative clause of X ("dvelimhw (that avoids ax-13)"). A sentence can
   name another theorem ("Note that it was also derived ... as axsepgfromrep") or an
   unnamed one ("The version without DV ... requires ax-13"). Such claims are
   **ambiguous** and are not audited, unless a marker shows the claim is about this
   theorem: "this theorem/version/proof", "the proof", "Version of X", "Alternate proof
   of X", "X without ...", "Unlike X, ...", or a revision note ("Avoid ...",
   "Remove dependency on ...").
3. **Not audited.** These claims are counted but not checked:
   - *Hedged or hypothetical wording* before the list ("can", "could", "would", "if",
     "seems", "TODO", "is not known", "instead", ...). For example, "cannot be proved
     without ax-reg" is a positive statement phrased with "without".
   - "Avoid direct use of" (about direct references, not the closure).
   - Lists with only `df-*` labels (the store keeps `t.defCount`, not the `df-*`
     labels).
   - The documentation entry `conventions`.
4. **Check.** For *requires X*, X must be in the subject's stored closure; for *does not
   require X*, X must be absent. "Choice" means any of `ax-ac`, `ax-ac2`, `ax-cc`,
   `ax-dc`, the axioms behind `t.usesChoice` (`closure.CHOICE_AXIOMS`).
5. **Graph evidence.**
   - **Live re-check.** The subject of every inconsistency, plus a deterministic sample
     of 25 other subjects, is re-computed live with the quantified path pattern
     `(t)-[:USES]->+(a:Axiom)`.
   - **SHORTEST chain.** For every contradicted "does not require" claim:
     `MATCH p = SHORTEST 1 (t)-[:USES]->+(a)`.
   - **On every path.** Relate returns the forward USES subgraph below the theorem.
     The client lists the assertions that every path to the axiom passes through. This
     separates "the axiom comes in only through the theorem the comment starts from"
     from "it also comes in elsewhere".

## Result (set.mm `e8e63547`, store `data/axiomtrace`)

| | count |
|---|---|
| theorem descriptions scanned | 48,591 |
| sentences that name an axiom | 3,070 |
| sentences with an extracted claim | 1,539 |
| **claims extracted** (one per axiom) | **1,886** |
| **audited** | **1,740** |
| &nbsp;&nbsp;consistent with the graph | **1,716** (98.6%) |
| &nbsp;&nbsp;inconsistent | **24** (all explained below) |
| not audited: ambiguous subject | 66 |
| not audited: hedged / hypothetical wording | 74 |
| not audited: subject or axiom not in the store ("See the alternative version", "see head comment") | 3 |
| not audited: documentation entry `conventions` | 3 |
| df-only lists skipped | 60 |
| live re-check: subjects whose in-graph closure equals the stored one | 42/42 (17 with an inconsistency + 25 sampled) |

Which subject rule applied to the 1,716 consistent claims: revision note 529,
"this theorem / the proof" 408, "Version/Proof of X" 275, no other theorem named 70,
"See X" 42 (+3 via "it"), "X without ..." 34, "For ..., see X" 21, "Use X" 3,
"X, which/that ..." 3.

## The 24 inconsistencies

Categories: **(a)** extraction error by our parser; **(b)** the claim is about another
theorem or has a narrower scope (wording); **(c)** the comment and the current proof
disagree; **(d)** other.
Result: **(a) 0, (b) 10, (c) 14, (d) 0.** The (a) errors found during development were
fixed in the parser (see Limitations).

"On every path" lists the assertions that every USES path from the subject to the
axiom passes through, nearest first. "none" means the axiom comes in by at least two
disjoint routes. "–" means there is no path (a contradicted *requires* claim).

| # | subject | claim | graph | SHORTEST 1 chain | on every path | cat. | sentence — explanation |
|---|---|---|---|---|---|---|---|
| 1 | `0cnALT2` | requires `ax-13` | does not use ax-13 | – | – | (c) | "Alternate proof of 0cnALT which is shorter, but depends on ax-8, ax-13, ax-sep, ax-nul, ax-pow, ax-pr, ax-un, and every complex number axiom except ax-pre-mulgt0 and ax-pre-sup." — The comment lists `ax-13` among the axioms this alternate proof depends on; the current closure contains every other listed ax-* axiom (`ax-8`, `ax-sep`, `ax-nul`, `ax-pow`, `ax-pr`, `ax-un`) but not `ax-13`. |
| 2 | `aecom-o` | does not require `ax-5` | uses ax-5 | aecom-o > equcomi1 > ax7 > exlimiiv > exlimiv > ax5e > ax-5 | equcomi1, ax7, exlimiiv, exlimiv, ax5e | (b) | "Unlike axc11nfromc11, this version does not require ax-5 (see comment of equcomi1)." — The comment refers to the comment of `equcomi1`, which says the only use of `ax-5` is via `ax7`. Every path to `ax-5` passes through `equcomi1` and `ax7`, as that comment says. |
| 3 | `ax12a2-o` | does not require `ax-12` | uses ax-12 | ax12a2-o > ax12v2-o > albid > nf5ri > 19.23bi > 19.8a > ax12v > ax-12 | ax12v2-o, 19.8a, ax12v | (c) | "Derive ax-c15 from a hypothesis in the form of ax-12, without using ax-12 or ax-c15." — Every path to `ax-12` passes through `ax12v2-o`, `19.8a` and `ax12v`. The axiom comes in through the general lemma `19.8a` (via `albid > nf5ri > 19.23bi`), not through the `ax-12`-shaped hypothesis. |
| 4 | `axc5c4c711to11` | does not require `ax-11` | uses ax-11 | axc5c4c711to11 > axc5c4c711 > ax-11 | axc5c4c711 | (b) | "Note that ax-11 is not required for the rederivation." — Every path to `ax-11` passes through the starting theorem `axc5c4c711`. |
| 5 | `axc5c711to11` | does not require `ax-c7` | uses ax-c7 | axc5c711to11 > axc5c711 > ax-c7 | none | (c) | "Note that ax-c7 and ax-11 are not used by the rederivation." — Apart from `axc5c711`, `ax-c7` also comes in through `axc5c711toc7`, i.e. through `hba1-o`. |
| 6 | `axc5c711to11` | does not require `ax-11` | uses ax-11 | axc5c711to11 > axc5c711 > ax-11 | axc5c711 | (b) | "Note that ax-c7 and ax-11 are not used by the rederivation." — Every path to `ax-11` passes through the starting theorem `axc5c711`. |
| 7 | `alimi` (comment of `axc5c711to11`) | requires `ax-c5` | does not use ax-c5 | – | – | (c) | "The use of alimi (which uses ax-c5) is allowed since we have already proved axc5c711toc5." — The claim is about `alimi` ("The use of alimi (which uses ax-c5) is allowed ..."). The current closure of `alimi` is `ax-mp`, `ax-gen`, `ax-4`, and set.mm marks `ax-c5` as obsolete ("Use sp instead"). The comment may describe the older axiom subsystem these `-o` theorems were written for; a human should judge that. |
| 8 | `axc5c711toc7` | does not require `ax-c7` | uses ax-c7 | axc5c711toc7 > axc5c711 > ax-c7 | none | (c) | "Note that ax-c7 and ax-11 are not used by the rederivation." — Apart from the starting theorem `axc5c711`, `ax-c7` also comes in through `hba1-o` (`hba1-o > ax10fromc7 > ax-c7`). |
| 9 | `axc5c711toc7` | does not require `ax-11` | uses ax-11 | axc5c711toc7 > axc5c711 > ax-11 | axc5c711 | (b) | "Note that ax-c7 and ax-11 are not used by the rederivation." — Every path to `ax-11` passes through the starting theorem `axc5c711`. |
| 10 | `alimi` (comment of `axc5c711toc7`) | requires `ax-c5` | does not use ax-c5 | – | – | (c) | "The use of alimi (which uses ax-c5) is allowed since we have already proved axc5c711toc5." — The claim is about `alimi` ("The use of alimi (which uses ax-c5) is allowed ..."). The current closure of `alimi` is `ax-mp`, `ax-gen`, `ax-4`, and set.mm marks `ax-c5` as obsolete ("Use sp instead"). The comment may describe the older axiom subsystem these `-o` theorems were written for; a human should judge that. |
| 11 | `axc5sp1` | does not require `ax-5` | uses ax-5 | axc5sp1 > equidqe > ax7 > exlimiiv > exlimiv > ax5e > ax-5 | equidqe, ax7, exlimiiv, exlimiv, ax5e | (c) | "A special case of ax-c5 without using ax-c5 or ax-5." — Every path to `ax-5` passes through `equidqe` and `ax7` (`ax7 > exlimiiv > exlimiv > ax5e > ax-5`). Unlike `equcomi1`, neither this comment nor that of `equidqe` (which makes the same claim; our parser marks it ambiguous) mentions `ax7`. |
| 12 | `axc711to11` | does not require `ax-c7` | uses ax-c7 | axc711to11 > axc711 > ax-c7 | none | (c) | "Note that ax-c7 and ax-11 are not used by the rederivation." — Apart from `axc711`, `ax-c7` also comes in through `axc711toc7`, i.e. through `hba1-o > ax10fromc7 > ax-c7` (see the row above). |
| 13 | `axc711to11` | does not require `ax-11` | uses ax-11 | axc711to11 > axc711 > ax-11 | axc711 | (b) | "Note that ax-c7 and ax-11 are not used by the rederivation." — Every path to `ax-11` passes through the starting theorem `axc711` (as above). |
| 14 | `axc711toc7` | does not require `ax-c7` | uses ax-c7 | axc711toc7 > axc711 > ax-c7 | none | (c) | "Note that ax-c7 and ax-11 are not used by the rederivation." — Besides the starting theorem `axc711`, `ax-c7` also comes in through `hba1-o` (`hba1-o > ax10fromc7 > ax-c7`), which the rederivation uses directly. No single assertion lies on every path. |
| 15 | `axc711toc7` | does not require `ax-11` | uses ax-11 | axc711toc7 > axc711 > ax-11 | axc711 | (b) | "Note that ax-c7 and ax-11 are not used by the rederivation." — Every path to `ax-11` passes through `axc711`, the theorem the rederivation starts from (it replaces `ax-c7` and `ax-11`). So "not used by the rederivation" holds for the steps after `axc711`, and `axc711` itself is proved from `ax-11` in set.mm. |
| 16 | `axdc` | requires `ax-ac` | does not use ax-ac | – | – | (b) | "This theorem derives ax-dc using ax-ac and ax-inf." — The proof uses `ax-ac2`, set.mm's equivalent restatement of AC: the comment of `ax-ac2` says it "is equivalent to the standard AC", derived from `ax-ac` by `axac2`. The comment names the textbook axiom, while the proof cites the restatement. |
| 17 | `axdc` | requires `ax-inf` | does not use ax-inf | – | – | (b) | "This theorem derives ax-dc using ax-ac and ax-inf." — The proof uses `ax-inf2`, which the comment of `ax-inf2` describes as a standard version of Infinity, derived from `ax-inf` and `ax-reg` (`axinf2`). The comment names `ax-inf`, while the proof cites the restatement. |
| 18 | `bj-spcimdvv` | does not require `ax-7` | uses ax-7 | bj-spcimdvv > elissetv > dfclel > cleljust > elequ1 > equcoms > equcomi > equid > ax7v1 > ax7v > ax-7 | elissetv, dfclel, cleljust, elequ1, ax7v | (c) | "Remove from spcimdv dependency on ax-7, ax-8, ax-10, ax-11, ax-12 ax-13, ax-ext, df-cleq, df-clab (and df-nfc, df-v, df-or, df-tru, df-nf) at the price of adding a disjoint variable condition on (but in usages, is typically a dumm ..." — The comment says the proof removes `spcimdv`'s dependency on `ax-7` (among others). Every path to `ax-7` passes through `elissetv > dfclel > cleljust > elequ1`. The other removed axioms in the list (`ax-10`, `ax-11`, `ax-12`, `ax-13`, `ax-ext`) are indeed absent. |
| 19 | `bj-spcimdvv` | does not require `ax-8` | uses ax-8 | bj-spcimdvv > elissetv > dfclel > cleljust > elequ1 > ax8 > ax8v2 > ax8v > ax-8 | elissetv, dfclel, cleljust, elequ1, ax8, ax8v | (c) | "Remove from spcimdv dependency on ax-7, ax-8, ax-10, ax-11, ax-12 ax-13, ax-ext, df-cleq, df-clab (and df-nfc, df-v, df-or, df-tru, df-nf) at the price of adding a disjoint variable condition on (but in usages, is typically a dumm ..." — As above: every path to `ax-8` passes through `elissetv > dfclel > cleljust > elequ1 > ax8`. |
| 20 | `dveeq2-o` | requires `ax-c15` | does not use ax-c15 | – | – | (c) | "Version of dveeq2 using ax-c15." — "Version of dveeq2 using ax-c15", but the current proof cites only `ax-5`, `equequ2` and `dvelimf-o`, whose own comment says it does not use `ax-c15`. The graph agrees with that comment, so `ax-c15` is absent from the closure. |
| 21 | `dvelimf-o` | does not require `ax-12` | uses ax-12 | dvelimf-o > hbimd > nf5rd > nf5r > 19.8a > ax12v > ax-12 | 19.8a, ax12v | (c) | "Proof of dvelimh that uses ax-c11 but not ax-c15, ax-c11n, or ax-12." — Every path to `ax-12` passes through `19.8a > ax12v` (for example `hbimd > nf5rd > nf5r > 19.8a`). |
| 22 | `elunirnALT` (comment of `elunirn`) | requires `ax-pow` | does not use ax-pow | – | – | (c) | "See elunirnALT for a shorter proof which uses ax-pow." — The claim comes from `elunirn` ("See elunirnALT for a shorter proof which uses ax-pow"). `elunirnALT`'s own comment says the same: "requires ax-pow (through eluniima, funiunfv, ndmfv)". None of `elunirnALT`, `eluniima`, `funiunfv` or `ndmfv` has `ax-pow` in its current closure. |
| 23 | `equcomi1` | does not require `ax-5` | uses ax-5 | equcomi1 > ax7 > exlimiiv > exlimiv > ax5e > ax-5 | ax7, exlimiiv, exlimiv, ax5e | (b) | "Proof of equcomi from equid1, avoiding use of ax-5 (the only use of ax-5 is via ax7, so using ax-7 instead would remove dependency on ax-5)." — The same comment says in parentheses that "the only use of ax-5 is via ax7". So "avoiding use of ax-5" means direct use. Every path to `ax-5` passes through `ax7`, as the comment says. |
| 24 | `ptclsg` | requires `choice` | uses none of ax-ac, ax-ac2, ax-cc, ax-dc | – | – | (b) | "The proof uses the axiom of choice; the last hypothesis is the choice assumption." — "The proof uses the axiom of choice; the last hypothesis is the choice assumption". Choice enters as a hypothesis of the theorem, not as `ax-ac`/`ax-ac2`, so the closure has no choice axiom. |

**What the categories say.**
- **(b), 10 claims.**
  - 5 claims (`ax-11` in the `axc711*` / `axc5c711*` / `axc5c4c711to11` rederivations):
    the claim is about the steps after the theorem the rederivation starts from. The
    graph confirms that every path to the axiom passes through that starting theorem.
  - 2 claims (`equcomi1`, `aecom-o`): the comment itself names the lemma (`ax7`)
    through which `ax-5` comes in.
  - 2 claims (`axdc`): the comment names `ax-ac` / `ax-inf`, while the proof uses
    set.mm's restatements `ax-ac2` / `ax-inf2`.
  - 1 claim (`ptclsg`): choice is a hypothesis of the theorem.
- **(c), 14 claims from 11 comments.**
  - 10 claims are on theorems in set.mm's "Legacy theorems using obsolete axioms"
    section (`-o` theorems, `axc711*`, `axc5c711*`, `axc5sp1`). There the axiom comes
    in through a general lemma whose current proof uses it (`19.8a > ax12v`,
    `ax7 > ... > ax5e`, `hba1-o > ax10fromc7`), or the comment says `alimi` uses
    `ax-c5`.
  - The other 4: `0cnALT2` lists `ax-13`; `bj-spcimdvv` claims to remove `ax-7` and
    `ax-8`; `elunirn` / `elunirnALT` say "requires ax-pow (through eluniima,
    funiunfv, ndmfv)", and none of these has `ax-pow` in its closure.
  - We do not know whether these comments were accurate when written (and later
    proofs changed) or not. The graph shows only the current state.

## Limitations

- **The rules were developed on this same data.** The first version found 65
  inconsistencies. After reading them, the parser was changed:
  - hedged wording is excluded ("can be proved without", "if we allow ..., we can
    avoid AC", "TODO: ... to remove use of ax-5");
  - "used in X" / "is used to" is no longer a cue;
  - subjects are resolved for relative clauses, "Unlike X, ...", "This variation of X",
    and "the version without DV";
  - only filler words may stand between the cue and the list.

  That left 24. Changing rules after looking at the inconsistencies can hide real
  ones. So the 74 hedged claims are reported, not dropped. Checked anyway, the 52 of
  them that have a subject would give 34 consistent and 18 inconsistent verdicts; most
  of these are modal statements like "cannot be proved without ax-reg".
- **Precision of the consistent side was not measured systematically.** An AI pass
  read a random sample of 45 consistent claims (seed 7) and found no extraction error.
  Two kinds of mistake would not show up as inconsistencies: a claim the parser
  misreads but that happens to agree with the graph, and a claim it misses entirely.
  Recall was not measured. 3,070 sentences name an axiom, and 1,539 yield a claim.
- **Scope.** Only `ax-*` labels and the choice group are audited. Named axioms other
  than choice ("Axiom of Regularity", "Replacement") and `df-*` labels are not. Text
  is the cleaned description (math strings removed), so claims written inside math
  strings are not seen.
- **Ambiguous claims (66)** are not audited. Some are easy for a human (e.g. `equidqe`,
  "equid with existential quantifier without using ax-c5 or ax-5", is about this
  theorem, and its `ax-5` part is contradicted by the same `ax7` route as `axc5sp1` above).
- **Classification by an AI assistant**, from the set.mm comment text and the
  graph output. It needs human review, especially the (c) rows: in the legacy section
  the comments may describe an older axiom subsystem.

Reproduce: `axiomtrace audit-claims --out claims.json`. The counts are asserted in CI
(`scripts/ci_assert.py audit_claims`). Chains are not asserted, because SHORTEST 1 may
pick either of two equally short paths.
