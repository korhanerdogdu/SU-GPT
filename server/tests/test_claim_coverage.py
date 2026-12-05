from __future__ import annotations

import sys

import pytest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules.claim_coverage import claim_coverage_supported, legacy_claim_coverage_supported


def test_grounded_answer_over_matching_evidence_is_supported():
    evidence = ["CS 306 Database Systems is a 3 SU core elective course with prerequisite CS 300."]
    answer = "CS 306 Database Systems is a 3 SU core elective, and its prerequisite is CS 300."
    assert claim_coverage_supported(answer, evidence)


def test_fabricated_claim_riding_on_real_citation_is_not_supported():
    # The citation label ("Official catalog") is real and authorized; the *content* of the
    # sentence about it is not backed by anything the evidence text actually says.
    evidence = ["CS 201 is an official catalog course."]
    answer = "CS 201 guarantees every student a one-million-dollar salary."
    assert not claim_coverage_supported(answer, evidence)


def test_turkish_grounded_answer_is_supported():
    evidence = ["CS 306 Veritabanı Sistemleri dersi 3 SU kredisindedir ve CS 300 ön koşuludur."]
    answer = "CS 306 Veritabanı Sistemleri dersi 3 SU kredisindedir, ön koşulu CS 300'dür."
    assert claim_coverage_supported(answer, evidence)


def test_no_evidence_text_is_never_supported():
    assert not claim_coverage_supported("CS 306 is a core elective.", [])
    assert not claim_coverage_supported("CS 306 is a core elective.", [""])


def test_terse_answer_with_no_checkable_claim_sentences_is_supported():
    # A bare course code plus citation has nothing this lexical check can confirm or deny --
    # citations_authorized already covers whether the label itself is real.
    evidence = ["CS 306 Database Systems, 3 SU."]
    assert claim_coverage_supported("CS 306.", evidence)


def test_honest_hedge_about_missing_admit_term_is_not_penalized():
    # Regression: a model correctly saying "I can't determine this without your admit term" was
    # being scored as an unsupported claim because that sentence naturally has low lexical
    # overlap with evidence about a *different* fact -- punishing exactly the honesty this
    # pipeline wants (CLAUDE.md: missing critical data -> explicit abstention, never a guess).
    evidence = [
        "For Computer Science and Engineering Undergraduate Program (BSCS), CS 303 - Logic and "
        "Digital System Design is a required course. A minimum of 29 SU credits of required "
        "courses is required for Fall 2022-2023 (202201)."
    ]
    answer = (
        "According to the degree requirements for the Computer Science and Engineering "
        "Undergraduate Program (BSCS), CS 303 is a required course. "
        "For Fall 2022-2023 (202201), a minimum of 29 SU credits of required courses is required. "
        "Since your admit term is not specified, we cannot determine the exact requirement for "
        "your case. Please provide your admit term for a more accurate answer."
    )
    assert claim_coverage_supported(answer, evidence)


def test_turkish_no_information_hedge_is_not_penalized():
    evidence = [
        "For Computer Science and Engineering Undergraduate Program (BSCS), CS 210 belongs to "
        "the faculty courses fens pool."
    ]
    answer = (
        "CS 210 dersinin ön koşulu hakkında bilgi bulunmamaktadır. "
        "Sadece CS 210 dersinin Computer Science and Engineering Undergraduate Program (BSCS) "
        "için faculty courses fens poolunda yer aldığı belirtilmiştir."
    )
    assert claim_coverage_supported(answer, evidence)


def test_a_wrong_number_surrounded_by_correct_vocabulary_is_caught():
    # Formerly a documented limitation of lexical-overlap grounding (v1). Grounding v2 checks
    # (value, unit) pairs against the evidence, so a single fabricated quantity fails the answer
    # even when every other token matches.
    evidence = [
        "For Computer Science and Engineering Undergraduate Program (BSCS), CS 303 is a "
        "required course. A minimum of 29 SU credits of required courses is required."
    ]
    wrong_number_answer = (
        "CS 303 is a required course for the Computer Science and Engineering Undergraduate "
        "Program (BSCS). A minimum of 92 SU credits of required courses is required."
    )
    assert not claim_coverage_supported(wrong_number_answer, evidence)
    assert legacy_claim_coverage_supported(wrong_number_answer, evidence)  # the v1 gap


def test_one_fabricated_sentence_among_grounded_ones_fails_the_whole_answer():
    evidence = ["CS 306 Database Systems is a 3 SU core elective course."]
    answer = (
        "CS 306 Database Systems is a 3 SU core elective course. "
        "It also comes with a free trip to the moon for every enrolled student."
    )
    assert not claim_coverage_supported(answer, evidence)


# --- Reported examples (docs/generation_preregistration_202612.md, grounding decision rule) ------
# Regression tests, not tuning data: grounded comparisons/advice are admitted, and the same answer
# with one fabricated number, course code or prerequisite is refused.

_SYLLABUS_EVIDENCE = [
    "[Source: course_syllabus]\nOfficial syllabus. Course: CS 412 - Machine Learning. "
    "Content: supervised learning, linear regression, logistic regression, decision trees, "
    "support vector machines, neural networks, model evaluation and overfitting. "
    "Prerequisites: CS 201 and MATH 203.",
    "[Source: course_syllabus]\nOfficial syllabus. Course: CS 445 - Natural Language Processing. "
    "Content: language models, text classification, word embeddings, sequence labeling, "
    "syntactic parsing and machine translation.",
    "[Source: curriculum_requirement]\nFor BSCS (202401), the course CS 412 - Machine Learning "
    "(3 SU credits, 6 ECTS, FENS) belongs to the core electives pool.",
    "[Source: curriculum_requirement]\nFor BSCS (202401), the course CS 445 - Natural Language "
    "Processing (3 SU credits, 6 ECTS, FENS) belongs to the area electives pool.",
]

_COMPARISON = (
    "CS 412 (Machine Learning) covers supervised learning, regression, decision trees, support "
    "vector machines and neural networks. CS 445 (Natural Language Processing) covers language "
    "models, text classification, word embeddings and machine translation. Both are 3 SU courses; "
    "CS 412 is a core elective and CS 445 is an area elective."
)


def test_reported_comparison_is_admitted_when_its_claims_are_in_the_evidence():
    assert claim_coverage_supported(_COMPARISON, _SYLLABUS_EVIDENCE)


@pytest.mark.parametrize(
    "fabricated",
    [
        _COMPARISON.replace("Both are 3 SU", "Both are 4 SU"),  # number
        _COMPARISON.replace("CS 445 (Natural", "CS 447 (Natural"),  # course code
        _COMPARISON + " CS 445 has CS 412 as a prerequisite.",  # prerequisite
        _COMPARISON.replace("CS 412 is a core elective", "CS 412 is a required course"),  # category
    ],
)
def test_reported_comparison_is_refused_with_one_fabricated_fact(fabricated):
    assert not claim_coverage_supported(fabricated, _SYLLABUS_EVIDENCE)


_ADVICE_TR = (
    "NLP ile computer vision arasında seçim yaparken ilgi alanına bakmalısın. CS 445 dil "
    "modelleri, metin sınıflandırma ve kelime gömmeleri konularını işler. CS 412 ise "
    "denetimli öğrenme ve sinir ağlarını kapsar; iki alan için de iyi bir temeldir."
)


def test_reported_turkish_advice_over_english_evidence_is_admitted():
    assert claim_coverage_supported(_ADVICE_TR, _SYLLABUS_EVIDENCE)


@pytest.mark.parametrize(
    "fabricated",
    [
        _ADVICE_TR + " CS 445 6 SU kredilik bir derstir.",  # number
        _ADVICE_TR.replace("CS 445 dil", "CS 449 dil"),  # course code
        _ADVICE_TR + " CS 445 dersinin ön koşulu CS 412'dir.",  # prerequisite
    ],
)
def test_reported_turkish_advice_is_refused_with_one_fabricated_fact(fabricated):
    assert not claim_coverage_supported(fabricated, _SYLLABUS_EVIDENCE)


def test_an_abstaining_clause_does_not_exempt_the_rest_of_the_line():
    evidence = ["[Source: curriculum_requirement]\nCS 412 - Machine Learning (3 SU credits) "
                "belongs to the core electives pool."]
    answer = ("1. **CS 411 - Computer Security** | instructor information not available | "
              "Why: core fundamentals of secure system design.")
    assert not claim_coverage_supported(answer, evidence)


def test_a_wrong_course_code_in_a_heading_is_caught():
    evidence = ["[Source: course_syllabus]\nCourse: CS 300 - Data Structures. Learning Outcomes: "
                "describe common data structures."]
    assert claim_coverage_supported(
        "**CS 300 - Data Structures**\nGrading information is not included in the syllabus.",
        evidence,
    )
    assert not claim_coverage_supported(
        "**CS 302 - Data Structures**\nGrading information is not included in the syllabus.",
        evidence,
    )


def test_list_enumerators_are_not_evidence_numbers_but_labelled_values_are():
    evidence = [
        "Learning Outcomes: 1. describe structures 2. contrast them 3. apply them 4. design new ones",
        "Minor degree requirement profile. Total minimum SU credits: 18. Sections: required "
        "courses (6 SU, 2 courses in pool).",
    ]
    assert claim_coverage_supported("The minor requires a total of 18 SU credits.", evidence)
    assert not claim_coverage_supported("The minor requires a total of 4 SU credits.", evidence)


def test_server_computed_documents_ground_answers_but_chat_history_never_does():
    from modules.claim_coverage import SERVER_GROUNDING_DOCUMENT_TYPES

    assert {"degree_audit_result", "academic_stage_plan", "user_course_history"} <= (
        SERVER_GROUNDING_DOCUMENT_TYPES
    )
    assert "conversation_context" not in SERVER_GROUNDING_DOCUMENT_TYPES
    assert "request_intent" not in SERVER_GROUNDING_DOCUMENT_TYPES
    main_source = (Path(__file__).resolve().parents[1] / "main.py").read_text()
    assert "_SERVER_GROUNDING_DOCUMENT_TYPES" in main_source.split("claims_supported = claim_coverage_supported(")[1][:600]


@pytest.mark.parametrize(
    "answer",
    [
        "CS 445 - Natural Language Processing: BSCS programında 3 SU kredilik çekirdek seçmeli.",
        "EE 417 - Computer Vision: in BSCS it is a 3 SU core elective.",
    ],
)
def test_a_per_course_credit_is_not_read_as_a_category_minimum(answer):
    # Found on the 2026-12 grounding test split (post-hoc; see docs/generation_benchmark_202612.md).
    evidence = [
        "For BSCS (202401), the course CS 445 - Natural Language Processing (3 SU credits, 6 ECTS) "
        "belongs to the core electives pool. A minimum of 31 SU credits of core electives is required.",
        "For BSCS (202401), the course EE 417 - Computer Vision (3 SU credits, 6 ECTS) belongs to "
        "the core electives pool. A minimum of 31 SU credits of core electives is required.",
    ]
    assert claim_coverage_supported(answer, evidence)
    assert not claim_coverage_supported(answer.replace("3 SU", "4 SU"), evidence)


# --- hard checks: prerequisite direction and instructor names (grounding v2) ----------------------


def test_a_reversed_prerequisite_direction_is_caught():
    from modules.claim_coverage import assess_grounding

    evidence = ["CS 306 - Database Systems. Prerequisite(s): CS 300"]
    assert assess_grounding("CS 306 has the prerequisite CS 300.", evidence).supported
    reversed_claim = assess_grounding("CS 300 has the prerequisite CS 306.", evidence)
    assert not reversed_claim.supported
    assert "unsupported_relation" in reversed_claim.reasons


def test_an_instructor_name_absent_from_the_evidence_is_caught():
    from modules.claim_coverage import assess_grounding

    evidence = ["CS 412 Machine Learning, Spring 2025-2026, instructor: Ayşe Yılmaz."]
    assert assess_grounding("CS 412 is taught by Ayşe Yılmaz.", evidence).supported
    invented = assess_grounding("CS 412 is taught by Mehmet Demir.", evidence)
    assert not invented.supported
    assert "unknown_name" in invented.reasons
