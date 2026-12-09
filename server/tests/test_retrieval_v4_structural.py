from __future__ import annotations

"""Retrieval v4 candidate: structural record routing (record_policy="structural_v4")."""

import pytest

from retrieval_lab.corpus import Chunk, Corpus
from retrieval_lab.fusion import (
    COURSE_TYPES,
    SYLLABUS_TYPES,
    apply_metadata_boost,
    build_program_lexicon,
    extract_query_metadata,
    infer_record_types,
    structural_lexicon,
    structural_route,
)
from retrieval_lab.pipeline import FirstStageConfig
from retrieval_lab.rerank import IdentityReranker, SourceGatedReranker


def _req(cid: str, dtype: str, *, program: str = "CS", category: str = "", course: str = "",
         name: str = "Computer Science and Engineering Undergraduate Program") -> Chunk:
    return Chunk(chunk_id=cid, text=f"{course} {category} {dtype}", meta={
        "data_role": "curriculum_requirement", "program": program, "program_name": name,
        "curriculum_term": "202301", "document_type": dtype, "requirement_category": category,
        "course_id": course})


@pytest.fixture(scope="module")
def corpus() -> Corpus:
    chunks = [
        _req("profile", "degree_requirement_profile"),
        _req("area_pool", "degree_requirement_category_pool", category="area_electives"),
        _req("free_rule", "degree_requirement_rule", category="free_electives"),
        _req("univ_pool", "degree_requirement_category_pool", category="university_courses_mandatory"),
        _req("eng_pool", "degree_requirement_category_pool", category="engineering"),
        _req("cs300_pool", "degree_requirement_pool_course", category="required_courses", course="CS 300"),
        _req("ie_profile", "degree_requirement_profile", program="IE",
             name="Industrial Engineering (previous name: Manufacturing Systems Engineering) Undergraduate Program"),
        Chunk("cs300_syl", "CS 300 Data Structures learning outcomes", meta={
            "data_role": "course_syllabus", "document_type": "syllabus_page_chunk",
            "course_id": "CS 300", "course_title": "Data Structures", "term": "202601"}),
        Chunk("ee414_syl", "EE 414 Multimedia Communication", meta={
            "data_role": "course_syllabus", "document_type": "syllabus_page_chunk",
            "course_id": "EE 414", "course_title": "Multimedia Communication", "term": "202601"}),
        Chunk("plan", "CS fast track 1 semester plan", meta={
            "data_role": "suggested_program", "program": "CS", "document_type": "suggested_program_semester",
            "track": "fast_track_1"}),
    ]
    return Corpus(chunks)


def meta(corpus: Corpus, query: str):
    return extract_query_metadata(query, build_program_lexicon(corpus), record_policy="structural_v4",
                                  structural=structural_lexicon(corpus))


@pytest.mark.parametrize("query", [
    "CS 300 ile CS 301 arasında ne fark var?",                       # same subject twice is not a programme
    "What do I have to do to pass CS 300?",
    "CS 300 bana neyi yapmayı öğretecek?",
    "Bahar 2025-2026 döneminde CS 300 dersinin çıktıları nelerdi?",   # a term alone is not a requirement
    "Multimedia Communication dersinden öğrenciler ne kazanıyor?",    # title resolved to EE 414
])
def test_a_course_question_without_requirement_context_goes_to_the_syllabus(corpus, query):
    m = meta(corpus, query)
    assert m.record_types == list(SYLLABUS_TYPES)
    assert m.course_codes


@pytest.mark.parametrize("query", [
    "Where does CS 300 land in the CS (Fall 2023-2024) degree requirements?",
    "CS 300 kaç kredi?",
    "Computer Science and Engineering öğrencisiyim; CS 300 alırsam ne olur?",
    "Is CS 300 accepted in the Business Analytics minor?",
])
def test_a_course_question_with_requirement_context_goes_to_pool_rows(corpus, query):
    assert meta(corpus, query).record_types == list(COURSE_TYPES)


def test_a_named_category_routes_to_its_summary_and_rule_rows(corpus):
    m = meta(corpus, "Alan seçmelileri için kaç kredi almam gerekiyor?")
    assert m.categories == ["area_electives"]
    assert "degree_requirement_category_pool" in m.record_types
    assert "degree_requirement_profile" not in m.record_types
    # A category key prefix matches its variants ("university_courses_mandatory").
    assert meta(corpus, "How many credits of university courses do I need?").categories == ["university_courses"]


def test_a_programme_name_is_not_read_as_the_engineering_category(corpus):
    m = meta(corpus, "Industrial Engineering (Fall 2023-2024): credits needed to graduate?")
    assert m.categories == []
    assert m.record_types == ["degree_requirement_profile", "minor_requirement_profile"]
    assert meta(corpus, "Mühendislik için kaç AKTS gerekiyor?").categories == ["engineering"]


def test_a_season_is_not_a_course_code(corpus):
    m = meta(corpus, "Industrial Engineering (Fall 2023-2024): free electives restrictions?")
    assert not any(code.startswith("FALL") for code in m.course_codes)
    assert m.categories == ["free_electives"]


def test_profile_style_total_and_unrelated_questions(corpus):
    assert meta(corpus, "Mezun olmak için toplamda kaç kredi tamamlamam gerekiyor?").record_types == [
        "degree_requirement_profile", "minor_requirement_profile"]
    assert meta(corpus, "Which course has the outcome: designing clean rooms?").record_types == []


def test_a_named_plan_routes_to_plan_rows_and_opens_the_gate(corpus):
    lexicon, structural = build_program_lexicon(corpus), structural_lexicon(corpus)
    query = "How many SU does the CS fast track 1 sample plan add up to?"
    assert meta(corpus, query).record_types[0].startswith("suggested_program")
    gate = SourceGatedReranker("g", IdentityReranker(), route=lambda q: structural_route(q, lexicon, structural))
    assert gate.applies(query)
    assert gate.applies("What do I have to do to pass CS 300?")
    assert not gate.applies("Alan seçmelileri için kaç kredi almam gerekiyor?")


def test_category_bonus_lifts_the_matching_category_row(corpus):
    m = meta(corpus, "How many credits of area electives do I need?")
    ranking = [("eng_pool", 1.0), ("cs300_pool", 0.95), ("area_pool", 0.8), ("profile", 0.4)]
    assert apply_metadata_boost(ranking, corpus, m)[0][0] == "area_pool"


def test_measured_policies_are_unchanged():
    # Earlier configurations must reproduce their measured behaviour exactly.
    assert FirstStageConfig().record_policy == "source_aware"
    assert infer_record_types("What do I have to do to pass CS 300?", has_course_code=True) == list(COURSE_TYPES)
    with pytest.raises(ValueError):
        extract_query_metadata("x", {}, record_policy="structural_v4")
