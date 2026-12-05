from __future__ import annotations

"""
Apply the frozen v2 decision rules (docs/retrieval_v2_preregistration.md) to finished test runs.

Reads only run outputs (rankings, summaries, slices, latency, cache manifests) and the frozen
test split; it never retrieves, so the decision is a pure, re-runnable function of the scored
artifacts. Per-query metrics are recomputed from the saved top-20 rankings with the runner's own
`score`, and paired statistics use the runner's own `paired` (bootstrap 10,000, seed 20261205;
sign-flip permutation 10,000).

Rule A (first stage) and Rule B (reranking) are evaluated condition by condition and written to
`decisions.json` next to the first-stage run, with every number the conditions used.

Usage (repo root):
    .venv/bin/python server/evaluation/decide_retrieval_v2.py \\
        --first outputs/retrieval_v2/test__final --latency outputs/retrieval_v2/test__latency \\
        --finalists a,b,c [--rerank outputs/retrieval_v2/rerank_test__final]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

SERVER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_ROOT))
sys.path.insert(0, str(SERVER_ROOT / "evaluation"))

from run_retrieval_v2 import INCUMBENT, load_items, paired, score, slices_for  # noqa: E402

RULE_A_SLICES = ("source:curriculum", "source:minor", "source:suggested_program", "source:syllabus",
                 "lang:en", "lang:tr", "hard_negative", "template_heldout")
TIE_ORDER = ("hit@5", "ndcg@10", "mrr@10", "hit@1")
A_P95_MS = 300.0
A_CACHE_MIN, A_CACHE_MB = 60.0, 500.0
B_RERANK_P95_MS, B_TOTAL_P95_MS = 700.0, 1000.0
CACHE_DIR = SERVER_ROOT.parent / "outputs" / "retrieval_cache"


def per_query(path: Path, items: list[dict]) -> dict[str, np.ndarray]:
    rows = {r["id"]: r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())}
    mats: dict[str, list[float]] = {}
    for it in items:
        sc = score(rows[it["id"]]["top"], set(it["expected_chunk_ids"]))
        for m, v in sc.items():
            mats.setdefault(m, []).append(v)
    return {m: np.asarray(v) for m, v in mats.items()}


def slice_index(items: list[dict]) -> dict[str, np.ndarray]:
    out: dict[str, list[int]] = {}
    for i, it in enumerate(items):
        for s in slices_for(it):
            out.setdefault(s, []).append(i)
    return {s: np.asarray(v) for s, v in out.items()}


def cache_ok(dense_key: str | None) -> dict:
    if not dense_key:
        return {"needs_cache": False, "pass": True}
    manifests = sorted(CACHE_DIR.glob(f"{dense_key}__*.manifest.json"))
    if not manifests:
        return {"needs_cache": True, "pass": False, "reason": "no build manifest"}
    m = json.loads(manifests[-1].read_text(encoding="utf-8"))
    minutes = float(m.get("wall_seconds_incl_model_load", 0)) / 60.0
    mb = float(m.get("cache_bytes", 0)) / 1e6
    return {"needs_cache": True, "manifest": manifests[-1].name, "build_minutes": round(minutes, 1),
            "cache_mb": round(mb, 1), "pass": minutes <= A_CACHE_MIN and mb <= A_CACHE_MB}


def rule_a(first: Path, latency: dict, finalists: list[str], items: list[dict]) -> dict:
    manifest = json.loads((first / "manifest.json").read_text(encoding="utf-8"))
    sl = slice_index(items)
    per = {scope: {n: per_query(first / "rankings" / scope / f"{n}.jsonl", items)
                   for n in [INCUMBENT, *finalists]} for scope in ("scope_policy", "scope_none")}
    out: dict = {"incumbent": INCUMBENT, "finalists": {}}
    for n in finalists:
        base, cand = per["scope_policy"][INCUMBENT], per["scope_policy"][n]
        a1 = paired(base["hit@5"], cand["hit@5"])
        a2 = paired(per["scope_none"][INCUMBENT]["hit@5"], per["scope_none"][n]["hit@5"])
        slices = {s: {"n": int(len(sl[s])), "incumbent": float(base["hit@5"][sl[s]].mean()),
                      "cand": float(cand["hit@5"][sl[s]].mean())} for s in RULE_A_SLICES if s in sl}
        for v in slices.values():
            v["delta"] = v["cand"] - v["incumbent"]
        lat = latency.get(n, {})
        dense_key = manifest["configs"][n].get("dense_key")
        cond = {
            "A1_hit5_gain_significant": {"pass": a1["delta"] > 0 and a1["ci_low"] > 0 and a1["p_perm"] < 0.05, **a1},
            "A2_scope_none_not_worse": {"pass": not a2["ci_high"] < 0, **a2},
            "A3_no_slice_loses_5pts": {"pass": all(v["delta"] >= -0.05 for v in slices.values()), "slices": slices},
            "A4_p95_le_300ms": {"pass": bool(lat) and lat["p95_ms"] <= A_P95_MS, **lat},
            "A5_cache_buildable": cache_ok(dense_key),
        }
        out["finalists"][n] = {
            "conditions": cond, "qualifies": all(c["pass"] for c in cond.values()),
            "secondary": {m: paired(base[m], cand[m]) for m in ("ndcg@10", "mrr@10", "hit@1", "hit@10")},
        }
    qualifiers = [n for n in finalists if out["finalists"][n]["qualifies"]]
    out["qualifiers"] = qualifiers
    # Several qualifiers: rank by Hit@5, nDCG@10, MRR@10, Hit@1, p95; a tie on a metric is a
    # paired CI of the difference containing 0, and ties fall through to the next metric.
    pool = list(qualifiers)
    trace = []
    for m in TIE_ORDER:
        if len(pool) <= 1:
            break
        best = max(pool, key=lambda n: per["scope_policy"][n][m].mean())
        keep = [best]
        for n in pool:
            if n == best:
                continue
            d = paired(per["scope_policy"][n][m], per["scope_policy"][best][m])
            trace.append({"metric": m, "leader": best, "other": n, **d})
            if not d["significant"]:
                keep.append(n)
        pool = keep
    if len(pool) > 1:
        pool.sort(key=lambda n: (latency.get(n, {}).get("p95_ms", 1e9),
                                 manifest["configs"][n].get("dense_key") is not None))
        trace.append({"metric": "p95_ms then operational simplicity", "order": pool})
    out["tiebreak_trace"] = trace
    out["winner"] = pool[0] if pool else INCUMBENT
    out["winner_is_incumbent"] = not pool
    return out


def rule_b(rerank: Path, finalists: list[str], first_stage_p95: float | None) -> dict:
    summary = json.loads((rerank / "summary.json").read_text(encoding="utf-8"))
    sig = json.loads((rerank / "significance.json").read_text(encoding="utf-8"))
    slices = json.loads((rerank / "slices.json").read_text(encoding="utf-8"))
    lat_path = rerank / "latency.json"
    latency = json.loads(lat_path.read_text(encoding="utf-8"))["latency"] if lat_path.exists() else {}
    base = summary["identity"]
    out: dict = {"baseline": "identity", "baseline_metrics": base, "first_stage_p95_ms": first_stage_p95,
                 "rerankers": {}}
    for label in finalists:
        s, g = summary[label], sig[label]
        worst = {sl: slices[label][sl]["hit@1"] - slices["identity"][sl]["hit@1"]
                 for sl in RULE_A_SLICES if sl in slices[label]}
        lat = latency.get(label, {})
        e2e = lat.get("e2e_p95_ms")
        cond = {
            "B1_hit1_gain_significant": {"pass": g["hit@1"]["delta"] > 0 and g["hit@1"]["ci_low"] > 0, **g["hit@1"]},
            "B2_hit5_within_0.005": {"pass": s["hit@5"] >= base["hit@5"] - 0.005, "base": base["hit@5"], "cand": s["hit@5"]},
            "B3_mrr_not_lower": {"pass": s["mrr@10"] >= base["mrr@10"], "base": base["mrr@10"], "cand": s["mrr@10"]},
            "B4_no_slice_loses_5pts_hit1": {"pass": all(v >= -0.05 for v in worst.values()), "slice_deltas": worst},
            "B5_latency": {"pass": bool(lat) and lat.get("p95_ms", 1e9) <= B_RERANK_P95_MS
                           and e2e is not None and e2e <= B_TOTAL_P95_MS,
                           "rerank_p95_ms": lat.get("p95_ms"), "e2e_p95_ms": e2e},
        }
        q14 = all(cond[k]["pass"] for k in cond if not k.startswith("B5"))
        out["rerankers"][label] = {"conditions": cond, "passes_1_to_4": q14,
                                   "verdict": "default" if q14 and cond["B5_latency"]["pass"]
                                   else ("flag_only" if q14 else "off")}
    return out


def rule_b_per_query(rerank: Path, labels: list[str], items: list[dict]) -> dict[str, dict[str, np.ndarray]]:
    """Per-query metrics of `<name>@<depth>` labels, replayed from the run's saved pools and
    cross-encoder scores with the runner's own classes (no model is loaded)."""
    from run_reranking_v2 import BASELINE, POOL_DEPTH, ScoredReranker, _ce_key, apply  # noqa: F401
    from retrieval_lab.rerank import FusionReranker, IdentityReranker, SourceGatedReranker

    manifest = json.loads((rerank / "manifest.json").read_text(encoding="utf-8"))
    pools_rows = {r["id"]: r for r in map(json.loads, (SERVER_ROOT.parent / manifest["pools_file"])
                                          .read_text(encoding="utf-8").splitlines())}
    out: dict[str, dict[str, np.ndarray]] = {}
    for label in labels:
        name, depth = label.split("@")
        key = _ce_key(name)
        scores = {r["id"]: dict(zip(r["ids"], r["scores"])) for r in map(
            json.loads, (rerank / f"ce_scores_{key}.jsonl").read_text(encoding="utf-8").splitlines())}
        mats: dict[str, list[float]] = {}
        for it in items:
            row = pools_rows[it["id"]]
            top = row.get("top") or row.get("ids")
            pool = [(c, 1.0 / (k + 1)) for k, c in enumerate(top[:POOL_DEPTH])]
            inner_name = name[len("gated_"):] if name.startswith("gated_") else name
            inner = ScoredReranker(key, scores[it["id"]])
            if inner_name.startswith("fuse_"):
                inner = FusionReranker(inner_name, [inner, IdentityReranker()])
            rr = SourceGatedReranker(name, inner) if name.startswith("gated_") else inner
            for m, v in score(apply(rr, it["question"], pool, int(depth)), set(it["expected_chunk_ids"])).items():
                mats.setdefault(m, []).append(v)
        out[label] = {m: np.asarray(v) for m, v in mats.items()}
    return out


def rule_b_choice(rule_b_out: dict, rerank: Path, items: list[dict], latency: dict) -> dict:
    """Several passing rerankers: Rule A's ordering (Hit@1 first for a reranker, then Hit@5,
    MRR@10, p95), ties = paired CI containing 0. Not specified by Rule B; declared here."""
    passing = [n for n, v in rule_b_out["rerankers"].items() if v["verdict"] == "default"]
    if len(passing) <= 1:
        return {"chosen": passing[0] if passing else None, "trace": []}
    per = rule_b_per_query(rerank, passing, items)
    pool, trace = list(passing), []
    for m in ("hit@1", "hit@5", "mrr@10"):
        if len(pool) <= 1:
            break
        best = max(pool, key=lambda n: per[n][m].mean())
        keep = [best]
        for n in pool:
            if n != best:
                d = paired(per[n][m], per[best][m])
                trace.append({"metric": m, "leader": best, "other": n, **d})
                if not d["significant"]:
                    keep.append(n)
        pool = keep
    pool.sort(key=lambda n: latency.get(n, {}).get("e2e_p95_ms", 1e9))
    trace.append({"metric": "e2e p95 ms", "order": pool})
    return {"chosen": pool[0], "trace": trace}


def rule_c(chunking: Path, finalist: str) -> dict:
    """Rule C: the finalist replaces the shipped chunker only if Hit@5 delta >= 0 and either the
    Hit@5 CI excludes 0, or the MRR@10 CI excludes 0 with the Hit@5 CI lower bound >= -0.02."""
    g = json.loads((chunking / "significance.json").read_text(encoding="utf-8"))[finalist]
    h5, mrr = g["hit@5"], g["mrr@10"]
    replace = h5["delta"] >= 0 and (h5["ci_low"] > 0 or (mrr["ci_low"] > 0 and h5["ci_low"] >= -0.02))
    return {"finalist": finalist, "hit@5": h5, "mrr@10": mrr, "hit@1": g["hit@1"],
            "verdict": "replace_shipped" if replace else "keep_shipped"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--first", required=True)
    ap.add_argument("--latency", required=True)
    ap.add_argument("--finalists", required=True)
    ap.add_argument("--rerank", default="")
    ap.add_argument("--rerankers", default="")
    ap.add_argument("--chunking", default="")
    ap.add_argument("--chunker", default="")
    args = ap.parse_args()
    items = load_items("test")
    first = Path(args.first)
    latency = json.loads((Path(args.latency) / "latency.json").read_text(encoding="utf-8"))["latency"]
    a = rule_a(first, latency, [n for n in args.finalists.split(",") if n], items)
    out = {"rule_a": a}
    if args.rerank:
        fs_p95 = latency.get(a["winner"], {}).get("p95_ms")
        out["rule_b"] = rule_b(Path(args.rerank), [n for n in args.rerankers.split(",") if n], fs_p95)
        lat_path = Path(args.rerank) / "latency.json"
        rlat = json.loads(lat_path.read_text(encoding="utf-8"))["latency"] if lat_path.exists() else {}
        out["rule_b"]["choice"] = rule_b_choice(out["rule_b"], Path(args.rerank), items, rlat)
    if args.chunking:
        out["rule_c"] = rule_c(Path(args.chunking), args.chunker)
    (first / "decisions.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({"rule_a_winner": a["winner"], "qualifiers": a["qualifiers"],
                      **({"rule_b": {k: v["verdict"] for k, v in out["rule_b"]["rerankers"].items()}}
                         if "rule_b" in out else {}),
                      **({"rule_b_choice": out["rule_b"]["choice"]["chosen"]} if "rule_b" in out else {}),
                      **({"rule_c": out["rule_c"]["verdict"]} if "rule_c" in out else {})},
                     indent=2))


if __name__ == "__main__":
    main()
