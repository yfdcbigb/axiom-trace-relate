"""Mermaid flowcharts of USES chains and path subgraphs (GitHub renders ```mermaid).

Node text = the theorem label, optionally followed by the first words of its description.
"""
import collections
import re

MAX_EDGES = 30


def short(text, n=40):
    """First sentence of a description, at most n characters."""
    s = re.split(r"(?<=\.)\s", (text or "").strip(), maxsplit=1)[0].rstrip(".")
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def _esc(s):
    return (s.replace("&", "#amp;").replace('"', "#quot;").replace("<", "#lt;").replace(">", "#gt;")
            .replace("[", "#91;").replace("]", "#93;").replace("|", "#124;"))


def flowchart(edges, nodes=None, descriptions=None, start=None, target=None, title=None):
    """Mermaid `flowchart TD` for edges [(a, b)] (a's proof uses b)."""
    order = list(nodes or [])
    if not order and start is not None:      # breadth-first from the start node
        succ = collections.defaultdict(list)
        for a, b in edges:
            succ[a].append(b)
        order, todo = [start], collections.deque([start])
        while todo:
            for b in sorted(succ[todo.popleft()]):
                if b not in order:
                    order.append(b)
                    todo.append(b)
    for a, b in edges:
        for x in (a, b):
            if x not in order:
                order.append(x)
    ids = {lab: f"n{i}" for i, lab in enumerate(order)}
    out = []
    if title:
        out += ["---", f"title: {title}", "---"]
    out.append("flowchart TD")
    for lab in order:
        text = _esc(lab)
        d = (descriptions or {}).get(lab)
        if d:
            text += f"<br/>{_esc(short(d))}"
        out.append(f'  {ids[lab]}["{text}"]')
    for a, b in edges:
        out.append(f"  {ids[a]} --> {ids[b]}")
    if start in ids:
        out.append("  classDef start fill:#dbe8fb,stroke:#2f5d9e")
        out.append(f"  class {ids[start]} start")
    if target in ids:
        out.append("  classDef axiom fill:#fbe0dc,stroke:#b03a2e")
        out.append(f"  class {ids[target]} axiom")
    return "\n".join(out) + "\n"


def chain_edges(chains):
    """Edges of one or more label chains, without duplicates, in order."""
    seen, out = set(), []
    for c in chains:
        for e in zip(c, c[1:]):
            if e not in seen:
                seen.add(e)
                out.append(e)
    return out


def prune(edges, source, target, max_edges=MAX_EDGES):
    """If the path subgraph has more than max_edges edges, keep a shortest path plus, for
    each first hop of `source`, that edge and a shortest path from it to `target`
    (ties broken by label), up to max_edges. Returns (edges, pruned?)."""
    if len(edges) <= max_edges:
        return list(edges), False
    succ, pred = collections.defaultdict(list), collections.defaultdict(list)
    for a, b in edges:
        succ[a].append(b)
        pred[b].append(a)
    dist, todo = {target: 0}, collections.deque([target])
    while todo:                              # distance to target, inside the subgraph
        b = todo.popleft()
        for a in pred[b]:
            if a not in dist:
                dist[a] = dist[b] + 1
                todo.append(a)

    def down(n):                             # a shortest path n -> target
        path = []
        while n != target:
            nxt = min(m for m in succ[n] if dist.get(m) == dist[n] - 1)
            path.append((n, nxt))
            n = nxt
        return path

    keep = []
    first_hops = sorted((m for m in succ[source] if m in dist), key=lambda m: (dist[m], m))
    for m in first_hops:
        add = [e for e in [(source, m)] + down(m) if e not in keep]
        if keep and len(keep) + len(add) > max_edges:
            continue
        keep += add
    return keep, True
