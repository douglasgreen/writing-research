"""Unit tests for the Step 6 sentence/token quality gates.

Run with: python3 -m unittest discover -s tests
The filter module is token-light (no spaCy import), so these tests run
in both the stdlib fallback mode and the spaCy venv mode. Tokens are
plain doubles with .text/.pos_/.lemma_ attributes.
"""
import importlib.util
import unittest
from collections import namedtuple
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILTERS = ROOT / "scripts" / "sentence_filters.py"

spec = importlib.util.spec_from_file_location("sentence_filters", FILTERS)
sf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sf)

Tok = namedtuple("Tok", ["text", "pos_", "lemma_"])


def S(*pairs):
    """Sentence from (text, pos) pairs."""
    return [Tok(text, pos, "") for text, pos in pairs]


def C(text, pos, lemma):
    """Token for clean_lemma tests."""
    return Tok(text, pos, lemma)


class TestAcceptableSentence(unittest.TestCase):
    def assertReason(self, tokens, reason):
        ok, why = sf.acceptable_sentence(tokens)
        self.assertEqual(why, reason)
        self.assertEqual(ok, reason == "ok")

    def test_good_imperative(self):
        self.assertReason(S(("Tighten", "VERB"), ("the", "DET"),
                            ("bolt", "NOUN"), ("firmly", "ADV"),
                            (".", "PUNCT")), "ok")

    def test_good_description(self):
        self.assertReason(S(("Water", "NOUN"), ("flows", "VERB"),
                            ("downhill", "ADV"), ("slowly", "ADV"),
                            (".", "PUNCT")), "ok")

    def test_short_sentence_punctuation_not_junk(self):
        # "Your blade should be sharp." — the final period is 1/6 of
        # tokens; the amended junk rule excludes PUNCT (Step 4 pilot).
        self.assertReason(S(("Your", "DET"), ("blade", "NOUN"),
                            ("should", "AUX"), ("be", "AUX"),
                            ("sharp", "ADJ"), (".", "PUNCT")), "ok")

    def test_fragment_too_short(self):
        self.assertReason(S(("Blend", "VERB"), ("until", "ADP"),
                            ("smooth", "ADJ")), "too_short")

    def test_list_line_no_verb(self):
        self.assertReason(S(("two", "NUM"), ("eggs", "NOUN"),
                            ("flour", "NOUN"), ("sugar", "NOUN"),
                            ("butter", "NOUN")), "no_verb")

    def test_heading_no_verb(self):
        self.assertReason(S(("The", "DET"), ("Addition", "NOUN"),
                            ("and", "CCONJ"), ("Subtraction", "NOUN"),
                            ("Rules", "NOUN")), "no_verb")

    def test_code_line_residue(self):
        self.assertReason(S(("Run", "VERB"), ("`git", "NOUN"),
                            ("status`", "NOUN"), ("now", "ADV")), "residue_markup_or_url")

    def test_url_line_residue(self):
        self.assertReason(S(("Visit", "VERB"), ("https://example.com", "NOUN"),
                            ("for", "ADP"), ("details", "NOUN"),
                            (".", "PUNCT")), "residue_markup_or_url")

    def _distinct(self, n):
        # n distinct alphabetic tokens (no digits, no repeats)
        return [Tok("tok" + chr(97 + (i // 26) % 26) + chr(97 + i % 26), "NOUN", "")
                for i in range(n)]

    def test_too_long(self):
        toks = [Tok("Run", "VERB", "")] + self._distinct(60)
        self.assertReason(toks, "too_long")  # 61 tokens

    def test_sixty_words_ok(self):
        # Step 8 amendment: cap is 60; a 60-token sentence passes.
        toks = [Tok("Run", "VERB", "")] + self._distinct(59)
        self.assertReason(toks, "ok")  # exactly 60 tokens

    def test_fortyfive_words_ok(self):
        toks = [Tok("Run", "VERB", "")] + self._distinct(44)
        self.assertReason(toks, "ok")  # 45 tokens (rejected when cap was 40)

    def test_junk_pos_share_names(self):
        self.assertReason(S(("Alabama", "PROPN"), ("Huntsville", "PROPN"),
                            ("Birmingham", "PROPN"), ("Montgomery", "PROPN"),
                            ("visited", "VERB"), ("quietly", "ADV"),
                            ("today", "ADV"), (".", "PUNCT")), "junk_pos_share")

    def test_digit_share(self):
        # Digit-bearing tokens tagged NOUN (doubles allow this) so the
        # junk rule passes and digit_share is the reason that fires.
        self.assertReason(S(("Model", "NOUN"), ("3600", "NOUN"),
                            ("plus", "NOUN"), ("42", "NOUN"),
                            ("works", "VERB"), ("well", "ADV")), "digit_share")

    def test_caps_share(self):
        self.assertReason(S(("NASA", "NOUN"), ("NOAA", "NOUN"),
                            ("NSF", "NOUN"), ("ESA", "NOUN"),
                            ("fund", "VERB"), ("big", "ADJ"),
                            ("space", "NOUN"), ("projects", "NOUN"),
                            (".", "PUNCT")), "caps_share")

    def test_single_acronym_ok(self):
        self.assertReason(S(("PEX", "NOUN"), ("plumbing", "NOUN"),
                            ("requires", "VERB"), ("fewer", "ADJ"),
                            ("fittings", "NOUN")), "ok")

    def test_pronoun_i_not_caps(self):
        self.assertReason(S(("I", "PRON"), ("tighten", "VERB"),
                            ("it", "PRON"), ("now", "ADV")), "ok")

    def test_token_too_long(self):
        long_word = "supercalifragilisticexpialidocious"  # 34 chars
        self.assertReason(S(("The", "DET"), (long_word, "NOUN"),
                            ("works", "VERB"), ("well", "ADV"),
                            (".", "PUNCT")), "token_too_long")

    def test_repetition_token(self):
        self.assertReason(S(("go", "VERB"), ("go", "VERB"), ("go", "VERB"),
                            ("go", "VERB"), ("now", "ADV"), ("fast", "ADV"),
                            (".", "PUNCT")), "repetition_token")

    def test_repetition_ngram(self):
        pattern = [("alpha", "NOUN"), ("beta", "NOUN"),
                   ("gamma", "NOUN"), ("runs", "VERB")]
        self.assertReason(S(*pattern * 3, (".", "PUNCT")), "repetition_ngram")

    def test_nonascii_share(self):
        self.assertReason(S(("Die", "DET"), ("Katze", "NOUN"),
                            ("läuft", "VERB"), ("schön", "ADJ"),
                            ("schnell", "ADV"), ("über", "ADP"),
                            ("den", "DET"), ("grünen", "ADJ"),
                            ("Zaun", "NOUN"), (".", "PUNCT")), "nonascii_share")

    def test_accented_english_word_ok(self):
        self.assertReason(S(("You", "PRON"), ("can", "AUX"), ("also", "ADV"),
                            ("purée", "VERB"), ("the", "DET"),
                            ("garlic", "NOUN")), "ok")

    def test_space_tokens_ignored(self):
        toks = S(("Tighten", "VERB"), ("the", "DET"), ("bolt", "NOUN"),
                 ("firmly", "ADV"))
        toks.insert(2, Tok(" ", "SPACE", ""))
        self.assertReason(toks, "ok")

    def test_empty_sentence(self):
        self.assertReason([], "too_short")

    def test_reasons_constant_matches_outcomes(self):
        self.assertEqual(sf.REASONS[-1], "ok")
        self.assertIn("junk_pos_share", sf.REASONS)


class TestCleanLemma(unittest.TestCase):
    def test_normal(self):
        self.assertEqual(sf.clean_lemma(C("running", "VERB", "run")), "run")

    def test_lowercases(self):
        self.assertEqual(sf.clean_lemma(C("Run", "VERB", "Run")), "run")

    def test_pronoun_i_kept_lowercase(self):
        self.assertEqual(sf.clean_lemma(C("I", "PRON", "I")), "i")

    def test_possessive_stripped(self):
        self.assertEqual(sf.clean_lemma(C("author", "NOUN", "author's")),
                         "author")

    def test_skip_pos(self):
        for pos in ("PROPN", "NUM", "SYM", "PUNCT", "X", "SPACE"):
            self.assertIsNone(sf.clean_lemma(C("word", pos, "word")), pos)

    def test_digit_surface_skipped(self):
        self.assertIsNone(sf.clean_lemma(C("COVID19", "NOUN", "covid")))

    def test_caps_acronym_skipped(self):
        self.assertIsNone(sf.clean_lemma(C("NASA", "NOUN", "nasa")))

    def test_pron_dash_skipped(self):
        self.assertIsNone(sf.clean_lemma(C("it", "PRON", "-PRON-")))

    def test_empty_lemma_skipped(self):
        self.assertIsNone(sf.clean_lemma(C("word", "NOUN", "")))

    def test_regex_rejects(self):
        self.assertIsNone(sf.clean_lemma(C("abc", "NOUN", "abc1")))
        self.assertIsNone(sf.clean_lemma(C("café", "NOUN", "café")))
        self.assertIsNone(sf.clean_lemma(C("-lead", "NOUN", "-lead")))

    def test_hyphen_and_apostrophe_kept(self):
        self.assertEqual(sf.clean_lemma(C("well-known", "ADJ", "well-known")),
                         "well-known")
        self.assertEqual(sf.clean_lemma(C("o'clock", "NOUN", "o'clock")),
                         "o'clock")


class TestParagraphsOf(unittest.TestCase):
    def test_blank_line_split(self):
        self.assertEqual(sf.paragraphs_of("a b c\n\nd e f"), ["a b c", "d e f"])

    def test_short_lines_kept_together(self):
        self.assertEqual(sf.paragraphs_of("line one\nline two"),
                         ["line one\nline two"])

    def test_long_block_split_on_lines(self):
        text = ("x" * 4500) + "\nsecond line"
        out = sf.paragraphs_of(text)
        self.assertEqual(len(out), 2)
        self.assertEqual(len(out[0]), 4500)
        self.assertEqual(out[1], "second line")

    def test_empty(self):
        self.assertEqual(sf.paragraphs_of("  \n\n  "), [])

    def test_doc_min_words_constant(self):
        self.assertEqual(sf.DOC_MIN_WORDS, 50)


if __name__ == "__main__":
    unittest.main()
