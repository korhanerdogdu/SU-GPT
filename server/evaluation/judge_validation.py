"""Judge validation: agreement between the gpt-oss-120b judge and hand labels.

Hand labels live in ``data/benchmark/generation_human_labels_v1.jsonl`` (one row per judged
answer: faithful yes/no, relevance 0/1/2, abstained full/partial/none, plus a grounding label used
by ``grounding_benchmark.py``). Labels were assigned from the frozen context and the answer before
the judge output for that answer was read. Each label is bound to the SHA-256 of the exact answer
text; a label whose answer changed in the local cache is skipped, never re-used.

The judge is trusted for the primary endpoint only if Cohen's kappa on ``faithful`` >= 0.4
(docs/generation_preregistration_202612.md).

    cd server && ../.venv/bin/python -m evaluation.judge_validation
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from evaluation import rag_eval  # noqa: E402
from evaluation.generation_benchmark import OUTPUT_DIR, _run_path  # noqa: E402

REPO_ROOT = SERVER_DIR.parent
LABELS_PATH = REPO_ROOT / "data" / "benchmark" / "generation_human_labels_v1.jsonl"
KAPPA_REQUIRED = 0.4


def load_labels(path: Path = LABELS_PATH) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def judge_fields(parsed: dict[str, Any] | None) -> dict[str, Any] | None:
    if not parsed:
        return None
    return {
        "faithful": "unsupported" not in parsed.get("claim_verdicts", []),
        "answer_relevance": parsed.get("answer_relevance"),
        "abstained": parsed.get("abstained"),
    }


def pairs(labels: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Return aligned (label, judge) rows and the number of labels skipped (stale/missing)."""

    out: list[dict[str, Any]] = []
    skipped = 0
    for label in labels:
        path = _run_path(label["arm"], label["item_id"])
        if not path.exists():
            skipped += 1
            continue
        record = json.loads(path.read_text())
        answer = record.get("answer") or ""
        if hashlib.sha256(answer.encode("utf-8")).hexdigest() != label["answer_sha256"]:
            skipped += 1
            continue
        judged = judge_fields(record.get("judge"))
        if judged is None:
            skipped += 1
            continue
        out.append({"label": label, "judge": judged})
    return out, skipped


def evaluate(labels: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    aligned, skipped = pairs(load_labels() if labels is None else labels)
    report: dict[str, Any] = {"n": len(aligned), "skipped": skipped, "fields": {}}
    for field in ("faithful", "answer_relevance", "abstained"):
        agreement = rag_eval.judge_agreement(
            [(row["judge"][field], row["label"][field]) for row in aligned], field
        )
        report["fields"][field] = {
            "n": agreement.n,
            "accuracy": agreement.accuracy,
            "accuracy_wilson95": (
                rag_eval.wilson(round(agreement.accuracy * agreement.n), agreement.n)
                if agreement.n else None
            ),
            "cohen_kappa": agreement.kappa,
        }
    faithful = [(row["judge"]["faithful"], row["label"]["faithful"]) for row in aligned]
    report["faithful_confusion"] = {
        "judge_true_human_true": sum(j and h for j, h in faithful),
        "judge_true_human_false": sum(j and not h for j, h in faithful),
        "judge_false_human_true": sum((not j) and h for j, h in faithful),
        "judge_false_human_false": sum((not j) and (not h) for j, h in faithful),
    }
    kappa = report["fields"]["faithful"]["cohen_kappa"]
    report["judge_trusted_for_primary_endpoint"] = bool(
        report["n"] >= 50 and kappa is not None and kappa >= KAPPA_REQUIRED
    )
    report["kappa_required"] = KAPPA_REQUIRED
    report["labels_sha256"] = (
        hashlib.sha256(LABELS_PATH.read_bytes()).hexdigest() if LABELS_PATH.exists() else None
    )
    report["disagreements"] = [
        {"item_id": row["label"]["item_id"], "arm": row["label"]["arm"], "field": field,
         "judge": row["judge"][field], "human": row["label"][field]}
        for row in aligned
        for field in ("faithful",)
        if row["judge"][field] != row["label"][field]
    ]
    return report


def main() -> int:
    report = evaluate()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "judge_validation.json").write_text(json.dumps(report, indent=2, sort_keys=True))
    print(json.dumps({k: v for k, v in report.items() if k != "disagreements"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
