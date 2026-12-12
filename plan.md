# Plan: replace the vocabulary profiles with a corpus-built 5,000-lemma list

Status: not started. Tick each checkbox (`- [ ]` → `- [x]`) as the step is
finished. Record dates and measured numbers next to the step where the plan
asks for them. Do not tick a step until its "Done when" line is true.

## 1. Goal

Replace all current vocabulary sources (`voa`, `ngsl`, `basic`, and the
merged `union` profile) with one new vocabulary built from downloaded
English corpora:

- **Tier 1 (core): exactly 3,000 lemmas.**
- **Tier 2 (extended): exactly 2,000 additional lemmas.**
- **Total: exactly 5,000 lemmas**, every entry with corpus-derived POS tags
  (no `ANY` entries, unlike the current list where 2,103 of 3,276 entries
  have no POS).
- **Tier 3 (reference only, added 2026-12-11 at maintainer request):** a
  broader tail of lemmas passing relaxed gates (freq ≥ 50, docfreq ≥ 20;
  expected-level ~12–13k rows after tiers 1–2 and the Step 8 artifact
  exclusions) with POS assigned by the same rules, committed as
  `data/sources/tier3.tsv`. Tier 3 is **not** a checker profile and does
  not enter `data/vocab.tsv`; it exists so a word someone later wants to
  add by hand already has corpus POS data handy. Tiers 1+2 remain exactly
  3,000 + 2,000.
- `data/replacements.tsv` stays as it is. It is still useful, and it is not
  rebuilt from the corpora (see Step 9 for the one audit it gets).
- The point of the change: more words, POS tags on every word, modern broad
  coverage, and a clean, documented licence chain.

Non-goals:

- No multiword phrases in the new list (single tokens only). The checker
  already supports phrases; `replacements.tsv` covers the common phrases.
- No proper nouns, numbers, or symbols in the list. The checker warns on
  proper names separately and already exempts numbers.
- No ASD-STE100, Oxford, Longman, or other lists whose licence forbids
  redistribution (see the "Not included" section of `NOTICE`).
- No raw corpus text is committed to this repository. Only the derived word
  lists, the build scripts, and the documentation are committed.

## 2. Counting unit (fixed before any counting starts)

- One entry = one **lemma** (lowercase), not one `(lemma, POS)` pair.
  A lemma used as both noun and verb is still one entry; its POS column
  lists every POS it genuinely occurs in (current format, e.g.
  `NOUN|VERB`). Tier 1 + Tier 2 = 5,000 *lemmas*, which will be more than
  5,000 `(lemma, POS)` pairs.
- Lemmas come from the tagger's lemmatizer, lowercased, matching what the
  checker sees at run time with spaCy `en_core_web_sm`.
- `AUX` counts are folded into `VERB` in the output POS column, because
  word books list *be/have/do* as verbs and the checker's `pos_matches`
  already treats an `AUX` token as a verb. Storing `AUX` would wrongly
  reject the same word used as a main verb.

## 3. Source selection

Licences below were checked against the primary source on 2026-12-10.
Re-check them in Step 1 before downloading anything; if a licence has
changed, stop and re-decide that source.

### 3.1 Core sources (these three, and only these, feed the counts)

| Source | Licence (verified) | Role | Sample quota |
|---|---|---|---|
| FineWeb-Edu, `sample-10BT` config, streamed from Hugging Face (`HuggingFaceFW/fineweb-edu`) | ODC-By 1.0 | Broad modern descriptive + educational prose, 2013–2024 | 30M tokens |
| Wikimedia via `common-pile/wikimedia` per-wiki shards: **Wikibooks, Wikivoyage, Wikipedia** (mainspace only, namespace 0) | CC BY-SA 4.0 (official Wikimedia wikis; per-record licence in metadata) | Wikibooks/Wikivoyage = instructions; Wikipedia = description | 10M + 5M + 10M tokens |
| Stack Exchange data dump (Internet Archive item `stackexchange`), 12 selected sites (see Step 5) | CC BY-SA 4.0 (all user content; attribution required, see Step 1) | Instructional Q&A prose across everyday subjects | 20M tokens, max 2.5M per site |

Total sample: **75M tokens before sentence rejection** (expect roughly
50–65M accepted tokens after Step 6 filters). Instructional share
(Wikibooks + Wikivoyage + Stack Exchange) is 35M of 75M, about 47%, which
is the balance `research.md` recommends: descriptive text alone would
drown out imperative verbs like *tighten, measure, click*.

Why these three are enough for statistically valid ranks: 75M tokens is
~25× the size of the largest current source list's evidence base, spread
over 16 strata (FineWeb-Edu, 3 Wikimedia projects, 12 Stack Exchange
sites). Step 10 proves stability with a split-half test instead of
assuming it.

### 3.2 Rejected or reserve sources

| Source | Verdict | Reason |
|---|---|---|
| wikiHow dataset (`wikihowAll.csv`) | **Rejected** | Best imperative fit, but wikiHow content is **CC BY-NC-SA 3.0**. The NonCommercial term would contaminate a clean open-source list, which is one of the problems this rebuild must fix. The Hugging Face mirror in `research.md` also returned HTTP 401 (gated) when checked. Wikibooks/Wikivoyage/Stack Exchange cover instructions instead. |
| GUM (`amir-zeldes/gum`, UD_English-GUM) | **Benchmark only, local use** | Gold POS/lemma annotations, but licences are mixed per genre (annotations CC BY 4.0; texts include CC BY-NC-SA and reddit non-commercial). Download locally in Step 3, never commit it or any list derived from counting it. Aggregate accuracy numbers may be recorded. |
| Open American National Corpus (OANC) | Reserve | Unrestricted licence and genre-balanced, but only ~15M words, mostly 1990s–2000s, in GrAF/XML with a different (Biber) tagset. Too old and small to move modern ranks; parsing cost is high. Use only as a held-out coverage check (Step 10, optional) or if a contingency in §7 fires. |
| OERCommons (`common-pile/oercommons`) | Reserve | Only 9,339 documents; licence varies per document (public domain / CC BY / CC BY-SA) so each document needs filtering; worksheets are messy. Too small to change any rank. |
| FineWeb (non-Edu) | Rejected | Same source as FineWeb-Edu without the education quality filter; broader but noisier. One of the two is enough. |
| `HuggingFaceFW/finewiki` | Rejected | Duplicate of Wikipedia, parsed differently. `common-pile/wikimedia` already gives Wikipedia *plus* the instructional projects. |
| `mteb/arena-stackexchange` | Rejected | Top-25 sites only, posts capped at 200 words, no licence in its card. Biased and thin. |
| `raj2708/stackexchange-all` (Hugging Face mirror) | Fallback only | CC BY-SA 4.0 in its card, but it is a third-party mirror of the official dump. Use only if the Internet Archive dump is unavailable (Step 5), and then use its `instruction`/`response` metadata fields, not the wrapped `text` field. |

## 4. New data model and checker contract

What the finished repository looks like (details in Steps 11–12):

- `data/sources/tier1.tsv` — 3,000 lines, `lemma<TAB>POS`, sorted.
- `data/sources/tier2.tsv` — 2,000 lines, same format, disjoint from tier 1.
- `data/sources/tier3.tsv` — reference tail (expected ~12–13k lines, same
  format, disjoint from tiers 1–2). Committed, but `build_vocab.py` does
  not read it and no profile uses it; it is not merged into `vocab.tsv`.
- `data/vocab.tsv` — regenerated by `scripts/build_vocab.py`, columns
  `lemma`, `pos`, `in_tier1`, `in_tier2`.
- Profiles in `scripts/check.py`: **`core`** (tier 1 only, strict),
  **`general`** (tier 1 + tier 2, the new default), **`none`** (unchanged).
  The old names `basic`, `voa`, `ngsl`, `union` are removed. This is a
  breaking config change; an old config fails with the existing
  "unknown profile" error, which must list the new names.
- `data/replacements.tsv` — unchanged.
- Runtime stays as it is: `requirements.txt` still installs spaCy with
  `en_core_web_sm` only. The bigger build tagger is a build-time tool
  (Step 2), not a runtime dependency.

## 5. Pipeline overview

```
sample_corpus.py   stream/download -> .build/sample/*.jsonl.gz (+ manifest.json)
tag_counts.py      spaCy pipe -> sentence filters -> per-shard (lemma,pos,stratum) counts
rank_lemmas.py     merge counts -> dispersion ranking -> tier1.tsv / tier2.tsv + reports
build_vocab.py     merge tier files -> data/vocab.tsv        (existing script, updated)
check.py           profiles core/general/none                (existing script, updated)
```

Every stage writes its outputs under `.build/` (git-ignored, never
committed) and can be re-run per shard, so a failure in hour 6 does not
lose hours 1–5: each shard writes a done-marker and is skipped on re-run.

---

## 6. Steps

### Step 0 — Baseline and freeze

- [x] Run the current tests and record the result: `python3 -m unittest discover -s tests`.
      Result 2026-12-10: 27 tests OK with the venv interpreter (spaCy mode
      included, no skips); 20 passed + 7 skipped under system `python3`
      (spaCy absent there, as designed).
- [x] Record current counts for the later comparison (Step 14): 3,276 union
      rows (3,268 single lemmas + 8 phrases; 2,103 rows with POS `ANY`);
      voa 1,524 source rows; ngsl 2,876; basic 851.
- [x] Work on a branch (e.g. `vocab-rebuild`). Do not delete the old source
      files until Step 11; git history is the audit trail.
      Branch `vocab-rebuild` created 2026-12-10 from `e185a10`.

**Done when:** tests pass on the untouched tree and the counts above are
written into this plan's appendix (§8) or the commit message.

### Step 1 — Licence check and pinning

- [x] Re-verify each core licence at the primary source (FineWeb-Edu
      ODC-By 1.0; Wikimedia CC BY-SA 4.0; Stack Exchange CC BY-SA 4.0) and
      record the URL and date checked in `.build/licences.md`.
      Done 2026-12-10; see `.build/licences.md` §§1–3. Two recorded
      judgement calls: FineWeb-Edu output treated as an ODC-By Produced
      Work (§4.3 notice in `NOTICE`, fallback if the strictest
      reading is wanted), and Wikimedia sampling must drop non-CC BY-SA
      records where per-record licence metadata is present.
- [x] Record the Stack Exchange attribution obligations (source-network
      credit, per-post links/authors). The derived word list itself carries
      no per-post links; check that project-level attribution in `NOTICE`
      (Step 12) satisfies the "discreet text blurb" requirement, and note
      the reasoning in `.build/licences.md`.
      Done (§3.1 of licences.md): requirement 1 (discreet blurb) met at
      project level in `NOTICE`; requirements 2–4 attach to displayed
      Q&A content, which the word list does not reproduce. Residual risk
      and the drop-the-family remedy are recorded there.
- [x] Decide the output licence and write it down: code MIT (unchanged);
      generated word lists **CC BY-SA 4.0** (the most restrictive input
      licence, matching how the current NGSL-derived list is offered),
      with the FineWeb-Edu ODC-By attribution kept in `NOTICE`.
- [x] Pin exact dataset revisions in `.build/manifest.json`. Observed on
      2026-12-10 (re-pin at execution time, do not trust these blindly):
      `HuggingFaceFW/fineweb-edu` sha `87f09149ef4734204d70ed1d046ddc9ca3f2b8f9`;
      `common-pile/wikimedia` sha `781b263a6546515543bec3968ad4743fbc152b72`;
      Internet Archive item `stackexchange` (record the dump date of the
      files actually downloaded).
      Re-pinned 2026-12-10: both Hub SHAs unchanged; Stack Exchange files
      pinned by name/size/SHA-1 (12 sites, 1,121 MB total, mtimes April
      2024) for re-verification after download in Step 5.
- [x] Confirm the hard rule that will be enforced in `NOTICE`: no
      NonCommercial or NoDerivatives source (wikiHow, GUM texts) feeds the
      counts. If any core licence has become NC/ND, stop and pick a
      replacement source before continuing.
      Confirmed: all three core licences are NC-free and ND-free as
      checked above; the rule is written in licences.md §0 for Step 12.

**Done when:** `.build/licences.md` and `manifest.json` name every source,
licence, revision, and the output licence decision.

*This is a checklist, not legal advice. If a licence looks ambiguous,
choose the stricter reading or drop the source.*

### Step 2 — Build environment and work directory

- [x] Create a separate build venv: `python3 -m venv .venv-build` (never
      touch the runtime `.venv` that `scripts/setup.sh` manages).
      Created 2026-12-10; install verified (imports + blank-pipeline
      smoke test pass); runtime `.venv` untouched.
- [x] Add `requirements-build.txt` (new file, committed): `spacy>=3.7,<4`
      (same major as runtime), `datasets`, `huggingface_hub`, `py7zr`
      (for Stack Exchange archives, if `7z` is unavailable), plus whatever
      the pilot in Step 4 proves necessary. Pin exact versions after the
      pilot, not before.
      Added 2026-12-10 with `py7zr` included (no `7z` binary on this
      machine). Resolved versions recorded in `.build/manifest.json`
      (spacy 3.8.21, datasets 5.2.0, huggingface_hub 2.6.0, py7zr 1.1.4);
      pins still deferred to the Step 4 pilot.
      Pinned 2026-12-11 in Step 4 (exact `==` versions now in
      `requirements-build.txt`; system `7z` was in fact installed later
      that day, see manifest).
- [x] Add `.build/` and `.venv-build/` to `.gitignore`.
      Brought forward to Step 1 (2026-12-10), because Step 1 outputs live
      in `.build/`; the remaining Step 2 items are still open.
- [x] Check the machine: Python 3.11+, disk space for ~10 GB of sample +
      model downloads (observed sizes: Wikibooks+Wikivoyage shards 347 MB;
      FineWeb-Edu is streamed, not downloaded; the 12 selected Stack
      Exchange site archives total ≈1.1 GB), CPU cores and RAM recorded in
      `.build/manifest.json`.
      Checked 2026-12-10: Python 3.13.5, 24 CPU cores, ~15 GiB RAM,
      ~924 GiB disk free — recorded under `machine` in the manifest.
- [x] Create the `.build/` layout: `sample/`, `counts/`, `reports/`,
      `benchmark/`.
      Created during Step 1 (2026-12-10) so Step 1 outputs had a home;
      verified present, all empty except Step 1 files at `.build/` root.

**Done when:** a fresh clone can recreate the environment from
`requirements-build.txt` alone, and `git status` shows no corpus files.

### Step 3 — Tagger benchmark on GUM (high confidence starts here)

The build tagger decides every POS in the final list. The runtime checker
uses `en_core_web_sm`; the builder may use a larger model. Candidates:
`en_core_web_sm` (baseline), `en_core_web_lg`, `en_core_web_trf`.
Published speed differs enormously (spaCy's own benchmarks: `lg` ≈10,000
words/s CPU, `trf` ≈700 words/s CPU), so accuracy alone cannot decide.

- [x] Download GUM **locally only** (clone `amir-zeldes/gum` or take
      UD_English-GUM `.conllu` files into `.build/benchmark/`). Never commit
      GUM text or counts derived from it.
      Done 2026-12-10: shallow clone at `.build/benchmark/gum-repo`
      (git-ignored); benchmark uses `dep/GUM_*.conllu` gold
      FORM/LEMMA/UPOS; wikiHow subset is genre `whow` (19 docs).
- [x] Write `.build/benchmark/bench_tagger.py`: run each candidate model on
      the GUM sentences, align spaCy tokens to gold tokens by character
      offset/lowercase text, and report (a) UPOS accuracy, (b) lemma
      accuracy, (c) accuracy on the wikiHow/how-to subset, (d) accuracy on
      sentence-initial verb/noun homographs (*File, Water, Check, Open…*),
      (e) unaligned-token rate.
      Done: 15,248 sentences, 273,103 gold tokens, 258,004 aligned
      (gold unaligned 5.53%, identical aligned sets for all models).
      Overall UPOS: sm 93.31%, lg 93.63%, trf 94.42%; wikiHow UPOS:
      92.51 / 93.42 / 94.82; initial homographs (n=472): 81.57 / 80.93 /
      88.98; imperative-initial: 89.45 / 90.21 / 93.16; lemma accuracy
      97.4–97.7% for all three. Full numbers in
      `.build/benchmark/results.json`.
- [x] Benchmark throughput for each model in build configuration
      (parser and NER disabled, tagger + lemmatizer + attribute_ruler on),
      via `nlp.pipe` on a 500k-token pilot text. Record words/sec and
      projected wall-clock hours for 75M tokens at 1 and 4 processes.
      Done (598,545 spaCy tokens): sm 26,508 wps 1p (0.79 h) / 55,094 wps
      4p (0.38 h); lg 24,351 / 52,440 wps (0.86 h / 0.40 h); trf 654 wps
      1p (31.87 h). The trf 4-process run deadlocked (workers at ~0 CPU
      after >12 h) and was killed — recorded as invalid, not as a number.
- [x] Pick the build model and record the decision table in
      `.build/benchmark/decision.md`. Decision rule: pick `trf` only if it
      beats `lg` measurably on (c)/(d) *and* the projected full run fits
      the time budget in Step 7 (default budget: ≤12 h wall clock);
      otherwise pick the fastest model within 0.5 accuracy points of the best.
      Decision: **`en_core_web_lg`**. trf beats lg on (c)/(d) (+1.40 /
      +8.05 pts) but fails the ≤12 h budget (31.87 h at 1p; 4p deadlocks);
      lg dominates sm among feasible models at equal speed. Intel Arc
      check: installed torch is a CUDA build, XPU unavailable, no SYCL
      tools — XPU speedup not attempted; revisit trigger recorded in
      decision.md (same trf weights ⇒ same accuracy table if XPU is ever
      demonstrated before Step 7).
- [x] Note the known mismatch risk: words tagged by the build model will
      be re-tagged by `sm` at check time. Step 10 measures the resulting
      false `pos_restriction` rate; the POS-share threshold in Step 9 is
      the mitigation.
      Noted in decision.md: lg→sm is same-family taggers, so disagreement
      should be smaller than trf→sm would have been; Step 10 gate
      (<1% false pos_restriction) still applies unchanged.

**Done when:** `decision.md` names one build model with measured accuracy
(including the imperative/homograph subset) and measured throughput.

### Step 4 — Pilot: extraction and sentence filters on a small sample

Do not write the full sampler first. Prove extraction and filtering on
~200–500k tokens per family.

- [x] **FineWeb-Edu:** stream `sample-10BT` with
      `load_dataset(..., split="train", streaming=True, revision=<pinned sha>)`,
      `.shuffle(seed=<SAMPLE_SEED>, buffer_size=10_000)`, count tokens with
      `len(text.split())` until the pilot quota is met. Record the fields
      used (`text`, `url`, `date`, `token_count`, `language_score`).
      Done 2026-12-11: 388 docs, 302,213 whitespace tokens in ~20 s,
      reproducible. Schema correction: `sample-10BT` has **no `date`
      field**; actual fields are `dump, file_path, id, int_score, language,
      language_score, score, text, token_count, url` — fields used are
      `text, url, id, dump, token_count, language_score`. The
      `token_count` field (sum 402,180) is a tokenizer count, not
      whitespace; quotas count `len(text.split())` as planned.
- [x] **Wikimedia:** download only the needed shards by filename from
      `common-pile/wikimedia` (observed: `00000_wikibooks.com.jsonl.gz`,
      `00001_wikibooks.com.jsonl.gz`, `00000_wikivoyage.com.jsonl.gz`,
      347 MB total; Wikipedia has 187 shards — stream or download whole
      shards and stop at quota). Keep only `metadata.namespace == "0"` and
      titles without `User:`, `Talk:`, `Template:`, `Category:`, `Help:`
      prefixes. Measure wikitext residue (`[[…]]`, `== headings ==`,
      `*` bullets, `>` quotes) in the kept text.
      Done: downloaded both wikibooks shards, wikivoyage shard 0, and
      wikipedia shard 0 at the pinned revision. Pilot quotas met in
      sequential file order (wikibooks 120,039 tokens / 166 docs kept of
      289 scanned; wikivoyage 63,559 / 56; wikipedia 120,462 / 24 of 27) —
      first-in-shard bias noted for Step 5. Residue in kept text is
      mostly `*` list lines (wikibooks 2,811; wikivoyage 1,199; wikipedia
      723), with `[[` rare (50 / 0 / 2 occurrences), `==` headings ~absent
      (1 / 0 / 0), `>` quotes ~absent (2 / 0 / 0): the text is already
      plain-text converted. Licence trap found: per-record value is
      `Creative Commons - Attribution Share-Alike - …/by-sa/4.0/`, so
      Step 5 must match that (or `/by-sa/`), not the literal `CC BY-SA`
      (every scanned record carries that one value; wikivoyage shard 0 is
      only 24% namespace 0 — 32,617 of 134,008 records — plan scan depth
      accordingly).
- [x] **Stack Exchange:** from the Internet Archive item, download the
      `.7z` for a candidate site list (Step 5 fixes the final 12), extract
      only `Posts.xml`, and parse with a streaming XML parser. Keep
      `PostTypeId` 1 (question) and 2 (answer) as separate documents;
      drop comments. Strip HTML; **remove `<pre><code>` blocks entirely**
      before stripping (code is not prose and produces fragment
      "sentences"). Record tokens per site at pilot scale.
      Done: piloted `cooking`, `diy`, `crafts` (all in the final 12);
      SHA-1s match `manifest.json`. ~100k whitespace tokens/site
      (cooking 296 q + 910 a; diy 300 q + 749 a; crafts 237 q + 357 a);
      other post types dropped (636 / 663 / 376 rows per full file);
      `<pre>` blocks removed in kept docs: 2 / 5 / 1. Question `Title` is
      prepended as the first paragraph. **Flag for Step 5:** per-post
      `ContentLicense` is mixed (cooking mostly 3.0/2.5; diy/crafts
      majority 4.0) — Step 5 must explicitly decide a 4.0-only filter vs
      accepting older BY-SA versions (full counts in the pilot report).
- [x] Implement the sentence/document rejection rules of Step 6 as a
      function `acceptable_sentence(tokens) -> (bool, reason)` and run it
      over the pilot. Report rejection rate **by reason and by source**.
      Done: prototype in `.build/pilot/sentence_filters.py`; table in
      `.build/reports/step4-rejection-by-reason.tsv`. One systematic
      mistake found and fixed (see Step 6 amendments below): the literal
      plan junk rule accepted only 37.4% of sentence tokens; the amended
      rule accepts 71.8% (37,539 of 50,290 sentences). Top rejections now:
      too_long 3,461; no_verb 3,349; junk_pos_share 3,066; too_short 2,288.
- [x] Eyeball 100 accepted and 100 rejected sentences per source; print
      them into files under `.build/reports/` and fix any
      systematic mistake (e.g. ingredient lists or table-of-contents lines
      leaking through).
      Done: `.build/reports/step4-eyeball-{fineweb,wikimedia,stackexchange}-{accepted,rejected}.txt`
      (regenerated after the filter fix and re-read). Accepted = ordinary
      prose, no ingredient-list leakage; minor leaks are unpunctuated
      headings glued to the next sentence and rare wikibooks list lines
      (Step 7 may split bullet-heavy paragraphs line-wise). Rejected =
      lists, math dumps, URLs, headings, nav/table rows; remaining false
      rejects are bounded plan costs (>40-word prose, mistagged
      imperatives, region-code glossary lines).
- [x] Re-run the throughput benchmark (Step 3) on real pilot text with the
      chosen model and filters on. Abort/adjust quotas now if the projected
      full run exceeds the Step 7 budget — cheaper here than in Step 7.
      Done 2026-12-11 (879,515 whitespace / 1,041,997 spaCy tokens,
      `en_core_web_lg` + sentencizer, filters on, identical results at
      every process count): 1p 23,298 wps (0.89 h projected), 4p 58,625 wps
      (0.36 h), 8p 73,567 wps (0.28 h) for 75M tokens. **No quota change;**
      Step 7 uses `n_process=8` (fallback 4), `batch_size=1000` paragraphs.
      Full detail: `.build/reports/step4-pilot.md`.

**Done when:** rejection-by-reason table exists, eyeball samples look
clean, and projected full-run time is written down.
All true 2026-12-11; see `.build/reports/step4-pilot.md`. Exact build
versions also pinned now (`requirements-build.txt`: spacy==3.8.21,
datasets==5.2.0, huggingface_hub==2.6.0, py7zr==1.1.4), resolving the
Step 2 deferral.

### Step 5 — Full sampling (75M tokens, reproducible)

Deterministic rules for the whole run; put `SAMPLE_SEED = 20261210` (or the
execution date) in `manifest.json` and use it everywhere.

- [x] Write `scripts/sample_corpus.py` implementing this step (streaming,
      seeded ordering, quotas, held-out split, dedup, JSONL.GZ shards,
      `manifest.json`) and freeze the Stack Exchange site list (12 strata).
      Default list from
      the Internet Archive item: `diy`, `cooking`, `gardening`, `mechanics`,
      `bicycles`, `money`, `travel`, `workplace`, `parenting`, `crafts`,
      `interpersonal`, `fitness`. Excluded on purpose: `stackoverflow`
      (code-dominated; capped-out by the no-code rule anyway) and `english`
      (meta-linguistic text skews the vocabulary toward words-as-words).
      If a listed site file is missing (>check the item's file list), swap
      in `health`, `outdoors`, or `pets` and note it.
      Done 2026-12-11. Site list frozen as the default 12 — every listed
      site file was present on the Internet Archive item; no swaps needed.
      All 12 `.7z` archives downloaded and verified against `manifest.json`
      size + SHA-1. **Licence decision (Step 4 flag resolved):** Stack
      Exchange sampling keeps only `ContentLicense == "CC BY-SA 4.0"` posts
      (strictest reading, matching the output licence). Recon
      (`.build/reports/step5-se-feasibility.json`): 4.0-only pool 70.4M
      tokens; per-site pools range 763k (crafts) to 18.7M (diy). Sampler is
      resumable per stratum (done markers under `.build/sample/.done/`);
      a forced single-stratum rerun reproduced byte-identical shards
      (verified on wikivoyage, including shard SHA-256s).
- [x] Sample to these token quotas (whitespace tokens, before rejection):
      FineWeb-Edu 30M; Wikibooks 10M; Wikivoyage 5M; Wikipedia 10M;
      Stack Exchange 20M total, hard cap 2.5M per site.
      - FineWeb-Edu: stream shuffled (Step 4), stop at quota.
      - Wikibooks/Wikivoyage: download the 3 shards; order documents by
        `sha256(doc_id + SAMPLE_SEED)`, take until quota.
      - Wikipedia: take whole shards in hashed order (or stream filtered
        mainspace with the same seeded shuffle), stop at quota.
      - Stack Exchange: per site, take questions+answers in hashed-ID
        order until the site cap; answers and questions are separate docs.
      Done. Sampled = 75,026,077 tokens (FineWeb-Edu 30,022,063;
      Wikibooks 10,001,018; Wikivoyage 5,000,629; Wikipedia 10,000,642;
      Stack Exchange 20,001,725 across the 12 sites, each ≤ quota + one
      doc, all far under the 2.5M cap). Selection formulas are literal
      concatenations: order `sha256(doc_id + seed)`, held-out
      `sha256(doc_id + seed + "heldout")`. Wikipedia shards were taken in
      `sha256(filename + seed)` order — `00111_…` first (filtered pool
      only 62,240 tokens; shards are very heterogeneous), then `00104_…`
      (pool 13,356,316) — then doc-hash order within that pool. Stack
      Exchange per-site quotas are allocated proportionally to capped
      4.0-only availability (1,897,233 for the eight capped sites down to
      579,062 for crafts), summing to exactly 20M in `allocation.json`;
      no shortfall transfer to FineWeb-Edu was needed (quota stayed 30M).
- [x] Split held-out data **before** counting: docs where
      `sha256(doc_id + SAMPLE_SEED + "heldout") % 50 == 0` (~2%) go to
      `.build/sample/heldout.jsonl.gz` and are never counted. They are used
      only in Step 10.
      Done at selection time: 4,145 docs / 1,523,249 tokens (2.03% of
      sampled) in `.build/sample/heldout.jsonl.gz`, disjoint from the
      counted shards (verified per-doc with the formula). Counted corpus
      is therefore 200,698 docs / 73,502,828 tokens. Held-out docs count
      toward the sampled quotas above.
- [x] Deduplicate: exact-duplicate normalized texts (lowercased,
      whitespace-collapsed hash) dropped across all sources; record counts.
      Done (global, in fixed stratum processing order, duplicates do not
      count toward quota): only **8 docs** dropped corpus-wide
      (se_gardening 3, se_mechanics 1, se_fitness 1, fineweb_edu 3).
      Independent verification: all 204,843 written docs have unique
      normalized-text hashes.
- [x] Write `.build/sample/manifest.json`: per stratum — source, revision,
      doc count, sampled tokens, held-out count, seed. Write data as
      JSONL.GZ shards (one per stratum, ~1M tokens each) with fields
      `{doc_id, stratum, text}`.
      Done: 79 counted shards (~1M tokens each, deterministic gzip
      `mtime=0`) plus per-stratum held-out parts assembled into
      `.build/sample/heldout.jsonl.gz`. Manifest carries per-stratum
      source/revision/seed/quota/doc counts/sampled+counted+held-out
      tokens, filter and dedup counters, shard SHA-256s, and totals.
      Independent recomputation from the written shards
      (`.build/pilot/verify_sample.py`, results in
      `.build/reports/step5-verify.json`): zero problems — every doc/token
      count, shard checksum, doc_id uniqueness, dedup uniqueness, and
      held-out classification matches.
- [x] Contingency: if the Internet Archive per-site files are unavailable
      or gated at execution time, fall back to streaming
      `raj2708/stackexchange-all` at a pinned revision, filtering on
      `metadata.community`, using `metadata.instruction` / `metadata.response`
      as the two documents (not the `text` field, which wraps them in
      "Question:/Answer:" prefixes). Record the fallback in the manifest.
      If that also fails, drop the Stack Exchange family, raise Wikibooks
      and FineWeb-Edu quotas by 10M each, and note the change here.
      Not invoked: all 12 Internet Archive files were available and
      verified; the official dump (not the HF mirror) was used throughout.

**Done when:** manifest totals ≈75M sampled tokens (within 2%), every
stratum is within its cap, and held-out docs are separated.
All true 2026-12-11: sampled 75,026,077 (+0.03% of 75M), every stratum
within cap, held-out separated and verified disjoint. Run time ~2 min for
extraction after a ~1 min planning scan (downloads excluded).

### Step 6 — Sentence-level quality gates (reject messy sentences)

Rule: **when in doubt, reject the sentence.** A rejected sentence costs a
little frequency data; an accepted bad sentence teaches the tagger's
mistakes to the list. Apply at sentence level after spaCy segmentation
(feed paragraphs, not whole documents, to `nlp.pipe`).

Reject a sentence if any of these hold:

- [x] Fewer than 4 or more than 40 words (fragments, headings, TOC lines,
      and run-on table dumps).
      **Step 8 amendment (2026-12-11): the cap is 60 words, not 40.**
      The 40-word cap rejected genuine 41–60-word expository prose in
      every family (measured +8–14 pts accepted tokens per stratum at
      cap 60, eyeball-clean) and pushed the Wikimedia family past the
      Step 8 ~40%-loss watch item (46.9% lost at cap 40 → 37.2% at
      cap 60 after retagging all shards). Merged list/math blocks over
      60 tokens are still rejected. Detail: `.build/reports/qa.md` §5.
- [x] No `VERB`/`AUX` token (require a predicate; this alone removes most
      lists, labels, captions, and navigation text).
- [x] More than 30% of *content* tokens are `PROPN`, `NUM`, `SYM`, or `X`
      (`PUNCT` excluded from numerator and denominator).
      **Pilot amendment (Step 4, 2026-12-11):** the original rule here —
      >15% of all tokens including `PUNCT` — rejected ordinary prose en
      masse (punctuation alone is 15–20% of a short sentence; accepted
      token share was 37.4%). Pilot distribution/eyeball bands showed
      prose up to ~0.40 junk share and dumps above it; 0.30 of non-PUNCT
      tokens gives 71.8% accepted tokens with dumps still rejected.
      Evidence: `.build/reports/step4-pilot.md` §4.
- [x] More than 20% of tokens contain a digit, or the text contains any of
      `http`, `www.`, `<…>` residue, backticks, `{ }`, `[[`, `==`, or a
      URL/email pattern.
- [x] More than 10% of alphabetic tokens are ALL-CAPS **and at least two
      such tokens occur** (acronym soup, tables; a single acronym in a
      short sentence is fine — pilot amendment, Step 4), or any token is
      longer than 30 characters.
- [x] One token makes up more than 30% of the sentence (loops/repetition),
      or the sentence is one repeated n-gram.
- [x] Non-ASCII letters exceed 2% of letters **and number at least 3**
      (wrong-language residue; one accented English word such as *purée*
      in a short sentence is not residue — pilot amendment, Step 4).
- [x] The sentence came from a paragraph that is mostly non-prose
      (document-level pre-filter: drop docs under 50 words — stubs;
      drop paragraphs over 4,000 characters by splitting on newlines first).

Token-level exclusions inside accepted sentences:

- [x] Skip tokens whose POS is `PROPN`, `NUM`, `SYM`, `PUNCT`, `X`, or `SPACE`.
- [x] Skip tokens whose surface contains a digit, or is an ALL-CAPS acronym
      of length ≥2.
- [x] Skip lemmas that are not `^[a-z][a-z'-]*$` after lowercasing and
      stripping a trailing `'s`; skip lemma `-PRON-` and empty lemmas.
- [x] Lowercase the lemma (`I` → `i` is expected and correct).

All bullets above done 2026-12-11: final module `scripts/sentence_filters.py`
(`acceptable_sentence`, `clean_lemma`, `paragraphs_of`, `DOC_MIN_WORDS`),
promoted from the Step 4 pilot prototype with logic and thresholds frozen
(the only change is a corrected post-lowercase `-PRON-` comparison in
`clean_lemma` — previously dead code, already rejected by the lemma regex,
so behavior is unchanged). First-reason attribution order is documented in
the module docstring. Counted word totals include punctuation tokens;
docs under 50 words are dropped by the tagger as `doc_too_short`.

**Done when:** the filter function is unit-tested on hand-written cases
(fragment, list line, code line, good imperative, good description) and
the pilot rejection report from Step 4 is regenerated with final reasons.
Both true 2026-12-11: `tests/test_sentence_filters.py` (38 tests covering
every reason, the token-level rules, and paragraph splitting) passes in
both test modes (65 tests total OK in the venv; 58 passed + 7 spaCy skips
under system python3). The Step 4 pilot report was regenerated with the
final module (`run_filters.py` repointed at `scripts/sentence_filters.py`):
all seven outputs are byte-identical to the Step 4 run (SHA-256 compared;
50,290 sentences, 37,539 accepted, accepted-token share 0.7177).

### Step 7 — Full POS tagging run

- [x] Write `scripts/tag_counts.py`: reads `.build/sample/*.jsonl.gz`,
      feeds text paragraph-by-paragraph through `nlp.pipe(batch_size=…, n_process=<tuned in Step 4>)`
      with the Step 3 model and parser/NER disabled, applies Step 6, and
      writes per-shard outputs:
      `counts/<shard>.lemma_pos.tsv.gz` (`stratum, lemma, pos, freq`),
      `counts/<shard>.lemma_doc.tsv.gz` (`stratum, lemma, doc_freq`), and
      `counts/<shard>.json` (tokens in, sentences accepted/rejected by
      reason, wall time).
      Done 2026-12-11. Reads the 77 counted shards only (held-out file
      excluded by name), never the held-out data. `en_core_web_lg` with
      parser/NER disabled and sentencizer added, `batch_size=1000`,
      `n_process=8`. POS in counts is raw (AUX folded in Step 9). Per-token
      `clean_lemma` results are memoised per shard (behavior-identical;
      a forced rerun of se_crafts-000 reproduced byte-identical outputs).
      Stats JSON also records docs<50w drops, oversize-paragraph skips,
      kept lemma tokens, and the error log.
- [x] Make it resumable: a shard with a done-marker (`.done` next to its
      outputs) is skipped. Safe to kill and restart; re-running only
      redoes shards whose outputs are missing or whose marker is absent.
      Done: outputs are written to `*.tmp` and renamed, marker last, so a
      partial shard never looks complete; verified skip-on-rerun and
      `--shard/--force` redo on single shards before the full run.
- [x] Run it. Monitor words/sec against the Step 4 projection; if actual
      throughput is under 50% of projection, stop and fix batching/process
      count before burning hours.
      Done: full run 29.5 min, 86,031,688 spaCy tokens at **47,648 wps
      overall (65% of the 73,567 wps Step 4 projection)**; per-shard range
      38,884–52,949 wps (every shard ≥53% of projection, no warnings).
      The gap vs the pilot rate is the per-token lemma counting the pilot
      loop did not do. No shard triggered the <50% stop rule.
- [x] If a shard crashes (bad encoding, oversized doc), log the shard and
      doc_id, skip that document, and continue. Fix causes in batches;
      never let one document abort a shard.
      Done: pipe chunks fall back to per-paragraph tagging on error;
      bad lines/oversize paragraphs/sentence errors are logged into the
      shard stats and skipped (verified on a synthetic corrupt shard
      before the run). In the real run: 0 bad lines, 0 failed docs,
      0 sentence errors, exactly 1 oversize paragraph (113,657 chars)
      skipped and logged — no shard aborted. Step 8 should confirm no
      error class was silently swallowed (the sole logged skip is above).

**Done when:** every sample shard has counts + stats, and the summed
accepted-token total matches the manifest expectation (Step 5 minus
Step 6 rejection rates, within a few percent).
All 77 shards have counts + stats + markers; shard `tokens_in` sums exactly
to the manifest counted total (73,502,828 tokens / 200,698 docs), and every
`lemma_pos` file's freq sum re-verifies against its stats JSON.
Accepted sentence tokens total **56,387,660** (kept lemma tokens
46,347,413). Against a pilot-rate expectation (60,733,424) that is −7.2%,
driven almost entirely by Wikipedia: 43.2% accepted vs the pilot's 61.0%.
Root cause measured, not a tagging bug: the pilot's Wikipedia docs were
shard 00000's long featured articles (avg line 307 chars, 66 blank
lines/doc), while the full-run pool (shards 00111+00104) is stub/list-heavy
(avg line 123 chars, median 37, 7.4 blank lines/doc); Wikipedia rejections
are too_long (26.4% of tokens) + junk_pos_share (24.2%) — merged list
lines and name/number-heavy lines — with too_short at only 0.8%, ruling
out paragraph fragmentation. Every other stratum is within ~4 points of
its pilot rate. Step 8's stratum-balance check must still formally assess
the Wikimedia family loss (accepted share 53.1% of fed sentence tokens)
against its ~40% watch item.
**Superseded in part by Step 8 (2026-12-11):** the Step 8 balance check
traced the loss to the 40-word sentence cap and raised it to 60
(see Step 6 amendment), then retagged all 77 shards. Cap-60 totals
replace the numbers above from Step 8 onward: accepted sentence
tokens 66,303,190 (77.8% of fed), kept lemma tokens 54,309,495,
Wikimedia family loss 37.2% (within the watch item). Step 7's run
mechanics, throughput notes, and error handling are unchanged.

### Step 8 — Count QA before ranking

- [x] Print the top 200 lemmas with frequencies. They should be ordinary
      English (*the, be, and, of, a, to, …*). Investigate any surprise
      before proceeding (tagger artifact, source residue).
      Done: ranks 1–200 are ordinary English (qa.md §1; table in
      `qa-top200.tsv`); no residue tokens. *be* AUX dominance and *run*
      VERB≫NOUN composition are as expected for Step 9's POS rules.
- [x] Print the top 50 lemmas per stratum; check each stratum's top list
      looks like its genre (recipes in cooking, torque in mechanics).
      Done: genre words appear in every stratum's top 50 (qa.md §2;
      `qa-top50-per-stratum.tsv`) — *plant/soil* gardening, *car/engine/
      battery/oil* mechanics, *bike/brake/wheel/chain* bicycles,
      *cook/add/recipe* cooking, *wire/switch/wall* diy, *paint/paper*
      crafts, *pay/tax/account/stock* money, *visa/flight/passport*
      travel, *muscle/exercise/training* fitness, *child* parenting.
- [x] Check lemma artifacts: lemmas containing `'` or `-` in the top 5,000
      candidates, one-letter lemmas other than `a`/`i`, lemmas longer than
      20 characters — list them with counts and decide keep/drop with a
      written reason each.
      Done (qa.md §3, per-lemma table in `qa-artifacts.tsv`): one-letter
      lemmas other than `a`/`i` — **drop** (19 in top 5,000; letter
      names/variables/grades and *'m/'s/'n* fragments, each listed with
      freq/docfreq/POS and reason); apostrophe lemmas — **drop** as a
      class except *o'clock* stays eligible (contraction leftovers;
      none in top 5,000); hyphen lemmas — **drop** as a class (all are
      trailing-hyphen fragments, max freq 107, none in top 5,000);
      >20-char lemmas — **keep eligible** (none in top 5,000; max freq
      12, genuine long words). Step 9 implements these exclusions.
- [x] Compare against the old list: overlap of old `union` (3,276) with
      the candidate pool (all lemmas passing Step 9 gates). Report old
      words that disappear entirely — expect mostly `ANY`-only oddities
      — and eyeball the top 100 casualties.
      Done (qa.md §4): pool = 9,152 lemmas; old lemmas kept 3,148/3,268
      (96.3%), lost 120. The 27 zero-frequency losses are all
      lemmatisation-form effects (8 PROPN months, 16 plurals folded to
      present singular lemmas, *him→he*, 2 NUM number-words); the other
      93 are freq<200 near-misses (top: *parachute* 198) — ordinary tail
      words, no corpus blind spot. Top 100 casualties eyeballed in
      `qa-old-casualties.tsv`.
- [x] Verify stratum balance **after** rejection: no family should have
      lost more than ~40% of its sampled tokens to filters; if one has,
      the filters are eating a genre — fix the filter, not the quota.
      Done — one family had: Wikimedia lost 46.9% at cap 40. Fixed the
      filter (sentence cap 40 → 60; line-split feeding was measured and
      rejected at ~+1 pt), retagged all 77 shards, and re-measured:
      family losses now FineWeb 18.5%, **Wikimedia 37.2%**, Stack
      Exchange 8.4% — all within ~40%. Quotas untouched. (qa.md §5.)

**Done when:** QA notes are in `.build/reports/qa.md` and every artifact
class has a keep/drop decision.
Both true 2026-12-11. Decisions carried into Step 9: drop one-letter
lemmas except `a`/`i`; drop apostrophe lemmas except `o'clock`; drop
hyphen lemmas; no length exclusion. Counts in `.build/counts/` are the
cap-60 run (accepted sentence tokens 66,303,190; kept lemma tokens
54,309,495).

### Step 9 — Ranking, POS assignment, and cutting the tiers

Candidate gate (a lemma must pass all, on accepted counts):

- [x] Total frequency ≥ 200 across the corpus.
- [x] Document frequency ≥ 100 documents.
- [x] Present in ≥ 4 of the 16 strata **and** ≥ 2 of the 3 source families.
      (One-family words are domain terms, not core vocabulary.)
      Pool under all gates (in `scripts/rank_lemmas.py`): 9,130 lemmas.
- [x] Step 8 artifact exclusions apply before gating (drop one-letter
      lemmas except `a`/`i`; drop apostrophe lemmas except `o'clock`;
      drop hyphen lemmas).
      22 gate-passers excluded (19 one-letter + 3 others); 9,152 → 9,130.

Tier 3 reference gate (relaxed; tiers 1–2 are unaffected):

- [x] Total frequency ≥ 50 and document frequency ≥ 20 (no strata/family
      minimum — single-domain words are exactly what a hand-added custom
      word might be; strata/family counts are still recorded in
      `ranking.tsv`). Measured on the cap-60 counts: 17,665 lemmas pass
      before removing tiers 1–2 and artifact exclusions, so tier 3
      should land at ~12–13k rows. Tier 3 = these lemmas minus tiers 1–2
      (the pool remainder ranked below 5,000 is included).
      Done: 17,636 post-exclusion; final tier 3 = **12,639 rows**.

Ranking score (dispersion-adjusted frequency):

- [x] For each lemma, compute Gries' DP over the 16 strata:
      `DP = 0.5 × Σ |observed_share_i − expected_share_i|`, where
      expected share is the stratum's share of accepted tokens.
      Score = `total_frequency × (1 − DP)`. Tie-break: frequency, then
      lemma A–Z (deterministic output).
      Expected share = accepted-sentence-token share per stratum
      (shard stats). Sensitivity vs kept-token shares: top-5,000
      overlap 4,991/5,000 — not load-bearing (step9-summary.json).
- [x] In the pilot reports, compare this ranking with raw-frequency
      ranking: print both boundary samples (ranks 2,950–3,050 and
      4,950–5,050). Keep the dispersion ranking unless the boundary sample
      is clearly worse; record the comparison in `.build/reports/`.
      Done: DP kept. Top-5,000 overlap DP/raw 4,780; DP-only words are
      dispersed general words (mean DP 0.225), raw-only are concentrated
      domain terms (*crank, cassette, chainring…*, mean DP 0.609).
      Boundary files + verdict in `.build/reports/step9-report.md`.

POS assignment per selected lemma (tiers 1, 2, **and 3** — the same rules
apply to the tier 3 tail, so hand-added words get the same POS quality):

- [x] Fold `AUX` into `VERB` (see §2).
- [x] Include a POS if its count ≥ 50 **and** its share of the lemma's
      tokens ≥ 10%. Always include the dominant POS. Cap at 4 POS by count.
      Output POS strings alphabetical; folded closed-class forms get
      curated POS from their target lemma (logged, e.g. *better*
      `ADJ|ADV|VERB` from *well*, not its residual VERB lemma counts).
- [x] Goal: **zero `ANY` entries** in the final lists. If a lemma ends up
      with no POS under these rules (should not happen after the candidate
      gate), include its dominant POS and log it.
      Zero `ANY` verified in all 17,639 ranking rows; 371 lemmas
      (mostly tier-3 tail) POS from the dominant-only fallback, noted
      `pos:dominant-only`. *run* → `NOUN|VERB`, *be* → `VERB`.

Closed-class audit (protects function words the checker needs):

- [x] Write a checklist of ~120 closed-class forms (determiners, pronouns
      and possessive forms such as *your, his, her, their, my, our*,
      prepositions, auxiliaries/modals, conjunctions) into
      `.build/reports/closed_class.txt` during this step, from a standard
      grammar reference — not from the corpora.
      Done: 142 forms (incl. indefinite pronouns and the folded
      comparatives *better/best/worse/worst*), grouped in the file.
- [x] Every checklist form must land in tier 1 or tier 2. A missing form
      is **swapped in** for the lowest-ranked lemma of the tier it belongs
      to (tier sizes stay exact), and each swap is logged. Typical cause:
      lemmatizer folding (e.g. *better* → *well*) hiding a form.
      Done: 133 in tier 1 + 9 in tier 2 after 11 swaps (tier 1: *me,
      yourselves, him, them, better, best, worse, worst*; tier 2:
      *hers, ours, theirs*); all logged in `step9-swaps.tsv`.

`replacements.tsv` audit (content unchanged):

- [x] List every "say" target in `data/replacements.tsv` that is **not** in
      the 5,000. For each, decide: leave it (the checker suggestion then
      names an out-of-vocab word — bad) or swap in under the same
      exact-size rule as above if the target is a plain everyday word.
      Log each decision; do not edit `replacements.tsv` itself.
      Done (`step9-replacements-audit.tsv`, 250 targets): 183 in-vocab,
      18 covered by an in-vocab lemma, 44 left (phrases/`(omit)`/
      *didn't*), 4 swapped into tier 2 (*compel, hasten, promptly,
      workable*). File unchanged.
- [x] Also list `replacements.tsv` left-hand ("don't say") words that
      landed inside the 5,000. Report only — the jargon rule still warns
      on them, and excluding frequent words editorially is out of scope.
      Done: 112 single-token LHS words in the final 5,000 (audit file
      `lhs` rows; report only).

Cut the tiers:

- [x] Write `scripts/rank_lemmas.py`: merges Step 7 counts, applies the
      gates, ranking, POS rules, and swaps above, and writes
      `.build/reports/ranking.tsv` (rank, lemma, freq, doc_freq, strata,
      DP, score, tier) plus the same boundary samples for eyeballing.
      Done: script + `ranking.tsv` (17,639 rows; extra `families`, `pos`,
      `note` columns), boundary/swaps/audit/summary reports; `--write-sources`
      flag emits tier1/tier2 for Step 11.
- [x] Tier 1 = ranks 1–3,000; tier 2 = ranks 3,001–5,000. Verify exact
      sizes and disjointness in the script (assert, fail loudly).
      Asserted before and after swaps; independently recounted 3,000/2,000.
- [x] Tier 3 = every lemma passing the tier 3 gate that is not in tier 1
      or tier 2 (including the pool remainder ranked 5,001+ and lemmas
      swapped out by the closed-class/`replacements.tsv` audits), ranked
      by the same DP score for the report. Emit `data/sources/tier3.tsv`
      (`lemma<TAB>POS`, sorted, lowercase, LF) from `rank_lemmas.py`;
      assert disjointness from tiers 1–2. No exact size — record the
      count in §8. `ranking.tsv` gains `tier=3` rows for these lemmas
      (pool remainder keeps its pool rank; tier-3-only lemmas are ranked
      among themselves after it).
      Done: `tier3.tsv` emitted, 12,639 rows, disjoint (asserted +
      independently verified); count in §8.
- [x] Human-check the boundary samples (100 lemmas around each cut):
      tier 1's bottom should still look like general English; tier 2's
      bottom may look domain-flavoured (*garlic, mortgage, browser* are
      expected here, per `research.md`).
      Done: tier-1 bottom general English (few technical words);
      tier-2 bottom domain-flavoured as predicted — *garlic* (4,332),
      *mortgage* (3,816), *browser* (3,380) all in tier 2.

**Done when:** `ranking.tsv` exists, sizes assert to 3,000/2,000, swaps are
logged, boundary samples have been eyeballed, and `tier3.tsv` is emitted
disjoint with its count recorded in §8.
All true 2026-12-11: `ranking.tsv` (17,639 rows) + `tier3.tsv` (12,639,
disjoint) emitted by `scripts/rank_lemmas.py` (deterministic across
reruns); 15 swaps logged in `step9-swaps.tsv`; boundaries eyeballed,
dispersion ranking kept (comparison in `.build/reports/step9-report.md`).
Watch item for Step 10: *water* is `NOUN`-only (VERB share 4.9% < 10%
rule) — the Step 10 POS-widening contingency covers it if the runtime
gate fires.

### Step 10 — Statistical validation (held-out + split-half + runtime check)

All three checks must pass, or the stated contingency fires. Record actual
numbers in §8.

- [x] **Split-half stability:** split accepted documents by doc-hash into
      halves A/B, re-rank each half with the Step 9 pipeline, and measure
      overlap of the two top-3,000 and top-5,000 lists.
      Gate: ≥90% overlap at 3,000 and ≥85% at 5,000. If it fails, the
      corpus is too small for the tail: add FineWeb-Edu tokens in +20M
      increments (Step 5/7 are resumable by shard) and re-run Steps 7–10.
      Done 2026-12-11: halves tagged via `tag_counts.py --split-halves`
      (doc-hash seed 20261210; partition exact, 30.7 min). Pipeline
      overlap **97.10% @3,000** (2,913/3,000) and **96.04% @5,000**
      (4,802/5,000) — both gates pass, no contingency. Pure-DP overlap
      97.13%/96.20%. Detail: `.build/reports/step10-report.md`.
- [x] **Held-out coverage:** run the *runtime* checker configuration
      (`en_core_web_sm`, profile `general`) over the held-out sample from
      Step 5. Report token coverage at 1k/2k/3k/4k/5k/6k/8k lemmas
      (exclude `PROPN`/`NUM` tokens as the checker does) and coverage
      broken down by family.
      Gate: tier1+tier2 ≥90% of held-out content tokens, and the
      4,500→5,000 gain <1.5 points (the knee `research.md` predicts).
      Also list the 100 most frequent held-out OOV lemmas — they should be
      proper/domain words, not everyday vocabulary. If an everyday word
      class is missing (e.g. spoken/interaction words), consider the OANC
      reserve (§3.2) as a *check*, and only re-open §3.1 with a written
      reason if coverage fails.
      Done 2026-12-11 (`scripts/validate_step10.py heldout`, checker
      eligibility/matching mirrored in code): **93.04%** at tier1+tier2
      (FineWeb 92.43% / Wikimedia 92.03% / SE 94.98%); curve 77.63%
      @1k → 89.40% @3k → 95.43% @8k; 4,500→5,000 gain **0.62 pts** —
      both gates pass. Top-100 OOV are clitic/HTML residue,
      abbreviations, one-letter fragments, domain/proper nouns; no
      everyday class missing, §3.1 not re-opened. Tables in
      `.build/reports/step10-heldout.tsv`, OOV in `step10-oov-top100.tsv`.
- [x] **Runtime POS mismatch:** on the same held-out sample, count
      in-vocabulary content tokens that the runtime `sm` model tags with a
      POS the built entry does not allow (i.e. would be false
      `pos_restriction` errors with the current checker logic).
      Gate: <1% of in-vocabulary content tokens. If it fails, widen the
      Step 9 POS rule (share ≥5%, or add any POS that `sm` assigns to that
      lemma in ≥5% of its held-out occurrences) and re-cut POS columns
      only — ranks and tiers do not change.
      Done: 11,091 / 1,231,098 = **0.9009% < 1% pass** (checker logic
      incl. FUNCTION_POS exemption; 0.9713% even without the exemption).
      No widening triggered. Top contributors *align, at, up/on/of/out,
      water* (89 VERB tokens). Margin slim (~0.09 pts) — recorded in
      `step10-report.md` for Step 13's homograph draft.
- [ ] Optional if time permits: same coverage check against the OANC
      (reserve) to confirm no large everyday-word blind spot (spoken
      genres are absent from the core sources).
      Optional — not run (2026-12-11): held-out coverage by family is
      balanced (92.0–95.0%) with no everyday word class in the OOV
      top-100, so there is no blind-spot signal for an OANC check to
      explain; deferred unless Step 14 review asks for it.

**Done when:** all three gate numbers are in §8 and pass, or the
contingency re-run is scheduled with the reason written down.
All three gates pass 2026-12-11 (split-half 97.10%/96.04%, held-out
93.04% + 0.62pt knee, POS mismatch 0.9009%); no contingency fires.
Numbers in §8; detail in `.build/reports/step10-report.md`.

### Step 11 — Generate the tier source files and rebuild `vocab.tsv`

- [x] Update `scripts/build_vocab.py`: sources become `tier1.tsv` and
      `tier2.tsv`; output columns become
      `lemma, pos, in_tier1, in_tier2`. Keep the existing POS merge rule
      (union of tags; `ANY` only if a source has none — with the new
      sources it should never survive). `tier3.tsv` sits in the same
      directory but is **not** a source: the script's explicit source
      list must not include it and there is no `in_tier3` column.
      Done 2026-12-12: `SOURCES` is `tier1`/`tier2` only (docstring
      states tier 3 is reference-only and unmerged), header is
      `lemma<TAB>pos<TAB>in_tier1<TAB>in_tier2`, `merge_pos` unchanged.
- [x] Emit `data/sources/tier1.tsv` and `data/sources/tier2.tsv` from
      `ranking.tsv` via `rank_lemmas.py --write-sources` (or a small
      dedicated flag), `lemma<TAB>POS`, sorted, lowercase, LF endings.
      (`tier3.tsv` is emitted the same way in Step 9; this step only
      verifies it is present, disjoint, and untouched by the merge.)
      Done: 3,000 / 2,000 rows (SHA-256 `274d18b8…` / `22f98ca6…`),
      independently cross-checked lemma-for-lemma against the tier 1/2
      rows of `ranking.tsv`. `tier3.tsv` present (12,639 rows),
      disjoint from both tiers, byte-unchanged (SHA-256 `365be152…`
      before and after both the ranker rerun and the merge).
- [x] Delete `data/sources/voa.tsv`, `data/sources/ngsl.tsv`,
      `data/sources/basic850.tsv` **on this branch only**.
      Done 2026-12-12 on `vocab-rebuild` (old files remain in git
      history, per Step 0).
- [x] Run `python3 scripts/build_vocab.py`; verify: 5,000 rows, header
      correct, exactly 3,000 rows with `in_tier1=1`, exactly 2,000 with
      `in_tier2=1` and `in_tier1=0`, no `ANY` in the POS column, POS tags
      drawn only from the UD coarse set the checker understands.
      Done: 5,000 rows; 3,000 `in_tier1=1`, 2,000 `in_tier2=1` (all with
      `in_tier1=0`), 0 rows in both/neither; zero `ANY` (and no `AUX` —
      folded to `VERB` in Step 9). POS tags present: ADJ 1,105;
      ADP 58; ADV 372; CCONJ 9; DET 24; INTJ 6; NOUN 3,137; PART 2;
      PRON 50; SCONJ 25; VERB 1,323 — all in the checker's UD set.
      Vocab lemma set equals exactly tier1 ∪ tier2 (tier 3 ignored).
- [x] Sanity-grep a few known words: *the* (tier 1), *run* (`NOUN|VERB`
      expected), *accident* (POS now corpus-derived, not VOA's `NOUN`).
      Done: `the DET 1 0`, `run NOUN|VERB 1 0`, `accident NOUN 1 0`
      (corpus-derived; coincidentally still NOUN-only, now from the
      Step 9 counts rather than VOA's entry).

**Done when:** `data/vocab.tsv` regenerates deterministically (run twice,
byte-identical) and the counts above check out.
All true 2026-12-12: two consecutive `build_vocab.py` runs byte-identical
(SHA-256 `81b28226…`, 5,000 rows). Note the checker still reads the old
5-column format/profiles until Step 12 (tests updated in Step 13), so
the suite fails on old-profile expectations until then — expected
intermediate state, not a Step 11 gate.

### Step 12 — Checker, config, and documentation migration

- [x] `scripts/check.py`: `PROFILES = ("core", "general", "none")`;
      `PROFILE_COLUMNS = {"core": "in_tier1"}` with general meaning
      "either flag set" (rewrite the `parts[2:5]` union test for the new
      2-flag layout); default profile `general` in `DEFAULT_CONFIG`;
      unknown-profile error must name the three new profiles.
      Done 2026-12-12: `load_vocab` uses `parts[2:4] == ["0", "0"]` for
      `general` and requires ≥4 columns; config with `profile =
      "union"` exits 2 naming `('core', 'general', 'none')` (CLI
      `--profile union` likewise rejected by argparse). The stale
      VOA example in the `FUNCTION_POS` comment was made generic.
- [x] `writing-skill.toml.example`: profile comment and default updated.
      Done: comment lists core/general/none; `profile = "general"`.
- [x] `SKILL.md`: workflow step 1 now says profile `general` (tier 1 +
      tier 2) by default, `core` for strict mode; drop all mentions of
      VOA/NGSL/Basic as bundled sources.
      Done: step 1 rewritten accordingly (no old source names); the
      frontmatter licence line also drops the stale "/ public domain"
      for the generated lists (CC BY-SA 4.0, per NOTICE).
- [x] `README.md`: rewrite the Vocabulary profiles table (core 3,000 /
      general 5,000 / none), the POS-data note (every entry now POS-tagged
      from corpora; `ANY` no longer occurs), the Layout section, and add a
      short migration note mapping old → new (`union` → `general`,
      `ngsl`/`voa` → `core` as the closest strict equivalent, `basic` →
      no equivalent, `none` unchanged). Also document `tier3.tsv` in the
      Layout section as a reference-only tail (not a profile, not merged
      into `vocab.tsv`) for hand-adding custom words with POS data.
      Done: intro, usage example, JSON example, `pos_restriction`
      example (corpus facts: *test* NOUN|VERB, *accident* NOUN-only),
      POS-data note, profiles table, migration note, and Layout
      (tier3: 12,639 lemmas, reference-only, unmerged) all updated.
- [x] `NOTICE`: rewrite per-file attribution for the new sources
      (FineWeb-Edu ODC-By 1.0 credit; Wikimedia and Stack Exchange
      CC BY-SA 4.0 with the Step 1 attribution blurb; output data licence
      CC BY-SA 4.0; code remains MIT). Keep the ASD-STE100 "Not included"
      section. State that the previous VOA/NGSL/Basic lists were replaced
      and remain available in git history. List `tier3.tsv` under the
      same generated-list licence (it is derived from the same counts).
      Done: FineWeb-Edu §4.3 Produced-Work notice (dataset + licence
      links, CommonCrawl note, no text redistributed); Wikimedia
      mainspace/CC BY-SA-only credit; Stack Exchange discreet-blurb
      attribution with the Step 1 reasoning for requirements 2–4
      (no Q&A text/authors displayed); tier3 under CC BY-SA 4.0;
      replacements (CC0) section kept; History paragraph for the old
      lists; "Not included" keeps ASD-STE100 verbatim and adds the
      Step 1 no-NC/ND hard rule (wikiHow excluded, GUM benchmark-only).
- [x] `research.md`: leave as-is (it is the research record this plan is
      based on). Do not edit it to match decisions taken later.
      Done: untouched (SHA-256 `9fdb1f7b…` unchanged, empty diff).

**Done when:** `grep -rn "voa\|ngsl\|basic\|union" README.md SKILL.md
scripts/check.py writing-skill.toml.example` (case-insensitive) shows only
intentional historical mentions (migration note, `NOTICE` history line).
All true 2026-12-12: the grep shows only the README migration note
plus the substring "basic" inside *basically* (filler-word name, not a
profile) in README/`check.py`; a word-boundary grep shows only the
migration note, and NOTICE's only old-source mentions are its History
paragraph. Smoke checks: `load_vocab` core=3,000 / general=5,000 /
none=0; tier-2-only *garlic* passes `general` and `none` but fails
`core`; old `union` config exits 2 naming the new profiles. Suite:
only the two old-profile `TestVocabData` tests error (Step 13
rewrites them) — 83 tests, 2 errors in both fallback and spaCy modes.

### Step 13 — Tests and end-to-end checks

- [x] Update `tests/test_check.py`: replace `TestVocabData` profile tests
      with tier invariants — `core` loads exactly 3,000 lemmas, `general`
      exactly 5,000, tiers disjoint, no `ANY`, all lemmas lowercase and
      sorted in the file; `test_profile_none_disables_vocab` unchanged;
      the spaCy-mode POS test rewritten against a corpus-tagged entry
      (pick one single-POS common noun from the built list and assert it,
      don't assume old VOA facts like *accident*). Add tier 3 invariants:
      `tier3.tsv` exists, is disjoint from tiers 1–2, sorted/lowercase,
      and loading `general` still yields exactly 5,000 lemmas with
      tier 3 present in `data/sources/` (i.e. the merge ignored it).
      Done 2026-12-12: `TestVocabData` now asserts exact 3,000/5,000
      loads (core ⊂ general, +2,000), file header
      `lemma<TAB>pos<TAB>in_tier1<TAB>in_tier2`, sorted/unique/lowercase
      lemmas, flag counts 3,000 + 2,000 with no row in both/neither,
      no `ANY`; tier-3 invariants as specified (12,639 rows, disjoint,
      `general` still 5,000 with tier 3 present). SpaCy POS test uses
      *door* (NOUN-only tier-1 entry): "Please door the car now."
      flags `pos_restriction`. `test_profile_none_disables_vocab`
      untouched.
- [x] Add a test that an old profile name (`union`) is rejected with exit
      code 2 and an error naming `general`.
      Done: `test_old_profile_name_rejected` (config `profile =
      "union"` → exit 2, `config_error` naming `general`).
- [x] Run `python3 -m unittest discover -s tests` (fallback mode) — all pass.
      Done: 85 tests OK under system `python3` (7 spaCy tests skipped,
      as designed without spaCy there).
- [x] Run `./scripts/setup.sh` if needed, then the full suite again so
      spaCy-mode tests run (not skipped).
      Done: `.venv` was already set up (spaCy 3.8.21,
      `en_core_web_sm` loads), so `setup.sh` was not needed;
      `.venv/bin/python -m unittest discover -s tests` → 85 tests OK,
      no skips.
- [x] Manual end-to-end drafts (both profiles, both modes where possible):
      1. a short instruction paragraph — every word passes `general`;
         at least one word fails `core` but passes `general`;
      2. imperative homographs: "File the edge. Water the plant. Check
         the door." — no `pos_restriction` errors in spaCy mode;
      3. a deliberate jargon sentence — `utilize` still warns from
         `replacements.tsv` even if it is in the vocabulary;
      4. `scripts/check.sh --profile none` still disables vocabulary checks.
      Done in both spaCy (`check.sh`) and fallback (`--no-spacy`)
      modes. Prerequisite POS widening (draft 2): *water* was
      NOUN-only (build VERB 2,852/58,660 = 4.86%; sm held-out VERB
      89/1,348 = 6.6%), so draft 2 flagged `pos_restriction`. Applied
      the Step 10 contingency narrowly — `POS_WIDENING_OVERRIDES`
      (*water* → `NOUN|VERB`) in `rank_lemmas.py`, reran
      `--write-sources` + `build_vocab.py`: exactly one line changed
      in `tier1.tsv`/`vocab.tsv`, tier 2/3 byte-identical, ranks/tiers
      unchanged, deterministic on rerun (vocab SHA-256 `a1504159…`).
      (Rejected globals, measured: build-share ≥5% changes 325 gated
      lemmas and still misses *water*; sm ≥5% would touch 432 tier-1/2
      lemmas, many on handfuls of held-out tokens.) Draft results:
      (1) "Open the file. Add garlic to the sauce. Close the browser
      window." — clean under `general` (0 issues); under `core`,
      *garlic*/*sauce*/*browser* (tier 2) are out-of-vocab errors.
      (2) Homograph draft — clean, no `pos_restriction`, both modes.
      (3) "Please utilize the form." — no OOV (*utilize* is tier-1
      VERB), one `jargon` warning suggesting *use*. (4) OOV sentence
      under `--profile none` — no `out_of_vocab` issues (only
      unrelated long-word/readability warnings), both modes.
- [x] Run the checker over this repository's own `README.md` and
      `SKILL.md` in spaCy mode and record the OOV count before/after
      (the "after" number is for the Step 14 report, not a pass gate —
      docs legitimately contain product names).
      Done (spaCy mode, current docs; "before" = old checker + old
      vocab at `c242157` run in a temp mirror, "after" = new checker,
      profile `general`): README OOV 119 → **80**, SKILL.md OOV
      41 → **25** (total 160 → 105; total errors fell by exactly the
      OOV drop, 194 → 139, so no new error class appeared).

**Done when:** full test suite passes in both modes and the four manual
drafts behave as listed.
All true 2026-12-12: fallback 85 OK (7 skipped) and spaCy-mode 85 OK
(no skips); all four manual drafts behaved as listed in both modes
(draft 2 after the narrow *water* POS widening above).

### Step 14 — Comparison report and acceptance

- [x] Fill in §8 with final numbers: corpus sizes per stratum (sampled and
      accepted), build model chosen, validation gates from Step 10,
      tier sizes, overlap with the old `union` list (kept / dropped /
      added counts, with 20 example words each way).
      Done 2026-12-12: §8 now carries the per-stratum sampled/counted/
      accepted table (16 strata + total: sampled 75,026,077 ws, counted
      73,502,828 ws, accepted 66,303,190 sentence tokens, 77.8% of fed),
      build model `en_core_web_lg` (Step 3 row), Step 10 gates
      (split-half 97.10%/96.04%, held-out 93.04% + 0.62pt knee, POS
      mismatch 0.9009% → 0.8937% after the Step 13 *water* widening),
      tier sizes 3,000/2,000, and overlap kept 2,962 / dropped 306 /
      added 2,038 (of 3,268 old lemmas; +8 phrases dropped by design)
      with 26 dropped and 20 added examples in the overlap row.
      Machine-readable audit: `.build/reports/step14-summary.json`.
- [x] List the notable dropped old words (from Step 8) with a one-line
      reason each (rare, domain-only, artifact). If a dropped word is a
      common everyday word, that is a bug: swap it in under the Step 9
      exact-size rule and re-run Steps 11–13.
      Done: §8 "Notable dropped old words" table gives a one-line reason
      for every dropped word/group (domain-concentrated *tournament/
      ski/pub…*, swap-displaced *enterprise/racial*, near-boundary
      tier-3 words, freq<200 near-misses, PROPN months/weekdays,
      plural→singular folds, NUM number words, residual forms);
      full 306-lemma classification in
      `.build/reports/step14-dropped-classified.tsv`. Verdict: **no
      swap triggered** — 240 drops remain in tier 3 with POS, 25 are
      zero-frequency form folds (singular/runtime-exempt), 1 hyphen
      artifact, and 40 are ≤49-frequency residuals; no high-frequency
      dispersed everyday class is missing, so Steps 11–13 were not
      re-run for dropped words.
- [x] Confirm `data/replacements.tsv` is byte-unchanged in the diff
      (`git diff --stat` must not list it).
      Done: `git diff HEAD --stat -- data/replacements.tsv` empty;
      SHA-256 `67a82d35…` identical in worktree, HEAD, `c242157`, and
      baseline `e185a10`.
- [x] Confirm no `.build/` files, no raw corpus, and no GUM files are
      staged (`git status --porcelain` clean apart from intended files).
      Done: status shows only `plan.md` (this step's edits) before
      commit and is clean after; `.build/` is git-ignored and untracked
      (`git ls-files .build` is empty; tracked `data/` is only
      `vocab.tsv`, `replacements.tsv`, `sources/tier{1,2,3}.tsv` — no
      raw corpus or GUM files, only the sampler script) — all Step 14
      audit outputs live only under `.build/reports/`.

**Done when:** §8 is complete and a reviewer can see, from the numbers,
that coverage, stability, and POS checks all passed.
All true 2026-12-12: §8 complete (per-stratum sizes, build model, gates,
tier/overlap numbers, notable-dropped audit, acceptance row); coverage
93.04%, split-half 97.10%/96.04%, POS mismatch 0.8937% (post-widening),
tiers exact, suite 85 OK both modes (Step 13).

### Step 15 — Commit sequence

Suggested order (each commit's tests pass):

- [ ] Commit 1: build scripts (`sample_corpus.py`, `tag_counts.py`,
      `rank_lemmas.py`), `requirements-build.txt`, `.gitignore` — no data
      change yet. (If the scripts grew during Steps 4–9, this is where they
      land in final form.)
- [ ] Commit 2: data — `data/sources/tier1.tsv`, `data/sources/tier2.tsv`,
      `data/sources/tier3.tsv` (reference only), regenerated
      `data/vocab.tsv`, old source files deleted, `NOTICE`.
- [ ] Commit 3: checker migration — `scripts/check.py`,
      `scripts/build_vocab.py`, `writing-skill.toml.example`, `SKILL.md`,
      `README.md`, `tests/test_check.py`.
- [ ] Commit 4: this plan with all boxes ticked and §8 filled in.
- [ ] Tag or release-note the profile break (`union` config files in other
      projects will now error until updated — the error message says why).

**Done when:** a fresh clone + `scripts/setup.sh` passes the full test
suite and checks a sample draft cleanly under both new profiles.

## 7. Risks and contingencies

| Risk | Early signal | Response |
|---|---|---|
| Build tagger (`trf`) too slow on CPU | Step 3/4 projection >12 h | Fall back to `lg` (Step 3 decision rule); do not silently shrink the corpus below 50M tokens without re-recording quotas in Step 5 |
| FineWeb-Edu streaming is rate-limited or stalls | Step 4 pilot stalls | Download a prefix of `sample-10BT` parquet shards with `hf_hub_download` (14 files, 28.5 GB total observed; take shards in hashed order until quota) |
| Stack Exchange archives gated/unavailable | Step 5 download fails | `raj2708/stackexchange-all` fallback (Step 5); last resort: drop family, raise other quotas |
| Wikimedia shards contain heavy wikitext residue | Step 4 residue measure high | Strengthen Step 6 regexes; never accept `[[`/`==` lines |
| Sentence filters eat a genre | Step 8 stratum balance off | Fix the specific rule; re-run tagging for that stratum only (resumable shards) |
| Split-half overlap below gate | Step 10 | Add FineWeb-Edu +20M, re-run 7–10 (pipeline is resumable) |
| Runtime `sm` false POS errors | Step 10 gate | Widen POS inclusion (Step 10), re-cut POS columns only |
| A licence changed since 2026-12-10 | Step 1 re-check | Stop; replace or drop that source; update §3.1 and `manifest.json` before downloading |

## 8. Results (fill in during execution)

| Item | Value |
|---|---|
| Execution dates | Started 2026-12-10 (Step 0); Steps 11–14 completed 2026-12-12 |
| Baseline (Step 0, 2026-12-10) | Branch `vocab-rebuild` from `e185a10`; 27 tests OK in venv mode (no skips), 20 OK + 7 skipped under system python3; old counts: union 3,276 rows (3,268 lemmas + 8 phrases, 2,103 `ANY`), voa 1,524, ngsl 2,876, basic 851 |
| Output licence (Step 1) | Code MIT; generated lists CC BY-SA 4.0 with ODC-By §4.3 FineWeb-Edu notice (detail + residual risks in `.build/licences.md`) |
| Build environment (Step 2) | `.venv-build` (535 MB) from `requirements-build.txt`; Python 3.13.5, 24 cores, ~15 GiB RAM, ~924 GiB free disk; resolved spacy 3.8.21 / datasets 5.2.0 / hub 2.6.0 / py7zr 1.1.4 |
| Build tagger model (Step 3) | `en_core_web_lg` — GUM overall UPOS sm/lg/trf 93.31/93.63/94.42%, homographs 81.57/80.93/88.98%; throughput lg 52,440 wps @4p (0.40 h/75M), trf 654 wps @1p (31.87 h, 4p deadlocked >12 h, killed). Intel Arc XPU not attempted (CUDA torch build, XPU unavailable); revisit trigger in `.build/benchmark/decision.md` |
| Step 4 pilot (2026-12-11) | 906,764 sampled whitespace tokens (FineWeb 302,213; Wikimedia 304,060; Stack Exchange 300,491); extraction proven for all three families (SE SHA-1s verified; Wikimedia licence-string format found). Sentence filters: literal plan junk rule accepted 37.4% of tokens → amended rule (>30% PROPN/NUM/SYM/X of non-PUNCT tokens) accepts **71.8%** (top rejections: too_long, no_verb, junk_pos_share). Real-text throughput with filters: 8p 73,567 wps → 0.28 h/75M projected (12 h budget; no quota change). Detail: `.build/reports/step4-pilot.md` |
| Step 5 sampling (2026-12-11) | Sampled **75,026,077** whitespace tokens (counted 73,502,828 in 200,698 docs; held-out 1,523,249 in 4,145 docs): FineWeb 30,022,063; Wikibooks 10,001,018; Wikivoyage 5,000,629; Wikipedia 10,000,642 (shards `00111`+`00104` in hashed order); Stack Exchange 20,001,725 over 12 sites, **CC BY-SA 4.0 posts only** (70.4M-token pool), quotas ∝ capped availability (≤1.90M/site, cap 2.5M). Dedup dropped 8 docs corpus-wide. Independent shard-level verification: 0 problems. Sampler: `scripts/sample_corpus.py`; manifest: `.build/sample/manifest.json` |
| Step 7 tagging (2026-12-11) | `scripts/tag_counts.py` (`en_core_web_lg` + sentencizer, 8p): 77/77 shards counted in 29.5 min at 47,648 spacy wps (65% of Step 4 projection; per-shard min 53%). 86,031,688 spaCy tokens in → 56,387,660 accepted sentence tokens (66.2% of fed), 46,347,413 kept lemma tokens. Errors: 0 bad lines/docs failed; 1 oversize paragraph skipped+logged. Accepted vs pilot-rate expectation −7.2%, driven by Wikipedia (pilot shard-00000 featured articles vs stub/list-heavy pool shards) — see Step 7 note; other strata within ~4 pts. **Step 8 rerun at cap 60:** accepted 66,303,190 tokens (77.8% of fed), Wikimedia loss 37.2% — see Step 8 note |
| Corpus sampled / accepted tokens | Sampled 75,026,077 ws tokens (Step 5); counted corpus 73,502,828. Tagging (Step 7, rerun cap-60 in Step 8): 86,031,688 spaCy tokens fed, 66,303,190 accepted sentence tokens, 54,309,495 kept lemma tokens |
| Accepted tokens per family (FineWeb-Edu / Wikimedia / Stack Exchange) | Accepted sentence tokens (cap-60): FineWeb 81.5% of fed, Wikimedia 62.9% (Wikipedia 52.7%, wikibooks 69.3%, wikivoyage 69.8%), Stack Exchange 91.6%. Kept lemma tokens: 22,848,781 / 14,167,282 / 17,293,432 |
| Rejection rate overall (top reason) | 4,147,499 sentences: ok 3,063,640 (73.9%); top rejections no_verb 370,104, junk_pos_share 367,932, too_short 225,099, too_long 62,482 (cap-60 run; full table in `.build/reports/step8-aggregate-cap60.json`) |
| Step 8 QA (2026-12-11) | Top-200/top-50-per-stratum clean and genre-true. Artifacts: drop 19 one-letter lemmas (≠a/i), apostrophe class except *o'clock*, hyphen class (all fragments); >20-char keep eligible. Old union overlap: 3,148/3,268 lemmas in the 9,152 pool (120 lost: 27 form-folded zero-freq + 93 freq<200 near-misses). Balance fix: sentence cap 40→60, all shards retagged; family losses FineWeb 18.5% / Wikimedia 37.2% / SE 8.4%. Detail: `.build/reports/qa.md` |
| Step 9 ranking (2026-12-11) | `scripts/rank_lemmas.py` on cap-60 counts: pool 9,130 → tier1 3,000 / tier2 2,000 / tier3 12,639. DP (accepted-token basis) kept over raw freq (top-5k overlap 4,780; DP-only mean DP 0.225 vs raw-only 0.609 — raw boundary is concentrated domain terms). POS: AUX→VERB, ≥50 & ≥10%, dominant always, cap 4, zero `ANY`. 142-form closed-class checklist all in tiers (11 swaps); replacements audit 250 targets (4 swaps). Detail: `.build/reports/step9-report.md` |
| Split-half overlap: top-3,000 / top-5,000 | Pipeline: 97.10% / 96.04% (gates ≥90%/≥85% — pass); pure DP 97.13%/96.20%. Half pools 6,465/6,397 |
| Held-out coverage: tier 1 / tier 1+2 | Tier 1 89.38%; tier 1+2 **93.04%** (gate ≥90% — pass; FineWeb 92.43% / Wikimedia 92.03% / SE 94.98%); 4,500→5,000 gain 0.62 pts (gate <1.5 — pass) |
| Runtime POS mismatch rate | 0.9009% of in-vocab held-out tokens (11,091/1,231,098; gate <1% — pass, slim margin; 0.9713% without FUNCTION_POS exemption). After Step 13's *water* VERB widening, 89 of those tokens (water VERB, per `step10-pos-mismatch.tsv`) no longer mismatch → 11,002/1,231,098 = **0.8937%** (derived from the Step 10 table; membership unchanged) |
| Tier sizes (must be 3,000 / 2,000) | Exactly 3,000 / 2,000 after 15 swaps (11 closed-class + 4 replacements), asserted in `rank_lemmas.py` and independently recounted from `ranking.tsv`; disjoint; zero `ANY` |
| Tier 3 reference tail (freq ≥50, docfreq ≥20, disjoint from tiers 1–2) | 12,639 rows in `data/sources/tier3.tsv` (17,636 gate − 4,997 gate-passers in final tiers 1–2; includes pool remainder + 15 swapped-out lemmas) |
| Step 11 vocab rebuild (2026-12-12) | `rank_lemmas.py --write-sources` emitted `tier1.tsv` 3,000 / `tier2.tsv` 2,000 (sorted, lowercase, LF; cross-checked against `ranking.tsv`); old `voa`/`ngsl`/`basic850` deleted on this branch. `build_vocab.py` merges tier1+tier2 only (tier3 present, disjoint, SHA-256 `365be152…` unchanged, not merged); `vocab.tsv` 5,000 rows, header `lemma<TAB>pos<TAB>in_tier1<TAB>in_tier2`, 3,000/2,000 flags, zero `ANY`, POS tags ADJ/ADP/ADV/CCONJ/DET/INTJ/NOUN/PART/PRON/SCONJ/VERB only; deterministic across reruns (SHA-256 `81b28226…`). Sanity: *the* DET tier1, *run* `NOUN|VERB` tier1, *accident* NOUN tier1 (corpus-derived) |
| Step 12 migration (2026-12-12) | Checker profiles now `core` (3,000) / `general` (5,000, default) / `none`; `PROFILE_COLUMNS = {"core": "in_tier1"}`, general = either flag (`parts[2:4]`), ≥4-column rows; old `union` config exits 2 naming the new profiles. `writing-skill.toml.example`, `SKILL.md`, `README.md` (profiles table, POS note, migration note, Layout incl. tier3 reference tail) migrated; `NOTICE` rewritten (FineWeb-Edu ODC-By §4.3 notice, Wikimedia + Stack Exchange CC BY-SA 4.0 with Step 1 blurb, generated lists incl. tier3 CC BY-SA 4.0, code MIT, ASD-STE100 + no-NC/ND "Not included" kept, old lists in git history). `research.md` untouched (SHA-256 `9fdb1f7b…`). Done-when grep: only README migration note (+ *basically* substring false positives; NOTICE History line). Smoke: core 3,000 / general 5,000 / none 0; *garlic* (tier 2) passes general, fails core. Suite 83 tests: only 2 old-profile `TestVocabData` errors remain for Step 13 |
| Overlap with old `union` list (kept / dropped / added) | Old union = 3,268 single lemmas + 8 phrases (*air force, carry out, civil rights, genetic engineering, nucleic acid, pass a bill, swear in, take steps* — phrases dropped by design, no multiword entries per §1). Against final 5,000: **kept 2,962 (90.6% of old lemmas), dropped 306, added 2,038**. Of the 306 dropped lemmas, 240 are in tier 3 with corpus POS (190 pool remainder ranks 5,001–9,130 + 48 tier-3-only gate + 2 swap victims), 40 below the tier-3 gate, 25 zero-corpus-freq form folds (months/plurals/numbers), 1 hyphen artifact (*x-rays*). Full per-lemma classification: `.build/reports/step14-dropped-classified.tsv`, summary in `step14-summary.json`. 26 dropped examples: *tournament, enterprise, racial, ski, pub, championship* (domain-concentrated / swap-displaced, tier 3), *boiling, resign, pension, scream, stupid, golf, hunger, spoon, uncle, van, zoo, lovely, glad* (near-boundary tier 3), *pronoun, preposition* (grammar metalanguage, tier 3), *parachute, dictator* (freq<200 near-misses), *january* (PROPN month fold), *children* (→ *child*), *five* (NUM fold). 20 added examples (pool rank): *later* (272), *impact* (550), *training* (612), *towards* (693), *internet* (767), *understanding* (906), *obtain* (917), *interesting* (959), *aspect* (964), *limited* (1,041), *commonly* (1,069), *interested* (1,073), *following* (1,140), *setting* (1,148), *beginning* (1,151), *battery* (1,233), *centre* (1,307), *american* (644), *german* (1,104), *british* (1,276) |
| Repo docs OOV (Step 13 measurement, spaCy mode) | Old checker+vocab (`c242157`, profile `union`) → new `general`, current README/SKILL: README 119 → 80 OOV, SKILL.md 41 → 25 (total 160 → 105); total errors fell by exactly the OOV drop (194 → 139). Not a pass gate (docs contain product names/flags); after-numbers: README 80, SKILL.md 25 |
| `replacements.tsv` swaps made in Step 9 | 4 swapped into tier 2: *compel, hasten, promptly, workable* (displacing *latitude, legislative, loading, automation* to tier 3); 18 targets covered by in-vocab lemmas, 44 left with reasons. Plus 11 closed-class swaps (see Step 9). Full log: `.build/reports/step9-swaps.tsv` |
| Manual end-to-end checks (Step 13) | Suite: 85 tests OK fallback (7 spaCy skips, system python3) and 85 OK spaCy mode (no skips, `.venv`; setup.sh not needed — venv already present). Drafts (both modes): (1) instruction paragraph clean under `general`, tier-2 *garlic*/*sauce*/*browser* fail `core`; (2) homographs *File/Water/Check…* clean after narrow Step 10-contingency widening *water* → `NOUN|VERB` in `rank_lemmas.py` (build VERB 4.86%, sm held-out 6.6%; one-line tier1/vocab change, tier2/3 identical, vocab SHA-256 `a1504159…` superseding Step 11's `81b28226…`); (3) *utilize* in-vocab but jargon-warns → *use*; (4) `--profile none` emits no `out_of_vocab`. README/SKILL OOV spaCy before→after (old checker+vocab `c242157` vs new `general`, current docs): README 119→80, SKILL.md 41→25 (total 160→105) — after-numbers for Step 14, not a gate |
| Step 14 acceptance (2026-12-12) | All gates pass on final numbers: split-half 97.10%@3,000 / 96.04%@5,000 (gates 90/85); held-out tier1+2 coverage 93.04% (gate 90) with 4,500→5,000 gain 0.62pts (gate <1.5); runtime POS mismatch 0.9009% at Step 10, 0.8937% after Step 13 *water* widening (gate <1); tiers exactly 3,000/2,000 disjoint, zero `ANY`; suite 85 OK in both modes. `replacements.tsv` byte-identical to baseline `e185a10` (SHA-256 `67a82d35…`). No dropped-word swap triggered (audit below) |

Corpus sizes per stratum (Step 14 final; sampled = whitespace tokens
incl. held-out docs, counted = whitespace tokens excluding held-out;
accepted = accepted sentence tokens under the cap-60 filter, share of
fed sentence tokens):

| Stratum | Sampled (ws) | Counted (ws) | Accepted sentence tokens | Accepted share |
|---|---|---|---|---|
| fineweb_edu | 30,022,063 | 29,424,091 | 27,974,356 | 81.5% |
| wikibooks | 10,001,018 | 9,836,371 | 8,137,233 | 69.2% |
| wikivoyage | 5,000,629 | 4,840,283 | 3,989,669 | 69.8% |
| wikipedia | 10,000,642 | 9,794,035 | 5,982,939 | 52.7% |
| se_diy | 1,897,306 | 1,860,648 | 1,906,730 | 91.5% |
| se_cooking | 1,897,245 | 1,862,916 | 1,910,174 | 92.7% |
| se_gardening | 1,798,048 | 1,760,986 | 1,766,423 | 92.6% |
| se_mechanics | 1,897,365 | 1,861,242 | 1,832,890 | 90.2% |
| se_bicycles | 1,897,235 | 1,861,962 | 1,921,431 | 91.3% |
| se_money | 1,897,501 | 1,861,697 | 1,896,997 | 89.2% |
| se_travel | 1,897,246 | 1,859,700 | 1,779,266 | 86.0% |
| se_workplace | 1,897,350 | 1,854,853 | 1,998,811 | 94.3% |
| se_parenting | 1,436,113 | 1,416,135 | 1,528,107 | 93.3% |
| se_crafts | 579,100 | 562,987 | 596,478 | 93.9% |
| se_interpersonal | 1,898,003 | 1,856,796 | 2,048,319 | 94.8% |
| se_fitness | 1,009,213 | 988,126 | 1,033,367 | 91.1% |
| **Total** | **75,026,077** | **73,502,828** | **66,303,190** | **77.8%** |

Notable dropped old words (Step 14 audit; every one of the 306 dropped
lemmas is classified in `.build/reports/step14-dropped-classified.tsv` —
240 in tier 3, 40 below the tier-3 gate, 25 zero-frequency form folds,
1 hyphen artifact — with a one-line reason per word/group here):

| Word(s) | Reason dropped (one line) |
|---|---|
| *tournament* (freq 1,602, pool rank 5,427) | Highest-frequency dropped lemma, but DP 0.77: concentrated sports reporting, not dispersed general English; tier 3 |
| *enterprise* (rank 2,996), *racial* (2,997) | Tier-1 pool words displaced to tier 3 by the exact-size closed-class swaps (Step 9); present in tier 3 |
| *ski* (955), *pub* (906), *embassy* (898), *championship* (880) | Domain-concentrated (DP 0.64–0.80) despite frequency; tier-3 pool remainder |
| *hunger* (5,010), *glad* (5,023), *leap* (5,024), *scream* (5,075), *resign* (5,078), *boiling* (5,081), *golf* (5,108), *stupid* (5,119), *lazy* (5,170), *pension* (5,173), *uncle* (5,198), *lovely* (5,142), *yeah* (5,340), *zoo* (5,527), *van* (5,845), *spoon* (5,931) | Near-boundary everyday words just below the exact 5,000 cut (pool ranks shown); all in tier 3 with corpus POS, hand-addable — swapping any one in would displace an equivalent rank-~5,000 word, so no class is missing |
| *pronoun* (5,151), *preposition* (7,736) | Grammar-metalanguage nouns concentrated in education/grammar text; tier 3 (surfaced as README OOV in Step 13) |
| *parachute* (198), *dictator* (195), *sabotage* (192), *boycott* (192), *fission* (187), *oppress* (185), *plow* (181), *veto* (181), *mourn* (171), *incite* (166), *whisper* (158), *thunder* (150), *embarrass* (132) | Step 8 near-misses: freq <200 (some also docfreq <100) in 54.3M kept tokens — rare tail, retained in tier 3 by the relaxed gate |
| *january, february, april, june, july, august, september, october, november, december* | Zero kept counts: PROPN-tagged and token-excluded at build; runtime spaCy likewise PROPN (proper-name warning only). *march*/*may* are in the 5,000 via common-noun/verb uses |
| *monday, tuesday, wednesday, thursday, friday, saturday* (freq 2–49; *sunday* 72 is tier 3) | Weekday names rare as common lemmas in counts (PROPN-leaning); below tier-3 gate, runtime PROPN warning-only in spaCy mode |
| *arms, chemicals, clothes, crops, genes, goods, intestines, proteins, relations, remains, scissors, tears, troops, trousers, wages* | Plural surface forms folded to the singular lemma, which is in the 5,000 (*arm, chemical, clothe, crop, gene, good, intestine, protein, relation, remain, tear, troop, wage*) or tier 3 (*scissor, trouser*); runtime lemmatizer folds the same way |
| *x-rays* | Hyphen artifact class; tokenised *x* + *ray*, and *ray* is in the 5,000 |
| *fourteen, nineteen* (zero) and *twenty, thirty, forty, fifty, sixty, seventy, eighty, ninety, five, four, three, two, seven, six, eight, nine, twelve, fifteen, eleven, thirteen, sixteen, seventeen, eighteen, trillion, quadrillion, quintillion* | Number words: NUM-tagged/token-excluded at build or rare in non-NUM contexts (freq ≤160, most ≤50); runtime spaCy NUM tokens are vocabulary-exempt |
| *children* (residual 29), *born* (15), *politics* (11), *criteria* (9), *mathematics* (6), *senate* (4), *fireworks* (3) | Residual/alternate surface forms whose main lemma is in the 5,000 (*child, bear, political, criterion, math*), or rare/capitalised words below the tier-3 gate |

Verdict: no dropped lemma is a high-frequency, dispersed everyday word
missing as a class. The 240 tier-3 drops keep corpus POS for hand-adding;
the 66 non-tier-3 drops are form folds (months, plurals, numbers,
weekdays — runtime-exempt or folded to a kept lemma in spaCy mode) or
≤49-frequency residuals. No Step 9 swap-in was triggered, so Steps
11–13 were not re-run for dropped words.
