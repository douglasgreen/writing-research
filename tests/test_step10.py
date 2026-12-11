"""Unit tests for Step 10 helpers (tag_counts halves + validate).

Run with: python3 -m unittest discover -s tests
Both modules are import-light at module level (spaCy loads lazily in
functions), so these run in both modes.
"""
import importlib.util
import unittest
from collections import namedtuple
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tc = load("tag_counts", "scripts/tag_counts.py")
vs = load("validate_step10", "scripts/validate_step10.py")

Tok = namedtuple("Tok", ["text", "pos_", "lemma_"])


class TestHalfOfDoc(unittest.TestCase):
    def test_deterministic_and_binary(self):
        for doc_id in ("fineweb:abc", "se_diy:123", "wikibooks:x"):
            h1 = tc.half_of_doc(doc_id)
            self.assertEqual(h1, tc.half_of_doc(doc_id))
            self.assertIn(h1, "AB")

    def test_seed_changes_assignment_for_some(self):
        ids = [f"doc:{i}" for i in range(50)]
        self.assertTrue(any(
            tc.half_of_doc(d, 20261210) != tc.half_of_doc(d, 1)
            for d in ids))

    def test_balanced(self):
        counts = {"A": 0, "B": 0}
        for i in range(2000):
            counts[tc.half_of_doc(f"doc:{i}")] += 1
        self.assertTrue(900 < counts["A"] < 1100, counts)


class TestEligible(unittest.TestCase):
    def test_checker_skips(self):
        self.assertFalse(vs.eligible("PROPN", "London"))
        self.assertFalse(vs.eligible("NUM", "three"))
        self.assertFalse(vs.eligible("PUNCT", "."))
        self.assertFalse(vs.eligible("SYM", "$"))
        self.assertFalse(vs.eligible("NOUN", "abc123"))
        self.assertFalse(vs.eligible("NOUN", "'s"))
        self.assertFalse(vs.eligible("PART", "n't"))
        self.assertTrue(vs.eligible("NOUN", "plant"))
        self.assertTrue(vs.eligible("VERB", "Water"))


class TestCheckerLemma(unittest.TestCase):
    def test_lowercase_and_possessive_strip(self):
        self.assertEqual(vs.checker_lemma(Tok("The", "DET", "the")), "the")
        self.assertEqual(
            vs.checker_lemma(Tok("plant's", "NOUN", "plant's")), "plant")
        self.assertEqual(vs.checker_lemma(Tok("I", "PRON", "I")), "i")


if __name__ == "__main__":
    unittest.main()
