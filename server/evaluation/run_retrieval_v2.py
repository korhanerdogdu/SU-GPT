from __future__ import annotations

"""
Retrieval benchmark v2 runner: first-stage systems on the frozen v2 splits.

Every system is a `retrieval_lab.pipeline.FirstStageConfig` and is scored through
`pipeline.combine`, the same function production calls, on component rankings computed once
per (query variant, scope) and shared by every configuration. Sharing the arms is what makes a
68-configuration sweep cheap, and it guarantees that two configurations differ ONLY in the
choice under test (fusion constant, weight, model, expansion) - never in scope or candidate set.

Scoping: each item's `scope_policy` (or `scope_none`) is converted to allowed corpus indices
with `modules.lab_retriever._matches`, the predicate production applies, and is passed as a
pre-filter to every arm (CLAUDE.md section 3).

Outputs (no question text, no chunk text - ids, metrics and digests only):
    outputs/retrieval_v2/<split>__<tag>/summary.json        metrics per config x scope
    outputs/retrieval_v2/<split>__<tag>/slices.json         per-slice metrics
    outputs/retrieval_v2/<split>__<tag>/significance.json   paired bootstrap vs the incumbent
    outputs/retrieval_v2/<split>__<tag>/rankings/<scope>/<config>.jsonl   top-20 ids per query
    outputs/retrieval_v2/<split>__<tag>/manifest.json       dataset digest, corpus fingerprint,
                                                             configs, commit, hardware

Usage (from repo root):
    .venv/bin/python server/evaluation/run_retrieval_v2.py --split dev --grid dev --tag sweep
    .venv/bin/python server/evaluation/run_retrieval_v2.py --split test --configs a,b,c --tag final
    .venv/bin/python server/evaluation/run_retrieval_v2.py --latency --configs a,b --tag lat
"""

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

SERVER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_ROOT))

from retrieval_lab.corpus import PROJECT_ROOT, load_corpus  # noqa: E402
from retrieval_lab.expansion import build_alias_lexicon, variants  # noqa: E402
from retrieval_lab.fusion import build_program_lexicon  # noqa: E402
from retrieval_lab.pipeline import Arms, FirstStage, FirstStageConfig, combine  # noqa: E402
from retrieval_lab.sparse import BM25FIndex, build_bm25  # noqa: E402
from retrieval_lab.text import extract_course_codes, tokenize_v2  # noqa: E402

OUT_ROOT = PROJECT_ROOT / "outputs" / "retrieval_v2"
BENCH = PROJECT_ROOT / "data" / "benchmark"
SEED = 20261205
DEPTH = 200
SAVE_DEPTH = 20
SCOPES = ("scope_policy", "scope_none")
INCUMBENT = "bm25f_meta_legacy"  # the deployed system (preregistration: incumbent)
DENSE_KEYS = ("e5_small", "e5_base", "minilm_multi", "bge_m3_256")


# --- configs -----------------------------------------------------------------------------

def reference_configs() -> dict[str, FirstStageConfig]:
    C = FirstStageConfig
    out = {
        "bm25f": C("bm25f", metadata_boost=False),
        "bm25f_meta": C("bm25f_meta"),
        # The previously deployed system, byte-for-byte: source-blind record-type boost.
        "bm25f_meta_legacy": C("bm25f_meta_legacy", record_policy="legacy"),
        "bm25f_meta_qxrewrite": C("bm25f_meta_qxrewrite", expansion="rewrite"),
        "bm25f_meta_qxmulti": C("bm25f_meta_qxmulti", expansion="multi"),
    }
    for key in DENSE_KEYS:
        out[f"dense_{key}"] = C(f"dense_{key}", sparse=False, dense_key=key, metadata_boost=False)
        out[f"hybrid_{key}"] = C(f"hybrid_{key}", dense_key=key, metadata_boost=False)
        out[f"hybrid_{key}_meta"] = C(f"hybrid_{key}_meta", dense_key=key)
        out[f"hybrid_{key}_meta_legacy"] = C(f"hybrid_{key}_meta_legacy", dense_key=key, record_policy="legacy")
    return out


def grid_configs(dense_available: list[str]) -> dict[str, FirstStageConfig]:
    """Dev exploration grid (preregistered space: RRF k, weights, boost, expansion)."""
    out = dict(reference_configs())
    C = FirstStageConfig
    for key in dense_available:
        for k in (10, 30, 60, 100):
            for ws, wd in ((1, 1), (2, 1), (1, 2)):
                for qx in ("none", "rewrite", "multi"):
                    name = f"hybrid_{key}_meta_k{k}_w{ws}{wd}" + ("" if qx == "none" else f"_qx{qx}")
                    out[name] = C(name, dense_key=key, rrf_k=k, sparse_weight=float(ws),
                                  dense_weight=float(wd), expansion=qx)
    return {n: c for n, c in out.items() if not c.dense_key or c.dense_key in dense_available}


def config_from_name(name: str) -> FirstStageConfig:
    """Rebuild any config the grid can produce from its name (used by --configs)."""
    grid = grid_configs(list(DENSE_KEYS))
    if name not in grid:
        raise SystemExit(f"unknown config {name!r}")
    return grid[name]


# --- data ---------------------------------------------------------------------------------

def load_items(split: str, prefix: str = "retrieval_v2") -> list[dict]:
    path = BENCH / f"{prefix}_{split}.jsonl"
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def artifact_digests(out_dir: Path) -> dict[str, str]:
    """sha256 of every per-query artifact (rankings, pools, cross-encoder scores) in a run dir.

    The bulky per-query files are git-ignored; their digests live in the committed manifest so a
    regenerated file can be checked byte-for-byte against the run that produced the summary.
    """
    return {str(p.relative_to(out_dir)): sha256(p) for p in sorted(out_dir.rglob("*.jsonl"))
            if "_dense_cache" not in p.parts}


def scope_indices(corpus, where: dict | None, cache: dict[str, set[int] | None]) -> set[int] | None:
    from modules.lab_retriever import _matches  # the production predicate, not a copy

    if not where:
        return None
    key = json.dumps(where, sort_keys=True)
    if key not in cache:
        cache[key] = {i for i, c in enumerate(corpus.chunks) if _matches(c.meta, where)}
    return cache[key]


def slices_for(item: dict) -> list[str]:
    out = ["all", f"source:{item['source']}", f"lang:{item['language']}", f"family:{item['family']}"]
    if item.get("hard_negative"):
        out.append("hard_negative")
    out.append("template_heldout" if item.get("template_heldout") else "template_shared")
    out.append("multi_evidence" if item.get("multi_evidence") else "single_evidence")
    if extract_course_codes(item["question"]):
        out.append("has_course_code")
    return out


# --- metrics ------------------------------------------------------------------------------

METRICS = ("hit@1", "hit@3", "hit@5", "hit@10", "hit@20", "recall@5", "recall@10", "mrr@10", "ndcg@10")


def score(ranked: list[str], gold: set[str]) -> dict[str, float]:
    import math

    first = next((i for i, c in enumerate(ranked[:20], 1) if c in gold), None)
    out = {f"hit@{k}": float(first is not None and first <= k) for k in (1, 3, 5, 10, 20)}
    for k in (5, 10):
        out[f"recall@{k}"] = len(gold & set(ranked[:k])) / len(gold)
    out["mrr@10"] = 1.0 / first if first and first <= 10 else 0.0
    dcg = sum(1.0 / math.log2(i + 1) for i, c in enumerate(ranked[:10], 1) if c in gold)
    ideal = sum(1.0 / math.log2(i + 1) for i in range(1, min(len(gold), 10) + 1))
    out["ndcg@10"] = dcg / ideal if ideal else 0.0
    return out


def paired(base: np.ndarray, cand: np.ndarray, *, n_boot: int = 10000, seed: int = SEED) -> dict:
    """Paired bootstrap CI (resampling queries) + two-sided sign-flip permutation p."""
    d = cand - base
    n = len(d)
    rng = np.random.default_rng(seed)
    means = np.empty(n_boot)
    for s in range(0, n_boot, 1000):
        idx = rng.integers(0, n, size=(min(1000, n_boot - s), n))
        means[s:s + idx.shape[0]] = d[idx].mean(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    obs = abs(d.mean())
    rng2 = np.random.default_rng(seed + 1)
    extreme = 0
    for s in range(0, 10000, 1000):
        signs = rng2.choice(np.array([-1.0, 1.0]), size=(1000, n))
        extreme += int((np.abs((signs * d).mean(axis=1)) >= obs - 1e-12).sum())
    return {
        "n": int(n), "base": float(base.mean()), "cand": float(cand.mean()), "delta": float(d.mean()),
        "ci_low": float(lo), "ci_high": float(hi), "p_perm": (extreme + 1) / 10001,
        "improved": int((d > 0).sum()), "harmed": int((d < 0).sum()), "tied": int((d == 0).sum()),
        "significant": bool(lo > 0 or hi < 0),
    }


# --- provenance ------------------------------------------------------------------------------

def git_state() -> dict:
    def run(*args: str) -> str:
        try:
            return subprocess.check_output(["git", "-C", str(PROJECT_ROOT), *args], text=True).strip()
        except Exception:
            return "unknown"

    status = run("status", "--porcelain")
    return {"commit": run("rev-parse", "HEAD"), "working_tree_dirty": bool(status and status != "unknown")}


def hardware() -> dict:
    import os

    info = {"platform": platform.platform(), "machine": platform.machine(), "python": sys.version.split()[0]}
    try:
        import torch

        info["torch"] = torch.__version__
        info["torch_threads"] = torch.get_num_threads()
        info["mps_available"] = bool(torch.backends.mps.is_available())
    except Exception:
        pass
    info["retrieval_lab_device"] = os.getenv("RETRIEVAL_LAB_DEVICE", "auto")
    return info


# --- arm computation ---------------------------------------------------------------------------

class ArmStore:
    """Component rankings per (arm, query text, scope); computed once, reused by every config."""

    def __init__(self, corpus, items: list[dict], dense_keys: list[str]) -> None:
        self.corpus = corpus
        self.items = items
        self.lexicon = build_program_lexicon(corpus)
        self.aliases = build_alias_lexicon(corpus.program_names)
        print("building BM25F / BM25 indices...", flush=True)
        self.bm25f = BM25FIndex(corpus, tokenizer=tokenize_v2)
        self.bm25 = build_bm25(corpus, tokenizer=tokenize_v2)
        self.scope_cache: dict[str, set[int] | None] = {}
        self.texts: dict[tuple[int, str], list[str]] = {}
        self.meta_query: dict[tuple[int, str], str] = {}
        for i, it in enumerate(items):
            for mode in ("none", "rewrite", "multi"):
                t, m = variants(it["question"], mode, self.aliases)
                self.texts[(i, mode)] = t
                self.meta_query[(i, mode)] = m
        self.sparse: dict[tuple[str, str], list[tuple[str, float]]] = {}
        self.bm25_rank: dict[tuple[str, str], list[tuple[str, float]]] = {}
        self.dense: dict[tuple[str, str, str], list[tuple[str, float]]] = {}
        self.dense_keys = dense_keys

    def allowed(self, item: dict, scope: str) -> set[int] | None:
        return scope_indices(self.corpus, item.get(scope), self.scope_cache)

    def compute(self) -> None:
        t0 = time.perf_counter()
        uniq_texts = sorted({t for v in self.texts.values() for t in v})
        for scope in SCOPES:
            for i, it in enumerate(self.items):
                allowed = self.allowed(it, scope)
                for t in {t for m in ("none", "rewrite", "multi") for t in self.texts[(i, m)]}:
                    key = (t, self._skey(it, scope))
                    if key not in self.sparse:
                        hits = self.bm25f.search(tokenize_v2(t), top=DEPTH, allowed=allowed)
                        self.sparse[key] = [(h.chunk_id, h.score) for h in hits]
                key = (it["question"], self._skey(it, scope))
                if key not in self.bm25_rank:
                    hits = self.bm25.search(tokenize_v2(it["question"]), top=DEPTH, allowed=allowed)
                    self.bm25_rank[key] = [(h.chunk_id, h.score) for h in hits]
        print(f"sparse arms: {len(self.sparse)} rankings in {time.perf_counter() - t0:.1f}s", flush=True)
        for dk in self.dense_keys:
            self._compute_dense(dk, uniq_texts)

    def _skey(self, item: dict, scope: str) -> str:
        return json.dumps(item.get(scope), sort_keys=True)

    def _compute_dense(self, dk: str, uniq_texts: list[str]) -> None:
        from retrieval_lab.dense import DENSE_CONFIGS, DenseIndex

        t0 = time.perf_counter()
        index = DenseIndex(DENSE_CONFIGS[dk], self.corpus)
        vecs = index.encode_queries(uniq_texts)
        vec_of = dict(zip(uniq_texts, vecs))
        for scope in SCOPES:
            for i, it in enumerate(self.items):
                allowed = self.allowed(it, scope)
                for t in {t for m in ("none", "rewrite", "multi") for t in self.texts[(i, m)]}:
                    key = (dk, t, self._skey(it, scope))
                    if key not in self.dense:
                        self.dense[key] = index.search_vector(vec_of[t], top=DEPTH, allowed=allowed)
        print(f"dense arms [{dk}]: {time.perf_counter() - t0:.1f}s", flush=True)
        del index

    def arms(self, i: int, scope: str, cfg: FirstStageConfig) -> Arms:
        it = self.items[i]
        sk = self._skey(it, scope)
        texts = self.texts[(i, cfg.expansion)]
        a = Arms(meta_query=self.meta_query[(i, cfg.expansion)])
        if cfg.sparse:
            a.sparse = [self.sparse[(t, sk)] for t in texts]
        if cfg.dense_key:
            a.dense = [self.dense[(cfg.dense_key, t, sk)] for t in texts]
        return a

    def ranking(self, i: int, scope: str, cfg_name: str, cfg: FirstStageConfig | None) -> list[str]:
        if cfg_name == "bm25":
            return [c for c, _ in self.bm25_rank[(self.items[i]["question"], self._skey(self.items[i], scope))]]
        r = combine(cfg, self.arms(i, scope, cfg), self.corpus, self.lexicon, DEPTH)
        return [c for c, _ in r]


# --- evaluation ---------------------------------------------------------------------------------

def evaluate(store: ArmStore, configs: dict[str, FirstStageConfig | None], out_dir: Path) -> dict:
    items = store.items
    per: dict[str, dict[str, dict[str, np.ndarray]]] = {}
    summary: dict[str, dict] = {}
    slices: dict[str, dict] = {}
    slice_members: dict[str, list[int]] = {}
    for i, it in enumerate(items):
        for s in slices_for(it):
            slice_members.setdefault(s, []).append(i)
    for scope in SCOPES:
        (out_dir / "rankings" / scope).mkdir(parents=True, exist_ok=True)
        for name, cfg in configs.items():
            rows = []
            mat = {m: np.zeros(len(items)) for m in METRICS}
            for i, it in enumerate(items):
                ranked = store.ranking(i, scope, name, cfg)
                sc = score(ranked, set(it["expected_chunk_ids"]))
                for m in METRICS:
                    mat[m][i] = sc[m]
                rows.append({"id": it["id"], "top": ranked[:SAVE_DEPTH], **{m: sc[m] for m in ("hit@1", "hit@5", "mrr@10")}})
            with (out_dir / "rankings" / scope / f"{name}.jsonl").open("w", encoding="utf-8") as fh:
                for r in rows:
                    fh.write(json.dumps(r) + "\n")
            per.setdefault(scope, {})[name] = mat
            summary.setdefault(scope, {})[name] = {m: float(mat[m].mean()) for m in METRICS}
            slices.setdefault(scope, {})[name] = {
                s: {m: float(mat[m][idx].mean()) for m in ("hit@1", "hit@5", "hit@10", "mrr@10", "ndcg@10")} | {"n": len(idx)}
                for s, idx in sorted(slice_members.items())
            }
        print(f"[{scope}] scored {len(configs)} configs", flush=True)
    sig: dict[str, dict] = {}
    for scope in SCOPES:
        base = per[scope].get(INCUMBENT)
        if base is None:
            continue
        for name in configs:
            if name == INCUMBENT:
                continue
            sig.setdefault(scope, {})[name] = {
                m: paired(base[m], per[scope][name][m]) for m in ("hit@5", "hit@1", "mrr@10", "ndcg@10", "hit@10")
            }
    return {"summary": summary, "slices": slices, "significance": sig, "per": per}


def write_manifest(out_dir: Path, args, corpus, configs, split_path: Path, extra: dict | None = None) -> None:
    from retrieval_lab.dense import CACHE_DIR

    manifest = {
        "benchmark": "retrieval_v2",
        "split": args.split,
        "dataset_file": str(split_path.relative_to(PROJECT_ROOT)),
        "dataset_sha256": sha256(split_path),
        "corpus_fingerprint": corpus.fingerprint,
        "corpus_chunks": len(corpus),
        "configs": {n: (asdict(c) if c else {"name": n, "kind": "plain_bm25_tokenize_v2"}) for n, c in configs.items()},
        "dense_caches": sorted(p.name for p in CACHE_DIR.glob(f"*__{corpus.fingerprint}.npy")),
        "runner": "server/evaluation/run_retrieval_v2.py",
        "runner_sha256": sha256(Path(__file__)),
        # The frozen protocol (with its dated addendum) as it stood when this run was scored.
        "preregistration_sha256": sha256(PROJECT_ROOT / "docs" / "retrieval_v2_preregistration.md"),
        "git": git_state(),
        "hardware": hardware(),
        "bootstrap": {"resamples": 10000, "seed": SEED, "ci": "percentile 95%", "permutation": 10000},
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        **(extra or {}),
        "artifacts_sha256": artifact_digests(out_dir),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


# --- latency ---------------------------------------------------------------------------------------

def measure_latency(corpus, items: list[dict], names: list[str], n: int, out_dir: Path) -> dict:
    """Warm single-query latency of FirstStage.search (the production call), policy scope."""
    from retrieval_lab.dense import DENSE_CONFIGS, DenseIndex

    lexicon = build_program_lexicon(corpus)
    aliases = build_alias_lexicon(corpus.program_names)
    bm25f = BM25FIndex(corpus, tokenizer=tokenize_v2)
    dense_cache: dict[str, Any] = {}
    scope_cache: dict[str, set[int] | None] = {}
    rng = np.random.default_rng(SEED)
    sample = [items[i] for i in sorted(rng.choice(len(items), size=min(n, len(items)), replace=False))]
    out = {}
    for name in names:
        cfg = config_from_name(name)
        dense = None
        if cfg.dense_key:
            if cfg.dense_key not in dense_cache:
                dense_cache[cfg.dense_key] = DenseIndex(DENSE_CONFIGS[cfg.dense_key], corpus)
            dense = dense_cache[cfg.dense_key]
        fs = FirstStage(corpus, cfg, bm25f=bm25f, dense=dense, lexicon=lexicon, aliases=aliases)
        for it in sample[:5]:  # warm-up: model load, first MPS/CPU kernels
            fs.search(it["question"], top=20, allowed=scope_indices(corpus, it["scope_policy"], scope_cache))
        lat, sp, de = [], [], []
        for it in sample:
            allowed = scope_indices(corpus, it["scope_policy"], scope_cache)
            t0 = time.perf_counter()
            arms = fs.arms(it["question"], allowed, cfg.candidate_depth)
            combine(cfg, arms, corpus, lexicon, cfg.candidate_depth)
            lat.append((time.perf_counter() - t0) * 1000.0)
            sp.append(arms.timings_ms["sparse"])
            de.append(arms.timings_ms["dense"])
        a = np.array(lat)
        out[name] = {
            "n": len(lat), "p50_ms": float(np.percentile(a, 50)), "p95_ms": float(np.percentile(a, 95)),
            "mean_ms": float(a.mean()), "sparse_p95_ms": float(np.percentile(sp, 95)),
            "dense_p95_ms": float(np.percentile(de, 95)),
        }
        print(f"  {name}: p50={out[name]['p50_ms']:.1f} ms  p95={out[name]['p95_ms']:.1f} ms", flush=True)
    (out_dir / "latency.json").write_text(json.dumps({"latency": out, "hardware": hardware()}, indent=2), encoding="utf-8")
    return out


# --- query view ------------------------------------------------------------------------------------------

def production_view(items: list[dict]) -> list[dict]:
    """Replace each question by the query production actually retrieves with.

    Calls main._retrieval_query_for_intent itself (not a copy), with the item's canonical intent
    and programme, so the ablation measures exactly what /ask sends to modules.retrieval_modes.
    The course-recommendation branch is not exercised (no v2 family maps to it).
    """
    import main as app_main  # heavy import; only for this view

    out = []
    for it in items:
        q = app_main._retrieval_query_for_intent(it["question"], it["intent"], program=it.get("program"))
        out.append({**it, "question": q})
    return out


# --- main ----------------------------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", default="dev", choices=["train", "dev", "test"])
    ap.add_argument("--grid", default="", help="'dev' = full preregistered exploration grid")
    ap.add_argument("--configs", default="", help="comma-separated config names (plus 'bm25')")
    ap.add_argument("--dense", default="e5_small", help="comma-separated dense keys to compute arms for")
    ap.add_argument("--tag", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--latency", action="store_true")
    ap.add_argument("--latency-n", type=int, default=200)
    ap.add_argument("--query-view", default="raw", choices=["raw", "production"],
                    help="raw = the student's question; production = the intent-suffixed query "
                         "main.py hands to retrieval (main._retrieval_query_for_intent)")
    args = ap.parse_args()

    corpus = load_corpus()
    split_path = BENCH / f"retrieval_v2_{args.split}.jsonl"
    items = load_items(args.split)
    if args.limit:
        items = items[: args.limit]
    if args.query_view == "production":
        items = production_view(items)
    tag = args.tag or time.strftime("%Y%m%dT%H%M%S")
    out_dir = OUT_ROOT / f"{args.split}__{tag}"
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.latency:
        names = [n for n in args.configs.split(",") if n and n != "bm25"]
        measure_latency(corpus, items, names, args.latency_n, out_dir)
        write_manifest(out_dir, args, corpus, {n: config_from_name(n) for n in names}, split_path,
                       {"mode": "latency", "latency_sample": args.latency_n})
        return

    dense_keys = [k for k in args.dense.split(",") if k]
    if args.grid == "dev":
        configs: dict[str, FirstStageConfig | None] = {"bm25": None, **grid_configs(dense_keys)}
    else:
        names = [n for n in args.configs.split(",") if n]
        configs = {n: (None if n == "bm25" else config_from_name(n)) for n in names}
        needed = {c.dense_key for c in configs.values() if c and c.dense_key}
        dense_keys = sorted(set(dense_keys) | needed) if args.dense else sorted(needed)
        dense_keys = [k for k in dense_keys if k in needed]
    store = ArmStore(corpus, items, dense_keys)
    store.compute()
    res = evaluate(store, configs, out_dir)
    (out_dir / "summary.json").write_text(json.dumps(res["summary"], indent=2), encoding="utf-8")
    (out_dir / "slices.json").write_text(json.dumps(res["slices"], indent=2), encoding="utf-8")
    (out_dir / "significance.json").write_text(json.dumps(res["significance"], indent=2), encoding="utf-8")
    write_manifest(out_dir, args, corpus, configs, split_path,
                   {"n_items": len(items), "dense_keys": dense_keys, "query_view": args.query_view})
    top = sorted(res["summary"]["scope_policy"].items(), key=lambda kv: -kv[1]["hit@5"])[:15]
    for name, m in top:
        print(f"  {name:45s} hit@5={m['hit@5']:.4f} hit@1={m['hit@1']:.4f} mrr={m['mrr@10']:.4f} ndcg={m['ndcg@10']:.4f}")
    print(f"wrote {out_dir}")


if __name__ == "__main__":
    main()
