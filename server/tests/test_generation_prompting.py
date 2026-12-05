"""Offline generation evaluation must measure the exact production prompt.

``render_prompt`` is used by ``evaluation/generation_benchmark.py`` to replay frozen contexts
without the RetrievalQA chain. These tests pin it to the chain's own output byte for byte, and pin
the preregistered strategy directive hashes (docs/generation_preregistration_202612.md).
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest
from langchain_core.documents import Document
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.retrievers import BaseRetriever

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules import intents, llm  # noqa: E402


class _FixedRetriever(BaseRetriever):
    docs: list[Document]

    def _get_relevant_documents(self, query, *, run_manager=None):  # noqa: ARG002
        return list(self.docs)


class _RecordingModel(FakeListChatModel):
    seen: list = []

    def _call(self, messages, stop=None, run_manager=None, **kwargs):  # noqa: ARG002
        type(self).seen.append(messages)
        return "ok"


@pytest.mark.parametrize("strategy", ["structured_lookup", "self_check", "few_shot_grounded"])
@pytest.mark.parametrize("language", ["tr", "en"])
def test_render_prompt_matches_retrieval_qa(monkeypatch, strategy, language):
    docs = [
        Document(page_content="[Source: curriculum_requirement]\nCS 300 is 3 SU."),
        Document(page_content="[Source: course_syllabus]\nCS 412 covers supervised learning."),
    ]
    _RecordingModel.seen = []
    monkeypatch.setattr(llm, "_build_llm", lambda: _RecordingModel(responses=["ok"]))
    chain = llm.get_llm_chain(
        _FixedRetriever(docs=docs), intent=intents.COURSE_DETAIL,
        language=language, prompt_strategy=strategy,
    )
    question = "Compare the topics covered by CS 412 and CS 445."
    chain.invoke({"query": question})
    sent = _RecordingModel.seen[-1][0].content

    rendered = llm.render_prompt(
        [d.page_content for d in docs], question,
        intent=intents.COURSE_DETAIL, language=language, prompt_strategy=strategy,
    )
    assert rendered == sent


PREREGISTERED_DIRECTIVES = {
    "structured_lookup": "15a27de0228dc32279acde9e6731d5ceb16a7aa54a4efdf0f28de47323ce9cef",
    "few_shot_grounded": "59756354b8eff570affeb4ed61ddb0e36309ffab6998c5891193ddce6b2bb774",
    "self_check": "39fa8fec1e544afe8e5bdcff46552f5a7b549f8ac33d8c281cc2dcc2dc92e216",
    "json_structured": "d9d703cf1625279676ec6cc39c41a970550759130738e511ff9ac3ed9b19bff5",
}


@pytest.mark.parametrize("strategy,digest", sorted(PREREGISTERED_DIRECTIVES.items()))
def test_strategy_directives_match_the_2026_12_preregistration(strategy, digest):
    text = llm._PROMPT_STRATEGIES[strategy]
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == digest


def test_json_answer_schema_is_strict_and_requires_sources():
    schema = llm.JSON_ANSWER_SCHEMA
    assert schema["type"] == "json_schema" and schema["json_schema"]["strict"] is True
    body = schema["json_schema"]["schema"]
    assert body["required"] == ["answer", "claims", "missing"]
    assert body["properties"]["claims"]["items"]["required"] == ["sentence", "source"]
