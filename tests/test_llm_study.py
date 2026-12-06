"""Fast tests for the LLM usefulness study (eval/llm-study): generator and scorer."""
import importlib.util
import json
import unittest
from collections import Counter
from pathlib import Path

STUDY = Path(__file__).resolve().parent.parent / "eval" / "llm-study"


def _load(name):
    spec = importlib.util.spec_from_file_location(f"llmstudy_{name}", STUDY / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gen = _load("gen_questions")
score = _load("score")


class GeneratorTest(unittest.TestCase):
    def test_type_assignment_balanced(self):
        types = Counter(gen.type_for(s, i) for s in range(4) for i in range(5))
        self.assertEqual(types, Counter({1: 5, 2: 5, 3: 5, 4: 5}))
        for s in range(4):                       # every stratum gets every type
            self.assertEqual({gen.type_for(s, i) for i in range(5)}, {1, 2, 3, 4})

    def test_prompt_is_label_only(self):
        p = gen.prompt_for(3, "zorn", "ax-ac2")
        self.assertIn("zorn", p)
        self.assertIn("ax-ac2", p)
        self.assertTrue(p.rstrip().endswith("ANSWER: <a single set.mm label>"))
        self.assertNotIn("Zorn's", p)            # no description of the theorem

    def test_extract_labels(self):
        text = ("$( a comment with fake $p $) $c wff $. wph $f wff ph $.\n"
                "ax-1 $a |- ph $. th1 $p |- ph $= ( ) A $.\n th1.1 $e |- ph $.")
        self.assertEqual(gen.extract_labels(text), {"wph", "ax-1", "th1", "th1.1"})

    def test_committed_questions_consistent(self):
        qs = [json.loads(x) for x in (STUDY / "questions.jsonl").read_text(encoding="utf-8").splitlines() if x]
        key = json.loads((STUDY / "answer_key.json").read_text(encoding="utf-8"))["questions"]
        self.assertEqual(len(qs), 20)
        self.assertEqual(Counter(q["type"] for q in qs), Counter({1: 5, 2: 5, 3: 5, 4: 5}))
        self.assertEqual(Counter(q["stratum"] for q in qs), Counter({s: 5 for s in gen.STRATA}))
        self.assertEqual(len({q["label"] for q in qs}), 20)
        for q in qs:
            k = key[q["id"]]
            self.assertEqual(q["prompt"], gen.prompt_for(q["type"], q["label"], q["axiom"]))
            if q["type"] == 3:
                self.assertTrue(k["valid"])
                self.assertNotIn(q["label"], k["valid"])
            if q["type"] == 1:
                self.assertIn(k["expected"], ("yes", "no"))

    def test_extract_constants(self):
        text = "$( $c fake $. $) $c ( ) wff Base $.\n $c Ring $. wph $f wff ph $."
        self.assertEqual(gen.extract_constants(text), {"(", ")", "wff", "Base", "Ring"})


class ScorerTest(unittest.TestCase):
    def test_wilson(self):
        lo, hi = score.wilson(10, 10)
        self.assertAlmostEqual(lo, 0.7225, places=3)
        self.assertAlmostEqual(hi, 1.0)
        lo, hi = score.wilson(5, 10)
        self.assertAlmostEqual(lo, 0.2366, places=3)
        self.assertAlmostEqual(hi, 0.7634, places=3)
        self.assertEqual(score.wilson(0, 0), (0.0, 0.0))

    def test_extract_and_parse(self):
        text = "reasoning\nANSWER: no\nmore\n**ANSWER:** `Yes`."
        self.assertEqual(score.extract_answer(text), "Yes")
        self.assertEqual(score.parse_value(1, "Yes"), "yes")
        self.assertEqual(score.parse_value(2, "about 1,234 axioms"), 1234)
        self.assertEqual(score.parse_value(3, "`~omex` (proved from ax-inf2)"), "omex")
        self.assertIsNone(score.extract_answer("no final line"))

    def test_mentioned_labels(self):
        text = "uses `ax-mp`, `x`, `42`, `axiom_footprint`, `foo bar` and `zornn`"
        self.assertEqual(score.mentioned_labels(text), ["ax-mp", "zornn"])

    def test_score_run(self):
        labels = {"zorn", "omex", "ax-mp", "ax-inf2"}
        run = {"status": "ok", "is_error": False,
               "text": "Chain via `omex` and `fakelemma`.\nANSWER: omex"}
        q, k = {"type": 3}, {"valid": ["omex"]}
        r = score.score_run(q, k, run, labels)
        self.assertTrue(r["correct"])
        self.assertEqual(r["nonexistent_labels"], ["fakelemma"])
        failed = score.score_run({"type": 2}, {"expected": 3},
                                 {"status": "timeout", "is_error": True, "text": "ANSWER: 3"}, labels)
        self.assertTrue(failed["failed"])
        self.assertFalse(failed["correct"])


    def test_adjusted_rule(self):
        run = {"status": "ok", "is_error": False, "tool_result_keys": ["choice_axioms"],
               "text": "`set.mm` `metamath-exe` `e8e63547` `Base` `choice_axioms` `hashmul`\nANSWER: 3"}
        r = score.score_run({"type": 2}, {"expected": 3}, run, {"ax-mp"}, {"Base"})
        self.assertEqual(r["nonexistent_labels"],
                         sorted(["set.mm", "metamath-exe", "e8e63547", "Base", "choice_axioms", "hashmul"]))
        self.assertEqual(r["nonexistent_labels_adj"], ["hashmul"])
        self.assertTrue(r["correct"])


if __name__ == "__main__":
    unittest.main()
