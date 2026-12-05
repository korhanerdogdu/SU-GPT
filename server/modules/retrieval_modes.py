from __future__ import annotations

"""
Selectable retrieval modes (CLAUDE.md Section 3).

The advising pipeline already runs one fixed path: structured `get` + dense Chroma search +
BM25 over the same scoped subset, fused in `catalog_retriever`, then CrossEncoder rerank.
That path is excellent for the product but useless for the CS 455 evaluation, which has to
report what each component *contributes*. You cannot measure a component you cannot switch off.

So this module does not reimplement retrieval. It exposes the existing retrievers as five
comparable configurations:

    llm_only       no retrieval at all (baseline; will hallucinate course facts, that's the point)
    bm25           lexical only (the shipped BM25 - the benchmark's mandatory baseline)
    dense          vector only
    hybrid         lexical + vector fused, no reranking
    hybrid_rerank  hybrid_meta with a cross-encoder second stage forced on (retrieval_lab.rerank,
                   the reranker the benchmark scored); see docs/retrieval_benchmark_202612.md
    hybrid_meta    BM25F (+ dense, RRF) + source-aware metadata/record-type boosts, then the
                   configured second stage (ADVISU_RERANK; default the source-gated
                   cross-encoder) - the benchmarked pipeline and the current default

Scoping invariant: every RAG mode receives the SAME `metadata_filter` that the profile-aware
retrieval policy produced. Ablating the retriever must never widen the corpus, or the numbers
would be measuring a different (and unsafe) system than the one that ships.
"""

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from langchain_core.documents import Document

from modules import pipeline_progress
from modules.config import (
    BM25_TOP_K,
    DEFAULT_RETRIEVAL_MODE,
    DENSE_TOP_K,
    ENABLE_RERANKING,
    RETRIEVAL_CANDIDATE_K,
)

RETRIEVAL_MODES: tuple[str, ...] = (
    "llm_only", "bm25", "dense", "hybrid", "hybrid_rerank", "hybrid_meta",
)
SUPPORTED_MODES = RETRIEVAL_MODES
RAG_MODES: tuple[str, ...] = tuple(m for m in RETRIEVAL_MODES if m != "llm_only")
# One default, owned by config (DEFAULT_RETRIEVAL_MODE). This used to be a second, different
# literal ("hybrid_rerank"), so an unknown mode silently fell back to another pipeline than
# the one the product serves.
DEFAULT_MODE = DEFAULT_RETRIEVAL_MODE if DEFAULT_RETRIEVAL_MODE in RETRIEVAL_MODES else "hybrid_meta"

# Second stage. `hybrid_meta` uses ADVISU_RERANK (lab_retriever.RERANK_MODE, default = the v2
# Rule B winner `gated_fuse_mmarco_l12`); `hybrid_rerank` forces a reranker even when
# ADVISU_RERANK=off, using the measured default below. ENABLE_RERANKING=false turns the second
# stage off for both modes.
HYBRID_RERANK_DEFAULT = "gated_fuse_mmarco_l12"

LLM_ONLY_WARNING = (
    "LLM-only mode does not use retrieved course documents and may hallucinate "
    "course-specific facts."
)


@dataclass
class RetrievalOutcome:
    """Normalized result of one retrieval, whatever the mode."""

    mode: str
    documents: list[Document] = field(default_factory=list)
    candidate_count: int = 0
    retrieval_ms: float = 0.0
    rerank_ms: float = 0.0
    reranked: bool = False

    @property
    def used_retrieval(self) -> bool:
        return self.mode != "llm_only"


def normalize_mode(value: str | None) -> str:
    """Map user input to a supported mode. Unknown/empty values fall back to the default."""
    candidate = (value or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "llm": "llm_only",
        "llmonly": "llm_only",
        "baseline": "llm_only",
        "lexical": "bm25",
        "vector": "dense",
        "semantic": "dense",
        "hybrid_reranked": "hybrid_rerank",
        "hybrid_cross_encoder": "hybrid_rerank",
    }
    candidate = aliases.get(candidate, candidate)
    return candidate if candidate in RETRIEVAL_MODES else DEFAULT_MODE


def _tag(docs: Sequence[Document], retriever: str) -> list[Document]:
    """Give every result the same shape: metadata carries `_retriever` and `_score`."""
    tagged: list[Document] = []
    for doc in docs:
        meta = dict(doc.metadata or {})
        meta.setdefault("_retriever", retriever)
        if "_score" not in meta:
            meta["_score"] = float(meta.get("_bm25") or 0.0)
        tagged.append(Document(page_content=doc.page_content, metadata=meta))
    return tagged


def _dense_search(vectorstore: Any, query: str, k: int, where: dict[str, Any] | None) -> list[Document]:
    """Vector-only search. Uses scored search when the store supports it so `_score` is real."""
    kwargs: dict[str, Any] = {"k": max(k, 1)}
    if where:
        kwargs["filter"] = where
    try:
        scored = vectorstore.similarity_search_with_score(query, **kwargs)
        docs: list[Document] = []
        for doc, score in scored:
            meta = dict(doc.metadata or {})
            meta["_retriever"] = "dense"
            # Chroma returns a distance (lower is better); expose similarity so higher is better.
            meta["_distance"] = float(score)
            meta["_score"] = 1.0 / (1.0 + float(score))
            docs.append(Document(page_content=doc.page_content, metadata=meta))
        return docs
    except Exception:
        # Older/stub vector stores may not implement the scored variant.
        return _tag(vectorstore.similarity_search(query, **kwargs), "dense")


def _bm25_search(vectorstore: Any, query: str, k: int, where: dict[str, Any] | None) -> list[Document]:
    from modules.bm25_retriever import annotate_bm25

    docs = annotate_bm25(vectorstore, query, where, top=max(k, 1), require_narrowing=False)
    return _tag(docs, "bm25")


def retrieve(
    mode: str,
    *,
    vectorstore: Any,
    query: str,
    top_k: int,
    candidate_k: int,
    metadata_filter: dict[str, Any] | None = None,
    hybrid_search: Callable[[], list[Document]] | None = None,
) -> RetrievalOutcome:
    """Run one retrieval configuration.

    `hybrid_search` is the caller's existing fused path (catalog_retriever, already scoped and
    possibly multi-search). It is injected rather than rebuilt here so hybrid modes keep the
    exact production behaviour, including route-based multi-search.
    """
    mode = normalize_mode(mode)
    top_k = max(int(top_k or 1), 1)
    candidate_k = max(int(candidate_k or top_k), top_k)

    if mode == "llm_only":
        return RetrievalOutcome(mode=mode)

    pipeline_progress.stage(pipeline_progress.SEARCH)
    started = time.perf_counter()
    reranked = False
    if mode in ("hybrid_meta", "hybrid_rerank"):
        # The benchmarked first stage (docs/retrieval_benchmark_202612.md): field-weighted BM25F
        # (+ dense, RRF) with the source-aware metadata boost, through modules.lab_retriever,
        # which calls the SAME retrieval_lab.pipeline code the benchmark scored. For
        # `hybrid_rerank` the lab cross-encoder reorders the head inside lab_search; the legacy
        # modules.reranker (ms-marco-MiniLM over Chroma output) was retired because it was
        # measured to destroy Hit@10 on this corpus (docs/reranking_benchmark_report.md).
        #
        # If the lab index cannot be built the request must still be answered, so we fall back to
        # the Chroma hybrid path - but loudly. A silent downgrade would leave the app serving
        # a weaker retriever than the one it reports using.
        rerank_mode = "off"
        if ENABLE_RERANKING:
            from modules import lab_retriever

            rerank_mode = lab_retriever.RERANK_MODE
            if mode == "hybrid_rerank" and rerank_mode == "off":
                rerank_mode = HYBRID_RERANK_DEFAULT
        try:
            from modules.lab_retriever import lab_search

            candidates = lab_search(
                query, top_k=max(candidate_k, top_k), metadata_filter=metadata_filter,
                rerank=rerank_mode,
            )
            # lab_search tags the retriever name only when the reorder actually happened.
            reranked = rerank_mode != "off" and bool(candidates) and str(
                (candidates[0].metadata or {}).get("_retriever", "")
            ).endswith(f"+{rerank_mode}")
        except Exception as exc:
            from logger import logger

            logger.error(
                "retrieval_modes: %s unavailable (%s: %s); falling back to the Chroma "
                "hybrid path for this request", mode, type(exc).__name__, exc,
            )
            candidates = list(hybrid_search()) if hybrid_search else _dense_search(
                vectorstore, query, candidate_k, metadata_filter
            )
            candidates = _tag(candidates, "hybrid_fallback")
    elif mode == "dense":
        candidates = _dense_search(vectorstore, query, max(candidate_k, DENSE_TOP_K), metadata_filter)
    elif mode == "bm25":
        candidates = _bm25_search(vectorstore, query, max(candidate_k, BM25_TOP_K), metadata_filter)
    else:  # hybrid (the Chroma catalog_retriever path)
        candidates = list(hybrid_search()) if hybrid_search else _dense_search(
            vectorstore, query, candidate_k, metadata_filter
        )
        candidates = _tag(candidates, "hybrid")
    retrieval_ms = (time.perf_counter() - started) * 1000.0

    outcome = RetrievalOutcome(
        mode=mode,
        candidate_count=len(candidates),
        retrieval_ms=round(retrieval_ms, 2),
    )

    # Every mode keeps its own ordering (hybrid_rerank was reranked inside lab_search); cut to
    # the context budget.
    outcome.documents = candidates[:top_k]
    outcome.reranked = reranked

    return outcome


def run_retrieval_mode(
    mode: str,
    query: str,
    vectorstore: Any,
    *,
    top_k: int,
    metadata_filter: dict[str, Any] | None = None,
    candidate_k: int = RETRIEVAL_CANDIDATE_K,
    hybrid_search: Callable[[], list[Document]] | None = None,
) -> dict[str, Any]:
    """Serialize the current dispatcher for legacy evaluation scripts."""
    outcome = retrieve(
        mode,
        vectorstore=vectorstore,
        query=query,
        top_k=top_k,
        candidate_k=candidate_k,
        metadata_filter=metadata_filter,
        hybrid_search=hybrid_search,
    )
    results: list[dict[str, Any]] = []
    for rank, doc in enumerate(outcome.documents, start=1):
        metadata = dict(doc.metadata or {})
        results.append({
            "rank": rank,
            "text": doc.page_content,
            "metadata": metadata,
            "chunk_id": metadata.get("chunk_id") or metadata.get("chunkId"),
            "retriever": metadata.get("_retriever"),
            "score": metadata.get("_score"),
            "rrf_score": metadata.get("_rrf_score"),
            "rerank_score": metadata.get("_rerank_score"),
        })
    return {
        "mode": outcome.mode,
        "results": results,
        "context_documents": list(outcome.documents),
        "candidate_count": outcome.candidate_count,
        "reranked": outcome.reranked,
        "timings_ms": {
            "retrieval_ms": outcome.retrieval_ms,
            "rerank_ms": outcome.rerank_ms,
        },
    }
