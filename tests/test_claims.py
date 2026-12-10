"""`axiomtrace audit-claims`: the claim extractor (synthetic sentences: subject
resolution, negation, hedging) and the audit against a temporary store built from
tests/fixtures/tiny.mm with claim comments added. The full run on the real store
(~7 s) is asserted in CI by scripts/ci_quickstart.sh (`audit-claims --json |
ci_assert.py audit_claims`)."""
import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import relate

from axiomtrace import claims, cli
from axiomtrace.closure import compute
from axiomtrace.parse import parse_text

FIXTURES = Path(__file__).parent / "fixtures"
LABELS = {"me", "nfabd", "nfsbv", "nfsb", "nfab", "sbal", "dvelimhw", "dvelimh", "inelr",
          "axc11nfromc11", "equcomi1", "hartogs", "fodomfi", "acsmapd", "0nnn", "nnne0",
          "eleq2", "elequ2", "carden", "line"}


def ex(text, label="me"):
    return claims.extract(label, text, LABELS)


def one(text, label="me"):
    out = ex(text, label)
    assert len(out) == 1, out
    return out[0]


class TestPolarity(unittest.TestCase):
    def test_revision_note(self):
        c = one("Avoid ax-13.")
        self.assertEqual((c["subject"], c["polarity"], c["axioms"], c["status"]),
                         ("me", "not-requires", ["ax-13"], "ok"))
        c = one("Remove dependencies on ax-10, ax-11 and ax-12.")
        self.assertEqual(c["axioms"], ["ax-10", "ax-11", "ax-12"])
        self.assertEqual(c["polarity"], "not-requires")

    def test_discouraged_depends(self):
        c = one("Usage of this theorem is discouraged because it depends on ax-13.")
        self.assertEqual((c["subject"], c["polarity"]), ("me", "requires"))

    def test_negated_positive_cues(self):
        for s in ("Note that it does not require ax-5.", "The proof does not depend on AC.",
                  "This theorem doesn't require the Axiom of Choice.", "Proven without ax-mulcom."):
            self.assertEqual(one(s)["polarity"], "not-requires", s)
        self.assertEqual(one("This theorem does not depend on the Axiom of Choice.")["axioms"],
                         [claims.CHOICE])

    def test_but_not_and_nor(self):
        out = ex("Alternate proof of me requiring Replacement ( ax-rep) but not Power Set ( ax-pow).")
        self.assertEqual([(c["axioms"], c["polarity"]) for c in out],
                         [(["ax-rep"], "requires"), (["ax-pow"], "not-requires")])
        out = ex("A weak version of eleq2 not using df-clel nor df-v (but requiring ax-ext) nor ax-12.")
        self.assertEqual([(c["axioms"], c["polarity"], c["status"]) for c in out],
                         [([], "not-requires", "df-only"), (["ax-ext"], "requires", "ok"),
                          (["ax-12"], "not-requires", "ok")])

    def test_post_cue(self):
        c = one("Note that ax-c7 and ax-11 are not used by the rederivation.")
        self.assertEqual((c["axioms"], c["polarity"]), (["ax-c7", "ax-11"], "not-requires"))

    def test_not_claims(self):
        for s in ("Instead, use ax-c11n.", "Use ax-5 instead of ax-c16.",
                  "Avoid direct use of ax-12.",
                  "Usage is discouraged to avoid uninformed ax-13 propagation.",
                  "The $d does not propagate, i.e., it does not impose a requirement on ax-6.",
                  "consistent with ax-mp, ax-gen, ax-1 -- ax-13 (as the one-element universe shows).",
                  "A generalization of ax-12 in which x and y need not be distinct."):
            self.assertEqual(ex(s), [], s)

    def test_hedged(self):
        for s in ("This theorem can be proved without the axiom of choice, see hartogs.",
                  "Curiously, this statement cannot be proved without ax-reg.",
                  "TODO: Recover proof from older set.mm to remove use of ax-5.",
                  "One can prove a version with DV without ax-13, by using ax6ev instead."):
            self.assertTrue(all(c["status"] == "hypothetical" for c in ex(s)), s)
            self.assertTrue(ex(s), s)


class TestSubject(unittest.TestCase):
    def test_version_of_x_is_this_theorem(self):
        c = one("Version of nfabd with a disjoint variable condition, which does not require ax-13.")
        self.assertEqual(c["subject"], "me")
        c = one("Alternate proof of 0nnn, which requires ax-pre-mulgt0 but is not based on nnne0.")
        self.assertEqual((c["subject"], c["polarity"]), ("me", "requires"))
        self.assertEqual(one("inelr without ax-mulcom.")["subject"], "me")

    def test_see_x(self):
        c = one("See nfsbv for a weaker version of nfsb not requiring ax-13.")
        self.assertEqual((c["subject"], c["polarity"]), ("nfsbv", "not-requires"))
        c = one("For a version not dependent on ax-13, see nfab.")
        self.assertEqual(c["subject"], "nfab")

    def test_pronoun_after_see(self):
        out = ex("Usage of this theorem is discouraged because it depends on ax-13, "
                 "see sbal for a weaker version that does not require it.")
        self.assertEqual([(c["subject"], c["polarity"], c["axioms"]) for c in out],
                         [("me", "requires", ["ax-13"]), ("sbal", "not-requires", ["ax-13"])])

    def test_relative_clause(self):
        c = one("Other variants of this theorem are dvelimh (with no distinct variable "
                "restrictions) and dvelimhw (that avoids ax-13).")
        self.assertEqual(c["subject"], "dvelimhw")
        # a closing parenthesis before "that": the clause belongs to the main noun
        c = one("A weaker version of eleq2 (but stronger than ax-9 and elequ2) that uses ax-12.")
        self.assertEqual(c["subject"], "me")

    def test_unlike_x_this_version(self):
        c = one("Unlike axc11nfromc11, this version does not require ax-5 (see comment of equcomi1).")
        self.assertEqual(c["subject"], "me")
        self.assertEqual(one("Unlike carden, the Axiom of Choice is not required.")["subject"], "me")

    def test_ambiguous(self):
        c = one("Note that it was also derived from ax-rep but without ax-sep as acsmapd.")
        self.assertEqual((c["subject"], c["status"]), (None, "ambiguous"))
        c = one("The version without DV is true but requires ax-13.")
        self.assertEqual(c["status"], "ambiguous")
        c = one("The axiom of choice is not needed for finite sets, see fodomfi.")
        self.assertEqual(c["status"], "ambiguous")

    def test_english_word_label_is_not_another_theorem(self):
        self.assertEqual(one("The empty line avoids ax-13.")["subject"], "me")


class TestCheck(unittest.TestCase):
    AX = {"ax-13", "ax-ac2", "ax-cc", "ax-5"}

    def test_verdicts(self):
        c = one("Avoid ax-13 and ax-5.")
        self.assertEqual([v for _, v, _ in claims.check(c, ["ax-5"], self.AX)],
                         ["consistent", "inconsistent"])

    def test_choice_group(self):
        c = one("The proof does not depend on AC.")
        self.assertEqual(claims.check(c, ["ax-5"], self.AX)[0][1], "consistent")
        a, v, fact = claims.check(c, ["ax-cc"], self.AX)[0]
        self.assertEqual((a, v), (claims.CHOICE, "inconsistent"))
        self.assertIn("ax-cc", fact)

    def test_excluded(self):
        c = one("Avoid ax-nosuch.")
        self.assertEqual(claims.check(c, [], self.AX)[0][1], "excluded")
        self.assertEqual(claims.check(c, None, self.AX)[0][1], "excluded")


CLAIM_COMMENTS = {
    "$( Identity, compressed proof with Z backreferences (from set.mm `id`). $)":
        "$( Identity. Usage of this theorem is discouraged because it depends on ~ ax-2 . $)",
    "$( Uses id and the definition. $)":
        "$( Uses id. Avoid ~ ax-2 . This theorem could be proved without ~ ax-1 . $)",
    "$( The same inference with a compressed proof that cites the $e hypothesis. $)":
        "$( The same inference. It does not require ~ ax-2 . See ~ idd for a version which "
        "uses ~ ax-1 . $)",
}


def build_claims_store():
    from axiomtrace import load
    text = (FIXTURES / "tiny.mm").read_text(encoding="utf-8")
    for old, new in CLAIM_COMMENTS.items():
        assert old in text, old
        text = text.replace(old, new)
    p = parse_text(text)
    rows, _ = compute(p.records)
    tmp = Path(tempfile.mkdtemp(prefix="axiomtrace-claims-"))
    path = tmp / "store"
    load.build_store(path, p.records, rows, p.sections.sections, load.build_props({}, {}))
    return tmp, path


class TestAuditTinyStore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.path = build_claims_store()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_audit(self):
        conn = relate.connect(str(self.path), read_only=True)
        try:
            r = claims.audit(conn, live_sample=5)
        finally:
            conn.close()
        c = r["counts"]
        self.assertEqual((c["claims"], c["consistent"], c["inconsistent"], c["hypothetical"]),
                         (5, 3, 1, 1))
        bad = r["inconsistent"]
        self.assertEqual(len(bad), 1)
        x = bad[0]
        self.assertEqual((x["theorem"], x["subject"], x["polarity"], x["axiom"]),
                         ("idd", "idd", "not-requires", "ax-2"))
        self.assertEqual(x["chain"], ["idd", "id", "ax-2"])       # SHORTEST 1 in the graph
        self.assertEqual(x["onEveryPath"], ["id"])
        self.assertEqual(r["liveCheck"]["disagree"], [])
        self.assertEqual(r["liveCheck"]["agree"], r["liveCheck"]["subjects"])

    def test_cli_json(self):
        out = io.StringIO()
        with mock.patch("axiomtrace.query.open_store",
                        lambda: relate.connect(str(self.path), read_only=True)), \
                contextlib.redirect_stdout(out):
            cli.main(["audit-claims", "--json"])
        r = json.loads(out.getvalue())
        self.assertNotIn("claims", r)
        self.assertEqual(r["counts"]["inconsistent"], 1)


if __name__ == "__main__":
    unittest.main()
