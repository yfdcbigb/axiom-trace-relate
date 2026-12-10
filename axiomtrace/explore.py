"""`axiomtrace explore`: one self-contained HTML page with pre-rendered proof subgraphs.

Every subgraph is computed by Cypher in Relate from the committed store (opened
read-only); the page records the exact statements and the numbers they returned.
The layout (a layered DAG: layers, dummy nodes for long edges, barycenter ordering)
is computed here in Python and written as inline SVG; the page's vanilla JS only
switches views, shows tooltips and pans/zooms. No CDN, no fetch: the only external
links are the Metamath Proof Explorer pages and the GitHub repository.
"""
import collections
import datetime as dt
import html
import json
import re
import subprocess
import time

from .closure import CHOICE_AXIOMS
from . import query as Q

REPO_URL = "https://github.com/yfdcbigb/axiom-trace-relate"
MM_URL = "https://us.metamath.org/mpeuni/{}.html"
TEXT_MAX = 260

# ---- Cypher used by the views (besides the ones imported from query.py) --------------
NODE_CYPHER = (
    "MATCH (n:Assertion) WHERE n.label IN $ls RETURN n.label AS label, labels(n) AS labels, "
    "n.text AS text, n.axiomCount AS axiomCount, n.usesChoice AS usesChoice, "
    "n.isChoice AS isChoice, n.depth AS depth, n.section AS section, n.mathbox AS mathbox, "
    "n.seq AS seq"
)
STORED_CYPHER = ("MATCH (t:Theorem {label: $l}) RETURN t.axioms AS axioms, t.axiomCount AS n, "
                 "t.usesChoice AS choice, t.depth AS depth")
# One SHORTEST chain from the theorem to each axiom of its in-graph closure, one statement.
FOOTPRINT_CYPHER = (
    "MATCH (t:Theorem {label: $l})-[:USES]->+(ax:Axiom) WITH t, collect(DISTINCT ax.label) AS axs "
    "UNWIND axs AS a "
    "MATCH p = SHORTEST 1 (t)-[:USES]->+(:Axiom {label: a}) "
    "RETURN a AS axiom, [n IN nodes(p) | n.label] AS chain"
)
# One step down a longest proof chain: a theorem it uses whose stored depth is one less.
DEEP_STEP_CYPHER = (
    "MATCH (t:Theorem {label: $l})-[:USES]->(u:Theorem) WHERE u.depth = t.depth - 1 "
    "RETURN u.label AS label ORDER BY label LIMIT 1"
)
DEEP_LEAF_CYPHER = ("MATCH (t:Theorem {label: $l})-[:USES]->(a:Axiom) "
                    "RETURN a.label AS label ORDER BY label LIMIT 1")
HOPS_CHECK_CYPHER = ("UNWIND $pairs AS p MATCH (:Assertion {label: p.a})-[:USES]->"
                     "(:Assertion {label: p.b}) RETURN count(*) AS n")
BUILD_CYPHER = ("MATCH (b:Build) RETURN b.setmmSha AS setmmSha, b.builtAt AS builtAt, "
                "b.relateVersion AS relateVersion")


# ---- the curated views on the real store ---------------------------------------------
DEFAULT_VIEWS = [
    {"kind": "paths", "id": "zorn", "source": "zorn", "target": "ax-ac2",
     "title": "Zorn's lemma → axiom of choice",
     "blurb": "Every USES path from zorn (Zorn's lemma) to the choice axiom ax-ac2. There is "
              "only one: every proof route goes through numth3 → cardeqv → axac3."},
    {"kind": "compare", "id": "zorn-vs-zorng", "a": "zorn", "b": "zorng",
     "title": "zorn vs zorng: choice vs choice-free",
     "blurb": "Two statements of Zorn's lemma. zorng assumes the set is well-orderable instead "
              "and does not need choice. Dashed: both reach every axiom in the box through the proof "
              "graph (-[:USES]->+); solid: the shortest chain to the axiom only zorn uses."},
    {"kind": "impact", "id": "impact-ax-ac2", "label": "ax-ac2", "top": 8, "sections": 8,
     "title": "Impact of ax-ac2 (what depends on choice)",
     "blurb": "Every theorem whose proof uses ax-ac2 directly or through other theorems, with "
              "the USES edges among them: the reverse reachability cone of the axiom, read right "
              "to left. Labelled: the 8 most-used dependents. Removing ax-ac2 would leave each of these without "
              "a proof (it would not make them false)."},
    {"kind": "footprint", "id": "2p2e4", "label": "2p2e4",
     "title": "2 + 2 = 4: its 15 axioms",
     "blurb": "For each axiom that 2p2e4 (2 + 2 = 4) uses, one shortest USES chain from the "
              "theorem down to it, all from one Cypher statement. No choice axiom is reached."},
    {"kind": "compare", "id": "lbsex", "a": "lbsex", "b": "lbsexg",
     "title": "Every vector space has a basis",
     "blurb": "lbsex, the top vector-search hit for \"every vector space has a basis\", uses "
              "choice through axac3; lbsexg (the forward implication of an AC equivalent) "
              "does not. Its other 43 axioms are shared."},
    {"kind": "paths", "id": "dimval", "source": "dimval", "target": "ax-ac2",
     "title": "Vector space dimension → choice (several routes)",
     "blurb": "All USES paths from dimval (the dimension of a vector space) to ax-ac2. Unlike "
              "zorn, there are several routes; they all meet at numth3 → cardeqv → axac3."},
    {"kind": "footprint", "id": "zorn-axioms", "label": "zorn",
     "title": "Zorn's lemma: all 22 axioms",
     "blurb": "One shortest USES chain from zorn to each of its 22 axioms. The choice axiom "
              "is one of them; the rest are the logic and ZF axioms most of set.mm needs."},
    {"kind": "deep", "id": "hlathil", "label": "hlathil",
     "title": "The deepest theorem: hlathil, 464 levels",
     "blurb": "hlathil (Hilbert lattice → Hilbert space) has the longest proof chain in set.mm: "
              "464 theorems, each used in the proof of the one before, down to an axiom; yet "
              "its shortest chain to ax-mp has 3 hops. Read left to right, then right to left."},
    {"kind": "impact", "id": "impact-ax-groth", "label": "ax-groth", "top": 8, "sections": 6,
     "title": "Impact of ax-groth (Grothendieck universes)",
     "blurb": "The 22 theorems that depend on ax-groth, the axiom of Grothendieck universes "
              "(beyond ZFC), with the USES edges among them."},
]


# ---- helpers -------------------------------------------------------------------------
def _rows(conn, cypher, params=None):
    return [dict(r) for r in conn.execute(cypher, params or {}).fetchall()]


def _timed(conn, cypher, params=None):
    t0 = time.perf_counter()
    rows = _rows(conn, cypher, params)
    return rows, round((time.perf_counter() - t0) * 1000, 1)


def _inline(cypher, params):
    """The statement with its parameters written in (what the page shows)."""
    for k, v in sorted(params.items(), key=lambda kv: -len(kv[0])):
        cypher = cypher.replace("$" + k, "'" + str(v) + "'" if isinstance(v, str) else json.dumps(v))
    return cypher


def _kind(info):
    labels = info.get("labels") or []
    if "Axiom" in labels:
        return "choice" if (info.get("isChoice") or info["label"] in CHOICE_AXIOMS) else "axiom"
    if "Definition" in labels:
        return "definition"
    if "Theorem" in labels:
        return "thm-choice" if info.get("usesChoice") else "theorem"
    return "other"


def node_info(conn, labels):
    """label -> properties used by the page (tooltip, colour)."""
    out = {}
    labels = sorted(set(labels))
    for i in range(0, len(labels), 500):
        for r in _rows(conn, NODE_CYPHER, {"ls": labels[i:i + 500]}):
            text = re.sub(r"\s+", " ", (r.get("text") or "").strip())
            if len(text) > TEXT_MAX:
                text = text[:TEXT_MAX - 1].rstrip() + "…"
            out[r["label"]] = {"k": _kind(r), "t": text, "a": r.get("axiomCount"),
                               "c": r.get("usesChoice"), "d": r.get("depth"),
                               "s": r.get("section") or "", "m": bool(r.get("mathbox")),
                               "q": r.get("seq")}
    return out


def _missing(conn, labels):
    have = {r["label"] for r in _rows(conn, "MATCH (n:Assertion) WHERE n.label IN $ls "
                                            "RETURN n.label AS label", {"ls": list(labels)})}
    return [x for x in labels if x not in have]


# ---- view builders: each returns the graph + the numbers and Cypher behind it --------
def build_paths(conn, v):
    s, x = v["source"], v["target"]
    t0 = time.perf_counter()
    edges, _ = Q.paths_subgraph(conn, s, x)
    ms_paths = round((time.perf_counter() - t0) * 1000, 1)
    chain_rows, ms_short = _timed(conn, Q.WHY_CYPHER, {"t": s, "a": x})
    chain = chain_rows[0]["chain"] if chain_rows else []
    nodes = sorted({n for e in edges for n in e})
    hi = set(zip(chain, chain[1:]))
    return {
        "nodes": nodes, "edges": [(a, b, "hi" if (a, b) in hi else "uses") for a, b in edges],
        "focus": [s, x], "mode": "down",
        "numbers": [("nodes on paths", len(nodes)), ("USES edges on paths", len(edges)),
                    ("shortest chain", " → ".join(chain)), ("hops", len(chain) - 1)],
        "stats": {"nodes": len(nodes), "edges": len(edges), "hops": len(chain) - 1, "chain": chain},
        "cypher": [("all paths: reverse reachability from the target, and the USES edges among "
                    f"those nodes; the client keeps what {s} reaches ({ms_paths} ms)",
                    _inline(Q.PATHS_EDGES_CYPHER, {"x": x})),
                   (f"shortest chain, highlighted ({ms_short} ms)",
                    _inline(Q.WHY_CYPHER, {"t": s, "a": x}))],
    }


def build_footprint(conn, v):
    lab = v["label"]
    rows, ms = _timed(conn, FOOTPRINT_CYPHER, {"l": lab})
    stored = _rows(conn, STORED_CYPHER, {"l": lab})[0]
    seen, edges = set(), []
    for r in sorted(rows, key=lambda r: (len(r["chain"]), r["axiom"])):
        for e in zip(r["chain"], r["chain"][1:]):
            if e not in seen:
                seen.add(e)
                edges.append((e[0], e[1], "uses"))
    axioms = sorted(r["axiom"] for r in rows)
    nodes = sorted({lab} | {n for a, b, _ in edges for n in (a, b)})
    choice = [a for a in axioms if a in CHOICE_AXIOMS]
    same = axioms == sorted(stored["axioms"] or [])
    return {
        "nodes": nodes, "edges": edges, "focus": [lab], "mode": "down", "sinks_bottom": True,
        "numbers": [("axioms reached in the graph", len(axioms)),
                    ("stored axiomCount", stored["n"]), ("same set as stored", same),
                    ("choice axioms", ", ".join(choice) or "none"),
                    ("nodes / edges drawn", f"{len(nodes)} / {len(edges)}"),
                    ("longest chain drawn (hops)", max((len(r["chain"]) - 1 for r in rows), default=0)),
                    ("depth (longest proof chain)", stored["depth"])],
        "stats": {"nodes": len(nodes), "edges": len(edges), "axioms": len(axioms),
                  "stored": stored["n"], "same": same, "choice": choice},
        "cypher": [(f"one SHORTEST chain to each axiom of the in-graph closure ({ms} ms)",
                    _inline(FOOTPRINT_CYPHER, {"l": lab}))],
    }


def build_compare(conn, v):
    a, b = v["a"], v["b"]
    sets, ms, chains, edges, seen = {}, {}, {}, [], set()
    for t in (a, b):
        rows, ms[t] = _timed(conn, Q.CLOSURE_CYPHER, {"l": t})
        sets[t] = sorted(rows[0]["axioms"] if rows else [])
    sa, sb = set(sets[a]), set(sets[b])
    only = {a: sorted(sa - sb), b: sorted(sb - sa)}
    via_chain = set()
    ms_chain = 0.0
    for t in (a, b):
        for ax in only[t]:
            rows, m = _timed(conn, Q.WHY_CYPHER, {"t": t, "a": ax})
            ms_chain += m
            if rows:
                c = rows[0]["chain"]
                chains[(t, ax)] = c
                via_chain.add((t, ax))
                for e in zip(c, c[1:]):
                    if e not in seen:
                        seen.add(e)
                        edges.append((e[0], e[1], "hi"))
    shared = sorted(sa & sb)
    for t in (a, b):                       # the shared axioms are drawn as one group box
        if shared:
            edges.append((t, GROUP, "reach"))
        for ax in sets[t]:
            if (t, ax) not in via_chain and ax not in sa & sb:
                edges.append((t, ax, "reach"))
    nodes = sorted({a, b} | sa | sb | {n for e in edges for n in e[:2]} - {GROUP})
    first = next(iter(chains.values()), [])
    return {
        "nodes": nodes, "edges": edges, "focus": [a, b], "mode": "down", "sinks_bottom": True,
        "pin_top": [a, b],
        "group": {"members": shared, "title": f"{len(shared)} axioms used by both"},
        "numbers": [(f"{a}: axioms", len(sa)), (f"{b}: axioms", len(sb)), ("shared", len(sa & sb)),
                    (f"only {a}", ", ".join(only[a]) or "none"),
                    (f"only {b}", ", ".join(only[b]) or "none"),
                    ("chain", " → ".join(first) if first else "-")],
        "stats": {"nodes": len(nodes), "edges": len(edges), "a": len(sa), "b": len(sb),
                  "only_a": only[a], "only_b": only[b], "chains": [list(c) for c in chains.values()]},
        "cypher": [(f"axiom set of {a}, in the graph ({ms[a]} ms)", _inline(Q.CLOSURE_CYPHER, {"l": a})),
                   (f"axiom set of {b}, in the graph ({ms[b]} ms)", _inline(Q.CLOSURE_CYPHER, {"l": b}))]
        + [(f"chain for an axiom only {t} uses ({round(ms_chain, 1)} ms in total)",
            _inline(Q.WHY_CYPHER, {"t": t, "a": ax})) for (t, ax) in chains],
    }


def build_impact(conn, v):
    x = v["label"]
    cnt, ms_count = _timed(conn, Q.IMPACT_COUNT_CYPHER, {"l": x})
    n, mathbox = cnt[0]["n"], cnt[0]["mathbox"] or 0
    target = _rows(conn, Q.TARGET_CYPHER, {"l": x})[0]
    erows, ms_edges = _timed(conn, Q.PATHS_EDGES_CYPHER, {"x": x})
    edges = sorted({(r["a"], r["b"]) for r in erows})
    nodes = sorted({x} | {e[0] for e in edges})
    top, _ = _timed(conn, Q.IMPACT_TOP_CYPHER, {"l": x, "k": v.get("top", 10)})
    secs, _ = _timed(conn, Q.IMPACT_SECTIONS_CYPHER, {"l": x, "k": v.get("sections", 8)})
    stored = None
    if "Axiom" in (target["labels"] or []):
        stored = _rows(conn, Q.STORED_AXIOM_USERS_CYPHER, {"l": x})[0]["n"]
    nums = [("theorems that depend on it", n), ("use it directly", target["direct"]),
            ("main body / mathboxes", f"{n - mathbox} / {mathbox}"),
            ("USES edges among them", len(edges))]
    if stored is not None:
        nums.append((f"stored closure: theorems with {x} in t.axioms", stored))
    return {
        "nodes": nodes, "edges": [(a, b, "uses") for a, b in edges], "focus": [x], "mode": "up",
        "labelled": [r["label"] for r in top] + [x], "large": len(nodes) > 60,
        "numbers": nums,
        "sections": [(r["section"] or "-", bool(r["mathbox"]), r["n"]) for r in secs],
        "top": [(r["label"], r["usedBy"]) for r in top],
        "stats": {"nodes": len(nodes), "edges": len(edges), "dependents": n,
                  "direct": target["direct"], "stored": stored},
        "cypher": [(f"how many theorems depend on {x} ({ms_count} ms)",
                    _inline(Q.IMPACT_COUNT_CYPHER, {"l": x})),
                   (f"the dependents and the USES edges among them ({ms_edges} ms)",
                    _inline(Q.PATHS_EDGES_CYPHER, {"x": x})),
                   ("most-used dependents (labelled in the graph)",
                    _inline(Q.IMPACT_TOP_CYPHER, {"l": x, "k": v.get("top", 10)})),
                   ("dependents per section", _inline(Q.IMPACT_SECTIONS_CYPHER,
                                                      {"l": x, "k": v.get("sections", 8)}))],
    }


def build_deep(conn, v):
    lab = v["label"]
    t0 = time.perf_counter()
    chain = [lab]
    while True:
        r = _rows(conn, DEEP_STEP_CYPHER, {"l": chain[-1]})
        if not r:
            break
        chain.append(r[0]["label"])
    leaf = _rows(conn, DEEP_LEAF_CYPHER, {"l": chain[-1]})
    if leaf:
        chain.append(leaf[0]["label"])
    ms = round((time.perf_counter() - t0) * 1000, 1)
    pairs = [{"a": a, "b": b} for a, b in zip(chain, chain[1:])]
    checked = _rows(conn, HOPS_CHECK_CYPHER, {"pairs": pairs})[0]["n"] if pairs else 0
    stored = _rows(conn, STORED_CYPHER, {"l": lab})[0]
    short_target = v.get("short_target", "ax-mp")
    srows, ms_short = _timed(conn, Q.WHY_CYPHER, {"t": lab, "a": short_target})
    short = srows[0]["chain"] if srows else []
    return {
        "nodes": chain, "edges": [(p["a"], p["b"], "uses") for p in pairs], "focus": [lab, chain[-1]],
        "snake": True,
        "numbers": [("stored depth", stored["depth"]), ("hops drawn", len(pairs)),
                    ("hops re-checked as USES edges", f"{checked}/{len(pairs)}"),
                    ("axioms (stored)", stored["n"]),
                    (f"shortest chain to {short_target}", " → ".join(short)
                     + f" ({len(short) - 1} hops)" if short else "-")],
        "stats": {"nodes": len(chain), "edges": len(pairs), "depth": stored["depth"],
                  "checked": checked, "short_hops": len(short) - 1 if short else None},
        "cypher": [("one step down the longest chain, repeated from "
                    f"{lab} (depth = the client DP's stored longest-chain length; {ms} ms for "
                    "all steps)", _inline(DEEP_STEP_CYPHER, {"l": lab})),
                   ("last step, to an axiom", _inline(DEEP_LEAF_CYPHER, {"l": chain[-2]})),
                   ("every hop re-checked as a USES edge, one statement",
                    HOPS_CHECK_CYPHER + f"  // $pairs = the {len(pairs)} hops above"),
                   (f"the shortest chain, for contrast ({ms_short} ms)",
                    _inline(Q.WHY_CYPHER, {"t": lab, "a": short_target}))],
    }


GROUP = "·group"
BUILDERS = {"paths": build_paths, "footprint": build_footprint, "compare": build_compare,
            "impact": build_impact, "deep": build_deep}


def view_labels(v):
    return [v[k] for k in ("source", "target", "label", "a", "b") if k in v]


# ---- layout --------------------------------------------------------------------------
CHAR_W, NODE_H, PAD_X = 7.0, 24, 10


def node_w(label):
    return round(len(label) * CHAR_W + 2 * PAD_X)


def layered(nodes, edges, mode="down", sinks_bottom=False, pin_top=(), large=False,
            hint=None, wrap=None, sizes=None, horizontal=False):
    """Positions for a DAG (edges a -> b drawn downwards). Returns (pos, routes, W, H) where
    pos[label] = (cx, cy, w) and routes[i] = list of points of edge i. hint: label -> sort
    key for the initial order (set.mm file order); wrap: wrap the bottom layer into rows
    of at most this width."""
    hint, sizes = hint or {}, sizes or {}
    key = lambda n: (hint.get(n, 0), str(n))   # noqa: E731
    succ, pred = collections.defaultdict(list), collections.defaultdict(list)
    for a, b in edges:
        succ[a].append(b)
        pred[b].append(a)
    indeg = {n: len(pred[n]) for n in nodes}
    topo, todo = [], collections.deque(n for n in nodes if indeg[n] == 0)
    while todo:
        n = todo.popleft()
        topo.append(n)
        for m in succ[n]:
            indeg[m] -= 1
            if indeg[m] == 0:
                todo.append(m)
    if len(topo) != len(nodes):
        raise ValueError("not a DAG")
    layer = {}
    if mode == "up":                       # longest path to a sink: sinks at the bottom
        h = {}
        for n in reversed(topo):
            h[n] = 1 + max((h[m] for m in succ[n]), default=-1)
        top = max(h.values(), default=0)
        layer = {n: top - h[n] for n in nodes}
    else:                                  # longest path from a source
        for n in topo:
            layer[n] = 1 + max((layer[p] for p in pred[n]), default=-1)
        if sinks_bottom:
            bottom = max(layer.values(), default=0)
            for n in nodes:
                if not succ[n] and pred[n]:
                    layer[n] = bottom
        for n in pin_top:
            layer[n] = 0
    nlay = max(layer.values(), default=0) + 1
    # dummy nodes along edges that span several layers
    width, routes_ids, lay = {}, [], [[] for _ in range(nlay)]
    for n in nodes:
        width[n] = sizes[n][0] if n in sizes else 10 if large else node_w(n)
        lay[layer[n]].append(n)
    up, down = collections.defaultdict(list), collections.defaultdict(list)
    for i, (a, b) in enumerate(edges):
        ids, prev = [a], a
        for L in range(layer[a] + 1, layer[b]):
            d = ("·d", i, L)
            width[d] = 4
            lay[L].append(d)
            down[prev].append(d)
            up[d].append(prev)
            ids.append(d)
            prev = d
        down[prev].append(b)
        up[b].append(prev)
        ids.append(b)
        routes_ids.append(ids)
    # initial order: depth-first from the sources, then barycenter sweeps
    order, seen = {}, set()

    def dfs(n):
        stack = [n]
        while stack:
            m = stack.pop()
            if m in seen:
                continue
            seen.add(m)
            order[m] = len(order)
            stack.extend(sorted(down[m], key=key, reverse=True))
    for n in sorted(nodes, key=lambda n: (layer[n],) + key(n)):
        dfs(n)
    for L in lay:
        L.sort(key=lambda n: order.get(n, 0))
    pos_i = {n: i for L in lay for i, n in enumerate(L)}

    def sweep(rng, nbr):
        for li in rng:
            L = lay[li]
            bary = {}
            for n in L:
                ns = nbr[n]
                bary[n] = sum(pos_i[m] for m in ns) / len(ns) if ns else pos_i[n]
            L.sort(key=lambda n: (bary[n], pos_i[n]))
            for i, n in enumerate(L):
                pos_i[n] = i
    for _ in range(12):
        sweep(range(1, nlay), up)
        sweep(range(nlay - 2, -1, -1), down)
    # x coordinates: pack, then pull towards neighbours while keeping the order
    gap = 6 if large else 18

    def sep(a, b):                         # dummies may sit close to each other
        da, db = isinstance(a, tuple), isinstance(b, tuple)
        g = 2 if (da and db) else gap / 2 if (da or db) else gap
        return (width[a] + width[b]) / 2 + g
    x = {}
    for L in lay:
        for i, n in enumerate(L):
            x[n] = x[L[i - 1]] + sep(L[i - 1], n) if i else 0.0
        off = -x[L[-1]] / 2 if L else 0
        for n in L:
            x[n] += off

    def place(L, want):
        if not L:
            return
        fw = []
        for i, n in enumerate(L):
            v = want[n]
            if i:
                v = max(v, fw[-1] + sep(L[i - 1], n))
            fw.append(v)
        bw = [0.0] * len(L)
        for i in range(len(L) - 1, -1, -1):
            v = want[L[i]]
            if i < len(L) - 1:
                v = min(v, bw[i + 1] - sep(L[i], L[i + 1]))
            bw[i] = v
        for i, n in enumerate(L):
            x[n] = (fw[i] + bw[i]) / 2
    def relax(iters, layers):
        for it in range(iters):
            for li in (layers if it % 2 == 0 else layers[::-1]):
                want = {}
                for n in lay[li]:
                    ns = up[n] + down[n]
                    want[n] = (sum(x[m] for m in ns) / len(ns) + x[n]) / 2 if ns else x[n]
                place(lay[li], want)
    relax(30, list(range(nlay)))
    ygap, row_h = (78 if horizontal else 34, 0) if large else (64, 40)
    yoff = {}
    bottom = [n for n in lay[-1] if not isinstance(n, tuple)]
    span = sum(width[n] + gap for n in bottom) - gap
    if wrap and bottom and span > wrap:        # wrap a long bottom row (e.g. 22 axioms)
        rows = -(-span // wrap)
        per = -(-len(bottom) // int(rows))
        bottom.sort(key=lambda n: x[n])
        mid = (x[bottom[0]] + x[bottom[-1]]) / 2
        for r in range(int(rows)):
            row = bottom[r * per:(r + 1) * per]
            cur = mid - (sum(width[n] + gap for n in row) - gap) / 2
            for n in row:
                x[n] = cur + width[n] / 2
                cur += width[n] + gap
                yoff[n] = r * row_h
        relax(20, list(range(nlay - 1)))
    margin = 24
    xs = [x[n] - width[n] / 2 for L in lay for n in L] or [0]
    xe = [x[n] + width[n] / 2 for L in lay for n in L] or [0]
    shift = margin - min(xs)
    pos = {n: (round(x[n] + shift, 1), margin + NODE_H / 2 + layer[n] * ygap + yoff.get(n, 0),
               width[n]) for n in nodes}
    pts = {n: (round(x[n] + shift, 1), margin + NODE_H / 2 + li * ygap + yoff.get(n, 0))
           for li, L in enumerate(lay) for n in L}
    routes = [[pts[n] for n in ids] for ids in routes_ids]
    W = round(max(xe) - min(xs) + 2 * margin)
    extra = max([yoff.get(n, 0) for n in nodes] + [sizes[n][1] - NODE_H for n in sizes if n in layer
                                                     and layer[n] == nlay - 1], default=0)
    H = round(margin * 2 + NODE_H + (nlay - 1) * ygap + max(extra, 0))
    if horizontal:                         # layers become columns
        pos = {n: (cy, cx, w) for n, (cx, cy, w) in pos.items()}
        routes = [[(py, px) for px, py in r] for r in routes]
        W, H = H + 70, W                   # room for the target's label on the right
    return pos, routes, W, H


def snake(nodes, per_row=8, cell_w=150, row_h=64):
    pos, margin = {}, 24
    for i, n in enumerate(nodes):
        r, c = divmod(i, per_row)
        if r % 2:
            c = per_row - 1 - c
        pos[n] = (margin + cell_w / 2 + c * cell_w, margin + NODE_H / 2 + r * row_h, cell_w - 26)
    rows = (len(nodes) + per_row - 1) // per_row
    return pos, margin * 2 + per_row * cell_w, margin * 2 + NODE_H + (rows - 1) * row_h


def _curve(points, h, horizontal=False):
    """SVG path through layer points; tangents along the layer axis; starts/ends at the
    node borders."""
    if horizontal:
        points = [(y, x) for x, y in points]
    (x0, y0), (x1, y1) = points[0], points[-1]
    pts = [(x0, y0 + h / 2)] + list(points[1:-1]) + [(x1, y1 - h / 2 - 2)]
    if horizontal:
        pts = [(y, x) for x, y in pts]
    d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        if horizontal:
            m = (bx - ax) / 2
            d += f" C{ax + m:.1f},{ay:.1f} {bx - m:.1f},{by:.1f} {bx:.1f},{by:.1f}"
        else:
            m = (by - ay) / 2
            d += f" C{ax:.1f},{ay + m:.1f} {bx:.1f},{by - m:.1f} {bx:.1f},{by:.1f}"
    return d


def _snake_edge(p, q, h):
    (ax, ay, aw), (bx, by, bw) = p, q
    if abs(ay - by) < 1:                       # same row
        if bx > ax:
            return f"M{ax + aw / 2:.1f},{ay:.1f} L{bx - bw / 2 - 2:.1f},{by:.1f}"
        return f"M{ax - aw / 2:.1f},{ay:.1f} L{bx + bw / 2 + 2:.1f},{by:.1f}"
    return f"M{ax:.1f},{ay + h / 2:.1f} L{bx:.1f},{by - h / 2 - 2:.1f}"


# ---- SVG -----------------------------------------------------------------------------
def _group_box(grp, max_w=860):
    """Grid of member chips inside a titled box: size and each member's centre offset."""
    ms = grp["members"]
    cw = max(node_w(n) for n in ms)
    gap, pad, head = 10, 12, 30
    cols = max(1, min(len(ms), int((max_w - 2 * pad + gap) // (cw + gap))))
    rows = -(-len(ms) // cols)
    cols = -(-len(ms) // rows)                 # balance the rows
    cells = {}
    for i, n in enumerate(ms):
        r, c = divmod(i, cols)
        cells[n] = (pad + cw / 2 + c * (cw + gap), head + NODE_H / 2 + r * (NODE_H + gap))
    w = round(2 * pad + cols * cw + (cols - 1) * gap)
    h = round(head + rows * NODE_H + (rows - 1) * gap + pad)
    return {"w": w, "h": h, "cw": cw, "cells": cells}


def _esc(s):
    return html.escape(str(s), quote=True)


def render_svg(vid, g, info):
    focus = set(g.get("focus", []))
    large = g.get("large", False)
    labelled = set(g.get("labelled", [])) | focus
    group_svg = ""
    if g.get("snake"):
        pos, W, H = snake(g["nodes"])
        paths = [(a, b, c, _snake_edge(pos[a], pos[b], NODE_H)) for a, b, c in g["edges"]]
    else:
        grp = g.get("group")
        members = set(grp["members"]) if grp else set()
        lay_nodes = [n for n in g["nodes"] if n not in members] + ([GROUP] if members else [])
        sizes, gbox = {}, None
        if members:
            grp = dict(grp, members=sorted(members, key=lambda n: (info.get(n, {}).get("q") or 0, n)))
            gbox = _group_box(grp)
            sizes[GROUP] = (gbox["w"], gbox["h"])
        horizontal = large
        pos, routes, W, H = layered(lay_nodes, [(a, b) for a, b, _ in g["edges"]],
                                    mode=g.get("mode", "down"),
                                    sinks_bottom=g.get("sinks_bottom", False),
                                    pin_top=g.get("pin_top", ()), large=large,
                                    hint={n: (info.get(n, {}).get("q") or 0) for n in g["nodes"]},
                                    wrap=g.get("wrap"), sizes=sizes, horizontal=horizontal)
        h = 10 if large else NODE_H
        paths = [(a, b, c, _curve(r, h, horizontal)) for (a, b, c), r in zip(g["edges"], routes)]
        if gbox:
            gx, gy, _ = pos.pop(GROUP)
            left, top = gx - gbox["w"] / 2, gy - NODE_H / 2
            group_svg = (f'<g class="grp"><rect x="{left:.1f}" y="{top:.1f}" width="{gbox["w"]}" '
                         f'height="{gbox["h"]}" rx="10"/><text x="{left + 12:.1f}" y="{top + 19:.1f}">'
                         f'{_esc(grp["title"])}</text></g>')
            for n, (dx, dy) in gbox["cells"].items():
                pos[n] = (left + dx, top + dy, gbox["cw"])
    out = [f'<svg class="graph{" large" if large else ""}" id="svg-{_esc(vid)}" viewBox="0 0 {W} {H}" data-w="{W}" data-h="{H}" role="img" '
           f'aria-label="{_esc(g.get("title", vid))}"><g class="vp">']
    out.append('<g class="edges">')
    if group_svg:
        out.insert(-1, group_svg)
    for a, b, c, d in sorted(paths, key=lambda p: p[2] == "hi"):
        out.append(f'<path class="e e-{c}" d="{d}" data-a="{_esc(a)}" data-b="{_esc(b)}"/>')
    out.append("</g><g class=\"nodes\">")
    for n in g["nodes"]:
        cx, cy, w = pos[n]
        k = info.get(n, {}).get("k", "other")
        cls = f"n k-{k}" + (" focus" if n in focus else "")
        out.append(f'<a href="{MM_URL.format(_esc(n))}" target="_blank" rel="noopener" '
                   f'class="{cls}" data-l="{_esc(n)}">')
        if large:
            r = 7 if n in focus else 4.5
            out.append(f'<circle cx="{cx}" cy="{cy}" r="{r}"/>')
            if n in labelled:
                if n in focus:                 # the target sits at the far right: label beside it
                    out.append(f'<text class="side end" x="{cx + r + 4:.1f}" y="{cy + 4:.1f}">{_esc(n)}</text>')
                else:
                    out.append(f'<text class="side" x="{cx:.1f}" y="{cy - r - 4:.1f}">{_esc(n)}</text>')
        else:
            text = n if len(n) * CHAR_W + 2 * PAD_X <= w + 1 else n[: int((w - 2 * PAD_X) / CHAR_W) - 1] + "…"
            out.append(f'<rect x="{cx - w / 2:.1f}" y="{cy - NODE_H / 2:.1f}" width="{w:.1f}" '
                       f'height="{NODE_H}" rx="6"/>')
            out.append(f'<text x="{cx:.1f}" y="{cy + 4:.1f}">{_esc(text)}</text>')
        out.append("</a>")
    out.append("</g></g></svg>")
    return "".join(out)


# ---- page ----------------------------------------------------------------------------
def provenance(conn, repo_root=None):
    b = _rows(conn, BUILD_CYPHER)
    p = dict(b[0]) if b else {}
    p["generatedAt"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    if repo_root is not None:
        try:
            r = subprocess.run(["git", "log", "-1", "--format=%h %cs", "--", "data/axiomtrace"],
                               cwd=str(repo_root), capture_output=True, text=True, timeout=10)
            if r.returncode == 0 and r.stdout.strip():
                p["storeCommit"], p["storeCommitDate"] = r.stdout.split()[:2]
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    return p


def build_views(conn, views=None, log=None):
    """Run every view's Cypher. Views whose labels are not in the store are skipped."""
    out = []
    for v in (views or DEFAULT_VIEWS):
        miss = _missing(conn, view_labels(v))
        if miss:
            if log:
                log(f"skipping view {v['id']}: not in the store: {' '.join(miss)}")
            continue
        g = BUILDERS[v["kind"]](conn, v)
        g.update(id=v["id"], kind=v["kind"], title=v["title"], blurb=v.get("blurb", ""))
        out.append(g)
    return out


def generate(conn, views=None, repo_root=None, log=None):
    """(html text, summary dict) for the given views (default: DEFAULT_VIEWS)."""
    built = build_views(conn, views, log)
    if not built:
        raise ValueError("no view could be built from this store")
    labels = {n for g in built for n in g["nodes"]}
    info = node_info(conn, labels)
    prov = provenance(conn, repo_root)
    sections, meta = [], []
    for g in built:
        svg = render_svg(g["id"], g, info)
        sections.append((g, svg))
        meta.append({"id": g["id"], "title": g["title"], "kind": g["kind"],
                     "nodes": len(g["nodes"]), "edges": len(g["edges"])})
    page = _page(sections, info, prov)
    summary = {"views": [dict(m, numbers={k: v for k, v in g["numbers"]}, stats=g["stats"])
                         for m, (g, _) in zip(meta, sections)],
               "provenance": prov, "bytes": len(page.encode("utf-8"))}
    return page, summary


def _num(v):
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, int):
        return f"{v:,}"
    return str(v)


def _panel(g):
    nums = "".join(f'<div class="num"><span class="nv">{_esc(_num(v))}</span>'
                   f'<span class="nk">{_esc(k)}</span></div>' for k, v in g["numbers"])
    extra = ""
    if g.get("sections"):
        mx = max(n for _, _, n in g["sections"]) or 1
        rows = "".join(
            f'<div class="bar"><span class="bl" title="{_esc(s)}">{_esc(s)}'
            f'{" <em>(mathbox)</em>" if mb else ""}</span><span class="bt"><span class="bf" '
            f'style="width:{100 * n / mx:.1f}%"></span></span><span class="bn">{n:,}</span></div>'
            for s, mb, n in g["sections"])
        tops = ", ".join(f'<a href="{MM_URL.format(_esc(l))}" target="_blank" rel="noopener">'
                         f'{_esc(l)}</a> ({u:,})' for l, u in g.get("top", []))
        extra = (f'<div class="extra"><div><h3>dependents per section (top {len(g["sections"])})</h3>'
                 f'{rows}</div><div><h3>most-used dependents (used directly by n theorems)</h3>'
                 f'<p>{tops}</p></div></div>')
    cy = "".join(f'<div class="cq"><div class="cqh">{_esc(t)}</div><pre><code>{_esc(c)}</code></pre></div>'
                 for t, c in g["cypher"])
    return (f'<section class="view" id="view-{_esc(g["id"])}" data-view="{_esc(g["id"])}" '
            f'data-nodes="{len(g["nodes"])}" data-edges="{len(g["edges"])}">'
            f'<h2>{_esc(g["title"])}</h2><p class="blurb">{_esc(g["blurb"])}</p>'
            f'<div class="nums">{nums}</div>{{SVG}}{extra}'
            f'<details class="cypher" open><summary>Cypher run in Relate to build this view</summary>'
            f'{cy}</details></section>')


def _page(sections, info, prov):
    nav = "".join(f'<a class="vlink" href="#view={_esc(g["id"])}" data-view="{_esc(g["id"])}">'
                  f'{_esc(g["title"])}<span>{len(g["nodes"]):,} nodes · {len(g["edges"]):,} edges'
                  f'</span></a>' for g, _ in sections)
    body = "".join(_panel(g).replace(
        "{SVG}", '<div class="canvas"><div class="tools"><span class="hint">drag to pan, wheel to zoom</span><button data-z="in" title="zoom in">+</button>'
        '<button data-z="out" title="zoom out">−</button><button data-z="fit" title="fit">fit</button>'
        '</div>' + svg + '</div>') for g, svg in sections)
    sha = (prov.get("setmmSha") or "")[:8]
    store = ""
    if prov.get("storeCommit"):
        store = (f' · store files from repo commit <code>{_esc(prov["storeCommit"])}</code> '
                 f'({_esc(prov["storeCommitDate"])})')
    prov_html = (f'Generated {_esc(prov["generatedAt"])} by <code>axiomtrace explore</code> from '
                 f'<code>data/axiomtrace</code> (opened read-only with relate-db). '
                 f'<code>(:Build)</code>: set.mm commit <code>{_esc(sha)}</code>, store built '
                 f'{_esc(prov.get("builtAt", "?"))} with relate {_esc(prov.get("relateVersion", "?"))}'
                 f'{store}.')
    info = {k: {kk: vv for kk, vv in v.items() if kk != "q"} for k, v in info.items()}
    data = json.dumps(info, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return (TEMPLATE.replace("%NAV%", nav).replace("%BODY%", body).replace("%PROV%", prov_html)
            .replace("%REPO%", REPO_URL).replace("%DATA%", data))


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Axiom Trace: graph explorer (Metamath set.mm in Relate)</title>
<style>
:root{--bg:#f6f7f9;--panel:#fff;--fg:#1d232b;--mut:#5c6673;--line:#d9dee5;--edge:#8a94a3;
--thm:#e8eef6;--thmS:#5b7598;--thc:#fdf0e1;--thcS:#c27a2c;--ax:#e9ecef;--axS:#5f6b78;
--ch:#d9480f;--chS:#9c3208;--df:#eef4ea;--dfS:#6b8f5a;--hi:#d9480f;--reach:#aab3bf;--code:#f1f3f6;--acc:#2f5d9e}
[data-theme=dark]{--bg:#14171c;--panel:#1b1f26;--fg:#e3e7ec;--mut:#98a2ae;--line:#2c323b;--edge:#6d7785;
--thm:#22303f;--thmS:#7f9cc2;--thc:#3a2c1c;--thcS:#e0a15a;--ax:#2a2f36;--axS:#9aa5b1;
--ch:#f26b2d;--chS:#ffb38a;--df:#24301f;--dfS:#93b783;--hi:#f26b2d;--reach:#4c5561;--code:#12151a;--acc:#86aee6}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#14171c;--panel:#1b1f26;--fg:#e3e7ec;--mut:#98a2ae;--line:#2c323b;--edge:#6d7785;
--thm:#22303f;--thmS:#7f9cc2;--thc:#3a2c1c;--thcS:#e0a15a;--ax:#2a2f36;--axS:#9aa5b1;
--ch:#f26b2d;--chS:#ffb38a;--df:#24301f;--dfS:#93b783;--hi:#f26b2d;--reach:#4c5561;--code:#12151a;--acc:#86aee6}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
a{color:var(--acc)}
code,pre{font-family:ui-monospace,SFMono-Regular,Consolas,"Liberation Mono",monospace}
header{padding:12px 20px 10px;border-bottom:1px solid var(--line);background:var(--panel)}
header h1{margin:0;font-size:19px;font-weight:650}
header h1 small{font-weight:400;color:var(--mut);font-size:14px;margin-left:8px}
header p{margin:4px 0 0;max-width:1180px}
header .prov{color:var(--mut);font-size:12px}
header .links{float:right;font-size:13px}
header .links button{margin-left:8px}
button{font:inherit;font-size:12px;color:var(--fg);background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:2px 9px;cursor:pointer}
button:hover{border-color:var(--mut)}
.wrap{display:grid;grid-template-columns:236px 1fr;min-height:calc(100vh - 100px)}
nav{border-right:1px solid var(--line);padding:10px 8px;background:var(--panel)}
nav h3{margin:4px 8px 8px;font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--mut)}
.vlink{display:block;padding:6px 9px;margin-bottom:2px;border-radius:6px;color:var(--fg);text-decoration:none;font-size:13px}
.vlink span{display:block;font-size:11px;color:var(--mut)}
.vlink:hover{background:var(--bg)}
.vlink.on{background:var(--thm);box-shadow:inset 3px 0 0 var(--acc)}
.legend{margin:14px 8px 0;font-size:12px;color:var(--mut)}
.legend div{display:flex;align-items:center;gap:7px;margin:4px 0}
.legend i{display:inline-block;width:22px;height:12px;border-radius:3px;border:1.5px solid}
.legend b{display:inline-block;width:22px;border-top:2px solid var(--edge)}
.legend p{margin:10px 0 0}
main{padding:12px 20px 30px;min-width:0}
.view{display:none}.view.on{display:block}
.view:first-of-type{display:block}.js .view:first-of-type:not(.on){display:none}
.view h2{margin:0;font-size:17px}
.blurb{margin:3px 0 8px;color:var(--mut);max-width:1050px}
.nums{display:flex;flex-wrap:wrap;gap:6px 18px;margin:0 0 8px}
.num{display:flex;align-items:baseline;gap:6px;font-size:12px;color:var(--mut)}
.nv{font-weight:650;font-size:14px;color:var(--fg)}
.canvas{position:relative;height:calc(100vh - 300px);min-height:360px;background:var(--panel);border:1px solid var(--line);border-radius:8px;overflow:hidden;cursor:grab}
.canvas.drag{cursor:grabbing}
.canvas svg{width:100%;height:100%;display:block;user-select:none}
.tools{position:absolute;right:8px;top:8px;z-index:2;display:flex;gap:4px}
.tools .hint{font-size:11px;color:var(--mut);align-self:center;margin-right:4px;background:var(--panel);padding:1px 6px;border-radius:4px}
.e{fill:none;stroke:var(--edge);stroke-width:1.2;marker-end:url(#arr)}
.e-reach{stroke:var(--reach);stroke-dasharray:4 4;stroke-width:1;marker-end:none}
.e-hi{stroke:var(--hi);stroke-width:2.4;marker-end:url(#arrh)}
.n rect,.n circle{fill:var(--thm);stroke:var(--thmS);stroke-width:1.3}
.n text{font:12px ui-monospace,SFMono-Regular,Consolas,monospace;fill:var(--fg);text-anchor:middle;pointer-events:none}
.n text.side{text-anchor:middle;font-size:13px;font-weight:600;fill:var(--fg);paint-order:stroke;stroke:var(--panel);stroke-width:4px;stroke-linejoin:round}
.grp rect{fill:none;stroke:var(--reach);stroke-dasharray:5 4;stroke-width:1.3}
.grp text{font-size:12px;fill:var(--mut)}
.k-thm-choice rect,.k-thm-choice circle{fill:var(--thc);stroke:var(--thcS)}
.k-axiom rect,.k-axiom circle{fill:var(--ax);stroke:var(--axS)}
.k-choice rect,.k-choice circle{fill:var(--ch);stroke:var(--chS)}
.k-choice text:not(.side){fill:#fff;font-weight:700}
.k-definition rect,.k-definition circle{fill:var(--df);stroke:var(--dfS)}
.focus rect,.focus circle{stroke-width:2.6}
.focus text{font-weight:700}
.n:hover rect,.n:hover circle{stroke:var(--acc);stroke-width:2.6}
.large .e{stroke-width:.8;opacity:.55;marker-end:none}
.n text.side.end{text-anchor:start}
.large .n text.side{font-size:var(--fs,13px);stroke-width:var(--sw,4px)}
svg.dim .e{opacity:.12}svg.dim .n{opacity:.25}
svg.dim .e.lit{opacity:1;stroke:var(--acc)}svg.dim .n.lit{opacity:1}
.n.found rect,.n.found circle{stroke:var(--acc);stroke-width:4}
#tip{position:fixed;z-index:9;max-width:380px;background:var(--panel);color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:8px 10px;box-shadow:0 4px 18px rgba(0,0,0,.18);font-size:12px;pointer-events:none;display:none}
#tip b{font:600 13px ui-monospace,Consolas,monospace}
#tip .tk{color:var(--mut);font-size:11px}
#tip .tm{margin-top:5px;color:var(--mut)}
#tip .yes{color:var(--ch);font-weight:650}
.extra{display:grid;grid-template-columns:1fr 1fr;gap:20px;margin-top:12px}
.extra h3,.cypher summary{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--mut);margin:0 0 6px}
.extra p{margin:0;font-size:13px}
.bar{display:grid;grid-template-columns:minmax(0,1fr) 140px 44px;gap:8px;align-items:center;font-size:12px;margin:2px 0}
.bl{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.bl em{color:var(--mut)}
.bt{height:9px;background:var(--bg);border-radius:4px}.bf{display:block;height:9px;background:var(--thcS);border-radius:4px}
.bn{text-align:right;font-variant-numeric:tabular-nums}
.cypher{margin-top:14px}.cypher summary{cursor:pointer}
.cq{margin:8px 0}.cqh{font-size:12px;color:var(--mut);margin-bottom:3px}
.cq pre{margin:0;padding:8px 10px;background:var(--code);border:1px solid var(--line);border-radius:6px;white-space:pre-wrap;word-break:break-word;font-size:12px}
.find{margin:16px 8px 0}.find input{width:100%;font:inherit;font-size:12px;padding:4px 7px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg)}
.find div{font-size:11px;color:var(--mut);margin-top:3px;min-height:14px}
@media (max-width:820px){.wrap{grid-template-columns:1fr}nav{border-right:0;border-bottom:1px solid var(--line)}.extra{grid-template-columns:1fr}}
</style>
</head>
<body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
<marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#8a94a3"/></marker>
<marker id="arrh" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#d9480f"/></marker>
</defs></svg>
<header>
<div class="links"><a href="%REPO%">GitHub repository</a><button id="theme" type="button">dark / light</button></div>
<h1>Axiom Trace <small>graph explorer</small></h1>
<p>Metamath's <code>set.mm</code> (48,591 machine-checked theorems) as a Relate graph: an arrow
<b>A → B</b> means <i>the proof of A uses B</i> (a <code>USES</code> edge). Follow the arrows down and
you reach the axioms a theorem rests on. Each view below is a subgraph computed by Cypher in
Relate; hover a node for its description, click it to open its Metamath Proof Explorer page.</p>
<p class="prov">%PROV%</p>
</header>
<div class="wrap">
<nav>
<h3>Views</h3>
%NAV%
<div class="find"><input id="find" type="search" placeholder="find a label in this view" aria-label="find a label in this view"><div id="findmsg"></div></div>
<div class="legend">
<div><i style="background:var(--thm);border-color:var(--thmS)"></i>theorem, no choice</div>
<div><i style="background:var(--thc);border-color:var(--thcS)"></i>theorem that uses choice</div>
<div><i style="background:var(--ax);border-color:var(--axS)"></i>axiom</div>
<div><i style="background:var(--ch);border-color:var(--chS)"></i>choice axiom (ax-ac2 …)</div>
<div><i style="background:var(--df);border-color:var(--dfS)"></i>definition</div>
<div><b></b>A's proof uses B</div>
<div><b style="border-color:var(--hi);border-top-width:3px"></b>shortest / distinguishing chain</div>
<div><b style="border-color:var(--reach);border-top-style:dashed"></b>reaches (-[:USES]-&gt;+)</div>
<p>Bold outline: the view's start or target. Drag to pan, wheel or +/− to zoom.</p>
</div>
</nav>
<main>
%BODY%
</main>
</div>
<div id="tip"></div>
<script id="nodeinfo" type="application/json">%DATA%</script>
<script>
(function(){
"use strict";
document.documentElement.classList.add("js");
var INFO=JSON.parse(document.getElementById("nodeinfo").textContent);
var KIND={"theorem":"theorem","thm-choice":"theorem (uses choice)","axiom":"axiom","choice":"choice axiom","definition":"definition","other":"assertion"};
var views=[].slice.call(document.querySelectorAll(".view"));
var links=[].slice.call(document.querySelectorAll(".vlink"));
var tip=document.getElementById("tip");
var state={};
function params(){var o={};location.hash.replace(/^#/,"").split("&").forEach(function(kv){var p=kv.split("=");if(p[0])o[decodeURIComponent(p[0])]=decodeURIComponent(p[1]||"");});return o;}
function setTheme(t){if(t)document.documentElement.setAttribute("data-theme",t);}
document.getElementById("theme").onclick=function(){
  var cur=document.documentElement.getAttribute("data-theme")||(matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light");
  setTheme(cur==="dark"?"light":"dark");};
function show(id){
  var found=false;
  views.forEach(function(v){var on=v.dataset.view===id;v.classList.toggle("on",on);if(on)found=true;});
  if(!found&&views.length){views[0].classList.add("on");id=views[0].dataset.view;}
  links.forEach(function(a){a.classList.toggle("on",a.dataset.view===id);});
  var v=document.getElementById("view-"+id);
  if(v){var s=v.querySelector("svg.graph");init(s);fit(s);}
  document.getElementById("findmsg").textContent="";document.getElementById("find").value="";
}
function route(){var p=params();setTheme(p.theme);show(p.view||(views[0]&&views[0].dataset.view));}
window.addEventListener("hashchange",route);
// ---- pan / zoom on the <g class="vp"> ----
function apply(s){var t=state[s.id];s.querySelector("g.vp").setAttribute("transform","translate("+t.x+","+t.y+") scale("+t.k+")");
  if(s.classList.contains("large")){s.style.setProperty("--fs",(12.5/Math.max(t.k,.2)).toFixed(1)+"px");s.style.setProperty("--sw",(4/Math.max(t.k,.2)).toFixed(1)+"px");}}
function fit(s){
  var c=s.parentNode,W=+s.dataset.w,H=+s.dataset.h;
  c.style.height=Math.max(360,innerHeight-c.getBoundingClientRect().top-window.scrollY*0-14)+"px";
  var cw=c.clientWidth,ch=c.clientHeight;
  s.setAttribute("viewBox","0 0 "+cw+" "+ch);
  var k=Math.min(cw/W,ch/H,1.4),y=(ch-H*k)/2;
  if(!s.classList.contains("large")&&k<0.65){    // keep labels readable: fit the width, start at the top
    k=Math.min(cw/W,0.65);y=10;}
  state[s.id]={k:k,x:(cw-W*k)/2,y:y};apply(s);
  var h=c.querySelector(".hint");if(h)h.style.display=(H*k>ch+2||W*k>cw+2)?"":"none";}
function zoom(s,f,cx,cy){var t=state[s.id];var k=Math.max(.05,Math.min(8,t.k*f));f=k/t.k;
  t.x=cx-(cx-t.x)*f;t.y=cy-(cy-t.y)*f;t.k=k;apply(s);}
function init(s){
  if(!s||s.dataset.ready)return;s.dataset.ready="1";
  var c=s.parentNode,drag=null,moved=false;
  c.addEventListener("wheel",function(ev){ev.preventDefault();var r=s.getBoundingClientRect();
    zoom(s,ev.deltaY<0?1.15:1/1.15,ev.clientX-r.left,ev.clientY-r.top);},{passive:false});
  c.addEventListener("pointerdown",function(ev){if(ev.target.closest("button"))return;drag={x:ev.clientX,y:ev.clientY};moved=false;c.classList.add("drag");});
  window.addEventListener("pointermove",function(ev){if(!drag)return;var dx=ev.clientX-drag.x,dy=ev.clientY-drag.y;
    if(Math.abs(dx)+Math.abs(dy)>3)moved=true;var t=state[s.id];t.x+=dx;t.y+=dy;drag={x:ev.clientX,y:ev.clientY};apply(s);});
  window.addEventListener("pointerup",function(){drag=null;c.classList.remove("drag");});
  s.addEventListener("click",function(ev){if(moved){ev.preventDefault();moved=false;}},true);
  c.querySelectorAll(".tools button").forEach(function(b){b.onclick=function(){
    var z=b.dataset.z;if(z==="fit")return fit(s);zoom(s,z==="in"?1.3:1/1.3,c.clientWidth/2,c.clientHeight/2);};});
  var edges=[].slice.call(s.querySelectorAll(".e"));
  s.querySelectorAll(".n").forEach(function(n){
    n.addEventListener("mouseenter",function(ev){var l=n.dataset.l;s.classList.add("dim");n.classList.add("lit");
      edges.forEach(function(e){if(e.dataset.a===l||e.dataset.b===l){e.classList.add("lit");
        var o=s.querySelector('.n[data-l="'+(e.dataset.a===l?e.dataset.b:e.dataset.a)+'"]');if(o)o.classList.add("lit");}});
      showTip(l,ev);});
    n.addEventListener("mousemove",function(ev){place(ev);});
    n.addEventListener("mouseleave",function(){s.classList.remove("dim");s.querySelectorAll(".lit").forEach(function(x){x.classList.remove("lit");});tip.style.display="none";});
  });
}
function esc(t){return String(t).replace(/[&<>"]/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});}
function showTip(l,ev){var i=INFO[l]||{};var h="<b>"+esc(l)+"</b> <span class='tk'>"+esc(KIND[i.k]||"")+(i.m?" · mathbox":"")+"</span>";
  if(i.t)h+="<div>"+esc(i.t)+"</div>";
  var m=[];if(i.a!=null)m.push("axiomCount "+i.a);
  if(i.c!=null)m.push("usesChoice "+(i.c?"<span class='yes'>yes</span>":"no"));
  if(i.d!=null)m.push("depth "+i.d);
  if(m.length)h+="<div class='tm'>"+m.join(" · ")+"</div>";
  if(i.s)h+="<div class='tm'>section: "+esc(i.s)+"</div>";
  h+="<div class='tm'>click: us.metamath.org/mpeuni/"+esc(l)+".html</div>";
  tip.innerHTML=h;tip.style.display="block";place(ev);}
function place(ev){var w=tip.offsetWidth,h=tip.offsetHeight,x=ev.clientX+14,y=ev.clientY+14;
  if(x+w>innerWidth-8)x=ev.clientX-w-14;if(y+h>innerHeight-8)y=ev.clientY-h-14;tip.style.left=x+"px";tip.style.top=y+"px";}
document.getElementById("find").addEventListener("input",function(){
  var q=this.value.trim(),v=document.querySelector(".view.on"),msg=document.getElementById("findmsg");
  if(!v)return;var s=v.querySelector("svg.graph");s.querySelectorAll(".found").forEach(function(x){x.classList.remove("found");});
  if(!q){msg.textContent="";return;}
  var hits=[].slice.call(s.querySelectorAll(".n")).filter(function(n){return n.dataset.l.indexOf(q)>=0;});
  hits.forEach(function(n){n.classList.add("found");});
  msg.textContent=hits.length+" match"+(hits.length===1?"":"es")+(hits.length?": "+hits.slice(0,4).map(function(n){return n.dataset.l;}).join(", ")+(hits.length>4?" …":""):"");
  var ex=hits.filter(function(n){return n.dataset.l===q;})[0]||hits[0];
  if(ex){var sh=ex.querySelector("rect,circle"),c=s.parentNode,t=state[s.id];
    var bx=sh.tagName==="rect"?+sh.getAttribute("x")+ +sh.getAttribute("width")/2:+sh.getAttribute("cx");
    var by=sh.tagName==="rect"?+sh.getAttribute("y")+12:+sh.getAttribute("cy");
    t.x=c.clientWidth/2-bx*t.k;t.y=c.clientHeight/2-by*t.k;apply(s);}
});
window.addEventListener("resize",function(){var v=document.querySelector(".view.on");if(v)fit(v.querySelector("svg.graph"));});
route();
})();
</script>
</body>
</html>
"""
