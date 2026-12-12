#!/usr/bin/env python3
"""Ranking, POS assignment, and tier cutting (plan Step 9).

Merges the Step 7 per-shard counts (``.build/counts/*.lemma_pos.tsv.gz``
+ ``*.lemma_doc.tsv.gz``; accepted-sentence-token totals per stratum
come from the shard stats JSONs in the same directory) and writes:

    .build/reports/ranking.tsv          rank, lemma, freq, doc_freq,
                                        strata (count), families (count),
                                        dp, score, pos, tier, note
    .build/reports/closed_class.txt     the closed-class checklist forms
    .build/reports/step9-boundary-dp.tsv / step9-boundary-rawfreq.tsv
    .build/reports/step9-swaps.tsv          every swap in/out, with reasons
    .build/reports/step9-replacements-audit.tsv
    .build/reports/step9-summary.json     counts, overlaps, tier sizes
    data/sources/tier3.tsv              reference tail (Step 9 deliverable)

With ``--write-sources`` it also writes ``data/sources/tier1.tsv`` and
``tier2.tsv`` (Step 11 uses that flag; tier 3 is never read back here).

Rules implemented (plan Step 9):

- Gates (pool): freq >= 200, doc_freq >= 100, present in >= 4 of the
  16 strata and >= 2 of the 3 families, after the Step 8 artifact
  exclusions (one-letter lemmas except a/i; apostrophe lemmas except
  o'clock; hyphen lemmas).
- Ranking: Gries' DP over the 16 strata with expected share = the
  stratum's share of accepted sentence tokens (Step 7 stats).
  Score = freq * (1 - DP); tie-break freq, then lemma A-Z. Tier 1 =
  pool ranks 1-3000, tier 2 = ranks 3001-5000 (asserted exact).
  Sensitivity: with expected share over kept lemma tokens instead,
  the top-5000 overlap is 4,991/5,000 (see step9-summary.json).
- Tier 3 gate: freq >= 50 and doc_freq >= 20, same exclusions, minus
  the final tiers 1-2 (pool remainder and swapped-out lemmas included).
- POS: AUX folded into VERB; a POS is included if count >= 50 and
  share >= 10%; the dominant POS is always included; cap 4 by count.
  Output POS strings are alphabetical (matching build_vocab.py merges).
  Folded closed-class forms (see FOLDED_CLOSED) get curated POS from
  their folding target instead of their residual lemma counts, logged
  in the swaps file: e.g. build-lemma "better" tokens are mostly verbs,
  but the surface form is adjectival/adverbial (runtime lemma "well").
  One Step 10-contingency widening (POS_WIDENING_OVERRIDES, Step 13):
  "water" also gets VERB (sm held-out share 6.6% >= 5% criterion).
- Closed-class audit: every checklist form must land in tier 1 or 2;
  missing forms are swapped in for the lowest-ranked lemma of the
  tier they belong to (folded forms: their target lemma's tier; pool
  lemmas below the cut: tier 2). Displaced lemmas drop to tier 3.
- replacements.tsv audit: every distinct "say" alternative is listed
  and classified in step9-replacements-audit.tsv; plain everyday
  single-token targets with no in-vocabulary lemma
  (REPLACEMENT_SWAP_WORDS) are swapped into tier 2 the same way.
  replacements.tsv itself is never edited.

Stdlib only. Imports are side-effect free so tests and Step 10 can
reuse the loaders/rankers.
"""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

STRATA = ["fineweb_edu", "wikibooks", "wikivoyage", "wikipedia",
          "se_diy", "se_cooking", "se_gardening", "se_mechanics",
          "se_bicycles", "se_money", "se_travel", "se_workplace",
          "se_parenting", "se_crafts", "se_interpersonal", "se_fitness"]
FAMILY_OF = {s: ("fineweb" if s == "fineweb_edu"
                else "wikimedia" if s in STRATA[1:4] else "stackexchange")
             for s in STRATA}

POOL_MIN_FREQ = 200
POOL_MIN_DOCFREQ = 100
POOL_MIN_STRATA = 4
POOL_MIN_FAMILIES = 2
TIER3_MIN_FREQ = 50
TIER3_MIN_DOCFREQ = 20
TIER1_SIZE = 3000
TIER2_SIZE = 2000
POS_MIN_COUNT = 50
POS_MIN_SHARE = 0.10
POS_MAX = 4


def artifact_excluded(lemma):
    """Step 8 artifact classes; return a reason string or None."""
    if len(lemma) == 1 and lemma not in ("a", "i"):
        return "one_letter"
    if "'" in lemma and lemma != "o'clock":
        return "apostrophe"
    if "-" in lemma:
        return "hyphen"
    return None


# Closed-class checklist (plan Step 9): standard grammar-reference forms,
# written from grammar, not from the corpora. The last group is the
# irregular comparative/superlative forms the lemmatizer folds away
# (better -> well at runtime); the checker needs them as entries in
# fallback mode and via its surface-form lookup in spaCy mode.
CLOSED_CLASS_GROUPS = [
    ("Determiners and quantifiers",
     "the a an this that these those each every either neither any some no "
     "all both another one".split()),
    ("Personal pronouns (subject, object, possessive, reflexive)",
     "i me my mine myself you your yours yourself yourselves he him his "
     "himself she her hers herself it its itself we us our ours ourselves "
     "they them their theirs themselves".split()),
    ("Interrogative and relative forms",
     "who whom whose what which when where why how".split()),
    ("Indefinite pronouns",
     "someone somebody anyone anybody everyone everybody nobody something "
     "anything everything nothing none".split()),
    ("Prepositions",
     "about above across after against along among around at before behind "
     "below beside between beyond by down during except for from in into "
     "like near of off on out over through to under until up with within "
     "without".split()),
    ("Conjunctions",
     "and or but nor yet so if because although though while unless since "
     "as than whether".split()),
    ("Auxiliaries and modals (plus negator not)",
     "be have do can could shall should will would may might must ought "
     "not".split()),
    ("Irregular comparative/superlative forms folded by the lemmatizer",
     "better best worse worst".split()),
]
CLOSED_CLASS = [f for _name, forms in CLOSED_CLASS_GROUPS for f in forms]

# Folded closed-class forms: form -> (runtime lemma it folds to, POS
# override or None to keep the corpus POS). Verified 2026-12-11 with
# en_core_web_sm in context (him->he, me->i, them->they, yourselves->
# yourself, better->well ADJ/ADV, best->good ADJ, worse/worst->bad).
# Their build-lemma counts are residual contexts (e.g. lemma "better"
# is mostly VERB), not the surface form's distribution, hence the
# curated POS for the comparatives and for him/me.
FOLDED_CLOSED = {
    "him": ("he", "PRON"),
    "me": ("i", "PRON"),
    "them": ("they", None),
    "yourselves": ("yourself", None),
    "better": ("well", "ADJ|ADV|VERB"),
    "best": ("good", "ADJ|ADV"),
    "worse": ("bad", "ADJ|ADV"),
    "worst": ("bad", "ADJ|ADV"),
}

# Step 10 contingency / Step 13 homograph widening (POS columns only;
# ranks and tiers unchanged). "water" VERB use is everyday imperative
# English ("Water the plant") but its build share is 2,852/58,660 =
# 4.86% (count >> 50, share under both the 10% rule and a 5% build
# rule), while the runtime sm model assigns VERB to 89/1,348 = 6.6% of
# held-out water occurrences, meeting the plan Step 10 criterion
# (>=5% sm share). A global widening was rejected: build-share >=5%
# would change 325 gated lemmas and still miss water; global sm>=5%
# would add a POS to 432 tier-1/2 lemmas, many on a handful of held-out
# tokens. This single-lemma override is the proportionate fix.
POS_WIDENING_OVERRIDES = {
    "water": "NOUN|VERB",
}

# replacements.tsv "say" targets swapped in (Step 9 audit decisions):
# plain everyday single-token words whose lemma is not otherwise in
# the 5,000 and which no in-vocabulary lemma covers. Each enters tier 2.
REPLACEMENT_SWAP_WORDS = {
    "compel": "plain everyday verb; pool rank just below the cut; "
              "suggestion for obligate",
    "promptly": "plain everyday adverb; pool rank just below the cut; "
                "suggestion for in a timely manner",
    "hasten": "plain everyday verb (freq 144, doc_freq 129 in counts); "
              "suggestion for expedite",
    "workable": "plain everyday adjective (freq 168, doc_freq 161); "
                "suggestion for feasible/viable",
}

# Inflected "say" targets covered at runtime by their lemma (verified
# 2026-12-11 with en_core_web_sm lemmatization; each mapped lemma is
# asserted in-vocabulary below, so no swap is needed for these).
INFLECTED_TARGET_LEMMA = {
    "added": "add", "changed": "change", "concerning": "concern",
    "earlier": "early", "follows": "follow", "forms": "form",
    "given": "give", "greatest": "great", "guides": "guide",
    "has": "have", "largest": "large", "latest": "late",
    "limits": "limit", "needs": "need", "seems": "seem",
    "showed": "show", "smallest": "small", "women": "woman",
}


def load_counts(counts_dir):
    """Merge Step 7 shard counts. Returns a dict of Counters/dicts."""
    counts_dir = Path(counts_dir)
    lemma_freq = Counter()
    stratum_freq = {}              # lemma -> Counter stratum -> freq
    pos_counts = {}                # lemma -> Counter raw POS -> freq
    kept_per_stratum = Counter()
    for path in sorted(counts_dir.glob("*.lemma_pos.tsv.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            header = next(fh).rstrip("\n")
            assert header == "stratum\tlemma\tpos\tfreq", (path, header)
            for line in fh:
                stratum, lemma, pos, freq = line.rstrip("\n").split("\t")
                freq = int(freq)
                lemma_freq[lemma] += freq
                stratum_freq.setdefault(lemma, Counter())[stratum] += freq
                pos_counts.setdefault(lemma, Counter())[pos] += freq
                kept_per_stratum[stratum] += freq
    lemma_docfreq = Counter()
    for path in sorted(counts_dir.glob("*.lemma_doc.tsv.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            header = next(fh).rstrip("\n")
            assert header == "stratum\tlemma\tdoc_freq", (path, header)
            for line in fh:
                _stratum, lemma, df = line.rstrip("\n").split("\t")
                lemma_docfreq[lemma] += int(df)
    accepted_per_stratum = Counter()
    n_shards = 0
    for path in sorted(counts_dir.glob("*.json")):
        stats = json.loads(path.read_text(encoding="utf-8"))
        assert stats["stratum"] in STRATA, path
        accepted_per_stratum[stats["stratum"]] += \
            stats["accepted_sentence_tokens"]
        n_shards += 1
    assert sum(kept_per_stratum.values()) == sum(lemma_freq.values())
    assert set(accepted_per_stratum) == set(STRATA)
    return {
        "lemma_freq": lemma_freq,
        "lemma_docfreq": lemma_docfreq,
        "stratum_freq": stratum_freq,
        "pos_counts": pos_counts,
        "accepted_per_stratum": accepted_per_stratum,
        "kept_per_stratum": kept_per_stratum,
        "n_shards": n_shards,
    }


def strata_count(merged, lemma):
    return len(merged["stratum_freq"].get(lemma, ()))


def families_count(merged, lemma):
    return len({FAMILY_OF[s]
                for s in merged["stratum_freq"].get(lemma, ())})


def in_pool(merged, lemma):
    return (merged["lemma_freq"].get(lemma, 0) >= POOL_MIN_FREQ
            and merged["lemma_docfreq"].get(lemma, 0) >= POOL_MIN_DOCFREQ
            and strata_count(merged, lemma) >= POOL_MIN_STRATA
            and families_count(merged, lemma) >= POOL_MIN_FAMILIES
            and artifact_excluded(lemma) is None)


def in_tier3_gate(merged, lemma):
    return (merged["lemma_freq"].get(lemma, 0) >= TIER3_MIN_FREQ
            and merged["lemma_docfreq"].get(lemma, 0) >= TIER3_MIN_DOCFREQ
            and artifact_excluded(lemma) is None)


def expected_shares(per_stratum):
    total = sum(per_stratum[s] for s in STRATA)
    return [per_stratum[s] / total for s in STRATA]


def gries_dp(merged, lemma, expected):
    """Gries' DP over the 16 strata (expected aligned with STRATA)."""
    total = merged["lemma_freq"].get(lemma, 0)
    if not total:
        return None
    by_stratum = merged["stratum_freq"].get(lemma, {})
    return 0.5 * sum(abs(by_stratum.get(s, 0) / total - exp)
                     for s, exp in zip(STRATA, expected))


def rank_candidates(merged, candidates, expected):
    """Score-sort candidates: score desc, freq desc, lemma A-Z."""
    scored = []
    for lemma in candidates:
        dp = gries_dp(merged, lemma, expected)
        assert dp is not None, lemma
        freq = merged["lemma_freq"][lemma]
        scored.append({"lemma": lemma, "freq": freq, "dp": dp,
                       "score": freq * (1.0 - dp)})
    scored.sort(key=lambda r: (-r["score"], -r["freq"], r["lemma"]))
    return scored


def assign_pos(raw_counts):
    """POS string for one lemma. Returns (pos_string, dominant_only).

    AUX folds into VERB. A POS qualifies at count >= 50 and share
    >= 10%; the dominant POS is always included (dominant_only flags
    lemmas where only that rule kept any POS, i.e. no POS reached
    both thresholds). Cap 4 by count (pos A-Z breaks count ties).
    """
    folded = Counter()
    for pos, n in raw_counts.items():
        folded["VERB" if pos == "AUX" else pos] += n
    total = sum(folded.values())
    assert total > 0
    by_count = sorted(folded.items(), key=lambda kv: (-kv[1], kv[0]))
    dominant = by_count[0][0]
    selected = [p for p, n in folded.items()
                if n >= POS_MIN_COUNT and n / total >= POS_MIN_SHARE]
    if dominant not in selected:
        selected.append(dominant)
        dominant_only = len(selected) == 1
    else:
        dominant_only = False
    selected.sort(key=lambda p: (-folded[p], p))
    return "|".join(sorted(selected[:POS_MAX])), dominant_only


def build_ranking(merged, replacements_path):
    """Core Step 9 computation. Returns (rows, tier_sets, pos_of,
    swaps, audit, summary) — see write_outputs for file shapes."""
    expected = expected_shares(merged["accepted_per_stratum"])
    expected_kept = expected_shares(merged["kept_per_stratum"])

    pool = [l for l in merged["lemma_freq"] if in_pool(merged, l)]
    ranked_pool = rank_candidates(merged, pool, expected)
    pool_set = set(pool)
    pool_rank = {r["lemma"]: i + 1 for i, r in enumerate(ranked_pool)}
    assert len(ranked_pool) > TIER1_SIZE + TIER2_SIZE

    tier3_gate = {l for l in merged["lemma_freq"] if in_tier3_gate(merged, l)}
    tier3_only_ranked = rank_candidates(
        merged, tier3_gate - pool_set, expected)

    # POS for every gated lemma (pool + tier-3 gate), before swaps.
    pos_of = {}
    pos_fallback = set()
    for lemma in pool_set | tier3_gate:
        pos_str, dom_only = assign_pos(merged["pos_counts"][lemma])
        pos_of[lemma] = pos_str
        if dom_only:
            pos_fallback.add(lemma)

    def initial_tier(lemma):
        r = pool_rank.get(lemma)
        if r is None:
            return 0
        return 1 if r <= TIER1_SIZE else 2 if r <= TIER1_SIZE + TIER2_SIZE else 3

    final_tier = {}
    for r in ranked_pool:
        lemma = r["lemma"]
        t = initial_tier(lemma)
        final_tier[lemma] = t if t in (1, 2, 3) else 3
    for r in tier3_only_ranked:
        final_tier.setdefault(r["lemma"], 3)

    def tier_sizes():
        c = Counter(final_tier.values())
        return c[1], c[2]
    assert tier_sizes() == (TIER1_SIZE, TIER2_SIZE), tier_sizes()

    swaps = []
    notes = {}

    def add_note(lemma, text):
        notes[lemma] = (notes.get(lemma, "") + "|" + text).strip("|")

    # Step 10 contingency widening (see POS_WIDENING_OVERRIDES): POS
    # columns only, no rank/tier change.
    for lemma, pos in POS_WIDENING_OVERRIDES.items():
        assert lemma in pos_of, lemma
        if pos_of[lemma] != pos:
            pos_of[lemma] = pos
            pos_fallback.discard(lemma)
            add_note(lemma, "pos:widened-step10-contingency")

    swapped_in = set()

    def swap_in(form, target_tier, reason):
        assert final_tier.get(form) not in (1, 2), form
        assert artifact_excluded(form) is None, form
        # Lowest-ranked original member of the target tier not yet
        # displaced (swapped-in forms are never victims).
        victim = max(
            (l for l, t in final_tier.items()
             if t == target_tier and l not in swapped_in
             and initial_tier(l) == target_tier),
            key=lambda l: pool_rank[l])
        swapped_in.add(form)
        final_tier[victim] = 3
        add_note(victim, f"swapped-out-for-{form}")
        final_tier[form] = target_tier
        swaps.append({"form": form, "into_tier": target_tier,
                      "displaced": victim,
                      "displaced_pool_rank": pool_rank.get(victim),
                      "reason": reason})
        return victim

    # --- closed-class audit -------------------------------------------
    closed_swapped = []
    for form in CLOSED_CLASS:
        t = final_tier.get(form, 0)
        if t in (1, 2):
            continue
        if form in FOLDED_CLOSED:
            target_lemma, override = FOLDED_CLOSED[form]
            target_tier = initial_tier(target_lemma)
            assert target_tier in (1, 2), (form, target_lemma)
            reason = (f"closed-class form folded by lemmatizer to "
                      f"{target_lemma} (runtime tier {target_tier}); "
                      f"swapped into tier {target_tier}")
            if override:
                pos_of[form] = override
                add_note(form, "pos:curated-folded")
        elif form in pool_set:
            target_tier = 2
            reason = ("closed-class pool lemma below the cut "
                      "(pool rank %d); swapped into tier 2"
                      % pool_rank[form])
        else:
            target_tier = 1
            reason = "closed-class form with no pool rank; tier 1 fallback"
        swap_in(form, target_tier, reason)
        closed_swapped.append(form)
        add_note(form, f"swap-in-closed-tier{target_tier}")
    assert tier_sizes() == (TIER1_SIZE, TIER2_SIZE), tier_sizes()

    # POS for swapped-in forms with residual lemma counts but no
    # override (them, yourselves): corpus POS via dominant rule.
    for form in closed_swapped:
        if form not in pos_of:
            if merged["lemma_freq"].get(form, 0) > 0:
                pos_of[form], dom_only = assign_pos(
                    merged["pos_counts"][form])
                if dom_only:
                    pos_fallback.add(form)
            else:  # zero-count form (him without override would land here)
                pos_of[form] = FOLDED_CLOSED.get(form, ("", "PRON"))[1] or "PRON"

    # --- replacements.tsv swaps ---------------------------------------
    replacement_swapped = []
    for word in sorted(REPLACEMENT_SWAP_WORDS):
        assert merged["lemma_freq"].get(word, 0) > 0, word
        if final_tier.get(word) in (1, 2):
            # Already in on this counts set (possible in Step 10 halves).
            replacement_swapped.append(word)
            add_note(word, "replacements:natural-in")
            continue
        if word not in pos_of:
            pos_str, dom_only = assign_pos(merged["pos_counts"][word])
            pos_of[word] = pos_str
            if dom_only:
                pos_fallback.add(word)
        swap_in(word, 2, "replacements.tsv audit: " +
                REPLACEMENT_SWAP_WORDS[word])
        replacement_swapped.append(word)
        add_note(word, "swap-in-replacements")
    assert tier_sizes() == (TIER1_SIZE, TIER2_SIZE), tier_sizes()

    tier1 = {l for l, t in final_tier.items() if t == 1}
    tier2 = {l for l, t in final_tier.items() if t == 2}
    tier12 = tier1 | tier2
    assert len(tier1) == TIER1_SIZE and len(tier2) == TIER2_SIZE
    assert not (tier1 & tier2)

    tier3 = tier3_gate - tier12
    # Displaced lemmas pass the tier-3 gate (pool subset), so the set
    # difference above already includes every swapped-out lemma.
    assert {s["displaced"] for s in swaps} <= tier3
    assert not (tier3 & tier12)

    # Ranking rows: pool ranks first, then tier-3-only, then any
    # swapped-in form with neither pool rank nor tier-3-gate counts
    # (him/me/yourselves-style residual forms get ranks at the end).
    rows = []
    extra_rank = len(ranked_pool) + len(tier3_only_ranked)

    def make_row(rank, scored, tier):
        lemma = scored["lemma"]
        note = notes.get(lemma, "")
        if lemma in pos_fallback and "pos:" not in note:
            note = (note + "|pos:dominant-only").strip("|") if note \
                else "pos:dominant-only"
        return {
            "rank": rank, "lemma": lemma,
            "freq": merged["lemma_freq"].get(lemma, 0),
            "doc_freq": merged["lemma_docfreq"].get(lemma, 0),
            "strata": strata_count(merged, lemma),
            "families": families_count(merged, lemma),
            "dp": scored["dp"], "score": scored["score"],
            "pos": pos_of.get(lemma, ""),
            "tier": tier, "note": note,
        }

    for i, r in enumerate(ranked_pool, 1):
        rows.append(make_row(i, r, final_tier[r["lemma"]]))
    for j, r in enumerate(tier3_only_ranked, 1):
        rows.append(make_row(len(ranked_pool) + j, r,
                             final_tier[r["lemma"]]))
    ranked_lemmas = pool_set | tier3_gate
    for form in closed_swapped + replacement_swapped:
        if form in ranked_lemmas:
            continue
        extra_rank += 1
        dp = gries_dp(merged, form, expected)
        rows.append({
            "rank": extra_rank, "lemma": form,
            "freq": merged["lemma_freq"].get(form, 0),
            "doc_freq": merged["lemma_docfreq"].get(form, 0),
            "strata": strata_count(merged, form),
            "families": families_count(merged, form),
            "dp": dp,
            "score": (merged["lemma_freq"].get(form, 0) * (1 - dp)
                      if dp is not None else 0.0),
            "pos": pos_of.get(form, ""),
            "tier": final_tier[form],
            "note": notes.get(form, ""),
        })
    assert all(r["pos"] and r["pos"] != "ANY" for r in rows)
    assert not any("ANY" in r["pos"].split("|") for r in rows)

    # Raw-frequency order and DP-kept-basis sensitivity (reports only).
    raw_order = sorted(pool, key=lambda l: (-merged["lemma_freq"][l], l))
    ranked_kept = rank_candidates(merged, pool, expected_kept)
    dp_map = {r["lemma"]: r for r in ranked_pool}

    def exclusive_stats(only_a, only_b):
        def stats(s):
            if not s:
                return {"n": 0}
            return {
                "n": len(s),
                "mean_freq": round(sum(merged["lemma_freq"][l] for l in s) / len(s)),
                "mean_strata": round(
                    sum(strata_count(merged, l) for l in s) / len(s), 1),
                "mean_doc_freq": round(
                    sum(merged["lemma_docfreq"][l] for l in s) / len(s)),
                "mean_dp": round(sum(dp_map[l]["dp"] for l in s) / len(s), 3),
            }
        return {"only_first": stats(only_a), "only_second": stats(only_b)}

    audit, lhs_in_final = replacements_audit(
        Path(replacements_path), final_tier, tier12,
        set(closed_swapped), set(replacement_swapped))

    summary = {
        "n_shards": merged["n_shards"],
        "distinct_lemmas": len(merged["lemma_freq"]),
        "kept_lemma_tokens": sum(merged["kept_per_stratum"].values()),
        "accepted_sentence_tokens":
            sum(merged["accepted_per_stratum"].values()),
        "accepted_share_by_stratum": {
            s: round(merged["accepted_per_stratum"][s] /
                     sum(merged["accepted_per_stratum"].values()), 4)
            for s in STRATA},
        "pool_size": len(pool),
        "tier3_gate_pre_exclusion":
            sum(1 for l in merged["lemma_freq"]
                if merged["lemma_freq"][l] >= TIER3_MIN_FREQ
                and merged["lemma_docfreq"].get(l, 0) >= TIER3_MIN_DOCFREQ),
        "tier3_gate_post_exclusion": len(tier3_gate),
        "tier1_size": len(tier1),
        "tier2_size": len(tier2),
        "tier3_size": len(tier3),
        "ranking_rows": len(rows),
        "dp_vs_raw_top3000_overlap":
            len({r["lemma"] for r in ranked_pool[:3000]} & set(raw_order[:3000])),
        "dp_vs_raw_top5000_overlap":
            len({r["lemma"] for r in ranked_pool[:5000]} & set(raw_order[:5000])),
        "dp_vs_raw_top5000_exclusive": exclusive_stats(
            {r["lemma"] for r in ranked_pool[:5000]} - set(raw_order[:5000]),
            set(raw_order[:5000]) - {r["lemma"] for r in ranked_pool[:5000]}),
        "dp_accepted_vs_kept_basis_top3000_overlap":
            len({r["lemma"] for r in ranked_pool[:3000]}
                & {r["lemma"] for r in ranked_kept[:3000]}),
        "dp_accepted_vs_kept_basis_top5000_overlap":
            len({r["lemma"] for r in ranked_pool[:5000]}
                & {r["lemma"] for r in ranked_kept[:5000]}),
        "closed_class_forms": len(CLOSED_CLASS),
        "closed_class_in_tier1": sum(1 for f in CLOSED_CLASS
                                     if final_tier.get(f) == 1),
        "closed_class_in_tier2": sum(1 for f in CLOSED_CLASS
                                     if final_tier.get(f) == 2),
        "closed_class_swapped_in": closed_swapped,
        "replacements_swapped_in": replacement_swapped,
        "swaps_total": len(swaps),
        "pos_dominant_only_lemmas": len(pos_fallback),
        "replacements_lhs_single_token_in_final5000": lhs_in_final,
        "replacements_audit_counts":
            dict(Counter(a["decision"] for a in audit if a["kind"] == "target")),
    }
    extras = {
        "ranked_pool": ranked_pool, "raw_order": raw_order,
        "pool_rank": pool_rank, "dp_map": dp_map,
        "final_tier": final_tier,
    }
    return rows, (tier1, tier2, tier3), pos_of, swaps, audit, summary, extras


def replacements_audit(path, final_tier, tier12, closed_swapped=frozenset(),
                       replacement_swapped=frozenset()):
    """Classify every distinct 'say' target and single-token LHS word."""
    targets = {}   # alternative as written -> set of LHS words
    lhs_words = set()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if "\t" not in line:
            continue
        bad, say = line.split("\t", 1)
        bad = bad.strip().lower()
        if " " not in bad and bad:
            lhs_words.add(bad)
        for alt in say.split(","):
            alt = alt.strip()
            if alt:
                targets.setdefault(alt, set()).add(bad)
    audit = []
    for alt in sorted(targets):
        low = alt.lower()
        detail, decision, reason = "", "", ""
        if low.startswith("(omit"):
            decision = "leave"
            reason = "instruction, not a word"
        elif " " in alt or any(c.isdigit() for c in alt):
            decision = "leave"
            reason = "multiword/numbered suggestion; no multiword entries (§1)"
        elif low in replacement_swapped:
            decision = "swapped-in"
            detail = f"tier{final_tier[low]}"
            reason = REPLACEMENT_SWAP_WORDS[low]
        elif low in closed_swapped:
            decision = "swapped-in-closed"
            detail = f"tier{final_tier[low]}"
            reason = "closed-class swap-in (see step9-swaps.tsv)"
        elif low in tier12:
            decision = "in-vocab"
            detail = f"tier{final_tier[low]}"
            reason = "already in the 5,000"
        elif low in INFLECTED_TARGET_LEMMA:
            lemma = INFLECTED_TARGET_LEMMA[low]
            assert lemma in tier12, (alt, lemma)
            decision = "leave-covered-by-lemma"
            detail = f"{lemma} tier{final_tier[lemma]}"
            reason = "runtime lemmatizer maps the form to an in-vocab lemma"
        elif artifact_excluded(low) == "apostrophe":
            decision = "leave"
            reason = ("contraction; Step 8 artifact exclusion, and the "
                      "checker skips n't-clitic tokens")
        else:
            decision = "leave-unclassified"
            reason = "no class matched — requires a Step 9 decision"
        audit.append({"kind": "target", "entry": alt,
                      "detail": detail, "decision": decision,
                      "reason": reason, "for": ",".join(sorted(targets[alt]))})
    lhs_in_final = sorted(w for w in lhs_words if w in tier12)
    for word in sorted(lhs_words):
        if word in tier12:
            audit.append({"kind": "lhs", "entry": word,
                          "detail": f"tier{final_tier[word]}",
                          "decision": "report-only",
                          "reason": "jargon word inside the 5,000; "
                                    "checker still warns (out of scope)",
                          "for": ""})
    return audit, lhs_in_final


def _tsv(rows, header):
    yield "\t".join(header)
    for row in rows:
        yield "\t".join(str(c) for c in row)


def write_outputs(rows, tier_sets, pos_of, swaps, audit, summary, extras,
                  reports_dir, sources_dir, replacements_path,
                  write_sources=False):
    reports_dir = Path(reports_dir)
    sources_dir = Path(sources_dir)
    reports_dir.mkdir(parents=True, exist_ok=True)
    sources_dir.mkdir(parents=True, exist_ok=True)
    tier1, tier2, tier3 = tier_sets
    merged_note = lambda n: n.replace("\t", " ").replace("\n", " ")

    with open(reports_dir / "ranking.tsv", "w", encoding="utf-8",
              newline="\n") as fh:
        fh.write("rank\tlemma\tfreq\tdoc_freq\tstrata\tfamilies\t"
                 "dp\tscore\tpos\ttier\tnote\n")
        for r in rows:
            fh.write("\t".join([
                str(r["rank"]), r["lemma"], str(r["freq"]),
                str(r["doc_freq"]), str(r["strata"]), str(r["families"]),
                "" if r["dp"] is None else f"{r['dp']:.6f}",
                f"{r['score']:.2f}", r["pos"], str(r["tier"]),
                merged_note(r["note"]),
            ]) + "\n")

    with open(reports_dir / "closed_class.txt", "w", encoding="utf-8",
              newline="\n") as fh:
        fh.write("# Closed-class checklist (plan Step 9).\n")
        fh.write("# Standard grammar-reference forms, written from "
                 "grammar, not from the corpora.\n")
        fh.write(f"# {len(CLOSED_CLASS)} forms. Every form must land in "
                 f"tier 1 or tier 2; see step9-swaps.tsv.\n")
        for name, forms in CLOSED_CLASS_GROUPS:
            fh.write(f"\n# {name}\n")
            for form in forms:
                fh.write(form + "\n")

    with open(reports_dir / "step9-swaps.tsv", "w", encoding="utf-8",
              newline="\n") as fh:
        fh.write("seq\tform\tinto_tier\tdisplaced\tdisplaced_pool_rank"
                 "\treason\n")
        for i, s in enumerate(swaps, 1):
            fh.write("\t".join([
                str(i), s["form"], str(s["into_tier"]), s["displaced"],
                "" if s["displaced_pool_rank"] is None
                else str(s["displaced_pool_rank"]),
                merged_note(s["reason"]),
            ]) + "\n")

    with open(reports_dir / "step9-replacements-audit.tsv", "w",
              encoding="utf-8", newline="\n") as fh:
        fh.write("kind\tentry\tdetail\tdecision\treason\tfor_lhs\n")
        for a in audit:
            fh.write("\t".join([a["kind"], a["entry"], a["detail"],
                                a["decision"], merged_note(a["reason"]),
                                a["for"]]) + "\n")

    ranked_pool = extras["ranked_pool"]
    dp_map = extras["dp_map"]
    final_tier = extras["final_tier"]
    hdr = ["rank", "lemma", "freq", "doc_freq", "strata", "families",
           "dp", "score", "final_tier"]
    row_of = {r["lemma"]: r for r in rows}

    def boundary(order, ranges):
        out = []
        for lo, hi in ranges:
            for rank in range(lo, hi + 1):
                lemma = order[rank - 1]
                d = dp_map[lemma]
                r = row_of[lemma]
                out.append([rank, lemma, r["freq"], r["doc_freq"],
                            r["strata"], r["families"],
                            f"{d['dp']:.6f}", f"{d['score']:.2f}",
                            final_tier.get(lemma, 3)])
        return out

    ranges = [(2950, 3050), (4950, 5050)]
    with open(reports_dir / "step9-boundary-dp.tsv", "w",
              encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(_tsv(boundary([r["lemma"] for r in ranked_pool],
                                          ranges), hdr)) + "\n")
    with open(reports_dir / "step9-boundary-rawfreq.tsv", "w",
              encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(_tsv(boundary(extras["raw_order"], ranges),
                                 hdr)) + "\n")

    (reports_dir / "step9-summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")

    def write_source(path, lemmas):
        lines = [f"{lemma}\t{pos_of[lemma]}" for lemma in sorted(lemmas)]
        assert lines == sorted(lines)
        assert all(l == l.lower() for l in lemmas)
        path.write_text("\n".join(lines) + ("\n" if lines else ""),
                        encoding="utf-8", newline="\n")

    write_source(sources_dir / "tier3.tsv", tier3)
    if write_sources:
        write_source(sources_dir / "tier1.tsv", tier1)
        write_source(sources_dir / "tier2.tsv", tier2)
    assert not (tier3 & tier1) and not (tier3 & tier2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--counts-dir",
                        default=str(ROOT / ".build" / "counts"))
    parser.add_argument("--reports-dir",
                        default=str(ROOT / ".build" / "reports"))
    parser.add_argument("--sources-dir",
                        default=str(ROOT / "data" / "sources"))
    parser.add_argument("--replacements",
                        default=str(ROOT / "data" / "replacements.tsv"))
    parser.add_argument("--write-sources", action="store_true",
                        help="also write tier1.tsv/tier2.tsv (Step 11)")
    args = parser.parse_args()

    merged = load_counts(args.counts_dir)
    rows, tier_sets, pos_of, swaps, audit, summary, extras = \
        build_ranking(merged, args.replacements)
    write_outputs(rows, tier_sets, pos_of, swaps, audit, summary, extras,
                  args.reports_dir, args.sources_dir, args.replacements,
                  write_sources=args.write_sources)
    tier1, tier2, tier3 = tier_sets
    print(f"pool={summary['pool_size']} tier1={len(tier1)} "
          f"tier2={len(tier2)} tier3={len(tier3)} "
          f"swaps={len(swaps)} (closed "
          f"{summary['closed_class_swapped_in']}; replacements "
          f"{summary['replacements_swapped_in']})")
    print(f"DP vs raw overlap: top3000 "
          f"{summary['dp_vs_raw_top3000_overlap']}, top5000 "
          f"{summary['dp_vs_raw_top5000_overlap']}; accepted-vs-kept "
          f"basis top5000 overlap "
          f"{summary['dp_accepted_vs_kept_basis_top5000_overlap']}")
    unclassified = [a for a in audit
                    if a["decision"] == "leave-unclassified"]
    if unclassified:
        print(f"WARNING: {len(unclassified)} replacements targets "
              f"unclassified (see step9-replacements-audit.tsv)")
    print(f"wrote ranking.tsv ({len(rows)} rows), closed_class.txt, "
          f"boundary samples, swaps/audit/summary under "
          f"{Path(args.reports_dir)}; tier3.tsv ({len(tier3)} rows) "
          f"under {Path(args.sources_dir)}")


if __name__ == "__main__":
    main()
