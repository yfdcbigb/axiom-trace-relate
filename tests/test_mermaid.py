"""Mermaid output: `axiomtrace why --mermaid` and `axiomtrace paths` (axiomtrace/mermaid.py).

Pure rendering and pruning tests need nothing; the CLI tests open the real store
(data/axiomtrace) and are skipped if it is absent."""
import contextlib
import io
import re
import unittest

from axiomtrace import STORE_PATH, cli, mermaid

ZORN = ["zorn", "numth3", "cardeqv", "axac3", "ax-ac2"]


def parse_flowchart(text):
    """(node id -> text, [(id, id)]) from our flowchart output; fails on unknown lines."""
    lines = text.splitlines()
    assert lines[0] == "flowchart TD", lines[0]
    nodes, edges = {}, []
    for ln in lines[1:]:
        if m := re.fullmatch(r'  (n\d+)\["([^"\[\]|<>]*(?:<br/>[^"\[\]|<>]*)?)"\]', ln):
            nodes[m[1]] = m[2]
        elif m := re.fullmatch(r"  (n\d+) --> (n\d+)", ln):
            edges.append((m[1], m[2]))
        elif not re.fullmatch(r"  (classDef \w+ fill:#\w+,stroke:#\w+|class n\d+ \w+)", ln):
            raise AssertionError(f"unexpected line: {ln!r}")
    return nodes, edges


def labelled_edges(text):
    nodes, edges = parse_flowchart(text)
    lab = {k: v.split("<br/>")[0] for k, v in nodes.items()}
    return [(lab[a], lab[b]) for a, b in edges]


class TestRender(unittest.TestCase):
    def test_chain_flowchart(self):
        text = mermaid.flowchart(mermaid.chain_edges([ZORN]), start="zorn", target="ax-ac2")
        self.assertEqual(labelled_edges(text), list(zip(ZORN, ZORN[1:])))
        self.assertIn("class n0 start", text)
        self.assertIn("class n4 axiom", text)

    def test_merged_chains_no_duplicate_edges(self):
        es = mermaid.chain_edges([["a", "b", "d"], ["a", "c", "d"], ["a", "b", "d"]])
        self.assertEqual(es, [("a", "b"), ("b", "d"), ("a", "c"), ("c", "d")])

    def test_descriptions_escaped_and_shortened(self):
        text = mermaid.flowchart([("x.1", "ax-y")], descriptions={
            "x.1": 'A "quoted" <b>|set|</b> [of] things. Second sentence.',
            "ax-y": "word " * 30})
        nodes, _ = parse_flowchart(text)        # would fail on raw " [ ] | < >
        self.assertIn("#quot;quoted#quot;", nodes["n0"])
        self.assertNotIn("Second sentence", nodes["n0"])
        self.assertTrue(nodes["n1"].endswith("…"))
        self.assertLessEqual(len(mermaid.short("word " * 30)), 40)

    def test_prune_keeps_small_graphs(self):
        es = [("s", "a"), ("a", "t")]
        self.assertEqual(mermaid.prune(es, "s", "t", 30), (es, False))

    def test_prune_shortest_path_and_first_hops(self):
        # s has 3 first hops; every one reaches t; plus a large tangle under h1.
        es = [("s", "h1"), ("s", "h2"), ("s", "h3"), ("h1", "t"), ("h2", "m"), ("m", "t"),
              ("h3", "t")] + [(f"x{i}", "t") for i in range(40)] + [("h1", f"x{i}") for i in range(40)]
        kept, pruned = mermaid.prune(es, "s", "t", 8)
        self.assertTrue(pruned)
        self.assertLessEqual(len(kept), 8)
        self.assertEqual(kept[:2], [("s", "h1"), ("h1", "t")])     # a shortest path first
        for h in ("h1", "h2", "h3"):
            self.assertIn(("s", h), kept)
        # every kept edge is an original edge and every kept node still reaches t
        self.assertTrue(set(kept) <= set(es))
        reach = {"t"}
        for _ in kept:
            reach |= {a for a, b in kept if b in reach}
        self.assertEqual({x for e in kept for x in e}, reach)


def run_cli(*argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        cli.main(list(argv))
    return buf.getvalue()


@unittest.skipUnless(STORE_PATH.exists(), "real store data/axiomtrace not present")
class TestCliRealStore(unittest.TestCase):
    def test_why_mermaid_describe(self):
        text = run_cli("why", "zorn", "ax-ac2", "--mermaid", "--describe")
        self.assertEqual(labelled_edges(text), list(zip(ZORN, ZORN[1:])))
        nodes, _ = parse_flowchart(text)
        self.assertEqual(nodes["n0"], "zorn<br/>Zorn's Lemma")

    def test_paths_zorn_is_the_single_chain(self):
        # every path from zorn to ax-ac2 goes through numth3 -> cardeqv -> axac3
        self.assertEqual(sorted(labelled_edges(run_cli("paths", "zorn", "ax-ac2", "--mermaid"))),
                         sorted(zip(ZORN, ZORN[1:])))

    def test_paths_dimval_and_pruning(self):
        import json
        full = json.loads(run_cli("paths", "dimval", "ax-ac2", "--json"))
        self.assertEqual((full["nodes_on_paths"], full["edges_on_paths"], full["pruned"]), (21, 26, False))
        self.assertIn(["numth3", "cardeqv"], full["edges"])
        self.assertEqual(len(full["shortest_chain"]) - 1, 10)
        es = labelled_edges(run_cli("paths", "dimval", "ax-ac2", "--mermaid", "--max-edges", "12"))
        self.assertLessEqual(len(es), 12)
        self.assertTrue(set(es) <= {tuple(e) for e in full["edges"]})
        self.assertEqual(es[0][0], "dimval")
        self.assertEqual(es[-1][1], "ax-ac2")

if __name__ == "__main__":
    unittest.main()
