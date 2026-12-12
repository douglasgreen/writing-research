# plain-writing skill

A Claude Code skill (Agent Skills format) that makes an AI agent write in
plain, controlled English — and check its own draft with a deterministic
Python tool before showing it to you.

The checker enforces a controlled vocabulary with part-of-speech
restrictions, sentence-length limits, active voice, plain word choices,
acronym expansion, and a Flesch–Kincaid readability report. It is built
from openly licensed corpora, offered under CC BY-SA 4.0 (FineWeb-Edu
carries an ODC-By 1.0 notice; see [NOTICE](NOTICE)), plus the
plainlanguage.gov replacement table (CC0). See [NOTICE](NOTICE) for
per-file attribution, including why the ASD-STE100 dictionary is
deliberately not bundled.

## Install

Personal skill (available in all your projects):

```
git clone <this-repo> ~/.claude/skills/plain-writing
cd ~/.claude/skills/plain-writing
./scripts/setup.sh        # one-time: venv + spaCy + model download
```

Or symlink a clone you keep elsewhere: Claude Code follows symlinked
skill folders in the personal/project locations.

Project skill (shared with everyone who clones that repo): copy or
symlink this folder to `<your-repo>/.claude/skills/plain-writing/`,
run `./scripts/setup.sh` there once per machine, and commit the folder.

Then invoke it as `/plain-writing`, or just ask Claude to "write this
in plain English" / "check this draft for readability".

### Setup and dependencies

Skills have no install lifecycle, so dependencies are installed once by
you, explicitly:

- `scripts/setup.sh` creates `.venv/` inside the skill directory
  (git-ignored), installs `spacy>=3.7,<4` from `requirements.txt`, and
  downloads the small English model (`en_core_web_sm`): one pipeline for
  part-of-speech tagging, lemmatization, dependency parsing (passive
  voice and procedural-sentence detection), and proper-noun detection.
  Requires Python 3.11+.
- Until setup runs (or offline), `scripts/check.sh` falls back to a
  stdlib-only mode: vocabulary, sentence-length, jargon, acronym, and
  readability checks still work with crude candidate lemmas; POS
  restriction, passive detection, and procedural detection are skipped.
  Nothing is ever `pip install`ed implicitly by the checker.

spaCy was chosen over NLTK because NLTK needs several separate data
downloads (`punkt_tab`, an averaged-perceptron tagger, WordNet), maps
Penn tags to WordNet internally for its lemmatizer, and has no
dependency parse — passive detection would be guesswork. Stanza pulls
in PyTorch and is heavier than this task needs.

## Usage

```
scripts/check.sh draft.md                 # JSON report (default)
scripts/check.sh --format text draft.md   # human-readable report
cat draft.md | scripts/check.sh -         # stdin
scripts/check.sh --profile core draft.md  # override vocabulary profile (strict)
scripts/check.sh --allow Kubernetes draft.md
```

Exit codes: `0` no errors, `1` errors found, `2` config/setup error.

Example (JSON, abridged):

```json
{
  "ok": false,
  "errors": 1,
  "warnings": 1,
  "summary": {"sentences": 3, "words": 41, "flesch_kincaid_grade": 9.4,
              "vocabulary_profile": "general", "mode": "spacy"},
  "issues": [
    {"rule": "sentence_length", "severity": "error", "line": 3,
     "message": "Sentence has 31 words (limit: 25).", "...": "..."},
    {"rule": "passive_voice", "severity": "warn", "line": 5,
     "message": "Passive voice detected. ...", "...": "..."}
  ]
}
```

In the normal skill workflow Claude runs this itself in a
draft → check → rewrite loop (max three rounds) and fixes errors before
presenting text. Warnings are fixed when free, else reported briefly.

## Rules

| Rule | Default | What it catches |
|---|---|---|
| `out_of_vocab` | error | Lemma not in the selected profile |
| `pos_restriction` | error | Word used in a part of speech its entry does not allow (e.g. *test* is NOUN\|VERB, so this fires mainly for single-POS words such as *accident*, NOUN only) |
| `sentence_length` | error | >25 words always; 21–25 words is an error if spaCy judges the sentence procedural (below), else a warning |
| `passive_voice` | warn | Passive subject/auxiliary dependency labels |
| `jargon` | warn | plainlanguage.gov pairs: *utilize* → *use*, *in order to* → *to* |
| `acronym_expansion` | warn | Capital acronym used before a "Full Name (ACR)" definition |
| `long_word` | warn | Words over 3 syllables, once each |
| `filler_words` | warn | *just, simply, very, really, basically…* once each |
| `proper_nouns` | warn | Names (spaCy `PROPN`) not in the vocabulary, once each |
| `readability` | warn | Flesch–Kincaid grade above target; always reported in the summary |

Notes on the non-obvious rules:

- **Lemmatization:** the checker compares lemmas, not surface forms, so
  *ran* passes if *run* is approved; in fallback mode a small irregular
  table plus suffix stripping approximates this.
- **POS data:** every entry in the built-in vocabulary is POS-tagged
  from corpus counts; `ANY` no longer occurs in `data/vocab.tsv`.
  POS restriction therefore bites mainly on single-POS words such as
  *accident* (NOUN only), while multi-POS words such as *run*
  (NOUN|VERB) pass in either use. Function-word tags (DET, ADP, PRON,
  CCONJ, SCONJ, PART, INTJ) are exempt from POS restriction, because
  word books and spaCy disagree on them (e.g. *the* as pronoun vs DET,
  *by* as conjunction vs ADP); auxiliaries count as verbs, and
  infinitive *to* (PART) counts as a preposition (ADP).
- **Jargon table is sense-blind:** *address* the committee and your
  home *address* get the same suggestion. Warnings need judgement;
  allowlist the word in your project if the plain sense is wrong there.
- **Code, numbers, URLs, identifiers, and table cells are exempt.**
  Headings are vocabulary-checked but exempt from length/passive rules.
- **One report per distinct word** for vocabulary-class rules, to keep
  the agent's rewrite loop short.

### The 20–25 word band

STE-style limits allow ~20 words for descriptions and ~25 for
procedures. This checker implements your rule instead: over 25 words is
always an error; between 21 and 25 words it asks spaCy whether the
sentence is procedural — it does not end in `?`, its dependency ROOT is
a base/present-form verb (Penn tags `VB`/`VBP`), and that root has no
subject (`nsubj`/`nsubjpass`) attached. Procedural sentences in this
band are errors (a long imperative usually packs in more than one
instruction); descriptive sentences warn. Without spaCy the band warns.

### Readability

Flesch–Kincaid grade = `0.39·(words/sentence) + 11.8·(syllables/word) − 15.59`.
It is built from the same two quantities this checker already limits, so
it adds little as a gate — hence report-and-warn only, with a
per-project target (default grade 8; use 10–12 for technical text).
Syllables come from a small built-in heuristic counter; proper names
and technical terms can skew it, which is another reason it only warns.

## Vocabulary profiles

One canonical list (`data/vocab.tsv`, generated by
`scripts/build_vocab.py` from `data/sources/tier1.tsv` and
`data/sources/tier2.tsv`) carries `in_tier1`/`in_tier2` flags, so a
*profile* is just a filter over the corpus-built tiers:

| Profile | Source(s) | Entries | Character |
|---|---|---|---|
| `general` (default) | Tier 1 + tier 2 | 5,000 | Corpus-built core + extended vocabulary (CC BY-SA 4.0) |
| `core` | Tier 1 | 3,000 | Strict mode: core tier only |
| `none` | — | 0 | Vocabulary check off |

**Migrating from the old profiles:** `union` → `general` (the new
default), `ngsl`/`voa` → `core` (closest strict equivalent),
`basic` → no equivalent (use `core` for the strictest mode),
`none` unchanged. Old profile names in a config are rejected with
an error naming `core`, `general`, and `none`.

The tier files are generated from corpus counts
(`scripts/rank_lemmas.py --write-sources`, see `plan.md`); after
regenerating them, run `python3 scripts/build_vocab.py` and commit
the results together. Do not hand-edit `data/vocab.tsv`. Per-tier
licensing is in [NOTICE](NOTICE); do not add ASD-STE100 or
Longman/Oxford lists.

## Configuration

Copy `writing-skill.toml.example` to `.writing-skill.toml` in your
project root (commit it) and/or `~/.config/writing-skill/config.toml`
(personal, all projects). Discovery order: `--config` / the
`WRITING_SKILL_CONFIG` env var → project config (walking up to the git
root) → personal config → built-in defaults. CLI flags override all.

Personal and project config live *outside* the skill directory, so
`git pull` on the skill never overwrites your settings.

## Your own vocabulary (allowlist)

Technical terms and proper names belong in plain-text allowlist files —
additive, so personal and project lists combine:

- Personal: `~/.config/writing-skill/allowlist.txt`
- Project: `<repo>/.writing-skill/allowlist.txt` (commit it for your team)

One term per line; `#` comments; optional part-of-speech column:

```
kubernetes
OAuth
machine learning
test	VERB
```

In the skill workflow Claude asks before adding a term to either file,
and never edits the bundled lists in `data/`. `--allow WORD` (repeatable)
allows a term for one run only. A term added because it *must* appear
(product names, protocol names) will then pass silently forever after —
that is the point. Set `allow_proper_nouns = true` if you would rather
auto-accept all names (not recommended: jargon can disguise itself).

## Development

```
python3 scripts/build_vocab.py          # regenerate data/vocab.tsv
python3 -m unittest discover -s tests   # tests (stdlib only; spaCy tests skip if absent)
./scripts/setup.sh                      # then rerun to include spaCy-mode tests
```

## Layout

```
SKILL.md                    agent workflow + trigger description
scripts/check.sh            venv-aware launcher (fallback-safe)
scripts/check.py            the checker (rules, config, JSON/text output)
scripts/setup.sh            one-time dependency + model install
scripts/build_vocab.py      merge tier1+tier2 -> data/vocab.tsv
data/sources/tier1.tsv      core tier (3,000 lemmas; see NOTICE)
data/sources/tier2.tsv      extended tier (2,000 lemmas; see NOTICE)
data/sources/tier3.tsv      reference-only tail (12,639 lemmas): not a
                            profile and not merged into vocab.tsv; POS
                            data for words you may hand-add to an allowlist
data/vocab.tsv              canonical merged list (lemma, POS, tier flags)
data/replacements.tsv       plainlanguage.gov jargon -> plain pairs
writing-skill.toml.example  copy-me configuration template
tests/test_check.py         unit + integration tests
```
