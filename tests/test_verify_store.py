"""`axiomtrace verify --store`: the fresh-clone check that compares the stored ax-* set
of every theorem with the committed oracle file (.gz), using only the store.

Fast tests use synthetic data and a temporary store built from tests/fixtures/tiny.mm
with a synthetic oracle file. The full run on the real store (~10 s) is asserted in CI
by scripts/ci_quickstart.sh (`verify --store --json | ci_assert.py verify_store`); here
it runs only with AXIOMTRACE_SLOW=1."""
import contextlib
import gzip
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import relate

from axiomtrace import STORE_PATH, cli, verify
from tests.test_ingraph import build_tiny_store

SLOW = os.environ.get("AXIOMTRACE_SLOW") == "1"


def oracle_text(rows, extra=()):
    """metamath-exe trace_back output for closure rows (+ extra syntax-only blocks)."""
    out = ["MM> set width 9999"]
    for lab in sorted(rows):
        labels = rows[lab]["axioms"] + rows[lab]["definitions"]
        out.append(f'MM> Statement "{lab}" assumes the following axioms ($a statements):')
        out.append("  " + (" ".join(labels) if labels else "(None)"))
    for lab in extra:
        out.append(f'MM> Statement "{lab}" assumes the following axioms ($a statements):')
        out.append("  (None)")
    return "\n".join(out) + "\n"


class TestCompareStore(unittest.TestCase):
    ORACLE = {"a": ["ax-1", "ax-2", "df-x"], "b": [], "syn": []}

    def test_all_match(self):
        r = verify.compare_store({"a": (["ax-2", "ax-1"], 1), "b": ([], 0)}, self.ORACLE)
        self.assertTrue(r["allMatch"])
        self.assertEqual((r["theorems"], r["checked"], r["axMatch"], r["dfCountMatch"]),
                         (2, 2, 2, 2))
        self.assertEqual(r["oracleOnly"], ["syn"])

    def test_ax_mismatch(self):
        r = verify.compare_store({"a": (["ax-1"], 1), "b": (["ax-9"], 0)}, self.ORACLE)
        self.assertFalse(r["allMatch"])
        self.assertEqual(r["axMismatchCount"], 2)
        by = {m["label"]: m for m in r["mismatches"]}
        self.assertEqual(by["a"]["axOnlyOracle"], ["ax-2"])
        self.assertEqual(by["b"]["axOnlyStore"], ["ax-9"])

    def test_df_count_mismatch(self):
        r = verify.compare_store({"a": (["ax-1", "ax-2"], 2), "b": ([], 0)}, self.ORACLE)
        self.assertFalse(r["allMatch"])
        self.assertEqual((r["axMatch"], r["dfCountMismatchCount"]), (2, 1))

    def test_missing_in_oracle(self):
        r = verify.compare_store({"a": (["ax-1", "ax-2"], 1), "zzz": ([], 0)}, self.ORACLE)
        self.assertFalse(r["allMatch"])
        self.assertEqual((r["checked"], r["missingInOracle"]), (1, ["zzz"]))

    def test_empty_store_is_not_a_match(self):
        self.assertFalse(verify.compare_store({}, self.ORACLE)["allMatch"])


class TestTinyStore(unittest.TestCase):
    """End to end through the CLI on a tiny store, with a synthetic .gz oracle."""

    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.path, cls.records, cls.rows = build_tiny_store()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_cli(self, text):
        gz = Path(tempfile.mkdtemp(prefix="axiomtrace-oracle-", dir=self.tmp)) / "oracle.txt.gz"
        with gzip.open(gz, "wt", encoding="utf-8") as f:
            f.write(text)
        out, code = io.StringIO(), 0
        with mock.patch.object(verify, "ORACLE_GZ", gz), \
                mock.patch("axiomtrace.query.open_store",
                           lambda: relate.connect(str(self.path), read_only=True)), \
                contextlib.redirect_stdout(out):
            try:
                cli.main(["verify", "--store", "--json"])
            except SystemExit as e:
                code = e.code
        return code, json.loads(out.getvalue())

    def test_store_reads_every_theorem(self):
        conn = relate.connect(str(self.path), read_only=True)
        try:
            stored = verify.read_store_axioms(conn)
        finally:
            conn.close()
        self.assertEqual(set(stored), set(self.rows))
        for lab, (axioms, def_count) in stored.items():
            self.assertEqual(sorted(axioms), sorted(self.rows[lab]["axioms"]), lab)
            self.assertEqual(def_count, len(self.rows[lab]["definitions"]), lab)

    def test_cli_all_match(self):
        code, r = self.run_cli(oracle_text(self.rows, extra=["wii"]))
        self.assertEqual(code, 0)
        self.assertTrue(r["allMatch"])
        self.assertEqual(r["axMatch"], len(self.rows))
        self.assertEqual(r["oracleOnly"], ["wii"])
        self.assertIn("count only", r["definitions"])

    def test_cli_mismatch_exits_nonzero(self):
        rows = {k: dict(v) for k, v in self.rows.items()}
        lab = next(k for k, v in rows.items() if v["axioms"])
        rows[lab]["axioms"] = rows[lab]["axioms"][1:]          # oracle lacks one axiom
        code, r = self.run_cli(oracle_text(rows))
        self.assertEqual(code, 1)
        self.assertFalse(r["allMatch"])
        self.assertEqual([m["label"] for m in r["mismatches"]], [lab])


@unittest.skipUnless(SLOW and STORE_PATH.exists() and verify.ORACLE_GZ.exists(),
                     "real store check runs in CI (ci_quickstart.sh) or with AXIOMTRACE_SLOW=1")
class TestRealStore(unittest.TestCase):
    def test_every_theorem_matches_the_committed_oracle(self):
        conn = relate.connect(str(STORE_PATH), read_only=True)
        try:
            stored = verify.read_store_axioms(conn)
        finally:
            conn.close()
        r = verify.compare_store(stored, verify.parse_oracle(verify.read_oracle_gz()))
        self.assertTrue(r["allMatch"], {k: r[k] for k in ("mismatches", "dfCountMismatches",
                                                          "missingInOracle")})
        self.assertEqual((r["theorems"], r["axMatch"], r["dfCountMatch"]), (48591, 48591, 48591))


if __name__ == "__main__":
    unittest.main()
