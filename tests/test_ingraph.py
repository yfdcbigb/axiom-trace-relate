"""In-graph closure (`axiomtrace axioms`, `verify --in-graph`): Relate recomputes the
axiom sets from the USES edges and they must equal the stored (client-DP) sets.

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

    @unittest.skipUnless(SLOW, "full in-graph verification takes ~1 min; set AXIOMTRACE_SLOW=1")
    def test_verify_in_graph_all_theorems(self):
        r = Q.verify_in_graph(self.conn)
        self.assertEqual((r["axioms"], r["identical"]), (126, 126))
        self.assertEqual(r["pairs_in_graph"], 1362649)
        self.assertEqual(r["pairs_stored"], 1362649)
        self.assertEqual(r["pairs_agree"], 1362649)


if __name__ == "__main__":
    unittest.main()
