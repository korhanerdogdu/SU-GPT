from __future__ import annotations

"""
Reranking benchmark v2: second-stage rerankers over FROZEN first-stage pools.

Protocol (docs/retrieval_v2_preregistration.md, Rule B):

1. Pools. The selected first stage (`--first-stage`) retrieves the top 20 for every item under
   `scope_policy` (the profile-aware scope production applies). Pools are written once to
   `pools.jsonl` (ids only) and reused verbatim by every reranker, so rerankers are compared on
   identical candidates and can only reorder them.
2. Depth d in {10, 20}. The reranker reorders pool[:d]; pool[d:20] is appended unchanged, which
   is exactly what `modules.lab_retriever` does in production (a reranker can never shorten the
   list).
3. Cross-encoders are pointwise, so each (query, candidate) pair is scored once at depth 20 and
   the depth-10 ordering is derived from the same scores. Latency is measured separately per
   depth on a fixed random sample, warm, one query at a time (the production call shape).
4. `fuse_*` = RRF(k=60) of the cross-encoder order and the first-stage order
   (`retrieval_lab.rerank.FusionReranker`, the class production instantiates).

Outputs (ids, metrics, timings and digests only; no question or chunk text):
    outputs/retrieval_v2/rerank_<split>__<tag>/{pools.jsonl,summary.json,slices.json,
                                                significance.json,latency.json,manifest.json}

Usage (repo root):
    .venv/bin/python server/evaluation/run_reranking_v2.py --split dev --tag dev
    .venv/bin/python server/evaluation/run_reranking_v2.py --split test --rerankers fuse_mmarco_l12 --tag final
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Sequence

import numpy as np

SERVER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_ROOT))
sys.path.insert(0, str(SERVER_ROOT / "evaluation"))

from retrieval_lab.corpus import PROJECT_ROOT, load_corpus  # noqa: E402
from retrieval_lab.expansion import build_alias_lexicon  # noqa: E402
from retrieval_lab.fusion import build_program_lexicon  # noqa: E402
from retrieval_lab.pipeline import FirstStage  # noqa: E402
from retrieval_lab.rerank import (  # noqa: E402
    CrossEncoderReranker,
    FusionReranker,
    IdentityReranker,
    MetadataRuleReranker,
    Reranker,
    SourceGatedReranker,
)
from retrieval_lab.sparse import BM25FIndex  # noqa: E402
from retrieval_lab.text import tokenize_v2  # noqa: E402
from run_retrieval_v2 import (  # noqa: E402
    METRICS,
    artifact_digests,
    SEED,
    config_from_name,
    git_state,
    hardware,
    load_items,
    paired,
    scope_indices,
    score,
    sha256,
    slices_for,
)

OUT_ROOT = PROJECT_ROOT / "outputs" / "retrieval_v2"
POOL_DEPTH = 20
DEPTHS = (10, 20)
BASELINE = "identity"

# Cross-encoders under test. Both are multilingual (the benchmark is 1/3 Turkish).
CROSS_ENCODERS: dict[str, dict[str, Any]] = {
    "bge_v2m3": {"model_name": "BAAI/bge-reranker-v2-m3", "batch_size": 16},
    "mmarco_l12": {"model_name": "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", "batch_size": 32},
    "mmarco_l12_int8": {"model_name": "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", "batch_size": 32,
                        "quantize": "int8_dynamic"},
    # Latency lever: half the token budget. Pairs are header-first (`doc_contextual`), so a cut
    # removes the END of a long syllabus chunk, never the course/term/programme fields.
    "mmarco_l12_ml256": {"model_name": "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", "batch_size": 32,
                         "max_length": 256},
}


def reranker_names() -> list[str]:
    out = [BASELINE, "metadata_rule"]
    for k in CROSS_ENCODERS:
        out += [k, f"fuse_{k}", f"gated_fuse_{k}", f"gated_{k}"]
    return out


def _ce_key(name: str) -> str | None:
    """The cross-encoder a reranker name depends on ('gated_fuse_bge_v2m3' -> 'bge_v2m3')."""
    base = name[len("gated_"):] if name.startswith("gated_") else name
    base = base[len("fuse_"):] if base.startswith("fuse_") else base
    return base if base in CROSS_ENCODERS else None


def build_cross_encoder(key: str, corpus, lexicon, device: str | None) -> CrossEncoderReranker:
    spec = {"max_length": 512, **CROSS_ENCODERS[key]}
    return CrossEncoderReranker(
        corpus, lexicon, name=key, doc_format="contextual", query_format="structured",
        device=device, **spec,
    )


def build_named(name: str, corpus, lexicon, device: str | None) -> Reranker:
    """A live (model-backed) reranker for a runner name, as production would build it."""
    key = _ce_key(name)
    inner_name = name[len("gated_"):] if name.startswith("gated_") else name
    ce = build_cross_encoder(key, corpus, lexicon, device)
    inner: Reranker = FusionReranker(inner_name, [ce, IdentityReranker()]) if inner_name.startswith("fuse_") else ce
    return SourceGatedReranker(name, inner) if name.startswith("gated_") else inner


class ScoredReranker(Reranker):
    """Replays cached pointwise scores (so depth 10 and 20 reuse one scoring pass)."""

    def __init__(self, name: str, scores: dict[str, float]) -> None:
        self.name = name
        self.scores = scores

    def rerank(self, query: str, candidates: Sequence[str], base) -> list[tuple[str, float]]:
        return sorted(((c, self.scores[c]) for c in candidates), key=lambda kv: (-kv[1], kv[0]))


def apply(reranker: Reranker, query: str, pool: list[tuple[str, float]], depth: int) -> list[str]:
    head, tail = pool[:depth], pool[depth:]
    reordered = reranker.rerank(query, [c for c, _ in head], head)
    assert {c for c, _ in reordered} == {c for c, _ in head}, "reranker must return a permutation"
    return [c for c, _ in reordered] + [c for c, _ in tail]


# --- pools ---------------------------------------------------------------------------------------

def build_pools(corpus, items: list[dict], first_stage: str) -> list[list[tuple[str, float]]]:
    cfg = config_from_name(first_stage)
    dense = None
    if cfg.dense_key:
        from retrieval_lab.dense import DENSE_CONFIGS, DenseIndex

        dense = DenseIndex(DENSE_CONFIGS[cfg.dense_key], corpus)
    fs = FirstStage(corpus, cfg, bm25f=BM25FIndex(corpus, tokenizer=tokenize_v2), dense=dense,
                    lexicon=build_program_lexicon(corpus), aliases=build_alias_lexicon(corpus.program_names))
    cache: dict = {}
    return [fs.search(it["question"], top=POOL_DEPTH,
                      allowed=scope_indices(corpus, it["scope_policy"], cache)) for it in items]


def load_or_build_pools(out_dir: Path, corpus, items, first_stage: str, pools_from: str | None):
    path = Path(pools_from).resolve() if pools_from else out_dir / "pools.jsonl"
    if path.exists():
        rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
        if rows and "top" in rows[0]:
            # A first-stage rankings file written by run_retrieval_v2 (rankings/<scope>/<cfg>.jsonl):
            # the same top-20 the benchmark scored. Only ranks matter downstream (identity and RRF
            # fusion are rank-based), so scores are the reciprocal rank.
            if Path(path).stem != first_stage:
                raise SystemExit(f"{path} is not a ranking of {first_stage}")
            rows = [{"id": r["id"], "first_stage": first_stage, "ids": r["top"][:POOL_DEPTH],
                     "scores": [1.0 / (k + 1) for k in range(len(r["top"][:POOL_DEPTH]))]} for r in rows]
        by_id = {r["id"]: r for r in rows}
        missing = [it["id"] for it in items if it["id"] not in by_id]
        if missing:
            raise SystemExit(f"{path} lacks {len(missing)} items; rebuild the pools")
        if by_id[items[0]["id"]].get("first_stage") != first_stage:
            raise SystemExit(f"{path} was built with a different first stage")
        return [[(c, s) for c, s in zip(by_id[it["id"]]["ids"], by_id[it["id"]]["scores"])] for it in items], path
    t0 = time.perf_counter()
    pools = build_pools(corpus, items, first_stage)
    with path.open("w", encoding="utf-8") as fh:
        for it, pool in zip(items, pools):
            fh.write(json.dumps({"id": it["id"], "first_stage": first_stage,
                                 "ids": [c for c, _ in pool], "scores": [round(float(s), 6) for _, s in pool]}) + "\n")
    print(f"pools: {len(pools)} built in {time.perf_counter() - t0:.1f}s -> {path}", flush=True)
    return pools, path


# --- latency ---------------------------------------------------------------------------------------

def time_reranker(make, items, pools, sample_idx, depth: int, first=None) -> dict:
    """Warm, single-query latency of `rerank` at a given depth (model load excluded, reported).

    With `first` (item index -> live first-stage pool) every sampled query is also timed end to
    end, first stage + rerank, in one process: Rule B.5 bounds that sum's p95 directly (a sum of
    two p95s is not a bound on the p95 of the sum).
    """
    reranker = make()
    t0 = time.perf_counter()
    for i in sample_idx[:3]:  # warm-up (lazy load + first kernels)
        apply(reranker, items[i]["question"], first(i) if first else pools[i], depth)
    warm = (time.perf_counter() - t0) * 1000.0
    lat, e2e, fs = [], [], []
    for i in sample_idx:
        t = time.perf_counter()
        pool = first(i) if first else pools[i]
        t1 = time.perf_counter()
        apply(reranker, items[i]["question"], pool, depth)
        t2 = time.perf_counter()
        lat.append((t2 - t1) * 1000.0)
        e2e.append((t2 - t) * 1000.0)
        fs.append((t1 - t) * 1000.0)
    a = np.array(lat)
    out = {"n": len(lat), "p50_ms": float(np.percentile(a, 50)), "p95_ms": float(np.percentile(a, 95)),
           "mean_ms": float(a.mean()), "warmup_ms_incl_load": warm}
    if first:
        out.update({"first_stage_p95_ms": float(np.percentile(fs, 95)),
                    "e2e_p50_ms": float(np.percentile(e2e, 50)), "e2e_p95_ms": float(np.percentile(e2e, 95))})
    inner = getattr(reranker, "inner", reranker)
    load = getattr(inner, "load_seconds", None)
    if load is None and isinstance(inner, FusionReranker):
        reranker = inner
        load = next((getattr(c, "load_seconds", None) for c in reranker.components
                     if getattr(c, "load_seconds", None)), None)
    if load:
        out["model_load_s"] = float(load)
    return out


# --- main ------------------------------------------------------------------------------------------

def run(args) -> None:
    corpus = load_corpus()
    lexicon = build_program_lexicon(corpus)
    items = load_items(args.split)
    if args.limit:
        items = items[: args.limit]
    if args.sample and args.sample < len(items):
        # Fixed-seed uniform subsample (dev exploration of slow models only; never on test).
        rng = np.random.default_rng(SEED)
        keep = sorted(rng.choice(len(items), size=args.sample, replace=False).tolist())
        items = [items[i] for i in keep]
    out_dir = OUT_ROOT / f"rerank_{args.split}__{args.tag}"
    out_dir.mkdir(parents=True, exist_ok=True)
    pools, pool_path = load_or_build_pools(out_dir, corpus, items, args.first_stage, args.pools_from)
    names = [n for n in args.rerankers.split(",") if n] if args.rerankers else reranker_names()
    if BASELINE not in names:
        names.insert(0, BASELINE)
    device = args.device or None

    # 1) one scoring pass per cross-encoder at depth 20, cached per item
    ce_scores: dict[str, list[dict[str, float]]] = {}
    ce_meta: dict[str, dict] = {}
    for key in CROSS_ENCODERS:
        if not any(_ce_key(n) == key for n in names):
            continue
        cached = Path(args.scores_from) / f"ce_scores_{key}.jsonl" if args.scores_from else None
        if cached and cached.exists():
            by_id = {r["id"]: r for r in map(json.loads, cached.read_text(encoding="utf-8").splitlines())}
            rows = []
            for it, pool in zip(items, pools):
                r = by_id[it["id"]]
                assert r["ids"] == [c for c, _ in pool], f"{cached} was scored on different pools"
                rows.append(dict(zip(r["ids"], r["scores"])))
            ce_scores[key] = rows
            ce_meta[key] = {"model": CROSS_ENCODERS[key]["model_name"], "scores_reused_from": str(cached)}
            print(f"[{key}] reused scores from {cached}", flush=True)
            continue
        ce = build_cross_encoder(key, corpus, lexicon, device)
        t0 = time.perf_counter()
        rows = []
        for i, (it, pool) in enumerate(zip(items, pools)):
            scored = ce.rerank(it["question"], [c for c, _ in pool], pool)
            rows.append(dict(scored))
            if (i + 1) % 100 == 0:
                print(f"  [{key}] scored {i + 1}/{len(items)} ({time.perf_counter() - t0:.0f}s)", flush=True)
        ce_scores[key] = rows
        # Persist (ids + scores only) so further fusions/gates can be scored without the model.
        with (out_dir / f"ce_scores_{key}.jsonl").open("w", encoding="utf-8") as fh:
            for it, pool, r in zip(items, pools, rows):
                ids = [c for c, _ in pool]
                fh.write(json.dumps({"id": it["id"], "ids": ids, "scores": [round(r[c], 6) for c in ids]}) + "\n")
        ce_meta[key] = {"model": CROSS_ENCODERS[key]["model_name"], "quantize": CROSS_ENCODERS[key].get("quantize"),
                        "device": "cpu" if CROSS_ENCODERS[key].get("quantize") else (device or "auto"),
                        "score_pass_s": round(time.perf_counter() - t0, 1),
                        "model_load_s": round(ce.load_seconds, 2), "truncation": ce.trunc.as_dict()}
        print(f"[{key}] scoring pass {ce_meta[key]['score_pass_s']}s", flush=True)
        del ce

    def reranker_for(name: str, i: int) -> Reranker:
        if name == BASELINE:
            return IdentityReranker()
        if name == "metadata_rule":
            return MetadataRuleReranker(corpus, lexicon)
        key = _ce_key(name)
        inner_name = name[len("gated_"):] if name.startswith("gated_") else name
        if inner_name.startswith("fuse_"):
            inner: Reranker = FusionReranker(inner_name, [ScoredReranker(key, ce_scores[key][i]), IdentityReranker()])
        else:
            inner = ScoredReranker(inner_name, ce_scores[key][i])
        return SourceGatedReranker(name, inner) if name.startswith("gated_") else inner

    # 2) quality at each depth
    slice_members: dict[str, list[int]] = {}
    for i, it in enumerate(items):
        for s in slices_for(it):
            slice_members.setdefault(s, []).append(i)
    per: dict[str, dict[str, np.ndarray]] = {}
    summary: dict[str, dict] = {}
    slices: dict[str, dict] = {}
    for name in names:
        for depth in DEPTHS:
            if name == BASELINE and depth != DEPTHS[0]:
                continue
            label = name if name == BASELINE else f"{name}@{depth}"
            mat = {m: np.zeros(len(items)) for m in METRICS}
            for i, it in enumerate(items):
                ranked = apply(reranker_for(name, i), it["question"], pools[i], depth)
                sc = score(ranked, set(it["expected_chunk_ids"]))
                for m in METRICS:
                    mat[m][i] = sc[m]
            per[label] = mat
            summary[label] = {m: float(mat[m].mean()) for m in METRICS}
            slices[label] = {s: {m: float(mat[m][idx].mean()) for m in ("hit@1", "hit@5", "mrr@10")} | {"n": len(idx)}
                             for s, idx in sorted(slice_members.items())}
            print(f"  {label:26s} hit@1={summary[label]['hit@1']:.4f} hit@5={summary[label]['hit@5']:.4f} "
                  f"mrr={summary[label]['mrr@10']:.4f} hit@10={summary[label]['hit@10']:.4f}", flush=True)
    sig = {label: {m: paired(per[BASELINE][m], per[label][m]) for m in ("hit@1", "hit@5", "mrr@10", "hit@10")}
           for label in per if label != BASELINE}

    # 3) latency on a fixed sample
    latency: dict[str, dict] = {}
    if args.latency_n:
        rng = np.random.default_rng(SEED)
        sample = sorted(rng.choice(len(items), size=min(args.latency_n, len(items)), replace=False).tolist())
        first = None
        if args.e2e_latency:
            # The live first stage, built exactly as production builds it (no cold dense build).
            cfg = config_from_name(args.first_stage)
            dense = None
            if cfg.dense_key:
                from retrieval_lab.dense import DENSE_CONFIGS, DenseIndex

                dense = DenseIndex(DENSE_CONFIGS[cfg.dense_key], corpus, allow_build=False)
            live = FirstStage(corpus, cfg, bm25f=BM25FIndex(corpus, tokenizer=tokenize_v2), dense=dense,
                              lexicon=lexicon, aliases=build_alias_lexicon(corpus.program_names))
            scope_cache: dict = {}

            def first(i: int):
                return live.search(items[i]["question"], top=POOL_DEPTH,
                                   allowed=scope_indices(corpus, items[i]["scope_policy"], scope_cache))
        for name in names:
            if name == BASELINE:
                continue
            for depth in DEPTHS:
                if name == "metadata_rule":
                    make = lambda: MetadataRuleReranker(corpus, lexicon)  # noqa: E731
                else:
                    make = lambda name=name: build_named(name, corpus, lexicon, device)
                latency[f"{name}@{depth}"] = time_reranker(make, items, pools, sample, depth, first)
                print(f"  latency {name}@{depth}: p50={latency[f'{name}@{depth}']['p50_ms']:.0f} ms "
                      f"p95={latency[f'{name}@{depth}']['p95_ms']:.0f} ms", flush=True)

    split_path = PROJECT_ROOT / "data" / "benchmark" / f"retrieval_v2_{args.split}.jsonl"
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (out_dir / "slices.json").write_text(json.dumps(slices, indent=2), encoding="utf-8")
    (out_dir / "significance.json").write_text(json.dumps(sig, indent=2), encoding="utf-8")
    if latency:
        (out_dir / "latency.json").write_text(json.dumps({"latency": latency, "hardware": hardware()}, indent=2),
                                              encoding="utf-8")
    (out_dir / "manifest.json").write_text(json.dumps({
        "benchmark": "retrieval_v2 reranking", "split": args.split, "n_items": len(items),
        "dataset_sha256": sha256(split_path), "corpus_fingerprint": corpus.fingerprint,
        "first_stage": args.first_stage, "pool_depth": POOL_DEPTH, "depths": list(DEPTHS),
        "pools_file": str(pool_path.relative_to(PROJECT_ROOT)), "pools_sha256": sha256(pool_path),
        "rerankers": names, "cross_encoders": ce_meta, "scope": "scope_policy",
        "runner_sha256": sha256(Path(__file__)), "git": git_state(), "hardware": hardware(),
        "preregistration_sha256": sha256(PROJECT_ROOT / "docs" / "retrieval_v2_preregistration.md"),
        "bootstrap": {"resamples": 10000, "seed": SEED}, "latency_sample": args.latency_n,
        "e2e_latency": bool(args.e2e_latency),
        "item_subsample": args.sample or None,
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "artifacts_sha256": artifact_digests(out_dir),
    }, indent=2), encoding="utf-8")
    print(f"wrote {out_dir}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", default="dev", choices=["train", "dev", "test"])
    ap.add_argument("--first-stage", default="bm25f_meta")
    ap.add_argument("--rerankers", default="")
    ap.add_argument("--pools-from", default="")
    ap.add_argument("--scores-from", default="", help="dir with ce_scores_<key>.jsonl to reuse")
    ap.add_argument("--device", default="", help="cpu | mps | (empty = auto)")
    ap.add_argument("--latency-n", type=int, default=100)
    ap.add_argument("--e2e-latency", action="store_true",
                    help="also time first stage + rerank end to end (Rule B.5) with the live first stage")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sample", type=int, default=0, help="seeded random subsample (dev only)")
    ap.add_argument("--tag", default="run")
    args = ap.parse_args()
    if args.split == "test" and (args.sample or args.limit):
        raise SystemExit("test is scored in full, once (preregistration); no --sample/--limit")
    if args.device:
        os.environ["RETRIEVAL_LAB_DEVICE"] = args.device
    run(args)


if __name__ == "__main__":
    main()
