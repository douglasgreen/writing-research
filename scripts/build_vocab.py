#!/usr/bin/env python3
"""Merge data/sources/*.tsv into the canonical data/vocab.tsv.

Each source file is one \"lemma<TAB>POS\" entry per line, where POS is a
coarse spaCy-style tag (NOUN, VERB, ...), several tags joined by \"|\", or
ANY when the source does not restrict part of speech. Multiword phrases
are allowed as lemmas.

Source files:
    voa.tsv       VOA Special English Word Book (U.S. public domain)
    ngsl.tsv      New General Service List 1.2 (CC BY-SA 4.0; see NOTICE)
    basic850.tsv  Ogden's Basic English word list

Output columns: lemma, pos, in_voa, in_ngsl, in_basic
POS merge rule: ANY means "this source gives no part-of-speech
information", not "allowed everywhere". The merged POS is the union of
the tags known from any source; it stays ANY only when no source
restricts the word at all.
"""

import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SOURCE_DIR = SKILL_DIR / "data" / "sources"
OUTPUT = SKILL_DIR / "data" / "vocab.tsv"

SOURCES = {
    "voa": "voa.tsv",
    "ngsl": "ngsl.tsv",
    "basic": "basic850.tsv",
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
        fh.write("lemma\tpos\tin_voa\tin_ngsl\tin_basic\n")
        for lemma in sorted(merged):
            flags = membership.get(lemma, set())
            fh.write("\t".join([
                lemma,
                merged[lemma],
                "1" if "voa" in flags else "0",
                "1" if "ngsl" in flags else "0",
                "1" if "basic" in flags else "0",
            ]) + "\n")
    print(f"wrote {OUTPUT} ({len(merged)} lemmas)")


if __name__ == "__main__":
    main()
