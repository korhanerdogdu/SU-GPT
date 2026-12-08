"""Syllabus academic-term policy (retrieval) and official source-URL resolution."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from retrieval_lab.corpus import Chunk, Corpus
from retrieval_lab.syllabus_terms import (
    apply_term_policy,
    evidence_label,
    requested_term,
    term_label,
)
from modules import source_links


def _syl(cid: str, course: str, term: str) -> Chunk:
    return Chunk(cid, f"Official syllabus. Term: {term}. Course: {course}.",
                 {"data_role": "course_syllabus", "course_id": course, "term": term,
                  "curriculum_term": term})


def _req(cid: str, course: str) -> Chunk:
    return Chunk(cid, f"{course} belongs to core electives.",
                 {"data_role": "curriculum_requirement", "course_id": course, "curriculum_term": "202401"})


@pytest.fixture()
def corpus() -> Corpus:
    return Corpus([
        _syl("s_old", "CS 300", "202502"),
        _syl("s_new", "CS 300", "202601"),
        _syl("s_only_old", "CS 412", "202502"),
        _req("r1", "CS 300"),
    ])


def test_newest_term_wins_and_old_terms_are_removed(corpus):
    ranking = [("s_old", 3.0), ("r1", 2.5), ("s_new", 2.0), ("s_only_old", 1.0)]
    out = [cid for cid, _ in apply_term_policy(ranking, corpus, "CS 300 syllabus")]
    assert out == ["r1", "s_new", "s_only_old"]


def test_explicit_term_in_question_selects_that_term(corpus):
    ranking = [("s_new", 3.0), ("s_old", 2.0)]
    for question in ("CS 300 syllabus in 202502", "CS 300 Spring 2026 syllabus",
                     "2025-2026 Bahar CS 300 izlencesi", "CS 300 bahar 2026 izlence"):
        assert [c for c, _ in apply_term_policy(ranking, corpus, question)] == ["s_old"], question


def test_course_without_newer_term_keeps_its_latest_syllabus(corpus):
    assert [c for c, _ in apply_term_policy([("s_only_old", 1.0)], corpus, "CS 412")] == ["s_only_old"]


@pytest.mark.parametrize("text,term", [
    ("fall 2026", "202601"), ("Güz 2026", "202601"), ("spring 2026", "202502"),
    ("2025-2026 spring", "202502"), ("Fall 2025-2026", "202501"), ("summer 2026", "202503"),
    ("202502", "202502"), ("what is CS 300 about", None),
])
def test_requested_term(text, term):
    assert requested_term(text) == term


def test_labels_are_symmetric_tr_en():
    assert term_label("202502") == "Spring 2025-2026"
    assert term_label("202502", "tr") == "Bahar 2025-2026"
    label = evidence_label({"term": "202502"}, "202601")
    assert label["syllabus_is_current_term"] is False
    assert label["syllabus_term_label_tr"] == "Bahar 2025-2026"


def test_lab_document_marks_an_older_term_syllabus(monkeypatch):
    from modules import lab_retriever

    monkeypatch.setitem(lab_retriever._CURRENT_TERM, "term", "202601")
    doc = lab_retriever._to_document(_syl("s_old", "CS 300", "202502"), 1.0, "test")
    assert doc.page_content.startswith("[Syllabus of Spring 2025-2026 (202502)")
    assert doc.metadata["syllabus_is_current_term"] is False
    current = lab_retriever._to_document(_syl("s_new", "CS 300", "202601"), 1.0, "test")
    assert not current.page_content.startswith("[")


# ---- source_links ------------------------------------------------------------------------

def _write(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_source_url_resolves_chunks_documents_and_rejects_foreign_hosts(tmp_path: Path):
    syl_url = "https://apps.sabanciuniv.edu/courses/syllabus/view.php?cn=300&sc=CS&section=0&term=202601&view=public"
    _write(tmp_path / "syllabi" / "202601.chunks.jsonl", [
        {"chunk_id": "course_syllabus:202601:12538:0:0:abc", "source_document": "raw/202601/12538/new_app.html",
         "source_url": syl_url},
        {"chunk_id": "evil", "source_url": "https://example.com/phish"},
        {"chunk_id": "plain-http", "source_url": "http://www.sabanciuniv.edu/x"},
    ])
    _write(tmp_path / "degree_requirements" / "CS" / "202401.jsonl", [
        {"chunk_id": "curriculum_requirement:CS:202401:x", "source_document": "degree_requirements/CS/202401.jsonl",
         "source_url": "https://www.sabanciuniv.edu/en/prospective-students/degree-detail?P_TERM=202401"},
    ])
    _write(tmp_path / "prerequisites" / "202601.jsonl", [
        {"course_id": "CS 412", "source_url": "https://suis.sabanciuniv.edu/prod/bwckctlg.p_disp_course_detail?x=1"},
    ])
    source_links.reset_cache()
    try:
        assert source_links.source_url("course_syllabus:202601:12538:0:0:abc", tmp_path) == syl_url
        assert source_links.source_url("raw/202601/12538/new_app.html", tmp_path) == syl_url
        assert source_links.source_url("data/degree_requirements/CS/202401.jsonl", tmp_path).startswith(
            "https://www.sabanciuniv.edu/")
        assert source_links.source_url("course_prerequisite:CS 412", tmp_path).startswith("https://suis.")
        assert source_links.source_url("evil", tmp_path) is None
        assert source_links.source_url("plain-http", tmp_path) is None
        assert source_links.source_url("unknown", tmp_path) is None
        links = source_links.source_links(["unknown", "course_syllabus:202601:12538:0:0:abc", "unknown"], tmp_path)
        assert [link["source_id"] for link in links] == ["unknown", "course_syllabus:202601:12538:0:0:abc"]
    finally:
        source_links.reset_cache()


def test_every_committed_syllabus_chunk_has_an_official_url():
    from retrieval_lab.corpus import DATA_DIR

    rows = [json.loads(line) for path in sorted((DATA_DIR / "syllabi").glob("*.chunks.jsonl"))
            for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        pytest.skip("no syllabus chunks")
    assert all(source_links.is_official_url(r.get("source_url")) for r in rows)


def test_section_level_syllabus_records_link_to_their_official_view(tmp_path: Path):
    """Deterministic syllabus answers cite ``<TERM>.jsonl`` section ids; they must link too."""
    view = "https://apps.sabanciuniv.edu/courses/syllabus/view.php?term=202601&crn=10188&origin=www_syllabus"
    _write(tmp_path / "syllabi" / "202601.jsonl", [
        {"chunk_id": "course_syllabus:202601:10188:overview", "course_id": "CS 412",
         "sources": [{"final_url": view, "requested_url": "https://www.sabanciuniv.edu/syllabus/?crn=10188"}]},
        {"chunk_id": "course_syllabus:202601:99999:overview", "course_id": "CS 999",
         "sources": [{"final_url": "https://example.com/x"}]},
    ])
    source_links.reset_cache()
    try:
        links = source_links.source_links(["course_syllabus:202601:10188:overview"], tmp_path)
        assert links == [{"source_id": "course_syllabus:202601:10188:overview", "url": view, "course_id": "CS 412"}]
        assert source_links.source_url("course_syllabus:202601:99999:overview", tmp_path) is None
    finally:
        source_links.reset_cache()
