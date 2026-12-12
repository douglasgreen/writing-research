#!/usr/bin/env python3
"""Plain-writing checker: controlled vocabulary (with part of speech),
sentence length, passive voice, jargon replacements, acronym expansion,
long words, and a Flesch-Kincaid readability report.

Usage:
    check.py [--config PATH] [--profile PROFILE] [--format json|text]
             [--allow WORD]... [--no-spacy] [FILE | -]

Input defaults to stdin. Exit codes: 0 = no errors, 1 = errors found,
2 = configuration/setup error. JSON is the default output format because
the primary consumer is an AI agent in a draft -> check -> rewrite loop.

If spaCy (with the en_core_web_sm model) is available it provides POS tags,
lemmas, dependency parses (passive voice, procedural-sentence detection),
and proper-noun detection. Without it the checker falls back to a
stdlib-only mode: vocabulary checking uses crude candidate lemmas and the
POS, passive, and procedural rules are skipped (reported as warnings where
the sentence-length bands need them; see README.md).
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    tomllib = None

SKILL_DIR = Path(__file__).resolve().parent.parent
VOCAB_PATH = SKILL_DIR / "data" / "vocab.tsv"
REPLACEMENTS_PATH = SKILL_DIR / "data" / "replacements.tsv"

SEVERITIES = ("error", "warn", "off")
PROFILES = ("core", "general", "none")
PROFILE_COLUMNS = {"core": "in_tier1"}
# Dependency labels that mark a passive clause (both legacy and UD-style
# spellings occur across spaCy model versions).
PASSIVE_DEPS = {"nsubjpass", "auxpass", "nsubj:pass", "aux:pass"}
SUBJECT_DEPS = {"nsubj", "nsubjpass", "nsubj:pass"}
COMMON_ACRONYMS = {"US", "USA", "UK", "OK"}
FILLER_WORDS = {
    "just", "simply", "very", "really", "basically", "actually",
    "literally", "clearly", "obviously",
}
ABBREVIATIONS = {
    "mr", "mrs", "ms", "dr", "st", "vs", "etc", "e.g", "i.e", "u.s",
    "u.k", "approx", "no", "fig", "jan", "feb", "mar", "apr", "jun",
    "jul", "aug", "sep", "sept", "oct", "nov", "dec", "prof", "sr", "jr",
}
IRREGULAR_LEMMAS = {
    "ran": "run", "went": "go", "gone": "go", "children": "child",
    "men": "man", "women": "woman", "bought": "buy", "took": "take",
    "made": "make", "said": "say", "got": "get", "saw": "see",
    "knew": "know", "thought": "think", "brought": "bring",
    "wrote": "write", "gave": "give", "found": "find", "told": "tell",
    "became": "become", "left": "leave", "felt": "feel", "put": "put",
    "meant": "mean", "kept": "keep", "let": "let", "began": "begin",
    "seemed": "seem", "helped": "help", "talked": "talk", "turned": "turn",
    "started": "start", "showed": "show", "heard": "hear", "played": "play",
    "ran": "run", "moved": "move", "lived": "live", "believed": "believe",
    "held": "hold", "brought": "bring", "happened": "happen",
    "stood": "stand", "lost": "lose", "paid": "pay", "met": "meet",
    "spoke": "speak", "read": "read", "allowed": "allow", "added": "add",
    "spent": "spend", "grew": "grow", "offered": "offer", "remembered": "remember",
    "loved": "love", "considered": "consider", "appeared": "appear",
    "waited": "wait", "served": "serve", "died": "die", "sent": "send",
    "expected": "expect", "built": "build", "stayed": "stay", "fell": "fall",
}

DEFAULT_CONFIG = {
    "profile": "general",
    "limits": {
        "sentence_error_words": 25,
        "sentence_warn_words": 20,
        "word_syllables_warn": 3,
    },
    "rules": {
        "out_of_vocab": "error",
        "pos_restriction": "error",
        "sentence_length": "error",
        "passive_voice": "warn",
        "jargon": "warn",
        "acronym_expansion": "warn",
        "long_word": "warn",
        "filler_words": "warn",
        "proper_nouns": "warn",
        "readability": "warn",
    },
    "readability": {"target_grade": 8.0},
    "vocab": {"allow_proper_nouns": False, "extra_allowlist": []},
}


class ConfigError(Exception):
    pass


# --------------------------------------------------------------------------
# Configuration discovery and loading
# --------------------------------------------------------------------------

def _walk_up(start):
    """Yield start and its parents, stopping after a git repo root."""
    path = Path(start).resolve()
    while True:
        yield path
        if (path / ".git").exists():
            break
        if path.parent == path:
            break
        path = path.parent


def personal_config_path():
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "writing-skill" / "config.toml"


def find_project_config(cwd):
    for directory in _walk_up(cwd):
        for name in ("writing-skill.toml", ".writing-skill.toml"):
            candidate = directory / name
            if candidate.is_file():
                return candidate
    return None


def find_project_allowlist(cwd):
    for directory in _walk_up(cwd):
        candidate = directory / ".writing-skill" / "allowlist.txt"
        if candidate.is_file():
            return candidate
    return None


def _merge(defaults, user, path=""):
    merged = dict(defaults)
    for key, value in (user or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value, f"{path}{key}.")
        else:
            merged[key] = value
    return merged


def load_config(cli_config, cwd):
    """Resolve config file and merged settings. Returns (config, path|None)."""
    path = None
    if cli_config:
        path = Path(cli_config).expanduser()
        if not path.is_file():
            raise ConfigError(f"config file not found: {path}")
    elif os.environ.get("WRITING_SKILL_CONFIG"):
        path = Path(os.environ["WRITING_SKILL_CONFIG"]).expanduser()
        if not path.is_file():
            raise ConfigError(
                f"config file not found (WRITING_SKILL_CONFIG): {path}")
    else:
        path = find_project_config(cwd) or personal_config_path()
        if path is not None and not Path(path).is_file():
            path = None
    user = {}
    if path is not None:
        if tomllib is None:
            raise ConfigError("Python 3.11+ is required to read TOML config")
        try:
            with open(path, "rb") as fh:
                user = tomllib.load(fh)
        except Exception as exc:
            raise ConfigError(f"cannot parse config {path}: {exc}") from exc
    config = _merge(DEFAULT_CONFIG, user)
    if config["profile"] not in PROFILES:
        raise ConfigError(
            f"unknown profile {config['profile']!r}; expected one of {PROFILES}")
    for rule, severity in config["rules"].items():
        if severity not in SEVERITIES:
            raise ConfigError(f"rule {rule!r}: invalid severity {severity!r}")
    return config, (Path(path) if path else None)


# --------------------------------------------------------------------------
# Vocabulary and allowlists
# --------------------------------------------------------------------------

def load_vocab(profile):
    """Return (lemma -> pos-string, phrase set) for the chosen profile."""
    vocab = {}
    phrases = set()
    if profile == "none" or not VOCAB_PATH.is_file():
        return vocab, phrases
    lines = VOCAB_PATH.read_text(encoding="utf-8").splitlines()
    if not lines:
        return vocab, phrases
    header = lines[0].split("\t")
    column = None
    if profile != "general":
        column = header.index(PROFILE_COLUMNS[profile])
    for line in lines[1:]:
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        lemma, pos = parts[0], parts[1]
        if column is not None and parts[column] != "1":
            continue
        # general = either tier flag set (in_tier1 or in_tier2).
        if profile == "general" and parts[2:4] == ["0", "0"]:
            continue
        if " " in lemma:
            phrases.add(lemma)
        else:
            vocab[lemma] = pos
    return vocab, phrases


def load_replacements():
    pairs = []
    if not REPLACEMENTS_PATH.is_file():
        return pairs
    for line in REPLACEMENTS_PATH.read_text(encoding="utf-8").splitlines():
        if "\t" not in line:
            continue
        bad, say = line.split("\t", 1)
        bad = bad.strip()
        if bad and re.search(r"[A-Za-z]", bad):
            pairs.append((bad.lower(), say.strip()))
    return pairs


def parse_allowlist_file(path, into):
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    known_pos = {"NOUN", "VERB", "ADJ", "ADV", "PRON", "DET", "ADP",
                 "CCONJ", "SCONJ", "PART", "AUX", "PROPN", "INTJ", "ANY"}
    for raw in lines:
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if "\t" in line:
            term, _, pos = line.partition("\t")
            term, pos = term.strip().lower(), pos.strip().upper()
            if term:
                into[term] = pos if pos in known_pos else "ANY"
            continue
        words = line.split()
        pos = "ANY"
        if len(words) > 1 and words[-1].upper() in known_pos:
            pos = words[-1].upper()
            words = words[:-1]
        term = " ".join(words).lower()
        if term:
            into[term] = pos


def load_allowlist(config, config_path, cwd, cli_words):
    allow = {}
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    parse_allowlist_file(base / "writing-skill" / "allowlist.txt", allow)
    project = find_project_allowlist(cwd)
    if project is not None:
        parse_allowlist_file(project, allow)
    for entry in config.get("vocab", {}).get("extra_allowlist", []) or []:
        entry_path = Path(entry).expanduser()
        if not entry_path.is_absolute():
            anchor = config_path.parent if config_path else cwd
            entry_path = anchor / entry_path
        parse_allowlist_file(entry_path, allow)
    for word in cli_words or []:
        term = " ".join(str(word).split()).lower()
        if term:
            allow[term] = "ANY"
    phrases = {term for term in allow if " " in term}
    return allow, phrases


# --------------------------------------------------------------------------
# Text preparation: Markdown blocks, sentence splitting, fallback tokens
# --------------------------------------------------------------------------

def extract_blocks(text):
    """Split Markdown-ish text into blocks with 1-based start lines.

    Code fences, YAML frontmatter, tables, and HTML comments are dropped.
    Blocks are dicts: kind ('paragraph'|'heading'|'list'), text, line.
    """
    lines = text.splitlines()
    blocks = []
    paragraph = []
    para_start = None
    in_fence = False
    index = 0

    def flush():
        nonlocal paragraph, para_start
        if paragraph:
            blocks.append({"kind": "paragraph",
                           "text": " ".join(paragraph),
                           "line": para_start})
            paragraph = []
            para_start = None

    if lines and lines[0].strip() == "---":
        # YAML frontmatter: skip to the closing marker.
        index = 1
        while index < len(lines) and lines[index].strip() != "---":
            index += 1
        index += 1

    while index < len(lines):
        raw = lines[index]
        lineno = index + 1
        index += 1
        stripped = raw.strip()
        if stripped.startswith("```"):
            flush()
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if not stripped:
            flush()
            continue
        if stripped.startswith("|"):
            flush()
            continue
        heading = re.match(r"^#{1,6}\s+(.*)$", stripped)
        if heading:
            flush()
            blocks.append({"kind": "heading", "text": heading.group(1).strip(),
                           "line": lineno})
            continue
        item = re.match(r"^(?:[-*+]|\d+[.)])\s+(.*)$", stripped)
        if item:
            flush()
            blocks.append({"kind": "list", "text": item.group(1).strip(),
                           "line": lineno})
            continue
        if para_start is None:
            para_start = lineno
        paragraph.append(stripped)
    flush()
    return blocks


def clean_inline(text):
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+|www\.\S+", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return text


def split_sentences(text):
    """Fallback sentence splitter (used without spaCy)."""
    sentences = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in ".!?":
            j = i + 1
            while j < n and text[j] in "\"')”’":
                j += 1
            if j >= n or text[j] in " \t\n":
                word_match = re.search(r"([A-Za-z][A-Za-z.]*)$", text[:i])
                prev_word = word_match.group(1).lower() if word_match else ""
                is_abbrev = prev_word in ABBREVIATIONS
                decimals = (ch == "." and i + 1 < n and text[i + 1].isdigit())
                if not is_abbrev and not decimals:
                    chunk = text[start:j].strip()
                    if chunk:
                        sentences.append(chunk)
                    start = j
                    i = j
                    continue
        i += 1
    tail = text[start:].strip()
    if tail:
        sentences.append(tail)
    return sentences


WORD_RE = re.compile(r"[A-Za-z]+(?:['\-][A-Za-z]+)*|\d+(?:[.,]\d+)*")


def fallback_tokens(sentence_text):
    tokens = []
    for match in WORD_RE.finditer(sentence_text):
        text = match.group(0)
        word = text.lower().strip("'")
        if word.endswith("'s"):
            word = word[:-2]
        tokens.append({
            "text": text,
            "lemma": word,
            "pos": "X",
            "tag": "",
            "dep": "",
            "is_subject_of_root": False,
        })
    return tokens


def fallback_lemmas(word):
    """Candidate lemmas for a lowercased word in stdlib-only mode."""
    word = word.lower()
    candidates = {word, IRREGULAR_LEMMAS.get(word, word)}
    stems = [word]
    if word.endswith("'s"):
        stems.append(word[:-2])
    for stem in list(stems):
        for suffix in ("ingly", "edly", "ing", "edly", "ed", "ies", "es",
                       "s", "er", "est", "ly"):
            if stem.endswith(suffix) and len(stem) - len(suffix) >= 2:
                base = stem[: -len(suffix)]
                candidates.add(base)
                candidates.add(base + "e")
                if suffix == "ies":
                    candidates.add(base + "y" if not base.endswith("y") else base)
                if len(base) >= 2 and base[-1] == base[-2]:
                    candidates.add(base[:-1])
                    candidates.add(base[:-1] + "e")
        if stem.endswith("ied") and len(stem) > 3:
            candidates.add(stem[:-3] + "y")
    return candidates


def count_syllables(word):
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    if len(w) <= 3:
        return 1
    count = len(re.findall(r"[aeiouy]+", w))
    if w.endswith("es") and not w.endswith(("ses", "xes", "zes", "ches", "shes")):
        count -= 1
    elif w.endswith("e") and not w.endswith(("le", "ee")):
        count -= 1
    if w.endswith("ed") and not w.endswith(("ted", "ded")) and count > 1:
        # "used" -> 1; keep "wanted"/"needed" (handled by ted/ded above).
        if re.search(r"[aeiouy]e?$", w[:-2]) or w[-3] not in "aeiouy":
            count -= 1
    return max(1, count)


def flesch_kincaid(sentences_words):
    """sentences_words: list of per-sentence word lists. Returns (grade, ease)."""
    total_words = sum(len(ws) for ws in sentences_words)
    total_sentences = len([ws for ws in sentences_words if ws])
    if not total_words or not total_sentences:
        return None, None
    syllables = sum(count_syllables(w) for ws in sentences_words for w in ws)
    avg_sentence = total_words / total_sentences
    avg_syllables = syllables / total_words
    grade = 0.39 * avg_sentence + 11.8 * avg_syllables - 15.59
    ease = 206.835 - 1.015 * avg_sentence - 84.6 * avg_syllables
    return round(grade, 1), round(ease, 1)


# --------------------------------------------------------------------------
# Procedural-sentence detection (user-specified spaCy rule)
# --------------------------------------------------------------------------

def is_procedural(sentence):
    """True if the sentence reads as a procedure/instruction:
    it does not end in '?', its ROOT token is a base/present-form verb
    (Penn tags VB or VBP), and that root has no subject attached.
    """
    text = sentence["text"].strip()
    if text.endswith("?"):
        return False
    roots = [t for t in sentence["tokens"] if t.get("dep") == "ROOT"]
    if not roots:
        return False
    root = roots[0]
    if root.get("tag") not in ("VB", "VBP"):
        return False
    if any(t.get("is_subject_of_root") for t in sentence["tokens"]):
        return False
    return True


# --------------------------------------------------------------------------
# spaCy adapter
# --------------------------------------------------------------------------

def try_load_spacy(use_spacy):
    """Return (nlp, note). nlp is None in fallback mode."""
    if not use_spacy:
        return None, "spaCy disabled (--no-spacy)"
    try:
        import spacy
    except ImportError:
        return None, "spaCy not installed; run scripts/setup.sh for full checks"
    try:
        return spacy.load("en_core_web_sm"), None
    except OSError:
        return None, ("spaCy installed but en_core_web_sm model missing; "
                      "run scripts/setup.sh")


def token_dicts_from_spacy(sentence):
    tokens = []
    for tok in sentence:
        if tok.is_space:
            continue
        lemma = tok.lemma_.lower()
        if lemma.endswith("'s"):
            lemma = lemma[:-2]
        tokens.append({
            "text": tok.text,
            "lemma": lemma,
            "pos": tok.pos_,
            "tag": tok.tag_,
            "dep": tok.dep_,
            "is_subject_of_root": (
                tok.head.dep_ == "ROOT" and tok.dep_ in SUBJECT_DEPS),
        })
    return tokens


def sentences_with_spacy(nlp, block):
    cleaned = clean_inline(block["text"])
    if not cleaned.strip():
        return []
    doc = nlp(cleaned)
    results = []
    spans = list(doc.sents) if doc.has_annotation("SENT_START") else [doc]
    for span in spans:
        tokens = token_dicts_from_spacy(span)
        if tokens:
            results.append({
                "text": span.text.strip(),
                "tokens": tokens,
                "line": block["line"],
                "kind": block["kind"],
                "origin_index": len(results),
            })
    return results


def sentences_without_spacy(block):
    cleaned = clean_inline(block["text"])
    results = []
    for chunk in split_sentences(cleaned):
        tokens = fallback_tokens(chunk)
        if tokens:
            results.append({
                "text": chunk,
                "tokens": tokens,
                "line": block["line"],
                "kind": block["kind"],
                "origin_index": len(results),
            })
    return results


# --------------------------------------------------------------------------
# Rule engine
# --------------------------------------------------------------------------

class Issue:
    def __init__(self, rule, severity, message, sentence=None, line=None,
                 word=None, suggestion=None):
        self.rule = rule
        self.severity = severity
        self.message = message
        self.sentence = sentence
        self.line = line
        self.word = word
        self.suggestion = suggestion

    def to_dict(self):
        return {
            "rule": self.rule,
            "severity": self.severity,
            "line": self.line,
            "word": self.word,
            "message": self.message,
            "suggestion": self.suggestion,
            "sentence": self.sentence,
        }


def phrase_covered_indexes(tokens, phrases):
    """Token indexes covered by a multiword allowed/vocab phrase."""
    covered = set()
    lowered = [t["text"].lower().strip(".,;:!?\"'") for t in tokens]
    for phrase in phrases:
        parts = phrase.split()
        width = len(parts)
        if width < 2 or width > len(lowered):
            continue
        for i in range(len(lowered) - width + 1):
            if lowered[i:i + width] == parts:
                covered.update(range(i, i + width))
    return covered


# Function-word tags are exempt from POS restriction: word books and
# spaCy disagree on their coarse tags (e.g. "the" as pronoun vs DET,
# "by" as conjunction vs ADP; spaCy calls infinitive "to" a PART where
# a word book says preposition). Restriction polices content-word conversion
# (noun used as verb and similar), which is the STE behaviour that matters.
FUNCTION_POS = {"DET", "ADP", "PRON", "CCONJ", "SCONJ", "PART", "INTJ"}


def pos_matches(approved, token_pos, lemma=""):
    if approved == "ANY" or token_pos in ("X", ""):
        return True
    allowed = set(approved.split("|"))
    if token_pos == "AUX":
        # be/have/do/modals: word books list them as verbs.
        return "VERB" in allowed or "AUX" in allowed
    if token_pos == "PART" and lemma == "to":
        return "ADP" in allowed or "PART" in allowed
    if token_pos == "DET" and lemma in ("the", "a", "an"):
        return bool(allowed & {"DET", "PRON"})
    return token_pos in allowed


def check_document(sentences, config, vocab, vocab_phrases, allow, allow_phrases,
                   replacements, mode):
    rules = config["rules"]
    limits = config["limits"]
    issues = []
    seen_oov = set()
    seen_pos = set()
    seen_proper = set()
    seen_long = set()
    seen_jargon = set()
    seen_filler = set()
    seen_acronym = set()
    allow_proper = config["vocab"].get("allow_proper_nouns", False)

    replacement_map = {}
    for bad, say in replacements:
        replacement_map.setdefault(bad, say)
    replacement_patterns = [
        (bad, re.compile(r"(?<![A-Za-z])" + re.escape(bad) + r"(?![A-Za-z])",
                         re.IGNORECASE))
        for bad in replacement_map
    ]

    full_text = "\n".join(s["text"] for s in sentences)

    for sentence in sentences:
        text = sentence["text"]
        tokens = sentence["tokens"]
        line = sentence["line"]
        word_tokens = [t for t in tokens
                       if t["pos"] != "PUNCT" and not t["text"].isspace()]
        n_words = len(word_tokens)

        # --- sentence length -------------------------------------------
        if rules.get("sentence_length", "error") != "off" and \
                sentence["kind"] != "heading" and n_words:
            severity = rules["sentence_length"]
            procedural = is_procedural(sentence) if mode == "spacy" else None
            if n_words > limits["sentence_error_words"]:
                issues.append(Issue(
                    "sentence_length", severity,
                    f"Sentence has {n_words} words "
                    f"(limit: {limits['sentence_error_words']}).",
                    sentence=text, line=line))
            elif n_words > limits["sentence_warn_words"]:
                if procedural:
                    issues.append(Issue(
                        "sentence_length", severity,
                        f"Procedural sentence has {n_words} words "
                        f"(warn limit: {limits['sentence_warn_words']}, "
                        f"error limit: {limits['sentence_error_words']}). "
                        "Split it into one instruction per sentence.",
                        sentence=text, line=line))
                else:
                    warn_sev = "warn" if severity != "off" else "off"
                    if warn_sev != "off":
                        why = ("not procedural" if mode == "spacy"
                               else "procedural status unknown without spaCy")
                        issues.append(Issue(
                            "sentence_length", warn_sev,
                            f"Sentence has {n_words} words ({why}); "
                            f"error limit is {limits['sentence_error_words']}.",
                            sentence=text, line=line))

        # --- passive voice ---------------------------------------------
        if rules.get("passive_voice") not in (None, "off") and mode == "spacy" \
                and sentence["kind"] != "heading":
            if any(t.get("dep") in PASSIVE_DEPS for t in tokens):
                issues.append(Issue(
                    "passive_voice", rules["passive_voice"],
                    "Passive voice detected. Rewrite in the active voice "
                    "if you can name who does the action.",
                    sentence=text, line=line))

        # --- jargon replacements ---------------------------------------
        if rules.get("jargon") not in (None, "off"):
            lowered = text.lower()
            for bad, pattern in replacement_patterns:
                if bad in seen_jargon or not pattern.search(lowered):
                    continue
                # A replacement hit on an allowlisted word is intentional.
                if bad in allow:
                    seen_jargon.add(bad)
                    continue
                seen_jargon.add(bad)
                issues.append(Issue(
                    "jargon", rules["jargon"],
                    f'"{bad}" can usually be "{replacement_map[bad]}".',
                    sentence=text, line=line, word=bad,
                    suggestion=replacement_map[bad]))

        # --- acronym expansion -----------------------------------------
        if rules.get("acronym_expansion") not in (None, "off"):
            for match in re.finditer(r"\b[A-Z][A-Z0-9]{1,}\b", text):
                acro = match.group(0)
                if acro in COMMON_ACRONYMS or acro in seen_acronym:
                    continue
                seen_acronym.add(acro)
                if not _acronym_defined(full_text, acro):
                    issues.append(Issue(
                        "acronym_expansion", rules["acronym_expansion"],
                        f"Acronym {acro} is used before it is explained. "
                        f"Write it out on first use, like \"Full Name ({acro})\".",
                        sentence=text, line=line, word=acro))

        # --- per-token vocabulary / POS / length / filler ---------------
        covered = phrase_covered_indexes(
            word_tokens, vocab_phrases | allow_phrases)
        for idx, tok in enumerate(word_tokens):
            surface = tok["text"]
            lemma = tok["lemma"]
            pos = tok["pos"]
            if idx in covered or pos in ("NUM", "SYM", "PUNCT"):
                continue
            if not re.search(r"[A-Za-z]", surface):
                continue
            if re.search(r"\d", surface):  # codes, versions, identifiers
                continue
            if surface.startswith("'") or \
                    surface.lower().strip("'") in ("n't", "nt"):
                continue  # contractions / possessive clitics: 's, 're, n't…

            # Filler words (once per distinct word per document).
            low = lemma.lower()
            if rules.get("filler_words") not in (None, "off") \
                    and low in FILLER_WORDS and low not in seen_filler \
                    and low not in allow:
                seen_filler.add(low)
                issues.append(Issue(
                    "filler_words", rules["filler_words"],
                    f'Filler word "{surface}" weakens the sentence. '
                    "Consider deleting it.",
                    sentence=text, line=line, word=surface))

            # Long words (once per distinct word).
            if rules.get("long_word") not in (None, "off") \
                    and count_syllables(surface) > limits["word_syllables_warn"] \
                    and low not in seen_long and low not in allow:
                seen_long.add(low)
                issues.append(Issue(
                    "long_word", rules["long_word"],
                    f'Long word "{surface}" '
                    f"({count_syllables(surface)} syllables). "
                    "Use a shorter word if one means the same.",
                    sentence=text, line=line, word=surface))

            # Allowlist wins over everything below. The surface form is
            # tried too: lemmatizers sometimes mangle sentence-initial
            # capitalised words (spaCy turns "Kubernetes" into "kubernete").
            allowed_pos = allow.get(lemma)
            if allowed_pos is None:
                allowed_pos = allow.get(surface.lower())
            if allowed_pos is None and mode != "spacy":
                for cand in fallback_lemmas(surface):
                    if cand in allow:
                        allowed_pos = allow[cand]
                        lemma = cand
                        break
            if allowed_pos is not None and pos_matches(allowed_pos, pos, lemma):
                continue

            # Proper nouns: warn (once each), never a hard OOV error.
            if mode == "spacy" and pos == "PROPN":
                if allow_proper or rules.get("proper_nouns") in (None, "off"):
                    continue
                if lemma not in seen_proper:
                    seen_proper.add(lemma)
                    issues.append(Issue(
                        "proper_nouns", rules["proper_nouns"],
                        f'Proper name "{surface}" is not in the vocabulary. '
                        "Add it to your personal or project allowlist if it "
                        "belongs in the text.",
                        sentence=text, line=line, word=surface))
                continue

            if config["profile"] == "none":
                continue

            found_pos = vocab.get(lemma)
            if found_pos is None and mode == "spacy":
                surface_key = surface.lower().strip("'")
                if surface_key in vocab:
                    found_pos = vocab[surface_key]
                    lemma = surface_key
            if found_pos is None and mode != "spacy":
                for cand in fallback_lemmas(surface):
                    if cand in vocab:
                        found_pos = vocab[cand]
                        lemma = cand
                        break

            if found_pos is None:
                if rules.get("out_of_vocab") in (None, "off"):
                    continue
                if lemma in seen_oov:
                    continue
                seen_oov.add(lemma)
                suggestion = replacement_map.get(surface.lower()) or \
                    replacement_map.get(lemma)
                issues.append(Issue(
                    "out_of_vocab", rules["out_of_vocab"],
                    f'"{surface}" is not in the {config["profile"]} vocabulary.',
                    sentence=text, line=line, word=surface,
                    suggestion=suggestion))
                continue

            # Known lemma: enforce its approved part(s) of speech.
            # Function-word tags are exempt (see FUNCTION_POS above).
            if rules.get("pos_restriction") not in (None, "off") \
                    and pos not in FUNCTION_POS \
                    and not pos_matches(found_pos, pos, lemma) \
                    and lemma not in seen_pos:
                seen_pos.add(lemma)
                issues.append(Issue(
                    "pos_restriction", rules["pos_restriction"],
                    f'"{surface}" is used as {pos}, but "{lemma}" is only '
                    f'approved as {found_pos.replace("|", " or ")}. '
                    "Rewrite using the approved form.",
                    sentence=text, line=line, word=surface))

    # --- readability -----------------------------------------------------
    sentence_words = [
        [t["text"] for t in s["tokens"]
         if t["pos"] != "PUNCT" and re.search(r"[A-Za-z]", t["text"])]
        for s in sentences if s["kind"] != "heading"
    ]
    grade, ease = flesch_kincaid(sentence_words)
    if grade is not None and rules.get("readability") not in (None, "off"):
        target = config["readability"].get("target_grade", 8.0)
        if target is not None and grade > target:
            issues.append(Issue(
                "readability", rules["readability"],
                f"Flesch-Kincaid grade level is {grade} "
                f"(target: {target}). Shorten sentences and words.",
                sentence=None, line=None))
    summary = {
        "sentences": len(sentence_words),
        "words": sum(len(ws) for ws in sentence_words),
        "average_sentence_words": (
            round(sum(len(ws) for ws in sentence_words) /
                  max(1, len([ws for ws in sentence_words if ws])), 1)),
        "flesch_kincaid_grade": grade,
        "flesch_reading_ease": ease,
        "vocabulary_profile": config["profile"],
        "mode": mode,
    }
    return issues, summary


def _acronym_defined(full_text, acro):
    if re.search(r"\(\s*" + re.escape(acro) + r"\s*\)", full_text):
        return True
    # "Full Name (ACR)" where the words before the parenthesis reduce to
    # the acronym's letters (small function words may be skipped).
    pattern = re.compile(
        r"((?:[A-Za-z][A-Za-z\-]*\s+){1,9})\(\s*" + re.escape(acro) + r"\s*\)")
    stopwords = {"a", "an", "the", "of", "and", "or", "to", "in", "on", "for"}
    for match in pattern.finditer(full_text):
        words = [w for w in re.findall(r"[A-Za-z]+", match.group(1).lower())
                 if w not in stopwords]
        initials = "".join(w[0] for w in words).upper()
        if acro in initials or initials.endswith(acro):
            return True
    return False


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------

def render_text(result, source_name, out):
    errors = result["errors"]
    warnings = result["warnings"]
    status = "FAIL" if errors else "PASS"
    print(f"{status} {source_name}: {errors} error(s), {warnings} warning(s)",
          file=out)
    summary = result["summary"]
    print(f"  {summary['sentences']} sentence(s), {summary['words']} word(s), "
          f"average {summary['average_sentence_words']} words/sentence, "
          f"Flesch-Kincaid grade {summary['flesch_kincaid_grade']}, "
          f"mode {summary['mode']}", file=out)
    for note in result.get("notes", []):
        print(f"  note: {note}", file=out)
    for issue in result["issues"]:
        where = f"{source_name}:{issue['line']}" if issue["line"] else source_name
        print(f"{where} [{issue['severity']} {issue['rule']}] "
              f"{issue['message']}", file=out)
        if issue["sentence"]:
            print(f"    {issue['sentence']}", file=out)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check text against the plain-writing rules.")
    parser.add_argument("input", nargs="?", default="-",
                        help="file to check, or - for stdin (default)")
    parser.add_argument("--config", help="path to writing-skill TOML config")
    parser.add_argument("--profile", choices=PROFILES,
                        help="vocabulary profile (overrides config)")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    parser.add_argument("--allow", action="append", default=[],
                        help="allow this word/phrase once (repeatable)")
    parser.add_argument("--no-spacy", action="store_true",
                        help="force stdlib-only fallback mode")
    args = parser.parse_args(argv)

    cwd = Path.cwd()
    try:
        config, config_path = load_config(args.config, cwd)
    except ConfigError as exc:
        if args.format == "json":
            print(json.dumps({"ok": False, "errors": 1, "config_error": str(exc)}))
        else:
            print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    if args.profile:
        config["profile"] = args.profile

    if args.input == "-":
        text = sys.stdin.read()
        source_name = "<stdin>"
    else:
        try:
            text = Path(args.input).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"cannot read {args.input}: {exc}", file=sys.stderr)
            return 2
        source_name = args.input

    vocab, vocab_phrases = load_vocab(config["profile"])
    allow, allow_phrases = load_allowlist(config, config_path, cwd, args.allow)
    replacements = load_replacements()

    nlp, note = try_load_spacy(use_spacy=not args.no_spacy)
    mode = "spacy" if nlp is not None else "fallback"

    sentences = []
    for block in extract_blocks(text):
        if nlp is not None:
            sentences.extend(sentences_with_spacy(nlp, block))
        else:
            sentences.extend(sentences_without_spacy(block))

    issues, summary = check_document(
        sentences, config, vocab, vocab_phrases, allow, allow_phrases,
        replacements, mode)

    error_count = sum(1 for i in issues if i.severity == "error")
    warning_count = sum(1 for i in issues if i.severity == "warn")
    result = {
        "ok": error_count == 0,
        "source": source_name,
        "errors": error_count,
        "warnings": warning_count,
        "summary": summary,
        "notes": [note] if note else [],
        "issues": [i.to_dict() for i in issues],
    }
    if args.format == "json":
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        render_text(result, source_name, sys.stdout)
    return 1 if error_count else 0


if __name__ == "__main__":
    sys.exit(main())
