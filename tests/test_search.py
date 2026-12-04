"""Phase B unit tests: text cleaning, full-text escaping, RRF fusion, INT8
quantisation, and the shape of the MCP wrapper's tool output (on a small
temporary Relate store built from tests/fixtures/tiny.mm)."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
import relate

from axiomtrace import search as S
from axiomtrace.clean import clean, clean_comment, strip_math
from axiomtrace.closure import compute
from axiomtrace.embed import DIM, dequantize, quantize, text_hash
from axiomtrace.parse import parse_text

FIXTURES = Path(__file__).parent / "fixtures"
HOSTILE = ['~ canth', 'x^2', '"power set"', '(zorn', 'a:b', '\\', '/', '&&', '||', '!', '-',
           '+', '*', '?', '[a]', '{b}', 'AND', 'NOT x', 'a OR', 'ax-ac2', "Zorn's lemma", '', '   ']


class TestClean(unittest.TestCase):
    def test_math_removed_and_counted(self):
        text, n = clean_comment("If ` ph ` is true then ` ( ph -> ps ) ` holds.")
        self.assertEqual(text, "If is true then holds.")
        self.assertEqual(n, 2)

    def test_double_backtick_inside_math(self):
        self.assertEqual(strip_math("a ` ( F `` 0 ) ` b")[1], 1)
        self.assertNotIn("F", clean("a ` ( F `` 0 ) ` b"))

    def test_cross_reference_keeps_label(self):
        self.assertEqual(clean("See ~ zorn2 for a version."), "See zorn2 for a version.")

    def test_link_removed_and_literal_tilde(self):
        self.assertEqual(clean("Primer at ~ http://www.example.org/~~h/p.pdf . Done."), "Primer at. Done.")
        self.assertEqual(clean("a ~~ b"), "a ~ b")

    def test_bibliography_page_dropped(self):
        self.assertEqual(clean("Theorem 6M of [Enderton] p. 151."), "Theorem 6M of Enderton.")
        self.assertEqual(clean("See [Margaris] pp. 49-50, A1."), "See Margaris, A1.")

    def test_admin_parentheticals_removed(self):
        c = ("Zorn's Lemma. (Contributed by NM, 12-Aug-2004.) (Revised by Mario Carneiro, "
             "9-May-2015.) (Proof shortened by X, 1-Jan-2020.) (New usage is discouraged.) "
             "(Proof modification is discouraged.)")
        self.assertEqual(clean(c), "Zorn's Lemma.")

    def test_descriptive_parenthetical_kept(self):
        self.assertEqual(clean("Cantor (no surjection onto the power set)."),
                         "Cantor (no surjection onto the power set).")

    def test_html_italics_entities(self):
        self.assertEqual(clean("<HTML><i>Note</i></HTML>: _Simp_ by G&eacute;rard."),
                         "Note: Simp by Gérard.")

    def test_empty(self):
        self.assertEqual(clean_comment(""), ("", 0))
        self.assertEqual(clean("` ph `"), "")


class TestSanitize(unittest.TestCase):
    def test_only_alphanumeric_terms(self):
        self.assertEqual(S.sanitize('x^2 ~ "power set" (a:b) \\ AND'), "x 2 power set a b and")
        self.assertEqual(S.sanitize("ax-ac2"), "ax ac2")

    def test_operators_lowercased(self):
        self.assertEqual(S.sanitize("NOT basis OR AND"), "not basis or and")

    def test_nothing_left(self):
        for q in ("", "   ", "~^*?", None):
            self.assertIsNone(S.sanitize(q))


class TestRRF(unittest.TestCase):
    def test_fusion_scores_and_order(self):
        a = [{"label": "x"}, {"label": "y"}, {"label": "z"}]
        b = [{"label": "y"}, {"label": "w"}]
        out = S.rrf_fuse([a, b], k=10)
        self.assertEqual([r["label"] for r in out], ["y", "x", "w", "z"])
        self.assertAlmostEqual(out[0]["score"], 1 / 62 + 1 / 61)
        self.assertAlmostEqual(out[1]["score"], 1 / 61)

    def test_ties_broken_by_label(self):
        out = S.rrf_fuse([[{"label": "b"}], [{"label": "a"}]], k=2)
        self.assertEqual([r["label"] for r in out], ["a", "b"])

    def test_k_limits(self):
        self.assertEqual(len(S.rrf_fuse([[{"label": str(i)} for i in range(50)]], k=10)), 10)


class TestQuantize(unittest.TestCase):
    def test_range_and_dtype(self):
        v = np.random.default_rng(1).normal(size=(20, DIM)).astype(np.float32)
        q = quantize(v)
        self.assertEqual(q.dtype, np.int8)
        self.assertLessEqual(int(np.abs(q).max()), 127)
        self.assertEqual(int(np.abs(q).max(axis=1).min()) > 0, True)

    def test_cosine_preserved(self):
        rng = np.random.default_rng(2)
        v = rng.normal(size=(50, DIM)).astype(np.float32)
        v /= np.linalg.norm(v, axis=1, keepdims=True)
        d = dequantize(quantize(v))
        self.assertGreater(float(np.min(np.sum(v * d, axis=1))), 0.998)

    def test_scale_invariant(self):
        v = np.random.default_rng(3).normal(size=(1, DIM))
        self.assertTrue(np.array_equal(quantize(v), quantize(v * 7.5)))

    def test_text_hash_stable(self):
        self.assertEqual(text_hash("abc"), text_hash("abc"))
        self.assertNotEqual(text_hash("abc"), text_hash("abd"))


class TestTinyStore(unittest.TestCase):
    """Builds a real directory store from tiny.mm with deterministic fake vectors."""

    @classmethod
    def setUpClass(cls):
        from axiomtrace import load
        p = parse_text((FIXTURES / "tiny.mm").read_text(encoding="utf-8"))
        rows, _ = compute(p.records)
        cls.tmp = Path(tempfile.mkdtemp(prefix="axiomtrace-test-"))
        cls.path = cls.tmp / "store"
        rng = np.random.default_rng(7)
        thm = [r["label"] for r in p.records if r["cls"] == "Theorem"]
        cls.vecs = {lab: quantize(rng.normal(size=(1, DIM)))[0] for lab in thm}
        load.build_store(cls.path, p.records, rows, p.sections.sections,
                         load.build_props({}, {}), vectors=cls.vecs)
        cls.conn = relate.connect(str(cls.path), read_only=True, preview=S.PREVIEW)
        cls.qvec = [float(x) for x in dequantize([cls.vecs["id"]])[0]]

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_hostile_fulltext_inputs_do_not_error(self):
        for q in HOSTILE:
            S.fulltext(self.conn, q, 5)                       # must not raise
            S.fulltext(self.conn, q, 5, S.Filters(without="ax-1"))

    def test_fulltext_finds_label_and_text(self):
        self.assertEqual(S.fulltext(self.conn, "Identity", 3)[0]["label"], "id")
        self.assertIn("mbthm", [r["label"] for r in S.fulltext(self.conn, "mbthm", 3)])

    def test_vector_self_match_and_filters(self):
        rows, _ = S.search(self.conn, None, "vector", 3, qvec=self.qvec)
        self.assertEqual(rows[0]["label"], "id")
        rows, _ = S.search(self.conn, None, "vector", 10, S.Filters(no_mathbox=True), qvec=self.qvec)
        self.assertNotIn("mbthm", [r["label"] for r in rows])
        rows, _ = S.search(self.conn, None, "vector", 10, S.Filters(without="ax-1"), qvec=self.qvec)
        for r in rows:
            ax = self.conn.execute("MATCH (t:Theorem {label: $l}) RETURN t.axioms AS a",
                                   {"l": r["label"]}).fetchall()[0]["a"]
            self.assertNotIn("ax-1", ax)

    def test_hybrid_native_and_client(self):
        for how in ("native", "client"):
            rows, _ = S.search(self.conn, "Identity", "hybrid", 5, None, how, qvec=self.qvec)
            self.assertEqual(rows[0]["label"], "id", how)
            self.assertTrue(all("url" in r and "rank" in r for r in rows))
        # both fusions are RRF with k = 60 over the same two lists
        nat = S.hybrid_native(self.conn, "Identity", 5, qvec=self.qvec)
        cli = S.hybrid_client(self.conn, "Identity", 5, qvec=self.qvec)
        self.assertEqual([r["label"] for r in nat], [r["label"] for r in cli])
        for a, b in zip(nat, cli):
            self.assertAlmostEqual(a["score"], b["score"], places=9)

    def test_wrapper_tool_shapes(self):
        from axiomtrace import mcp_server as M
        fp = M.tool_footprint(self.conn, "idd")
        for key in ("question", "answer", "theorem", "axioms", "choice_axioms", "chain",
                    "evidence", "how_to_verify"):
            self.assertIn(key, fp)
        self.assertEqual(fp["theorem"]["url"], "https://us.metamath.org/mpeuni/idd.html")
        self.assertIn(fp["evidence"]["oracle_match"], ("match", "mismatch", "unchecked"))
        why = M.tool_why(self.conn, "idd", "ax-1", 9)
        self.assertEqual(why["answer"], "yes")
        self.assertTrue(why["evidence"]["chain_each_hop_in_proof"])
        self.assertEqual(why["chains"][0]["chain"][0]["label"], "idd")
        self.assertEqual(why["chains"][0]["chain"][-1]["label"], "ax-1")
        cmp_ = M.tool_compare(self.conn, "id", "mbthm")
        self.assertTrue({"only_a", "only_b", "both", "chains", "evidence"} <= set(cmp_))
        alt = M.tool_alternatives(self.conn, "id", "ax-mp", 500)
        self.assertTrue({"theorem", "results", "evidence"} <= set(alt))
        self.assertTrue(all(r["label"] != "id" for r in alt["results"]))
        srch = M.tool_search(self.conn, 'x^2 ~ "Identity"', 1000, None, "fulltext")
        self.assertLessEqual(len(srch["results"]), M.MAX_K)
        self.assertTrue({"rank", "label", "url", "score", "uses_choice", "text"}
                        <= set(srch["results"][0]))
        self.assertIn("error", M.tool_search(self.conn, "x", 5, None, "nonsense"))
        self.assertIn("error", M.tool_footprint(self.conn, "no-such-label"))
        self.assertIn("setmm_sha", M.tool_validation(self.conn))
        json.dumps([fp, why, cmp_, alt, srch])                # all JSON-serialisable

    def test_constraint_demo_filter_removes_violations(self):
        from axiomtrace import constraint as C
        qs = [{"id": "t1", "question": "Identity", "expected": ["idd"]},
              {"id": "t2", "question": "inference", "expected": []}]
        for mode in ("fulltext", "vector", "hybrid"):
            res = C.run(self.conn, qs, mode, 10, without="ax-2", qvecs={"t1": self.qvec, "t2": self.qvec})
            t = res["totals"]
            self.assertGreaterEqual(t["violations_only"], 1, mode)        # `id` uses ax-2
            self.assertEqual(t["violations_filtered"], 0, mode)
            self.assertEqual(t["questions"], 2)
            for q in res["questions"]:
                self.assertNotIn("id", [h["label"] for h in q["search_filtered"]])
                self.assertEqual(q["violations_only"], sum(h["violates"] for h in q["search_only"]))
            line = C.summary_line(res)
            self.assertTrue(line.startswith(f"search only: {t['violations_only']}/{t['results_only']} use ax-2"))
            self.assertTrue(line.endswith(f"search + graph filter: 0/{t['results_filtered']}"))
            json.dumps(res)
        # tiny.mm has no choice axiom: the default 'choice' constraint finds no violations
        res = C.run(self.conn, qs, "fulltext", 10)
        self.assertEqual(res["filter"], "t.usesChoice = false")
        self.assertEqual(res["totals"]["violations_only"], 0)

    def test_constraint_questions_file(self):
        from axiomtrace import constraint as C
        qs = C.read_questions()
        self.assertEqual([q["id"] for q in qs], [f"c{i:02d}" for i in range(1, 11)])
        self.assertTrue(all("without" in q["question"] or "choice" in q["question"] for q in qs))

    def test_store_is_read_only(self):
        with self.assertRaises(Exception):
            self.conn.execute("CREATE (:Evil)").fetchall()

    def test_store_pool_concurrent_calls(self):
        """Regression: parallel MCP tool calls once broke the wrapper because the
        thread-affine Relate connection was used from several worker threads."""
        import asyncio
        import threading
        from axiomtrace import mcp_server as M
        owners = {}

        def opener():
            c = relate.connect(str(self.path), read_only=True, preview=S.PREVIEW)
            owners[id(c)] = threading.get_ident()
            return c

        def checked(fn):
            def run(conn, *args):
                assert owners[id(conn)] == threading.get_ident(), "connection used off its thread"
                return fn(conn, *args)
            return run

        calls = [(M.tool_footprint, ("idd",)), (M.tool_why, ("idd", "ax-1", 1)),
                 (M.tool_compare, ("id", "mbthm")), (M.tool_alternatives, ("id", "ax-mp", 5)),
                 (M.tool_search, ("Identity", 5, None, "fulltext")), (M.tool_validation, ())]

        async def go():
            pool = M.StorePool(opener)
            for _ in range(3):
                res = await asyncio.gather(*(pool.call(checked(f), *a) for f, a in calls * 3))
                self.assertEqual(len(res), 18)
            seq = [await pool.call(checked(f), *a) for f, a in calls]
            return res + seq

        out = asyncio.run(go())
        self.assertTrue(all(isinstance(r, dict) and "error" not in r or "setmm_sha" in r
                            for r in out))

    def test_store_pool_timeout_does_not_poison(self):
        import asyncio
        import time
        from axiomtrace import mcp_server as M

        def opener():
            return relate.connect(str(self.path), read_only=True, preview=S.PREVIEW)

        def slow(conn):
            time.sleep(1.0)
            return "late"

        async def go():
            pool = M.StorePool(opener, timeout=0.3)
            with self.assertRaises(M.StoreError) as cm:
                await pool.call(slow)
            self.assertIn("timed out", str(cm.exception))
            # calls right after the timeout (old thread still busy) must succeed
            fp = await asyncio.gather(*(pool.call(M.tool_footprint, "idd") for _ in range(4)))
            boom = None
            try:
                await pool.call(lambda conn: 1 / 0)
            except M.StoreError as e:
                boom = str(e)
            last = await pool.call(M.tool_validation)
            return pool.stats, fp, boom, last

        stats, fp, boom, last = asyncio.run(go())
        self.assertEqual(stats["timeouts"], 1)
        self.assertEqual(stats["replaced"], 1)
        self.assertTrue(all(r["answer"] for r in fp))
        self.assertEqual(boom, "ZeroDivisionError: division by zero")
        self.assertIn("setmm_sha", last)

    def test_store_pool_open_failure_is_fast_and_clear(self):
        import asyncio
        import time
        from axiomtrace import mcp_server as M

        def opener():
            raise RuntimeError(r"cannot open C:\Users\someone\store\x.db")

        async def go():
            pool = M.StorePool(opener, queue_timeout=30)
            t0 = time.perf_counter()
            with self.assertRaises(M.StoreError) as cm:
                await pool.call(M.tool_validation)
            return str(cm.exception), time.perf_counter() - t0

        msg, secs = asyncio.run(go())
        self.assertLess(secs, 5)
        self.assertIn("cannot open the store", msg)
        self.assertNotIn("someone", msg)


if __name__ == "__main__":
    unittest.main()
