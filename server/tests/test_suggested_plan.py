"""Suggested-plan lookups come from the committed official plan rows, never from a model."""

from modules import suggested_plan


def test_parse_year_semester_track_and_course():
    assert suggested_plan.parse("Önerilen ders planında üçüncü yılda hangi dersler var?") == (
        suggested_plan.PlanQuery(year=3)
    )
    assert suggested_plan.parse("önerilen planda 3. yılda hangi dersler").year == 3
    assert suggested_plan.parse("Suggested course plan for semester 5?").semester == 5
    assert suggested_plan.parse("fast track 2 önerilen planda 1. yıl").track == "fast_track_2"
    assert suggested_plan.parse("CS 300 önerilen planda hangi yılda?").courses == ("CS 300",)
    # A calendar year is not a study year.
    assert suggested_plan.parse("2023 yılı önerilen ders planı").year is None


def test_parse_needs_an_explicit_plan_cue():
    assert suggested_plan.parse("CS 300 alırsam kredim ne olur?") is None
    assert suggested_plan.parse("Gelecek dönem hangi dersleri almalıyım?") is None
    assert suggested_plan.parse("ders planımda 5. dönem") is None


def test_program_in_question_is_not_a_course_code():
    assert suggested_plan.program_in("EE önerilen ders planında 2. yıl") == "EE"
    assert suggested_plan.program_in("CS 300 önerilen planda hangi yılda") is None


def test_lookup_third_year_rows_match_the_plan_file():
    result = suggested_plan.lookup("CS", suggested_plan.PlanQuery(year=3))
    assert result.status == "ok"
    assert {row["study_year"] for row in result.courses} == {3}
    codes = {row["course_code"] for row in result.courses if row["course_code"]}
    assert {"CS 300", "CS 301"} <= codes
    body = suggested_plan.render(result, "tr")
    assert "bağlayıcı değildir" in body
    assert "](https://" in body and "sabanciuniv.edu" in body
    # Every credit in the table comes from the rows.
    total = sum(row["su_credits"] or 0 for row in result.courses)
    assert f"Toplam: {int(total)} SU kredi" in body


def test_unknown_program_and_missing_course_abstain_plainly():
    assert suggested_plan.lookup("XX", suggested_plan.PlanQuery()).status == "no_plan"
    missing = suggested_plan.lookup("CS", suggested_plan.PlanQuery(courses=("MATH 999",)))
    assert missing.status == "no_rows"
    assert "MATH 999" in suggested_plan.render(missing, "tr")
    assert "|" not in suggested_plan.render(missing, "tr")
