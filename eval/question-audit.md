# Audit of `eval/questions.jsonl` (30 search questions)

> **Status:** independent AI audit, **not a human review**. Generated on 2026-12-06 by a fresh
> headless Claude Code session (`claude -p`), separate from the session that wrote the questions
> (same tool and model family, so this is an independent pass, not an independent reviewer). Its input was only
> the 30 questions, their expected labels, and each label's set.mm statement and preceding comment
> (extracted from the pinned `set.mm`), plus read-only grep access to `set.mm` itself to look up
> `$e` hypotheses and competing theorems. It was **not** shown any search results or recall numbers.
> The key alternative labels (canthwdom, sbthb, wilthimp, lbsexg, prminf, prminf2, efipi, rucALT,
> ftc2nc, basellem9, cayley) were re-checked afterwards to exist as `$p` statements in `set.mm`.
> The questions and expected labels were **not changed** after this audit and nothing was re-tuned;
> `eval/results.md` still scores against the original lists.
> **Update 2026-12-06:** the lists of q04, q17, q19 and q22 were later fixed and re-scored; see the changelog at the end.

This audit was done by a separate AI pass (Claude), not a human, in a session separate from the one that wrote the questions. I read each question's expected label(s), statement, and comment from `audit_input.json`. I then grepped `set.mm` for three things: the `$e` hypotheses of deduction-form theorems (`ph -> ...`), other theorems with the same or equivalent statement (closed, deduction, and biconditional forms, ALT/choice-free versions, lemmas with identical conclusions, and mathbox variants), and other theorems whose comments name the same result. Every alternative label listed below was confirmed to exist in `set.mm` as a `$p` statement. Under the scoring rule (any expected label in the top 10), a missing alternative matters most when it has the same statement as an expected label or matches the question's wording more literally. In those cases I gave the verdict "problem". Missing variants that are weaker, more specialised, or lemmas got "minor".

## Summary

| id | question (short) | expected | match | ambiguity | leak | natural | verdict |
|---|---|---|---|---|---|---|---|
| q01 | no surjection onto power set | canth | yes | canthwdom (equivalent per its comment), canth2/canth2g missing | no | yes | minor |
| q02 | Zorn's lemma | zorn, zorn2, zorng, zorn2g | yes | zornn0, zornn0g missing | no ("Zorn's lemma" is the name) | yes | minor |
| q03 | non-constant complex poly has a root | fta | yes | none equivalent | no | yes | ok |
| q04 | infinitely many primes | infpn, infpn2, prmunb | yes | **prminf** (`Prime ~~ NN`, "There are an infinite number of primes"), prminf2, prmunb2 missing | mild ("infinitely many prime numbers" is in the comment, but it is standard wording) | yes | problem |
| q05 | sqrt 2 not rational | sqrt2irr, sqrt2irr0 | yes | none | no | yes | ok |
| q06 | gcd is a linear combination | bezout | yes | none equivalent (bezoutr/bezoutr1 are converse-type facts) | no | yes | ok |
| q07 | Wilson's theorem (iff) | wilth | yes (wilth uses `N \|\| (N-1)!+1`) | wilthimp (forward direction, literally "`(p-1)! mod p = -1 mod p`") missing | no | yes | minor |
| q08 | Fermat's little theorem | fermltl | yes | fermltlchr is a ring-characteristic version, not equivalent | no | yes | ok |
| q09 | Pythagorean triples formula | pythagtrip | yes | none | no | yes | ok |
| q10 | mutual injections ⇒ same cardinality | sbth | yes | sbthb (biconditional form) missing; sbthfi is a finite special case | mild ("same cardinality" is in the comment) | yes | minor |
| q11 | every set can be well-ordered | weth, numth3 | yes | numth/numth2 are related but different statements | no | yes | ok |
| q12 | every vector space has a basis | lbsex | yes | lbsexg (same, with a CHOICE hypothesis; same comment wording) missing | the question equals the comment's first sentence, but that is the standard statement | yes | minor |
| q13 | IVT, sign change ⇒ zero | ivth, ivth2, ivthle | partial (expected theorems hit an arbitrary value U, and the question asks about a zero) | ivthle2, ivthALT missing | no | yes | minor |
| q14 | bounded infinite set of reals has an accumulation point | bwth | partial (bwth is about infinite subsets of a compact space) | no real-specific version exists | no | yes | minor |
| q15 | compact ⇔ closed and bounded in ℂ | cnheibor | yes | reheibor (ℝ), rrnheibor, heibor are not ℂ | mild ("closed and bounded" is in the comment, standard) | yes | ok |
| q16 | binomial expansion | binom | yes | binomcxp (generalised), binom1p (special case) are not equivalent | no | yes | ok |
| q17 | e^(iπ) = −1 | eulerid | partial (eulerid says `exp(iπ)+1 = 0`) | **efipi** (`exp(i·π) = -1`, the literal statement) missing | no | yes | problem |
| q18 | triangle inequality for abs | abstri, abstrii, abstrid | yes | none with the same statement | no | yes | ok |
| q19 | reals are uncountable | ruc | yes | **rucALT** (identical statement `NN ~< RR`) missing; ruclem13 (no surjection ℕ→ℝ) missing | no | yes | problem |
| q20 | Euclid's lemma | euclemma | yes | none | mild (close to the comment, but textbook phrasing) | yes | ok |
| q21 | unique prime factorisation | 1arith, 1arith2 | yes | 1arithufd (mathbox, UFD setting) is not the integer statement | no | yes | ok |
| q22 | ∫ f′ = f(b) − f(a) | ftc2, ftc1 | ftc2 yes; **ftc1 no** (FTC part 1) | **ftc2nc** (identical statement, choice-free), ftc2re, ftc2ditg missing | mild ("integral of the derivative" is in the comment) | yes | problem |
| q23 | mean value theorem | mvth | yes | cmvth (Cauchy MVT) is a generalisation, not equivalent | no | yes | ok |
| q24 | prime number theorem | pnt | yes | pnt2/pnt3 (Chebyshev θ/ψ forms) are different statements | no | yes | ok |
| q25 | Basel problem | basel | yes | basellem9 (identical statement, a lemma) missing | no | yes | minor |
| q26 | Tychonoff | ptcmp, ptcmpg | yes | ptcmpfi (finite products only) does not fit "arbitrary" | mild ("product of compact spaces is compact", standard) | yes | ok |
| q27 | Baire category theorem | bcth, bcth2, bcth3 | yes | none further | mild ("countable union" of "rare closed subsets" in the comment) | yes | ok |
| q28 | Cayley's theorem | cayleyth | yes | cayley (constructive version of the same theorem) missing | no | yes | minor |
| q29 | Lagrange's theorem | lagsubg | yes | lagsubg2 (index product formula) is related, not the divisibility | mild (close paraphrase of the comment, but textbook phrasing) | yes | ok |
| q30 | four-square theorem | 4sq | yes | 4sqlem19 (`NN0 = S`) is an internal lemma | no | yes | ok |

## Notes on minor and problem items

### q04 (problem)
- The question "there are infinitely many prime numbers" is matched most directly by **prminf** (`|- Prime ~~ NN`, comment: "There are an infinite number of primes. Theorem 1.7 in [ApostolNT]"). It is not in the expected list.
- Also missing: **prminf2** (`|- Prime e/ Fin`, "The set of prime numbers is infinite") and **prmunb2** (`A e. RR -> E. p e. Prime A < p`, "The primes are unbounded").
- The expected `infpn2` has its set S defined by a hypothesis, so prminf is arguably the canonical answer. An engine that ranks prminf/prminf2 first would still probably score a hit, but the expected set clearly leaves out the best answer.
- Fix: add prminf, prminf2, and prmunb2.

### q17 (problem)
- The question asks for "e^(iπ) equals minus one". That is literally **efipi**: `|- ( exp ` ( _i x. _pi ) ) = -u 1`.
- The expected eulerid is the `+ 1 = 0` form, and efipi is missing.
- A correct top answer (efipi) would only score if eulerid also appears in the top 10.
- Fix: add efipi.

### q19 (problem)
- **rucALT** has exactly the same statement as ruc (`|- NN ~< RR`). Its comment is "Alternate proof of ~ ruc" (new usage discouraged).
- **ruclem13** (`|- -. F : NN -onto-> RR`) is the function version that ruc's comment itself points to.
- Neither is expected. A search engine cannot tell ruc and rucALT apart from their statements.
- Fix: add rucALT, and optionally ruclem13 and rpnnen.

### q22 (problem)
- The question describes FTC part 2 only. **ftc1** (the derivative of the integral function equals F) does not match the question and should not be accepted; listing it inflates the hit rate.
- Missing:
  - **ftc2nc**: identical statement; the comment says "Choice-free proof of ~ ftc2" (mathbox).
  - **ftc2re**: "The Fundamental Theorem of Calculus, part two, for functions continuous on D".
  - **ftc2ditg**: directed-integral analogue of ftc2.
- Fix: remove ftc1; add ftc2nc, ftc2re, and ftc2ditg.

### q01 (minor)
- The question's wording ("no surjection") matches canth exactly.
- **canthwdom** (`|- -. ~P A ~<_* A`) says the same thing via weak dominance; its comment says it is "equivalent to ~ canth".
- **canth2** and **canth2g** (`A ~< ~P A`) are the usual textbook form of Cantor's theorem.
- Consider adding canthwdom.

### q02 (minor)
- **zornn0** and **zornn0g** (Zorn's lemma for nonempty chains/sets) are missing.
- The four expected labels already cover the main forms, so the risk of a false miss is low.

### q07 (minor)
- wilth fits the "iff" in the question.
- **wilthimp** (`P e. Prime -> ( ( ! ` ( P - 1 ) ) mod P ) = ( -u 1 mod P )`) fits the "congruent to minus one modulo p" wording more literally, but it only proves one direction.
- Consider adding wilthimp as acceptable.

### q10 (minor)
- **sbthb** (`( A ~<_ B /\ B ~<_ A ) <-> A ~~ B`, "Schroeder-Bernstein Theorem and its converse") is a fully valid answer and is missing.
- "same cardinality" also appears in sbth's comment, though it is standard wording.

### q12 (minor)
- **lbsexg** (`( CHOICE /\ W e. LVec ) -> J =/= (/)`) has the comment "Every vector space has a basis", the same as lbsex. It is not expected.
- The question is also word-for-word the comment's first sentence. That sentence is the standard name of the result, so I do not count it as a real leak.

### q13 (minor)
- The question asks about a sign change and a zero. ivth/ivth2/ivthle give `F ` c = U` for any U strictly or weakly between F(A) and F(B) (ivth.9: `( F ` A ) < U /\ U < ( F ` B )`), so a zero is the special case U = 0. The match is acceptable but partial.
- **ivthle2** (weak inequality, decreasing case) and **ivthALT** (alternate proof, closed form) are missing. The expected list includes three of the four ivth cases but not the fourth, which is inconsistent.
- signsply0 (a positive root of a real polynomial with sign-changing end coefficients) is polynomial-specific and does not need to be added.

### q14 (minor)
- bwth is the compact-topological-space form (an infinite subset of a compact space has a limit point). The question's "bounded infinite set of real numbers" is the classical real-line form, which set.mm does not have as a separate theorem.
- bwth is the only reasonable answer, so the label is fine, but the match is only partial.

### q25 (minor)
- **basellem9** has exactly the same statement (`sum_ k e. NN ( k ^ -u 2 ) = ( ( _pi ^ 2 ) / 6 )`) and is the last lemma before basel.
- A statement-based engine may rank it level with basel. Consider accepting it.

### q28 (minor)
- **cayley** ("Cayley's Theorem (constructive version)", explicit isomorphism onto a subgroup of the symmetric group) is the same theorem and is missing.

COUNTS ok=17 minor=9 problem=4
PROBLEM_IDS q04,q17,q19,q22


## Sensitivity note (not a re-scoring)

> **Superseded** by the 2026-12-06 label fix and re-score (see the changelog below); kept for the record.

Computed from the per-question ranks in `eval/results.md`, unchanged. Dropping the 4 "problem"
questions (q04, q17, q19, q22) leaves 26 questions:

| Mode | recall@10, all 30 | recall@10, 26 without "problem" items |
|---|---|---|
| full-text (BM25) | 40% (12/30) | 42% (11/26) |
| vector (INT8, default) | 60% (18/30) | 58% (15/26) |
| hybrid, native `COMBINE` | 47% (14/30) | 50% (13/26) |
| hybrid, client RRF | 47% (14/30) | 50% (13/26) |
| hybrid + graph filter (no mathbox) | 57% (17/30) | 58% (15/26) |

The ranking of the modes does not change. Two caveats, in opposite directions:
- q22: the vector-mode hit (rank 2) is `ftc1`, which this audit says should not be accepted.
  Whether `ftc2` is also in that top 10 is not recorded (`results.json` keeps only the top 3).
- Missing equivalent labels (efipi, rucALT, prminf, ...) can only turn misses into hits; they were
  not added, so the official numbers may understate recall slightly on those items.

## Changelog: 2026-12-06 label fix and re-score

The owner approved fixing the expected-label lists of the 4 "problem" questions. Every new
label was first checked to exist as a `Theorem` node (with a vector) in `data/axiomtrace`. All 8 exist.
`prminf2`, `prmunb2`, `ftc2nc` and `ftc2re` are mathbox theorems, so the
"no mathbox" mode cannot return them.

| id | old expected | new expected | why (from the audit) |
|---|---|---|---|
| q04 | infpn, infpn2, prmunb | infpn, infpn2, prmunb, prminf, prminf2, prmunb2 | prminf (`Prime ~~ NN`) is the most direct match; prminf2 and prmunb2 state the same result |
| q17 | eulerid | eulerid, efipi | efipi (`exp(i·π) = -1`) is the literal statement of the question |
| q19 | ruc | ruc, rucALT | rucALT has the identical statement `NN ~< RR` |
| q22 | ftc2, ftc1 | ftc2, ftc2nc, ftc2re, ftc2ditg | ftc1 is FTC part 1 and does not match; ftc2nc (identical), ftc2re and ftc2ditg are FTC part 2 variants |

Not changed: the wording of every question, the other 26 expected lists (including the 9
"minor" items q01, q02, q07, q10, q12, q13, q14, q25, q28), the model, the indexes, the
modes and every search parameter. Nothing was tuned. The only code change was that
`eval/run_eval.py` now stores the top-10 labels per question in `results.json`, not just the top 3.
Re-run: `.venv\Scripts\python.exe eval\run_eval.py --float32 --experiments` (the same flags
as the previous run; 11.9 min). The old numbers come from the previous `eval/results.md`.

### Recall, old -> new (30 questions)

| Mode | recall@1 | recall@5 | recall@10 |
|---|---|---|---|
| fulltext | 17% -> 17% | 27% -> 27% | 40% -> 40% |
| vector (INT8, store) | 20% -> 20% | 43% -> 40% | 60% -> 57% |
| hybrid (native COMBINE) | 20% -> 20% | 40% -> 40% | 47% -> 47% |
| hybrid (client RRF) | 20% -> 20% | 40% -> 40% | 47% -> 47% |
| hybrid + graph filter (no mathbox) | 27% -> 27% | 43% -> 43% | 57% -> 53% |
| FLOAT32 in a temp store, Relate vector index | 20% -> 20% | 40% -> 37% | 57% -> 53% |
| FLOAT32 exact (numpy) | 20% -> 20% | 40% -> 37% | 57% -> 53% |
| INT8 exact (numpy) | 20% -> 20% | 43% -> 40% | 60% -> 57% |
| FLOAT32 exact, no bge query instruction | 13% -> 13% | 27% -> 27% | 30% -> 30% |
| FLOAT32 exact, `[Section: ...]` prefix on texts | 10% -> 13% | 33% -> 30% | 47% -> 43% |

Go/No-Go 5(a) (full-text, q01-q10): 5/10 -> 5/10, still FAIL. q04 is the only fixed question in that range,
and it was already a hit. The name queries and FR-36 numbers were also unchanged
(they do not use `questions.jsonl`).

The variant rows store no per-question ranks. For the `[Section: ...]` row, recall@1 rose
from 3/30 to 4/30, so a new label (probably prminf for q04 or efipi for q17) ranked first there. This was
not recorded, so it is not verified.

### New ranks for the fixed questions (rank of first acceptable label; - = not in top 10)

| id | fulltext | vector | hybrid (native) | hybrid (client RRF) | hybrid + graph filter |
|---|---|---|---|---|---|
| q04 | 2 (infpn2) | 1 (infpn2) | 1 (infpn2) | 1 (infpn2) | 1 (infpn2) |
| q17 | - | - | - | - | - |
| q19 | - | 5 (ruc) | - | - | - |
| q22 | - | - | - | - | - |

- q04: the first hit was already an original label in every mode. prminf is also in the top 10 everywhere
  (rank 3 or 4), and prminf2 is at rank 7 in vector mode.
- q17: neither eulerid nor efipi is in the top 10 of any mode.
- q19: unchanged. ruc is at rank 5 in vector mode, and rucALT is not in any top 10.
- q22: the old hits were both `ftc1` (vector rank 2, graph filter rank 8). After removing
  ftc1, no FTC part 2 label (ftc2, ftc2nc, ftc2re, ftc2ditg) is in the top 10 of any mode,
  so q22 is now a miss everywhere. This one question explains every recall drop above.
