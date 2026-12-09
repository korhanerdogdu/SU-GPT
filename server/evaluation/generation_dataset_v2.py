from __future__ import annotations

"""Freeze production-path contexts for generation benchmark v2 (2026-12-09).

Same capture as ``generation_dataset`` (v1): each question goes through the real ``/ask/`` route
with a capture stub instead of the provider, so freezing spends zero model calls and records the
exact context the deployed pipeline (retrieval v4 decision included) would hand to the
generator. Questions are new (``generation_questions_v2.jsonl``, authored 2026-12-09, none
repeats v1). Clusters are split dev/test with a new seed; test is scored once.

    python -m evaluation.generation_dataset_v2
"""

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_ROOT = REPO_ROOT / "server"
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from evaluation.generation_dataset import assign_splits, capture  # noqa: E402

QUESTIONS_PATH = REPO_ROOT / "data" / "benchmark" / "generation_questions_v2.jsonl"
DATASET_PATH = REPO_ROOT / "data" / "benchmark" / "generation_eval_v2.jsonl"
SPLIT_SEED = 20261209


def main() -> int:
    questions = [json.loads(line) for line in QUESTIONS_PATH.read_text().splitlines() if line.strip()]
    v1 = REPO_ROOT / "data" / "benchmark" / "generation_questions_v1.jsonl"
    old = {json.loads(line)["question"] for line in v1.read_text().splitlines() if line.strip()}
    if old & {q["question"] for q in questions}:
        sys.exit("v2 repeats v1 wording")
    rows = capture(questions)
    assign_splits(rows, seed=SPLIT_SEED)
    with open(DATASET_PATH, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    reached = [row for row in rows if row["reaches_generator"]]
    print(json.dumps({
        "questions": len(rows),
        "reach_generator": len(reached),
        "by_split": {s: sum(r["split"] == s for r in reached) for s in ("dev", "test")},
        "deterministic": {s: sum(r["split"] == s and not r["reaches_generator"] for r in rows) for s in ("dev", "test")},
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
