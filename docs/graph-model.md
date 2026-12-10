# Axiom Trace: graph model and diagrams

Moved here from the README (section 3) so the README stays short. Every diagram below was
printed by `axiomtrace` from the committed store `data/axiomtrace/`; nothing is drawn by hand.
For an interactive view, see the [graph explorer](explorer/index.html)
(online: https://yfdcbigb.github.io/axiom-trace-relate/explorer/).

## Schema

```mermaid
flowchart LR
  T["(:Assertion:Theorem)<br/>48,591"]
  A["(:Assertion:Axiom)<br/>126"]
  D["(:Assertion:Definition)<br/>1,480"]
  S["(:Section)<br/>1,966"]
  B["(:Build)<br/>provenance"]
  C["(:Check)<br/>oracle results"]
  T -- "USES (922,775 in total)" --> T
  T -- USES --> A
  T -- USES --> D
  T -- IN_SECTION --> S
  S -- CHILD_OF --> S
  C -- CHECKS --> T
```

- Node properties: `(:Assertion:Theorem|Axiom|Definition {label, text, axioms, axiomCount,
  usesChoice, choiceAxioms, depth, mathbox, embedding, url ...})`, `(:Section)`, `(:Build)`
  (provenance: set.mm commit and SHA-256, build times), `(:Check)` (oracle results of the
  200-theorem random sample).
- Relationships: `USES` 922,775 (the proof of A uses B), `IN_SECTION` 50,197,
  `CHILD_OF` 1,944, `CHECKS` 200. (`IN_SECTION` also links axioms and definitions to their
  section; the diagram shows the theorem case only.)
- "Which axioms does T need" is the transitive closure of `USES` from T down to `:Axiom`
  nodes; "why" is a path in it; "what depends on X" is reverse reachability from X.
- The closure is also written back as node properties (`axioms`, `usesChoice`, `depth`) so
  that the vector `SEARCH ... WHERE t.usesChoice = false` filter can use it. `embedding` is a
  384-d INT8 property; the vector index `theorem_vec` over it is HNSW, cosine, with BINARY
  quantization (Relate's default; see `data/axiomtrace/manifest.json`).
- Indexes: `assertion_label`, `section_sid`, `theorem_choice`, `theorem_text` (full-text),
  `theorem_vec` (vector); 2 uniqueness constraints.

## Where Zorn's lemma gets the axiom of choice

`axiomtrace why zorn ax-ac2 --mermaid --describe` (Cypher `SHORTEST 1`) printed:

```mermaid
flowchart TD
  n0["zorn<br/>Zorn's Lemma"]
  n1["numth3<br/>All sets are well-orderable under choice"]
  n2["cardeqv<br/>All sets are well-orderable under choice"]
  n3["axac3<br/>This theorem asserts that the constant…"]
  n4["ax-ac2<br/>In order to avoid uses of ax-reg for de…"]
  n0 --> n1
  n1 --> n2
  n2 --> n3
  n3 --> n4
  classDef start fill:#dbe8fb,stroke:#2f5d9e
  class n0 start
  classDef axiom fill:#fbe0dc,stroke:#b03a2e
  class n4 axiom
```

`axiomtrace paths zorn ax-ac2` computes the subgraph of *all* `USES` paths from `zorn`
to `ax-ac2` (Relate: reverse reachability anchored at the axiom, and the `USES` edges
among those nodes, one statement; the client keeps what `zorn` reaches): 5 nodes and
4 edges, 0.36 s — the same chain, so every proof route from Zorn's lemma to choice
goes through `numth3 → cardeqv → axac3`.

A static PNG of this chain (for slides and the video), drawn by our own code from the same
store: [`img/zorn-ax-ac2-chain.png`](img/zorn-ax-ac2-chain.png)
(`python scripts/render_chain_png.py zorn ax-ac2`, Pillow).

![zorn → ax-ac2 chain](img/zorn-ax-ac2-chain.png)

## A theorem with several routes: vector space dimension

`axiomtrace paths dimval ax-ac2 --mermaid` (vector space dimension; 21 nodes,
26 edges, 0.31 s; larger subgraphs are cut to a shortest path plus the alternatives
for each first hop, `--max-edges 30`):

```mermaid
flowchart TD
  n0["dimval"]
  n1["lvecdim"]
  n2["acsexdimd"]
  n3["acsinfdimd"]
  n4["acsdomd"]
  n5["acsinfd"]
  n6["acsmap2d"]
  n7["unirnfdomd"]
  n8["acsmapd"]
  n9["fnrndomg"]
  n10["infinf"]
  n11["infxpidm"]
  n12["unidom"]
  n13["ac6"]
  n14["numth3"]
  n15["infinfg"]
  n16["iundom"]
  n17["cardeqv"]
  n18["domtri"]
  n19["axac3"]
  n20["ax-ac2"]
  n13 --> n14
  n4 --> n5
  n4 --> n6
  n4 --> n7
  n2 --> n3
  n5 --> n6
  n3 --> n4
  n3 --> n5
  n6 --> n8
  n8 --> n13
  n19 --> n20
  n17 --> n19
  n0 --> n1
  n18 --> n14
  n9 --> n14
  n10 --> n15
  n15 --> n18
  n11 --> n14
  n16 --> n14
  n1 --> n2
  n14 --> n17
  n12 --> n16
  n7 --> n9
  n7 --> n10
  n7 --> n11
  n7 --> n12
  classDef start fill:#dbe8fb,stroke:#2f5d9e
  class n0 start
  classDef axiom fill:#fbe0dc,stroke:#b03a2e
  class n20 axiom
```
