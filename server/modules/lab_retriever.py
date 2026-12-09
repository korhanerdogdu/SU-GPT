from __future__ import annotations

"""
Production adapter for the benchmarked retrieval_lab pipeline.

This module is deliberately thin. It does not reimplement ranking - it builds the *same*
`retrieval_lab` index the benchmark scored and translates between the app's types (Chroma
`where` filters in, LangChain `Document`s out) and the lab's (plain predicates and chunk
ids). Keeping the ranking in one place is what stops the shipped system and the measured
system from drifting apart, which is the failure mode that makes a benchmark worthless.

The index is built lazily from the on-disk corpus (degree requirements, minors, suggested
programmes and official syllabi; see `retrieval_lab.corpus.load_corpus`) and cached
process-wide. Build cost is a few seconds (plus the dense matrix load) once per process.

FALLBACK POLICY
If the lab index cannot be built (missing corpus, import error), `lab_search` raises and the
caller falls back to the existing Chroma path. The failure is logged at ERROR - a silent
downgrade to a weaker retriever is exactly the kind of thing that goes unnoticed for months,
so it is never silent.
"""

import json
import os
import threading
from typing import Any

from langchain_core.documents import Document

from logger import logger
from modules import pipeline_progress

_LOCK = threading.Lock()
_STATE: dict[str, Any] = {}

# First-stage configuration. The defaults are the Rule A winner on the frozen v2 benchmark
# (docs/retrieval_benchmark_202612.md): `hybrid_e5_small_meta_k10_w11_qxrewrite` = BM25F +
# multilingual-e5-small, RRF k=10, equal weights, deterministic query rewrite, source-aware
# metadata boost. Test (n=1408, profile scope): Hit@5 0.888 vs 0.781 for the previously deployed
# BM25F + source-blind boost (+0.107, 95% CI [+0.090, +0.124]); p95 135 ms warm. Every value is
# ALSO a configuration the benchmark scored, so an operator can move between measured points
# without code changes; with ADVISU_LAB_DENSE=false (or no dense cache) the same settings serve
# `bm25f_meta_qxrewrite` (test Hit@5 0.871). Ranking lives in retrieval_lab.pipeline.FirstStage,
# the class the benchmark calls.
CANDIDATE_DEPTH = 200
ENABLE_DENSE = os.getenv("ADVISU_LAB_DENSE", "true").strip().lower() == "true"
DENSE_MODEL_KEY = os.getenv("ADVISU_LAB_DENSE_MODEL", "e5_small").strip().lower()
RRF_K = int(os.getenv("ADVISU_LAB_RRF_K", "10"))
SPARSE_WEIGHT = float(os.getenv("ADVISU_LAB_SPARSE_WEIGHT", "1"))
DENSE_WEIGHT = float(os.getenv("ADVISU_LAB_DENSE_WEIGHT", "1"))
QUERY_EXPANSION = os.getenv("ADVISU_LAB_EXPANSION", "rewrite").strip().lower()
# Syllabus evidence is restricted to one academic term per course: the term the question names,
# else the newest term that has the course (retrieval_lab.syllabus_terms). Older-term chunks are
# removed, never merely demoted, so an old syllabus cannot pass as evidence for the current term.
SYLLABUS_TERM_POLICY = os.getenv("ADVISU_SYLLABUS_TERM_POLICY", "true").strip().lower() == "true"
# Retrieval v3 (docs/retrieval_v3_preregistration.md, addendum A): "source_aware_v3" adds
# course-delivery vocabulary (assessment, exams, assignments, textbook) to the syllabus cue of the
# metadata boost and of the reranker gate; COURSE_DEDUP keeps at most that many requirement-pool
# rows per course named in the question in place (other programmes' copies move behind). Dev
# (n=1,335): Hit@5 0.971 vs 0.895 for the v2 stack, no slice below it. Set
# ADVISU_LAB_RECORD_POLICY=source_aware and ADVISU_LAB_COURSE_DEDUP=0 to serve the v2 behaviour.
# Retrieval v4 (docs/retrieval_v4_preregistration.md): "structural_v4" routes the record type on
# what the question names (course, requirement category, programme, minor, plan; corpus-derived
# lexicons) instead of cue words. The preregistered rule selected it without course dedup and
# without a second stage: dev (n=1,276) Hit@5 0.976 / Recall@10 0.973 vs 0.869 / 0.877 for the
# v3 stack, no source slice below it. ADVISU_LAB_RECORD_POLICY=source_aware_v3,
# ADVISU_LAB_COURSE_DEDUP=2 and ADVISU_RERANK=gated_fuse_mmarco_l12 serve the v3 stack.
RECORD_POLICY = os.getenv("ADVISU_LAB_RECORD_POLICY", "structural_v4").strip().lower()
COURSE_DEDUP = int(os.getenv("ADVISU_LAB_COURSE_DEDUP", "0"))

# Second stage. Default since retrieval v4: off (the cross-encoder no longer improved Hit@5 on
# v4 dev once the record type is routed structurally, and it costs ~0.5 GB and ~140 ms).
# Measured alternative: the v2 Rule B winner `gated_fuse_mmarco_l12` at depth 10: the
# multilingual mmarco-mMiniLMv2-L12 cross-encoder, RRF-fused with the first-stage order, run only
# when the question explicitly asks for syllabus or suggested-plan text (fusion.source_cue).
# Test: Hit@1 0.800 vs 0.788 (+0.012, 95% CI [+0.003, +0.021]), Hit@5 and MRR not lower, no slice
# loss, rerank p95 140 ms / end-to-end p95 168 ms (docs/retrieval_benchmark_202612.md).
# ADVISU_RERANK=off disables it; an unknown name or a model that cannot load logs an ERROR and
# serves the first-stage order. Depth = how many candidates are reordered; the tail is kept.
RERANK_MODE = os.getenv("ADVISU_RERANK", "off").strip().lower()
RERANK_DEPTH = int(os.getenv("ADVISU_RERANK_DEPTH", "10"))
_CE_KEYS = ("bge_v2m3", "mmarco_l12", "mmarco_l12_int8")
# "<ce>" = cross-encoder order; "fuse_<ce>" = RRF of it with the first-stage order;
# "gated_..." = applied only to questions that ask for syllabus / suggested-plan text.
RERANKERS = (
    "off", "fuse_bge_first", "bge_v2m3_structq", "metadata_rule_rerank",
    *[f"{g}{f}{k}" for g in ("", "gated_") for f in ("", "fuse_") for k in _CE_KEYS],
)


def first_stage_config():
    """The FirstStageConfig this process serves (env-resolved, validated)."""
    from retrieval_lab.expansion import EXPANSION_MODES
    from retrieval_lab.pipeline import FirstStageConfig

    expansion = QUERY_EXPANSION if QUERY_EXPANSION in EXPANSION_MODES else "none"
    if expansion != QUERY_EXPANSION:
        logger.error("lab_retriever: unknown ADVISU_LAB_EXPANSION=%r; using 'none'", QUERY_EXPANSION)
    return FirstStageConfig(
        name="production",
        dense_key=DENSE_MODEL_KEY if ENABLE_DENSE else None,
        rrf_k=RRF_K,
        sparse_weight=SPARSE_WEIGHT,
        dense_weight=DENSE_WEIGHT,
        candidate_depth=CANDIDATE_DEPTH,
        metadata_boost=True,
        expansion=expansion,
        syllabus_term_policy=SYLLABUS_TERM_POLICY,
        record_policy=_record_policy(),
        course_dedup=max(0, COURSE_DEDUP),
    )


def _record_policy() -> str:
    from retrieval_lab.fusion import RECORD_POLICIES

    if RECORD_POLICY in RECORD_POLICIES and RECORD_POLICY != "legacy":
        return RECORD_POLICY
    logger.error("lab_retriever: unknown ADVISU_LAB_RECORD_POLICY=%r; using 'source_aware'", RECORD_POLICY)
    return "source_aware"


def _build() -> dict[str, Any]:
    """Build (once) the corpus, the BM25F index, the dense index and the metadata policy.

    The dense half is optional. If the E5 model or its cached embedding matrix for the
    current corpus fingerprint is not available, the adapter degrades to BM25F + rewrite +
    metadata boost (v2 test Hit@5 0.871 vs the hybrid's 0.888) rather than a cliff, and it
    never encodes the corpus itself (build the cache offline: `python -m
    retrieval_lab.build_cache`). The degradation is logged at WARNING.
    """
    import sys
    from pathlib import Path

    server_root = Path(__file__).resolve().parents[1]
    if str(server_root) not in sys.path:
        sys.path.insert(0, str(server_root))

    from retrieval_lab.corpus import load_corpus
    from retrieval_lab.expansion import build_alias_lexicon
    from retrieval_lab.fusion import build_program_lexicon
    from retrieval_lab.pipeline import FirstStage
    from retrieval_lab.sparse import BM25FIndex
    from retrieval_lab.text import tokenize_v2

    corpus = load_corpus()
    if not len(corpus):
        raise RuntimeError("retrieval_lab corpus is empty - is data/degree_requirements present?")
    index = BM25FIndex(corpus, tokenizer=tokenize_v2)
    logger.info(
        "lab_retriever: built BM25F index over %d chunks (corpus %s)",
        len(corpus), corpus.fingerprint,
    )

    cfg = first_stage_config()
    dense = None
    if cfg.dense_key:
        try:
            from retrieval_lab.dense import DENSE_CONFIGS, DenseIndex

            # Never cold-encode the corpus inside the server (minutes on CPU): a missing cache
            # for this corpus fingerprint raises DenseCacheMissing and we serve BM25F instead.
            dense = DenseIndex(DENSE_CONFIGS[cfg.dense_key], corpus, allow_build=False)
            # Load the query encoder now: a model that cannot load (offline, no HF cache) must
            # degrade at start-up, not fail the first student's question.
            dense.encode_queries(["warm-up"])
            logger.info("lab_retriever: dense index ready (%s)", cfg.dense_key)
        except Exception as exc:
            logger.warning(
                "lab_retriever: dense half unavailable (%s: %s); serving BM25F+metadata only "
                "(see docs/retrieval_benchmark_202612.md for the measured gap)",
                type(exc).__name__, exc,
            )
            dense = None
    if dense is None:
        cfg = cfg.with_(dense_key=None)

    lexicon = build_program_lexicon(corpus)
    first_stage = FirstStage(corpus, cfg, bm25f=index, dense=dense, lexicon=lexicon,
                             aliases=build_alias_lexicon(corpus.program_names))
    rerankers: dict[str, Any] = {}
    if RERANK_MODE != "off":
        # Built eagerly so the model load happens at startup, not on a student's first question.
        rerankers[RERANK_MODE] = _load_reranker(corpus, lexicon, RERANK_MODE)

    return {
        "corpus": corpus,
        "index": index,
        "dense": dense,
        "lexicon": lexicon,
        "tokenize": tokenize_v2,
        "first_stage": first_stage,
        "rerankers": rerankers,
    }


def _load_reranker(corpus, lexicon, mode: str):
    """A reranker for `mode`, or None (unknown mode / load failure, logged, never raised)."""
    if mode not in RERANKERS or mode == "off":
        logger.error("lab_retriever: unknown reranker %r (known: %s); reranking stays off",
                     mode, ", ".join(RERANKERS))
        return None
    try:
        reranker = _build_reranker(corpus, lexicon, mode)
        _warm_models(reranker)
        logger.info("lab_retriever: reranker %s ready (depth %d)", mode, RERANK_DEPTH)
        return reranker
    except Exception as exc:
        logger.error("lab_retriever: reranker %s failed to load (%s: %s); serving the "
                     "first-stage order unchanged", mode, type(exc).__name__, exc)
        return None


def _warm_models(reranker) -> None:
    """Load every cross-encoder inside a (gated / fused) reranker now.

    Cross-encoders load lazily; without this a missing or undownloadable model would surface on
    a student's first syllabus question instead of at start-up, where `_load_reranker` turns the
    failure into "reranking off" with an ERROR log.
    """
    stack = [reranker]
    while stack:
        r = stack.pop()
        if hasattr(r, "model_name") and hasattr(type(r), "model"):
            r.model  # noqa: B018 - property access loads the model
        stack.extend(getattr(r, "components", []) or [])
        if getattr(r, "inner", None) is not None:
            stack.append(r.inner)


def _get_reranker(state: dict[str, Any], mode: str):
    if mode == "off":
        return None
    cache = state.setdefault("rerankers", {})
    if mode not in cache:
        with _LOCK:
            if mode not in cache:
                cache[mode] = _load_reranker(state["corpus"], state["lexicon"], mode)
    return cache[mode]


def _build_reranker(corpus, lexicon, mode: str = RERANK_MODE):
    """Construct the configured reranker from the SAME module the benchmark scored."""
    from retrieval_lab.rerank import (
        CrossEncoderReranker,
        FusionReranker,
        IdentityReranker,
        MetadataRuleReranker,
        SourceGatedReranker,
    )

    def bge():
        return CrossEncoderReranker(
            corpus, lexicon, name="bge_v2m3_structq", model_name="BAAI/bge-reranker-v2-m3",
            doc_format="contextual", query_format="structured", max_length=512, batch_size=16,
        )

    def mmarco(quantize=None):
        return CrossEncoderReranker(
            corpus, lexicon, name="mmarco_l12" + ("_int8" if quantize else ""),
            model_name="cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",
            doc_format="contextual", query_format="structured", max_length=512, batch_size=32,
            quantize=quantize,
        )

    builders = {
        "bge_v2m3_structq": bge,
        "bge_v2m3": bge,
        "mmarco_l12": mmarco,
        "mmarco_l12_int8": lambda: mmarco("int8_dynamic"),
    }
    if mode == "metadata_rule_rerank":
        return MetadataRuleReranker(corpus, lexicon)
    if mode == "fuse_bge_first":  # the July name of fuse_bge_v2m3
        return FusionReranker(mode, [bge(), IdentityReranker()])
    gated = mode.startswith("gated_")
    inner_mode = mode[len("gated_"):] if gated else mode
    fused = inner_mode.startswith("fuse_")
    key = inner_mode[len("fuse_"):] if fused else inner_mode
    if key in builders:
        inner = builders[key]()
        if fused:
            inner = FusionReranker(inner_mode, [inner, IdentityReranker()])
        policy = _record_policy()
        extended = policy in ("source_aware_v3", "structural_v4")  # the gate uses the boost's vocabulary
        route = None
        if policy == "structural_v4":
            from retrieval_lab.fusion import structural_lexicon, structural_route

            structural = structural_lexicon(corpus)
            route = lambda q: structural_route(q, lexicon, structural)  # noqa: E731
        return SourceGatedReranker(mode, inner, extended_cues=extended, route=route) if gated else inner
    raise ValueError(f"unknown reranker {mode!r}")


def get_state() -> dict[str, Any]:
    if "index" not in _STATE:
        with _LOCK:
            if "index" not in _STATE:
                _STATE.update(_build())
    return _STATE


def reset_state() -> None:
    """Drop the cached index (used by tests that rebuild the corpus)."""
    with _LOCK:
        _STATE.clear()


# --- Chroma `where` -> in-memory predicate ------------------------------------------------

def _matches(meta: dict[str, Any], where: dict[str, Any] | None) -> bool:
    """Support the filter shapes retrieval_policy / rag_router actually emit.

    Handles {field: value}, {field: {"$in": [...]}}, {field: {"$eq"/"$ne": v}} and {"$and"/"$or": [...]}.
    An unrecognised operator is treated as "no constraint" rather than silently excluding
    everything - over-filtering would look like a retrieval miss and be hard to trace.
    """
    if not where:
        return True
    for key, cond in where.items():
        if key == "$and":
            if not all(_matches(meta, c) for c in cond):
                return False
            continue
        if key == "$or":
            if not any(_matches(meta, c) for c in cond):
                return False
            continue
        value = meta.get(key)
        if isinstance(cond, dict):
            if "$in" in cond and value not in cond["$in"]:
                return False
            if "$nin" in cond and value in cond["$nin"]:
                return False
            if "$eq" in cond and value != cond["$eq"]:
                return False
            if "$ne" in cond and value == cond["$ne"]:
                return False
        elif value != cond:
            return False
    return True


_SCOPE_CACHE: dict[str, set[int]] = {}


def _allowed_indices(corpus, where: dict[str, Any] | None) -> set[int] | None:
    """Document indices matching `where`, cached per filter.

    Returns None for "no constraint" so the hot path skips the membership test entirely.
    A scope is stable across queries (it depends only on the student's profile), so the scan
    over the corpus happens once per distinct filter rather than once per question.
    """
    if not where:
        return None
    key = json.dumps(where, sort_keys=True, default=str)
    cached = _SCOPE_CACHE.get(key)
    if cached is None:
        cached = {
            i for i, chunk in enumerate(corpus.chunks) if _matches(chunk.meta, where)
        }
        _SCOPE_CACHE[key] = cached
    return cached


def _filter_keys(where: dict[str, Any] | None) -> set[str]:
    """Every metadata field name referenced anywhere in a (possibly nested) filter."""
    out: set[str] = set()
    if not where:
        return out
    for key, cond in where.items():
        if key in ("$and", "$or"):
            for clause in cond:
                out |= _filter_keys(clause)
        else:
            out.add(key)
    return out


_SCHEMA_CACHE: dict[str, tuple[set[str], dict[str, set[str]]]] = {}


def _corpus_schema(corpus) -> tuple[set[str], dict[str, set[str]]]:
    """(every metadata key, the values of each coverage field) over the WHOLE corpus.

    This used to look at the first 512 chunks only, which was sound while the corpus held one
    source. With syllabi and suggested programmes appended after 36k curriculum rows, a sample
    saw neither, so a syllabus-only filter (e.g. on `crn`, or data_role=course_syllabus with a
    scope that matched nothing) was misreported as a schema/routing error. Scanned once per
    corpus fingerprint.
    """
    key = corpus.fingerprint
    cached = _SCHEMA_CACHE.get(key)
    if cached is None:
        known: set[str] = set()
        present: dict[str, set[str]] = {f: set() for f in _COVERAGE_FIELDS}
        for chunk in corpus.chunks:
            known.update(chunk.meta)
            for f in _COVERAGE_FIELDS:
                v = chunk.meta.get(f)
                if v is not None:
                    present[f].add(str(v))
        cached = _SCHEMA_CACHE[key] = (known, present)
    return cached


def _unknown_filter_keys(corpus, where: dict[str, Any] | None) -> set[str]:
    """Filter fields that no chunk in the corpus carries (a schema mismatch, not a miss)."""
    keys = _filter_keys(where)
    if not keys:
        return set()
    return keys - _corpus_schema(corpus)[0]


# Corpora this retriever actually indexes: data/degree_requirements/**, data/minors/**,
# data/suggested_programs/** and the official syllabus chunks (data/syllabi/*.chunks.jsonl).
# Every row carries documentType "course" or "minor"; `data_role` tells the sources apart
# (curriculum_requirement, minor_requirement, suggested_program, course_syllabus). It holds NO
# instructor reviews, NO exams, NO course catalog / schedule rows and NO user-uploaded documents,
# all of which live solely in Chroma.
COVERED_DOCUMENT_TYPES = frozenset({"course", "minor"})
COVERED_DATA_ROLES = frozenset({
    "curriculum_requirement", "minor_requirement", "suggested_program", "course_syllabus",
})
_COVERAGE_FIELDS = ("documentType", "data_role")


def _uncovered_filter_values(corpus, where: dict[str, Any] | None) -> dict[str, list]:
    """Filter constraints this corpus structurally cannot satisfy.

    `_unknown_filter_keys` catches a filter naming a field that does not exist. This catches
    the subtler and more dangerous case: the field exists, but the requested VALUE belongs to
    a corpus this retriever does not index at all - e.g. `{"documentType": "review"}`, which
    the router emits for instructor-review questions. Matching zero chunks then looks
    identical to "no such curriculum", so the request would be answered from no evidence
    instead of falling back to Chroma, which does hold reviews and exams.
    """
    if not where:
        return {}

    def collect(w: dict[str, Any], out: dict[str, set]) -> None:
        for key, cond in w.items():
            if key in ("$and", "$or"):
                for clause in cond:
                    collect(clause, out)
            elif key in _COVERAGE_FIELDS:
                vals = cond.get("$in") if isinstance(cond, dict) else [cond]
                if vals:
                    out.setdefault(key, set()).update(str(v) for v in vals)

    requested: dict[str, set] = {}
    collect(where, requested)
    if not requested:
        return {}

    present = _corpus_schema(corpus)[1]

    uncovered: dict[str, list] = {}
    for field, wanted in requested.items():
        missing = sorted(wanted - present.get(field, set()))
        # Only a filter whose values are ENTIRELY outside our coverage is a routing error.
        # A mixed filter (e.g. course + review) still has something we can legitimately serve.
        if missing and len(missing) == len(wanted):
            uncovered[field] = missing
    return uncovered


_CURRENT_TERM: dict[str, str | None] = {}


def current_academic_term() -> str | None:
    """The running academic term: the latest official schedule snapshot (data/schedule/latest.json)."""
    if "term" not in _CURRENT_TERM:
        term = None
        try:
            from retrieval_lab.corpus import DATA_DIR

            latest = DATA_DIR / "schedule" / "latest.json"
            if latest.exists():
                term = str(json.loads(latest.read_text(encoding="utf-8")).get("term") or "") or None
        except Exception as exc:  # labelling only; never blocks retrieval
            logger.warning("lab_retriever: current term unavailable (%s)", exc)
        _CURRENT_TERM["term"] = term
    return _CURRENT_TERM["term"]


def _to_document(chunk, score: float, retriever: str) -> Document:
    """Preserve every metadata field the answer generator and citation layer rely on.

    Syllabus chunks also carry which academic term they document. A syllabus of an earlier
    term (the newest one available for that course) is prefixed with that term, so the answer
    can say "the Spring 2025-2026 syllabus" instead of presenting it as this term's.
    """
    from retrieval_lab.syllabus_terms import evidence_label, is_syllabus

    meta = dict(chunk.meta)
    meta.setdefault("chunk_id", chunk.chunk_id)
    meta.setdefault("source", chunk.source_document or chunk.meta.get("source", ""))
    meta["_retriever"] = retriever
    meta["_score"] = float(score)
    text = chunk.text
    if is_syllabus(meta):
        current = current_academic_term()
        meta.update(evidence_label(meta, current))
        if current and not meta["syllabus_is_current_term"]:
            text = (f"[Syllabus of {meta['syllabus_term_label']} ({meta['syllabus_term']}); "
                    f"not the current term's syllabus.] " + text)
    return Document(page_content=text, metadata=meta)


def lab_search(
    query: str,
    *,
    top_k: int = 10,
    metadata_filter: dict[str, Any] | None = None,
    candidate_depth: int = 200,
    use_metadata_boost: bool = True,
    rerank: str | None = None,
) -> list[Document]:
    """Rank with the benchmarked BM25F + metadata-boost pipeline.

    `metadata_filter` is the same Chroma `where` the profile-aware policy produces; it is
    applied as a hard scope (the student's program/term), exactly as the Chroma path does,
    so switching retriever never widens the corpus beyond what the policy allows.
    """
    state = get_state()
    corpus = state["corpus"]

    # A blank/zero-token query must return nothing. BM25F naturally returns [] (no query terms),
    # but a dense encoder happily embeds the empty string and hands back its nearest
    # neighbours, which would surface arbitrary curriculum rows as if they were evidence.
    tokens = state["tokenize"](query)
    if not tokens:
        return []

    depth = max(candidate_depth, top_k)
    allowed = _allowed_indices(corpus, metadata_filter)
    if allowed is not None and not allowed:
        # An empty scope has two very different causes and they must not be conflated:
        #
        #  * every field in the filter is a key the corpus actually has, and simply no chunk
        #    matches (e.g. a curriculum we do not hold). Returning [] is correct - the caller
        #    surfaces a data-unavailable message.
        #  * the filter references a field the corpus does not carry at all. Then [] is a lie:
        #    the evidence exists, we just cannot see it. Raising hands the request to the
        #    caller's fallback ladder instead of silently answering from no context, which is
        #    exactly the silent downgrade this module promises never to do.
        unknown = _unknown_filter_keys(corpus, metadata_filter)
        if unknown:
            raise RuntimeError(
                f"metadata filter references field(s) absent from the retrieval_lab corpus: "
                f"{sorted(unknown)}; filter={metadata_filter}"
            )
        uncovered = _uncovered_filter_values(corpus, metadata_filter)
        if uncovered:
            raise RuntimeError(
                f"retrieval_lab does not index {uncovered}; this corpus (reviews / exams / "
                f"uploaded documents) lives only in Chroma. Routing error - falling back. "
                f"filter={metadata_filter}"
            )
        logger.info("lab_retriever: metadata filter %s matched no chunks", metadata_filter)
        return []

    # BM25F (+ dense, RRF-fused) -> soft metadata boost, via the benchmarked pipeline.
    fs = state["first_stage"]
    cfg = fs.cfg if use_metadata_boost else fs.cfg.with_(metadata_boost=False)
    from retrieval_lab.pipeline import combine

    ranking = combine(cfg, fs.arms(query, allowed, depth), corpus, fs.lexicon, depth)
    retriever_name = "hybrid_bm25f_" + cfg.dense_key if cfg.dense_key else "bm25f"
    if cfg.expansion != "none":
        retriever_name += f"_qx{cfg.expansion}"
    if cfg.metadata_boost:
        retriever_name += "_meta"

    mode = (rerank or RERANK_MODE).strip().lower()
    reranker = _get_reranker(state, mode)
    if reranker is not None and ranking:
        # Rerank only the shallow head, then keep the untouched tail behind it. The reranked
        # window is what the benchmark measured; splicing the tail back means a reranker can
        # never shorten the result, so Hit@10 is preserved exactly as measured.
        head = ranking[:RERANK_DEPTH]
        tail = ranking[RERANK_DEPTH:]
        pipeline_progress.stage(pipeline_progress.RANK)
        try:
            reordered = reranker.rerank(query, [c for c, _ in head], head)
            if {c for c, _ in reordered} == {c for c, _ in head}:
                ranking = list(reordered) + tail
                retriever_name += f"+{mode}"
            else:
                logger.error("lab_retriever: %s did not return a permutation; keeping the "
                             "first-stage order", mode)
        except Exception as exc:
            logger.error("lab_retriever: reranking failed (%s: %s); returning the first-stage "
                         "order unchanged", type(exc).__name__, exc)

    by_id = corpus.by_id
    return [
        _to_document(by_id[cid], score, retriever_name)
        for cid, score in ranking[:top_k]
        if cid in by_id
    ]
