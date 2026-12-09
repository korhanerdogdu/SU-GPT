from __future__ import annotations

"""Retrieval v3 candidate methods: course-delivery cue vocabulary and course-duplicate collapse."""

import pytest

from retrieval_lab.corpus import Chunk, Corpus
from retrieval_lab.fusion import (
    COURSE_TYPES,
    SYLLABUS_TYPES,
    collapse_course_duplicates,
    infer_record_types,
    source_cue,
)
from retrieval_lab.rerank import IdentityReranker, SourceGatedReranker


@pytest.mark.parametrize("query", [
    "CS 412 Machine Learning dersinde değerlendirme nasıl yapılıyor, ödev ve sınavların ağırlığı ne kadar?",
    "MATH 201 için vize ve final yüzdeleri nedir?",
    "How is CS 412 assessed? What do the exams and assignments weigh?",
    "What textbook does CS 300 use?",
])
def test_extended_cue_detects_course_delivery_questions_tr_en(query):
    assert source_cue(query, extended=True) == "syllabus"
    assert infer_record_types(query, has_course_code=True, policy="source_aware_v3") == list(SYLLABUS_TYPES)


@pytest.mark.parametrize("query", [
    "Is CS 412 a core or area elective for CS 202401?",
    "CS 412 bölümüm için çekirdek mi alan mı?",
    "How many credits is CS 412?",
])
def test_extended_cue_leaves_curriculum_questions_alone(query):
    assert source_cue(query, extended=True) is None
    assert infer_record_types(query, has_course_code=True, policy="source_aware_v3") == list(COURSE_TYPES)


def test_default_policy_is_unchanged():
    query = "CS 412 dersinde ödev ve sınavların ağırlığı ne kadar?"
    assert source_cue(query) is None
    assert infer_record_types(query, has_course_code=True) == list(COURSE_TYPES)
    gate = SourceGatedReranker("g", IdentityReranker())
    assert not gate.applies(query)
    assert SourceGatedReranker("g", IdentityReranker(), extended_cues=True).applies(query)


def _chunk(cid: str, course: str, dtype: str, program: str = "", role: str = "curriculum_requirement") -> Chunk:
    return Chunk(chunk_id=cid, text=f"{course} {dtype}",
                 meta={"data_role": role, "program": program, "curriculum_term": "202401",
                       "document_type": dtype, "course_id": course})


def test_collapse_keeps_two_pool_rows_per_named_course_and_moves_the_rest_behind():
    pool = "degree_requirement_pool_course"
    chunks = [_chunk(f"p{i}", "CS 412", pool, program=p) for i, p in enumerate(["MAN", "PSIR", "CS", "ECON"])]
    chunks += [_chunk("s1", "CS 412", "syllabus_page_chunk", role="course_syllabus"),
               _chunk("o1", "CS 300", pool, program="CS")]
    corpus = Corpus(chunks)
    ranking = [("p0", 9.0), ("p1", 8.0), ("p2", 7.0), ("p3", 6.0), ("s1", 5.0), ("o1", 4.0)]
    out = [cid for cid, _ in collapse_course_duplicates(ranking, corpus, ["CS 412"], keep=2)]
    assert out == ["p0", "p1", "s1", "o1", "p2", "p3"]  # nothing removed, syllabus now in the head
    assert [c for c, _ in collapse_course_duplicates(ranking, corpus, [], keep=2)] == [c for c, _ in ranking]


@pytest.fixture(scope="module")
def real_first_stage():
    from retrieval_lab.corpus import load_corpus
    from retrieval_lab.pipeline import FirstStage, FirstStageConfig

    from retrieval_lab.sparse import BM25FIndex
    from retrieval_lab.text import tokenize_v2

    corpus = load_corpus()
    bm25f = BM25FIndex(corpus, tokenizer=tokenize_v2)

    def make(**kw):
        cfg = FirstStageConfig("t", rrf_k=10, expansion="rewrite", syllabus_term_policy=True, **kw)
        return FirstStage(corpus, cfg, bm25f=bm25f)

    return corpus, make


def test_cs412_assessment_question_reaches_the_course_syllabus(real_first_stage):
    # End-to-end failure (2026-12-08): profile-less, no syllabus cue in the wording; BM25F served
    # only MAN/PSIR/CS requirement-pool rows that list CS 412.
    corpus, make = real_first_stage
    query = "CS 412 Machine Learning dersinde değerlendirme nasıl yapılıyor, ödev ve sınavların ağırlığı ne kadar?"

    def top6(fs):
        return [corpus.by_id[c] for c, _ in fs.search(query, top=6)]

    baseline = top6(make())
    assert not any(c.data_role == "course_syllabus" for c in baseline)  # the reported failure
    for fs in (make(record_policy="source_aware_v3"), make(course_dedup=2),
               make(record_policy="source_aware_v3", course_dedup=2)):
        top = top6(fs)
        assert any(c.data_role == "course_syllabus" and c.course_id == "CS 412" for c in top)
