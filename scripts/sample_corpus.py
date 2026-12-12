#!/usr/bin/env python3
"""Sample the 75M-token corpus for the vocabulary rebuild (plan Step 5).

Deterministic rules (SAMPLE_SEED from .build/manifest.json):

- Token quotas are whitespace tokens (``len(text.split())``), counted
  before any sentence rejection: FineWeb-Edu 30M, Wikibooks 10M,
  Wikivoyage 5M, Wikipedia 10M, Stack Exchange 20M total with a hard
  cap of 2.5M per site. If a family's usable pool falls short of its
  quota, the shortfall is transferred to FineWeb-Edu (its quota grows)
  so the total stays 75M; the transfer is recorded in the manifest.
- Selection order per stratum is ``sha256(doc_id + SAMPLE_SEED)``
  (hex, ascending). Wikipedia shards are taken in the same hashed
  order by filename until the filtered pool covers the quota.
- Held-out split, applied at selection time: docs with
  ``int(sha256(doc_id + SAMPLE_SEED + "heldout")[:8 bytes]) % 50 == 0``
  (~2%) go to held-out parts and are never counted downstream. They
  count toward the sampled quota; counted tokens are ~98% of sampled.
- Deduplication is global across strata, in the fixed processing order
  below: the first copy of a normalized text (lowercased,
  whitespace-collapsed sha256) wins and counts toward its stratum's
  quota; later duplicates are dropped and do not count.
- Stack Exchange posts are kept only under CC BY-SA 4.0
  (``ContentLicense``), matching the output licence (plan Step 1/4;
  per-site feasibility measured in the Step 5 recon).
- Wikimedia records must be mainspace (``metadata.namespace == "0"``),
  carry a licence matching ``attribution share-alike`` or ``/by-sa/``
  (the observed per-record format; see Step 4 pilot — a literal
  "CC BY-SA" substring check matches nothing), and have no
  User:/Talk:/Template:/Category:/Help: title prefix.

Outputs (all under .build/, git-ignored):
    sample/<stratum>-NNN.jsonl.gz   ~1M-token shards, {doc_id, stratum, text}
    sample/heldout.jsonl.gz         held-out docs (assembled at the end)
    sample/manifest.json            per-stratum provenance + totals
    sample/.done/<stratum>.json     per-stratum done markers (resumable)
    sample/allocation.json          quotas decided at planning time
    sample/raw/                     downloaded shards/archives (reused)

Re-running skips strata with a done marker. Use --force to redo
everything, --stratum NAME[,NAME...] to (re)run only some strata,
--dry-run-plan to only compute and store the allocation.

This is a build-time script: run it inside .venv-build
(requirements-build.txt), not the runtime environment.
"""

import argparse
import gzip
import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / ".build"
SAMPLE_DIR = BUILD / "sample"
RAW_WIKI = SAMPLE_DIR / "raw" / "wikimedia"
RAW_SE = SAMPLE_DIR / "raw" / "stackexchange"
DONE_DIR = SAMPLE_DIR / ".done"
HELDOUT_PARTS = SAMPLE_DIR / "heldout_parts"
ALLOCATION_PATH = SAMPLE_DIR / "allocation.json"
MANIFEST_OUT = SAMPLE_DIR / "manifest.json"
HELDOUT_OUT = SAMPLE_DIR / "heldout.jsonl.gz"
BUILD_MANIFEST = BUILD / "manifest.json"

TARGET_TOTAL_TOKENS = 75_000_000
SE_TOTAL_TOKENS = 20_000_000
SE_CAP_TOKENS = 2_500_000
SHARD_ROLLOVER_TOKENS = 1_000_000

BASE_QUOTAS = {
    "fineweb_edu": 30_000_000,
    "wikibooks": 10_000_000,
    "wikivoyage": 5_000_000,
    "wikipedia": 10_000_000,
}
SE_SITES = ["diy", "cooking", "gardening", "mechanics", "bicycles", "money",
            "travel", "workplace", "parenting", "crafts", "interpersonal",
            "fitness"]
# Fixed processing order (also the dedup priority order). FineWeb-Edu is
# last: it streams, and its quota absorbs any shortfall from other strata.
STRATUM_ORDER = (["wikibooks", "wikivoyage", "wikipedia"]
                 + [f"se_{s}" for s in SE_SITES] + ["fineweb_edu"])
SE_LICENSE_POLICY = {"CC BY-SA 4.0"}
TITLE_BAD_PREFIXES = ("User:", "Talk:", "Template:", "Category:", "Help:")
IA_BASE = "https://archive.org/download/stackexchange"


def load_build_manifest():
    return json.loads(BUILD_MANIFEST.read_text())


def ws_tokens(text):
    return len(text.split())


def sort_key(doc_id, seed):
    return hashlib.sha256(f"{doc_id}{seed}".encode()).hexdigest()


def is_heldout(doc_id, seed):
    digest = hashlib.sha256(f"{doc_id}{seed}heldout".encode()).digest()
    return int.from_bytes(digest[:8]) % 50 == 0


def norm_hash(text):
    return hashlib.sha256(" ".join(text.lower().split()).encode()).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha1_file(path):
    h = hashlib.sha1()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- downloads
def download_url(url, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    print(f"  downloading {dest.name} from {url}", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "writing-skill-sample/1.0"})
    with urllib.request.urlopen(req) as resp, tmp.open("wb") as fh:
        shutil.copyfileobj(resp, fh, length=1 << 20)
    tmp.replace(dest)


def ensure_wiki_shard(filename, revision):
    dest = RAW_WIKI / filename
    if dest.is_file():
        return dest
    from huggingface_hub import hf_hub_download
    RAW_WIKI.mkdir(parents=True, exist_ok=True)
    print(f"  downloading {filename} from Hugging Face", flush=True)
    hf_hub_download(repo_id="common-pile/wikimedia", filename=filename,
                    repo_type="dataset", revision=revision,
                    local_dir=str(RAW_WIKI))
    return dest


def se_pin(site, build_manifest):
    for entry in build_manifest["sources"]["stackexchange"]["files"]:
        if entry["site"] == site:
            return entry
    raise KeyError(f"no pin for SE site {site}")


def ensure_se_archive(site, build_manifest):
    pin = se_pin(site, build_manifest)
    dest = RAW_SE / pin["file"]
    if dest.is_file() and dest.stat().st_size == pin["size"] \
            and sha1_file(dest) == pin["sha1"]:
        return dest
    if dest.is_file():
        print(f"  {pin['file']} present but size/SHA-1 mismatch — redownloading",
              flush=True)
        dest.unlink()
    url = f"{IA_BASE}/{pin['file']}"
    download_url(url, dest)
    if dest.stat().st_size != pin["size"] or sha1_file(dest) != pin["sha1"]:
        raise RuntimeError(f"{pin['file']}: size/SHA-1 mismatch after download")
    return dest


def ensure_posts_xml(site, build_manifest):
    archive = ensure_se_archive(site, build_manifest)
    out_dir = RAW_SE / "extracted" / site
    posts = out_dir / "Posts.xml"
    if posts.is_file():
        return posts
    out_dir.mkdir(parents=True, exist_ok=True)
    if shutil.which("7z"):
        subprocess.run(["7z", "x", "-y", f"-o{out_dir}", str(archive), "Posts.xml"],
                       check=True, capture_output=True)
    else:
        import py7zr
        with py7zr.SevenZipFile(str(archive), "r") as zf:
            zf.extract(path=str(out_dir), targets=["Posts.xml"])
    if not posts.is_file():
        raise RuntimeError(f"Posts.xml extraction failed for {site}")
    return posts


# --------------------------------------------------------------- HTML strip
class _HTMLToText(HTMLParser):
    """Strip HTML to text, dropping <pre>...</pre> blocks entirely."""

    BLOCK_TAGS = {"p", "li", "br", "blockquote", "tr", "div",
                  "h1", "h2", "h3", "h4", "h5", "h6", "pre"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.pre_depth = 0
        self.pre_blocks = 0

    def handle_starttag(self, tag, attrs):
        if tag == "pre":
            self.pre_depth += 1
            self.pre_blocks += 1
            return
        if self.pre_depth:
            return
        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "pre" and self.pre_depth:
            self.pre_depth -= 1
            self.parts.append("\n")
            return
        if self.pre_depth:
            return
        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.pre_depth:
            self.parts.append(data)


def strip_html(body):
    parser = _HTMLToText()
    parser.feed(body or "")
    parser.close()
    text = html.unescape("".join(parser.parts))
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip(), parser.pre_blocks


# ------------------------------------------------------------------ writers
class ShardWriter:
    """Writes <prefix>-NNN.jsonl.gz shards, rolling over at ~1M tokens.

    prefix is a stratum name, or "heldout-<stratum>" for held-out parts.
    Gzip headers use mtime=0 so identical inputs give identical files.
    """

    def __init__(self, directory, prefix):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.prefix = prefix
        self.index = -1
        self.fh = None
        self.shards = []
        self.current = None
        self.docs = 0
        self.tokens = 0

    def _open_next(self):
        self.index += 1
        path = self.directory / f"{self.prefix}-{self.index:03d}.jsonl.gz"
        raw = path.open("wb")
        self.fh = gzip.GzipFile(filename="", mode="wb", fileobj=raw,
                                compresslevel=6, mtime=0)
        self.current = {"file": path.name, "docs": 0, "tokens": 0}

    def write(self, doc_id, stratum, text):
        n = ws_tokens(text)
        if self.fh is None or self.current["tokens"] >= SHARD_ROLLOVER_TOKENS:
            if self.fh is not None:
                self.close()
            self._open_next()
        line = json.dumps({"doc_id": doc_id, "stratum": stratum, "text": text},
                          ensure_ascii=False, separators=(",", ":"))
        self.fh.write(line.encode("utf-8", "replace") + b"\n")
        self.current["docs"] += 1
        self.current["tokens"] += n
        self.docs += 1
        self.tokens += n

    def close(self):
        if self.fh is not None:
            raw = self.fh.fileobj  # GzipFile.close() nulls .fileobj
            self.fh.close()
            if raw is not None:
                raw.close()
            self.fh = None
            self.current["sha256"] = sha256_file(self.directory / self.current["file"])
            self.shards.append(self.current)
            self.current = None

    def finish(self):
        self.close()
        return {"docs": self.docs, "tokens": self.tokens, "shards": self.shards}


# ------------------------------------------------------------- candidate scan
# Candidate tuple: (sort_key, doc_id, tokens, norm_hash, locator, kind)
# locator for Wikimedia: (shard_filename, line_index)
# locator for Stack Exchange: (site, post_id_str)

def scan_wikimedia_shard(project, filename, path, seed, counters):
    candidates = []
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for idx, line in enumerate(fh):
            counters["records_scanned"] += 1
            rec = json.loads(line)
            md = rec.get("metadata") or {}
            if str(md.get("namespace")) != "0":
                counters["drop_namespace"] += 1
                continue
            lic_l = str(md.get("license") or "").lower()
            if not ("attribution share-alike" in lic_l or "/by-sa/" in lic_l):
                counters["drop_license"] += 1
                continue
            text = rec.get("text") or ""
            title = str(md.get("title") or (text.split("\n", 1)[0] if text else ""))
            if title.startswith(TITLE_BAD_PREFIXES):
                counters["drop_title_prefix"] += 1
                continue
            n = ws_tokens(text)
            if not n:
                counters["drop_empty"] += 1
                continue
            doc_id = f"{project}:{rec.get('id')}"
            candidates.append((sort_key(doc_id, seed), doc_id, n,
                               norm_hash(text), (filename, idx), ""))
            counters["candidate_docs"] += 1
            counters["candidate_tokens"] += n
    return candidates


def scan_se_site(site, posts_path, seed, counters):
    candidates = []
    for _event, elem in ET.iterparse(str(posts_path), events=("end",)):
        if elem.tag != "row":
            continue
        attrib = elem.attrib
        elem.clear()
        counters["rows_scanned"] += 1
        post_type = attrib.get("PostTypeId")
        if post_type not in ("1", "2"):
            counters["drop_post_type"] += 1
            continue
        lic = attrib.get("ContentLicense", "(none)")
        counters[f"license_rows:{lic}"] += 1
        if lic not in SE_LICENSE_POLICY:
            counters["drop_license_docs"] += 1
            continue
        body_text, n_pre = strip_html(attrib.get("Body", ""))
        counters["pre_blocks_in_kept"] += n_pre
        parts = []
        if post_type == "1" and attrib.get("Title"):
            parts.append(attrib["Title"].strip())
        parts.append(body_text)
        text = "\n\n".join(p for p in parts if p)
        n = ws_tokens(text)
        if not n:
            counters["drop_empty"] += 1
            continue
        post_id = attrib.get("Id", "")
        doc_id = f"se_{site}:{post_id}"
        kind = "question" if post_type == "1" else "answer"
        candidates.append((sort_key(doc_id, seed), doc_id, n,
                           norm_hash(text), (site, post_id), kind))
        counters["candidate_docs"] += 1
        counters["candidate_tokens"] += n
        counters[f"candidate_{kind}_docs"] += 1
        counters[f"candidate_{kind}_tokens"] += n
    return candidates


def select(candidates, quota, seen, seed):
    """Pick docs in hash order until quota; global dedup against seen."""
    ordered = sorted(candidates, key=lambda c: (c[0], c[1]))
    selected = []          # (candidate, is_heldout)
    stats = Counter()
    sampled = 0
    for cand in ordered:
        _key, doc_id, n, nhash, _loc, _kind = cand
        if nhash in seen:
            stats["dedup_dropped_docs"] += 1
            stats["dedup_dropped_tokens"] += n
            continue
        seen.add(nhash)
        held = is_heldout(doc_id, seed)
        selected.append((cand, held))
        sampled += n
        stats["selected_docs"] += 1
        stats["sampled_tokens"] += n
        if sampled >= quota:
            break
    return selected, stats


def waterfill(availability, total, cap):
    """Allocate `total` across strata proportional to capped
    availability (headroom = min(cap, available)), one pass.

    If total exceeds the summed headroom, every stratum gets its full
    headroom (the caller transfers the shortfall elsewhere). Integer
    truncation leftover (< number of strata) goes one token each in
    stratum order, so the allocation sums to exactly
    min(total, summed headroom).
    """
    headroom = {s: min(cap, a) for s, a in availability.items() if a > 0}
    pool = sum(headroom.values())
    quotas = {s: 0 for s in availability}
    if pool <= 0:
        return quotas
    if total >= pool:
        quotas.update(headroom)
        return quotas
    granted = 0
    for s in sorted(headroom):
        quotas[s] = int(total * headroom[s] / pool)
        granted += quotas[s]
    leftover = total - granted
    for s in sorted(headroom):
        if leftover <= 0:
            break
        if quotas[s] < headroom[s]:
            quotas[s] += 1
            leftover -= 1
    return quotas


# ------------------------------------------------------------- stratum runs
def clean_stratum_outputs(stratum):
    for p in SAMPLE_DIR.glob(f"{stratum}-*.jsonl.gz"):
        p.unlink()
    for p in HELDOUT_PARTS.glob(f"heldout-{stratum}-*.jsonl.gz"):
        p.unlink()
    marker = DONE_DIR / f"{stratum}.json"
    if marker.is_file():
        marker.unlink()


def write_selected(writer, held_writer, selected, text_by_locator):
    held_tokens = held_docs = counted_tokens = counted_docs = 0
    for cand, held in selected:
        _key, doc_id, n, _nh, locator, _kind = cand
        text = text_by_locator[locator]
        if ws_tokens(text) != n:
            raise RuntimeError(f"token mismatch re-extracting {doc_id}")
        stratum = doc_id.split(":", 1)[0]
        if held:
            held_writer.write(doc_id, stratum, text)
            held_docs += 1
            held_tokens += n
        else:
            writer.write(doc_id, stratum, text)
            counted_docs += 1
            counted_tokens += n
    return counted_docs, counted_tokens, held_docs, held_tokens


def run_wikimedia_stratum(project, quota, seed, candidates, counters,
                          revision, seen, shard_files):
    selected, sel_stats = select(candidates, quota, seen, seed)
    wanted = {}
    for cand, _held in selected:
        wanted.setdefault(cand[4][0], set()).add(cand[4][1])
    text_by_locator = {}
    for filename, idxs in wanted.items():
        with gzip.open(RAW_WIKI / filename, "rt", encoding="utf-8") as fh:
            for idx, line in enumerate(fh):
                if idx in idxs:
                    rec = json.loads(line)
                    text_by_locator[(filename, idx)] = rec.get("text") or ""
    clean_stratum_outputs(project)
    writer = ShardWriter(SAMPLE_DIR, project)
    held_writer = ShardWriter(HELDOUT_PARTS, f"heldout-{project}")
    c_docs, c_tok, h_docs, h_tok = write_selected(
        writer, held_writer, selected, text_by_locator)
    w = writer.finish()
    hw = held_writer.finish()
    return {
        "stratum": project, "source": "common-pile/wikimedia (HF dataset)",
        "revision": revision, "shard_files": shard_files,
        "seed": seed, "quota_tokens": quota,
        "records_scanned": counters["records_scanned"],
        "filter_counters": {k: v for k, v in counters.items()
                            if k not in ("candidate_docs", "candidate_tokens")},
        "candidate_docs": counters["candidate_docs"],
        "candidate_tokens": counters["candidate_tokens"],
        "dedup_dropped_docs": sel_stats["dedup_dropped_docs"],
        "selected_docs": sel_stats["selected_docs"],
        "sampled_tokens": sel_stats["sampled_tokens"],
        "counted_docs": c_docs, "counted_tokens": c_tok,
        "heldout_docs": h_docs, "heldout_tokens": h_tok,
        "doc_count": c_docs + h_docs,
        "heldout_count": h_docs,
        "shards": w["shards"], "heldout_shards": hw["shards"],
    }


def run_se_stratum(site, quota, seed, candidates, counters, pin, seen):
    stratum = f"se_{site}"
    selected, sel_stats = select(candidates, quota, seen, seed)
    by_kind = Counter()
    for cand, _h in selected:
        by_kind[cand[5]] += 1
    wanted_ids = {cand[4][1] for cand, _h in selected}
    text_by_locator = {}
    # Re-parse Posts.xml, keeping only wanted posts.
    posts = RAW_SE / "extracted" / site / "Posts.xml"
    for _event, elem in ET.iterparse(str(posts), events=("end",)):
        if elem.tag != "row":
            continue
        attrib = elem.attrib
        elem.clear()
        post_id = attrib.get("Id", "")
        if post_id not in wanted_ids:
            continue
        body_text, _n_pre = strip_html(attrib.get("Body", ""))
        parts = []
        if attrib.get("PostTypeId") == "1" and attrib.get("Title"):
            parts.append(attrib["Title"].strip())
        parts.append(body_text)
        text = "\n\n".join(p for p in parts if p)
        text_by_locator[(site, post_id)] = text
    clean_stratum_outputs(stratum)
    writer = ShardWriter(SAMPLE_DIR, stratum)
    held_writer = ShardWriter(HELDOUT_PARTS, f"heldout-{stratum}")
    c_docs, c_tok, h_docs, h_tok = write_selected(
        writer, held_writer, selected, text_by_locator)
    w = writer.finish()
    hw = held_writer.finish()
    return {
        "stratum": stratum, "source": "Internet Archive stackexchange dump",
        "revision": f"{pin['file']} sha1={pin['sha1']} size={pin['size']}",
        "seed": seed, "quota_tokens": quota,
        "license_policy": sorted(SE_LICENSE_POLICY),
        "rows_scanned": counters["rows_scanned"],
        "candidate_docs": counters["candidate_docs"],
        "candidate_tokens": counters["candidate_tokens"],
        "selected_questions": by_kind.get("question", 0),
        "selected_answers": by_kind.get("answer", 0),
        "filter_counters": {k: v for k, v in counters.items()
                            if not k.startswith(("candidate_", "license_rows:"))},
        "license_row_counts": {k.split(":", 1)[1]: v for k, v in counters.items()
                               if k.startswith("license_rows:")},
        "dedup_dropped_docs": sel_stats["dedup_dropped_docs"],
        "selected_docs": sel_stats["selected_docs"],
        "sampled_tokens": sel_stats["sampled_tokens"],
        "counted_docs": c_docs, "counted_tokens": c_tok,
        "heldout_docs": h_docs, "heldout_tokens": h_tok,
        "doc_count": c_docs + h_docs,
        "heldout_count": h_docs,
        "shards": w["shards"], "heldout_shards": hw["shards"],
    }


def run_fineweb_stratum(quota, seed, revision, seen):
    from datasets import load_dataset

    stratum = "fineweb_edu"
    clean_stratum_outputs(stratum)
    writer = ShardWriter(SAMPLE_DIR, stratum)
    held_writer = ShardWriter(HELDOUT_PARTS, f"heldout-{stratum}")
    ds = load_dataset("HuggingFaceFW/fineweb-edu", name="sample-10BT",
                      split="train", streaming=True, revision=revision,
                      ).shuffle(seed=seed, buffer_size=10_000)
    counters = Counter()
    sampled = counted_docs = counted_tokens = held_docs = held_tokens = 0
    for rec in ds:
        counters["records_streamed"] += 1
        text = rec.get("text") or ""
        n = ws_tokens(text)
        if not n:
            counters["drop_empty"] += 1
            continue
        nhash = norm_hash(text)
        if nhash in seen:
            counters["dedup_dropped_docs"] += 1
            counters["dedup_dropped_tokens"] += n
            continue
        seen.add(nhash)
        fid = rec.get("id") or hashlib.sha256(
            f"{rec.get('url', '')}\n{text[:512]}".encode()).hexdigest()[:16]
        doc_id = f"{stratum}:{fid}"
        if is_heldout(doc_id, seed):
            held_writer.write(doc_id, stratum, text)
            held_docs += 1
            held_tokens += n
        else:
            writer.write(doc_id, stratum, text)
            counted_docs += 1
            counted_tokens += n
        sampled += n
        counters["selected_docs"] += 1
        if sampled >= quota:
            break
        if counters["selected_docs"] % 5000 == 0:
            print(f"  fineweb_edu: {counters['selected_docs']} docs, "
                  f"{sampled:,} tokens", flush=True)
    w = writer.finish()
    hw = held_writer.finish()
    return {
        "stratum": stratum, "source": "HuggingFaceFW/fineweb-edu sample-10BT (streamed)",
        "revision": revision, "seed": seed, "quota_tokens": quota,
        "shuffle_seed": seed, "shuffle_buffer": 10_000,
        "records_streamed": counters["records_streamed"],
        "dedup_dropped_docs": counters["dedup_dropped_docs"],
        "dedup_dropped_tokens": counters["dedup_dropped_tokens"],
        "filter_counters": {k: v for k, v in counters.items()
                            if k not in ("records_streamed", "selected_docs")},
        "selected_docs": counters["selected_docs"],
        "sampled_tokens": sampled,
        "counted_docs": counted_docs, "counted_tokens": counted_tokens,
        "heldout_docs": held_docs, "heldout_tokens": held_tokens,
        "doc_count": counted_docs + held_docs,
        "heldout_count": held_docs,
        "shards": w["shards"], "heldout_shards": hw["shards"],
    }


# ------------------------------------------------------------------ planning
def plan_wikipedia_candidates(seed, revision, quota, build_manifest):
    names = [f"{i:05d}_wikipedia.com.jsonl.gz"
             for i in range(build_manifest["sources"]["wikimedia"]["projects"]["wikipedia"]["shard_count"])]
    names.sort(key=lambda f: hashlib.sha256(f"{f}{seed}".encode()).hexdigest())
    candidates, counters, files_used = [], Counter(), []
    for filename in names:
        path = ensure_wiki_shard(filename, revision)
        cands = scan_wikimedia_shard("wikipedia", filename, path, seed, counters)
        candidates.extend(cands)
        files_used.append(filename)
        print(f"  wikipedia shard {filename}: pool now "
              f"{counters['candidate_tokens']:,} tokens", flush=True)
        if counters["candidate_tokens"] >= int(quota * 1.05):
            break
    return candidates, counters, files_used


def build_allocation(seed, build_manifest, candidates_cache):
    """Scan candidate pools, decide quotas, persist allocation.json.

    Returns (quotas, candidates_cache, scan_info)."""
    wiki_rev = build_manifest["sources"]["wikimedia"]["revision_sha"]
    fw_rev = build_manifest["sources"]["fineweb_edu"]["revision_sha"]
    info = {}

    # Wikimedia wikibooks / wikivoyage: all their shards.
    for project in ("wikibooks", "wikivoyage"):
        files = [s["path"] for s in
                 build_manifest["sources"]["wikimedia"]["projects"][project]["shards"]]
        counters = Counter()
        cands = []
        for fname in files:
            path = ensure_wiki_shard(fname, wiki_rev)
            cands.extend(scan_wikimedia_shard(project, fname, path, seed, counters))
        candidates_cache[project] = (cands, counters, files)
        info[project] = {"candidate_tokens": counters["candidate_tokens"],
                         "candidate_docs": counters["candidate_docs"],
                         "shard_files": files}
        print(f"{project}: pool {counters['candidate_tokens']:,} tokens "
              f"({counters['candidate_docs']:,} docs)", flush=True)

    # Wikipedia: hashed shard order until pool covers quota (+5% margin).
    cands, counters, files = plan_wikipedia_candidates(
        seed, wiki_rev, BASE_QUOTAS["wikipedia"], build_manifest)
    candidates_cache["wikipedia"] = (cands, counters, files)
    info["wikipedia"] = {"candidate_tokens": counters["candidate_tokens"],
                         "candidate_docs": counters["candidate_docs"],
                         "shard_files": files}
    print(f"wikipedia: pool {counters['candidate_tokens']:,} tokens", flush=True)

    # Stack Exchange: all 12 sites, license-filtered pools.
    se_avail = {}
    for site in SE_SITES:
        posts = ensure_posts_xml(site, build_manifest)
        counters = Counter()
        cands = scan_se_site(site, posts, seed, counters)
        candidates_cache[f"se_{site}"] = (cands, counters, [posts.name])
        se_avail[f"se_{site}"] = counters["candidate_tokens"]
        info[f"se_{site}"] = {
            "candidate_tokens": counters["candidate_tokens"],
            "candidate_docs": counters["candidate_docs"],
            "archive": se_pin(site, build_manifest)["file"],
        }
        print(f"se_{site}: pool {counters['candidate_tokens']:,} tokens "
              f"({counters['candidate_docs']:,} docs)", flush=True)

    quotas = {}
    for project in ("wikibooks", "wikivoyage", "wikipedia"):
        quotas[project] = min(BASE_QUOTAS[project], info[project]["candidate_tokens"])
    se_quotas = waterfill(se_avail, SE_TOTAL_TOKENS, SE_CAP_TOKENS)
    quotas.update(se_quotas)
    others = sum(quotas.values())
    quotas["fineweb_edu"] = TARGET_TOTAL_TOKENS - others
    allocation = {
        "seed": seed,
        "target_total_tokens": TARGET_TOTAL_TOKENS,
        "quotas": quotas,
        "base_quotas": BASE_QUOTAS,
        "se_total_tokens": SE_TOTAL_TOKENS,
        "se_cap_tokens": SE_CAP_TOKENS,
        "se_license_policy": sorted(SE_LICENSE_POLICY),
        "fineweb_revision": fw_rev,
        "se_availability_tokens": se_avail,
        "pool_scan_info": info,
        "shortfall_transfers": {
            s: BASE_QUOTAS[s] - quotas[s] for s in BASE_QUOTAS if s != "fineweb_edu"
        },
    }
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    ALLOCATION_PATH.write_text(json.dumps(allocation, indent=2) + "\n")
    print(f"allocation: SE total {sum(se_quotas.values()):,} "
          f"(target {SE_TOTAL_TOKENS:,}); fineweb quota "
          f"{quotas['fineweb_edu']:,} (base {BASE_QUOTAS['fineweb_edu']:,})",
          flush=True)
    return quotas, info


def load_allocation():
    if ALLOCATION_PATH.is_file():
        return json.loads(ALLOCATION_PATH.read_text())
    return None


def marker_path(stratum):
    return DONE_DIR / f"{stratum}.json"


def load_marker(stratum):
    p = marker_path(stratum)
    return json.loads(p.read_text()) if p.is_file() else None


def rebuild_seen(exclude=(), only_before=None):
    """Rebuild the global dedup set from already-written strata outputs.

    With only_before=<index>, only strata earlier than that index in
    STRATUM_ORDER contribute — the state a forced rerun of a later
    stratum originally saw (dedup keeps the earliest copy)."""
    seen = set()
    for i, stratum in enumerate(STRATUM_ORDER):
        if only_before is not None and i >= only_before:
            continue
        if stratum in exclude or load_marker(stratum) is None:
            continue
        files = list(SAMPLE_DIR.glob(f"{stratum}-*.jsonl.gz"))
        files += list(HELDOUT_PARTS.glob(f"heldout-{stratum}-*.jsonl.gz"))
        for path in files:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                for line in fh:
                    seen.add(norm_hash(json.loads(line)["text"]))
    return seen


def assemble_outputs(build_manifest, seed):
    entries = {}
    for stratum in STRATUM_ORDER:
        marker = load_marker(stratum)
        if marker is not None:
            entries[stratum] = marker
    # Assemble heldout.jsonl.gz from per-stratum parts (in order).
    HELDOUT_OUT.parent.mkdir(parents=True, exist_ok=True)
    total_held_docs = total_held_tokens = 0
    with HELDOUT_OUT.open("wb") as out_raw:
        out = gzip.GzipFile(filename="", mode="wb", fileobj=out_raw,
                            compresslevel=6, mtime=0)
        for stratum in STRATUM_ORDER:
            for part in sorted(HELDOUT_PARTS.glob(f"heldout-{stratum}-*.jsonl.gz")):
                with gzip.open(part, "rb") as fh:
                    shutil.copyfileobj(fh, out, length=1 << 20)
        out.close()
    for stratum, e in entries.items():
        total_held_docs += e["heldout_docs"]
        total_held_tokens += e["heldout_tokens"]
    manifest = {
        "seed": seed,
        "sample_seed": seed,
        "target_total_tokens": TARGET_TOTAL_TOKENS,
        "strata_complete": sorted(entries),
        "strata_missing": [s for s in STRATUM_ORDER if s not in entries],
        "totals": {
            "sampled_tokens": sum(e["sampled_tokens"] for e in entries.values()),
            "counted_tokens": sum(e["counted_tokens"] for e in entries.values()),
            "heldout_tokens": total_held_tokens,
            "heldout_docs": total_held_docs,
            "docs": sum(e["doc_count"] for e in entries.values()),
        },
        "strata": entries,
    }
    MANIFEST_OUT.write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true",
                        help="redo strata even if a done marker exists (all, or --stratum list)")
    parser.add_argument("--stratum", default=None,
                        help="comma-separated stratum names to run (default: all)")
    parser.add_argument("--dry-run-plan", action="store_true",
                        help="compute/store allocation only, then exit")
    args = parser.parse_args()

    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    DONE_DIR.mkdir(parents=True, exist_ok=True)
    HELDOUT_PARTS.mkdir(parents=True, exist_ok=True)
    build_manifest = load_build_manifest()
    seed = build_manifest["sample_seed"]
    wiki_rev = build_manifest["sources"]["wikimedia"]["revision_sha"]
    fw_rev = build_manifest["sources"]["fineweb_edu"]["revision_sha"]

    wanted = (args.stratum.split(",") if args.stratum
              else list(STRATUM_ORDER))
    unknown = [s for s in wanted if s not in STRATUM_ORDER]
    if unknown:
        parser.error(f"unknown strata: {unknown}")

    allocation = None if args.force and not args.stratum else load_allocation()
    candidates_cache = {}
    scan_info = {}
    if allocation is None or args.dry_run_plan:
        _quotas, scan_info = build_allocation(seed, build_manifest,
                                              candidates_cache)
        allocation = load_allocation()
    quotas = allocation["quotas"]
    if args.dry_run_plan:
        print("dry-run-plan: allocation written to", ALLOCATION_PATH)
        return

    # Global dedup state: rebuild from completed strata when resuming.
    # Strata being redone (--force) must see only the dedup state that
    # earlier strata (in processing order) had built, so a forced rerun
    # reproduces the original selection byte-for-byte.
    if args.force:
        first_idx = min(STRATUM_ORDER.index(s) for s in wanted)
        seen = rebuild_seen(only_before=first_idx)
    else:
        seen = rebuild_seen()
    if seen:
        print(f"resuming: dedup set rebuilt from completed strata "
              f"({len(seen):,} hashes)", flush=True)

    for stratum in wanted:
        marker = load_marker(stratum)
        if marker is not None and not args.force:
            print(f"skip {stratum} (done marker present)", flush=True)
            continue
        if args.force:
            clean_stratum_outputs(stratum)
        print(f"[{stratum}] quota {quotas[stratum]:,} tokens", flush=True)
        if stratum in ("wikibooks", "wikivoyage", "wikipedia"):
            if stratum not in candidates_cache:
                files = allocation["pool_scan_info"].get(stratum, {}).get("shard_files")
                if stratum == "wikipedia" and not files:
                    cands, counters, files = plan_wikipedia_candidates(
                        seed, wiki_rev, BASE_QUOTAS["wikipedia"], build_manifest)
                else:
                    counters = Counter()
                    cands = []
                    if not files:
                        files = [s["path"] for s in build_manifest["sources"]
                                 ["wikimedia"]["projects"][stratum]["shards"]]
                    for fname in files:
                        path = ensure_wiki_shard(fname, wiki_rev)
                        cands.extend(scan_wikimedia_shard(
                            stratum, fname, path, seed, counters))
                candidates_cache[stratum] = (cands, counters, files)
            cands, counters, files = candidates_cache[stratum]
            entry = run_wikimedia_stratum(stratum, quotas[stratum], seed,
                                          cands, counters, wiki_rev, seen, files)
        elif stratum.startswith("se_"):
            site = stratum[3:]
            if stratum not in candidates_cache:
                posts = ensure_posts_xml(site, build_manifest)
                counters = Counter()
                cands = scan_se_site(site, posts, seed, counters)
                candidates_cache[stratum] = (cands, counters, [posts.name])
            cands, counters, _files = candidates_cache[stratum]
            entry = run_se_stratum(site, quotas[stratum], seed, cands,
                                   counters, se_pin(site, build_manifest), seen)
        elif stratum == "fineweb_edu":
            entry = run_fineweb_stratum(quotas[stratum], seed, fw_rev, seen)
        else:  # pragma: no cover
            raise AssertionError(stratum)
        marker_path(stratum).write_text(json.dumps(entry, indent=2) + "\n")
        print(f"[{stratum}] sampled {entry['sampled_tokens']:,} tokens "
              f"(counted {entry['counted_tokens']:,}, held-out "
              f"{entry['heldout_tokens']:,}, dedup dropped "
              f"{entry['dedup_dropped_docs']} docs)", flush=True)

    if set(wanted) == set(STRATUM_ORDER):
        manifest = assemble_outputs(build_manifest, seed)
        t = manifest["totals"]
        print(f"DONE sampled={t['sampled_tokens']:,} counted={t['counted_tokens']:,} "
              f"heldout={t['heldout_tokens']:,} docs={t['docs']:,}")
        print(f"manifest: {MANIFEST_OUT}")
    else:
        print("partial run (--stratum): manifest not assembled; "
              "run without --stratum to assemble")


if __name__ == "__main__":
    main()
