#!/usr/bin/env python3
"""Step 10 validation: split-half stability + held-out coverage +
runtime POS mismatch (plan Step 10).

Subcommands:
    heldout     Run the runtime configuration (en_core_web_sm) over
                the Step 5 held-out sample. Token eligibility and
                vocabulary/POS matching mirror scripts/check.py
                exactly (content tokens exclude PUNCT/NUM/SYM/PROPN,
                digit-bearing and clitic tokens; spaCy-mode lookup is
                lemma, then surface form; pos_restriction follows
                check.pos_matches with the FUNCTION_POS exemption).
                The tagger/lemmatizer components are unaffected by
                disabling parser/NER + sentencizer (verified: 0/120
                token diffs vs the full pipeline), which is the Step 3
                build configuration with the runtime model.
                Writes step10-heldout.tsv (coverage curve),
                step10-oov-top100.tsv, step10-pos-mismatch.tsv,
                step10-heldout-pos-by-lemma.json, and merges the
                heldout section into step10-summary.json.
    split-half  Re-run the Step 9 pipeline (rank_lemmas.build_ranking,
                swaps included) on each doc-hash half's counts
                (.build/counts-halfA/B from tag_counts.py
                --split-halves) and measure top-3,000/5,000 overlap.
                Pre-swap (pure DP) overlap is reported too.
                Writes step10-splithalf.tsv, merges summary section.
    all         Both (default).

Vocabulary tiers/ranks come from .build/reports/ranking.tsv
(Step 9 output), so this runs before Step 11 builds vocab.tsv.

Runtime: heldout needs the runtime venv (en_core_web_sm):
    .venv/bin/python scripts/validate_step10.py heldout
split-half is stdlib-only (system python3 fine).
"""

import argparse
import csv
import gzip
import importlib.util
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import rank_lemmas as rl  # noqa: E402

# Reuse the checker's exact POS-matching logic (Step 12 will change
# check.py's profiles, not pos_matches/FUNCTION_POS semantics).
_spec = importlib.util.spec_from_file_location(
    "writing_check", ROOT / "scripts" / "check.py")
_check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_check)
pos_matches = _check.pos_matches
FUNCTION_POS = _check.FUNCTION_POS

SKIP_POS = ("PUNCT", "NUM", "SYM", "PROPN")
COVERAGE_CUTS = (1000, 2000, 3000, 4000, 4500, 5000, 6000, 8000)


def load_ranking(path):
    """ranking.tsv -> (pool_rank, pos_of, final tiers by lemma).

    Pool ranks are dense 1..pool_size (step9-summary.json, beside
    ranking.tsv); ranks after that are tier-3-only/appended rows.
    """
    summary_path = Path(path).with_name("step9-summary.json")
    pool_size = json.loads(summary_path.read_text(
        encoding="utf-8"))["pool_size"] if summary_path.is_file() else 8000
    pool_rank, pos_of, tier_of = {}, {}, {}
    with open(path, encoding="utf-8") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            lemma = row["lemma"]
            pos_of[lemma] = row["pos"]
            tier_of[lemma] = int(row["tier"])
            rank = int(row["rank"])
            if rank <= pool_size:
                pool_rank[lemma] = rank
    return pool_rank, pos_of, tier_of


def eligible(pos, surface):
    """Mirror check.py's per-token skips before the vocab check."""
    if pos in SKIP_POS:
        return False
    if not re.search(r"[A-Za-z]", surface):
        return False
    if re.search(r"\d", surface):
        return False
    if surface.startswith("'") or \
            surface.lower().strip("'") in ("n't", "nt"):
        return False
    return True


def checker_lemma(tok):
    lemma = tok.lemma_.lower()
    if lemma.endswith("'s"):
        lemma = lemma[:-2]
    return lemma



def run_heldout(args):
    import spacy
    from sentence_filters import paragraphs_of

    pool_rank, pos_of, tier_of = load_ranking(args.ranking)
    tier12 = {l for l, t in tier_of.items() if t in (1, 2)}
    tier1 = {l for l, t in tier_of.items() if t == 1}
    # Pool ranks are 1..pool_size dense; cuts above the pool saturate.
    pool_size = max(pool_rank.values())

    nlp = spacy.load("en_core_web_sm", disable=["parser", "ner"])
    nlp.add_pipe("sentencizer")

    docs = []
    with gzip.open(args.heldout, "rt", encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            docs.append((rec["doc_id"], rec["stratum"], rec["text"]))
    units = []
    for doc_id, stratum, text in docs:
        for para in paragraphs_of(text):
            units.append((doc_id, stratum, para))

    eligible_n = Counter()
    covered_final = Counter()
    covered_tier1 = Counter()
    covered_cut = Counter()       # (cut, family)
    in_vocab = 0
    mismatch = 0
    mismatch_detail = Counter()
    sm_pos_by_lemma = defaultdict(Counter)
    oov = Counter()
    oov_families = defaultdict(set)

    texts = [p for _d, _s, p in units]
    stream = nlp.pipe(texts, batch_size=args.batch_size,
                      n_process=args.n_process)
    for (doc_id, stratum, _para), doc in zip(units, stream):
        family = rl.FAMILY_OF[stratum]
        for tok in doc:
            if tok.is_space:
                continue
            surface, pos = tok.text, tok.pos_
            if not eligible(pos, surface):
                continue
            lemma = checker_lemma(tok)
            eligible_n["all"] += 1
            eligible_n[family] += 1
            # Effective pool lemma (checker: lemma, then surface form).
            eff = lemma if lemma in pool_rank else None
            surface_key = surface.lower().strip("'")
            if eff is None and surface_key in pool_rank:
                eff = surface_key
            if eff is not None:
                r = pool_rank[eff]
                for cut in COVERAGE_CUTS:
                    if r <= cut:
                        covered_cut[(cut, "all")] += 1
                        covered_cut[(cut, family)] += 1
            # Final tier membership (the shipped 5,000).
            found = lemma if lemma in tier12 else \
                (surface_key if surface_key in tier12 else None)
            if found is None:
                oov[lemma] += 1
                oov_families[lemma].add(family)
                continue
            covered_final["all"] += 1
            covered_final[family] += 1
            if found in tier1:
                covered_tier1["all"] += 1
                covered_tier1[family] += 1
            in_vocab += 1
            sm_pos_by_lemma[found][pos] += 1
            entry_pos = pos_of[found]
            if pos not in FUNCTION_POS and \
                    not pos_matches(entry_pos, pos, found):
                mismatch += 1
                mismatch_detail[(found, entry_pos, pos)] += 1

    def cov(num, den):
        return round(num / den, 6) if den else 0.0

    families = ["all", "fineweb", "wikimedia", "stackexchange"]
    rows = []
    for cut in COVERAGE_CUTS:
        row = {"cut": f"rank{cut}"}
        for fam in families:
            row[fam] = cov(covered_cut[(cut, fam)], eligible_n[fam])
        rows.append(row)
    cov4500 = cov(covered_cut[(4500, "all")], eligible_n["all"])
    gain_final = cov(covered_final["all"], eligible_n["all"]) - cov4500
    summary = {
        "docs": len(docs),
        "eligible_tokens": dict(eligible_n),
        "coverage_by_cut": rows,
        "coverage_tier1_final": cov(covered_tier1["all"], eligible_n["all"]),
        "coverage_tier12_final": cov(covered_final["all"],
                                     eligible_n["all"]),
        "coverage_tier12_by_family": {
            fam: cov(covered_final[fam], eligible_n[fam])
            for fam in families[1:]},
        "gain_4500_to_5000rank_points": round(
            100 * (cov(covered_cut[(5000, "all")], eligible_n["all"])
                   - cov4500), 4),
        "gain_4500rank_to_final5000_points": round(100 * gain_final, 4),
        "in_vocab_tokens": in_vocab,
        "pos_mismatch_tokens": mismatch,
        "pos_mismatch_rate": cov(mismatch, in_vocab),
        "pool_size": pool_size,
    }

    reports = Path(args.reports_dir)
    reports.mkdir(parents=True, exist_ok=True)
    with open(reports / "step10-heldout.tsv", "w", encoding="utf-8",
              newline="\n") as fh:
        fh.write("cut\tall\tfineweb\twikimedia\tstackexchange\n")
        for row in rows:
            fh.write("\t".join([str(row["cut"])] +
                               [f"{row[f]:.6f}" for f in families]) + "\n")
        fh.write(f"tier1_final\t{summary['coverage_tier1_final']:.6f}\t"
                 f"{cov(covered_tier1['fineweb'], eligible_n['fineweb']):.6f}\t"
                 f"{cov(covered_tier1['wikimedia'], eligible_n['wikimedia']):.6f}\t"
                 f"{cov(covered_tier1['stackexchange'], eligible_n['stackexchange']):.6f}\n")
        fh.write(f"tier12_final\t{summary['coverage_tier12_final']:.6f}\t"
                 f"{cov(covered_final['fineweb'], eligible_n['fineweb']):.6f}\t"
                 f"{cov(covered_final['wikimedia'], eligible_n['wikimedia']):.6f}\t"
                 f"{cov(covered_final['stackexchange'], eligible_n['stackexchange']):.6f}\n")
    with open(reports / "step10-oov-top100.tsv", "w", encoding="utf-8",
              newline="\n") as fh:
        fh.write("rank\tlemma\tfreq\tfamilies\n")
        for i, (lemma, n) in enumerate(oov.most_common(100), 1):
            fh.write(f"{i}\t{lemma}\t{n}\t"
                     f"{'|'.join(sorted(oov_families[lemma]))}\n")
    with open(reports / "step10-pos-mismatch.tsv", "w", encoding="utf-8",
              newline="\n") as fh:
        fh.write("lemma\tentry_pos\tsm_pos\tcount\n")
        for (lemma, entry_pos, sm_pos), n in \
                mismatch_detail.most_common():
            fh.write(f"{lemma}\t{entry_pos}\t{sm_pos}\t{n}\n")
    (reports / "step10-heldout-pos-by-lemma.json").write_text(
        json.dumps({k: dict(v) for k, v in sm_pos_by_lemma.items()},
                   sort_keys=True) + "\n", encoding="utf-8")
    return summary


def run_split_half(args):
    results = {}
    ranked = {}
    for half, counts_dir in (("A", args.counts_half_a),
                             ("B", args.counts_half_b)):
        merged = rl.load_counts(counts_dir)
        expected = rl.expected_shares(merged["accepted_per_stratum"])
        pool = [l for l in merged["lemma_freq"] if rl.in_pool(merged, l)]
        order = [r["lemma"] for r in rl.rank_candidates(
            merged, pool, expected)]
        rows, tier_sets, _pos, _sw, _au, _su, _ex = rl.build_ranking(
            merged, args.replacements)
        results[half] = {
            "pool_size": len(pool),
            "kept_tokens": sum(merged["kept_per_stratum"].values()),
            "accepted_tokens":
                sum(merged["accepted_per_stratum"].values()),
        }
        ranked[half] = {
            "pure3000": set(order[:3000]), "pure5000": set(order[:5000]),
            "pipe3000": set(tier_sets[0]),
            "pipe5000": set(tier_sets[0]) | set(tier_sets[1]),
        }

    def overlap(a, b):
        return {"intersection": len(a & b),
                "overlap_a": round(len(a & b) / len(a), 6) if a else 0.0,
                "overlap_b": round(len(a & b) / len(b), 6) if b else 0.0}

    out = {
        "halves": results,
        "pure_top3000": overlap(ranked["A"]["pure3000"],
                                ranked["B"]["pure3000"]),
        "pure_top5000": overlap(ranked["A"]["pure5000"],
                                ranked["B"]["pure5000"]),
        "pipeline_top3000": overlap(ranked["A"]["pipe3000"],
                                    ranked["B"]["pipe3000"]),
        "pipeline_top5000": overlap(ranked["A"]["pipe5000"],
                                    ranked["B"]["pipe5000"]),
    }
    reports = Path(args.reports_dir)
    reports.mkdir(parents=True, exist_ok=True)
    with open(reports / "step10-splithalf.tsv", "w", encoding="utf-8",
              newline="\n") as fh:
        fh.write("list\tsize_a\tsize_b\tintersection\toverlap_a\toverlap_b\n")
        for key in ("pure_top3000", "pure_top5000",
                    "pipeline_top3000", "pipeline_top5000"):
            o = out[key]
            sfx = "3000" if key.endswith("3000") else "5000"
            sz = "pure" + sfx if key.startswith("pure") else "pipe" + sfx
            fh.write("\t".join([key, str(len(ranked["A"][sz])),
                                str(len(ranked["B"][sz])),
                                str(o["intersection"]),
                                f"{o['overlap_a']:.6f}",
                                f"{o['overlap_b']:.6f}"]) + "\n")
    return out


def merge_summary(reports_dir, section, data):
    path = Path(reports_dir) / "step10-summary.json"
    summary = json.loads(path.read_text(encoding="utf-8")) \
        if path.is_file() else {}
    summary[section] = data
    path.write_text(json.dumps(summary, indent=2, ensure_ascii=False)
                    + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", default="all",
                        choices=["heldout", "split-half", "all"])
    parser.add_argument("--heldout",
                        default=str(ROOT / ".build" / "sample"
                                    / "heldout.jsonl.gz"))
    parser.add_argument("--ranking",
                        default=str(ROOT / ".build" / "reports"
                                    / "ranking.tsv"))
    parser.add_argument("--replacements",
                        default=str(ROOT / "data" / "replacements.tsv"))
    parser.add_argument("--counts-half-a",
                        default=str(ROOT / ".build" / "counts-halfA"))
    parser.add_argument("--counts-half-b",
                        default=str(ROOT / ".build" / "counts-halfB"))
    parser.add_argument("--reports-dir",
                        default=str(ROOT / ".build" / "reports"))
    parser.add_argument("--n-process", type=int, default=4)
    parser.add_argument("--batch-size", type=int, default=1000)
    args = parser.parse_args()

    if args.command in ("heldout", "all"):
        summary = run_heldout(args)
        merge_summary(args.reports_dir, "heldout", summary)
        print(f"heldout: tier12 coverage "
              f"{summary['coverage_tier12_final']:.4f}, "
              f"gain4500->final "
              f"{summary['gain_4500rank_to_final5000_points']:.3f} pts, "
              f"POS mismatch {summary['pos_mismatch_rate']:.4%} "
              f"({summary['pos_mismatch_tokens']:,}/"
              f"{summary['in_vocab_tokens']:,})")
    if args.command in ("split-half", "all"):
        summary = run_split_half(args)
        merge_summary(args.reports_dir, "split_half", summary)
        for key in ("pure_top3000", "pure_top5000",
                    "pipeline_top3000", "pipeline_top5000"):
            o = summary[key]
            print(f"split-half {key}: {o['intersection']} "
                  f"(A {o['overlap_a']:.2%}, B {o['overlap_b']:.2%})")


if __name__ == "__main__":
    main()
