"""Unit tests for the Step 9 ranking/POS/gate helpers.

Run with: python3 -m unittest discover -s tests
rank_lemmas.py is stdlib-only, so these run in both modes.
"""
import importlib.util
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RANK = ROOT / "scripts" / "rank_lemmas.py"

spec = importlib.util.spec_from_file_location("rank_lemmas", RANK)
rl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rl)


class TestArtifactExclusions(unittest.TestCase):
    def test_one_letter(self):
        self.assertEqual(rl.artifact_excluded("x"), "one_letter")
        self.assertIsNone(rl.artifact_excluded("a"))
        self.assertIsNone(rl.artifact_excluded("i"))

    def test_apostrophe_and_hyphen(self):
        self.assertEqual(rl.artifact_excluded("don't"), "apostrophe")
        self.assertIsNone(rl.artifact_excluded("o'clock"))
        self.assertEqual(rl.artifact_excluded("low-"), "hyphen")
        self.assertIsNone(rl.artifact_excluded("run"))


class TestClosedClassList(unittest.TestCase):
    def test_about_120_unique_forms(self):
        self.assertGreaterEqual(len(rl.CLOSED_CLASS), 120)
        self.assertEqual(len(rl.CLOSED_CLASS), len(set(rl.CLOSED_CLASS)))

    def test_key_forms_present(self):
        for form in ("the", "him", "better", "your", "their", "ought",
                     "whether", "whom"):
            self.assertIn(form, rl.CLOSED_CLASS)


class TestAssignPos(unittest.TestCase):
    def test_aux_folds_into_verb(self):
        pos, dom_only = rl.assign_pos(Counter({"AUX": 2400, "VERB": 10}))
        self.assertEqual(pos, "VERB")
        self.assertFalse(dom_only)

    def test_count_and_share_thresholds(self):
        # VERB: count 60 but share 5.7% -> excluded; NOUN dominant kept.
        pos, _ = rl.assign_pos(Counter({"NOUN": 1000, "VERB": 60}))
        self.assertEqual(pos, "NOUN")
        # VERB: share 28% but count 40 -> excluded.
        pos, _ = rl.assign_pos(Counter({"NOUN": 100, "VERB": 40}))
        self.assertEqual(pos, "NOUN")

    def test_dominant_fallback(self):
        # No POS reaches count 50; dominant still included and flagged.
        pos, dom_only = rl.assign_pos(
            Counter({"NOUN": 30, "VERB": 25, "ADJ": 20}))
        self.assertEqual(pos, "NOUN")
        self.assertTrue(dom_only)

    def test_cap_four_by_count(self):
        pos, _ = rl.assign_pos(Counter(
            {"NOUN": 100, "VERB": 90, "ADJ": 80, "ADV": 70,
             "PRON": 60}))
        parts = pos.split("|")
        self.assertEqual(len(parts), 4)
        self.assertNotIn("PRON", parts)  # lowest count dropped

    def test_output_sorted_no_any(self):
        pos, _ = rl.assign_pos(Counter({"VERB": 500, "NOUN": 200}))
        self.assertEqual(pos, "NOUN|VERB")


class TestGriesDp(unittest.TestCase):
    def merged(self, lemma_freq, stratum_freq):
        return {"lemma_freq": Counter(lemma_freq),
                "stratum_freq": {k: Counter(v)
                                 for k, v in stratum_freq.items()}}

    def test_perfectly_proportional_is_zero(self):
        m = self.merged({"run": 1600},
                        {"run": {s: 100 for s in rl.STRATA}})
        expected = [1 / 16] * 16
        self.assertAlmostEqual(rl.gries_dp(m, "run", expected), 0.0)

    def test_single_stratum_concentration(self):
        m = self.merged({"run": 1600}, {"run": {rl.STRATA[0]: 1600}})
        expected = [1 / 16] * 16
        # 0.5 * (|1 - 1/16| + 15 * 1/16) = 0.9375
        self.assertAlmostEqual(rl.gries_dp(m, "run", expected), 0.9375)


if __name__ == "__main__":
    unittest.main()
