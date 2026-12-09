from __future__ import annotations

"""Deterministic category course finder over the committed CS 202301 requirement data."""

import pytest

from modules import course_finder as cf
from modules import course_planner as cp
from modules import degree_audit

PROGRAM, TERM = "CS", "202301"
FIRST_YEAR = [
    "IF 100", "MATH 101", "NS 101", "SPS 101", "TLL 101", "HIST 191", "CIP 101N",
    "MATH 102", "NS 102", "AL 102", "SPS 102", "TLL 102", "HIST 192",
]


def _codes(courses) -> list[str]:
    return [c.code for c in courses]


# ---- question understanding -------------------------------------------------------------------

@pytest.mark.parametrize("question, category", [
    ("alabilceğim basic science dersleri nelerdir", "basic_science"),
    ("alabileceğim basic science dersleri nelerdir", "basic_science"),
    ("temel bilim dersleri", "basic_science"),
    ("hangi alan seçmelilerini alabilirim", "area_electives"),
    ("hangi alan secmelilerini alabilirim", "area_electives"),
    ("which area electives can I take", "area_electives"),
    ("core elective önerir misin", "core_electives"),
    ("çekirdek seçmeli olarak ne alabilirim", "core_electives"),
    ("which free electives can I take", "free_electives"),
    ("serbest seçmeli dersleri neler", "free_electives"),
    ("mühendislik ECTS'si veren dersler", "engineering"),
    ("which courses give engineering ECTS", "engineering"),
    ("zorunlu derslerden hangilerini alabilirim", "required_courses"),
    ("which required courses can I take", "required_courses"),
    ("üniversite zorunlu dersleri neler", "university_courses"),
    ("university courses I can take", "university_courses"),
    ("fakülte derslerinden hangilerini alabilirim", "faculty_courses"),
])
def test_detect_category_is_bilingual_and_suffix_tolerant(question, category):
    assert cf.detect_category(question) == category


@pytest.mark.parametrize("question", [
    "CS 201 dersini aldım",
    "Computer Science and Engineering programı nasıl",
    "which electives can I take",  # no category named
])
def test_detect_category_none_without_a_named_category(question):
    assert cf.detect_category(question) is None


@pytest.mark.parametrize("question", [
    "alabilceğim basic science dersleri nelerdir",
    "hangi alan seçmelilerini alabilirim",
    "core elective önerir misin",
    "which free electives can I take",
    "mühendislik ECTS'si veren dersler",
    "temel bilim dersleri",
    "list my area elective options",
])
def test_listing_questions(question):
    assert cf.is_category_listing_question(question) is True


@pytest.mark.parametrize("question", [
    "kaç temel bilim kredim kaldı",
    "temel bilim ECTS'im ne kadar kaldı",
    "how many free elective credits do I have left",
    "alan seçmeli kredim yeterli mi",
    "CS 201 hangi dönem açılıyor",  # listing cue but no category
])
def test_quantity_and_unrelated_questions_are_not_listings(question):
    assert cf.is_category_listing_question(question) is False


# ---- finder -----------------------------------------------------------------------------------

def test_missing_requirement_file_is_unavailable():
    result = cf.find_category_courses("CS", "199901", "basic_science", [])
    assert result.status == "unavailable"
    assert result.courses == []
    body, summary, structured = cf.render_category_courses(result, language="tr", interest_label=None)
    assert structured is None
    assert "ulaşamadığım" in body


def test_unknown_category_is_reported():
    assert cf.find_category_courses(PROGRAM, TERM, "sports", []).status == "unknown_category"


def test_freshman_basic_science_lists_only_prerequisite_free_science_courses():
    result = cf.find_category_courses(PROGRAM, TERM, "basic_science", [])
    codes = _codes(result.courses)
    assert result.status == "ok"
    assert {"MATH 101", "NS 101"} <= set(codes)
    for course in result.courses:
        norm = cp.normalize_code(course.code)
        assert cp._prerequisite_data_known(norm) and cp._prereqs_met(norm, set())
        assert (course.category_ects or 0) > 0
    # Prerequisite-dependent courses are blocked, never listed.
    blocked = dict(result.blocked)
    assert "MATH 102" in blocked and "MATH 102" not in codes
    assert blocked["MATH 102"] == ["MATH 101"]
    # Official SUIS catalog rule (PHYS 113: NS 101 and MATH 101) blocks it for a new student.
    assert blocked["PHYS 113"] == ["NS 101", "MATH 101"]
    # Options without verified prerequisite data are kept apart, never listed as eligible.
    assert not set(_codes(result.unverified)) & set(codes)
    assert result.remaining == {"unit": "ects", "required": 60, "completed": 0, "remaining": 60}


def test_completed_courses_never_appear_and_unlock_their_successors():
    result = cf.find_category_courses(PROGRAM, TERM, "basic_science", ["MATH 101", "NS 101"])
    codes = _codes(result.courses) + _codes(result.unverified)
    assert "MATH 101" not in codes and "NS 101" not in codes
    assert {"MATH 101", "NS 101"} <= set(result.completed_in_category)
    assert {"MATH 102", "NS 102"} <= set(_codes(result.courses))
    audit = degree_audit.audit(PROGRAM, TERM, ["MATH 101", "NS 101"])
    bs = next(r for r in audit["ects_requirements"] if r["category"] == "basic_science")
    assert result.remaining["remaining"] == bs["remaining_ects"] == 48


def test_unmet_prerequisite_course_never_appears():
    result = cf.find_category_courses(PROGRAM, TERM, "required_courses", FIRST_YEAR)
    codes = _codes(result.courses) + _codes(result.unverified)
    assert "CS 201" in codes            # IF 100 done
    assert "CS 204" not in codes        # CS 201 not done
    assert dict(result.blocked).get("CS 204") == ["CS 201"]


def test_offered_courses_rank_first_then_level():
    result = cf.find_category_courses(PROGRAM, TERM, "basic_science", FIRST_YEAR + ["CS 201", "CS 204"],
                                      limit=50)
    offered_flags = [c.offered for c in result.courses]
    assert offered_flags == sorted(offered_flags, reverse=True)
    offered = [c for c in result.courses if c.offered]
    assert [c.level for c in offered] == sorted(c.level for c in offered)


def test_limit_caps_the_list_and_reports_the_rest():
    result = cf.find_category_courses(PROGRAM, TERM, "university_courses", [], limit=3)
    assert len(result.courses) == 3
    assert result.eligible_total > 3
    body, _, _ = cf.render_category_courses(result, language="tr", interest_label=None)
    assert f"{result.eligible_total - 3} uygun ders daha" in body


def test_choice_alternatives_are_marked_and_deduplicated_once_one_is_done():
    taken = FIRST_YEAR + ["CS 201", "CS 204"]
    result = cf.find_category_courses(PROGRAM, TERM, "required_courses", taken)
    by_code = {c.code: c for c in result.courses}
    assert by_code["MATH 201"].alternatives == ("MATH 212",)
    # MATH 201 / MATH 212 is one requirement: the remaining-course count counts it once.
    assert result.missing_required_count == len(result.missing_required)
    assert "MATH 201 / MATH 212" in result.missing_required
    assert "MATH 201" not in result.missing_required and "MATH 212" not in result.missing_required
    done = cf.find_category_courses(PROGRAM, TERM, "required_courses", taken + ["MATH 212"])
    assert "MATH 201" not in _codes(done.courses)


def test_interest_codes_narrow_the_list():
    taken = FIRST_YEAR + ["CS 201", "CS 204"]
    result = cf.find_category_courses(PROGRAM, TERM, "core_electives", taken,
                                      interest_codes=["CS 306", "CS 310"])
    assert result.narrowed_to_interest
    assert set(_codes(result.courses)) == {"CS 306", "CS 310"}
    body, _, _ = cf.render_category_courses(result, language="tr", interest_label="web")
    assert "web ilgine göre daralttım" in body
    assert "Hangi alanla ilgilendiğini" not in body


def test_interest_without_eligible_match_keeps_full_list():
    result = cf.find_category_courses(PROGRAM, TERM, "free_electives", [], interest_codes=["CS 412"])
    assert result.interest_unmatched and not result.narrowed_to_interest
    assert result.courses


def test_category_sources():
    assert cf.category_sources("cs", "202301") == [
        "Deterministic category course finder",
        "degree_requirements/CS/202301.jsonl",
        "course_catalog/current.jsonl",
    ]


# ---- rendering ------------------------------------------------------------------------------

def test_render_turkish_elective_list_ends_with_one_invitation():
    result = cf.find_category_courses(PROGRAM, TERM, "area_electives", FIRST_YEAR)
    body, summary, structured = cf.render_category_courses(result, language="tr", interest_label=None)
    lines = body.splitlines()
    assert lines[0].startswith("Alan seçmeli için 9 SU kredi daha gerekiyor")
    assert lines[-1].startswith("Hangi alanla ilgilendiğini söylersen")
    assert body.count("Hangi alanla ilgilendiğini") == 1
    assert "ECON 201" in body and "bu dönem açılıyor" in body
    assert summary.startswith("Alan seçmeli için 9 SU kredi kaldı")
    assert structured["kind"] == "category_courses"
    table = structured["tables"][0]
    assert set(table) >= {"id", "title", "columns", "rows", "exportable"}
    assert table["exportable"] is False
    assert [c["key"] for c in table["columns"]] == ["code", "title", "su", "ects", "offered"]
    assert {row["code"] for row in table["rows"]} == set(_codes(result.courses))


def test_render_english_basic_science_has_category_ects_column():
    result = cf.find_category_courses(PROGRAM, TERM, "basic_science", [])
    body, summary, structured = cf.render_category_courses(result, language="en", interest_label=None)
    assert body.startswith("You need 60 more ECTS of Basic Science")
    assert "Hangi" not in body and "Tell me which area" not in body  # not an elective category
    assert "category_ects" in [c["key"] for c in structured["tables"][0]["columns"]]
    assert "MATH 101" in summary


def test_render_empty_result_explains_blocking_prerequisites():
    # MATH 201 and MATH 204 have no prerequisite in the official SUIS catalog; with them done,
    # every remaining required course is blocked by a prerequisite.
    result = cf.find_category_courses(PROGRAM, TERM, "required_courses", ["MATH 201", "MATH 204"])
    assert result.courses == []
    body, summary, structured = cf.render_category_courses(result, language="tr", interest_label=None)
    assert structured is None
    assert "önkoşullarını karşıladığın bir ders bulamadım" in body
    assert "CS 201 (önce IF 100)" in body
    assert "bulamadım" in summary


def test_render_completed_category_mentions_overflow():
    model = degree_audit.load_requirements(PROGRAM, TERM)
    core = model["pools"]["core_electives"]
    result = cf.find_category_courses(PROGRAM, TERM, "core_electives", FIRST_YEAR + core)
    assert result.remaining["remaining"] == 0
    body, _, _ = cf.render_category_courses(result, language="tr", interest_label=None)
    assert body.startswith("Çekirdek seçmeli gereksinimini tamamlamışsın.")
    assert "alan seçmeli olarak sayılır" in body
