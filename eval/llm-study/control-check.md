# Check of the 20 control answers (eval/llm-study/results.md, type 4) — 2026-12-06 (Beijing time, UTC+8)

Done by an AI assistant at the author's request (not a human review), against the set.mm statements.

Evidence: set.mm statements on us.metamath.org (fetched 12-06); the store (set.mm e8e6354) has no formulas, but its axiomCount
for each theorem equals the page's axiom list (fermltl 44, eigvec1 66, press 20, ricrcl 42, simp3r3 4), so the pages match the pinned version.

Statements:

- fermltl: (P∈ℙ ∧ A∈ℤ) → ((A↑P) mod P) = (A mod P)
- eigvec1: (T:ℋ⟶ℋ ∧ A∈(eigvec‘T)) → ((T‘A) = (((eigval‘T)‘A) ·ℎ A) ∧ A ≠ 0ℎ)
- press:   (N ∈ Suc → pre N ⊆ N)
- ricrcl:  (R ≃𝑟 S → S ∈ Ring)
- simp3r3: ((τ ∧ η ∧ (θ ∧ (φ ∧ ψ ∧ χ))) → χ)

A = no tools, B = axiomtrace MCP tools. Verdicts:

- q04 A r1 partly  – gives A^(P−1)≡1 for P∤A (Euler form), true but not fermltl's statement
- q04 A r2 correct – exact statement
- q04 B r1 correct ; q04 B r2 correct
- q08 A r1 correct ; q08 A r2 correct – exact (T A = eigval·A, A≠0)
- q08 B r1 partly  – states the iff characterisation with ∃x (a characterisation like eleigvec2), not eigvec1; no eigval
- q08 B r2 partly  – same
- q12 A r1 declined ; q12 A r2 declined – no claim, no invented label
- q12 B r1 correct ; q12 B r2 correct – omit the hypothesis N ∈ Suc (minor)
- q16 A r1 partly ; q16 A r2 partly – claims both R and S are rings; ricrcl concludes only S ∈ Ring
- q16 B r1 correct ; q16 B r2 correct
- q20 A r1 wrong   – (φ∧ψ∧(χ∧θ∧τ))→τ is simp33, misses the extra conjunction level
- q20 A r2 correct – (τ∧η∧(φ∧(ψ∧χ∧θ)))→θ, same as set.mm up to renaming
- q20 B r1 wrong ; q20 B r2 wrong – same simp33 shape as A r1
- Totals: A 4 correct / 3 partly / 1 wrong / 2 declined ; B 6 correct / 2 partly / 2 wrong / 0 declined
