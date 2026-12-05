from __future__ import annotations

"""Freeze production-path generation contexts for the 2026-12 generation benchmark.

Each question is sent through the real FastAPI ``/ask/`` route with an in-memory TestClient (no
ASGI lifespan, no running server touched). The provider is replaced by a capture stub, so this
step spends **zero** provider calls: it records exactly what the production pipeline would hand
to ``get_llm_chain`` (intent, answer language, prompt strategy, the stuffed context documents and
the retrieved evidence used by the grounding check) or that the request was answered by a
deterministic path and therefore never reaches the generator.

Frozen contexts are written to the local evaluation cache (outside the repository, because they
contain retrieved text and the question-specific prompt inputs). The committed dataset row keeps
only identifiers, labels, chunk ids and SHA-256 digests (CLAUDE.md sections 1.7 and 9).
"""

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_ROOT = REPO_ROOT / "server"
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from evaluation.eval_llm_client import DEFAULT_CACHE_DIR  # noqa: E402

QUESTIONS_PATH = REPO_ROOT / "data" / "benchmark" / "generation_questions_v1.jsonl"
DATASET_PATH = REPO_ROOT / "data" / "benchmark" / "generation_eval_v1.jsonl"
CONTEXT_CACHE = DEFAULT_CACHE_DIR / "contexts"
SPLIT_SEED = 20261205


class _ReachedGenerator(Exception):
    pass


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def context_digest(context_texts: list[str], question: str, intent: str, language: str) -> str:
    return sha256_text(json.dumps([question, intent, language, context_texts], ensure_ascii=False))


def capture(questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Run each question through ``/ask/`` with a capture stub instead of the provider."""

    from fastapi.testclient import TestClient

    import main as main_module

    captured: dict[str, Any] = {}

    def fake_chain(retriever, intent, language, prompt_strategy):
        captured["context_texts"] = [doc.page_content for doc in retriever.documents]
        captured["context_meta"] = [
            {
                "source": str((doc.metadata or {}).get("source") or ""),
                "document_type": str(
                    (doc.metadata or {}).get("document_type")
                    or (doc.metadata or {}).get("documentType")
                    or ""
                ),
                "chunk_id": str((doc.metadata or {}).get("chunk_id") or ""),
            }
            for doc in retriever.documents
        ]
        captured["intent"] = intent
        captured["language"] = language
        captured["prompt_strategy"] = prompt_strategy
        return object()

    def fake_query(_chain, llm_question):
        captured["llm_question"] = llm_question
        # Return a neutral non-empty answer so the route reaches the grounding call below.
        return {"response": "-", "sources": ["capture"], "source_chunk_ids": []}

    def fake_coverage(_answer, evidence_texts):
        captured["evidence_texts"] = list(evidence_texts)
        return True

    async def discard_turn(*_args, **_kwargs):
        return None

    originals = (
        main_module.get_llm_chain,
        main_module.query_chain,
        main_module.claim_coverage_supported,
        main_module.conversation_memory.append_turn,
    )
    main_module.get_llm_chain = fake_chain
    main_module.query_chain = fake_query
    main_module.claim_coverage_supported = fake_coverage
    main_module.conversation_memory.append_turn = discard_turn
    client = TestClient(main_module.app)
    rows: list[dict[str, Any]] = []
    try:
        for item in questions:
            captured.clear()
            main_module.resource_controller.reset_for_tests()
            response = client.post("/ask/", data={"question": item["question"]})
            payload = response.json() if response.status_code == 200 else {}
            reached = "context_texts" in captured
            row = {
                **item,
                "http_status": response.status_code,
                "route_intent": payload.get("intent"),
                "reaches_generator": reached,
                "deterministic_status": None if reached else (payload.get("confidence") or {}).get("status"),
            }
            if reached:
                digest = context_digest(
                    captured["context_texts"], captured["llm_question"], captured["intent"], captured["language"]
                )
                frozen = {
                    "question": item["question"],
                    "llm_question": captured["llm_question"],
                    "intent": captured["intent"],
                    "language": captured["language"],
                    "prompt_strategy": captured["prompt_strategy"],
                    "context_texts": captured["context_texts"],
                    "context_meta": captured["context_meta"],
                    "evidence_texts": captured.get("evidence_texts", []),
                }
                CONTEXT_CACHE.mkdir(parents=True, exist_ok=True)
                (CONTEXT_CACHE / f"{digest}.json").write_text(json.dumps(frozen, ensure_ascii=False))
                row.update(
                    {
                        "context_sha256": digest,
                        "generation_intent": captured["intent"],
                        "answer_language": captured["language"],
                        "context_doc_types": [m["document_type"] for m in captured["context_meta"]],
                        "context_chunk_ids": [m["chunk_id"] for m in captured["context_meta"] if m["chunk_id"]],
                        "evidence_count": len(captured.get("evidence_texts", [])),
                    }
                )
            rows.append(row)
    finally:
        (
            main_module.get_llm_chain,
            main_module.query_chain,
            main_module.claim_coverage_supported,
            main_module.conversation_memory.append_turn,
        ) = originals
    return rows


def load_frozen(context_sha256: str) -> dict[str, Any]:
    path = CONTEXT_CACHE / f"{context_sha256}.json"
    data = json.loads(path.read_text())
    recomputed = context_digest(data["context_texts"], data["llm_question"], data["intent"], data["language"])
    if recomputed != context_sha256:
        raise ValueError(f"frozen context {context_sha256[:12]} failed its digest check")
    return data


def assign_splits(rows: list[dict[str, Any]], seed: int = SPLIT_SEED) -> None:
    """Cluster-level split. Rows derived from the retrieval benchmark keep their existing split;
    authored clusters are shuffled with a fixed seed and dealt alternately within category so
    dev and test have the same category mix."""

    by_category: dict[str, list[str]] = {}
    fixed: dict[str, str] = {}
    for row in rows:
        if row.get("inherited_split"):
            fixed[row["cluster_id"]] = row["inherited_split"]
            continue
        by_category.setdefault(row["category"], [])
        if row["cluster_id"] not in by_category[row["category"]]:
            by_category[row["category"]].append(row["cluster_id"])
    rng = random.Random(seed)
    assignment: dict[str, str] = dict(fixed)
    offset = 0
    for category in sorted(by_category):
        clusters = sorted(by_category[category])
        rng.shuffle(clusters)
        for index, cluster in enumerate(clusters):
            if cluster in assignment:
                continue
            assignment[cluster] = "dev" if (index + offset) % 2 == 0 else "test"
        offset += len(clusters)
    for row in rows:
        row["split"] = assignment[row["cluster_id"]]


def retrieval_rows(limit_per_split: int, seed: int = SPLIT_SEED) -> list[dict[str, Any]]:
    """Sample template lookups (with reference answers) from the frozen retrieval splits."""

    rows: list[dict[str, Any]] = []
    for split in ("dev", "test"):
        path = REPO_ROOT / "data" / "benchmark" / f"retrieval_{split}.jsonl"
        source = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        rng = random.Random(f"{seed}:{split}")
        rng.shuffle(source)
        for item in source[:limit_per_split]:
            rows.append(
                {
                    "id": f"gen_{item['id']}",
                    "cluster_id": f"r_{item['id']}",
                    "language": item["language"],
                    "category": "lookup",
                    "question": item["question"],
                    "origin": f"retrieval_{split}.jsonl",
                    "reference_answer": item.get("reference_answer"),
                    "expected_chunk_ids": item.get("expected_chunk_ids") or [],
                    "inherited_split": split,
                    "answerable_reference": bool(item.get("answerable", True)),
                }
            )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrieval-sample", type=int, default=60)
    parser.add_argument("--out", default=str(DATASET_PATH))
    args = parser.parse_args()
    authored = [json.loads(line) for line in QUESTIONS_PATH.read_text().splitlines() if line.strip()]
    questions = authored + retrieval_rows(args.retrieval_sample)
    rows = capture(questions)
    assign_splits(rows)
    with open(args.out, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    reached = [row for row in rows if row["reaches_generator"]]
    print(json.dumps({
        "questions": len(rows),
        "reach_generator": len(reached),
        "by_split": {s: sum(r["split"] == s for r in reached) for s in ("dev", "test")},
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
