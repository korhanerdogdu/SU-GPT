"""Local generation benchmark v2 (2026-12-09): fresh questions, live contexts, context focus.

    python -m evaluation.local_generation_v2 generate --split dev --arm G0
    python -m evaluation.local_generation_v2 analyze

Dataset: ``data/benchmark/generation_eval_v2.jsonl`` (``generation_dataset_v2``: new authored
questions, contexts frozen from the deployed pipeline with retrieval v4). Arms:

* ``G0`` - production local prompt (``local_compact_v1``) on the frozen context (baseline).
* ``G1`` - the same prompt on the context after ``modules.context_focus`` (other named courses'
  rows dropped, duplicate syllabus sections collapsed); if nothing about the named course is
  left, the served answer is the application's insufficient-evidence abstention and no model
  call is made.

Grading, post-processing and statistics are those of ``local_generation_benchmark`` (v1), so
v1 and v2 numbers use one rubric. Labels: ``outputs/local_generation_v2/hand_labels.<arm>.jsonl``
written by a grader that is not the generator. Raw answers stay in the local evaluation cache.
Protocol: docs/generation_v2_preregistration.md.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_ROOT = REPO_ROOT / "server"
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from evaluation import local_generation_benchmark as v1  # noqa: E402
from evaluation import rag_eval  # noqa: E402
from evaluation.generation_benchmark import deterministic_signals  # noqa: E402
from evaluation.generation_dataset import load_frozen  # noqa: E402

DATASET = REPO_ROOT / "data" / "benchmark" / "generation_eval_v2.jsonl"
# hand labels written from the frozen context before any answer (bound to the context hash)
EXPECTED = REPO_ROOT / "data" / "benchmark" / "generation_expected_v2.jsonl"
OUTPUT_DIR = REPO_ROOT / "outputs" / "local_generation_v2"
RUNS_ROOT = v1.RUNS_ROOT.parent / "runs_v2"
ARMS = ("G0", "G1", "G2")
# G2 = G1 + the official course card for questions the production route now answers
# deterministically (widened overview cues, addendum B); routes re-captured through /ask/.
G2_ROUTES = REPO_ROOT / "data" / "benchmark" / "generation_g2_routes_v2.json"
PROMPT_VERSION = "local_compact_v1"


def load_items(split: str | None = None) -> list[dict[str, Any]]:
    rows = [json.loads(l) for l in DATASET.read_text().splitlines() if l.strip()]
    rows = [r for r in rows if r.get("reaches_generator")]
    if EXPECTED.exists():
        labels = {e["id"]: e for e in (json.loads(l) for l in EXPECTED.read_text().splitlines() if l.strip())}
        for r in rows:
            label = labels.get(r["id"])
            if label and label["context_sha256"] == r["context_sha256"]:
                r["expected_behavior"] = label["expected_behavior"]
    if split:
        rows = [r for r in rows if r["split"] == split]
    return sorted(rows, key=lambda r: r["id"])


def context_for(frozen: dict[str, Any], arm: str) -> tuple[list[str], bool]:
    texts = list(frozen["context_texts"])
    if arm == "G0":
        return texts, False
    from modules.context_focus import focus

    kept, abstain = focus(frozen["question"], texts, frozen["context_meta"])
    return [texts[i] for i in kept], abstain


def abstention_text(language: str) -> str:
    from modules.localization import message as localized_message

    return localized_message("confidence.insufficient_evidence", language)


def messages(frozen: dict[str, Any], texts: list[str]) -> list[dict[str, str]]:
    from modules.llm import build_local_prompt_template

    template = build_local_prompt_template(frozen["language"], PROMPT_VERSION)
    rendered = template.format_messages(context="\n\n".join(texts), question=frozen["llm_question"])
    role = {"system": "system", "human": "user"}
    return [{"role": role[m.type], "content": m.content} for m in rendered]


def capture_g2_routes() -> dict[str, Any]:
    """Re-run the production route (zero model calls) for the generator items."""
    from evaluation.generation_dataset import capture

    items = load_items()
    rows = capture([{k: i[k] for k in ("id", "cluster_id", "language", "category", "question")} for i in items])
    routed = sorted(r["id"] for r in rows if not r["reaches_generator"] and r.get("deterministic_status") == "verified")
    payload = {"routed_verified": routed, "n_items": len(items)}
    G2_ROUTES.write_text(json.dumps(payload, indent=1) + "\n")
    return payload


def _g2_record(item: dict[str, Any]) -> dict[str, Any] | None:
    routed = set(json.loads(G2_ROUTES.read_text())["routed_verified"])
    if item["id"] not in routed:
        g1 = RUNS_ROOT / "G1" / f"{item['id']}.json"
        record = json.loads(g1.read_text())
        record.update({"arm": "G2", "reused_from": "G1"})
        return record
    from modules import official_lookup

    found = official_lookup.answer(item["question"], language=item["language"])
    if found is None:
        return None
    return {
        "item_id": item["id"], "arm": "G2", "answer": found.body,
        "context_kept": 0, "context_total": 0, "deterministic_abstention": False,
        "deterministic_answer": True, "deterministic_status": found.confidence_status,
        "prompt_sha256": v1._sha("official_lookup"),
        "telemetry": {"finish_reason": "deterministic_answer", "latency_ms": 0.0, "prompt_tokens": 0,
                      "completion_tokens": 0, "error": None},
    }


def generate(split: str, arm: str, limit: int | None = None) -> dict[str, Any]:
    items = load_items(split)[: limit or None]
    done = 0
    for item in items:
        path = RUNS_ROOT / arm / f"{item['id']}.json"
        if path.exists():
            continue
        if arm == "G2":
            record = _g2_record(item)
            if record is None:
                raise SystemExit(f"G2 route for {item['id']} no longer answers; re-capture routes")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(record, ensure_ascii=False))
            done += 1
            continue
        frozen = load_frozen(item["context_sha256"])
        texts, abstain = context_for(frozen, arm)
        if abstain:
            result = {"content": abstention_text(frozen["language"]), "finish_reason": "deterministic_abstention",
                      "latency_ms": 0.0, "prompt_tokens": 0, "completion_tokens": 0, "error": None}
            msgs: list[dict[str, str]] = []
        else:
            msgs = messages(frozen, texts)
            v1._wait_until_idle()
            result = v1._complete(msgs)
        record = {
            "item_id": item["id"], "arm": arm, "answer": result["content"],
            "context_kept": len(texts), "context_total": len(frozen["context_texts"]),
            "deterministic_abstention": abstain,
            "prompt_sha256": v1._sha(json.dumps(msgs, ensure_ascii=False)),
            "telemetry": {k: v for k, v in result.items() if k != "content"},
        }
        if result["error"] is None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(record, ensure_ascii=False))
            done += 1
        print(f"[{arm}] {item['id']} kept={len(texts)}/{len(frozen['context_texts'])} "
              f"finish={result['finish_reason']} latency_ms={result['latency_ms']} err={result['error']}", flush=True)
        if not abstain:
            time.sleep(v1.PAUSE_SECONDS)
    return {"arm": arm, "split": split, "generated": done}


def _labels(arm: str) -> dict[str, dict[str, Any]]:
    path = OUTPUT_DIR / f"hand_labels.{arm}.jsonl"
    if not path.exists():
        return {}
    return {r["item_id"]: r for r in (json.loads(l) for l in path.read_text().splitlines() if l.strip())}


def analyze_arm(arm: str) -> list[dict[str, Any]]:
    from modules.claim_coverage import is_degenerate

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
            deterministic = bool(record.get("deterministic_abstention"))
            official = bool(record.get("deterministic_answer"))
            if deterministic or official:
                served, pruned, degenerate = answer, False, False
            else:
                served, pruned = v1.served_answer(answer, frozen["evidence_texts"])
                degenerate = bool(answer.strip()) and is_degenerate(answer)
            raw = deterministic_signals(item, frozen, {"answer": answer, "telemetry": record["telemetry"]})
            post = deterministic_signals(item, frozen, {"answer": served, "telemetry": record["telemetry"]})
            tel = record["telemetry"]
            status = "cannot_verify" if (degenerate or deterministic) else post["status_new"]
            if official:
                status = record["deterministic_status"]
            row: dict[str, Any] = {
                "item_id": item["id"], "arm": arm, "prompt_version": PROMPT_VERSION, "split": split,
                "category": item["category"], "cluster_id": item["cluster_id"], "language": item["language"],
                "expected_behavior": item.get("expected_behavior") or "answer",
                "answer_sha256": v1._sha(answer), "prompt_sha256": record["prompt_sha256"],
                "context_kept": record.get("context_kept"), "context_total": record.get("context_total"),
                "deterministic_abstention": deterministic, "deterministic_answer": official,
                "finish_reason": tel.get("finish_reason"), "prompt_tokens": tel.get("prompt_tokens"),
                "completion_tokens": tel.get("completion_tokens"), "latency_ms": tel.get("latency_ms"),
                **{f"raw_{k}": v for k, v in raw.items()},
                "pruned": pruned, "degenerate": degenerate,
                "served_grounded": post["grounding_new"] and not degenerate,
                "served_status": status, "served_language_match": post["language_match"],
            }
            label = labels.get(item["id"])
            if label:
                abstained = label["abstained"]
                ok = rag_eval.abstention_correct(abstained, row["expected_behavior"])
                row.update({
                    "judge_ok": True, "grader": label.get("grader"), "abstained": abstained,
                    "n_unsupported": label["n_unsupported"], "faithful": label["n_unsupported"] == 0,
                    "answer_relevance": label["relevance"] / 2, "abstention_correct": ok,
                    "acceptable": bool(not raw["empty"] and label["n_unsupported"] == 0
                                       and label["relevance"] >= 1 and ok),
                    "answer_correct": label.get("answer_correct"),
                })
                admitted = status in {"verified", "limited_evidence"}
                if deterministic or official:
                    row["served_acceptable"] = row["acceptable"]
                elif not admitted:
                    row["served_acceptable"] = row["expected_behavior"] != "answer"
                elif pruned and label.get("served_pruned"):
                    sl = label["served_pruned"]
                    row["served_acceptable"] = bool(sl["n_unsupported"] == 0 and sl["relevance"] >= 1 and ok)
                else:
                    row["served_acceptable"] = row["acceptable"]
            else:
                row["judge_ok"] = None
            rows.append(row)
    return rows


def analyze() -> dict[str, Any]:
    rows = [r for arm in ARMS for r in analyze_arm(arm)]
    summary = {arm: v1.summarize([r for r in rows if r["arm"] == arm]) for arm in ARMS if any(r["arm"] == arm for r in rows)}
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "rows.redacted.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows))
    (OUTPUT_DIR / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=("generate", "analyze", "routes"))
    ap.add_argument("--split", choices=("dev", "test"), default="dev")
    ap.add_argument("--arm", choices=ARMS, default="G0")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--confirm-single-test-run", action="store_true")
    args = ap.parse_args()
    if args.stage == "generate":
        if args.split == "test" and not args.confirm_single_test_run:
            sys.exit("test is generated once per arm: pass --confirm-single-test-run")
        print(json.dumps(generate(args.split, args.arm, args.limit)))
    elif args.stage == "routes":
        print(json.dumps(capture_g2_routes()))
    else:
        print(json.dumps(analyze(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
