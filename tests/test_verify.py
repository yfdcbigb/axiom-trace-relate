"""Unit tests for the oracle parser and set comparison (FR-20/22/23)."""
import unittest
from pathlib import Path

from axiomtrace.verify import compare, parse_oracle, sample_random, split_sets, summarize

FIXTURE = Path(__file__).parent / "fixtures" / "trace_back_sample.txt"
AX_2P2E4 = ["ax-mp", "ax-1", "ax-2", "ax-3", "ax-gen", "ax-4", "ax-5", "ax-6", "ax-7", "ax-8",
            "ax-9", "ax-ext", "ax-1cn", "ax-addcl", "ax-addass"]


class TestOracle(unittest.TestCase):
    def setUp(self):
        self.oracle = parse_oracle(FIXTURE.read_text(encoding="utf-8"))

    def test_blocks(self):
        self.assertEqual(sorted(self.oracle), ["2p2e4", "idi"])
        self.assertEqual(self.oracle["idi"], [])

    def test_2p2e4_smoke(self):
        ax, df = split_sets(self.oracle["2p2e4"])
        self.assertEqual(ax, set(AX_2P2E4))
        self.assertEqual(len(ax), 15)
        self.assertEqual(len(df), 29)

    def test_compare(self):
        ax, df = split_sets(self.oracle["2p2e4"])
        closure = {
            "2p2e4": {"axioms": sorted(ax), "definitions": sorted(df)},
            "idi": {"axioms": ["ax-1"], "definitions": []},   # deliberate mismatch
            "zzz": {"axioms": [], "definitions": []},          # not in the oracle
        }
        rows = compare(["2p2e4", "idi", "zzz"], closure, self.oracle)
        by = {r["label"]: r for r in rows}
        self.assertEqual(by["2p2e4"]["status"], "ok")
        self.assertEqual(by["idi"]["axOnlyOurs"], ["ax-1"])
        self.assertEqual(by["zzz"]["status"], "missing-in-oracle")
        s = summarize(rows)
        self.assertEqual((s["checked"], s["axMatch"], s["dfMatch"], s["bothMatch"]), (2, 1, 2, 1))

    def test_wrapped_lines_and_other_commands(self):
        text = ('MM> set width 9999\nMM> Statement "a" assumes the following axioms ($a statements):\n'
                "  ax-1 ax-2\n  df-x\nMM> show foo\nnoise ax-9\n")
        self.assertEqual(parse_oracle(text), {"a": ["ax-1", "ax-2", "df-x"]})


class TestSampling(unittest.TestCase):
    def test_deterministic(self):
        thms = [{"label": f"t{i}", "seq": i} for i in range(1000)]
        a, b = sample_random(thms, 200), sample_random(list(reversed(thms)), 200)
        self.assertEqual(a, b)
        self.assertEqual(len(set(a)), 200)


if __name__ == "__main__":
    unittest.main()
