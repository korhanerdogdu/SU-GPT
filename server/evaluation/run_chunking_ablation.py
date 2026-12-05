from __future__ import annotations

"""
Chunk-size / overlap / structure ablation on the PROSE slice (official syllabi).

Only syllabus chunks are re-chunked; the 37,400 structured JSONL rows (degree requirements,
minors, suggested programmes) are left exactly as they are, which is the invariant the product
relies on. Every chunker starts from the SAME text: the section map the syllabus crawler stored
in the official ledger (`data/syllabi/<term>.jsonl`), i.e. what `*.chunks.jsonl` was built from.

Gold is re-derived per chunking with the frozen document-level predicate
`build_retrieval_benchmark_v2.syllabus_gold_ids` (CRN + evidence anchor), so a chunker is never
scored against chunk ids it did not produce. Under the shipped chunks that predicate reproduces
the benchmark's `expected_chunk_ids` exactly (asserted by the builder).

Retriever: one first-stage configuration (default: the incumbent), identical for every chunker.
The rest of the corpus competes as distractors exactly as in production (`scope_policy`).

Usage (repo root):
    .venv/bin/python server/evaluation/run_chunking_ablation.py --split dev --tag dev
    .venv/bin/python server/evaluation/run_chunking_ablation.py --split test --chunkers shipped,struct_800 --tag test
"""

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np

SERVER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_ROOT))
sys.path.insert(0, str(SERVER_ROOT / "evaluation"))

from build_retrieval_benchmark_v2 import _syllabus_sections, syllabus_gold_ids  # noqa: E402
from retrieval_lab.chunking import chunk_id, fixed_window, normalize_space, structure_aware  # noqa: E402
from retrieval_lab.corpus import PROJECT_ROOT, Chunk, Corpus, load_corpus  # noqa: E402
from retrieval_lab.expansion import build_alias_lexicon  # noqa: E402
from retrieval_lab.fusion import build_program_lexicon  # noqa: E402
from retrieval_lab.pipeline import FirstStage  # noqa: E402
from retrieval_lab.sparse import BM25FIndex  # noqa: E402
from retrieval_lab.text import tokenize_v2  # noqa: E402
from run_retrieval_v2 import (  # noqa: E402
    SEED,
    config_from_name,
    git_state,
    hardware,
    load_items,
    paired,
    scope_indices,
    score,
    sha256,
)

OUT_ROOT = PROJECT_ROOT / "outputs" / "retrieval_v2"
LEDGER = PROJECT_ROOT / "data" / "syllabi" / "202502.jsonl"
BOILERPLATE_HEADINGS = ("Public View",)
METRICS = ("hit@1", "hit@3", "hit@5", "hit@10", "mrr@10", "ndcg@10")


def prelude_of(meta: dict[str, Any]) -> str:
    """The shipped course prelude (syllabus_pipeline.make_rag_chunks), verbatim format."""
    return (
        f"Official syllabus. Term: {meta['term']}. Course: {meta['course_id']} - {meta['course_title']}. "
        f"Section: {meta.get('section', '')}. CRN: {meta['crn']}. "
        f"Instructor(s): {meta.get('instructors') or 'not listed'}. "
    )


def inline_text(sections: dict[str, str]) -> str:
    return "\n\n".join(f"{h}\n{b}" for h, b in sections.items())


Chunker = Callable[[dict[str, str], dict[str, Any]], list[str]]


def chunkers() -> dict[str, Chunker]:
    out: dict[str, Chunker] = {}

    def shipped_resplit(sections, meta):
        from modules.syllabus_pipeline import split_text

        return [prelude_of(meta) + p for p in split_text(inline_text(sections))]

    out["shipped_resplit"] = shipped_resplit
    for size in (300, 600, 1000):
        for ov in (0, 15):
            def fw(sections, meta, size=size, ov=ov):
                pre = prelude_of(meta)
                body = normalize_space(inline_text(sections))
                return [pre + p for p in fixed_window(body, size, overlap=size * ov // 100)]
            out[f"fixed_{size}_o{ov}"] = fw
    for size in (400, 800, 1200):
        def st(sections, meta, size=size):
            return [c.text for c in structure_aware(
                list(sections.items()), prelude=prelude_of(meta), max_chars=size + len(prelude_of(meta)),
                overlap_sentences=1, drop_headings=BOILERPLATE_HEADINGS)]
        out[f"struct_{size}"] = st

    def st_nohead(sections, meta):
        return [c.text for c in structure_aware(
            list(sections.items()), prelude=prelude_of(meta), max_chars=800 + len(prelude_of(meta)),
            overlap_sentences=1, drop_headings=BOILERPLATE_HEADINGS, heading_in_text=False)]

    def st_noprelude(sections, meta):
        return [c.text for c in structure_aware(
            list(sections.items()), prelude="", max_chars=800, overlap_sentences=1,
            drop_headings=BOILERPLATE_HEADINGS)]

    def st_keepchrome(sections, meta):
        return [c.text for c in structure_aware(
            list(sections.items()), prelude=prelude_of(meta), max_chars=800 + len(prelude_of(meta)),
            overlap_sentences=1)]

    out["struct_800_noheading"] = st_nohead
    out["struct_800_noprelude"] = st_noprelude
    out["struct_800_keepchrome"] = st_keepchrome
    return out


def rechunk(corpus: Corpus, name: str, fn: Chunker | None) -> tuple[Corpus, dict]:
    if fn is None:
        return corpus, {"syllabus_chunks": sum(1 for c in corpus.chunks if c.data_role == "course_syllabus")}
    ledger = [json.loads(l) for l in LEDGER.read_text(encoding="utf-8").splitlines() if l.strip()]
    sections = _syllabus_sections(ledger)
    meta_of: dict[str, dict] = {}
    for c in corpus.chunks:
        if c.data_role == "course_syllabus":
            meta_of.setdefault(str(c.meta["crn"]), dict(c.meta))
    keep = [c for c in corpus.chunks if c.data_role != "course_syllabus"]
    new: list[Chunk] = []
    lengths = []
    for crn in sorted(meta_of):
        secs = sections.get(crn) or {}
        if not secs:
            continue
        meta = meta_of[crn]
        for i, text in enumerate(fn(secs, meta)):
            cid = chunk_id(f"course_syllabus:{meta['term']}:{crn}:{name}", i, text)
            m = {k: v for k, v in meta.items() if k not in ("chunk_id",)}
            m["chunk_id"] = cid
            new.append(Chunk(chunk_id=cid, text=text, meta=m))
            lengths.append(len(text))
    stats = {
        "syllabus_chunks": len(new),
        "chars_median": float(np.median(lengths)) if lengths else 0.0,
        "chars_p95": float(np.percentile(lengths, 95)) if lengths else 0.0,
    }
    return Corpus(chunks=keep + new), stats


def run(args) -> None:
    os.environ.setdefault("RETRIEVAL_LAB_DEVICE", "cpu")
    base = load_corpus()
    items = [i for i in load_items(args.split) if i["source"] == "syllabus" and i.get("gold_doc")]
    cfg = config_from_name(args.first_stage)
    all_chunkers: dict[str, Chunker | None] = {"shipped": None, **chunkers()}
    names = [n for n in args.chunkers.split(",") if n] if args.chunkers else list(all_chunkers)
    out_dir = OUT_ROOT / f"chunking_{args.split}__{args.tag}"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Scratch dense cache: seeded with the production cache so unchanged rows are reused.
    scratch = out_dir / "_dense_cache"
    if cfg.dense_key:
        from retrieval_lab.dense import CACHE_DIR

        scratch.mkdir(exist_ok=True)
        for p in CACHE_DIR.glob(f"{cfg.dense_key}__{base.fingerprint}.*"):
            if p.suffix in (".npy", ".json") and "partial" not in p.name and "manifest" not in p.name:
                target = scratch / p.name
                if not target.exists():
                    os.symlink(p, target)

    results: dict[str, dict] = {}
    per: dict[str, dict[str, np.ndarray]] = {}
    for name in names:
        t0 = time.perf_counter()
        corpus, stats = rechunk(base, name, all_chunkers[name])
        syl = [c for c in corpus.chunks if c.data_role == "course_syllabus"]
        bm25f = BM25FIndex(corpus, tokenizer=tokenize_v2)
        dense = None
        if cfg.dense_key:
            from retrieval_lab.dense import DENSE_CONFIGS, DenseIndex

            dense = DenseIndex(DENSE_CONFIGS[cfg.dense_key], corpus, cache_dir=scratch)
        fs = FirstStage(corpus, cfg, bm25f=bm25f, dense=dense, lexicon=build_program_lexicon(corpus),
                        aliases=build_alias_lexicon(corpus.program_names))
        scope_cache: dict = {}
        mat = {m: np.zeros(len(items)) for m in METRICS}
        empty_gold = 0
        for i, it in enumerate(items):
            gold = set(syllabus_gold_ids(syl, it["gold_doc"]))
            if not gold:
                empty_gold += 1
                continue
            ranked = [c for c, _ in fs.search(it["question"], top=20,
                                              allowed=scope_indices(corpus, it["scope_policy"], scope_cache))]
            sc = score(ranked, gold)
            for m in METRICS:
                mat[m][i] = sc[m]
        per[name] = mat
        results[name] = {**{m: float(mat[m].mean()) for m in METRICS}, **stats,
                         "items_with_no_gold_chunk": empty_gold, "seconds": round(time.perf_counter() - t0, 1)}
        print(f"  {name:24s} hit@1={results[name]['hit@1']:.4f} hit@5={results[name]['hit@5']:.4f} "
              f"mrr={results[name]['mrr@10']:.4f} chunks={stats['syllabus_chunks']} nogold={empty_gold}", flush=True)
    sig = {}
    if "shipped" in per:
        for name in names:
            if name != "shipped":
                sig[name] = {m: paired(per["shipped"][m], per[name][m]) for m in ("hit@5", "hit@1", "mrr@10")}
    (out_dir / "summary.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    (out_dir / "significance.json").write_text(json.dumps(sig, indent=2), encoding="utf-8")
    split_path = PROJECT_ROOT / "data" / "benchmark" / f"retrieval_v2_{args.split}.jsonl"
    (out_dir / "manifest.json").write_text(json.dumps({
        "benchmark": "retrieval_v2 syllabus slice", "split": args.split, "n_items": len(items),
        "dataset_sha256": sha256(split_path), "ledger_sha256": sha256(LEDGER),
        "corpus_fingerprint_base": base.fingerprint, "first_stage": args.first_stage,
        "chunkers": names, "runner_sha256": sha256(Path(__file__)), "git": git_state(),
        "preregistration_sha256": sha256(PROJECT_ROOT / "docs" / "retrieval_v2_preregistration.md"),
        "hardware": hardware(), "seed": SEED,
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }, indent=2), encoding="utf-8")
    if scratch.exists() and not args.keep_cache:
        shutil.rmtree(scratch)
    print(f"wrote {out_dir}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", default="dev", choices=["train", "dev", "test"])
    ap.add_argument("--chunkers", default="")
    ap.add_argument("--first-stage", default="bm25f_meta")
    ap.add_argument("--tag", default="run")
    ap.add_argument("--keep-cache", action="store_true")
    run(ap.parse_args())


if __name__ == "__main__":
    main()
