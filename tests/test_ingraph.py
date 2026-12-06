"""In-graph closure (`axiomtrace axioms`, `verify --in-graph`) and impact analysis
(`axiomtrace impact`): Relate computes them from the USES edges; they must equal the
stored (client-DP) sets and a client-side reverse BFS over the parsed edges.

Fast tests use a temporary store built from tests/fixtures/tiny.mm. Tests on the real
store (data/axiomtrace) are skipped if it is absent; the full all-theorem statement
(~1 min) runs only with AXIOMTRACE_SLOW=1."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

import relate

from axiomtrace import STORE_PATH, answer
from axiomtrace import query as Q
from axiomtrace.closure import compute
from axiomtrace.parse import parse_text

FIXTURES = Path(__file__).parent / "fixtures"
SLOW = os.environ.get("AXIOMTRACE_SLOW") == "1"


def build_tiny_store():
    """(tmpdir, store path, parsed records, closure rows) for tiny.mm, no vectors."""
    from axiomtrace import load
    p = parse_text((FIXTURES / "tiny.mm").read_text(encoding="utf-8"))
    rows, _ = compute(p.records)
    tmp = Path(tempfile.mkdtemp(prefix="axiomtrace-ingraph-"))
    path = tmp / "store"
    load.build_store(path, p.records, rows, p.sections.sections, load.build_props({}, {}))
    return tmp, path, p.records, rows


class TestTinyInGraph(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.path, cls.records, cls.rows = build_tiny_store()
        cls.conn = relate.connect(str(cls.path), read_only=True)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_closure_equals_client_dp_for_every_theorem(self):
        for lab, row in self.rows.items():
            live, secs = Q.closure_in_graph(self.conn, lab)
            self.assertEqual(live, sorted(row["axioms"]), lab)
            self.assertGreaterEqual(secs, 0)

    def test_footprint_in_graph_block(self):
        fp = answer.footprint(self.conn, "idd")
        g = fp["in_graph"]
        self.assertTrue(g["matches_stored"])
        self.assertEqual(g["axiom_count"], g["stored_count"])
        self.assertEqual(g["only_in_graph"], [])
        self.assertIn("-[:USES]->+(a:Axiom)", g["cypher"])
        self.assertTrue(fp["evidence"]["in_graph_matches_stored"])
        self.assertNotIn("in_graph", answer.footprint(self.conn, "idd", live=False))

    def test_unknown_label(self):
        self.assertEqual(Q.closure_in_graph(self.conn, "no-such-label")[0], [])
        self.assertIn("error", answer.footprint(self.conn, "no-such-label"))

    def test_verify_in_graph_all_identical(self):
        r = Q.verify_in_graph(self.conn)
        n_axioms = sum(1 for x in self.records if x["cls"] == "Axiom")
        pairs = sum(len(row["axioms"]) for row in self.rows.values())
        self.assertEqual(r["axioms"], n_axioms)
        self.assertEqual(r["identical"], n_axioms)
        self.assertEqual((r["pairs_in_graph"], r["pairs_stored"], r["pairs_agree"]),
                         (pairs, pairs, pairs))
        self.assertEqual(r["mismatched"], [])

    def test_verify_in_graph_detects_a_wrong_stored_set(self):
        """Corrupt one stored set in a writable copy: the statement must flag that axiom."""
        tmp = Path(tempfile.mkdtemp(prefix="axiomtrace-ingraph-bad-"))
        try:
            bad = tmp / "store"
            shutil.copytree(self.path, bad)
            w = relate.connect(str(bad))
            w.execute("MATCH (t:Theorem {label: 'idd'}) SET t.axioms = ['ax-1']").fetchall()
            w.commit()
            w.close()
            c = relate.connect(str(bad), read_only=True)
            try:
                r = Q.verify_in_graph(c)
            finally:
                c.close()
            self.assertLess(r["identical"], r["axioms"])
            self.assertTrue(r["mismatched"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def reverse_bfs(records, start):
    rev = {}
    for r in records:
        if r["cls"] == "Theorem":
            for u in r["uses"]:
                rev.setdefault(u, []).append(r["label"])
    seen, todo = set(), [start]
    while todo:
        for t in rev.get(todo.pop(), ()):
            if t not in seen:
                seen.add(t)
                todo.append(t)
    return seen


class TestTinyImpact(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.path, cls.records, cls.rows = build_tiny_store()
        cls.conn = relate.connect(str(cls.path), read_only=True)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_impact_equals_reverse_bfs_for_every_assertion(self):
        labels = [r["label"] for r in self.records if r["typecode"] == "|-"]
        self.assertTrue(labels)
        for lab in labels:
            graph, _ = Q.impact_labels(self.conn, lab)
            self.assertEqual(graph, reverse_bfs(self.records, lab), lab)
            out = answer.impact(self.conn, lab)
            self.assertEqual(out["dependents_count"], len(graph), lab)

    def test_axiom_impact_matches_stored_closure(self):
        out = answer.impact(self.conn, "ax-1")
        self.assertEqual(out["target"]["kind"], "Axiom")
        self.assertGreater(out["dependents_count"], 0)
        self.assertTrue(out["evidence"]["matches_stored_closure"])
        users = {lab for lab, row in self.rows.items() if "ax-1" in row["axioms"]}
        self.assertEqual(out["dependents_count"], len(users))
        self.assertEqual(out["dependents_count"],
                         out["main_body_dependents"] + out["mathbox_dependents"])
        self.assertIn("would need a new proof", out["semantics"])
        self.assertIn("not mean they would be false", out["semantics"])

    def test_limits_and_unknown_label(self):
        out = answer.impact(self.conn, "ax-1", limit=1, sections=0)
        self.assertLessEqual(len(out["most_used_dependents"]), 1)
        self.assertEqual(out["sections"], [])
        self.assertIn("error", answer.impact(self.conn, "no-such-label"))

    def test_mcp_tool_impact(self):
        import json
        from axiomtrace import mcp_server as M
        out = M.tool_impact(self.conn, "ax-1", 10000, -5)
        self.assertLessEqual(len(out["most_used_dependents"]), M.MAX_K)
        for key in ("question", "answer", "semantics", "target", "dependents_count",
                    "most_used_dependents", "sections", "evidence", "how_to_verify"):
            self.assertIn(key, out)
        json.dumps(out)


@unittest.skipUnless(STORE_PATH.exists(), "real store data/axiomtrace not present")
class TestRealStoreInGraph(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = relate.connect(str(STORE_PATH), read_only=True)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def test_zorn_and_2p2e4(self):
        for lab, n in (("zorn", 22), ("2p2e4", 15)):
            g = answer.in_graph(self.conn, lab, answer.theorem(self.conn, lab)["axioms"])
            self.assertEqual((g["axiom_count"], g["stored_count"], g["matches_stored"]), (n, n, True))
            self.assertLess(g["seconds"], 5)

    def test_impact_known_counts(self):
        for lab, n in (("ax-ac2", 339), ("ax-groth", 22), ("zorn", 3)):
            out = answer.impact(self.conn, lab, limit=3, sections=3)
            self.assertEqual(out["dependents_count"], n, lab)
            if lab.startswith("ax-"):
                self.assertTrue(out["evidence"]["matches_stored_closure"], lab)

    @unittest.skipUnless(SLOW, "full in-graph verification takes ~1 min; set AXIOMTRACE_SLOW=1")
    def test_verify_in_graph_all_theorems(self):
        r = Q.verify_in_graph(self.conn)
        self.assertEqual((r["axioms"], r["identical"]), (126, 126))
        self.assertEqual(r["pairs_in_graph"], 1362649)
        self.assertEqual(r["pairs_stored"], 1362649)
        self.assertEqual(r["pairs_agree"], 1362649)


ORACLE = Path(__file__).resolve().parent.parent / "validation" / "oracle" / "impact_usage_recursive.json.gz"


@unittest.skipUnless(ORACLE.exists(), "metamath-exe impact oracle not present")
class TestImpactOracle(unittest.TestCase):
    """`impact` (in the graph) vs metamath-exe `show usage <label> /recursive`, a few labels
    (all 163 node labels: scripts/validate_impact.py --oracle)."""

    @classmethod
    def setUpClass(cls):
        import gzip
        import json
        with gzip.open(ORACLE, "rt", encoding="utf-8") as f:
            cls.oracle = json.load(f)
        cls.usage = cls.oracle["usage"]

    def test_oracle_file(self):
        self.assertIn("580b4bd5", self.oracle["meta"]["source"])
        self.assertIn("e8e63547", self.oracle["meta"]["source"])
        self.assertEqual(sum(k.startswith("ax-") for k in self.usage), 126)
        self.assertEqual(len(self.usage["ax-ac2"]), 339)
        self.assertEqual(len(self.usage["zorn"]), 3)
        self.assertEqual(len(self.usage["ax-groth"]), 22)
        self.assertEqual(self.usage["ax-ac2"], sorted(self.usage["ax-ac2"]))

    @unittest.skipUnless(STORE_PATH.exists(), "real store data/axiomtrace not present")
    def test_graph_equals_metamath_exe(self):
        conn = relate.connect(str(STORE_PATH), read_only=True)
        try:
            for lab in ("ax-ac2", "zorn", "ax-groth", "ax-reg", "numth3", "ac5"):
                graph, _ = Q.impact_labels(conn, lab)
                self.assertEqual(graph, set(self.usage[lab]), lab)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
