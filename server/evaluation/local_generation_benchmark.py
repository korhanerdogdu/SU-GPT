"""Local-generator baseline on the frozen generation set (no hosted provider, no paid judge).

    python -m evaluation.local_generation_benchmark generate --split dev
    python -m evaluation.local_generation_benchmark analyze

The same frozen contexts as ``generation_benchmark`` (``generation_eval_v1``) are sent to the local
OpenAI-compatible server (``local_llm/mlx_server.py``) with the production local prompt
(``llm.LOCAL_PROMPT_VERSION``), temperature 0 and the production local token limit. Each answer is
then passed through the production post-processing: claim-level grounding, sentence pruning and
confidence admission, so ``served_*`` columns describe what a student would actually see.

Acceptability uses the rubric of ``docs/generation_benchmark_202612.md`` section 5 (no unsupported
Sabancı-specific claim, relevance >= 1, abstention consistent with the hand label). It is read from
``hand_labels.jsonl`` written by a grader that is not the generator; rows without a label are
reported as unjudged, never dropped silently. The deterministic signals are computed in code.

The runner is polite to the chat: it waits while the local model is serving another request and
pauses between items, so a student's question waits for at most one evaluation item.
Raw answers stay in the local evaluation cache outside the repository; artifacts hold digests and
decisions only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_ROOT = REPO_ROOT / "server"
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from evaluation import rag_eval  # noqa: E402
from evaluation.eval_llm_client import DEFAULT_CACHE_DIR  # noqa: E402
from evaluation.generation_benchmark import deterministic_signals, load_items  # noqa: E402
from evaluation.generation_dataset import load_frozen  # noqa: E402

# Arm name -> local prompt version. L0 is the baseline; L1 is the dev candidate.
ARMS = {"L0_local_llama31_8b_3bit": "local_compact_v1", "L1_local_prompt_v2": "local_compact_v2"}
ARM = "L0_local_llama31_8b_3bit"
RUNS_ROOT = DEFAULT_CACHE_DIR / "runs"
RUNS_DIR = RUNS_ROOT / ARM
OUTPUT_DIR = REPO_ROOT / "outputs" / "local_generation_202612"
HAND_LABELS = OUTPUT_DIR / "hand_labels.jsonl"
BASE_URL = os.getenv("LOCAL_LLM_BASE_URL", "http://127.0.0.1:8081/v1").rstrip("/")
MAX_TOKENS = int(os.getenv("LOCAL_LLM_MAX_TOKENS", "512"))
PAUSE_SECONDS = float(os.getenv("LOCAL_EVAL_PAUSE_SECONDS", "6"))


def _sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _health() -> dict[str, Any]:
    root = BASE_URL.rsplit("/v1", 1)[0]
    with urllib.request.urlopen(f"{root}/health", timeout=10) as response:
        return json.loads(response.read())


def _wait_until_idle(max_wait: float = 1800.0) -> None:
    deadline = time.monotonic() + max_wait
    while time.monotonic() < deadline:
        try:
            health = _health()
            if not health.get("busy") and not health.get("waiting"):
                return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(5)
    raise TimeoutError("local model stayed busy")


def messages_for(frozen: dict[str, Any], arm: str = ARM) -> list[dict[str, str]]:
    from modules.llm import build_local_prompt_template

    template = build_local_prompt_template(frozen["language"], ARMS[arm])
    rendered = template.format_messages(
        context="\n\n".join(frozen["context_texts"]), question=frozen["llm_question"]
    )
    role = {"system": "system", "human": "user"}
    return [{"role": role[m.type], "content": m.content} for m in rendered]


def _complete(messages: list[dict[str, str]]) -> dict[str, Any]:
    body = json.dumps({
        "model": os.getenv("LOCAL_LLM_MODEL", "llama-3.1-8b-instruct-mlx"),
        "messages": messages,
        "temperature": 0,
        "max_tokens": MAX_TOKENS,
    }).encode()
    request = urllib.request.Request(
        f"{BASE_URL}/chat/completions", data=body, headers={"Content-Type": "application/json"}
    )
    started = time.monotonic()
    for attempt in range(6):
        try:
            with urllib.request.urlopen(request, timeout=600) as response:
                data = json.loads(response.read())
            choice = data["choices"][0]
            usage = data.get("usage") or {}
            return {
                "content": choice["message"]["content"] or "",
                "finish_reason": choice.get("finish_reason"),
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "latency_ms": round((time.monotonic() - started) * 1000, 1),
                "error": None,
            }
        except urllib.error.HTTPError as exc:
            if exc.code == 503 and attempt < 5:
                time.sleep(int(exc.headers.get("Retry-After") or 15))
                continue
            return {"content": "", "finish_reason": None, "latency_ms": None,
                    "error": f"http_{exc.code}"}
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            return {"content": "", "finish_reason": None, "latency_ms": None,
                    "error": type(exc).__name__}
    return {"content": "", "finish_reason": None, "latency_ms": None, "error": "busy"}


def generate(split: str, ids: list[str] | None = None, limit: int | None = None, arm: str = ARM) -> dict[str, Any]:
    items = load_items(split)
    if ids:
        items = [item for item in items if item["id"] in set(ids)]
    if limit:
        items = items[:limit]
    done = 0
    for item in items:
        path = RUNS_ROOT / arm / f"{item['id']}.json"
        if path.exists():
            continue
        frozen = load_frozen(item["context_sha256"])
        messages = messages_for(frozen, arm)
        _wait_until_idle()
        result = _complete(messages)
        record = {
            "item_id": item["id"],
            "arm": arm,
            "answer": result["content"],
            "prompt_sha256": _sha(json.dumps(messages, ensure_ascii=False)),
            "telemetry": {k: v for k, v in result.items() if k != "content"},
        }
        if result["error"] is None:  # failed calls are retried on the next run, not cached
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(record, ensure_ascii=False))
            done += 1
        print(f"[{arm}] {item['id']} finish={result['finish_reason']} "
              f"latency_ms={result['latency_ms']} err={result['error']}", flush=True)
        time.sleep(PAUSE_SECONDS)
    return {"arm": arm, "split": split, "generated": done}


def served_answer(answer: str, evidence: list[str], *, degenerate_guard: bool = True) -> tuple[str, bool]:
    """Production post-processing: keep the answer if grounded, else prune, else abstain.

    A degenerate (looping) answer is returned unchanged and unpruned: production abstains on it.
    """

    from modules import claim_coverage

    if not answer.strip():
        return "", False
    if degenerate_guard and claim_coverage.is_degenerate(answer):
        return answer, False
    if claim_coverage.assess_grounding(answer, evidence).supported:
        return answer, False
    pruned = claim_coverage.prune_unsupported(answer, evidence)
    if pruned is not None:
        return pruned.text, True
    return answer, False


def _labels(arm: str = ARM) -> dict[str, dict[str, Any]]:
    path = HAND_LABELS if arm == ARM else OUTPUT_DIR / f"hand_labels.{arm}.jsonl"
    if not path.exists():
        return {}
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return {row["item_id"]: row for row in rows}


def analyze() -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for arm in ARMS:
        rows.extend(_analyze_arm(arm))
    summary = {arm: summarize([r for r in rows if r["arm"] == arm]) for arm in ARMS}
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "rows.redacted.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
    )
    (OUTPUT_DIR / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return summary


def _analyze_arm(arm: str) -> list[dict[str, Any]]:
    labels = _labels(arm)
    rows: list[dict[str, Any]] = []
    for split in ("dev", "test"):
        for item in load_items(split):
            path = RUNS_ROOT / arm / f"{item['id']}.json"
            if not path.exists():
                continue
            record = json.loads(path.read_text())
            frozen = load_frozen(item["context_sha256"])
            answer = record.get("answer") or ""
            served, pruned = served_answer(answer, frozen["evidence_texts"])
            from modules.claim_coverage import is_degenerate

            degenerate = bool(answer.strip()) and is_degenerate(answer)
            raw = deterministic_signals(item, frozen, {"answer": answer, "telemetry": record["telemetry"]})
            post = deterministic_signals(item, frozen, {"answer": served, "telemetry": record["telemetry"]})
            telemetry = record["telemetry"]
            row: dict[str, Any] = {
                "item_id": item["id"],
                "arm": arm,
                "prompt_version": ARMS[arm],
                "split": split,
                "category": item["category"],
                "cluster_id": item["cluster_id"],
                "language": item["language"],
                "expected_behavior": item.get("expected_behavior") or "answer",
                "answer_sha256": _sha(answer),
                "prompt_sha256": record["prompt_sha256"],
                "finish_reason": telemetry.get("finish_reason"),
                "prompt_tokens": telemetry.get("prompt_tokens"),
                "completion_tokens": telemetry.get("completion_tokens"),
                "latency_ms": telemetry.get("latency_ms"),
                **{f"raw_{k}": v for k, v in raw.items()},
                "pruned": pruned,
                "degenerate": degenerate,
                "served_grounded": post["grounding_new"] and not degenerate,
                "served_status": "cannot_verify" if degenerate else post["status_new"],
                "served_language_match": post["language_match"],
            }
            label = labels.get(item["id"])
            if label:
                abstained = label["abstained"]
                abstain_ok = rag_eval.abstention_correct(abstained, row["expected_behavior"])
                row.update({
                    "judge_ok": True,
                    "grader": label.get("grader"),
                    "abstained": abstained,
                    "n_unsupported": label["n_unsupported"],
                    "faithful": label["n_unsupported"] == 0,
                    "answer_relevance": label["relevance"] / 2,
                    "abstention_correct": abstain_ok,
                    "acceptable": bool(
                        not raw["empty"] and label["n_unsupported"] == 0
                        and label["relevance"] >= 1 and abstain_ok
                    ),
                    "answer_correct": label.get("answer_correct"),
                })
                # What the student sees: an admitted answer (possibly pruned) is judged as served;
                # a refused one becomes a full abstention, acceptable unless an answer was due.
                admitted = row["served_status"] in {"verified", "limited_evidence"}
                if not admitted:
                    row["served_acceptable"] = row["expected_behavior"] != "answer"
                elif pruned and label.get("served_pruned"):
                    served_label = label["served_pruned"]
                    row["served_acceptable"] = bool(
                        served_label["n_unsupported"] == 0 and served_label["relevance"] >= 1
                        and rag_eval.abstention_correct(abstained, row["expected_behavior"])
                    )
                else:
                    row["served_acceptable"] = row["acceptable"]
            else:
                row["judge_ok"] = None
            rows.append(row)
    return rows


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {"arm": rows[0]["arm"] if rows else None, "splits": {}}
    for split in ("dev", "test"):
        subset = [r for r in rows if r["split"] == split]
        if not subset:
            continue
        judged = [r for r in subset if r.get("judge_ok")]
        latencies = sorted(r["latency_ms"] for r in subset if r.get("latency_ms") is not None)
        by_category: dict[str, dict[str, Any]] = {}
        for r in judged:
            bucket = by_category.setdefault(r["category"], {"n": 0, "acceptable": 0, "served_acceptable": 0})
            bucket["n"] += 1
            bucket["acceptable"] += int(r["acceptable"])
            bucket["served_acceptable"] += int(r["served_acceptable"])
        out["splits"][split] = {
            "n": len(subset),
            "n_judged": len(judged),
            "empty": sum(bool(r["raw_empty"]) for r in subset) / len(subset),
            "truncated": sum(bool(r["raw_truncated"]) for r in subset) / len(subset),
            "acceptable": rag_eval.mean_ci([float(r["acceptable"]) for r in judged]),
            "served_acceptable": rag_eval.mean_ci([float(r["served_acceptable"]) for r in judged]),
            "answer_correct": rag_eval.mean_ci(
                [float(r["answer_correct"]) for r in judged if r.get("answer_correct") is not None]
            ),
            "faithful": rag_eval.mean_ci([float(r["faithful"]) for r in judged]),
            "answer_relevance": rag_eval.mean_ci([r["answer_relevance"] for r in judged]),
            "abstention_correct": rag_eval.mean_ci([float(r["abstention_correct"]) for r in judged]),
            "language_match": rag_eval.mean_ci([float(r["raw_language_match"]) for r in subset]),
            "language_match_tr": rag_eval.mean_ci(
                [float(r["raw_language_match"]) for r in subset if r["language"] == "tr"]
            ),
            "grounded_raw": rag_eval.mean_ci([float(r["raw_grounding_new"]) for r in subset]),
            "grounded_served": rag_eval.mean_ci([float(r["served_grounded"]) for r in subset]),
            "pruned": sum(bool(r["pruned"]) for r in subset) / len(subset),
            "admitted_served": sum(r["served_status"] in {"verified", "limited_evidence"} for r in subset) / len(subset),
            "latency_ms_p50": latencies[len(latencies) // 2] if latencies else None,
            "latency_ms_p95": latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))] if latencies else None,
            "by_category": by_category,
        }
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage", choices=("generate", "analyze"))
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--ids", nargs="*")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--arm", choices=tuple(ARMS), default=ARM)
    args = parser.parse_args()
    if args.stage == "generate":
        print(json.dumps(generate(args.split, args.ids, args.limit, args.arm)))
    else:
        print(json.dumps(analyze(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
