"""RAG generation evaluation: judge parsing, endpoint definition and statistics."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluation import rag_eval  # noqa: E402
from evaluation.eval_llm_client import parse_reset_seconds  # noqa: E402


def _judge(**overrides) -> str:
    data = {
        "claims": [{"claim": "x", "verdict": "supported"}, {"claim": "y", "verdict": "general"}],
        "answer_relevance": 2,
        "abstained": "none",
        "context_useful": [1, 0, 1],
        "context_sufficiency": "sufficient",
        "reference_supported": None,
        "answer_correct": None,
    }
    data.update(overrides)
    return json.dumps(data)


def test_judge_output_is_normalised_and_unknown_verdicts_fail_closed():
    parsed = rag_eval.parse_judge(
        "```json\n" + _judge(claims=[{"verdict": "SUPPORTED"}, {"verdict": "maybe"}]) + "\n```", 3
    )
    assert parsed["claim_verdicts"] == ["supported", "unsupported"]
    assert rag_eval.parse_judge("not json at all", 3) is None


def test_context_useful_is_padded_or_truncated_to_the_record_count():
    assert rag_eval.parse_judge(_judge(context_useful=[1]), 3)["context_useful"] == [1, 0, 0]
    assert rag_eval.parse_judge(_judge(context_useful=[1, 1, 1, 1]), 2)["context_useful"] == [1, 1]


def test_acceptable_requires_no_unsupported_claim_relevance_and_correct_abstention():
    ok = rag_eval.score_row(rag_eval.parse_judge(_judge(), 3), "answer")
    assert ok["acceptable"] and ok["faithfulness_policy"] == 1.0 and ok["faithfulness_strict"] == 0.5
    fabricated = rag_eval.score_row(
        rag_eval.parse_judge(_judge(claims=[{"verdict": "unsupported"}]), 3), "answer"
    )
    assert not fabricated["acceptable"]
    refused_when_answerable = rag_eval.score_row(
        rag_eval.parse_judge(_judge(abstained="full"), 3), "answer"
    )
    assert not refused_when_answerable["acceptable"]
    answered_when_unanswerable = rag_eval.score_row(rag_eval.parse_judge(_judge(), 3), "abstain")
    assert not answered_when_unanswerable["acceptable"]
    assert rag_eval.score_row(None, "answer") == {"judge_ok": False}


def test_context_precision_is_rank_weighted():
    assert rag_eval.context_precision([1, 0, 1]) == pytest.approx((1 / 1 + 2 / 3) / 2)
    assert rag_eval.context_precision([0, 0]) == 0.0


def test_cluster_bootstrap_pairs_items_and_counts_unpaired():
    rows = []
    for index in range(10):
        rows.append({"item_id": f"i{index}", "cluster_id": f"c{index % 5}", "arm": "A", "m": 0.0})
        rows.append({"item_id": f"i{index}", "cluster_id": f"c{index % 5}", "arm": "B", "m": 1.0})
    rows.append({"item_id": "lonely", "cluster_id": "c9", "arm": "A", "m": 1.0})
    result = rag_eval.cluster_bootstrap_delta(rows, metric="m", baseline="A", candidate="B", resamples=500)
    assert result["delta"] == 1.0 and result["ci95"] == [1.0, 1.0]
    assert result["n_clusters"] == 5 and result["unpaired"] == 1


def test_exact_mcnemar_wilson_and_kappa():
    assert rag_eval.mcnemar_exact(0, 0) == 1.0
    assert rag_eval.mcnemar_exact(0, 8) == pytest.approx(2 / 256)
    low, high = rag_eval.wilson(5, 10)
    assert low < 0.5 < high
    assert rag_eval.cohen_kappa([1, 1, 0, 0], [1, 1, 0, 0]) == 1.0
    assert rag_eval.cohen_kappa([1, 0, 1, 0], [0, 1, 0, 1]) == -1.0


def test_rate_limit_reset_durations_parse():
    assert parse_reset_seconds("1m26.4s") == pytest.approx(86.4)
    assert parse_reset_seconds("870ms") == pytest.approx(0.87)
    assert parse_reset_seconds("1h10m33.6s") == pytest.approx(4233.6)
