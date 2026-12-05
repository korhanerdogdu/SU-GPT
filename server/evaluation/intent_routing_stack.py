from __future__ import annotations

"""End-to-end replica of the routing decisions a student experiences, for benchmarking.

`/ask/` interleaves routing with I/O (MongoDB profile, schedules, retrieval, provider), so the
benchmark cannot call it hundreds of times. This module replays only the *routing* decisions of
``ask_question`` in their production order, calling the production functions themselves
(``main._resolve_intent``, ``rag_router.route_query``, ``official_lookup.answer``,
``requirement_lookup``, ``gpa_planner`` ...). Assumptions, stated so they can be checked:

* an authenticated student with a complete profile (so profile gates pass);
* a cold turn (no working context) unless one is passed in;
* no saved schedule (schedule follow-ups need context and are covered by the rewrite benchmark).

The returned label is mapped onto the intent-v2 benchmark vocabulary (``FINAL_TO_LABEL``).
``server/tests/test_intent_v2_routing.py`` pins this replica to ``ask_question``'s branch order.
"""

from typing import Callable

from modules import intents
from modules.intent_detector import IntentDecision

Classifier = Callable[[str], IntentDecision]

# Final application intents that are finer-grained than the benchmark labels.
FINAL_TO_LABEL: dict[str, str] = {
    "syllabus": "course_detail",
    intents.INSTRUCTOR_TEACHING_LOOKUP: "course_detail",
    intents.INSTRUCTOR_PROFILE_LOOKUP: "course_detail",
    intents.COURSE_PREREQUISITE_LOOKUP: "course_detail",
    intents.COURSE_OFFERING_LOOKUP: "course_detail",
    intents.COURSE_REQUIREMENT_LOOKUP: "course_detail",
    intents.GRADUATION_PLAN: "graduation_status",
    "review_disabled": "review",
    "redirect_non_academic": "out_of_scope",
}


def route(question: str, classify: Classifier, working_context: dict | None = None) -> dict:
    """Return {"final": app intent, "label": benchmark label, "stage": deciding stage}."""
    import main
    from modules import gpa_planner, official_lookup, requirement_lookup
    from modules.language import detect_language
    from modules.rag_router import route_query

    language = detect_language(question)

    def command(final: str, stage: str) -> dict:
        return {"final": final, "label": final, "stage": stage, "classifier": None, "resolved": None}

    # Commands handled before intent resolution; only a *standalone* command ends the turn.
    # None of the benchmark rows is a command, so a hit here is a routing error.
    profile_command = main.parse_academic_profile_command(question)
    if profile_command and profile_command.standalone:
        return command(intents.ACADEMIC_PROFILE_UPDATE, "profile_command")
    course_command = main._course_history_command(question)
    if course_command and course_command.standalone:
        return command(intents.COURSE_HISTORY_UPDATE, "course_command")

    decision = classify(question)
    confident = decision.confident
    resolved = main._resolve_intent(
        question, decision.intent, working_context, classifier_confident=confident
    )
    routed = route_query(
        question, resolved, trust_resolved=confident, base=(decision.intent, decision.confidence)
    )
    intent = resolved if resolved == intents.MINOR else routed.intent

    def done(final: str, stage: str) -> dict:
        return {
            "final": final,
            "label": FINAL_TO_LABEL.get(final, final),
            "stage": stage,
            "classifier": decision.intent,
            "confident": confident,
            "resolved": resolved,
        }

    official = main._official_lookup_answer(question, language, resolved, confident)
    if main._should_redirect_without_retrieval(question, intent, classifier_confident=confident) and official is None:
        return done("redirect_non_academic", "redirect")
    if official is not None:
        return done(official.intent, "official_lookup")
    if requirement_lookup.is_lookup_question(question):
        return done(intents.COURSE_REQUIREMENT_LOOKUP, "requirement_lookup")
    if main._should_redirect_without_retrieval(question, intent, classifier_confident=confident):
        return done("redirect_non_academic", "redirect")
    if resolved == intents.GRADUATION_PLAN:
        intent = intents.GRADUATION_PLAN
    if resolved == intents.WEEKLY_SCHEDULE:
        intent = intents.WEEKLY_SCHEDULE
    if intent == intents.COURSE_RECOMMENDATION:
        if (
            not confident
            and not main.ACADEMIC_TOPIC_RE.search(question)
            and not main._has_interest_area(question)
        ):
            return done("redirect_non_academic", "recommendation_redirect")
        return done(intents.COURSE_RECOMMENDATION, "planner")
    if intent == intents.REVIEW:
        return done("review_disabled", "review_redirect")
    if intent == intents.WEEKLY_SCHEDULE:
        return done(intents.WEEKLY_SCHEDULE, "schedule_builder")
    if main._is_university_courses_query(question) or intent == intents.UNIVERSITY_COURSES:
        return done(intents.UNIVERSITY_COURSES, "university_courses")
    if gpa_planner.is_gpa_projection_query(question) or intent == intents.GPA_PROJECTION:
        return done(intents.GPA_PROJECTION, "gpa_planner")
    return done(intent, "retrieval")


def constant_other(_question: str) -> IntentDecision:
    """Guards-only baseline: the classifier never contributes."""
    return IntentDecision(intents.OTHER, 0.0, False, "none")
