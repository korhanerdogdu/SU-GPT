"""Grading/textbook absence is stated from the official syllabus records, never invented."""

from modules import syllabus_facts


def test_parse_needs_one_course_and_an_aspect_and_no_timing():
    q = syllabus_facts.parse("CS 412 dersinde değerlendirme nasıl yapılıyor?")
    assert (q.course, q.aspect) == ("CS 412", "assessment")
    assert syllabus_facts.parse("Which textbook does the CS 412 syllabus recommend?").aspect == "textbook"
    assert syllabus_facts.parse("CS 412 final sınavı ne zaman?") is None
    assert syllabus_facts.parse("CS 412 ve CS 445 değerlendirme") is None
    assert syllabus_facts.parse("CS 412 hangi konuları kapsıyor?") is None


def test_absence_is_reported_only_when_no_section_mentions_the_aspect():
    found = syllabus_facts.check(syllabus_facts.SyllabusQuery("CS 412", "assessment"))
    assert found is not None and found.chunk_ids
    body = syllabus_facts.render(found, "tr")
    assert "yer almıyor" in body and "CS 412" in body
    rows = [r for r in syllabus_facts._term_rows(found.term) if r["course_id"] == "CS 412" and r["published"]]
    assert not any(syllabus_facts._ASPECT_EVIDENCE["assessment"].search(syllabus_facts._body(r["text"])) for r in rows)


def test_a_syllabus_that_mentions_grading_goes_on_to_retrieval():
    term = syllabus_facts._terms()[-1]
    covered = next(
        r["course_id"] for r in syllabus_facts._term_rows(term)
        if r["published"] and syllabus_facts._ASPECT_EVIDENCE["assessment"].search(syllabus_facts._body(r["text"]))
    )
    assert syllabus_facts.check(syllabus_facts.SyllabusQuery(covered, "assessment", term)) is None
