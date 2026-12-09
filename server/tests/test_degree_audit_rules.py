"""Regression tests for official alternative-course rules and the Faculty Courses requirement.

Every expectation below is read from the official Sabanci degree-detail pages (verified
2026-12-08, recorded in data/degree_requirements/verification_202612.json), e.g. CS 202401:
"Students are required to complete either MATH 212 or MATH 201. If more courses are completed
than needed, the additional courses will not be included in core, area and free elective
course pools." and "a total of at least 5 courses ... At least 2 of these courses must be MATH
coded ... at least 3 of these courses must be from the pool of FENS Faculty Courses."
"""

from __future__ import annotations

import pytest

from modules import course_finder as cf
from modules import degree_audit as da

FIRST_YEAR = ["MATH 101", "MATH 102", "NS 101", "NS 102", "IF 100", "SPS 101", "SPS 102",
              "TLL 101", "TLL 102", "HIST 191", "HIST 192", "AL 102", "CIP 101N"]


def _cat(audit: dict, name: str) -> dict:
    return next(c for c in audit["categories"] if c["category"] == name)


@pytest.mark.parametrize("term", ["202201", "202301", "202401"])
def test_unmet_math_choice_is_one_missing_requirement_not_two(term):
    audit = da.audit("CS", term, [])
    missing = audit["missing_required_courses"]
    assert "MATH 201 / MATH 212" in missing
    assert "MATH 201" not in missing and "MATH 212" not in missing
    assert "CS 303 / EE 321" in missing
    # The official summary table: Required Courses, min. 11 courses.
    assert audit["missing_required_count"] == len(missing) == 11
    groups = {g["rule_id"]: g for g in audit["missing_required_groups"]}
    assert groups["math201_math212_choice"]["options"] == [["MATH 201"], ["MATH 212"]]
    assert "MATH 201" not in audit["missing_required_course_codes"]


def test_both_math_alternatives_count_once_and_extra_counts_nowhere():
    audit = da.audit("CS", "202401", FIRST_YEAR + ["MATH 212", "MATH 201"])
    required = _cat(audit, "required_courses")
    assert required["completed_courses"] == ["MATH 212"]
    assert required["completed_su_credits"] == 4
    assert audit["not_counted_courses"] == ["MATH 201"]
    for name in ("core_electives", "area_electives", "free_electives"):
        assert "MATH 201" not in _cat(audit, name)["completed_courses"]
    # MATH 201's 3 SU are not part of the counted total either.
    without = da.audit("CS", "202401", FIRST_YEAR + ["MATH 212"])
    assert audit["completed_su_credits"] == without["completed_su_credits"]
    assert "MATH 201 / MATH 212" not in audit["missing_required_courses"]


def test_course_history_order_decides_which_alternative_counts():
    audit = da.audit("CS", "202401", ["MATH 201", "MATH 212"])
    assert _cat(audit, "required_courses")["completed_courses"] == ["MATH 201"]
    assert audit["not_counted_courses"] == ["MATH 212"]


def test_ee_pair_option_keeps_partial_progress_and_names_the_rest():
    audit = da.audit("EE", "202401", ["MATH 201"])
    group = next(g for g in audit["missing_required_groups"] if g["rule_id"] == "math212_or_math201_math202")
    assert group["label"] == "MATH 212 / MATH 201 + MATH 202"
    assert group["still_needed"] == ["MATH 202"]
    assert "MATH 201" in _cat(audit, "required_courses")["completed_courses"]
    done = da.audit("EE", "202401", ["MATH 201", "MATH 202"])
    assert not any(g["rule_id"] == "math212_or_math201_math202" for g in done["missing_required_groups"])


def test_2025_admits_math201_counts_toward_nothing():
    # "for students admitted in 2025-2026 and later, MATH 201 and MATH 202 are not included in
    # any course pool. MATH 212 is required."
    audit = da.audit("CS", "202501", ["MATH 201"])
    assert audit["not_counted_courses"] == ["MATH 201"]
    assert audit["completed_su_credits"] == 0
    assert "MATH 212" in audit["missing_required_courses"]


def test_dsa_202401_cs210_no_longer_replaces_dsa210():
    audit = da.audit("DSA", "202401", ["CS 210"])
    assert "DSA 210" in audit["missing_required_courses"]
    assert "CS 210" not in _cat(audit, "required_courses")["completed_courses"]


def test_course_finder_uses_the_audit_count():
    result = cf.find_category_courses("CS", "202401", "required_courses", FIRST_YEAR + ["CS 201"])
    assert result.missing_required_count == len(result.missing_required)
    assert result.missing_required.count("MATH 201 / MATH 212") == 1


# ---- Faculty Courses ------------------------------------------------------------------------

def test_fens_faculty_rule_counts_math_and_fens_minimums():
    four = da.audit("CS", "202401", ["MATH 201", "MATH 203", "CS 201", "CS 204"])["faculty_courses"]
    assert four["required_courses"] == 5
    assert four["completed_count"] == 4 and four["remaining_courses"] == 1
    assert four["status"] == "incomplete"
    five = da.audit("CS", "202401", ["MATH 201", "MATH 203", "CS 201", "CS 204", "ECON 201"])["faculty_courses"]
    assert five["status"] == "complete"
    by = {c["constraint"]: c for c in five["constraints"]}
    assert by["min_math_courses"]["completed"] == 2 and by["min_math_courses"]["met"]
    assert by["min_fens_courses"]["completed"] == 4


def test_fens_faculty_rule_fails_without_two_math_courses():
    faculty = da.audit("CS", "202401", ["CS 201", "CS 204", "ENS 202", "ECON 201", "ECON 202", "MATH 203"])["faculty_courses"]
    by = {c["constraint"]: c for c in faculty["constraints"]}
    assert by["min_courses"]["met"] and not by["min_math_courses"]["met"]
    assert faculty["status"] == "incomplete"


def test_fass_area_distribution_uses_official_areas():
    # ECON/PSY/PSIR: at least 5, at least 3 FASS, distributed over at least 3 of 8 areas.
    same_area = da.audit("ECON", "202401", ["ECON 201", "ECON 202", "ECON 204", "MATH 203", "ACC 201"])
    by = {c["constraint"]: c for c in same_area["faculty_courses"]["constraints"]}
    assert by["min_distinct_areas"]["completed"] == 3   # Economics, FENS, SBS
    assert by["min_fass_courses"]["completed"] == 3
    narrow = da.audit("ECON", "202401", ["ECON 201", "ECON 202", "ECON 204", "PSY 201", "PSY 310"])
    by = {c["constraint"]: c for c in narrow["faculty_courses"]["constraints"]}
    assert by["min_distinct_areas"]["completed"] == 2
    assert narrow["faculty_courses"]["status"] == "incomplete"


def test_man_requires_two_sbs_faculty_courses():
    faculty = da.audit("MAN", "202401", ["ECON 201", "ECON 202", "MATH 203", "CS 201", "ACC 201"])["faculty_courses"]
    by = {c["constraint"]: c for c in faculty["constraints"]}
    assert by["min_sbs_courses"]["required"] == 2 and not by["min_sbs_courses"]["met"]


def test_dsa_requires_one_course_from_each_faculty():
    faculty = da.audit("DSA", "202401", ["MATH 203", "CS 201", "ECON 201", "ECON 202", "PSY 201"])["faculty_courses"]
    by = {c["constraint"]: c for c in faculty["constraints"]}
    assert by["min_sbs_courses"]["required"] == 1 and not by["min_sbs_courses"]["met"]
    assert faculty["status"] == "incomplete"


@pytest.mark.parametrize("program", ["BIO", "CS", "DSA", "ECON", "EE", "IE", "MAN", "MAT", "ME", "PSIR", "PSY"])
@pytest.mark.parametrize("term", ["202201", "202301", "202401", "202501"])
def test_every_curriculum_has_a_structured_faculty_rule(program, term):
    model = da.load_requirements(program, term)
    assert model is not None
    rule = model["faculty_rule"]
    assert rule.get("min_courses") == 5
    assert rule.get("source_url", "").startswith("https://www.sabanciuniv.edu/")
    if rule.get("min_distinct_areas"):
        fass = set(model["pools"]["faculty_courses_fass"])
        assert fass and fass <= set(model["faculty_area"])
