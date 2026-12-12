#!/usr/bin/env python3
"""Sentence- and token-level quality gates for the corpus build (plan Step 6).

This module is the final form of the Step 4 pilot prototype
(.build/pilot/sentence_filters.py). The rule logic and thresholds are
frozen from the pilot (including its measured amendments); the only
change is a corrected ``-PRON-`` comparison in ``clean_lemma`` (the
pilot compared after lowercasing, so that check was dead code — the
lemma regex already rejected it, so behavior is unchanged).

API (token-light; no spaCy import, so this runs anywhere):

- ``acceptable_sentence(tokens) -> (bool, reason)``: tokens are any
  objects with ``.text`` and ``.pos_`` (or ``.pos``) attributes —
  spaCy tokens in the build, test doubles in the unit tests. Checks
  run in the order below and the first failing reason wins, so
  rejection-by-reason tables are first-reason attributions:
  too_short, too_long, no_verb, junk_pos_share, digit_share,
  residue_markup_or_url, caps_share, token_too_long,
  repetition_token, repetition_ngram, nonascii_share, ok.
- ``clean_lemma(tok) -> str | None``: Step 6 token-level exclusions;
  returns the cleaned (lowercased) lemma or None to skip the token.
- ``paragraphs_of(text)``: paragraph units for ``nlp.pipe`` (blank-line
  split; blocks over PARAGRAPH_MAX_CHARS split on single newlines).
- ``DOC_MIN_WORDS``: documents under this many words are dropped
  before tagging (reason ``doc_too_short`` in the tagger's stats).

Threshold notes (measured in the Step 4 pilot; see plan.md Step 6):
word counts include punctuation tokens; the junk rule excludes PUNCT
from numerator and denominator (the plan's literal 15%-including-PUNCT
form accepted only 37.4% of pilot tokens); punctuation is 15-20% of a
normal short sentence. Caps and non-ASCII rules need minimum counts
(2 tokens / 3 letters) so single legitimate tokens do not trip them.

Step 8 amendment (2026-12-11): MAX_WORDS is 60, not the plan's 40.
The Step 8 stratum-balance check found the 40-word cap rejecting
genuine 41-60-word expository prose across all families (measured on
120-doc head samples per stratum: fineweb_edu 71.3% -> 82.5%
accepted tokens, wikipedia 44.6% -> 52.8%, wikibooks 61.7% -> 72.3%,
se_cooking 79.9% -> 93.0%), and the Wikimedia family as a whole lost
46.9% of fed sentence tokens (>40% watch item). Readmitted sentences
eyeball as ordinary prose; merged list/math blocks over 60 tokens are
still rejected. Evidence: .build/reports/qa.md (Step 8).
"""

import re
from collections import Counter

MIN_WORDS = 4
MAX_WORDS = 60  # Step 8 amendment (was 40 in the plan); see docstring
MAX_JUNK_POS_SHARE = 0.30       # PROPN/NUM/SYM/X share of non-PUNCT tokens
MAX_DIGIT_SHARE = 0.20          # tokens containing a digit
MAX_CAPS_SHARE = 0.10           # ALL-CAPS share of alphabetic tokens
MIN_CAPS_TOKENS = 2             # one acronym (PEX) is not acronym soup
MAX_TOKEN_REPEAT_SHARE = 0.30   # single most-common token share
MAX_NONASCII_LETTER_SHARE = 0.02
MIN_NONASCII_LETTERS = 3        # one accented English word (purée) is fine
MAX_TOKEN_CHARS = 30

JUNK_POS = {"PROPN", "NUM", "SYM", "X"}
SKIP_POS = JUNK_POS | {"PUNCT", "SPACE"}

RESIDUE_SUBSTRINGS = ("http", "www.", "`", "{", "}", "[[", "==")
_URL_EMAIL_RE = re.compile(
    r"(https?://|www\.\S+|\b[\w.+-]+@[\w-]+\.[\w.]+|<[^>\s][^>]*>)", re.IGNORECASE)
_LEMMA_RE = re.compile(r"^[a-z][a-z'-]*$")

REASONS = ("too_short", "too_long", "no_verb", "junk_pos_share",
           "digit_share", "residue_markup_or_url", "caps_share",
           "token_too_long", "repetition_token", "repetition_ngram",
           "nonascii_share", "ok")


def _text(tok):
    return getattr(tok, "text", None) or getattr(tok, "text_", "") or ""


def _pos(tok):
    return getattr(tok, "pos_", None) or getattr(tok, "pos", "") or ""


def _is_caps_token(text):
    """ALL-CAPS acronym style: >=2 alphabetic chars, all uppercase.

    A lone 'I' or 'A' is a normal word, not acronym soup, so single
    letters never count (matches the token-level >=2 rule in Step 6).
    """
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 2 and all(c.isupper() for c in letters)


def acceptable_sentence(tokens):
    """Return (True, 'ok') or (False, reason) for one segmented sentence."""
    toks = [t for t in tokens if _pos(t) != "SPACE" and _text(t).strip()]
    n = len(toks)
    if n < MIN_WORDS:
        return False, "too_short"
    if n > MAX_WORDS:
        return False, "too_long"

    if not any(_pos(t) in ("VERB", "AUX") for t in toks):
        return False, "no_verb"

    content = [t for t in toks if _pos(t) != "PUNCT"]
    junk = sum(1 for t in content if _pos(t) in JUNK_POS)
    if content and junk / len(content) > MAX_JUNK_POS_SHARE:
        return False, "junk_pos_share"

    digit = sum(1 for t in toks if any(c.isdigit() for c in _text(t)))
    if digit / n > MAX_DIGIT_SHARE:
        return False, "digit_share"

    joined = " ".join(_text(t) for t in toks)
    lowered = joined.lower()
    if any(s in lowered for s in RESIDUE_SUBSTRINGS) or _URL_EMAIL_RE.search(joined):
        return False, "residue_markup_or_url"

    alpha = [t for t in toks if any(c.isalpha() for c in _text(t))]
    caps = sum(1 for t in alpha if _is_caps_token(_text(t)))
    if alpha and caps >= MIN_CAPS_TOKENS and caps / len(alpha) > MAX_CAPS_SHARE:
        return False, "caps_share"

    if any(len(_text(t)) > MAX_TOKEN_CHARS for t in toks):
        return False, "token_too_long"

    surfaces = [_text(t).lower() for t in toks]
    if Counter(surfaces).most_common(1)[0][1] / n > MAX_TOKEN_REPEAT_SHARE:
        return False, "repetition_token"
    if _is_periodic(surfaces):
        return False, "repetition_ngram"

    letters = [c for t in toks for c in _text(t) if c.isalpha()]
    if letters:
        nonascii = sum(1 for c in letters if ord(c) > 127)
        if nonascii >= MIN_NONASCII_LETTERS and \
                nonascii / len(letters) > MAX_NONASCII_LETTER_SHARE:
            return False, "nonascii_share"

    return True, "ok"


def _is_periodic(surfaces):
    """True if the token sequence is (mostly) repeats of a short n-gram."""
    n = len(surfaces)
    for period in (2, 3, 4, 5):
        if n < 2 * period:
            continue
        head = surfaces[:period]
        matched = sum(1 for i, s in enumerate(surfaces) if s == head[i % period])
        if matched / n >= 0.9:
            return True
    return False


def clean_lemma(tok):
    """Step 6 token-level rules. Return cleaned lemma or None to skip."""
    pos = _pos(tok)
    if pos in SKIP_POS:
        return None
    surface = _text(tok)
    if any(c.isdigit() for c in surface):
        return None
    if _is_caps_token(surface):
        return None
    lemma = (getattr(tok, "lemma_", None) or getattr(tok, "lemma", "") or "").lower()
    if lemma == "-pron-" or not lemma:
        return None
    if lemma.endswith("'s"):
        lemma = lemma[:-2]
    if not _LEMMA_RE.match(lemma):
        return None
    return lemma


DOC_MIN_WORDS = 50
PARAGRAPH_MAX_CHARS = 4000


def paragraphs_of(text):
    """Split a document into paragraph units for nlp.pipe (Step 6).

    Paragraphs are blank-line separated; a block longer than
    PARAGRAPH_MAX_CHARS is split on single newlines first, so one huge
    line-blob cannot become one giant ``doc``.
    """
    out = []
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        if len(block) > PARAGRAPH_MAX_CHARS:
            out.extend(line.strip() for line in block.splitlines() if line.strip())
        else:
            out.append(block)
    return out
