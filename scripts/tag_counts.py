#!/usr/bin/env python3
"""Full POS tagging run over the sampled corpus (plan Step 7).

Reads the counted shards from Step 5 (``.build/sample/<stratum>-NNN.jsonl.gz``;
the held-out file is never read), feeds text paragraph-by-paragraph
through ``en_core_web_lg`` (parser/NER disabled, sentencizer added —
the Step 3 model in the Step 4 tuned configuration: batch_size=1000,
n_process=8), applies the Step 6 gates (``scripts/sentence_filters.py``),
and writes per-shard outputs under ``.build/counts/``:

    <shard>.lemma_pos.tsv.gz   stratum<TAB>lemma<TAB>pos<TAB>freq
    <shard>.lemma_doc.tsv.gz   stratum<TAB>lemma<TAB>doc_freq
    <shard>.json               stats: tokens in, sentences by reason,
                               accepted/kept tokens, wall time, wps
    <shard>.done               done marker (written last, via rename)

POS values are the tagger's raw tags (AUX is folded into VERB later, in
Step 9). ``doc_freq`` counts documents (by doc_id) with at least one
accepted-sentence token for the lemma.

Resumability and failure handling: a shard whose ``.done`` marker
exists is skipped. Outputs are written to ``*.tmp`` and renamed into
place, marker last, so a killed run never leaves a half-written shard
looking complete. Bad JSON lines, oversized paragraphs, and per-doc
processing errors are logged into the shard stats (``errors`` list,
``docs_failed``, ``bad_lines``) and skipped — one bad document never
aborts a shard. If a ``nlp.pipe`` chunk raises, that chunk falls back
to per-paragraph single-process tagging with per-paragraph errors
logged. Rerun with ``--force`` (all shards) or ``--shard NAME``.

Throughput is printed per shard against the Step 4 projection
(8-process: 73,567 spaCy tokens/sec); a shard running under 50% of
that rate prints a warning.

Build-time script: run inside .venv-build (requirements-build.txt).
"""

import argparse
import gzip
import hashlib
import json
import sys
import time
import traceback
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from sentence_filters import (  # noqa: E402
    DOC_MIN_WORDS, acceptable_sentence, clean_lemma, paragraphs_of,
)

MODEL = "en_core_web_lg"
DEFAULT_N_PROCESS = 8
DEFAULT_BATCH_SIZE = 1000
STEP4_PROJECTION_WPS = {1: 23_298, 4: 58_625, 8: 73_567}  # Step 4 real-text rates
OVERSIZE_PARA_CHARS = 100_000     # skip (and log) paragraphs beyond this
PIPELINE_CHUNK_PARAS = 5_000      # pipe consumption chunk for fallback


def sha256_file(path):
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def gzip_write_tsv(path, header, rows):
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw,
                           compresslevel=6, mtime=0) as fh:
            fh.write(("\t".join(header) + "\n").encode())
            for row in rows:
                fh.write(("\t".join(str(c) for c in row) + "\n").encode())
    tmp.replace(path)


def load_shard_docs(path, errors):
    """Return [(doc_id, stratum, text)]; bad lines logged and skipped."""
    docs = []
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
        for lineno, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                docs.append((rec["doc_id"], rec["stratum"], rec["text"]))
            except Exception as exc:  # bad line: log, skip, continue
                errors.append({"line": lineno, "error": repr(exc)[:200]})
    return docs


class ShardCounter:
    """Accumulates lemma counts for one shard."""

    def __init__(self):
        self.lemma_pos = Counter()          # (lemma, pos) -> freq
        self.doc_lemmas = {}                # doc_id -> set of lemmas
        self.stats = Counter()              # reasons, docs, tokens...
        self._lemma_cache = {}              # (surface, pos, lemma) -> clean or None

    def process_doc(self, doc_id, stratum, spacy_doc, errors):
        lemma_set = self.doc_lemmas.setdefault(doc_id, set())
        self.stats["spacy_tokens"] += len(spacy_doc)
        for sent in spacy_doc.sents:
            toks = [t for t in sent if t.pos_ != "SPACE"]
            try:
                ok, reason = acceptable_sentence(toks)
            except Exception as exc:
                errors.append({"doc_id": doc_id, "error": repr(exc)[:200]})
                self.stats["sentence_errors"] += 1
                continue
            self.stats[f"sentence:{reason}"] += 1
            self.stats[f"sentence_tokens:{reason}"] += len(toks)
            if not ok:
                continue
            for tok in toks:
                key = (tok.text, tok.pos_, tok.lemma_)
                if key not in self._lemma_cache:
                    self._lemma_cache[key] = clean_lemma(tok)
                lemma = self._lemma_cache[key]
                if lemma is None:
                    continue
                self.lemma_pos[(lemma, tok.pos_)] += 1
                lemma_set.add(lemma)
                self.stats["kept_lemma_tokens"] += 1


def process_paragraphs(nlp, units, counter, doc_meta, errors, n_process,
                       batch_size):
    """Tag paragraphs, preserving order.

    units: [(doc_id, stratum, para_text)]; doc_meta: doc_id -> stratum.
    Pipe in chunks; on chunk failure, fall back to per-paragraph calls.
    """
    index = 0
    while index < len(units):
        chunk = units[index:index + PIPELINE_CHUNK_PARAS]
        try:
            texts = [p for _d, _s, p in chunk]
            for (doc_id, stratum, _p), spacy_doc in zip(
                    chunk, nlp.pipe(texts, batch_size=batch_size,
                                    n_process=n_process)):
                counter.process_doc(doc_id, stratum, spacy_doc, errors)
        except Exception as exc:  # chunk fallback, per-paragraph
            errors.append({"chunk_at_para": index,
                           "error": repr(exc)[:300]})
            for doc_id, stratum, para in chunk:
                try:
                    counter.process_doc(doc_id, stratum, nlp(para), errors)
                except Exception as exc2:
                    errors.append({"doc_id": doc_id,
                                   "error": repr(exc2)[:200]})
                    counter.stats["docs_failed"] += 1
        index += len(chunk)


def process_shard(nlp, shard_path, counts_dir, n_process, batch_size,
                  force=False):
    base = shard_path.name[:-len(".jsonl.gz")]  # e.g. fineweb_edu-000
    marker = counts_dir / f"{base}.done"
    t0 = time.time()
    errors = []
    counter = ShardCounter()
    stats = counter.stats

    docs = load_shard_docs(shard_path, errors)
    stats["bad_lines"] = len(errors)
    stats["docs_in"] = len(docs)
    units = []
    for doc_id, stratum, text in docs:
        n_ws = len(text.split())
        stats["tokens_in_ws"] += n_ws
        if n_ws < DOC_MIN_WORDS:
            stats["docs_too_short"] += 1
            stats["tokens_doc_too_short"] += n_ws
            continue
        for para in paragraphs_of(text):
            if len(para) > OVERSIZE_PARA_CHARS:
                stats["paragraphs_skipped_oversize"] += 1
                errors.append({"doc_id": doc_id,
                               "error": f"paragraph {len(para)} chars skipped"})
                continue
            units.append((doc_id, stratum, para))
    stats["paragraphs_fed"] = len(units)
    doc_meta = {d: s for d, s, _t in docs}
    process_paragraphs(nlp, units, counter, doc_meta, errors,
                       n_process, batch_size)

    # doc_freq: one per (doc, lemma) with >=1 kept token.
    doc_freq = Counter()
    for doc_id, lemmas in counter.doc_lemmas.items():
        stratum = doc_meta.get(doc_id, "")
        for lemma in lemmas:
            doc_freq[(stratum, lemma)] += 1

    # All docs in one shard share one stratum (sampler invariant).
    stratum = doc_meta[docs[0][0]] if docs else ""
    lemma_pos_rows = sorted(
        (stratum, lemma, pos, freq)
        for (lemma, pos), freq in counter.lemma_pos.items())
    doc_rows = sorted(
        (s, lemma, freq) for (s, lemma), freq in doc_freq.items())

    counts_dir.mkdir(parents=True, exist_ok=True)
    pos_path = counts_dir / f"{base}.lemma_pos.tsv.gz"
    doc_path = counts_dir / f"{base}.lemma_doc.tsv.gz"
    gzip_write_tsv(pos_path, ["stratum", "lemma", "pos", "freq"], lemma_pos_rows)
    gzip_write_tsv(doc_path, ["stratum", "lemma", "doc_freq"], doc_rows)

    elapsed = time.time() - t0
    spacy_wps = stats["spacy_tokens"] / elapsed if elapsed else 0.0
    accepted_tokens = stats["sentence_tokens:ok"]
    out_stats = {
        "shard": shard_path.name,
        "stratum": stratum,
        "model": MODEL,
        "n_process": n_process,
        "batch_size": batch_size,
        "docs_in": stats["docs_in"],
        "tokens_in_ws": stats["tokens_in_ws"],
        "docs_too_short": stats["docs_too_short"],
        "tokens_doc_too_short": stats["tokens_doc_too_short"],
        "paragraphs_fed": stats["paragraphs_fed"],
        "paragraphs_skipped_oversize": stats["paragraphs_skipped_oversize"],
        "spacy_tokens": stats["spacy_tokens"],
        "sentences_by_reason": {k.split(":", 1)[1]: v for k, v in
                                sorted(stats.items()) if k.startswith("sentence:")
                                and not k.startswith("sentence_tokens:")},
        "sentence_tokens_by_reason": {k.split(":", 1)[1]: v for k, v in
                                      sorted(stats.items())
                                      if k.startswith("sentence_tokens:")},
        "accepted_sentence_tokens": accepted_tokens,
        "kept_lemma_tokens": stats["kept_lemma_tokens"],
        "docs_failed": stats["docs_failed"],
        "sentence_errors": stats["sentence_errors"],
        "bad_lines": stats["bad_lines"],
        "lemma_pos_rows": len(lemma_pos_rows),
        "lemma_doc_rows": len(doc_rows),
        "wall_time_sec": round(elapsed, 1),
        "spacy_tokens_per_sec": round(spacy_wps, 1),
        "errors": errors[:100],
        "errors_total": len(errors),
        "outputs_sha256": {
            pos_path.name: sha256_file(pos_path),
            doc_path.name: sha256_file(doc_path),
        },
    }
    stats_path = counts_dir / f"{base}.json"
    tmp = stats_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(out_stats, indent=2) + "\n")
    tmp.replace(stats_path)
    marker_tmp = counts_dir / f"{base}.done.tmp"
    marker_tmp.write_text(json.dumps(
        {"shard": base, "wall_time_sec": round(elapsed, 1)}, indent=2) + "\n")
    marker_tmp.replace(marker)
    return out_stats


def load_model():
    import spacy
    nlp = spacy.load(MODEL, disable=["parser", "ner"])
    nlp.add_pipe("sentencizer")
    return nlp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample-dir", default=str(ROOT / ".build" / "sample"))
    parser.add_argument("--counts-dir", default=str(ROOT / ".build" / "counts"))
    parser.add_argument("--shard", default=None,
                        help="only this shard basename (without .jsonl.gz)")
    parser.add_argument("--force", action="store_true",
                        help="redo shards even if done marker exists")
    parser.add_argument("--n-process", type=int, default=DEFAULT_N_PROCESS)
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    args = parser.parse_args()

    sample_dir = Path(args.sample_dir)
    counts_dir = Path(args.counts_dir)
    counts_dir.mkdir(parents=True, exist_ok=True)
    shards = sorted(p for p in sample_dir.glob("*.jsonl.gz")
                    if p.name != "heldout.jsonl.gz")
    if args.shard:
        shards = [p for p in shards if p.name == f"{args.shard}.jsonl.gz"]
        if not shards:
            parser.error(f"shard not found: {args.shard}")
    pending = []
    for p in shards:
        base = p.name[:-len(".jsonl.gz")]
        if (counts_dir / f"{base}.done").is_file() and not args.force:
            print(f"skip {base} (done marker present)", flush=True)
        else:
            pending.append(p)
    if not pending:
        print("nothing to do")
        return

    nlp = load_model()
    t_all = time.time()
    total_spacy = 0
    for path in pending:
        base = path.name[:-len(".jsonl.gz")]
        print(f"[{base}] tagging ...", flush=True)
        try:
            st = process_shard(nlp, path, counts_dir, args.n_process,
                               args.batch_size, force=args.force)
        except Exception:
            traceback.print_exc()
            print(f"[{base}] FAILED — no marker written; rerun to retry",
                  flush=True)
            continue
        total_spacy += st["spacy_tokens"]
        wps = st["spacy_tokens_per_sec"]
        projection = STEP4_PROJECTION_WPS.get(args.n_process, 73_567)
        warn = "  WARNING: <50% of Step 4 projection" \
            if wps < 0.5 * projection else ""
        print(f"[{base}] {st['wall_time_sec']}s  {wps:,.0f} spacy wps  "
              f"sentences ok={st['sentences_by_reason'].get('ok', 0)}  "
              f"kept lemma tokens={st['kept_lemma_tokens']:,}{warn}",
              flush=True)
    elapsed_all = time.time() - t_all
    print(f"DONE {len(pending)} shards  {total_spacy:,} spacy tokens  "
          f"overall {total_spacy / elapsed_all:,.0f} wps  "
          f"({elapsed_all / 60:.1f} min)")


if __name__ == "__main__":
    main()
