"""Confidence-gate calibration on hand-labelled generator answers (observable signals only).

Label: ``acceptable_human`` = hand label faithful AND relevance >= 1 AND abstention consistent
with the item's expected behaviour (same definition as the judge endpoint, but from the human
labels in ``data/benchmark/generation_human_labels_v1.jsonl``).

Observable score per answer, computed in code (never model self-report):
    0.0 if a hard grounding check fails (unknown course code, number, category, prerequisite,
    instructor) or the answer is empty / in the wrong language; otherwise the minimum
    best-span support over checked claims (1.0 when the answer makes no checkable claim).

Rule (docs/generation_preregistration_202612.md): choose the threshold with maximum Youden J on
dev; adopt it only if on test it lowers the admitted-unacceptable rate versus the current gate and
raises the refused-acceptable rate by at most 5 points.

    cd server && ../.venv/bin/python -m evaluation.confidence_gate [--split test]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from evaluation import rag_eval  # noqa: E402
from evaluation.generation_benchmark import OUTPUT_DIR, _run_path, load_items  # noqa: E402
from evaluation.generation_dataset import load_frozen  # noqa: E402
from evaluation.judge_validation import load_labels  # noqa: E402
from modules import claim_coverage  # noqa: E402
from modules.language import analyze_language  # noqa: E402

THRESHOLDS = tuple(round(index / 20, 2) for index in range(21))


def observable_score(answer: str, evidence: list[str], language: str) -> tuple[float, bool, bool]:
    """(score, current_gate_admits, legacy_gate_admits)."""

    if not answer.strip():
        return 0.0, False, False
    analysis = analyze_language(answer)
    language_ok = analysis.signal_token_count < 3 or analysis.response_language == language
    report = claim_coverage.assess_grounding(answer, evidence)
    legacy = claim_coverage.legacy_claim_coverage_supported(answer, evidence)
    hard = {"unknown_course_code", "unsupported_number", "unsupported_category",
            "unsupported_relation", "unknown_name", "no_evidence"}
    if not language_ok or hard & set(report.reasons):
        score = 0.0
    else:
        score = report.min_support if report.min_support is not None else 1.0
    return float(score), bool(report.supported and language_ok), bool(legacy and language_ok)


def rows(split: str) -> list[dict[str, Any]]:
    items = {item["id"]: item for item in load_items()}
    out = []
    for label in load_labels():
        item = items.get(label["item_id"])
        if item is None or item["split"] != split:
            continue
        record = json.loads(_run_path(label["arm"], label["item_id"]).read_text())
        frozen = load_frozen(item["context_sha256"])
        score, current, legacy = observable_score(
            record.get("answer") or "", frozen["evidence_texts"], frozen["language"]
        )
        acceptable = bool(
            label["faithful"]
            and label["answer_relevance"] >= 1
            and rag_eval.abstention_correct(label["abstained"], item.get("expected_behavior") or "answer")
        )
        out.append({"item_id": item["id"], "arm": label["arm"], "language": item["language"],
                    "score": score, "current": current, "legacy": legacy,
                    "acceptable": acceptable,
                    "abstention_ok": (item.get("expected_behavior") in {"abstain", "partial"})})
    return out


def served(admitted: list[bool], data: list[dict[str, Any]]) -> float | None:
    """Share of questions where the student sees an acceptable result: an admitted acceptable
    answer, or the server's abstention when the context does not support a full answer."""

    if not data:
        return None
    return sum(
        (row["acceptable"] if a else row["abstention_ok"]) for a, row in zip(admitted, data)
    ) / len(data)


def rates(admitted: list[bool], acceptable: list[bool]) -> dict[str, Any]:
    bad = [a for a, ok in zip(admitted, acceptable) if not ok]
    good = [a for a, ok in zip(admitted, acceptable) if ok]
    return {
        "admitted_unacceptable_rate": sum(bad) / len(bad) if bad else None,
        "refused_acceptable_rate": sum(not a for a in good) / len(good) if good else None,
        "n_unacceptable": len(bad),
        "n_acceptable": len(good),
        "admission_rate": sum(admitted) / len(admitted) if admitted else None,
    }


def youden(rows_: list[dict[str, Any]]) -> dict[str, Any]:
    sweep = {}
    best = None
    for threshold in THRESHOLDS:
        admitted = [row["current"] and row["score"] >= threshold for row in rows_]
        r = rates(admitted, [row["acceptable"] for row in rows_])
        if r["admitted_unacceptable_rate"] is None or r["refused_acceptable_rate"] is None:
            continue
        j = (1 - r["refused_acceptable_rate"]) - r["admitted_unacceptable_rate"]
        sweep[str(threshold)] = {**r, "youden_j": j}
        if best is None or j > best[1] + 1e-12:
            best = (threshold, j)
    return {"selected": None if best is None else best[0], "sweep": sweep}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--threshold", type=float, help="frozen dev threshold, for --split test")
    args = parser.parse_args()
    data = rows(args.split)
    acceptable = [row["acceptable"] for row in data]
    report: dict[str, Any] = {
        "split": args.split,
        "n": len(data),
        "legacy_gate": rates([row["legacy"] for row in data], acceptable),
        "current_gate_v2": rates([row["current"] for row in data], acceptable),
        "no_gate": rates([True] * len(data), acceptable),
    }
    report["served_acceptable"] = {
        "no_gate": served([True] * len(data), data),
        "legacy_gate": served([row["legacy"] for row in data], data),
        "current_gate_v2": served([row["current"] for row in data], data),
    }
    if args.split == "dev":
        report["youden"] = youden(data)
        threshold = report["youden"]["selected"]
    else:
        threshold = args.threshold
    if threshold is not None:
        report["threshold"] = threshold
        report["v2_plus_threshold"] = rates(
            [row["current"] and row["score"] >= threshold for row in data], acceptable
        )
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / f"confidence_gate_{args.split}.json").write_text(
        json.dumps(report, indent=2, sort_keys=True)
    )
    print(json.dumps({k: v for k, v in report.items() if k != "youden"}, indent=2))
    if "youden" in report:
        print("selected", report["youden"]["selected"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
