# Reusing the tier wordlists and replacement list in other projects

This note describes what the data files in `data/` contain, how they were
derived with spaCy's `en_core_web_lg` model, and how POS tagging and
sentence splitting work — both in the build that produced the lists and in
this repo's runtime checker (`scripts/check.py`, which uses the smaller
`en_core_web_sm`). Copy whatever you need into your own project; keep the
attribution in the "Licences" section below.

## The files

| File | Contents | Format |
|---|---|---|
| `data/sources/tier1.tsv` | Core vocabulary, 3,000 lemmas | `lemma<TAB>POS`, no header |
| `data/sources/tier2.tsv` | Extended vocabulary, 2,000 lemmas, disjoint from tier 1 | same |
| `data/sources/tier3.tsv` | Reference-only tail, 12,639 lemmas, disjoint from tiers 1–2 | same |
| `data/vocab.tsv` | Tiers 1+2 merged (5,000 lemmas), built by `scripts/build_vocab.py` | header `lemma pos in_tier1 in_tier2` |
| `data/replacements.tsv` | Jargon → plain-English pairs, 242 entries | `don't say<TAB>say`, no header |

Tier entries are single lowercase lemmas (no phrases, proper nouns,
numbers, or symbols). The POS column is one or more coarse Universal POS
tags joined by `|`, e.g. `run<TAB>NOUN|VERB`, `accident<TAB>NOUN`. Every
entry has a POS — `ANY` never occurs in the tier files. Tier 3 is *not* a
checker profile: `build_vocab.py` does not merge it into `vocab.tsv`. It
exists so a word you later hand-add (e.g. to an allowlist) already carries
corpus-derived POS data.

## How the tiers were derived (spaCy `en_core_web_lg`)

Pipeline: `scripts/sample_corpus.py` → `scripts/tag_counts.py` →
`scripts/rank_lemmas.py` → `scripts/build_vocab.py`. Full rationale and
measured numbers are in `plan.md`.

**1. Corpus sample (~75M whitespace tokens, 16 strata).** FineWeb-Edu
30M tokens; Wikimedia (Wikibooks 10M, Wikipedia 10M mainspace,
Wikivoyage 5M); Stack Exchange 20M across 12 everyday sites (diy,
cooking, gardening, mechanics, bicycles, money, travel, workplace,
parenting, crafts, interpersonal, fitness), capped at 2.5M per site.
~2% of documents were held out before counting (used only for
validation), and exact-duplicate texts were dropped globally. No corpus
text is redistributed — only derived counts.

**2. Model choice.** The build tagger was benchmarked on the GUM corpus
(used locally only, never committed): `en_core_web_sm` 93.31% UPOS
accuracy, `en_core_web_lg` 93.63%, `en_core_web_trf` 94.42%, with lemma
accuracy ~97.5% for all three. `trf` was ~40× slower (~650 vs ~25,000
words/sec) and projected to exceed the time budget, so **`en_core_web_lg`
was picked as the build model** (spaCy 3.8.21, pinned in
`requirements-build.txt`). The runtime checker uses `en_core_web_sm`
instead — see "POS tagging at run time" below for the mismatch this
creates and how it is mitigated.

**3. Tagging run.** `en_core_web_lg` with the parser and NER disabled
(they are not needed for counting), plus a rule-based **sentencizer**
added for sentence boundaries:

```python
nlp = spacy.load("en_core_web_lg", disable=["parser", "ner"])
nlp.add_pipe("sentencizer")
nlp.pipe(paragraphs, batch_size=1000, n_process=8)
```

Documents are fed paragraph by paragraph (blank-line split; blocks over
4,000 chars are split on single newlines; documents under 50 words are
dropped before tagging). Each token contributes its spaCy `lemma_` and
coarse `pos_`. The run produced per-shard counts of `(lemma, POS)`
frequency and per-lemma document frequency, per stratum: 86M spaCy
tokens in, ~54.3M kept lemma tokens after the gates below.

**4. Sentence-quality gates** (`scripts/sentence_filters.py`). A
sentencizer segment is counted only if it looks like ordinary prose:
4–60 tokens (punctuation included), contains a `VERB`/`AUX`, ≤30% of
non-punctuation tokens are `PROPN`/`NUM`/`SYM`/`X`, ≤20% contain a digit,
no URL/markup residue (`http`, `www.`, backticks, braces, `[[`, `==`),
≤10% ALL-CAPS (and at least two such tokens), no token over 30 chars, no
>30% single-token repetition or repeated n-gram loop, and ≤2% non-ASCII
letters (minimum 3). Inside accepted sentences, tokens are skipped if
their POS is `PROPN`/`NUM`/`SYM`/`PUNCT`/`X`/`SPACE`, if the surface
contains a digit or is an ALL-CAPS acronym, or if the lowercased lemma
(after stripping a trailing `'s`) is not `^[a-z][a-z'-]*$`. The point:
when in doubt, reject — a rejected sentence costs a little frequency;
an accepted bad sentence teaches tagger mistakes to the list.

**5. Ranking into tiers** (`scripts/rank_lemmas.py`). Artifact lemmas
are excluded first (one-letter lemmas except `a`/`i`; apostrophe lemmas
except `o'clock`; hyphen lemmas). For tiers 1–2 a lemma must have
frequency ≥200, document frequency ≥100, appear in ≥4 of 16 strata and
≥2 of 3 source families. Survivors are ranked by dispersion-adjusted
frequency, `score = freq × (1 − DP)`, where DP is Gries' deviation of
proportions across the 16 strata — this favours words spread evenly
over the corpus over domain-concentrated ones. Tier 1 = ranks 1–3,000,
tier 2 = ranks 3,001–5,000. Tier 3 uses relaxed gates (frequency ≥50,
document frequency ≥20, no dispersion minima) minus tiers 1–2, which
also catches lemmas displaced by the swaps below.

**6. POS assignment.** `AUX` counts are folded into `VERB` (word books
list *be/have/do* as verbs). A POS is listed for a lemma if its count is
≥50 **and** its share of the lemma's tokens is ≥10%; the dominant POS is
always listed; at most 4 POS, output in alphabetical order. Two curated
exceptions: lemmas the lemmatizer folds into a closed-class target get
hand-set POS from that target (*better* → `ADJ|ADV|VERB` from *well*),
and *water* was widened to `NOUN|VERB` after the small runtime model
tagged ≥5% of held-out uses as verbs. A 142-form closed-class checklist
(determiners, pronouns, prepositions, auxiliaries…) was forced into
tiers 1–2 by swapping out the lowest-ranked member of the target tier,
and four plain words that are "say" targets in `replacements.tsv`
(*compel, hasten, promptly, workable*) were swapped into tier 2 the same
way. Tier sizes stay exact; displaced lemmas fall to tier 3.

## The replacement list (`data/replacements.tsv`)

A jargon-replacement table adapted from plainlanguage.gov (CC0): 242
"don't say → say" pairs, bold markup removed and comma-joined variants
split into separate entries. Unlike the tiers it is **not** corpus-derived
and was not rebuilt during the vocabulary rebuild (only audited against
it). Examples:

```
utilize	use
in order to	to
a number of	some
addressees are requested	(omit), please
```

The left-hand side may be a single word or a multiword phrase; the
right-hand side is a comma-separated list of alternatives, or the
instruction `(omit)` meaning "delete this". At run time the checker
matches the left-hand side case-insensitively with word boundaries
against each sentence's raw text — it is sense-blind (*address* the
committee / home *address* get the same suggestion) and lemma/POS-blind,
warns once per distinct phrase per document, is suppressed for
allowlisted words, and doubles as the suggestion shown for
out-of-vocabulary words. 112 left-hand words are themselves frequent
enough to be in the 5,000; the jargon warning still fires on them.

## POS tagging and sentence breakup at run time

If you reuse only the TSV files, this section is the contract your own
code should replicate to get comparable results.

**Sentence breakup.** In the checker, text is first split into Markdown
blocks (code fences, frontmatter, tables, and HTML comments dropped;
headings and list items are separate blocks; paragraph lines joined).
With spaCy (`en_core_web_sm`, full pipeline including the parser),
sentences are `doc.sents` — the parser's `SENT_START` segmentation, not
a sentencizer. Without spaCy, a fallback splitter breaks on `.`/`!`/`?`
followed by whitespace or end-of-text, skipping a small abbreviation
list and decimals, and swallowing closing quotes. In the *build* (§3
above) segmentation was the rule-based sentencizer on LG with the parser
disabled — adequate because its output was immediately filtered by the
quality gates.

**POS and lemmas.** The checker reads spaCy's coarse `pos_` (Universal
POS: `NOUN`, `VERB`, `ADJ`, …) and lowercased `lemma_`, stripping a
trailing `'s`; `tok.tag_` (fine-grained Penn tags) is used only for the
procedural-sentence test. Matching against the lists has leniencies
wired in, because word books and spaCy taggers disagree: an `AUX` token
counts as a verb; infinitive *to* (`PART`) counts as `ADP`/`PART`;
*the/a/an* count as `DET` or `PRON`; `X`/empty POS passes anything; and
function-word tags (`DET ADP PRON CCONJ SCONJ PART INTJ`) are exempt
from POS restriction entirely, so restriction bites mainly on
single-POS content words (*accident* is NOUN-only). Lemmas are compared
rather than surface forms (*ran* passes if *run* is listed), with a
surface-form lookup as backup for lemmatizer quirks at sentence start.
In stdlib fallback mode there is no tagging: POS is `X` for every token
(POS restriction, passive, and procedural checks are skipped) and
lemmas are approximated by an irregular-forms table plus suffix
stripping.

**Build/runtime model mismatch.** The lists' POS were assigned by LG;
a checker running SM will sometimes tag differently. The ≥10%-share
threshold in §6 above is the mitigation: only robustly-attested POS
combinations are listed, and the validation gate required the resulting
false-restriction rate on held-out text to stay under 1%. If you
re-tag with a different model, expect borderline homographs (*water*,
*file*, *check*) to flip — either keep LG for consistency or widen POS
entries for words your checker complains about.

## Licences

- **Tier lists (`tier1/2/3.tsv`, `vocab.tsv`): CC BY-SA 4.0.** Derived
  from counts over FineWeb-Edu (ODC-By 1.0), Wikimedia (CC BY-SA 4.0),
  and Stack Exchange (CC BY-SA 4.0) content; see `NOTICE` for per-source
  attribution, which you should carry over. No corpus text is included.
- **`replacements.tsv`: CC0** (plainlanguage.gov / U.S. federal public
  domain), adapted as described above.
- Code in this repo is MIT; that does not cover the data files.
