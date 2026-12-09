from __future__ import annotations

"""Regression tests for the 2026-12 retrieval stage (docs/retrieval_benchmark_202612.md).

Covers the pieces the benchmark and production now share: deterministic query expansion,
prose chunking, the incremental dense cache, the shared first-stage pipeline, and the
reranker's input construction. Model-free throughout (dense encoders are stubbed).
"""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from retrieval_lab.chunking import (  # noqa: E402
    chunk_id,
    fixed_window,
    pack_sentences,
    split_sentences,
    structure_aware,
)
from retrieval_lab.corpus import Chunk, Corpus  # noqa: E402
from retrieval_lab.dense import DenseConfig, DenseIndex  # noqa: E402
from retrieval_lab.expansion import (  # noqa: E402
    build_alias_lexicon,
    expand,
    glossary_terms,
    programs_from_aliases,
    term_codes_from_labels,
    variants,
)
from retrieval_lab.pipeline import Arms, FirstStage, FirstStageConfig, combine  # noqa: E402
from retrieval_lab.rerank import CrossEncoderReranker, doc_contextual  # noqa: E402
from retrieval_lab.text import fold  # noqa: E402

PROGRAM_NAMES = {
    "IE": "Industrial Engineering Undergraduate Program",
    "CS": "Computer Science and Engineering Undergraduate Program",
    "MAN": "Management (Previous Name: Business Administration) Undergraduate Program",
    "FIN-MINOR": "Finance Minor Undergraduate Program",
}


# --- expansion ----------------------------------------------------------------------------

class TestExpansion:
    def test_term_labels_map_to_corpus_codes(self):
        assert term_codes_from_labels(fold("Fall 2024-2025")) == ["202401"]
        assert term_codes_from_labels(fold("2023-2024 Bahar dönemi")) == ["202302"]
        assert term_codes_from_labels(fold("in 2024 and 2025")) == []

    def test_aliases_are_multiword_and_unambiguous(self):
        aliases = build_alias_lexicon(PROGRAM_NAMES)
        assert aliases["industrial engineering"] == "IE"
        assert aliases["business administration"] == "MAN"  # previous name
        assert aliases["bilgisayar muhendisligi"] == "CS"  # official Turkish name
        assert aliases["finance minor"] == "FIN-MINOR"
        assert "management" not in aliases  # single words collide with course titles
        assert "finance" not in aliases  # a minor is only matched when named as a minor

    def test_alias_tolerates_turkish_suffix_on_last_word(self):
        aliases = build_alias_lexicon(PROGRAM_NAMES)
        assert programs_from_aliases(fold("Finance yandalını nasıl tamamlarım"), aliases) == ["FIN-MINOR"]
        assert programs_from_aliases(fold("Bilgisayar Mühendisliğine kaç kredi"), aliases) == ["CS"]
        assert programs_from_aliases(fold("Operations Management course"), aliases) == []

    def test_glossary_matches_stems_and_never_removes_text(self):
        assert "curriculum" in glossary_terms(fold("müfredatında"))
        assert "learning" in glossary_terms(fold("öğrenme çıktıları"))
        exp = expand("CS 412 öğrenme çıktıları", {})
        assert exp.rewritten.startswith("CS 412 öğrenme çıktıları")

    def test_variant_modes(self):
        aliases = build_alias_lexicon(PROGRAM_NAMES)
        q = "Industrial Engineering Fall 2024-2025 serbest seçmeli"
        assert variants(q, "none", aliases) == ([q], q)
        (rw,), meta = variants(q, "rewrite", aliases)
        assert "202401" in rw and "IE" in rw and "free" in rw and meta == rw
        multi, _ = variants(q, "multi", aliases)
        assert multi[0] == q and len(multi) == 2
        # Nothing to add -> multi degenerates to a single query (no duplicate arm).
        assert variants("hello", "multi", aliases)[0] == ["hello"]
        with pytest.raises(ValueError):
            variants(q, "hyde", aliases)


# --- chunking -----------------------------------------------------------------------------

class TestChunking:
    def test_fixed_window_never_cuts_words_and_overlaps(self):
        text = " ".join(f"word{i}" for i in range(200))
        chunks = fixed_window(text, 100, overlap=20)
        assert all(len(c) <= 100 for c in chunks)
        assert all(not c.startswith("ord") for c in chunks)
        assert " ".join(chunks).count("word0 ") == 1
        joined = set(" ".join(chunks).split())
        assert joined == set(text.split())

    def test_sentence_split_handles_list_items(self):
        parts = split_sentences("Students will: 1. design systems 2. analyse data. Then more.")
        assert any(p.startswith("1.") for p in parts) and any(p.startswith("2.") for p in parts)

    def test_pack_sentences_respects_budget_and_carries_overlap(self):
        sents = [f"Sentence number {i} is here." for i in range(10)]
        packed = pack_sentences(sents, 80, overlap_sentences=1)
        assert all(len(p) <= 80 for p in packed)
        assert packed[1].startswith(packed[0].split(". ")[-1].rstrip(".")[:10])

    def test_structure_aware_is_section_bounded_with_headers(self):
        sections = [
            ("Public View", "SU Members login"),
            ("Course Objectives", "Teach X. " * 30),
            ("Grading", "Midterm 40%."),  # short -> merged forward, never a stub chunk
            ("Learning Outcomes", "Design systems. Analyse data."),
        ]
        out = structure_aware(sections, prelude="Course: CS 412.", max_chars=200,
                              drop_headings=("Public View",))
        assert all(c.text.startswith("Course: CS 412. [") for c in out)
        assert not any("Public View" in c.heading for c in out)
        assert any(c.heading == "Grading / Learning Outcomes" for c in out)
        # no chunk spans two (merged) sections
        assert all(c.text.count("[") == 1 for c in out)
        assert [c.index for c in out] == list(range(len(out)))

    def test_chunk_ids_are_content_hashes(self):
        assert chunk_id("ns", 0, "a") == chunk_id("ns", 0, "a")
        assert chunk_id("ns", 0, "a") != chunk_id("ns", 0, "b")


# --- dense cache --------------------------------------------------------------------------

def _corpus(texts: list[str]) -> Corpus:
    return Corpus(chunks=[Chunk(chunk_id=f"c{i}", text=t) for i, t in enumerate(texts)])


class TestIncrementalDenseCache:
    def test_changed_corpus_reencodes_only_new_rows(self, tmp_path, monkeypatch):
        cfg = DenseConfig(name="stub", model_name="unused", batch_size=4)
        encoded: list[str] = []

        def enc(self, texts, prefix):
            encoded.extend(texts)
            return np.array([[float(len(t)), 1.0] for t in texts], dtype=np.float32)

        monkeypatch.setattr(DenseIndex, "_encode", enc)
        first = DenseIndex(cfg, _corpus(["alpha", "beta", "gamma"]), cache_dir=tmp_path)
        assert len(encoded) == 3
        encoded.clear()
        # One row added, one edited: only those two are encoded; the rest come from the donor.
        second = DenseIndex(cfg, _corpus(["alpha", "beta", "gamma!", "delta"]), cache_dir=tmp_path)
        assert sorted(encoded) == ["delta", "gamma!"]
        assert second.reused_rows == 2
        np.testing.assert_allclose(second.embeddings[:2], first.embeddings[:2])

    def test_server_mode_refuses_a_cold_build(self, tmp_path, monkeypatch):
        from retrieval_lab.dense import DenseCacheMissing

        cfg = DenseConfig(name="stub", model_name="unused", batch_size=4)
        encoded: list[str] = []
        monkeypatch.setattr(DenseIndex, "_encode",
                            lambda self, texts, prefix: encoded.extend(texts) or np.ones((len(texts), 2), np.float32))
        corpus = _corpus(["alpha", "beta"])
        with pytest.raises(DenseCacheMissing):
            DenseIndex(cfg, corpus, cache_dir=tmp_path, allow_build=False)
        assert encoded == [] and not DenseIndex.cache_ready(cfg, corpus, cache_dir=tmp_path)
        DenseIndex(cfg, corpus, cache_dir=tmp_path)  # offline build (retrieval_lab.build_cache)
        assert DenseIndex.cache_ready(cfg, corpus, cache_dir=tmp_path)
        encoded.clear()
        DenseIndex(cfg, corpus, cache_dir=tmp_path, allow_build=False)
        assert encoded == []


class TestProductionDegradation:
    def test_missing_dense_cache_degrades_to_bm25f(self, tmp_path, monkeypatch):
        """ADVISU_LAB_DENSE=true without a cache for this corpus serves BM25F, never encodes."""
        from modules import lab_retriever
        from retrieval_lab import corpus as corpus_mod
        from retrieval_lab import dense as dense_mod

        tiny = Corpus(chunks=[Chunk(chunk_id=f"c{i}", text=t, meta={"program": "CS"})
                              for i, t in enumerate(["CS 201 credits", "MATH 101 calculus"])])
        monkeypatch.setattr(corpus_mod, "load_corpus", lambda *a, **k: tiny)
        monkeypatch.setattr(dense_mod, "CACHE_DIR", tmp_path)
        monkeypatch.setattr(DenseIndex, "_encode",
                            lambda *a, **k: pytest.fail("server must not encode the corpus"))
        monkeypatch.setattr(lab_retriever, "ENABLE_DENSE", True)
        monkeypatch.setattr(lab_retriever, "RERANK_MODE", "off")
        state = lab_retriever._build()
        assert state["dense"] is None and state["first_stage"].cfg.dense_key is None


# --- shared first stage ---------------------------------------------------------------------

class _StubDense:
    """Dense arm that ranks by a fixed preference order (model-free)."""

    def __init__(self, order: list[str]) -> None:
        self.order = order

    def encode_queries(self, texts):
        return [np.zeros(2) for _ in texts]

    def search_vector(self, v, top, allowed=None):
        return [(c, 1.0 / (i + 1)) for i, c in enumerate(self.order)][:top]


class TestFirstStagePipeline:
    def test_single_arm_keeps_raw_scores_and_multi_arm_uses_rrf(self):
        corpus = _corpus(["a", "b", "c"])
        cfg = FirstStageConfig(metadata_boost=False)
        arms = Arms(sparse=[[("c0", 9.0), ("c1", 3.0)]], meta_query="q")
        assert combine(cfg, arms, corpus, {}) == [("c0", 9.0), ("c1", 3.0)]
        hyb = cfg.with_(dense_key="stub", rrf_k=60)
        arms.dense = [[("c1", 0.9), ("c2", 0.8)]]
        ranked = [c for c, _ in combine(hyb, arms, corpus, {})]
        assert ranked[0] == "c1"  # in both lists -> highest fused rank
        assert set(ranked) == {"c0", "c1", "c2"}

    def test_dense_weight_shifts_the_fused_order(self):
        corpus = _corpus(["a", "b"])
        arms = Arms(sparse=[[("c0", 2.0), ("c1", 1.0)]], dense=[[("c1", 1.0), ("c0", 0.5)]], meta_query="q")
        base = FirstStageConfig(dense_key="stub", metadata_boost=False)
        assert combine(base.with_(sparse_weight=2.0), arms, corpus, {})[0][0] == "c0"
        assert combine(base.with_(dense_weight=2.0), arms, corpus, {})[0][0] == "c1"

    def test_scope_is_applied_to_the_sparse_arm(self):
        corpus = _corpus(["alpha course", "alpha course", "alpha course"])
        fs = FirstStage(corpus, FirstStageConfig(metadata_boost=False), lexicon={}, aliases={})
        assert {c for c, _ in fs.search("alpha", top=5, allowed={0, 1})} == {"c0", "c1"}

    def test_hybrid_requires_a_dense_index(self):
        with pytest.raises(ValueError):
            FirstStage(_corpus(["a"]), FirstStageConfig(dense_key="e5_small"), lexicon={}, aliases={})


class TestDenseScopeMask:
    def test_search_vector_never_returns_out_of_scope_rows(self, tmp_path, monkeypatch):
        monkeypatch.setattr(DenseIndex, "_encode",
                            lambda self, texts, prefix: np.eye(len(texts), 3, dtype=np.float32) + 0.1)
        idx = DenseIndex(DenseConfig(name="stub", model_name="unused"), _corpus(["a", "b", "c"]),
                         cache_dir=tmp_path)
        q = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        assert [c for c, _ in idx.search_vector(q, top=3, allowed={0, 1})] != []
        assert all(c != "c2" for c, _ in idx.search_vector(q, top=3, allowed={0, 1}))


# --- reranker input -------------------------------------------------------------------------

class TestRerankerInput:
    def test_contextual_header_omits_empty_fields(self):
        syl = Chunk(chunk_id="s", text="Official syllabus ...",
                    meta={"data_role": "course_syllabus", "course_id": "CS 412", "course_title": "ML",
                          "term": "202502", "curriculum_term": "202502", "documentType": "syllabus_page_chunk"})
        text = doc_contextual(syl)
        assert "[Program:" not in text and "Catalog year" not in text
        assert "[Offering term: 202502]" in text
        plan = Chunk(chunk_id="p", text="Plan ...",
                     meta={"data_role": "suggested_program", "program": "CS",
                           "document_type": "suggested_program_profile"})
        assert "[Catalog year" not in doc_contextual(plan)

    def test_unknown_quantisation_is_rejected(self):
        with pytest.raises(ValueError):
            CrossEncoderReranker(_corpus(["a"]), {}, name="x", model_name="unused", quantize="int4")


# --- retrieval_modes routing (legacy modules.reranker retired) ------------------------------

class TestHybridRerankRouting:
    def _fake_lab(self, calls):
        from langchain_core.documents import Document

        def lab_search(query, *, top_k, metadata_filter=None, rerank=None, **kw):
            calls.append({"rerank": rerank, "filter": metadata_filter})
            tag = "hybrid_bm25f_meta" + (f"+{rerank}" if rerank and rerank != "off" else "")
            return [Document(page_content=f"d{i}", metadata={"_retriever": tag, "program": "CS"})
                    for i in range(8)]
        return lab_search

    def test_hybrid_rerank_uses_the_lab_reranker_inside_the_scoped_first_stage(self, monkeypatch):
        from modules import lab_retriever
        from modules import retrieval_modes as rm

        calls: list[dict] = []
        monkeypatch.setattr(lab_retriever, "lab_search", self._fake_lab(calls))
        monkeypatch.setattr(lab_retriever, "RERANK_MODE", "off")
        monkeypatch.setattr(rm, "ENABLE_RERANKING", True)
        out = rm.retrieve("hybrid_rerank", vectorstore=None, query="q", top_k=6, candidate_k=20,
                          metadata_filter={"program": "CS"})
        assert calls == [{"rerank": rm.HYBRID_RERANK_DEFAULT, "filter": {"program": "CS"}}]
        assert out.reranked and len(out.documents) == 6

    def test_enable_reranking_false_turns_the_second_stage_off(self, monkeypatch):
        from modules import lab_retriever
        from modules import retrieval_modes as rm

        calls: list[dict] = []
        monkeypatch.setattr(lab_retriever, "lab_search", self._fake_lab(calls))
        monkeypatch.setattr(rm, "ENABLE_RERANKING", False)
        out = rm.retrieve("hybrid_rerank", vectorstore=None, query="q", top_k=6, candidate_k=20)
        assert calls[0]["rerank"] == "off" and not out.reranked

    def test_hybrid_meta_uses_the_configured_second_stage(self, monkeypatch):
        from modules import lab_retriever
        from modules import retrieval_modes as rm

        calls: list[dict] = []
        monkeypatch.setattr(lab_retriever, "lab_search", self._fake_lab(calls))
        monkeypatch.setattr(rm, "ENABLE_RERANKING", True)
        monkeypatch.setattr(lab_retriever, "RERANK_MODE", "gated_fuse_mmarco_l12")
        out = rm.retrieve("hybrid_meta", vectorstore=None, query="q", top_k=6, candidate_k=20)
        assert calls[-1]["rerank"] == "gated_fuse_mmarco_l12" and out.reranked
        monkeypatch.setattr(lab_retriever, "RERANK_MODE", "off")
        out = rm.retrieve("hybrid_meta", vectorstore=None, query="q", top_k=6, candidate_k=20)
        assert calls[-1]["rerank"] == "off" and not out.reranked
        monkeypatch.setattr(lab_retriever, "RERANK_MODE", "gated_fuse_mmarco_l12")
        monkeypatch.setattr(rm, "ENABLE_RERANKING", False)
        out = rm.retrieve("hybrid_meta", vectorstore=None, query="q", top_k=6, candidate_k=20)
        assert calls[-1]["rerank"] == "off" and not out.reranked

    def test_default_second_stage_is_the_v4_selection(self, monkeypatch):
        import importlib

        from modules import lab_retriever
        from modules import retrieval_modes as rm

        monkeypatch.delenv("ADVISU_RERANK", raising=False)
        monkeypatch.delenv("ADVISU_RERANK_DEPTH", raising=False)
        try:
            fresh = importlib.reload(lab_retriever)
            # retrieval v4 selected no second stage; hybrid_rerank keeps the measured v2 winner
            assert (fresh.RERANK_MODE, fresh.RERANK_DEPTH) == ("off", 10)
            assert rm.HYBRID_RERANK_DEFAULT == "gated_fuse_mmarco_l12"
        finally:
            monkeypatch.undo()
            importlib.reload(lab_retriever)

    def test_unloadable_reranker_model_turns_reranking_off(self, monkeypatch):
        from modules import lab_retriever
        from retrieval_lab import rerank as R

        def boom(self):
            raise OSError("model not available offline")

        monkeypatch.setattr(R.CrossEncoderReranker, "model", property(boom))
        assert lab_retriever._load_reranker(_corpus(["a"]), {}, "gated_fuse_mmarco_l12") is None

    def test_legacy_reranker_module_is_gone(self):
        import importlib.util

        assert importlib.util.find_spec("modules.reranker") is None
        assert importlib.util.find_spec("modules.hybrid_retriever") is None
        assert importlib.util.find_spec("modules.dense_retriever") is None


class TestLabSchemaCoverage:
    def test_schema_scan_sees_sources_appended_after_the_curriculum(self):
        from modules.lab_retriever import _uncovered_filter_values, _unknown_filter_keys

        chunks = [Chunk(chunk_id=f"c{i}", text="x", meta={"documentType": "course",
                                                          "data_role": "curriculum_requirement"})
                  for i in range(600)]
        chunks.append(Chunk(chunk_id="s", text="y", meta={"documentType": "course",
                                                          "data_role": "course_syllabus", "crn": "1"}))
        corpus = Corpus(chunks=chunks)
        assert _unknown_filter_keys(corpus, {"crn": "2"}) == set()
        assert _uncovered_filter_values(corpus, {"data_role": "course_syllabus"}) == {}
        assert _uncovered_filter_values(corpus, {"documentType": "review"}) == {"documentType": ["review"]}


class TestSourceGatedReranker:
    class _Reverse:
        name = "reverse"

        def rerank(self, query, candidates, base):
            return list(reversed(base))

    def test_gate_applies_only_to_prose_source_questions(self):
        from retrieval_lab.rerank import SourceGatedReranker

        g = SourceGatedReranker("g", self._Reverse())
        base = [("a", 3.0), ("b", 2.0), ("c", 1.0)]
        assert [c for c, _ in g.rerank("learning outcomes of CS 412", ["a", "b", "c"], base)] == ["c", "b", "a"]
        assert [c for c, _ in g.rerank("CS 201 önerilen planda hangi dönemde", ["a", "b", "c"], base)] == ["c", "b", "a"]
        # Structured curriculum question: first-stage order is kept untouched.
        assert g.rerank("Which category is CS 415 in for EE 202501?", ["a", "b", "c"], base) == base

    def test_production_builder_parses_every_advertised_mode(self, monkeypatch):
        from modules import lab_retriever
        from retrieval_lab import rerank as R

        built: list[str] = []

        class FakeCE(R.Reranker):
            def __init__(self, corpus, lexicon, *, name, **kw):
                self.name = name
                built.append(name)

        monkeypatch.setattr(R, "CrossEncoderReranker", FakeCE)
        corpus = _corpus(["a"])
        for mode in lab_retriever.RERANKERS:
            if mode == "off":
                continue
            r = lab_retriever._build_reranker(corpus, {}, mode)
            assert r is not None, mode
            if mode.startswith("gated_"):
                assert isinstance(r, R.SourceGatedReranker)
            if "fuse_" in mode:
                inner = getattr(r, "inner", r)
                assert isinstance(inner, R.FusionReranker), mode
        with pytest.raises(ValueError):
            lab_retriever._build_reranker(corpus, {}, "gated_nonsense")


class TestProductionDefaultsMatchTheBenchmarkWinner:
    def test_unset_env_serves_the_rule_a_winner(self, monkeypatch):
        """Code defaults == the configuration that won Rule A on the frozen v2 test split."""
        import importlib

        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evaluation"))
        from modules import lab_retriever
        from run_retrieval_v2 import config_from_name

        for var in ("ADVISU_LAB_DENSE", "ADVISU_LAB_DENSE_MODEL", "ADVISU_LAB_RRF_K",
                    "ADVISU_LAB_SPARSE_WEIGHT", "ADVISU_LAB_DENSE_WEIGHT", "ADVISU_LAB_EXPANSION",
                    "ADVISU_SYLLABUS_TERM_POLICY", "ADVISU_LAB_RECORD_POLICY", "ADVISU_LAB_COURSE_DEDUP"):
            monkeypatch.delenv(var, raising=False)
        try:
            fresh = importlib.reload(lab_retriever)
            served = fresh.first_stage_config().with_(name="x")
            # Plus the syllabus academic-term policy (a correctness rule, v3) and the v4 selection
            # (docs/retrieval_v4_preregistration.md): structural record routing, no course dedup.
            winner = config_from_name("hybrid_e5_small_meta_k10_w11_qxrewrite").with_(
                name="x", syllabus_term_policy=True, record_policy="structural_v4", course_dedup=0)
            assert served == winner
        finally:
            monkeypatch.undo()
            importlib.reload(lab_retriever)
