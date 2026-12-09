from __future__ import annotations

"""
The first-stage retrieval pipeline, as ONE implementation shared by the benchmark and the app.

`modules/lab_retriever.py` (production) and `evaluation/run_retrieval_v2.py` (benchmark) both
call `FirstStage.search` / `combine`, so a configuration that was measured is byte-for-byte the
configuration that ships; nothing is re-implemented on either side.

Stages, in order:
  1. query variants         expansion.variants (none | rewrite | multi), deterministic
  2. arms                   BM25F per variant (+ dense per variant), each pre-filtered to the
                            caller's metadata scope (the profile-aware `where`)
  3. fusion                 one arm -> its own scores; several arms -> weighted RRF
                            (scores of different retrievers are never added directly)
  4. metadata boost         fusion.apply_metadata_boost on the fused list (soft, bounded)
  5. syllabus term policy   syllabus_terms.apply_term_policy (optional): one term per course,
                            the newest one unless the question names a term

With `dense_key=None`, `expansion="none"` and `metadata_boost=True` this reproduces the
previous `bm25f_meta` path exactly (BM25F scores -> boost); with `dense_key="e5_small"` it
reproduces the previous `hybrid_meta` (RRF k=60 over BM25F + E5 at depth 200 -> boost).
"""

import time
from dataclasses import dataclass, field, replace
from typing import Any, Sequence

from .corpus import Corpus
from .expansion import build_alias_lexicon, variants
from .fusion import (
    apply_metadata_boost,
    build_program_lexicon,
    collapse_course_duplicates,
    extract_query_metadata,
    reciprocal_rank_fusion,
    structural_lexicon,
)
from .sparse import BM25FIndex
from .syllabus_terms import apply_term_policy
from .text import tokenize_v2

Ranking = list[tuple[str, float]]


@dataclass(frozen=True)
class FirstStageConfig:
    name: str = "bm25f_meta"
    sparse: bool = True
    dense_key: str | None = None
    rrf_k: int = 60
    sparse_weight: float = 1.0
    dense_weight: float = 1.0
    candidate_depth: int = 200
    metadata_boost: bool = True
    expansion: str = "none"
    # "source_aware" (default), "source_aware_v3", "structural_v4" or "legacy": the record-type
    # policy of the metadata boost. "legacy" exists only to re-score the previously deployed
    # incumbent.
    record_policy: str = "source_aware"
    # Keep only one academic term of syllabus evidence per course (newest, or the term the
    # question names). Off by default so every earlier measured configuration is reproduced.
    syllabus_term_policy: bool = False
    # Bonus (in RRF-score units of the ranking's span) for a chunk whose course_id equals a course
    # code named in the question. 1.0 = the measured v2 default; other values are v3 candidates.
    course_boost: float = 1.0
    # >0: for a question naming a course code, keep at most this many requirement-pool rows of that
    # course in place; further copies (other programmes / catalog years) move behind the rest.
    course_dedup: int = 0

    def with_(self, **kw: Any) -> "FirstStageConfig":
        return replace(self, **kw)


@dataclass
class Arms:
    """Per-variant component rankings for one query under one scope."""

    sparse: list[Ranking] = field(default_factory=list)
    dense: list[Ranking] = field(default_factory=list)
    meta_query: str = ""
    timings_ms: dict[str, float] = field(default_factory=dict)


def combine(cfg: FirstStageConfig, arms: Arms, corpus: Corpus, lexicon: dict[str, str],
            depth: int | None = None) -> Ranking:
    """Fuse arm rankings and apply the metadata policy. Pure function of its inputs."""
    depth = depth or cfg.candidate_depth
    lists: list[Ranking] = []
    weights: list[float] = []
    if cfg.sparse:
        lists += arms.sparse
        weights += [cfg.sparse_weight] * len(arms.sparse)
    if cfg.dense_key:
        lists += arms.dense
        weights += [cfg.dense_weight] * len(arms.dense)
    lists_nonempty = [(r, w) for r, w in zip(lists, weights)]
    if not lists_nonempty:
        return []
    if len(lists_nonempty) == 1:
        ranking = list(lists_nonempty[0][0])[:depth]
    else:
        ranking = reciprocal_rank_fusion([r for r, _ in lists_nonempty], k=cfg.rrf_k,
                                         weights=[w for _, w in lists_nonempty], top=depth)
    if cfg.metadata_boost and ranking:
        structural = structural_lexicon(corpus) if cfg.record_policy == "structural_v4" else None
        meta = extract_query_metadata(arms.meta_query, lexicon, record_policy=cfg.record_policy,
                                      structural=structural)
        ranking = apply_metadata_boost(ranking, corpus, meta, top=depth, course_boost=cfg.course_boost)
        if cfg.course_dedup:
            ranking = collapse_course_duplicates(ranking, corpus, meta.course_codes, cfg.course_dedup)
    if cfg.syllabus_term_policy and ranking:
        ranking = apply_term_policy(ranking, corpus, arms.meta_query)
    return ranking


class FirstStage:
    """Builds once per process; `search` is the request-time entry point."""

    def __init__(self, corpus: Corpus, cfg: FirstStageConfig, *, bm25f: BM25FIndex | None = None,
                 dense: Any = None, lexicon: dict[str, str] | None = None,
                 aliases: dict[str, str] | None = None) -> None:
        self.corpus = corpus
        self.cfg = cfg
        self.bm25f = bm25f if bm25f is not None else BM25FIndex(corpus, tokenizer=tokenize_v2)
        self.dense = dense
        self.lexicon = lexicon if lexicon is not None else build_program_lexicon(corpus)
        self.aliases = aliases if aliases is not None else build_alias_lexicon(corpus.program_names)
        if cfg.dense_key and dense is None:
            raise ValueError(f"config {cfg.name} needs dense index {cfg.dense_key!r}")

    def arms(self, query: str, allowed: set[int] | None, depth: int | None = None) -> Arms:
        depth = depth or self.cfg.candidate_depth
        texts, meta_query = variants(query, self.cfg.expansion, self.aliases)
        out = Arms(meta_query=meta_query)
        t0 = time.perf_counter()
        if self.cfg.sparse:
            for t in texts:
                hits = self.bm25f.search(tokenize_v2(t), top=depth, allowed=allowed)
                out.sparse.append([(h.chunk_id, h.score) for h in hits])
        t1 = time.perf_counter()
        if self.cfg.dense_key and self.dense is not None:
            vecs = self.dense.encode_queries(texts)
            for v in vecs:
                out.dense.append(self.dense.search_vector(v, top=depth, allowed=allowed))
        t2 = time.perf_counter()
        out.timings_ms = {"sparse": (t1 - t0) * 1000.0, "dense": (t2 - t1) * 1000.0}
        return out

    def search(self, query: str, *, top: int, allowed: set[int] | None = None) -> Ranking:
        depth = max(self.cfg.candidate_depth, top)
        return combine(self.cfg, self.arms(query, allowed, depth), self.corpus, self.lexicon, depth)[:top]

    @property
    def label(self) -> str:
        parts = ["bm25f" if self.cfg.sparse else ""]
        if self.cfg.dense_key:
            parts.append(self.cfg.dense_key)
        name = "_".join(p for p in parts if p) or "none"
        if self.cfg.expansion != "none":
            name += f"_qx{self.cfg.expansion}"
        if self.cfg.metadata_boost:
            name += "_meta"
        if self.cfg.syllabus_term_policy:
            name += "_termpolicy"
        return name


def rank_ids(ranking: Sequence[tuple[str, float]]) -> list[str]:
    return [cid for cid, _ in ranking]
