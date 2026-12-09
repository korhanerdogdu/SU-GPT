"""Typed what-if tools: parsing, purity, verification and the model's constrained tool choice."""
import json

import pytest

from modules import academic_tools as at

DONE = ["CS 201", "MATH 101", "IF 100", "NS 101", "CS 204", "MATH 102", "NS 102"]


@pytest.mark.parametrize(
    "question, tool, codes, category",
    [
        ("CS 300 alırsam kredim ne olur?", "whatif_add_courses", ("CS 300",), None),
        ("MATH 306 Basic Science doldurur mu?", "category_fit", ("MATH 306",), "basic_science"),
        ("MATH 306 temel bilimi doldurur mu?", "category_fit", ("MATH 306",), "basic_science"),
        ("ENS 208 mi yoksa MATH 306 mı mezuniyetime daha çok katkı sağlar?", "compare_courses", ("ENS 208", "MATH 306"), None),
        ("If I take CS 412 and CS 404 how does it affect my remaining credits?", "whatif_add_courses", ("CS 412", "CS 404"), None),
        ("Does CS 412 count as an area elective?", "category_fit", ("CS 412",), "area_electives"),
        ("NS 102 hangi kategoriye sayılır?", "category_fit", ("NS 102",), None),
    ],
)
def test_parser_maps_questions_to_allowlisted_tools(question, tool, codes, category):
    call = at.parse_tool_call(question)
    assert call is not None and call.name in at.TOOLS
    assert (call.name, call.course_codes, call.category) == (tool, codes, category)


@pytest.mark.parametrize("question", ["CS 201 önkoşulu nedir?", "Mezuniyetime ne kaldı?", "CS 412 kimin dersi?"])
def test_parser_leaves_other_questions_alone(question):
    assert at.parse_tool_call(question) is None


def test_whatif_never_modifies_the_record_and_reports_before_after():
    completed = list(DONE)
    result = at.run_tool(at.parse_tool_call("CS 300 alırsam kredim ne olur?"), "CS", "202301", completed)
    assert completed == DONE
    assert result.status == "ok"
    assert result.after["total_completed"] == result.before["total_completed"] + 3
    assert result.per_course[0]["counted_in"] == "required_courses"
    body, _, structured, _ = at.render(result, "tr")
    assert "→" in body and "Ders geçmişin değiştirilmedi" in body
    table = structured["tables"][0]
    # The stable StructuredTable contract the web and mobile renderers read: keyed columns + dict rows.
    assert table["columns"][0]["label"] == "Koşul"
    assert table["id"] and table["exportable"] is True
    assert all(isinstance(row, dict) and set(row) <= {c["key"] for c in table["columns"]} for row in table["rows"])
    assert at.verify_render(body, result) == []


def test_category_fit_answers_yes_no_with_the_remaining_gap():
    result = at.run_tool(at.parse_tool_call("MATH 306 Basic Science doldurur mu?"), "CS", "202301", DONE)
    body, *_ = at.render(result, "tr")
    first = body.splitlines()[0]
    assert first.startswith("Evet") and "ECTS" in first
    assert at.verify_render(body, result) == []


def test_compare_explains_a_tie_by_category_and_prerequisites():
    result = at.run_tool(
        at.parse_tool_call("ENS 208 mi yoksa MATH 306 mı mezuniyetime daha çok katkı sağlar?"), "CS", "202301", DONE
    )
    body, *_ = at.render(result, "tr")
    assert "ENS 208" in body and "MATH 306" in body and "önkoşul" in body
    assert at.verify_render(body, result) == []


def test_verifier_flags_numbers_and_codes_the_tool_did_not_produce():
    result = at.run_tool(at.parse_tool_call("CS 300 alırsam kredim ne olur?"), "CS", "202301", DONE)
    body, *_ = at.render(result, "tr")
    assert at.verify_render(body.replace("99 SU", "89 SU"), result) == ["number:89"]
    assert "code:CS 999" in at.verify_render(body + " CS 999 da sayılır.", result)


def test_unknown_and_completed_courses_get_plain_answers():
    unknown = at.run_tool(at.ToolCall("whatif_add_courses", ("XYZ 999",)), "CS", "202301", DONE)
    assert unknown.status == "unknown_course"
    assert "XYZ 999" in at.render(unknown, "tr")[0]
    taken = at.run_tool(at.parse_tool_call("NS 102 hangi kategoriye sayılır?"), "CS", "202301", DONE)
    assert taken.status == "already_completed"
    assert "zaten ders geçmişinde" in at.render(taken, "tr")[0]


def test_model_tool_choice_is_constrained_to_the_allowlist_and_the_question():
    question = "CS 300 ile ilgili: alırsam durumum nasıl etkilenir?"
    ok = at.choose_tool_with_model(
        question, lambda _p: json.dumps({"tool": "whatif_add_courses", "courses": ["CS 300"], "category": None})
    )
    assert ok is not None and ok.chosen_by == "model" and ok.course_codes == ("CS 300",)
    # A tool outside the allowlist, or a course the student never wrote, is rejected.
    assert at.choose_tool_with_model(question, lambda _p: '{"tool": "run_python", "courses": ["CS 300"]}') is None
    assert at.choose_tool_with_model(question, lambda _p: '{"tool": "whatif_add_courses", "courses": ["CS 999"]}') is None
    assert at.choose_tool_with_model(question, lambda _p: "not json") is None
    with pytest.raises(ValueError):
        at.run_tool(at.ToolCall("run_python", ("CS 300",)), "CS", "202301", DONE)


def test_topic_comparisons_go_to_retrieval_not_the_graduation_tool():
    from modules import academic_tools

    for question in (
        "CS 300 ile CS 301 arasındaki fark ne?",
        "Compare the syllabi of CS 412 and CS 445: which topics overlap?",
        "CS 412 ve CS 445 derslerinin konularını karşılaştır.",
    ):
        assert academic_tools.parse_tool_call(question) is None
        assert not academic_tools.looks_like_whatif(question)
    assert academic_tools.parse_tool_call("ENS 208 mi MATH 306 mı?").name == "compare_courses"
    assert academic_tools.parse_tool_call(
        "Which helps more for graduation, CS 300 or CS 301?"
    ).name == "compare_courses"


def test_single_course_mandatory_or_elective_is_not_a_whatif():
    from modules import academic_tools

    question = "For my admit term, is CS 306 mandatory or elective?"
    assert academic_tools.parse_tool_call(question) is None
    assert not academic_tools.looks_like_whatif(question)


def test_whatif_view_numbers_come_from_the_tool_output():
    """The chat's before/after table is built from numbers, never re-derived from text."""
    result = at.run_tool(at.parse_tool_call("CS 300 alırsam kredim ne olur?"), "CS", "202301", list(DONE))
    _, _, structured, _ = at.render(result, "tr")
    view = structured["view"]
    assert view["type"] == "whatif"
    total = view["rows"][0]
    assert total["total"] is True
    assert (total["before"], total["after"], total["required"], total["remaining_after"]) == (
        result.before["total_completed"], result.after["total_completed"],
        result.before["total_required"], result.after["total_remaining"],
    )
    by_key = {row["key"]: row for row in view["rows"]}
    req = by_key["required_courses"]
    assert req["before"] == result.before["categories"]["required_courses"]["completed"]
    assert req["after"] == result.after["categories"]["required_courses"]["completed"]
    assert req["delta"] == req["after"] - req["before"] == 3
    # Every number in the one-sentence result is a number the tool computed.
    numbers, codes = at.tool_facts(result)
    import re
    assert set(re.findall(r"\d+", view["headline"].replace("CS 300", ""))) <= numbers
    assert view["courses"][0]["su_credits"] == 3
    assert view["counted_su"] == {"Bölüm zorunlu dersleri": 3}
    assert view["assumption"].startswith("Varsayım")


def test_compare_view_has_one_column_per_course():
    result = at.run_tool(at.parse_tool_call("ENS 208 mi yoksa MATH 306 mı mezuniyetime daha çok katkı sağlar?"),
                         "CS", "202301", list(DONE))
    _, _, structured, _ = at.render(result, "tr")
    view = structured["view"]
    assert view["type"] == "compare"
    assert [c["code"] for c in view["courses"]] == ["ENS 208", "MATH 306"]
    for course in view["courses"]:
        gain = at.contribution(result.before, next(i for i in result.per_course if i["code"] == course["code"])["after"])
        assert course["gap_closed_su"] == gain["su"]


def test_unknown_credit_values_stay_unknown():
    assert at._num(None) is None and at._num("x") is None
    assert at._num(3.0) == 3 and at._num(2.5) == 2.5 and at._num(0) == 0


def test_curriculum_context_names_the_term_and_links_the_official_page():
    context = at.curriculum_context("CS", "202301", "tr")
    assert context["label"] == "CS · 2023-2024 Güz müfredatı"
    assert context["url"] is None or context["url"].startswith("https://www.sabanciuniv.edu/")
