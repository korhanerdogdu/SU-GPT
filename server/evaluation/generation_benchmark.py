from __future__ import annotations

"""2026-12 generation benchmark runner: prompt, decoding and cascade arms over frozen contexts.

Protocol: docs/generation_preregistration_202612.md. Stages are separate commands so a provider
daily cap can stop a run at any point and the next invocation resumes from the local cache:

    python -m evaluation.generation_benchmark generate --arm P0_baseline --split dev
    python -m evaluation.generation_benchmark judge    --arm P0_baseline --split dev
    python -m evaluation.generation_benchmark analyze

Raw answers and judge outputs stay in the local evaluation cache (outside the repository).
``analyze`` writes redacted rows (scores, labels, token counts, latencies, SHA-256 digests) and the
summary/manifest under ``outputs/generation_benchmark_202612/``.
"""

import argparse
import hashlib
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_ROOT = REPO_ROOT / "server"
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from evaluation.eval_llm_client import (  # noqa: E402
    DEFAULT_CACHE_DIR,
    BudgetExhausted,
    DailyCapReached,
    EvalLLM,
    rate_limit_snapshot,
)
from evaluation.generation_dataset import DATASET_PATH, load_frozen  # noqa: E402
from evaluation import rag_eval  # noqa: E402

OUTPUT_DIR = REPO_ROOT / "outputs" / "generation_benchmark_202612"
RUNS_DIR = DEFAULT_CACHE_DIR / "runs"
GEN_20B = "openai/gpt-oss-20b"
GEN_120B = "openai/gpt-oss-120b"

ARMS: dict[str, dict[str, Any]] = {
    # Current production configuration: frozen template + structured_lookup, provider-default
    # reasoning effort, 1024 output tokens, temperature 0.
    "P0_baseline": {"model": GEN_20B, "strategy": "structured_lookup", "reasoning_effort": None},
    # Decoding arm: same prompt, reasoning effort "low" so hidden reasoning cannot exhaust the
    # 1024-token output ceiling.
    "P1_low_effort": {"model": GEN_20B, "strategy": "structured_lookup", "reasoning_effort": "low"},
    # Prompt arms. The preregistration runs Stage B "on the Stage-A winner's decoding"; Stage A did
    # not adopt low effort, so these use the provider default (they were first drafted with
    # "low"; corrected on 2026-12-05 before any Stage B call, docs/generation_benchmark_202612.md).
    "P2_few_shot": {"model": GEN_20B, "strategy": "few_shot_grounded", "reasoning_effort": None},
    "P3_self_check": {"model": GEN_20B, "strategy": "self_check", "reasoning_effort": None},
    "P4_json": {"model": GEN_20B, "strategy": "json_structured", "reasoning_effort": None, "json": True},
    # Cascade second stage / production-model reference.
    "C1_120b_low": {"model": GEN_120B, "strategy": "structured_lookup", "reasoning_effort": "low"},
}


def _sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def load_items(split: str | None = None) -> list[dict[str, Any]]:
    rows = [json.loads(line) for line in DATASET_PATH.read_text().splitlines() if line.strip()]
    rows = [row for row in rows if row.get("reaches_generator")]
    if split:
        rows = [row for row in rows if row["split"] == split]
    return sorted(rows, key=lambda row: row["id"])


def client_for(arm: str) -> EvalLLM:
    spec = ARMS[arm]
    return EvalLLM(
        model=spec["model"],
        max_tokens=int(spec.get("max_tokens", 1024)),
        temperature=0.0,
        reasoning_effort=spec.get("reasoning_effort"),
    )


def extract_answer(arm: str, content: str) -> tuple[str, bool | None]:
    """Return the student-facing answer and, for the JSON arm, whether the JSON parsed."""

    if not ARMS[arm].get("json"):
        return content, None
    try:
        data = json.loads(content)
        answer = data.get("answer") if isinstance(data, dict) else None
        if isinstance(answer, str) and answer.strip():
            return answer, True
    except json.JSONDecodeError:
        pass
    return "", False


def _run_path(arm: str, item_id: str) -> Path:
    return RUNS_DIR / arm / f"{item_id}.json"


def generate(arm: str, split: str, ids: list[str] | None = None, limit: int | None = None) -> dict[str, Any]:
    from modules.llm import JSON_ANSWER_SCHEMA, render_prompt

    spec = ARMS[arm]
    client = client_for(arm)
    items = load_items(split)
    if ids:
        items = [item for item in items if item["id"] in set(ids)]
    if limit:
        items = items[:limit]
    done = 0
    for item in items:
        path = _run_path(arm, item["id"])
        if path.exists():
            continue
        frozen = load_frozen(item["context_sha256"])
        prompt = render_prompt(
            frozen["context_texts"], frozen["llm_question"], frozen["intent"], frozen["language"],
            spec["strategy"],
        )
        result = client.complete(
            [{"role": "user", "content": prompt}],
            response_format=JSON_ANSWER_SCHEMA if spec.get("json") else None,
        )
        answer, json_ok = extract_answer(arm, result.content)
        record = {
            "item_id": item["id"],
            "arm": arm,
            "raw": result.content,
            "answer": answer,
            "json_ok": json_ok,
            "prompt_sha256": _sha(prompt),
            "telemetry": result.as_safe_dict(),
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, ensure_ascii=False))
        done += 1
        print(f"[{arm}] {item['id']} finish={result.finish_reason} tokens={result.total_tokens} "
              f"latency_ms={result.latency_ms} err={result.error}", flush=True)
    return {"arm": arm, "split": split, "generated": done}


def judge(arm: str, split: str, ids: list[str] | None = None) -> dict[str, Any]:
    judge_client = EvalLLM(model=rag_eval.JUDGE_MODEL, max_tokens=2048, reasoning_effort="low")
    done = 0
    for item in load_items(split):
        if ids and item["id"] not in set(ids):
            continue
        run_path = _run_path(arm, item["id"])
        if not run_path.exists():
            continue
        record = json.loads(run_path.read_text())
        if "judge" in record:
            continue
        frozen = load_frozen(item["context_sha256"])
        answer = record["answer"]
        if not answer.strip():
            record["judge"] = None
            record["judge_telemetry"] = None
        else:
            messages = rag_eval.judge_messages(
                item["question"], frozen["evidence_texts"], answer, item.get("reference_answer")
            )
            result = judge_client.complete(messages, response_format={"type": "json_object"})
            record["judge"] = rag_eval.parse_judge(result.content, len(frozen["evidence_texts"]))
            record["judge_raw"] = result.content
            record["judge_telemetry"] = result.as_safe_dict()
        run_path.write_text(json.dumps(record, ensure_ascii=False))
        done += 1
        print(f"[judge {arm}] {item['id']} ok={record['judge'] is not None}", flush=True)
    return {"arm": arm, "split": split, "judged": done}


# ---------------------------------------------------------------- deterministic signals

def deterministic_signals(item: dict[str, Any], frozen: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    """Re-apply the production output validation, grounding and confidence policy offline."""

    from modules import claim_coverage
    from modules.confidence import ConfidenceSignals, assess
    from modules.guardrails import validate_output
    from modules.language import analyze_language

    answer = record.get("answer") or ""
    evidence = frozen["evidence_texts"]
    validation = validate_output(answer, [])
    analysis = analyze_language(answer) if answer.strip() else None
    language_ok = bool(analysis) and (
        analysis.signal_token_count < 3 or analysis.response_language == frozen["language"]
    )
    legacy = claim_coverage.legacy_claim_coverage_supported(answer, evidence) if answer.strip() else False
    report = claim_coverage.assess_grounding(answer, evidence) if answer.strip() else None
    supported_new = bool(report and report.supported)

    def status(claims_supported: bool) -> str:
        return assess(ConfidenceSignals(
            intent=frozen["intent"],
            evidence_count=len(evidence),
            independent_source_count=len(evidence),
            metadata_compatible=True,
            evidence_required=True,
            citations_required=True,
            citations_present=True,
            citations_authorized=validation.safe,
            claim_coverage_checked=True,
            claims_supported=claims_supported,
            output_schema_valid=bool(answer.strip()),
            output_language_match=language_ok,
            guardrail_passed=validation.safe,
            provider_response_available=bool(answer.strip()),
        )).status

    telemetry = record.get("telemetry") or {}
    return {
        "truncated": telemetry.get("finish_reason") == "length",
        "empty": not answer.strip(),
        "output_safe": validation.safe,
        "language_match": language_ok,
        "grounding_legacy": legacy,
        "grounding_new": supported_new,
        "grounding_new_min_support": None if report is None else report.min_support,
        "status_legacy": status(legacy) if answer.strip() else "provider_unavailable",
        "status_new": status(supported_new) if answer.strip() else "provider_unavailable",
    }


def analyze() -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    items = {item["id"]: item for item in load_items()}
    for arm in ARMS:
        arm_dir = RUNS_DIR / arm
        if not arm_dir.exists():
            continue
        for path in sorted(arm_dir.glob("*.json")):
            record = json.loads(path.read_text())
            item = items.get(record["item_id"])
            if item is None:
                continue
            frozen = load_frozen(item["context_sha256"])
            telemetry = record.get("telemetry") or {}
            row = {
                "item_id": item["id"],
                "cluster_id": item["cluster_id"],
                "split": item["split"],
                "language": item["language"],
                "category": item["category"],
                "expected_behavior": item.get("expected_behavior"),
                "arm": record["arm"],
                "model": ARMS[record["arm"]]["model"],
                "latency_ms": telemetry.get("latency_ms"),
                "prompt_tokens": telemetry.get("prompt_tokens"),
                "completion_tokens": telemetry.get("completion_tokens"),
                "reasoning_tokens": telemetry.get("reasoning_tokens"),
                "total_tokens": telemetry.get("total_tokens"),
                "finish_reason": telemetry.get("finish_reason"),
                "provider_error": telemetry.get("error"),
                "json_ok": record.get("json_ok"),
                "prompt_sha256": record.get("prompt_sha256"),
                "answer_sha256": _sha(record.get("answer") or ""),
                **deterministic_signals(item, frozen, record),
            }
            judged = record.get("judge", "missing")
            if judged == "missing":
                row["judge_ok"] = None
            else:
                row.update(rag_eval.score_row(judged, item.get("expected_behavior") or "answer"))
                if not (record.get("answer") or "").strip():
                    # Empty/truncated-to-nothing answers are failures, never dropped.
                    row.update({"judge_ok": True, "acceptable": False, "faithful": False})
            if row.get("judge_ok"):
                row.update(served_outcome(row))
            rows.append(row)
    rows.extend(cascade_rows(rows))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "rows.redacted.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    )
    summary = summarize(rows)
    (OUTPUT_DIR / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True))
    write_manifest(rows)
    return summary


CASCADE_ARM = "CASCADE_P0_to_C1"


def served_outcome(row: dict[str, Any]) -> dict[str, bool]:
    """What the student actually sees (exploratory, not the preregistered primary endpoint).

    An answer the gate admits is judged as written; an answer the gate refuses is replaced by the
    server's abstention message, which is acceptable only when the frozen context does not
    support a full answer (hand label ``abstain`` or ``partial``).
    """

    abstention_ok = row.get("expected_behavior") in {"abstain", "partial"}
    out = {}
    for gate, status in (("legacy", row["status_legacy"]), ("new", row["status_new"])):
        admitted = status in {"verified", "limited_evidence"}
        out[f"served_acceptable_{gate}"] = bool(row["acceptable"]) if admitted else abstention_ok
    return out


def cascade_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Stage C: keep the 20b answer unless it is empty, truncated or fails v2 grounding; then use
    the 120b answer. Latency and tokens are the sum of both calls. A triggered item whose 120b
    answer was not generated is kept with ``cascade_missing=True`` and no judge result."""

    first = {r["item_id"]: r for r in rows if r["arm"] == "P0_baseline"}
    second = {r["item_id"]: r for r in rows if r["arm"] == "C1_120b_low"}
    out = []
    for item_id, base in first.items():
        triggered = bool(base["empty"] or base["truncated"] or not base["grounding_new"])
        if not triggered:
            out.append({**base, "arm": CASCADE_ARM, "cascade_triggered": False})
            continue
        fallback = second.get(item_id)
        if fallback is None:
            out.append({**base, "arm": CASCADE_ARM, "cascade_triggered": True,
                        "cascade_missing": True, "judge_ok": None})
            continue
        merged = {**fallback, "arm": CASCADE_ARM, "cascade_triggered": True}
        for key in ("latency_ms", "prompt_tokens", "completion_tokens", "reasoning_tokens", "total_tokens"):
            merged[key] = (base.get(key) or 0) + (fallback.get(key) or 0)
        out.append(merged)
    return out


def _pct(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"p50": None, "p95": None}
    ordered = sorted(values)

    def q(p: float) -> float:
        index = max(0, min(len(ordered) - 1, int(round(p * (len(ordered) - 1)))))
        return ordered[index]

    return {"p50": q(0.5), "p95": q(0.95)}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {"arms": {}, "paired": {}}
    for split in ("dev", "test"):
        for arm in [*ARMS, CASCADE_ARM]:
            subset = [r for r in rows if r["split"] == split and r["arm"] == arm]
            if not subset:
                continue
            judged = [r for r in subset if r.get("judge_ok")]
            n = len(subset)
            out["arms"][f"{split}/{arm}"] = {
                "n": n,
                "n_judged": len(judged),
                "truncation_rate": sum(r["truncated"] for r in subset) / n,
                "truncation_wilson95": rag_eval.wilson(sum(r["truncated"] for r in subset), n),
                "empty_rate": sum(r["empty"] for r in subset) / n,
                "language_match_rate": sum(r["language_match"] for r in subset) / n,
                "admitted_legacy_rate": sum(r["status_legacy"] in {"verified", "limited_evidence"} for r in subset) / n,
                "admitted_new_rate": sum(r["status_new"] in {"verified", "limited_evidence"} for r in subset) / n,
                "acceptable": rag_eval.mean_ci([float(r["acceptable"]) for r in judged]),
                "served_acceptable_legacy": rag_eval.mean_ci([float(r["served_acceptable_legacy"]) for r in judged if "served_acceptable_legacy" in r]),
                "served_acceptable_new": rag_eval.mean_ci([float(r["served_acceptable_new"]) for r in judged if "served_acceptable_new" in r]),
                "faithful": rag_eval.mean_ci([float(r["faithful"]) for r in judged]),
                "faithfulness_strict": rag_eval.mean_ci([r.get("faithfulness_strict") for r in judged]),
                "faithfulness_policy": rag_eval.mean_ci([r.get("faithfulness_policy") for r in judged]),
                "answer_relevance": rag_eval.mean_ci([r.get("answer_relevance") for r in judged]),
                "context_precision": rag_eval.mean_ci([r.get("context_precision") for r in judged]),
                "context_recall": rag_eval.mean_ci([r.get("context_recall") for r in judged]),
                "abstention_correct": rag_eval.mean_ci([float(r["abstention_correct"]) for r in judged if "abstention_correct" in r]),
                "answer_correct": rag_eval.mean_ci([float(r["answer_correct"]) for r in judged if r.get("answer_correct") is not None]),
                "latency_ms": _pct([r["latency_ms"] for r in subset if r.get("latency_ms") is not None]),
                "completion_tokens_mean": _mean([r.get("completion_tokens") for r in subset]),
                "reasoning_tokens_mean": _mean([r.get("reasoning_tokens") for r in subset]),
                "prompt_tokens_mean": _mean([r.get("prompt_tokens") for r in subset]),
                "json_parse_rate": (
                    sum(bool(r.get("json_ok")) for r in subset) / n if ARMS.get(arm, {}).get("json") else None
                ),
            }
        for candidate in [*ARMS, CASCADE_ARM]:
            for baseline in ("P0_baseline", "P1_low_effort"):
                if candidate == baseline:
                    continue
                pair_rows = [r for r in rows if r["split"] == split and r["arm"] in {baseline, candidate}]
                if not any(r["arm"] == candidate for r in pair_rows) or not any(r["arm"] == baseline for r in pair_rows):
                    continue
                entry: dict[str, Any] = {}
                for metric in ("acceptable_f", "faithful_f", "truncated_f", "admitted_new_f",
                               "served_acceptable_new_f"):
                    source = metric[:-2]
                    for r in pair_rows:
                        if source in {"acceptable", "faithful", "served_acceptable_new"}:
                            r[metric] = None if not r.get("judge_ok") else float(r[source])
                        elif source == "admitted_new":
                            r[metric] = float(r["status_new"] in {"verified", "limited_evidence"})
                        else:
                            r[metric] = float(r[source])
                    entry[source] = rag_eval.cluster_bootstrap_delta(
                        pair_rows, metric=metric, baseline=baseline, candidate=candidate
                    )
                    by_item: dict[str, dict[str, float | None]] = {}
                    for r in pair_rows:
                        by_item.setdefault(r["item_id"], {})[r["arm"]] = r[metric]
                    b = sum(1 for v in by_item.values() if v.get(baseline) == 1.0 and v.get(candidate) == 0.0)
                    c = sum(1 for v in by_item.values() if v.get(baseline) == 0.0 and v.get(candidate) == 1.0)
                    entry[source]["mcnemar_p"] = rag_eval.mcnemar_exact(b, c)
                    for language in ("tr", "en"):
                        lang_rows = [r for r in pair_rows if r["language"] == language]
                        entry[source][f"delta_{language}"] = rag_eval.cluster_bootstrap_delta(
                            lang_rows, metric=metric, baseline=baseline, candidate=candidate, resamples=2000
                        )["delta"]
                out["paired"][f"{split}/{candidate}-vs-{baseline}"] = entry
    return out


def _mean(values: list[Any]) -> float | None:
    clean = [float(v) for v in values if v is not None]
    return sum(clean) / len(clean) if clean else None


def write_manifest(rows: list[dict[str, Any]]) -> None:
    from modules.llm import _LANGUAGE_DIRECTIVE, _PROMPT_STRATEGIES
    import ast

    source = (SERVER_ROOT / "modules" / "llm.py").read_text(encoding="utf-8")
    constants = [
        node.value for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
    except Exception:
        commit = None
    manifest = {
        "protocol": "docs/generation_preregistration_202612.md",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base_commit": commit,
        "working_tree_note": "parallel agents edit this tree; contexts are frozen by digest, not by commit",
        "dataset": {
            "path": str(DATASET_PATH.relative_to(REPO_ROOT)),
            "sha256": hashlib.sha256(DATASET_PATH.read_bytes()).hexdigest(),
        },
        "application_prompt_template_sha256": _sha(max(constants, key=len)),
        "strategy_directive_sha256": {
            name: _sha(_PROMPT_STRATEGIES[spec["strategy"]]) for name, spec in ARMS.items()
        },
        "language_directive_sha256": {lang: _sha(text) for lang, text in _LANGUAGE_DIRECTIVE.items()},
        "arms": ARMS,
        "judge": {"model": rag_eval.JUDGE_MODEL, "reasoning_effort": "low", "max_tokens": 2048,
                  "instructions_sha256": _sha(rag_eval.JUDGE_INSTRUCTIONS)},
        "rows": len(rows),
        "rows_sha256": hashlib.sha256((OUTPUT_DIR / "rows.redacted.jsonl").read_bytes()).hexdigest(),
        "provider_usage": rate_limit_snapshot(),
        "privacy": "rows carry scores, labels, token counts, latencies and SHA-256 digests only",
    }
    (OUTPUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage", choices=("generate", "judge", "analyze"))
    parser.add_argument("--arm", choices=tuple(ARMS))
    parser.add_argument("--split", choices=("dev", "test"))
    parser.add_argument("--ids", nargs="*")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    try:
        if args.stage == "generate":
            print(json.dumps(generate(args.arm, args.split, args.ids, args.limit)))
        elif args.stage == "judge":
            print(json.dumps(judge(args.arm, args.split, args.ids)))
        else:
            summary = analyze()
            print(json.dumps({k: v for k, v in summary["arms"].items()}, indent=1)[:4000])
    except (DailyCapReached, BudgetExhausted) as exc:
        print(json.dumps({"stopped": type(exc).__name__, "detail": str(exc)}))
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
