"""Chat flows from the 2026-12-06 owner review.

* Graduation / GPA questions over an empty course history ask for the history (transcript card or
  a pasted list) instead of returning a table of zeros.
* A recommendation without a stated interest is answered in general first and ends with one
  invitation to name an area; it is no longer withheld behind "which area interests you?".
* A bare interest reply ("NLP") continues the recommendation and keeps the conversation's
  language instead of falling back to the English out-of-scope message.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

import main as main_module
from modules import intents
from modules.language import detect_language_in_context, has_language_signal
from tests.test_demo_acceptance_response_contracts import _auth_headers, _patch_common_memory


def _profile(monkeypatch, completed: list[str], gpa_courses: list[dict] | None = None):
    async def profile(*_args, **_kwargs):
        return {"major": "CS", "degree_code": "BSCS", "curriculum_term": "202301", "academic_year": 1}

    async def completed_codes(*_args, **_kwargs):
        return list(completed)

    async def gpa(*_args, **_kwargs):
        courses = gpa_courses or []
        return {"gpa": None, "courses": courses, "gpa_eligible_su_credits": 0}

    def fail_provider(*_args, **_kwargs):
        raise AssertionError("this flow must not call the provider")

    monkeypatch.setattr(main_module, "get_academic_profile", profile)
    monkeypatch.setattr(main_module, "get_completed_course_codes", completed_codes)
    monkeypatch.setattr(main_module, "compute_gpa", gpa)
    monkeypatch.setattr(main_module, "answer_without_context_with_telemetry", fail_provider)


def _ask(question: str, session: str = "mvp-1") -> dict:
    response = TestClient(main_module.app).post(
        "/ask/",
        data={"question": question, "username": "student", "session_id": session, "mode": "hybrid_meta"},
        headers=_auth_headers(),
    )
    assert response.status_code == 200
    return response.json()


def test_graduation_status_with_empty_history_asks_for_the_course_history(monkeypatch):
    _patch_common_memory(monkeypatch)
    main_module.resource_controller.reset_for_tests()
    _profile(monkeypatch, completed=[])
    body = _ask("Mezuniyete ne kaldı?")
    assert body["course_history_required"] is True
    assert body["structured_content"]["kind"] == "needs_course_history"
    assert "transkript" in body["response"].lower()
    assert "0/125" not in body["response"]


def test_gpa_with_empty_history_asks_for_the_course_history(monkeypatch):
    _patch_common_memory(monkeypatch)
    main_module.resource_controller.reset_for_tests()
    _profile(monkeypatch, completed=[])
    body = _ask("Bu dönem GPA'mı ne kadar yükseltebilirim?")
    assert body["course_history_required"] is True
    assert body["intent"] == intents.GPA_PROJECTION
    assert "Hepsinden A" not in body["response"]


def test_graduation_status_with_history_answers_normally(monkeypatch):
    _patch_common_memory(monkeypatch)
    main_module.resource_controller.reset_for_tests()
    _profile(monkeypatch, completed=["MATH 101", "NS 101", "CS 201"])
    body = _ask("Mezuniyete ne kaldı?")
    assert not body.get("course_history_required")
    assert body["intent"] == intents.GRADUATION_STATUS


def test_recommendation_without_interest_answers_first_and_invites_an_area(monkeypatch):
    _patch_common_memory(monkeypatch)
    main_module.resource_controller.reset_for_tests()
    _profile(monkeypatch, completed=["MATH 101", "NS 101", "CS 201", "IF 100"])
    monkeypatch.setattr(main_module, "get_intent", lambda _q: intents.COURSE_RECOMMENDATION)
    body = _ask("Bana seçmeli ders önerir misin?")
    assert body["intent"] == intents.COURSE_RECOMMENDATION
    assert "Hangi alana ilgilisin?" not in body["response"]
    assert body["response"].rstrip().endswith("önerilerimi buna göre daraltabilirim.")
    assert body.get("structured_content")


def test_bare_interest_reply_continues_the_recommendation_in_turkish(monkeypatch):
    async def previous_turns(*_args, **_kwargs):
        return [{"user": "Bu dönem hangi dersleri almalıyım?", "assistant": "…"}]

    _patch_common_memory(monkeypatch, working_context={"last_intent": intents.COURSE_RECOMMENDATION, "active_topic": "course_recommendation"})
    monkeypatch.setattr(main_module.conversation_memory, "recent_turns", previous_turns)
    main_module.resource_controller.reset_for_tests()
    _profile(monkeypatch, completed=["MATH 101", "NS 101", "CS 201", "IF 100"])
    monkeypatch.setattr(main_module, "get_intent", lambda _q: intents.OUT_OF_SCOPE)
    body = _ask("NLP", session="mvp-nlp")
    assert body["intent"] == intents.COURSE_RECOMMENDATION
    assert "I can help with academic advising" not in body["response"]
    assert "daraltabilirim" not in body["response"]  # an interest was given


def test_signal_free_message_inherits_the_conversation_language():
    assert not has_language_signal("NLP")
    assert not has_language_signal("CS 201")
    assert detect_language_in_context("NLP", ["Bu dönem hangi dersleri almalıyım?"]) == "tr"
    assert detect_language_in_context("NLP", ["Which courses should I take?"]) == "en"
    assert detect_language_in_context("NLP", []) == "en"
    assert detect_language_in_context("Which courses?", ["Hangi dersler?"]) == "en"


def test_basic_science_listing_question_lists_courses_not_an_interest_question(monkeypatch):
    _patch_common_memory(monkeypatch)
    main_module.resource_controller.reset_for_tests()
    _profile(monkeypatch, completed=[])
    body = _ask("alabilceğim basic science dersleri nelerdir")
    assert body["intent"] == intents.COURSE_RECOMMENDATION
    assert "Hangi alana ilgilisin" not in body["response"]
    assert body["structured_content"]["kind"] == "category_courses"
    assert "ECTS" in body["response"]
    assert any("degree_requirements/CS/202301" in source for source in body["sources"])


def test_bare_interest_after_area_elective_list_narrows_the_same_category(monkeypatch):
    _patch_common_memory(
        monkeypatch,
        working_context={"active_topic": "category_courses", "last_category": "area_electives", "last_intent": intents.COURSE_RECOMMENDATION},
    )
    main_module.resource_controller.reset_for_tests()
    _profile(monkeypatch, completed=["MATH 101", "NS 101", "CS 201", "IF 100", "CS 204", "CS 300", "MATH 204", "CS 301"])
    monkeypatch.setattr(main_module, "get_intent", lambda _q: intents.OUT_OF_SCOPE)
    body = _ask("NLP", session="mvp-area")
    assert body["intent"] == intents.COURSE_RECOMMENDATION
    assert body["structured_content"]["kind"] == "category_courses"


def test_pasted_course_list_is_saved_to_the_course_history(monkeypatch):
    _patch_common_memory(monkeypatch)
    main_module.resource_controller.reset_for_tests()
    _profile(monkeypatch, completed=[])
    saved: list = []

    async def apply(_username, courses):
        saved.extend(courses)
        return {"matched": [c.course_code for c in courses], "unmatched": [], "courses": []}

    monkeypatch.setattr(main_module, "apply_transcript_courses", apply)
    body = _ask("Aldığım dersler:\nCS 201 Introduction to Computing A 3\nMATH 101 Calculus I B+ 3.00\nNS 101 - A-")
    assert body["intent"] == "course_history_update"
    assert {c.course_code for c in saved} == {"CS 201", "MATH 101", "NS 101"}
    assert {c.course_code: c.grade for c in saved}["MATH 101"] == "B+"
    assert "3 dersi ders geçmişine kaydettim" in body["response"]


def test_a_single_course_question_is_not_taken_as_a_pasted_list(monkeypatch):
    from modules import course_paste

    assert course_paste.parse_pasted_courses("CS 201 ve CS 204 hangisi daha zor?") is None
    assert course_paste.parse_pasted_courses("CS 201'i aldım") is None


def test_deterministic_whatif_is_not_credited_to_the_model(monkeypatch):
    _patch_common_memory(monkeypatch)
    main_module.resource_controller.reset_for_tests()
    _profile(monkeypatch, completed=["CS 201", "MATH 101", "NS 101"])
    body = _ask("CS 300 alırsam mezuniyet kredim nasıl değişir?", session="mvp-whatif")
    assert body["structured_content"]["kind"] == "academic_tool"
    table = body["structured_content"]["tables"][0]
    assert table["columns"] and isinstance(table["rows"][0], dict)
    # Computed in code: the UI must not say "answered by <model>".
    assert body["model_used"] is False
    assert body["model_choice"]["id"]
