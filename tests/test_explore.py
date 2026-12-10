"""`axiomtrace explore`: the self-contained HTML graph explorer.

Fast tests run the generator on a temporary store built from tests/fixtures/tiny.mm.
The real store is checked in CI (scripts/ci_quickstart.sh: `explore --json | ci_assert.py
explore`: zorn 4 hops, 339 dependents of ax-ac2, ...)."""
import contextlib
import html.parser
import io
import json
import re
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import relate

from axiomtrace import cli, explore
from axiomtrace import query as Q
from tests.test_ingraph import build_tiny_store, reverse_bfs

TINY_VIEWS = [
    {"kind": "paths", "id": "p", "source": "idd", "target": "ax-1", "title": "paths idd -> ax-1"},
    {"kind": "footprint", "id": "f", "label": "idd", "title": "footprint <idd> & co"},
    {"kind": "compare", "id": "c", "a": "a1i", "b": "id", "title": "a1i vs id"},
    {"kind": "impact", "id": "i", "label": "ax-1", "top": 3, "sections": 3, "title": "impact ax-1"},
    {"kind": "deep", "id": "d", "label": "mbthm", "short_target": "ax-1", "title": "deep mbthm"},
    {"kind": "paths", "id": "missing", "source": "zorn", "target": "ax-ac2", "title": "not in tiny"},
]
ALLOWED_URL = re.compile(r"https://(us\.metamath\.org/mpeuni/[A-Za-z0-9._-]+\.html|github\.com/)")
VOID = {"meta", "br", "input", "img", "hr", "link", "source", "wbr", "area", "base", "col"}
SVG_VOID = {"path", "rect", "circle", "line", "polyline", "polygon", "ellipse", "stop", "use"}


class Balance(html.parser.HTMLParser):
    """Checks that every non-void element is closed in order."""

    def __init__(self):
        super().__init__()
        self.stack, self.errors = [], []

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"unexpected </{tag}>, open: {self.stack[-3:]}")
            if tag in self.stack:
                while self.stack and self.stack.pop() != tag:
                    pass
        else:
            self.stack.pop()


def svg_of(page, vid):
    m = re.search(r'<svg class="graph[^"]*" id="svg-' + re.escape(vid) + r'".*?</svg>', page, re.S)
    return m.group(0) if m else None


class TestLayout(unittest.TestCase):
    def test_edges_point_down_and_nodes_do_not_overlap(self):
        nodes = ["a", "b", "c", "d", "e"]
        edges = [("a", "b"), ("a", "c"), ("b", "d"), ("c", "d"), ("a", "e"), ("e", "d")]
        pos, routes, W, H = explore.layered(nodes, edges, sinks_bottom=True)
        for (a, b), r in zip(edges, routes):
            self.assertLess(pos[a][1], pos[b][1])
            self.assertEqual(r[0][:2], pos[a][:2])
            self.assertEqual(r[-1][:2], pos[b][:2])
        same_row = [(m, n) for m in nodes for n in nodes if m < n and pos[m][1] == pos[n][1]]
        for m, n in same_row:
            self.assertGreaterEqual(abs(pos[m][0] - pos[n][0]), (pos[m][2] + pos[n][2]) / 2, (m, n))
        for cx, cy, w in pos.values():
            self.assertTrue(0 <= cx - w / 2 and cx + w / 2 <= W and 0 <= cy <= H)

    def test_long_edge_gets_bends(self):
        pos, routes, _, _ = explore.layered(["a", "b", "c"], [("a", "b"), ("b", "c"), ("a", "c")])
        self.assertEqual(len(routes[2]), 3)          # a -> dummy -> c

    def test_cycle_is_rejected(self):
        with self.assertRaises(ValueError):
            explore.layered(["a", "b"], [("a", "b"), ("b", "a")])

    def test_horizontal_swaps_axes(self):
        pos, _, W, H = explore.layered(["a", "b"], [("a", "b")], large=True, horizontal=True)
        self.assertLess(pos["a"][0], pos["b"][0])
        self.assertEqual(pos["a"][1], pos["b"][1])


class TestTinyExplorer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.path, cls.records, cls.rows = build_tiny_store()
        cls.conn = relate.connect(str(cls.path), read_only=True)
        cls.logged = []
        cls.page, cls.summary = explore.generate(cls.conn, TINY_VIEWS, log=cls.logged.append)
        cls.views = {v["id"]: v for v in cls.summary["views"]}

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_views_built_and_missing_one_skipped(self):
        self.assertEqual(list(self.views), ["p", "f", "c", "i", "d"])
        self.assertTrue(any("missing" in m and "zorn" in m for m in self.logged))

    def test_html_is_balanced_and_svgs_are_xml(self):
        p = Balance()
        p.feed(self.page)
        p.close()
        self.assertEqual(p.errors, [])
        self.assertEqual(p.stack, [])
        self.assertTrue(self.page.startswith("<!DOCTYPE html>"))
        for vid in self.views:
            root = ET.fromstring(svg_of(self.page, vid))
            self.assertEqual(root.tag, "svg")

    def test_self_contained(self):
        urls = re.findall(r"https?://[^\s\"'<>)]+", self.page)
        self.assertTrue(urls)
        self.assertEqual([u for u in urls if not ALLOWED_URL.match(u)], [])
        for bad in ("<script src", "<link", "@import", "url(http", "fetch(", "XMLHttpRequest",
                    "<iframe", "<img"):
            self.assertNotIn(bad, self.page)
        info = json.loads(re.search(r'<script id="nodeinfo" type="application/json">(.*?)</script>',
                                    self.page, re.S).group(1))
        drawn = set(re.findall(r'class="n [^"]*" data-l="([^"]+)"', self.page))
        self.assertEqual(drawn - set(info), set())

    def test_counts_in_page_match_summary(self):
        for vid, v in self.views.items():
            sec = re.search(r'<section class="view" id="view-' + vid + r'"[^>]*data-nodes="(\d+)" '
                            r'data-edges="(\d+)"', self.page)
            svg = svg_of(self.page, vid)
            nodes = re.findall(r'<a href="([^"]+)" target="_blank" rel="noopener" class="n [^"]*" '
                               r'data-l="([^"]+)"', svg)
            self.assertEqual(int(sec.group(1)), v["nodes"], vid)
            self.assertEqual(int(sec.group(2)), v["edges"], vid)
            self.assertEqual(len(nodes), v["nodes"], vid)
            self.assertEqual(len({lab for _, lab in nodes}), v["nodes"], vid)
            self.assertEqual(len(re.findall(r'<path class="e ', svg)), v["edges"], vid)
            for href, lab in nodes:
                self.assertEqual(href, explore.MM_URL.format(lab))

    def test_paths_view_equals_query(self):
        edges, _ = Q.paths_subgraph(self.conn, "idd", "ax-1")
        s = self.views["p"]["stats"]
        self.assertEqual((s["nodes"], s["edges"]), (len({n for e in edges for n in e}), len(edges)))
        self.assertEqual(s["chain"][0], "idd")
        self.assertEqual(s["chain"][-1], "ax-1")
        self.assertEqual(s["hops"], len(s["chain"]) - 1)

    def test_footprint_view_equals_stored_closure(self):
        s = self.views["f"]["stats"]
        self.assertEqual(s["axioms"], len(self.rows["idd"]["axioms"]))
        self.assertTrue(s["same"])
        self.assertEqual(s["edges"], s["nodes"] - 1)     # union of chains from one root: a tree

    def test_compare_view(self):
        s = self.views["c"]["stats"]
        a, b = set(self.rows["a1i"]["axioms"]), set(self.rows["id"]["axioms"])
        self.assertEqual((s["a"], s["b"]), (len(a), len(b)))
        self.assertEqual(s["only_b"], sorted(b - a))
        self.assertEqual(len(s["chains"]), len(a ^ b))
        self.assertIn("axioms used by both", svg_of(self.page, "c"))

    def test_impact_view_equals_reverse_bfs(self):
        s = self.views["i"]["stats"]
        deps = reverse_bfs(self.records, "ax-1")
        self.assertEqual(s["dependents"], len(deps))
        self.assertEqual(s["nodes"], len(deps) + 1)
        self.assertEqual(s["stored"], len(deps))

    def test_deep_view(self):
        s = self.views["d"]["stats"]
        self.assertEqual(s["depth"], self.rows["mbthm"]["depth"])
        self.assertEqual(s["edges"], s["depth"])
        self.assertEqual(s["checked"], s["edges"])

    def test_cypher_and_provenance_shown(self):
        self.assertIn("-[:USES]-&gt;+", self.page)
        self.assertIn("SHORTEST 1", self.page)
        self.assertIn("axiomtrace explore", self.page)
        self.assertIn("(:Build)", self.page)
        self.assertLess(self.summary["bytes"], 1_500_000)

    def test_cli_writes_file_and_json(self):
        out = Path(tempfile.mkdtemp(prefix="axiomtrace-explore-", dir=self.tmp)) / "x.html"
        buf = io.StringIO()
        with mock.patch("axiomtrace.query.open_store",
                        lambda: relate.connect(str(self.path), read_only=True)), \
                mock.patch.object(explore, "DEFAULT_VIEWS", TINY_VIEWS[:2]), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            cli.main(["explore", "--html", str(out), "--json"])
        d = json.loads(buf.getvalue())
        self.assertEqual([v["id"] for v in d["views"]], ["p", "f"])
        self.assertEqual(d["bytes"], len(out.read_bytes()))
        self.assertIn('id="view-f"', out.read_text(encoding="utf-8"))

    def test_no_view_is_an_error(self):
        with self.assertRaises(ValueError):
            explore.generate(self.conn, [TINY_VIEWS[-1]])


if __name__ == "__main__":
    unittest.main()
