"""Tests for the plain-writing checker.

Run with: python3 -m unittest discover -s tests
Most tests run in stdlib fallback mode; spaCy-mode tests skip when
spaCy or the en_core_web_sm model is unavailable.
"""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECK = ROOT / "scripts" / "check.py"

spec = importlib.util.spec_from_file_location("writing_check", CHECK)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def run_checker(text, extra_args=(), cwd=None, config_text=None):
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        target = tmp_path / "draft.md"
        target.write_text(text, encoding="utf-8")
        args = [sys.executable, str(CHECK), "--no-spacy",
                "--format", "json", *extra_args, str(target)]
        env_cwd = cwd or tmp_path
        if config_text is not None:
            (tmp_path / "writing-skill.toml").write_text(
                config_text, encoding="utf-8")
        proc = subprocess.run(args, capture_output=True, text=True,
                              cwd=str(env_cwd))
        return proc.returncode, json.loads(proc.stdout)


def tok(text="word", lemma="word", pos="X", tag="", dep="", subj=False):
    return {"text": text, "lemma": lemma, "pos": pos, "tag": tag,
            "dep": dep, "is_subject_of_root": subj}


class TestSyllables(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(check.count_syllables("cat"), 1)
        self.assertEqual(check.count_syllables("table"), 2)
        self.assertEqual(check.count_syllables("used"), 1)
        self.assertEqual(check.count_syllables("wanted"), 2)
        self.assertEqual(check.count_syllables("banana"), 3)
        self.assertGreaterEqual(check.count_syllables("organization"), 3)


class TestSentenceSplitting(unittest.TestCase):
    def test_abbreviations_and_decimals(self):
        text = "Dr. Smith paid 3.5 dollars. Then he left."
        sentences = check.split_sentences(text)
        self.assertEqual(len(sentences), 2)
        self.assertIn("3.5 dollars", sentences[0])


class TestFallbackLemmas(unittest.TestCase):
    def test_irregular_and_suffixes(self):
        self.assertIn("run", check.fallback_lemmas("ran"))
        self.assertIn("child", check.fallback_lemmas("children"))
        self.assertIn("make", check.fallback_lemmas("making"))


class TestProcedural(unittest.TestCase):
    def sentence(self, text, tokens):
        return {"text": text, "tokens": tokens}

    def test_imperative_is_procedural(self):
        s = self.sentence("Open the file.", [
            tok("Open", "open", "VERB", "VB", "ROOT"),
            tok("file", "file", "NOUN", "NN", "dobj")])
        self.assertTrue(check.is_procedural(s))

    def test_question_is_not_procedural(self):
        s = self.sentence("Open the file?", [
            tok("Open", "open", "VERB", "VB", "ROOT")])
        self.assertFalse(check.is_procedural(s))

    def test_subject_blocks_procedural(self):
        s = self.sentence("You open the file.", [
            tok("You", "you", "PRON", "PRP", "nsubj", subj=True),
            tok("open", "open", "VERB", "VBP", "ROOT")])
        self.assertFalse(check.is_procedural(s))

    def test_past_tense_is_not_procedural(self):
        s = self.sentence("Opened the file.", [
            tok("Opened", "open", "VERB", "VBD", "ROOT")])
        self.assertFalse(check.is_procedural(s))


class TestFallbackIntegration(unittest.TestCase):
    def test_clean_text_passes(self):
        code, result = run_checker(
            "Open the file. Save your work. You can close the window now.")
        self.assertEqual(code, 0, result)
        self.assertEqual(result["summary"]["mode"], "fallback")
        self.assertGreater(result["summary"]["words"], 0)

    def test_over_length_sentence_is_error(self):
        long_sentence = ("The quick brown fox jumps over the lazy dog "
                         "near the river bank on a warm summer afternoon "
                         "without any hurry at all today.")
        code, result = run_checker(long_sentence)
        rules = [i["rule"] for i in result["issues"]]
        self.assertEqual(code, 1)
        self.assertIn("sentence_length", rules)

    def test_out_of_vocab_is_error(self):
        code, result = run_checker("The zebraxylophone sings loudly.")
        self.assertEqual(code, 1)
        self.assertIn("out_of_vocab", [i["rule"] for i in result["issues"]])

    def test_allow_flag_suppresses_oov(self):
        code, result = run_checker(
            "The zebraxylophone sings loudly.",
            extra_args=("--allow", "zebraxylophone"))
        oov = [i for i in result["issues"] if i["rule"] == "out_of_vocab"]
        self.assertEqual(oov, [])

    def test_jargon_suggestion(self):
        code, result = run_checker("Please utilize the form.")
        jargon = [i for i in result["issues"] if i["rule"] == "jargon"]
        self.assertTrue(jargon)
        self.assertIn("use", jargon[0]["suggestion"])

    def test_unexplained_acronym_warns(self):
        code, result = run_checker("The API returns data.")
        rules = [i["rule"] for i in result["issues"]]
        self.assertIn("acronym_expansion", rules)

    def test_explained_acronym_passes(self):
        code, result = run_checker(
            "The Application Programming Interface (API) returns data.")
        rules = [i["rule"] for i in result["issues"]]
        self.assertNotIn("acronym_expansion", rules)

    def test_code_block_is_exempt(self):
        code, result = run_checker(
            "Open the file.\n\n```\nthe zebraxylophone utilize() API\n```\n")
        rules = [i["rule"] for i in result["issues"]]
        self.assertNotIn("out_of_vocab", rules)
        self.assertNotIn("jargon", rules)

    def test_profile_none_disables_vocab(self):
        code, result = run_checker(
            "The zebraxylophone sings loudly.",
            extra_args=("--profile", "none"))
        self.assertNotIn("out_of_vocab",
                         [i["rule"] for i in result["issues"]])

    def test_config_severity_off(self):
        code, result = run_checker(
            "The zebraxylophone sings loudly.",
            config_text='[rules]\nout_of_vocab = "off"\n')
        self.assertNotIn("out_of_vocab",
                         [i["rule"] for i in result["issues"]])

    def test_readability_reported(self):
        code, result = run_checker("The cat sat. The dog ran fast.")
        self.assertIsNotNone(result["summary"]["flesch_kincaid_grade"])


class TestVocabData(unittest.TestCase):
    def test_profiles_load(self):
        union, _ = check.load_vocab("union")
        voa, _ = check.load_vocab("voa")
        basic, _ = check.load_vocab("basic")
        self.assertGreater(len(union), 3000)
        self.assertGreater(len(voa), 1000)
        self.assertGreater(len(basic), 800)
        self.assertLess(len(basic), len(union))

    def test_voa_pos_restriction_data(self):
        voa, _ = check.load_vocab("voa")
        self.assertEqual(voa.get("accident"), "NOUN")
        self.assertEqual(voa.get("run"), "VERB")


def _spacy_available():
    try:
        import spacy
        spacy.load("en_core_web_sm")
        return True
    except Exception:
        return False


@unittest.skipUnless(
    _spacy_available(), "spaCy en_core_web_sm not available")
class TestSpacyMode(unittest.TestCase):
    def run_spacy(self, text, extra_args=()):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "draft.md"
            target.write_text(text, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(CHECK), "--format", "json",
                 *extra_args, str(target)],
                capture_output=True, text=True, cwd=tmp)
            return proc.returncode, json.loads(proc.stdout)

    def test_possessive_clitic_is_not_oov(self):
        code, result = self.run_spacy("The file's name is saved in the folder.")
        oov = [i["word"] for i in result["issues"]
               if i["rule"] == "out_of_vocab"]
        self.assertNotIn("'s", oov, result)

    def test_function_words_do_not_trigger_pos_errors(self):
        # "the" is DET for spaCy but PRON in VOA; "should"/"be" are AUX.
        code, result = self.run_spacy(
            "Open the file. Save your work. "
            "You should save the file before you close the window.")
        self.assertEqual(code, 0, result)

    def test_sentence_initial_allowlist_surface_form(self):
        # spaCy lemmatises sentence-initial "Kubernetes" to "kubernete";
        # the surface-form lookup must still find the allowlist entry.
        code, result = self.run_spacy(
            "Kubernetes is fast.", extra_args=("--allow", "kubernetes"))
        self.assertNotIn("out_of_vocab",
                         [i["rule"] for i in result["issues"]])

    def test_descriptive_band_warns_only(self):
        text = ("The committee reviewed the annual report and discussed "
                "the budget for the coming year with regional managers "
                "from all the regions today.")
        code, result = self.run_spacy(text)
        length_issues = [i for i in result["issues"]
                         if i["rule"] == "sentence_length"]
        self.assertTrue(length_issues, result)
        self.assertTrue(all(i["severity"] == "warn" for i in length_issues),
                        result)

    def test_passive_warns(self):
        code, result = self.run_spacy("The file was opened by the user.")
        self.assertIn("passive_voice",
                      [i["rule"] for i in result["issues"]])

    def test_pos_restriction(self):
        # "accident" is a NOUN-only entry in VOA profile.
        code, result = self.run_spacy("Please accident the car now.",
                                      )
        rules = [i["rule"] for i in result["issues"]]
        self.assertTrue("pos_restriction" in rules or
                        "out_of_vocab" in rules, result)

    def test_procedural_band_is_error(self):
        # 22 words, imperative root, no subject -> error in 21..25 band.
        text = ("Open the settings file on your computer and change "
                "the home page address to the internal documentation "
                "server page today please now.")
        code, result = self.run_spacy(text)
        mine = [i for i in result["issues"] if i["rule"] == "sentence_length"
                and i["severity"] == "error"]
        self.assertTrue(mine, result)


if __name__ == "__main__":
    unittest.main()
