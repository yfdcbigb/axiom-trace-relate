"""Unit tests for the Metamath parser and closure, on a tiny hand-written .mm file."""
import unittest
from pathlib import Path

from axiomtrace.closure import compute
from axiomtrace.parse import ParseError, Parser, decode_compressed, header_of, parse_text

FIXTURES = Path(__file__).parent / "fixtures"


def parse_fixture():
    return parse_text((FIXTURES / "tiny.mm").read_text(encoding="utf-8"))


class TestTiny(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = parse_fixture()
        cls.rec = {r["label"]: r for r in cls.p.records}

    def test_no_errors(self):
        self.assertEqual(self.p.errors, [])
        self.assertEqual(self.p.stats["decodeErrors"], 0)
        self.assertEqual(self.p.stats["unresolvedRefs"], 0)

    def test_classification(self):
        cls = {k: v["cls"] for k, v in self.rec.items()}
        self.assertEqual(cls["wi"], "Syntax")
        self.assertEqual(cls["ax-1"], "Axiom")
        self.assertEqual(cls["ax-mp"], "Axiom")
        self.assertEqual(cls["df-test"], "Definition")
        self.assertEqual(cls["foo-ax"], "OtherAxiom")
        self.assertEqual(cls["wii"], "SyntaxTheorem")
        self.assertEqual(cls["id"], "Theorem")

    def test_normal_proof_refs(self):
        # a1i cites wi (syntax), ax-1 and ax-mp; uses keeps only |- assertions
        self.assertEqual(self.rec["a1i"]["uses"], ["ax-1", "ax-mp"])
        self.assertEqual(self.rec["a1i"]["syntaxRefs"], 1)
        self.assertEqual(self.rec["wii"]["uses"], [])

    def test_compressed_proof_with_z(self):
        self.assertEqual(self.rec["id"]["uses"], ["ax-1", "ax-2", "ax-mp"])
        self.assertEqual(self.p.stats["zMarkers"], 2)

    def test_compressed_proof_with_e_hyp(self):
        self.assertEqual(self.rec["a1ic"]["uses"], ["ax-1", "ax-mp"])
        self.assertEqual(self.rec["a1ic"]["nHyps"], 3)     # wph, wps, a1i.1

    def test_mandatory_hyps(self):
        self.assertEqual(self.p.arity["ax-mp"], 4)          # wph wps min maj
        self.assertEqual(self.p.arity["ax-2"], 3)
        self.assertEqual(self.p.arity["id"], 1)

    def test_descriptions(self):
        self.assertEqual(self.rec["ax-1"]["comment"], "Axiom Simp.")
        self.assertTrue(self.rec["id"]["comment"].startswith("Identity"))
        # the comment before `${` does not belong to a1i (it is not adjacent)
        self.assertEqual(self.rec["a1i"]["comment"], "")

    def test_sections_and_mathbox(self):
        secs = self.p.sections.sections
        self.assertEqual(secs[self.rec["ax-1"]["section"]]["path"],
                         "CLASSICAL LOGIC > Implication > Axioms")
        self.assertEqual(secs[self.rec["idd"]["section"]]["path"],
                         "CLASSICAL LOGIC > Implication > Axioms > Derived")
        self.assertFalse(self.rec["idd"]["mathbox"])
        self.assertTrue(self.rec["mbthm"]["mathbox"])
        self.assertEqual(self.rec["mbthm"]["mathboxOwner"], "Test User")

    def test_closure(self):
        rows, info = compute(self.p.records)
        self.assertEqual(rows["id"]["axioms"], ["ax-1", "ax-2", "ax-mp"])
        self.assertEqual(rows["idd"]["axioms"], ["ax-1", "ax-2", "ax-mp"])
        self.assertEqual(rows["mbthm"]["definitions"], ["df-test"])
        self.assertEqual(rows["mbthm"]["otherAxioms"], ["foo-ax"])
        self.assertEqual(rows["id"]["depth"], 1)
        self.assertEqual(rows["mbthm"]["depth"], 3)        # mbthm -> idd -> id -> ax
        self.assertNotIn("wii", rows)                      # syntax theorems get no row
        self.assertEqual(info["maxDepth"], 3)


class TestDecoder(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(list(decode_compressed("ATUAUTZVA")), [1, 20, 21, 40, 0, 41])

    def test_bad_letter(self):
        with self.assertRaises(ParseError):
            list(decode_compressed("Aa"))

    def test_unterminated(self):
        with self.assertRaises(ParseError):
            list(decode_compressed("AU"))


class TestErrors(unittest.TestCase):
    HEAD = "$c |- wff ( ) $. $v ph $. wph $f wff ph $. ax-1 $a |- ph $.\n"

    def check(self, body, error_count_key):
        p = Parser()
        p.parse(self.HEAD + body)
        self.assertEqual(p.stats[error_count_key], 1, p.errors)

    def test_unknown_label(self):
        self.check("t $p |- ph $= ( nosuch ) AB $.", "unresolvedRefs")

    def test_unsaved_backreference(self):
        self.check("t $p |- ph $= ( ax-1 ) AC $.", "decodeErrors")

    def test_stack_left_over(self):
        self.check("t $p |- ph $= ( ax-1 ) AAB $.", "decodeErrors")

    def test_out_of_scope_hypothesis(self):
        self.check("${ h $e |- ph $. $} t $p |- ph $= h $.", "unresolvedRefs")

    def test_include_refused(self):
        with self.assertRaises(ParseError):
            Parser().parse(self.HEAD + "$[ other.mm $]")


class TestHeaders(unittest.TestCase):
    def test_header_levels(self):
        text = "\n" + "=-" * 40 + "\n  A title\n" + "=-" * 40 + "\n  intro text\n"
        self.assertEqual(header_of(text), [(3, "A title")])

    def test_not_a_header(self):
        self.assertEqual(header_of("just a comment with ##### inside"), [])


if __name__ == "__main__":
    unittest.main()
