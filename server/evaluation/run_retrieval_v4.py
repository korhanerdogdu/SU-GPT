from __future__ import annotations

"""
Retrieval benchmark v4 runner: whole retrieval stacks (first stage x second stage) on v4 splits.

Protocol: docs/retrieval_v4_preregistration.md (written before any v4 number was computed).
A copy of run_retrieval_v3.py (frozen: its hash is in the v3 manifests) with the v4 systems,
P0 = the stack deployed after v3, the structural_v4 router as the reranker gate for that
policy, a per-source slice guard in the selection rule, and ``--bench retrieval_v3`` to score
the already-read v3 test split as an external wording check (reported, never selecting).

* Systems = FIRST_STAGES x RERANKERS. Every first stage is a ``retrieval_lab.pipeline``
  ``FirstStageConfig`` scored through ``pipeline.combine`` (the function production calls) on
  component rankings computed once per (query variant, scope) and shared by every config
  (``run_retrieval_v2.ArmStore``). Every reranker is the production class
  (``retrieval_lab.rerank.SourceGatedReranker`` / ``FusionReranker``) replaying cached
  cross-encoder scores, so first stages differ only in the choice under test and rerankers only
  reorder the top ``depth`` of the same pool (the tail is kept, as in production).
* Scope: each item's ``scope_policy`` (the production profile filter) for every system.
* P0 = the stack deployed before this study: v3 first stage (term policy, cue3, dedup2) +
  gated_fuse_mmarco_l12 @ 10.
* Metrics: Hit@k and Recall@k separately for k = 1, 5, 6, 10 (6 = the production context budget,
  RERANK_TOP_K = FINAL_CONTEXT_TOP_K = 6), MRR@10. Recall@k = |gold in top k| / min(|gold|, k)
  (capped, so k=1 is reachable), and recall_full@10 = |gold in top 10| / |gold|.
  95% percentile-bootstrap CIs (2,000 resamples of queries) and n for every number; paired
  bootstrap + sign-flip permutation against P0 for the primary metrics.
* The test split may be scored exactly once (``--split test --confirm-single-test-run``); the
  runner refuses when a test output already exists.

Outputs (ids, metrics, digests only; no question or chunk text):
    outputs/retrieval_v4/<split>__<tag>/{summary,slices,significance,manifest}.json,
    rankings/<system>.jsonl (top-20 ids), ce_scores_mmarco_l12.jsonl

Usage (repo root; heavy -> run through the lock + memory guard):
    .venv/bin/python server/evaluation/run_retrieval_v4.py --split dev --tag select
    .venv/bin/python server/evaluation/run_retrieval_v4.py --decide outputs/retrieval_v4/dev__select
    .venv/bin/python server/evaluation/run_retrieval_v4.py --split test --systems P0,<winner> \
        --tag final --confirm-single-test-run
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

SERVER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_ROOT))
sys.path.insert(0, str(SERVER_ROOT / "evaluation"))

import run_retrieval_v2 as v2  # noqa: E402
from run_reranking_v2 import CROSS_ENCODERS, ScoredReranker, apply, build_cross_encoder  # noqa: E402
from retrieval_lab.corpus import PROJECT_ROOT, load_corpus  # noqa: E402
from retrieval_lab.pipeline import FirstStageConfig  # noqa: E402
from retrieval_lab.fusion import structural_lexicon, structural_route  # noqa: E402
from retrieval_lab.rerank import FusionReranker, IdentityReranker, Reranker, SourceGatedReranker  # noqa: E402

OUT_ROOT = PROJECT_ROOT / "outputs" / "retrieval_v4"
BENCH = PROJECT_ROOT / "data" / "benchmark"
PREFIX = "retrieval_v4"
SEED = 20261209
POOL = 20
CE_KEY = "mmarco_l12"
KS = (1, 5, 6, 10)
METRICS = tuple(f"hit@{k}" for k in KS) + tuple(f"recall@{k}" for k in KS) + ("recall_full@10", "mrr@10")
PRIMARY = ("hit@5", "recall@10", "hit@1")
P0 = "fs_v3+gated_fuse@10"
SLICE_GUARD = 0.02   # no source slice may lose more than this in dev Hit@5 (v3 addendum A lesson)


def first_stages() -> dict[str, FirstStageConfig]:
    v2 = FirstStageConfig("fs_v2", dense_key="e5_small", rrf_k=10, expansion="rewrite")
    v3 = v2.with_(name="fs_v3", syllabus_term_policy=True, record_policy="source_aware_v3", course_dedup=2)
    v4 = v3.with_(name="fs_v4", record_policy="structural_v4")
    return {
        "fs_v2": v2,                                        # v2 winner (reference)
        "fs_v3": v3,                                        # deployed after v3 (P0)
        "fs_v4": v4,                                        # structural record routing
        "fs_v4_nodedup": v4.with_(name="fs_v4_nodedup", course_dedup=0),
        "fs_v4_cb2": v4.with_(name="fs_v4_cb2", course_boost=2.0),
    }


# reranker label -> (gated, fused, depth); None = first-stage order
RERANKERS: dict[str, tuple[bool, bool, int] | None] = {
    "off": None,
    "gated_fuse@10": (True, True, 10),
    "fuse@10": (False, True, 10),
}


def system_names() -> list[str]:
    return [f"{f}+{r}" for f in first_stages() for r in RERANKERS]


def load_items(split: str, prefix: str = PREFIX) -> list[dict]:
    path = BENCH / f"{prefix}_{split}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def score(ranked: list[str], gold: set[str]) -> dict[str, float]:
    first = next((i for i, c in enumerate(ranked[:10], 1) if c in gold), None)
    out = {f"hit@{k}": float(first is not None and first <= k) for k in KS}
    for k in KS:
        out[f"recall@{k}"] = len(gold & set(ranked[:k])) / min(len(gold), k)
    out["recall_full@10"] = len(gold & set(ranked[:10])) / len(gold)
    out["mrr@10"] = 1.0 / first if first else 0.0
    return out


def boot_ci(values: np.ndarray, n_boot: int = 2000, seed: int = SEED) -> tuple[float, float]:
    if len(values) == 0:
        return (float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(values), size=(n_boot, len(values)))
    lo, hi = np.percentile(values[idx].mean(axis=1), [2.5, 97.5])
    return float(lo), float(hi)


def slices_for(item: dict) -> list[str]:
    out = ["all", f"qtype:{item['qtype']}", f"family:{item['family']}", f"source:{item['source']}",
           f"lang:{item['language']}",
           "template_heldout" if item.get("template_heldout") else "template_shared",
           "multi_evidence" if item.get("multi_evidence") else "single_evidence"]
    if item.get("hard_negative"):
        out.append("hard_negative")
    if item.get("profile_style"):
        out.append("profile_style")
    if item.get("academic_term"):
        out.append(f"academic_term:{item['academic_term']}")
    if item.get("curriculum_term"):
        out.append(f"curriculum_term:{item['curriculum_term']}")
    return out


def reranker(label: str, scores: dict[str, float], extended_cues: bool = False, route=None) -> Reranker:
    spec = RERANKERS[label]
    if spec is None:
        return IdentityReranker()
    gated, fused, _depth = spec
    inner: Reranker = ScoredReranker(CE_KEY, scores)
    if fused:
        inner = FusionReranker(f"fuse_{CE_KEY}", [inner, IdentityReranker()])
    if not gated:
        return inner
    return SourceGatedReranker(f"gated_{CE_KEY}", inner, extended_cues=extended_cues, route=route)


def run(args) -> None:
    split = args.split
    bench = args.bench
    external = bench != PREFIX
    out_dir = OUT_ROOT / (f"external_{bench}_{split}__{args.tag}" if external else f"{split}__{args.tag}")
    if split == "test" and not external:
        if not args.confirm_single_test_run:
            sys.exit("test is scored once: pass --confirm-single-test-run")
        if any(OUT_ROOT.glob("test__*")):
            sys.exit(f"a v4 test run already exists under {OUT_ROOT}; the test split is scored once")
    meta = json.loads((BENCH / f"{bench}_meta.json").read_text(encoding="utf-8"))
    corpus = load_corpus()
    if corpus.fingerprint != meta["corpus_fingerprint"]:
        sys.exit(f"corpus {corpus.fingerprint} != benchmark corpus {meta['corpus_fingerprint']}")
    items = load_items(split, bench)
    if args.limit:
        items = items[: args.limit]
    names = [n for n in args.systems.split(",") if n] if args.systems else system_names()
    names = [P0 if n == "P0" else n for n in names]
    if P0 not in names:
        names.insert(0, P0)
    fs_all = first_stages()
    fs_needed = sorted({n.split("+")[0] for n in names})
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1) shared first-stage arms (scope_policy only), then each first stage's top-20 pool
    v2.SCOPES = ("scope_policy",)
    dense_keys = sorted({fs_all[f].dense_key for f in fs_needed if fs_all[f].dense_key})
    store = v2.ArmStore(corpus, items, dense_keys)
    for i in range(len(items)):  # v3 scores no multi-query system: do not encode its variants
        store.texts[(i, "multi")] = store.texts[(i, "rewrite")]
    store.compute()
    pools: dict[str, list[list[tuple[str, float]]]] = {}
    for f in fs_needed:
        from retrieval_lab.pipeline import combine

        pools[f] = [combine(fs_all[f], store.arms(i, "scope_policy", fs_all[f]), corpus, store.lexicon,
                            v2.DEPTH)[:POOL] for i in range(len(items))]
    del store

    # 2) one cross-encoder pass over the union of pools (pointwise scores are pool-independent)
    ce_path = out_dir / f"ce_scores_{CE_KEY}.jsonl"
    ce: list[dict[str, float]] = [dict() for _ in items]
    if ce_path.exists():
        for i, line in enumerate(ce_path.read_text(encoding="utf-8").splitlines()):
            row = json.loads(line)
            assert row["id"] == items[i]["id"]
            ce[i] = dict(zip(row["ids"], row["scores"]))
    need_ce = any(RERANKERS[n.split("+")[1]] is not None for n in names)
    if need_ce:
        missing = [(i, sorted({c for f in fs_needed for c, _ in pools[f][i]} - set(ce[i]))) for i in range(len(items))]
        if any(m for _, m in missing):
            model = build_cross_encoder(CE_KEY, corpus, v2.build_program_lexicon(corpus), args.device or None)
            t0 = time.perf_counter()
            for n_done, (i, cands) in enumerate(missing, 1):
                if cands:
                    ce[i].update(dict(model.rerank(items[i]["question"], cands, [(c, 0.0) for c in cands])))
                if n_done % 100 == 0:
                    print(f"  ce scored {n_done}/{len(items)} ({time.perf_counter() - t0:.0f}s)", flush=True)
            del model
            with ce_path.open("w", encoding="utf-8") as fh:
                for it, sc in zip(items, ce):
                    ids = sorted(sc)
                    fh.write(json.dumps({"id": it["id"], "ids": ids, "scores": [round(sc[c], 6) for c in ids]}) + "\n")

    # 3) score every system
    members: dict[str, list[int]] = {}
    for i, it in enumerate(items):
        for s in slices_for(it):
            members.setdefault(s, []).append(i)
    per: dict[str, dict[str, np.ndarray]] = {}
    summary: dict[str, dict] = {}
    slices: dict[str, dict] = {}
    (out_dir / "rankings").mkdir(exist_ok=True)
    for name in names:
        f, r = name.split("+")
        depth = (RERANKERS[r] or (False, False, POOL))[2]
        mat = {m: np.zeros(len(items)) for m in METRICS}
        rows = []
        route = None
        if fs_all[f].record_policy == "structural_v4":
            structural = structural_lexicon(corpus)
            program_lexicon = v2.build_program_lexicon(corpus)
            route = lambda q, _s=structural, _l=program_lexicon: structural_route(q, _l, _s)  # noqa: E731
        for i, it in enumerate(items):
            pool = pools[f][i]
            extended = fs_all[f].record_policy in ("source_aware_v3", "structural_v4")
            ranked = (apply(reranker(r, ce[i], extended, route), it["question"], pool, depth) if RERANKERS[r]
                      else [c for c, _ in pool])
            sc = score(ranked, set(it["expected_chunk_ids"]))
            for m in METRICS:
                mat[m][i] = sc[m]
            rows.append({"id": it["id"], "top": ranked[:POOL]})
        with (out_dir / "rankings" / f"{name}.jsonl").open("w", encoding="utf-8") as fh:
            fh.writelines(json.dumps(row) + "\n" for row in rows)
        per[name] = mat
        summary[name] = {m: {"mean": float(mat[m].mean()), "ci95": boot_ci(mat[m]), "n": len(items)} for m in METRICS}
        slices[name] = {s: {m: {"mean": float(mat[m][idx].mean()), "ci95": boot_ci(mat[m][idx])}
                            for m in ("hit@1", "hit@5", "hit@6", "hit@10", "recall@5", "recall@10", "mrr@10")}
                        | {"n": len(idx)} for s, idx in sorted(members.items())}
        print(f"  {name:34s} " + " ".join(f"{m}={summary[name][m]['mean']:.3f}" for m in
                                         ("hit@1", "hit@5", "hit@10", "recall@5", "recall@10")), flush=True)
    sig = {n: {m: v2.paired(per[P0][m], per[n][m]) for m in PRIMARY} for n in names if n != P0}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    (out_dir / "slices.json").write_text(json.dumps(slices, indent=1) + "\n", encoding="utf-8")
    (out_dir / "significance.json").write_text(json.dumps(sig, indent=1) + "\n", encoding="utf-8")
    split_path = BENCH / f"{bench}_{split}.jsonl"
    manifest = {
        "benchmark": bench, "runner_benchmark": "retrieval_v4", "external_check": external, "split": split, "n": len(items), "systems": names, "p0": P0,
        "dataset_sha256": v2.sha256(split_path), "benchmark_meta": meta,
        "corpus_fingerprint": corpus.fingerprint, "corpus_chunks": len(corpus),
        "first_stages": {f: fs_all[f].__dict__ for f in fs_needed},
        "rerankers": {r: RERANKERS[r] for r in {n.split("+")[1] for n in names}},
        "cross_encoder": CROSS_ENCODERS[CE_KEY]["model_name"], "pool_depth": POOL,
        "context_budget": 6, "metrics": METRICS,
        "recall_definition": "|gold in top k| / min(|gold|, k); recall_full@10 = / |gold|",
        "git": v2.git_state(), "hardware": v2.hardware(),
        "runner_sha256": v2.sha256(Path(__file__)),
        "preregistration_sha256": v2.sha256(PROJECT_ROOT / "docs" / "retrieval_v4_preregistration.md"),
        "artifacts_sha256": v2.artifact_digests(out_dir),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1, default=str) + "\n", encoding="utf-8")
    print(f"wrote {out_dir}")


def decide(run_dir: Path) -> dict:
    """Preregistered selection rule (docs/retrieval_v4_preregistration.md, section 5)."""
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    sig = json.loads((run_dir / "significance.json").read_text(encoding="utf-8"))
    slices = json.loads((run_dir / "slices.json").read_text(encoding="utf-8"))
    mean = {n: {m: v["mean"] for m, v in s.items()} for n, s in summary.items()}
    sources = [k for k in slices[P0] if k.startswith("source:")]
    eligible, guarded = [], {}
    for n, s in sig.items():
        better = any(s[m]["ci_low"] > 0 for m in ("hit@5", "recall@10"))
        no_harm = all(s[m]["delta"] >= -0.01 for m in PRIMARY)
        losses = {k: round(slices[n][k]["hit@5"]["mean"] - slices[P0][k]["hit@5"]["mean"], 4) for k in sources}
        slice_ok = all(v >= -SLICE_GUARD for v in losses.values())
        guarded[n] = {"better": better, "no_harm": no_harm, "slice_ok": slice_ok, "source_hit5_delta": losses}
        if better and no_harm and slice_ok:
            eligible.append(n)

    def complexity(n: str) -> int:
        f, r = n.split("+")
        return int(r != "off") + sum(tag in f for tag in ("nodedup", "cb2"))

    ranked = sorted(eligible, key=lambda n: (-round(mean[n]["hit@5"], 3), -round(mean[n]["recall@10"], 3),
                                             -round(mean[n]["hit@1"], 3), complexity(n), n))
    selected = ranked[0] if ranked else P0
    out = {"selected": selected, "eligible": ranked, "p0": P0, "checks": guarded,
           "selected_dev": mean[selected], "p0_dev": mean[P0]}
    (run_dir / "decision.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", default="dev", choices=["dev", "test"])
    ap.add_argument("--systems", default="", help="comma-separated '<first stage>+<reranker>' (P0 always added)")
    ap.add_argument("--tag", default="run")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--confirm-single-test-run", action="store_true")
    ap.add_argument("--bench", default=PREFIX, help="benchmark prefix; retrieval_v3 = external wording check")
    ap.add_argument("--decide", default="", help="apply the selection rule to a dev run directory")
    args = ap.parse_args()
    if args.decide:
        print(json.dumps(decide(Path(args.decide)), indent=1))
        return
    run(args)


if __name__ == "__main__":
    main()
