"""Official SUIS prerequisite parsing, evaluation, planner wiring, and fail-closed policy."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from modules import catalog_prerequisites as cpq
from modules import course_planner as cp


def _page(prereq_html: str | None, *, general: str = "", restrictions: str = "") -> str:
    """A minimal page with the same structure as the Banner course-detail page."""
    parts = ['<td CLASS="nttitle" scope="colgroup" >CS 999 - Test Course</td><TD CLASS="ntdefault">']
    if restrictions:
        parts.append(f'<SPAN class="fieldlabeltext">Restrictions:</SPAN><br />{restrictions}<br />')
    if prereq_html is not None:
        parts.append(f'<SPAN class="fieldlabeltext">Prerequisites:</SPAN><br />{prereq_html}<br />')
    if general:
        parts.append(f'<SPAN class="fieldlabeltext">General Requirements:</SPAN>{general}<br />')
    parts.append("</TD>")
    return "".join(parts)


def test_parses_nested_and_or_expression():
    page = _page("(Undergraduate level MATH 201 Minimum Grade of D or Undergraduate level MATH 212 "
                 "Minimum Grade of D) and Undergraduate level MATH 203 Minimum Grade of D",
                 restrictions="Must be enrolled in one of the following Classifications: Senior Junior")
    record = cpq.parse_course_page(page)
    assert record["status"] == "verified"
    assert cpq.expression_string(record["prerequisite_tree"]) == "(MATH 201 or MATH 212) and MATH 203"
    assert record["restrictions"]["classifications"] == ["Senior", "Junior"]
    tree = record["prerequisite_tree"]
    assert cpq.evaluate(tree, {"MATH212", "MATH203"})
    assert not cpq.evaluate(tree, {"MATH201"})
    assert cpq.missing_clauses(tree, {"MATH203"}) == ["MATH 201 or MATH 212"]


def test_no_prerequisite_section_is_verified_none():
    record = cpq.parse_course_page(_page(None))
    assert record["status"] == "verified" and record["prerequisite_tree"] is None


def test_credit_threshold_placeholder_is_verified_with_threshold():
    record = cpq.parse_course_page(_page("SPS 303>Pre-requiste", general="58.000 credits 000 to 9999"))
    assert record["status"] == "verified"
    assert record["min_completed_su_credits"] == 58


@pytest.mark.parametrize("clause,reason", [
    ('<a href="x"> </a>', "empty_prerequisite_clause"),
    ("Undergraduate level CS 201 Minimum Grade of D or Undergraduate level CS 204 Minimum Grade of D "
     "and Undergraduate level MATH 101 Minimum Grade of D", "unparsed"),
    ("Placement Test ENG 60", "unparsed"),
])
def test_unparsable_or_ambiguous_clauses_stay_unverified(clause, reason):
    record = cpq.parse_course_page(_page(clause))
    assert record["status"] == "unverified"
    assert record["status_reason"].startswith(reason)


def test_missing_course_page_is_unverified():
    record = cpq.parse_course_page("<html>No course to display</html>")
    assert record == {"status": "unverified", "status_reason": "course_not_in_catalog_for_term"}


def test_dataset_records_keep_catalog_term_separate_from_curriculum_term():
    rows = cpq.load_prerequisites()
    if not rows:
        pytest.skip("prerequisite dataset not built")
    sample = next(iter(rows.values()))
    for key in ("course_id", "catalog_term", "curriculum_term", "program", "source_url",
                "document_type", "retrieved_at", "status", "prerequisite_expression"):
        assert key in sample
    assert all(r["curriculum_term"] is None for r in rows.values())
    assert all(r["source_url"].startswith("https://suis.sabanciuniv.edu/") for r in rows.values())
    assert len({r["course_id"] for r in rows.values()}) == len(rows)  # deduplicated


def test_planner_prefers_the_official_record_over_the_curated_table(monkeypatch, tmp_path: Path):
    record = {
        "course_id": "CS 412", "status": "verified", "catalog_term": "202601",
        "prerequisite_tree": cpq.parse_expression(
            "(Undergraduate level MATH 201 Minimum Grade of D or Undergraduate level MATH 212 Minimum Grade of D)"
            " and Undergraduate level MATH 203 Minimum Grade of D"),
        "prerequisite_expression": "(MATH 201 or MATH 212) and MATH 203",
        "source_url": cpq.catalog_url("202601", "CS 412"),
    }
    (tmp_path / "202601.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")
    (tmp_path / "latest.json").write_text(json.dumps({"jsonl_file": "202601.jsonl"}), encoding="utf-8")
    cpq.load_prerequisites.cache_clear()
    monkeypatch.setattr(cpq, "_default_dir", lambda: tmp_path)
    try:
        # The curated table said MATH 201 + MATH 203 only; the official rule accepts MATH 212.
        assert cp._prereqs_met("CS 412", {"MATH212", "MATH203"})
        assert cp._missing_prereqs("CS412", {"MATH203"}) == ["MATH 201 or MATH 212"]
        assert cp.prerequisite_source("CS 412")["source"] == "official_catalog"
    finally:
        cpq.load_prerequisites.cache_clear()


def test_unverified_official_record_never_means_no_prerequisite(monkeypatch, tmp_path: Path):
    record = {"course_id": "ZZZ 401", "status": "unverified", "status_reason": "page_unreachable",
              "prerequisite_tree": None}
    (tmp_path / "202601.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")
    (tmp_path / "latest.json").write_text(json.dumps({"jsonl_file": "202601.jsonl"}), encoding="utf-8")
    cpq.load_prerequisites.cache_clear()
    monkeypatch.setattr(cpq, "_default_dir", lambda: tmp_path)
    try:
        assert not cp._prerequisite_data_known("ZZZ 401")
        assert not cp._prereqs_met("ZZZ 401", set())
        assert cp._missing_prereqs("ZZZ 401", set()) == ["official prerequisite data unavailable"]
    finally:
        cpq.load_prerequisites.cache_clear()


def test_older_catalog_fills_only_courses_the_primary_catalog_does_not_list(tmp_path: Path):
    def rec(code, term, status, reason, tree=None):
        return {"course_id": code, "catalog_term": term, "status": status, "status_reason": reason,
                "prerequisite_tree": tree}

    primary = [rec("AAA 301", "202601", "unverified", "course_not_in_catalog_for_term"),
               rec("BBB 302", "202601", "unverified", "empty_prerequisite_clause"),
               rec("CCC 303", "202601", "verified", "no_prerequisite_section")]
    older = [rec("AAA 301", "202502", "verified", "parsed", {"course": "AAA 201"}),
             rec("BBB 302", "202502", "verified", "no_prerequisite_section"),
             rec("CCC 303", "202502", "verified", "parsed", {"course": "CCC 203"})]
    for name, rows in (("202601.jsonl", primary), ("202502.jsonl", older)):
        (tmp_path / name).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (tmp_path / "latest.json").write_text(json.dumps({
        "catalog_term": "202601", "jsonl_file": "202601.jsonl",
        "fallback_files": [{"catalog_term": "202502", "jsonl_file": "202502.jsonl"}]}), encoding="utf-8")
    cpq.load_prerequisites.cache_clear()
    try:
        records = cpq.load_prerequisites(str(tmp_path))
        # Not listed in the current catalog -> the older official rule, labelled with its own term.
        assert records["AAA301"]["catalog_term"] == "202502"
        # An empty current clause is a conflict, not a gap: it stays unverified, never replaced.
        assert records["BBB302"]["status"] == "unverified"
        # A verified current record always wins over an older catalog.
        assert records["CCC303"]["catalog_term"] == "202601"
    finally:
        cpq.load_prerequisites.cache_clear()


@pytest.mark.skipif(not (cpq._default_dir() / "latest.json").exists(), reason="dataset not built")
def test_committed_dataset_supersedes_wrong_curated_rules():
    # Official SUIS catalog 202601 (and 202502, 202401): MATH 201 has no prerequisite; CS 455
    # accepts CS 415 OR CS 412 (the curated table had CS 445).
    cpq.load_prerequisites.cache_clear()
    assert cp.prerequisite_source("MATH 201")["source"] == "official_catalog"
    assert cp._prereqs_met("MATH 201", set())
    assert cp._prereqs_met("CS 455", {"CS415"}) and cp._prereqs_met("CS 455", {"CS412"})
    assert not cp._prereqs_met("CS 455", {"CS445"})
