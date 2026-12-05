from __future__ import annotations

"""Regression tests for the intent-v2 routing stage (docs/intent_benchmark_202612.md).

Covers: the confident-classifier arbitration in ``main._resolve_intent``, the out-of-scope
redirect, course-command false positives found by the benchmark, the trusted retrieval route,
the intent-v2 activation gate and fallback, the deterministic follow-up rewriter, the frozen
dataset digest, and the benchmark routing replica's agreement with ``ask_question``'s order.
None of these tests loads the intent-v2 encoder: classifier decisions are injected.
"""

import inspect
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main as main_module
from modules import conversation_memory, intent_detector, intents
from modules.intent_detector import IntentDecision
from modules.rag_router import route_query

ROOT = Path(__file__).resolve().parents[2]


# --- course-history command false positives -------------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        # "ne çıkar" = "what comes up"; used to delete CS 300 from the transcript.
        "CS 300 finalinde ne çıkar?",
        "CS 300 finalinde ne çıkıyor?",
        # Timetable edit, not a transcript edit.
        "CS 306'yı programdan çıkar",
        "Remove CS 306 from my schedule",
        # GPA what-if: the grade is hypothetical, the question must reach the GPA planner.
        "CS 204'ten F aldım, tekrar alıp B alırsam ortalamam ne olur?",
        "What if I retake CS 204 and get a B?",
    ],
)
def test_questions_are_not_parsed_as_course_history_commands(question):
    command = main_module._course_history_command(question)
    assert command is None or not command.standalone


@pytest.mark.parametrize(
    "question,action",
    [
        ("CS 300'ü çıkar", "remove"),
        ("Remove CS 300 from my courses", "remove"),
        ("CS 204 dersinden B aldım", "upsert"),
    ],
)
def test_real_course_history_commands_still_parse(question, action):
    command = main_module._course_history_command(question)
    assert command is not None and command.standalone
    assert command.action == action


def test_advice_about_taking_a_course_does_not_mark_it_enrolled():
    # Found on the intent-v2 test split (post-hoc fix): this used to record CS 455 as "enrolled".
    assert main_module._course_history_command("Is CS 455 worth taking according to students?") is None
    command = main_module._course_history_command("I'm taking CS 201 this term")
    assert command is not None and command.status == "enrolled" and command.standalone


@pytest.mark.parametrize(
    "question,action",
    [
        ("Mezuniyet için kaç ECTS kaldı? MATH 101'i geçtim ama sayılıyor mu?", "upsert"),
        ("HIST 191'i almadım, 1. sınıfın diğer zorunlu dersleri hangileri?", "remove"),
    ],
)
def test_a_stated_fact_inside_a_question_is_recorded_and_the_question_still_answered(question, action):
    command = main_module._course_history_command(question)
    assert command is not None and command.action == action
    assert not command.standalone


# --- redirect and arbitration -----------------------------------------------------------------


def test_out_of_scope_label_redirects_without_retrieval():
    assert main_module._should_redirect_without_retrieval(
        "Kampüste en iyi kahve nerede?", intents.OUT_OF_SCOPE, classifier_confident=True
    )


def test_confident_other_is_not_redirected_even_without_academic_keywords():
    # Add/drop questions lack the legacy ACADEMIC_TOPIC_RE vocabulary but are academic.
    assert not main_module._should_redirect_without_retrieval(
        "Ders ekleme bırakma ne zaman?", intents.OTHER, classifier_confident=True
    )


def test_unconfident_other_keeps_the_legacy_keyword_redirect():
    assert main_module._should_redirect_without_retrieval(
        "Kampüste en iyi kahve nerede?", intents.OTHER, classifier_confident=False
    )


def test_confident_classifier_label_precedes_cold_keyword_guards():
    # "recommend" used to force course_recommendation regardless of the object.
    assert (
        main_module._resolve_intent(
            "Recommend a major for me", intents.MAJOR_SELECTION, None, classifier_confident=True
        )
        == intents.MAJOR_SELECTION
    )


def test_unconfident_classifier_keeps_the_legacy_guard_chain():
    assert (
        main_module._resolve_intent("Recommend a major for me", intents.OTHER, None)
        == intents.COURSE_RECOMMENDATION
    )


@pytest.mark.parametrize(
    "question,classifier_label,expected",
    [
        ("Bu dönem hangi dersleri alayım?", intents.COURSE_RECOMMENDATION, intents.WEEKLY_SCHEDULE),
        ("Which courses should I take this term?", intents.COURSE_RECOMMENDATION, intents.WEEKLY_SCHEDULE),
        ("Mezun olana kadar hangi dersleri almalıyım?", intents.WEEKLY_SCHEDULE, intents.COURSE_RECOMMENDATION),
        ("What should I take until graduation?", intents.WEEKLY_SCHEDULE, intents.COURSE_RECOMMENDATION),
    ],
)
def test_starter_chip_contracts_hold_against_a_confident_wrong_label(question, classifier_label, expected):
    assert (
        main_module._resolve_intent(question, classifier_label, None, classifier_confident=True)
        == expected
    )


def test_official_lookup_defers_to_a_confident_non_course_label(monkeypatch):
    monkeypatch.setattr(main_module, "OFFICIAL_LOOKUP_DEFERS_TO_CONFIDENT_CLASSIFIER", True)
    calls = []
    monkeypatch.setattr(main_module.official_lookup, "answer", lambda q, language: calls.append(q) or None)
    assert main_module._official_lookup_answer("CS 201 zor mu?", "tr", intents.REVIEW, True) is None
    assert calls == []
    main_module._official_lookup_answer("CS 201 kaç kredi?", "tr", intents.COURSE_DETAIL, True)
    main_module._official_lookup_answer("CS 201 zor mu?", "tr", intents.REVIEW, False)
    assert len(calls) == 2


# --- retrieval route ---------------------------------------------------------------------------


def test_trusted_route_skips_coarse_keyword_rerouting():
    # A bare "final" used to send a review question to the exam corpus.
    trusted = route_query(
        "CS 300 finali zor mu, hocası nasıl?",
        intents.REVIEW,
        trust_resolved=True,
        base=(intents.REVIEW, 0.9),
    )
    assert trusted.intent == intents.REVIEW
    assert trusted.document_types == ["review"]


def test_trusted_course_detail_keeps_the_syllabus_refinement():
    routed = route_query(
        "CS 412 syllabus'ı nerede?", intents.COURSE_DETAIL, trust_resolved=True, base=(intents.COURSE_DETAIL, 0.9)
    )
    assert routed.intent == "syllabus"


def test_untrusted_route_is_unchanged():
    routed = route_query("CS 412 syllabus'ı nerede?", intents.OTHER, base=(intents.OTHER, 0.1))
    assert routed.intent == "syllabus"


# --- intent-v2 activation gate -----------------------------------------------------------------


def test_intent_v2_is_disabled_without_an_artifact(tmp_path):
    selection = tmp_path / "selection.json"
    selection.write_text(json.dumps({"winner": "lr_e5-base", "beats_shipped": True}), encoding="utf-8")
    classifier = intent_detector.IntentV2Classifier(tmp_path / "missing.joblib", selection)
    assert not classifier.enabled


def test_intent_v2_is_disabled_when_the_winner_did_not_beat_the_shipped_classifier(tmp_path):
    artifact = tmp_path / "model.joblib"
    artifact.write_bytes(b"placeholder")
    selection = tmp_path / "selection.json"
    selection.write_text(json.dumps({"winner": "tfidf_lr", "beats_shipped": False}), encoding="utf-8")
    assert not intent_detector.IntentV2Classifier(artifact, selection).enabled


def test_intent_v2_can_be_switched_off_by_environment(tmp_path, monkeypatch):
    artifact = tmp_path / "model.joblib"
    artifact.write_bytes(b"placeholder")
    selection = tmp_path / "selection.json"
    selection.write_text(json.dumps({"winner": "tfidf_lr", "beats_shipped": True}), encoding="utf-8")
    monkeypatch.setenv("INTENT_V2_ENABLED", "0")
    assert not intent_detector.IntentV2Classifier(artifact, selection).enabled


def test_intent_v2_failure_falls_back_to_the_legacy_detector(monkeypatch):
    class Broken:
        enabled = True

        def decide(self, _query):
            raise RuntimeError("model cache missing")

    monkeypatch.setattr(intent_detector, "intent_v2", Broken())
    monkeypatch.setattr(intent_detector.detector, "predict_with_confidence", lambda q, threshold=0.3: ("diger", 0.2))
    decision = intent_detector.get_intent_decision("anything")
    assert decision.source == "legacy"
    assert not decision.confident


def test_intent_v2_abstains_below_its_threshold(monkeypatch):
    classifier = intent_detector.IntentV2Classifier.__new__(intent_detector.IntentV2Classifier)
    classifier._bundle = {"threshold": 0.4}
    monkeypatch.setattr(classifier, "probabilities", lambda q: {"review": 0.35, "exam": 0.30, "other": 0.35})
    decision = classifier.decide("x")
    assert decision.intent == intents.OTHER and not decision.confident
    monkeypatch.setattr(classifier, "probabilities", lambda q: {"review": 0.8, "exam": 0.2})
    decision = classifier.decide("x")
    assert decision.intent == intents.REVIEW and decision.confident


def test_legacy_raw_label_api_stays_on_the_legacy_detector(monkeypatch):
    # Frozen evaluation scripts read the legacy Turkish label; intent-v2 must not leak into it.
    class Loud:
        enabled = True

        def decide(self, _query):  # pragma: no cover - must not be called
            raise AssertionError("intent-v2 consulted by the legacy raw-label API")

    monkeypatch.setattr(intent_detector, "intent_v2", Loud())
    monkeypatch.setattr(intent_detector.detector, "predict_with_confidence", lambda q, threshold=0.3: ("sinav", 0.7))
    assert intent_detector.get_raw_intent_with_confidence("x") == ("sinav", 0.7)


# --- deterministic follow-up rewriting ------------------------------------------------------------

CONTEXT = {"last_course_id": "CS 412", "last_intent": intents.INSTRUCTOR_TEACHING_LOOKUP}


@pytest.mark.parametrize(
    "followup,prior,expected_text,rule",
    [
        ("peki CS 300?", "CS 412'nin önkoşulu nedir?", "CS 300'nin önkoşulu nedir?", "substitution"),
        ("what about CS 301?", "What are the prerequisites for CS 412?", "What are the prerequisites for CS 301?", "substitution"),
        ("Bu dersin kaç kredisi var?", None, "CS 412 kaç kredisi var?", "anaphora"),
        ("who teaches it?", None, "who teaches CS 412?", "anaphora"),
        ("peki önkoşulu ne?", None, "CS 412 önkoşulu ne?", "ellipsis"),
        ("learning outcomes?", None, "CS 412 learning outcomes?", "ellipsis"),
    ],
)
def test_follow_ups_are_rewritten_with_the_previous_course(followup, prior, expected_text, rule):
    result = conversation_memory.rewrite_standalone(followup, CONTEXT, prior)
    assert result.changed and result.rule == rule
    assert result.text == expected_text


@pytest.mark.parametrize(
    "followup",
    [
        "peki mezuniyetime kaç kredi kaldı?",
        "ok, and how many credits do I still need to graduate?",
        "tamam teşekkürler",
        "ok thanks",
        "CS 306'nın önkoşulu nedir?",
        "What are the prerequisites for CS 306?",
        "Should I go with CS or IE as my major?",
    ],
)
def test_topic_shifts_and_standalone_questions_are_not_rewritten(followup):
    result = conversation_memory.rewrite_standalone(followup, CONTEXT, "Who teaches CS 412?")
    assert not result.changed
    assert result.text == followup


def test_rewriting_needs_a_previous_course():
    result = conversation_memory.rewrite_standalone("peki önkoşulu ne?", {}, None)
    assert not result.changed and result.rule == "no_context"


def test_rewriting_never_translates_the_follow_up():
    from modules.language import detect_language

    for followup in ("peki hocası kim?", "Bu dersin kaç kredisi var?", "who teaches it?"):
        result = conversation_memory.rewrite_standalone(followup, CONTEXT, None)
        assert detect_language(result.text) == detect_language(followup)


@pytest.mark.parametrize("followup", ["peki CS 300?", "peki MATH 101?", "tamam teşekkürler"])
def test_turkish_follow_up_cues_select_a_turkish_answer(followup):
    from modules.language import detect_language

    # The answer language is decided from the student's own words; a code-only "peki X?" used to
    # be answered in English.
    assert detect_language(followup) == "tr"


def test_ask_question_rewrites_before_classification_and_after_commands():
    source = inspect.getsource(main_module.ask_question)
    rewrite_at = source.index("conversation_memory.rewrite_standalone(")
    assert source.index("_course_history_command(original_question)") < rewrite_at
    assert rewrite_at < source.index("_pipeline_blocking(_detect_intent, question)")
    # Answer language is computed from the student's own words, before any rewrite.
    assert source.index("detect_language(original_question)") < rewrite_at


# --- frozen dataset and replica ------------------------------------------------------------------


def test_intent_v2_dataset_matches_its_frozen_manifest():
    from evaluation import intent_v2_dataset

    intent_v2_dataset.verify()
    rows = [json.loads(line) for line in (ROOT / "data/benchmark/intent_v2/utterances.jsonl").read_text(encoding="utf-8").splitlines()]
    families = {}
    for row in rows:
        families.setdefault(row["family"], set()).add(row["split"])
    assert all(len(splits) == 1 for splits in families.values()), "a paraphrase family spans splits"


def test_routing_replica_follows_ask_question_branch_order():
    """The benchmark replica (evaluation/intent_routing_stack.py) must replay ask_question's order."""
    source = inspect.getsource(main_module.ask_question)
    markers = [
        "_course_history_command(original_question)",
        "_pipeline_blocking(_detect_intent, question)",
        "_resolve_intent(",
        "route_query(",
        "_official_lookup_answer(",
        "_should_redirect_without_retrieval(",
        "requirement_lookup.is_lookup_question(",
        "recommendation_intent = intent == intents.COURSE_RECOMMENDATION",
        "_is_university_courses_query(original_question) or intent == intents.UNIVERSITY_COURSES",
        "gpa_planner.is_gpa_projection_query(original_question) or intent == intents.GPA_PROJECTION",
    ]
    positions = [source.index(marker) for marker in markers]
    assert positions == sorted(positions)


def test_routing_replica_maps_a_confident_out_of_scope_label_to_a_redirect():
    from evaluation.intent_routing_stack import route

    decision = IntentDecision(intents.OUT_OF_SCOPE, 0.9, True, "test")
    routed = route("Kampüste en iyi kahve nerede?", lambda _q: decision)
    assert routed["label"] == intents.OUT_OF_SCOPE


# --- retrieval query view (docs/retrieval_benchmark_202612.md section 7.5) -----------------------


def test_lab_retrieval_modes_receive_the_raw_question_and_legacy_modes_the_augmented_one():
    augmented = main_module._retrieval_query_for_intent("CS 300 final konuları?", intents.EXAM)
    assert augmented != "CS 300 final konuları?"
    for mode in ("hybrid_meta", "hybrid_rerank"):
        assert main_module._query_for_retrieval_mode(mode, "CS 300 final konuları?", augmented) == (
            "CS 300 final konuları?"
        )
    for mode in ("hybrid", "bm25", "dense"):
        assert main_module._query_for_retrieval_mode(mode, "CS 300 final konuları?", augmented) == augmented


@pytest.mark.parametrize("mode, expect_raw", [("hybrid_meta", True), ("hybrid", False)])
def test_ask_passes_the_unaugmented_question_to_the_lab_retriever(monkeypatch, mode, expect_raw):
    """/ask used to append intent keywords before the lab retriever, which costs it Hit@1."""
    from fastapi.testclient import TestClient
    from modules import retrieval_modes

    async def no_context(*_args, **_kwargs):
        return {}

    async def no_turns(*_args, **_kwargs):
        return []

    async def no_append(*_args, **_kwargs):
        return None

    async def no_user_context(*_args, **_kwargs):
        return ""

    monkeypatch.setattr(main_module.conversation_memory, "get_working_context", no_context)
    monkeypatch.setattr(main_module.conversation_memory, "recent_turns", no_turns)
    monkeypatch.setattr(main_module.conversation_memory, "append_turn", no_append)
    monkeypatch.setattr(main_module, "get_user_course_context", no_user_context)
    monkeypatch.setattr(main_module, "get_vectorstore", lambda: object())
    # Unconfident override seam: no encoder is loaded.
    monkeypatch.setattr(main_module, "get_intent", lambda _q: intents.EXAM)
    main_module.resource_controller.reset_for_tests()
    seen: dict = {}

    def capture(_mode, **kwargs):
        seen["query"] = kwargs["query"]
        seen["filter"] = kwargs.get("metadata_filter")
        return retrieval_modes.RetrievalOutcome(mode=_mode)

    monkeypatch.setattr(main_module.retrieval_modes, "retrieve", capture)
    question = "What topics usually come up in past exams for CS 300?"
    response = TestClient(main_module.app).post("/ask/", data={"question": question, "mode": mode})
    assert response.status_code == 200
    assert "query" in seen, "the question did not reach retrieval"
    if expect_raw:
        assert seen["query"] == question
    else:
        assert seen["query"].startswith(question) and seen["query"] != question
