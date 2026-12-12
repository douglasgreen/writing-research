#!/usr/bin/env python3
"""Merge the tier source files into the canonical data/vocab.tsv.

Each source file is one \"lemma<TAB>POS\" entry per line, where POS is a
coarse spaCy-style tag (NOUN, VERB, ...), several tags joined by \"|\", or
ANY when the source does not restrict part of speech.

Source files:
    tier1.tsv     corpus-built core tier (3,000 lemmas)
    tier2.tsv     corpus-built extended tier (2,000 lemmas)

data/sources/tier3.tsv sits in the same directory but is deliberately
not a source: it is a reference-only tail for hand-adding custom words
(see NOTICE), so it is not listed here and has no output column.

Output columns: lemma, pos, in_tier1, in_tier2
POS merge rule: ANY means "this source gives no part-of-speech
information", not "allowed everywhere". The merged POS is the union of
the tags known from any source; it stays ANY only when no source
restricts the word at all. With the corpus-built tiers every entry is
POS-tagged, so ANY should never survive into the output.
"""

import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SOURCE_DIR = SKILL_DIR / "data" / "sources"
OUTPUT = SKILL_DIR / "data" / "vocab.tsv"

SOURCES = {
    "tier1": "tier1.tsv",
    "tier2": "tier2.tsv",
}


def load_source(path):
    entries = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        lemma, sep, pos = line.partition("\t")
        lemma = lemma.strip().lower()
        pos = (pos.strip().upper() if sep else "ANY") or "ANY"
        if lemma:
            entries[lemma] = pos
    return entries


def merge_pos(existing, new):
    if existing is None:
        return new
    if existing == "ANY":
        return new
    if new == "ANY":
        return existing
    return "|".join(sorted(set(existing.split("|")) | set(new.split("|"))))


def main():
    merged = {}
    membership = {}
    for source, filename in SOURCES.items():
        path = SOURCE_DIR / filename
        if not path.is_file():
            print(f"warning: missing source {path}", file=sys.stderr)
            continue
        entries = load_source(path)
        print(f"{source}: {len(entries)} entries")
        for lemma, pos in entries.items():
            merged[lemma] = merge_pos(merged.get(lemma), pos)
            membership.setdefault(lemma, set()).add(source)
    with open(OUTPUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("lemma\tpos\tin_tier1\tin_tier2\n")
        for lemma in sorted(merged):
            flags = membership.get(lemma, set())
            fh.write("\t".join([
                lemma,
                merged[lemma],
                "1" if "tier1" in flags else "0",
                "1" if "tier2" in flags else "0",
            ]) + "\n")
    print(f"wrote {OUTPUT} ({len(merged)} lemmas)")


if __name__ == "__main__":
    main()
