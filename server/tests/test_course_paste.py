from __future__ import annotations

"""Courses pasted into the chat: typed lists, SUIS copies and transcript text (no model call)."""

import pytest

from modules.course_paste import parse_pasted_courses


def _rows(result):
    return [(c.course_code, c.grade, c.su_credits) for c in result.courses]


def test_multiline_list_with_titles_grades_and_credits():
    text = (
        "CS 201 Introduction to Computing A 3\n"
        "MATH 101 Calculus I B+ 3.00\n"
        "NS 101 - A-\n"
        "SPS 101 B\n"
    )
    result = parse_pasted_courses(text)
    assert result is not None and result.source == "list"
    assert _rows(result) == [
        ("CS 201", "A", 3.0),
        ("MATH 101", "B+", 3.0),   # "I" of "Calculus I" is a title numeral, not the grade
        ("NS 101", "A-", 4.0),     # credit from the official catalog
        ("SPS 101", "B", 3.0),
    ]
    assert result.with_grades == 4
    assert all(c.counts_in_gpa for c in result.courses)
    assert result.courses[0].title == "Programming Fundamentals"  # official name, not the pasted one
    assert result.warnings == []


def test_single_line_list_with_framing_words():
    result = parse_pasted_courses("Aldığım dersler: CS 201 (A), MATH 101 (B+), NS 101 (A-)")
    assert result is not None
    assert _rows(result) == [("CS 201", "A", 3.0), ("MATH 101", "B+", 3.0), ("NS 101", "A-", 4.0)]


def test_list_without_grades_keeps_courses_out_of_gpa():
    result = parse_pasted_courses("MATH 101 Calculus I\nMATH 102 Calculus II")
    assert result is not None
    assert _rows(result) == [("MATH 101", "", 3.0), ("MATH 102", "", 3.0)]
    assert result.with_grades == 0
    assert not any(c.counts_in_gpa for c in result.courses)


def test_lone_i_is_an_incomplete_grade_and_withdrawal_is_dropped():
    result = parse_pasted_courses("MATH 101 I\nCS 201 W\nNS 101 A")
    assert result is not None
    assert _rows(result) == [("MATH 101", "I", 3.0), ("NS 101", "A", 4.0)]
    assert result.courses[0].counts_in_gpa is False
    assert any("CS 201" in w for w in result.warnings)


def test_full_title_followed_by_i_is_a_grade():
    result = parse_pasted_courses("MATH 101 Calculus I I\nNS 101 Science of Nature I A")
    assert _rows(result) == [("MATH 101", "I", 3.0), ("NS 101", "A", 4.0)]


def test_suis_web_copy_with_tabs_and_level_column():
    text = (
        "CS 201\tProgramming Fundamentals\tUG\tA\t3.00\t6.00\n"
        "MATH 101\tCalculus I\tUG\tI\t3.00\t6.00\n"
        "Term GPA 4.00\n"
    )
    result = parse_pasted_courses(text)
    assert _rows(result) == [("CS 201", "A", 3.0), ("MATH 101", "I", 3.0)]


def test_term_headers_dedupe_to_the_latest_attempt():
    text = "Fall 2023-2024\nMATH 101 F 3\nSpring 2023-2024\nMATH 101 B 3\nMATH 102 C+"
    result = parse_pasted_courses(text)
    assert [(c.course_code, c.grade, c.term) for c in result.courses] == [
        ("MATH 101", "B", "Spring 2023-2024"),
        ("MATH 102", "C+", "Spring 2023-2024"),
    ]


def test_transcript_text_uses_the_transcript_parser():
    text = (
        "Fall 2023-2024 Status : Active / Level : Undergraduate\n"
        "Program : Computer Science and Engineering (FENS)\n"
        "COURSE CODE COURSE TITLE LEVEL GRADE CREDIT ECTS STATUS\n"
        "CS 201 Introduction to ComputingUG A- 3.00 6.00\n"
        "MATH 101 Calculus I UG B 3.00 6.00\n"
        "Standing: Satisfactory\n"
    )
    result = parse_pasted_courses(text)
    assert result.source == "transcript_text"
    assert [(c.course_code, c.grade, c.term) for c in result.courses] == [
        ("CS 201", "A-", "Fall 2023-2024"),
        ("MATH 101", "B", "Fall 2023-2024"),
    ]
    assert result.with_grades == 2


def test_lowercase_compact_codes_and_trailing_verb():
    assert _rows(parse_pasted_courses("cs201 a, math101 b+")) == [("CS 201", "A", 3.0), ("MATH 101", "B+", 3.0)]
    assert _rows(parse_pasted_courses("CS 201 A, CS 204 B aldım")) == [("CS 201", "A", 3.0), ("CS 204", "B", 3.0)]


def test_credit_warnings_for_mismatch_and_unknown_course():
    result = parse_pasted_courses("CS 201 B 4\nCS 999 A\nMATH 101 A")
    rows = dict((code, su) for code, _grade, su in _rows(result))
    assert rows == {"CS 201": 4.0, "CS 999": 0.0, "MATH 101": 3.0}  # pasted credit wins
    assert result.unresolved_codes == ["CS 999"]
    joined = " ".join(result.warnings)
    assert "CS 201" in joined and "CS 999" in joined


@pytest.mark.parametrize("text", [
    "",
    "CS 201'i aldım",                                  # single-course command
    "CS 201 ve CS 204 hangisi zor",                    # question without a question mark
    "CS 201 ve CS 204 hangisi zor?",
    "CS 201 mi CS 204 mü daha kolay",
    "CS 201 ve CS 204'ü aldım",                        # single-line course command, no grades
    "CS 201, CS 204 sil",                              # removal command
    "CS 201 ve CS 204 dersinden kaldım",               # failed-status command
    "CS 201 dersini aldım ama CS 204 dersini almak istiyorum, sence hangisini almalıyım",
    "Fall 2023 dönemi için CS 201 hocası kim",         # one real code; "FALL 2023" is not a course
    "Which is harder, CS 201 or CS 204",
    "CS 201 and CS 204 are both required for the program I am planning to join next year",
])
def test_not_a_pasted_list(text):
    assert parse_pasted_courses(text) is None
