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


def _lemma_pos_rows(path):
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line:
            lemma, _, pos = line.partition("\t")
            rows.append((lemma, pos))
    return rows


class TestVocabData(unittest.TestCase):
    def test_profiles_load_exact_tier_sizes(self):
        core, _ = check.load_vocab("core")
        general, _ = check.load_vocab("general")
        self.assertEqual(len(core), 3000)
        self.assertEqual(len(general), 5000)
        # general is tier 1 + tier 2: the core tier is a strict subset.
        self.assertTrue(set(core) <= set(general))
        self.assertEqual(len(set(general) - set(core)), 2000)
        # Corpus POS facts the spaCy-mode tests rely on.
        self.assertEqual(general.get("door"), "NOUN")
        self.assertEqual(general.get("run"), "NOUN|VERB")
        # Step 10-contingency widening for imperative use (Step 13).
        self.assertEqual(general.get("water"), "NOUN|VERB")

    def test_vocab_file_invariants(self):
        lines = (ROOT / "data" / "vocab.tsv").read_text(
            encoding="utf-8").splitlines()
        self.assertEqual(lines[0], "lemma\tpos\tin_tier1\tin_tier2")
        rows = [line.split("\t") for line in lines[1:]]
        self.assertEqual(len(rows), 5000)
        lemmas = [lemma for lemma, *_rest in rows]
        self.assertEqual(lemmas, sorted(lemmas))
        self.assertEqual(len(set(lemmas)), len(lemmas))
        for lemma, pos, in_tier1, in_tier2 in rows:
            self.assertEqual(lemma, lemma.lower())
            self.assertTrue(pos)
            self.assertNotIn("ANY", pos.split("|"))
            self.assertIn(in_tier1, ("0", "1"))
            self.assertIn(in_tier2, ("0", "1"))
        self.assertEqual(sum(r[2] == "1" for r in rows), 3000)
        self.assertEqual(
            sum(r[3] == "1" and r[2] == "0" for r in rows), 2000)
        self.assertFalse(any(r[2] == "1" and r[3] == "1" for r in rows))
        self.assertFalse(any(r[2] == "0" and r[3] == "0" for r in rows))

    def test_tier3_reference_tail_invariants(self):
        tier3_path = ROOT / "data" / "sources" / "tier3.tsv"
        self.assertTrue(tier3_path.is_file())
        tier3 = _lemma_pos_rows(tier3_path)
        tier3_lemmas = [lemma for lemma, _pos in tier3]
        self.assertEqual(tier3_lemmas, sorted(tier3_lemmas))
        self.assertEqual(len(set(tier3_lemmas)), len(tier3_lemmas))
        for lemma, pos in tier3:
            self.assertEqual(lemma, lemma.lower())
            self.assertNotIn("ANY", pos.split("|"))
        tier1 = {lemma for lemma, _pos in _lemma_pos_rows(
            ROOT / "data" / "sources" / "tier1.tsv")}
        tier2 = {lemma for lemma, _pos in _lemma_pos_rows(
            ROOT / "data" / "sources" / "tier2.tsv")}
        self.assertFalse(set(tier3_lemmas) & tier1)
        self.assertFalse(set(tier3_lemmas) & tier2)
        self.assertFalse(tier1 & tier2)
        # tier3 present in data/sources must not leak into the merge.
        general, _ = check.load_vocab("general")
        self.assertEqual(len(general), 5000)
        self.assertFalse(set(tier3_lemmas) & set(general))

    def test_old_profile_name_rejected(self):
        code, result = run_checker(
            "Open the file.", config_text='profile = "union"\n')
        self.assertEqual(code, 2, result)
        self.assertIn("general", result.get("config_error", ""))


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
        # Function tags are exempt from POS restriction; "should" is
        # AUX for spaCy and counts as a verb.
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
        # "door" is a NOUN-only corpus-tagged entry (tier 1).
        code, result = self.run_spacy("Please door the car now.")
        rules = [i["rule"] for i in result["issues"]]
        self.assertIn("pos_restriction", rules, result)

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
