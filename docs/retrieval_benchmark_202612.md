# adviSU retrieval benchmark v2 (2026-12): first stage, reranking, prose chunking

**Date:** 2026-12-05 · **Branch:** `feat/redesign-mobile-devguide` · **Protocol:**
[`docs/retrieval_v2_preregistration.md`](retrieval_v2_preregistration.md) (frozen; addendum
entries 1–2 written before any test-split number; sha256 at test time
`1d2d4c6cba1fad23023dff58468ea609468abfef25ca8322080ee8c0bf9ad14a`, recorded in every test
manifest) · **Corpus:** `1b27093912e7a481` (38,061 chunks) · **Hardware:** Apple M2, 8 GB,
CPU + MPS, torch 2.15.0, shared with another agent's work · **Runs:** `outputs/retrieval_v2/`

History: v1 (July, corpus `9918ab2b1f34ebe9`) is reported in
[`retrieval_benchmark_report.md`](retrieval_benchmark_report.md) and
[`reranking_benchmark_report.md`](reranking_benchmark_report.md). v1 stays frozen and is used
here only as a regression check (section 9).

## 1. Executive result

| Decision | Outcome |
|---|---|
| **Rule A (first stage)** | **Replace the incumbent.** Winner `hybrid_e5_small_meta_k10_w11_qxrewrite`: BM25F + multilingual-e5-small, RRF k = 10, equal weights, deterministic query rewrite, source-aware metadata boost. Test Hit@5 **0.888 vs 0.781** (+0.107, 95% CI [+0.089, +0.124], p = 0.0001), nDCG@10 0.842 vs 0.715 (+0.127 [+0.110, +0.143]), warm p95 135 ms. All five conditions pass; it beats the other two qualifiers on Hit@5 with CIs excluding 0. |
| **Rule B (reranking)** | **Enable by default** `gated_fuse_mmarco_l12`, depth 10: the multilingual mmarco-mMiniLMv2-L12 cross-encoder, RRF-fused with the first-stage order, run only on syllabus / suggested-plan questions. Test Hit@1 **0.800 vs 0.788** (+0.012, CI [+0.003, +0.021], p 0.019), Hit@5 0.893 vs 0.888, MRR@10 +0.010 [+0.004, +0.015], no slice loss, rerank p95 140 ms, first stage + rerank p95 168 ms. Both finalists pass; depth 10 chosen (quality tied, half the latency). |
| **Rule C (syllabus chunking)** | **Keep the shipped chunker.** Finalist `fixed_600_o15` on the test syllabus slice (n = 478): Hit@5 −0.008 [−0.025, +0.008], Hit@1 −0.040 [−0.075, −0.006], MRR@10 −0.026 [−0.050, −0.003]; fails the Hit@5 ≥ 0 condition. |
| v1 regression | `metadata_bm25f` on the frozen v1 test split: Recall@10 **0.9118** = the 91.18% baseline; Recall@1 0.7816 (was 0.7715). No regression. |
| Production query view | The intent-suffixed query `/ask` currently hands to retrieval costs the winner 7.2 points of Hit@1 and 2.3 of Hit@5 on test. Recommended (not applied: `server/main.py` is owned by concurrent work): pass the raw question to the lab retriever. |

The single largest effect is not a model: making the metadata boost **source-aware** (entry 1 of
the addendum) is worth +8.2 points of test Hit@5 on its own (`bm25f_meta` vs
`bm25f_meta_legacy`); dense fusion and the query rewrite add a further +2.4 together.

## 2. Question

Which retrieval stack should serve the profile-scoped evidence for adviSU answers now that the
corpus holds four sources (degree requirements, minors, suggested programmes, official
syllabi), and does a cross-encoder or a different prose chunking improve what the generator
sees? The generator receives the top `RERANK_TOP_K` = 6 documents, so the primary metric is
**Hit@5** under the production scope.

## 3. Corpus and fingerprint

`retrieval_lab.corpus.load_corpus()` — the same loader production uses — fingerprint
`1b27093912e7a481`, 38,061 chunks: structured JSONL rows for degree requirements (11 programmes,
several catalog terms), minors, 967 suggested-programme rows, and 661 prose chunks of the
official syllabi for term 202502. Structured rows are never re-chunked. The dense cache
`outputs/retrieval_cache/e5_small__1b27093912e7a481.npy` (58 MB, 384-d, cold build 461 s on CPU,
sha256 `4bee7fa9…69d6e8`) matches this fingerprint; its build manifest is committed.

## 4. Benchmark construction and leakage control

`data/benchmark/retrieval_v2_{train,dev,test}.jsonl`, built by
`server/evaluation/build_retrieval_benchmark_v2.py` (seed 20261205; digests in
`retrieval_v2_meta.json`, re-verified before scoring).

| Split | n | curriculum | minor | suggested | syllabus | TR | held-out template | hard negative | multi-evidence |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| train | 694 | 309 | 62 | 99 | 224 | 247 | 0 | 98 | 136 |
| dev | 676 | 308 | 59 | 99 | 210 | 218 | 0 | 91 | 100 |
| test | 1,408 | 615 | 117 | 198 | 478 | 472 | 713 | 242 | 236 |

- **Gold from the corpus, not a model:** every item is rendered from real rows; gold ids come
  from deterministic predicates and are verified. Syllabus items also carry a document-level gold
  (CRN + evidence anchor) so any re-chunking can re-derive chunk gold.
- **Split by gold-chunk connected component** (no chunk is gold in two splits); components
  touching v1 train/dev gold are barred from v2 test.
- **Template hold-out:** half of test (713 items) uses phrasings that never occur in train/dev.
- **Scoping:** each item carries `scope_policy` =
  `retrieval_policy.build_metadata_filter(intent, profile)` (primary) and `scope_none` (stress);
  every system receives the identical pre-filter.
- **Selection on dev only;** train unused; test scored once for the named finalists and
  references (section 12 lists every test run).

## 5. Systems

All first-stage systems are `retrieval_lab.pipeline.FirstStageConfig`s scored through
`pipeline.combine`, the function `modules/lab_retriever.py` calls in production, on component
rankings computed once and shared, so two systems differ only in the choice under test.

| Name | Composition |
|---|---|
| `bm25` | BM25, Turkish-safe tokenizer (reference) |
| `dense_e5_small` | multilingual-e5-small cosine (reference) |
| `bm25f` | field-weighted BM25F (course code, title, programme, term, category, body) |
| `bm25f_meta_legacy` | **incumbent** — BM25F + the July source-blind record-type boost (what production served) |
| `hybrid_e5_small_meta_legacy` | the July code default (RRF k = 60 + legacy boost) |
| `bm25f_meta`, `hybrid_e5_small_meta` | the same with the source-aware boost |
| `*_qxrewrite` / `*_qxmulti` | deterministic expansion (TR→EN glossary, term-label → term code, programme aliases) as one rewritten query / as RRF of original + rewrite |
| `hybrid_e5_small_meta_k{K}_w{S}{D}` | RRF k ∈ {10, 30, 60, 100}, sparse:dense weights ∈ {1:1, 2:1, 1:2} |

Rerankers (Rule B) reorder a frozen top-20 pool: `mmarco_l12` (cross-encoder
mmarco-mMiniLMv2-L12-H384, fp32, MPS), `_int8` (dynamic int8, CPU), `fuse_*` (RRF k = 60 with the
first-stage order), `gated_*` (applied only when `fusion.source_cue` detects explicit syllabus or
suggested-plan vocabulary), at depth 10 or 20 with the tail kept.

## 6. Metrics and statistics

Hit@k (any gold in top k; = the legacy "Recall@k" column), Recall@k (fraction of the gold set),
MRR@10, binary nDCG@10, Hit@1. Paired bootstrap over queries (10,000 resamples, seed 20261205,
percentile 95% CI) and two-sided paired sign-flip permutation p (10,000). Latency: warm,
in-process, one query at a time, `scope_policy`, production device resolution (MPS for e5 query
encoding), seeded 200-item test sample (first stage) / 100-item sample (reranking).

## 7. Results

### 7.1 Dev exploration (n = 676, `scope_policy`)

| System | Hit@1 | Hit@5 | Hit@10 | MRR@10 | nDCG@10 | Hit@5 scope_none |
|---|---:|---:|---:|---:|---:|---:|
| bm25 (reference) | 0.454 | 0.592 | 0.688 | 0.520 | 0.556 | 0.488 |
| dense_e5_small (reference) | 0.330 | 0.538 | 0.635 | 0.420 | 0.467 | 0.451 |
| bm25f | 0.720 | 0.803 | 0.837 | 0.754 | 0.776 | 0.751 |
| hybrid_e5_small (no boost) | 0.604 | 0.784 | 0.849 | 0.681 | 0.717 | 0.734 |
| bm25f_meta, legacy boost (incumbent) | 0.676 | 0.834 | 0.873 | 0.726 | 0.759 | 0.664 |
| hybrid_e5_small_meta, legacy boost (July code default) | 0.675 | 0.855 | 0.895 | 0.739 | 0.771 | 0.692 |
| bm25f_meta (source-aware) | 0.805 | 0.907 | 0.926 | 0.844 | 0.862 | 0.888 |
| bm25f_meta_qxrewrite | 0.824 | 0.917 | 0.933 | 0.859 | 0.875 | 0.896 |
| bm25f_meta_qxmulti | 0.822 | 0.917 | 0.933 | 0.857 | 0.874 | 0.896 |
| hybrid_e5_small_meta (k60, 1:1) | 0.797 | 0.935 | 0.957 | 0.853 | 0.874 | 0.904 |
| hybrid ... k10 w11 qxrewrite (finalist 1) | 0.825 | 0.938 | 0.964 | 0.874 | 0.892 | 0.919 |
| hybrid ... k30 w11 qxrewrite (finalist 2) | 0.818 | 0.942 | 0.956 | 0.868 | 0.887 | 0.922 |

RRF k × weights × expansion (source-aware boost), cells = Hit@5 / Hit@1:

| k | weights s:d | qx none | qx rewrite | qx multi |
|---:|---|---:|---:|---:|
| 10 | 1:1 | 0.935 / 0.802 | 0.938 / 0.825 | 0.938 / 0.815 |
| 10 | 2:1 | 0.926 / 0.808 | 0.932 / 0.831 | 0.930 / 0.825 |
| 10 | 1:2 | 0.930 / 0.775 | 0.939 / 0.797 | 0.936 / 0.794 |
| 30 | 1:1 | 0.938 / 0.794 | 0.942 / 0.818 | 0.936 / 0.815 |
| 30 | 2:1 | 0.926 / 0.803 | 0.929 / 0.830 | 0.928 / 0.818 |
| 30 | 1:2 | 0.932 / 0.772 | 0.935 / 0.794 | 0.932 / 0.793 |
| 60 | 1:1 | 0.935 / 0.797 | 0.936 / 0.820 | 0.936 / 0.812 |
| 60 | 2:1 | 0.929 / 0.803 | 0.932 / 0.828 | 0.930 / 0.817 |
| 60 | 1:2 | 0.929 / 0.768 | 0.929 / 0.788 | 0.930 / 0.791 |
| 100 | 1:1 | 0.933 / 0.794 | 0.936 / 0.815 | 0.936 / 0.808 |
| 100 | 2:1 | 0.923 / 0.803 | 0.928 / 0.828 | 0.928 / 0.815 |
| 100 | 1:2 | 0.930 / 0.771 | 0.929 / 0.791 | 0.932 / 0.791 |

Readings: dense fusion helps only once the boost is source-aware; k matters little in Hit@5
(0.929–0.942) and k = 10–30 is best on Hit@1; up-weighting dense (1:2) costs ~3 points of Hit@1
everywhere; the rewrite is a small, consistent gain (+1–2 Hit@1) and multi-query RRF is never
better than the single rewrite.

### 7.2 Test (n = 1,408) — finalists and references, scored once

| System | Hit@1 | Hit@5 | Hit@10 | Recall@10 | MRR@10 | nDCG@10 | Hit@5 Δ vs incumbent [95% CI] | Hit@5 scope_none |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| `bm25` | 0.449 | 0.611 | 0.700 | 0.683 | 0.520 | 0.554 | -0.170 [-0.197, -0.144] | 0.495 |
| `dense_e5_small` | 0.322 | 0.539 | 0.629 | 0.610 | 0.416 | 0.458 | -0.242 [-0.276, -0.209] | 0.480 |
| `bm25f` | 0.758 | 0.821 | 0.844 | 0.837 | 0.785 | 0.797 | +0.040 [+0.023, +0.056] | 0.781 |
| `hybrid_e5_small` | 0.614 | 0.795 | 0.862 | 0.845 | 0.690 | 0.722 | +0.013 [-0.010, +0.038] | 0.766 |
| `bm25f_meta_legacy` | 0.641 | 0.781 | 0.814 | 0.809 | 0.687 | 0.715 | — | 0.589 |
| `hybrid_e5_small_meta_legacy` | 0.619 | 0.783 | 0.828 | 0.817 | 0.678 | 0.707 | +0.002 [-0.011, +0.016] | 0.612 |
| `bm25f_meta` | 0.771 | 0.864 | 0.879 | 0.873 | 0.810 | 0.825 | +0.082 [+0.068, +0.097] | 0.856 |
| `hybrid_e5_small_meta` | 0.750 | 0.874 | 0.894 | 0.884 | 0.801 | 0.818 | +0.092 [+0.075, +0.110] | 0.870 |
| `bm25f_meta_qxrewrite` | 0.795 | 0.871 | 0.886 | 0.880 | 0.826 | 0.838 | +0.089 [+0.075, +0.105] | 0.865 |
| `hybrid_e5_small_meta_k10_w11_qxrewrite` | 0.788 | 0.888 | 0.906 | 0.899 | 0.829 | 0.842 | +0.107 [+0.089, +0.124] | 0.884 |
| `hybrid_e5_small_meta_k30_w11_qxrewrite` | 0.774 | 0.879 | 0.898 | 0.889 | 0.819 | 0.832 | +0.098 [+0.081, +0.116] | 0.876 |

Paired statistics vs the incumbent:

scope_policy

| Finalist | Hit@5 Δ [CI] p | nDCG@10 Δ [CI] | MRR@10 Δ [CI] | Hit@1 Δ [CI] | improved/harmed (Hit@5) |
|---|---|---|---|---|---:|
| `bm25f_meta_qxrewrite` | +0.089 [+0.075, +0.105] p=0.0001 | +0.123 [+0.109, +0.138] | +0.139 [+0.123, +0.156] | +0.155 [+0.136, +0.175] | 128/2 |
| `hybrid_e5_small_meta_k10_w11_qxrewrite` | +0.107 [+0.089, +0.124] p=0.0001 | +0.127 [+0.110, +0.143] | +0.142 [+0.123, +0.161] | +0.147 [+0.124, +0.170] | 160/10 |
| `hybrid_e5_small_meta_k30_w11_qxrewrite` | +0.098 [+0.081, +0.116] p=0.0001 | +0.117 [+0.100, +0.134] | +0.131 [+0.112, +0.151] | +0.134 [+0.109, +0.158] | 155/17 |

scope_none

| Finalist | Hit@5 Δ [CI] p | nDCG@10 Δ [CI] | MRR@10 Δ [CI] | Hit@1 Δ [CI] | improved/harmed (Hit@5) |
|---|---|---|---|---|---:|
| `bm25f_meta_qxrewrite` | +0.276 [+0.252, +0.299] p=0.0001 | +0.278 [+0.256, +0.301] | +0.281 [+0.258, +0.303] | +0.283 [+0.259, +0.307] | 390/2 |
| `hybrid_e5_small_meta_k10_w11_qxrewrite` | +0.294 [+0.270, +0.318] p=0.0001 | +0.284 [+0.260, +0.307] | +0.286 [+0.262, +0.311] | +0.277 [+0.250, +0.304] | 423/9 |
| `hybrid_e5_small_meta_k30_w11_qxrewrite` | +0.286 [+0.261, +0.310] p=0.0001 | +0.276 [+0.253, +0.299] | +0.278 [+0.254, +0.302] | +0.267 [+0.240, +0.295] | 418/15 |

### 7.3 Slices (test, `scope_policy`, Hit@5)

| Slice | n | incumbent | bm25f_meta_qxrewrite | k10 qxrewrite | k30 qxrewrite |
|---|---:|---:|---:|---:|---:|
| source:curriculum | 615 | 0.826 | 0.826 | 0.833 | 0.829 |
| source:minor | 117 | 0.778 | 0.786 | 0.838 | 0.838 |
| source:suggested_program | 198 | 0.551 | 0.909 | 0.924 | 0.939 |
| source:syllabus | 478 | 0.820 | 0.933 | 0.956 | 0.929 |
| lang:en | 936 | 0.794 | 0.881 | 0.891 | 0.882 |
| lang:tr | 472 | 0.756 | 0.850 | 0.881 | 0.873 |
| hard_negative | 242 | 1.000 | 1.000 | 1.000 | 0.996 |
| template_heldout | 713 | 0.727 | 0.826 | 0.832 | 0.820 |
| template_shared | 695 | 0.837 | 0.917 | 0.945 | 0.940 |
| multi_evidence | 236 | 0.763 | 0.856 | 0.877 | 0.852 |
| has_course_code | 1039 | 0.822 | 0.895 | 0.895 | 0.894 |

The incumbent's weak spot was suggested programmes (0.551): a course code in "when is CS 201 in
the suggested plan" promoted CS 201's degree-requirement rows. The source-aware boost fixes it
(the winner reaches 0.924). No pre-declared slice loses points; the smallest gains are hard
negatives (already 1.000) and curriculum (+0.7).

### 7.4 Latency (test sample n = 200, warm)

| System | p50 ms | p95 ms | sparse p95 | dense p95 |
|---|---:|---:|---:|---:|
| `bm25f_meta_legacy` | 16.9 | 113.2 | 112.8 | 0.0 |
| `bm25f_meta_qxrewrite` | 20.0 | 117.5 | 116.6 | 0.0 |
| `hybrid_e5_small_meta_k10_w11_qxrewrite` | 37.0 | 135.4 | 117.8 | 16.8 |
| `hybrid_e5_small_meta_k30_w11_qxrewrite` | 35.5 | 134.6 | 118.0 | 16.0 |

Dense query encoding adds ~17 ms at p95; the BM25F arm dominates the tail (large scopes).
Contended machine (another agent's processes resident, swap in use): treat absolute values as
upper-side estimates.

### 7.5 Production query view (secondary, declared in entry 1)

| System | raw Hit@1 | raw Hit@5 | production-view Hit@1 | production-view Hit@5 |
|---|---:|---:|---:|---:|
| `bm25f_meta_legacy` | 0.641 | 0.781 | 0.637 | 0.799 |
| `bm25f_meta_qxrewrite` | 0.795 | 0.871 | 0.741 | 0.858 |
| `hybrid_e5_small_meta_k10_w11_qxrewrite` | 0.788 | 0.888 | 0.716 | 0.865 |
| `hybrid_e5_small_meta_k30_w11_qxrewrite` | 0.774 | 0.879 | 0.710 | 0.856 |

`main._retrieval_query_for_intent` appends intent vocabulary ("… course detail instructor
syllabus schedule …"). That suffix fires the source-aware cues on questions that are not about a
syllabus. It does not change the Rule A winner; it is the reason for the recommendation in
section 10.

## 8. Decisions against the rules

### Rule A — first stage

| Condition | k10 qxrewrite | k30 qxrewrite | bm25f_meta_qxrewrite |
|---|---|---|---|
| A1 Hit@5 Δ > 0, CI excl. 0, p < 0.05 | +0.107 [+0.089, +0.124], p 0.0001 ✔ | +0.098 [+0.081, +0.116] ✔ | +0.089 [+0.075, +0.105] ✔ |
| A2 `scope_none` not significantly worse | +0.294 [+0.270, +0.318] ✔ | +0.286 ✔ | +0.276 ✔ |
| A3 no slice loses > 5 pts Hit@5 | min Δ 0.000 (hard negative, both 1.000) ✔ | min −0.004 (hard negative) ✔ | min 0.000 ✔ |
| A4 p95 ≤ 300 ms | 135 ms ✔ | 135 ms ✔ | 118 ms ✔ |
| A5 cache ≤ 60 min, ≤ 500 MB | 7.7 min, 58 MB ✔ | ✔ | no cache needed ✔ |

Three qualifiers; tie-break on Hit@5: k10 − k30 = +0.0085 [+0.0028, +0.0142] (p 0.008), k10 −
bm25f_meta_qxrewrite = +0.017 [+0.007, +0.027] (p 0.001). Both CIs exclude 0, so
**`hybrid_e5_small_meta_k10_w11_qxrewrite` wins** (`outputs/retrieval_v2/test__final/decisions.json`).

### Rule B — reranking

Dev (n = 676, pools = finalist 1's dev top 20; `outputs/retrieval_v2/rerank_dev__dev_light`):

| Reranker | Hit@1 | Hit@5 | MRR@10 | Hit@10 | Hit@1 Δ [CI] | MRR Δ [CI] | rerank p50/p95 ms | e2e p95 ms |
|---|---:|---:|---:|---:|---|---|---:|---:|
| `identity` | 0.825 | 0.938 | 0.874 | 0.964 | — | — | — | — |
| `metadata_rule@10` | 0.797 | 0.935 | 0.857 | 0.964 | -0.028 [-0.043, -0.015] | -0.017 [-0.028, -0.008] | 1/1 | — |
| `metadata_rule@20` | 0.797 | 0.936 | 0.855 | 0.966 | -0.028 [-0.043, -0.013] | -0.019 [-0.031, -0.009] | 1/2 | — |
| `mmarco_l12@10` | 0.664 | 0.862 | 0.756 | 0.964 | -0.161 [-0.200, -0.123] | -0.118 [-0.146, -0.092] | 67/151 | — |
| `mmarco_l12@20` | 0.629 | 0.814 | 0.711 | 0.892 | -0.197 [-0.237, -0.158] | -0.163 [-0.193, -0.133] | 133/291 | — |
| `fuse_mmarco_l12@10` | 0.762 | 0.933 | 0.832 | 0.964 | -0.064 [-0.093, -0.034] | -0.042 [-0.060, -0.023] | 69/152 | — |
| `fuse_mmarco_l12@20` | 0.757 | 0.905 | 0.822 | 0.956 | -0.068 [-0.099, -0.037] | -0.052 [-0.073, -0.031] | 133/290 | — |
| `gated_mmarco_l12@10` | 0.833 | 0.945 | 0.880 | 0.964 | +0.007 [-0.009, +0.024] | +0.006 [-0.004, +0.017] | 0/134 | — |
| `gated_mmarco_l12@20` | 0.822 | 0.939 | 0.873 | 0.966 | -0.003 [-0.021, +0.015] | -0.001 [-0.013, +0.011] | 0/259 | — |
| `gated_fuse_mmarco_l12@10` | 0.836 | 0.944 | 0.883 | 0.964 | +0.010 [-0.001, +0.022] | +0.009 [+0.002, +0.016] | 0/134 | — |
| `gated_fuse_mmarco_l12@20` | 0.839 | 0.945 | 0.885 | 0.966 | +0.013 [+0.001, +0.027] | +0.011 [+0.003, +0.019] | 0/259 | — |
| `mmarco_l12_int8@10` | 0.565 | 0.852 | 0.688 | 0.964 | -0.260 [-0.302, -0.217] | -0.186 [-0.215, -0.156] | 424/1109 | — |
| `mmarco_l12_int8@20` | 0.522 | 0.781 | 0.631 | 0.886 | -0.303 [-0.345, -0.260] | -0.243 [-0.274, -0.210] | 912/2223 | — |
| `fuse_mmarco_l12_int8@10` | 0.729 | 0.935 | 0.818 | 0.964 | -0.096 [-0.129, -0.065] | -0.056 [-0.075, -0.037] | 422/1079 | — |
| `fuse_mmarco_l12_int8@20` | 0.714 | 0.907 | 0.799 | 0.960 | -0.111 [-0.145, -0.077] | -0.075 [-0.098, -0.052] | 896/2196 | — |
| `gated_mmarco_l12_int8@10` | 0.812 | 0.941 | 0.868 | 0.964 | -0.013 [-0.033, +0.006] | -0.006 [-0.018, +0.006] | 0/927 | — |
| `gated_mmarco_l12_int8@20` | 0.793 | 0.936 | 0.854 | 0.964 | -0.033 [-0.053, -0.012] | -0.020 [-0.034, -0.006] | 0/1869 | — |
| `gated_fuse_mmarco_l12_int8@10` | 0.833 | 0.945 | 0.881 | 0.964 | +0.007 [-0.004, +0.019] | +0.007 [+0.001, +0.015] | 0/902 | — |
| `gated_fuse_mmarco_l12_int8@20` | 0.834 | 0.945 | 0.882 | 0.966 | +0.009 [-0.004, +0.022] | +0.008 [+0.001, +0.017] | 0/1846 | — |

Unconditional cross-encoding is harmful here: the model demotes the exact structured row
(programme × catalog year × category) that BM25F + boost already put first (dev, fused at depth
10: curriculum −14.3, minor −22.0 points Hit@1) while it helps on prose (syllabus +4.3,
suggested programme +5.1). The source gate keeps the gains and removes the losses. int8 dynamic
quantisation is worse and, on this CPU (qnnpack), 7× slower than fp32 on MPS. bge-reranker-v2-m3
was deferred before test for memory (addendum entry 2).

Test (n = 1,408, pools = the Rule A winner's test top 20, frozen; `rerank_test__final`):

| Reranker | Hit@1 | Hit@5 | MRR@10 | Hit@10 | Hit@1 Δ [CI] | MRR Δ [CI] | rerank p50/p95 ms | e2e p95 ms |
|---|---:|---:|---:|---:|---|---|---:|---:|
| `identity` | 0.788 | 0.888 | 0.829 | 0.906 | — | — | — | — |
| `gated_fuse_mmarco_l12@10` | 0.800 | 0.893 | 0.839 | 0.906 | +0.012 [+0.003, +0.021] | +0.010 [+0.004, +0.015] | 0/140 | 168 |
| `gated_fuse_mmarco_l12@20` | 0.802 | 0.894 | 0.840 | 0.911 | +0.014 [+0.004, +0.024] | +0.011 [+0.005, +0.017] | 0/274 | 292 |

| Condition | `gated_fuse_mmarco_l12@10` | `@20` |
|---|---|---|
| B1 Hit@1 Δ > 0, CI excl. 0 | +0.012 [+0.003, +0.021] (32 improved / 15 harmed) ✔ | +0.014 [+0.004, +0.024] (35/15) ✔ |
| B2 Hit@5 ≥ baseline − 0.005 | 0.893 ≥ 0.883 ✔ | 0.894 ✔ |
| B3 MRR@10 ≥ baseline | 0.839 ≥ 0.829 ✔ | 0.840 ✔ |
| B4 no slice loses > 5 pts Hit@1 | min 0.000 (curriculum, minor: gate never fires) ✔ | min 0.000 ✔ |
| B5 rerank p95 ≤ 700, total p95 ≤ 1000 ms | 140 / 168 ms ✔ | 274 / 292 ms ✔ |

Largest slice gains (@10): suggested programme +4.5, hard negatives +2.1, Turkish +1.7, syllabus
+1.7, held-out templates +1.5 points Hit@1.

**Both finalists pass, so Rule B allows either as the default.** The rule does not say how to
choose between two passing rerankers; this was not declared before test, so it is disclosed here:
Rule A's ordering was applied (Hit@1, Hit@5, MRR@10; tie = paired CI of the difference contains
0; then latency). @20 − @10: Hit@1 +0.002 [−0.001, +0.006], Hit@5 +0.001 [−0.002, +0.005],
MRR +0.001 [−0.001, +0.004] — all ties — so the lower-latency **depth 10** is chosen (also the
existing `ADVISU_RERANK_DEPTH` default). Either choice is within the measured noise.

### Rule C — prose chunking (syllabus slice)

Dev, syllabus slice (n = 210), retriever = finalist 1 (`chunking_dev__dev_hybrid_k10_qx`):

| Chunker | chunks | median chars | Hit@1 | Hit@5 | MRR@10 | Hit@5 Δ [CI] | Hit@1 Δ [CI] | MRR Δ [CI] |
|---|---:|---:|---:|---:|---:|---|---|---|
| `shipped` | 661 | — | 0.862 | 0.929 | 0.894 | — | — | — |
| `shipped_resplit` | 661 | 947.0 | 0.867 | 0.929 | 0.898 | +0.000 [-0.014, +0.014] | +0.005 [-0.010, +0.019] | +0.005 [-0.006, +0.016] |
| `fixed_300_o0` | 2020 | 425.0 | 0.657 | 0.829 | 0.732 | -0.100 [-0.148, -0.052] | -0.205 [-0.271, -0.138] | -0.162 [-0.215, -0.110] |
| `fixed_300_o15` | 2222 | 427.0 | 0.710 | 0.905 | 0.797 | -0.024 [-0.062, +0.010] | -0.152 [-0.214, -0.090] | -0.097 [-0.143, -0.052] |
| `fixed_600_o0` | 1152 | 714.0 | 0.790 | 0.919 | 0.851 | -0.010 [-0.043, +0.024] | -0.071 [-0.124, -0.019] | -0.042 [-0.081, -0.006] |
| `fixed_600_o15` | 1223 | 719.0 | 0.805 | 0.952 | 0.874 | +0.024 [+0.005, +0.048] | -0.057 [-0.105, -0.010] | -0.019 [-0.048, +0.009] |
| `fixed_1000_o0` | 795 | 875.0 | 0.814 | 0.929 | 0.869 | +0.000 [-0.014, +0.014] | -0.048 [-0.086, -0.014] | -0.025 [-0.046, -0.005] |
| `fixed_1000_o15` | 804 | 909.0 | 0.829 | 0.929 | 0.877 | +0.000 [-0.014, +0.014] | -0.033 [-0.071, +0.000] | -0.017 [-0.038, +0.004] |
| `struct_400` | 2086 | 447.0 | 0.671 | 0.938 | 0.774 | +0.010 [-0.019, +0.038] | -0.190 [-0.257, -0.124] | -0.119 [-0.168, -0.073] |
| `struct_800` | 1238 | 553.5 | 0.733 | 0.952 | 0.827 | +0.024 [+0.005, +0.048] | -0.129 [-0.186, -0.071] | -0.066 [-0.102, -0.033] |
| `struct_1200` | 1010 | 561.0 | 0.805 | 0.943 | 0.864 | +0.014 [-0.005, +0.033] | -0.057 [-0.105, -0.010] | -0.030 [-0.061, +0.000] |
| `struct_800_noheading` | 1203 | 495.0 | 0.690 | 0.929 | 0.804 | +0.000 [-0.024, +0.024] | -0.171 [-0.233, -0.110] | -0.090 [-0.127, -0.053] |
| `struct_800_noprelude` | 1238 | 418.0 | 0.738 | 0.900 | 0.813 | -0.029 [-0.062, +0.000] | -0.124 [-0.181, -0.067] | -0.081 [-0.121, -0.042] |
| `struct_800_keepchrome` | 1426 | 456.0 | 0.738 | 0.952 | 0.826 | +0.024 [+0.005, +0.048] | -0.124 [-0.181, -0.071] | -0.068 [-0.103, -0.034] |

Test, syllabus slice (n = 478), retriever = the Rule A winner (`chunking_test__final`):

| Chunker | chunks | median chars | Hit@1 | Hit@5 | MRR@10 | Hit@5 Δ [CI] | Hit@1 Δ [CI] | MRR Δ [CI] |
|---|---:|---:|---:|---:|---:|---|---|---|
| `shipped` | 661 | — | 0.845 | 0.956 | 0.892 | — | — | — |
| `fixed_600_o15` | 1223 | 719.0 | 0.805 | 0.948 | 0.865 | -0.008 [-0.025, +0.008] | -0.040 [-0.075, -0.006] | -0.026 [-0.050, -0.003] |

Rule C requires Hit@5 Δ ≥ 0: −0.008 fails. **The shipped splitter (≈1,400 characters, 180
overlap, course prelude) stays.** Across the dev grid, every smaller or structure-bounded
chunking lowers Hit@1 — the course prelude plus a long body is what lets the first stage put the
right section first — and the occasional Hit@5 gain on dev did not survive on test.

## 9. v1 frozen regression (reported only)

`server/evaluation/run_retrieval_lab.py --split test` on the frozen v1 test split (499 scorable
items) with the current code and corpus (`outputs/retrieval_lab/test__v1_regression_202612`):

| Method | Recall@10 | Recall@1 | MRR@10 | nDCG@10 | July (corpus 9918ab2b) R@10 |
|---|---:|---:|---:|---:|---:|
| `metadata_bm25f` | **0.9118** | 0.7816 | 0.8226 | 0.8431 | 0.9178 (0.9118 after suggested programmes joined) |
| `hybrid_bm25f_e5_meta` | 0.9319 | 0.7515 | 0.8172 | 0.8422 | 0.9419 |

The source-aware boost does not move v1 Recall@10 (the v1 questions carry no syllabus or plan
cue) and lifts Recall@1 by one point. The July-configuration hybrid's lower Recall@10 than in
July (0.942 → 0.932) reflects corpus growth (+7,718 suggested-programme and syllabus rows that
act as distractors on v1 questions), not this study's code: `metadata_bm25f` had already moved
from 0.9178 to 0.9118 on the August corpus `3bbefbdaaa867454`.

## 10. Production setting

Applied in code (`server/modules/lab_retriever.py` defaults, `.env.example`): dense on, e5-small,
RRF k = 10, weights 1:1, `ADVISU_LAB_EXPANSION=rewrite`, source-aware boost (always on);
reranking on by default as `ADVISU_RERANK=gated_fuse_mmarco_l12` with `ADVISU_RERANK_DEPTH=10` (Rule B); the model is loaded and warmed at index build, and a load failure logs an ERROR and serves the first-stage order. A test pins the code defaults to the Rule A winner's
configuration.

Graceful degradation: the server never encodes the corpus. `DenseIndex(..., allow_build=False)`
raises `DenseCacheMissing` when no complete cache exists for the current fingerprint, and the
query encoder is warmed at start-up; either failure logs a WARNING and serves
`bm25f_meta_qxrewrite` (test Hit@5 0.871, itself +0.089 over the incumbent). Build or refresh the
cache offline after any corpus change:

```bash
cd server && ../.venv/bin/python -m retrieval_lab.build_cache --model e5_small --device cpu
```

The owner's `.env` currently disables dense retrieval. Lines to set (after the cache build above
prints `corpus_fingerprint` = the live fingerprint):

```
ADVISU_LAB_DENSE=true
ADVISU_LAB_DENSE_MODEL=e5_small
ADVISU_LAB_RRF_K=10
ADVISU_LAB_EXPANSION=rewrite
ADVISU_RERANK=gated_fuse_mmarco_l12
ADVISU_RERANK_DEPTH=10
```

Not applied (owned by concurrent work): `/ask` should pass the student's raw question to
`retrieval_modes.retrieve` for `hybrid_meta` (section 7.5).

## 11. Ablations

| Factor | Evidence (dev unless noted) | Verdict |
|---|---|---|
| Source-aware vs source-blind boost | test Hit@5 0.864 vs 0.781 (BM25F), suggested-programme slice 0.909 vs 0.551 | adopted (largest single effect) |
| Metadata boost on/off | test `bm25f` 0.821 vs `bm25f_meta` 0.864; legacy boost was *below* plain BM25F on test (0.781) | adopted, source-aware only |
| Dense fusion (e5-small) | test +0.017 Hit@5 over `bm25f_meta_qxrewrite`, −0.7 Hit@1 | adopted |
| Dense alone | test Hit@5 0.539 | rejected as a retriever |
| RRF k | dev Hit@5 flat (0.929–0.942); k = 10 best Hit@1/MRR; test k10 > k30 (+0.0085, CI excl. 0) | k = 10 |
| Sparse:dense weights | 1:2 costs ~3 pts Hit@1; 2:1 ≈ 1:1 on Hit@5 with −1 pt | 1:1 |
| Query rewrite | test +0.007 Hit@5 / +2.4 Hit@1 over `bm25f_meta`; TR slice gains most | adopted |
| Multi-query RRF (original + rewrite) | never above the single rewrite on dev | rejected |
| Cross-encoder, unconditional | dev Hit@1 −16 pts (mmarco), −6 fused | rejected |
| Cross-encoder, source-gated | see Rule B | adopted (gated + RRF-fused, depth 10) |
| int8 dynamic quantisation | worse (−10 Hit@1 vs fp32 ungated) and slower on CPU (p95 1.1 s) | rejected |
| Chunk size / overlap / structure | see Rule C | shipped chunker kept |

## 12. Failure analysis (winner, test, `scope_policy`)

158 of 1,408 items miss at Hit@5. 120 of them use held-out templates (template_heldout Hit@5
0.832 vs 0.945 for shared templates): dev-tuned vocabulary transfers imperfectly to unseen
phrasing, which is the over-fitting signal the hold-out exists to expose.

| Gold record → top-1 record (same programme and term) | misses |
|---|---:|
| curriculum category pool → a course row of that pool | 52 |
| curriculum rule → a course row | 31 |
| minor profile → a minor course row | 16 |
| programme profile (total credits) → a course row | 15 |
| suggested-plan semester → plan profile / other semester | 12 |
| syllabus chunk → a degree-requirement row of the same course | 7 |

The dominant error is **granularity, not scope**: the right programme and term are retrieved, but
an aggregate question phrased in a way the aggregate-phrase list does not know ("how much
required courses do I have to complete", "what do I have to complete", "any special condition
on …") lets course-level rows outrank the category / profile / rule row. Redacted examples
(programme names kept: they are public catalogue data; no student data exists in this benchmark):

- *Held-out, EN:* "For ⟨programme⟩ students who entered in ⟨term⟩, how much required courses do I
  have to complete?" — gold: category pool row; top-1: a single course of that pool; gold not in
  top 20.
- *Held-out, TR:* "⟨term⟩ girişli ⟨programme⟩ öğrencileri için ⟨category⟩ ile ilgili özel bir
  şart var mı?" — gold: requirement rule; top-1: a course row; not in top 20.
- *Held-out, EN:* "Recommended ⟨programme⟩ schedule, fast track 2 plan: what is in Year 3,
  Semester 5?" — gold: that semester row; top-1: the plan profile; gold at rank 18.
- *Shared, TR:* "Hangi derste şunu öğreniyoruz: ⟨learning-outcome sentence⟩?" — gold: the
  syllabus chunk (rank 7); top-1: the suggested-plan row of the same course.

Natural next step (not done; would need a new preregistration): learn record granularity from
the train split (a small classifier over question → record type) instead of phrase lists.

## 13. Technique map (CS455 framing)

| Technique | Status | Evidence / reason |
|---|---|---|
| BM25 / field-weighted BM25F | **adopted** (BM25F) | +21 pts Hit@5 over BM25 on test |
| Metadata pre-filtering (profile scope) | **adopted** (unchanged) | identical filter for every system; without it the incumbent falls from 0.781 to 0.589 Hit@5, the winner only from 0.888 to 0.884 |
| Soft metadata / record-type boost, source-aware | **adopted** | +8.2 pts Hit@5 (test) |
| Dense bi-encoder (multilingual-e5-small) | **adopted inside hybrid** | alone 0.539; fused +1.7 pts |
| Reciprocal Rank Fusion, tuned k and weights | **adopted** (k = 10, 1:1) | dev grid, test tie-break |
| Deterministic query rewriting (glossary, entity normalisation) | **adopted** | +2.4 Hit@1 |
| Multi-query fusion (RAG-Fusion analogue, deterministic) | tried, **rejected** | no gain over single rewrite |
| Cross-encoder reranking (mmarco-mMiniLMv2) | tried | **adopted** source-gated and RRF-fused at depth 10; unconditional use **rejected** (−16 points Hit@1 on dev) |
| Int8 dynamic quantisation of the reranker | tried, **rejected** | worse and slower on CPU |
| bge-reranker-v2-m3 | **deferred** | 2.3 GB; memory on the 8 GB machine too tight (65 MB free, swap 1.57/2 GB) |
| Chunk size / overlap / structure-aware chunking | tried | **rejected** on test (Rule C); shipped splitter kept |
| Contextual chunk headers (course prelude) | **kept** (shipped) | dropping the prelude from `struct_800` costs 5.2 points Hit@5 on dev (0.952 → 0.900) |
| multilingual-e5-base / paraphrase-multilingual-MiniLM / bge-m3 dense | **deferred** | e5-base cold build > 82 min (fails A.5); bge-m3 larger; MiniLM not built in time |
| HyDE / LLM multi-query | **deferred** | needs a provider call per query; deterministic expansion already captures the TR→EN gap; optional dev pilot not run |
| bge-m3 dense + sparse (learned lexical) | **deferred** | model size; `FlagEmbedding` dependency |
| SPLADE | **deferred** | no multilingual SPLADE at CPU budget; BM25F already strong on templated codes |
| ColBERT / late interaction | **deferred** | index size and CPU latency; first stage already at Hit@10 0.906 |
| Fine-tuned bi-encoder on the train split | **deferred** | the train split exists for this; risk of template fitting, needs a new protocol |
| LLM listwise reranking | **deferred** | provider cost/latency per query; the v1 Qwen3-0.6B pointwise pilot already ran at ~3.3 s per query |
| Parent-child retrieval | **deferred** | prose is 1.7% of the corpus; structured rows have no parent text |
| RAPTOR (recursive summaries) | **deferred** | summaries would be model-generated academic facts (CLAUDE.md §1.2) |
| GraphRAG over prerequisites | **deferred** | prerequisites are computed deterministically by the academic engines, not retrieved |
| Query routing | **already in place** (deterministic `rag_router`, intent → corpus policy); the source cue is a second, in-retriever router | — |

## 14. Retrieval stage as shipped

```mermaid
flowchart LR
  Q[student question] --> X[deterministic rewrite<br/>TR→EN glossary · term label→code · programme alias]
  P[profile] --> F[retrieval_policy<br/>metadata filter]
  X --> S[BM25F<br/>within filter, depth 200]
  X --> D[e5-small cosine<br/>within filter, depth 200<br/>cache per corpus fingerprint]
  F --> S
  F --> D
  S --> R[RRF k=10, 1:1]
  D --> R
  R --> B[source-aware metadata boost<br/>programme · term · course · record type]
  B --> G{ADVISU_RERANK}
  G -- off / no source cue --> T[top 6 to the generator]
  G -- gated reranker and syllabus/plan cue --> C[cross-encoder + RRF with first-stage order<br/>head only, tail kept]
  C --> T
  D -. cache or model missing .-> W[WARNING, serve BM25F + rewrite + boost]
```

## 15. Limitations (honest scope)

1. **Synthetic gold, single annotator.** Questions are template renderings over corpus rows; gold
   is deterministic and was designed by one person. Held-out templates reduce, not remove,
   template fitting — the 11-point Hit@5 gap between held-out and shared templates shows it.
2. **Turkish items are templates**, not student logs; no real query distribution was available.
3. **CPU/MPS laptop, contended.** All latency is one 8 GB M2 shared with another agent's work and
   with swap in use. Absolute numbers would differ on a server. Rule B.5 was met with the device
   production resolves on this machine (MPS); a CPU-only host must re-measure the reranker
   before relying on the 140 ms figure (`run_reranking_v2.py --device cpu --e2e-latency`).
4. **Dev-driven code change before test.** The source-aware boost and the source gate were
   designed after reading dev slices (declared in entries 1–2 before test). The vocabulary was
   written from domain terms, not test items, and the held-out slice still gains (+10.5 points),
   but the size of the effect on real phrasing is unmeasured.
5. **One syllabus term** (202502); syllabus results do not cover term-to-term drift.
6. **Large rerankers not tested** on v2 (bge-reranker-v2-m3 deferred for memory), so "reranking is
   not worth it" is established only for the mmarco MiniLM class.
7. **Test re-use:** this is the first scoring of v2 test; any further method selected after
   reading these numbers needs a fresh split or v3.
8. **Gold ids are content-addressed.** Suggested-program chunk ids end in a content digest. The
   DSA plan was replaced by the 2026 PDF after v2 was frozen (`d66cc73`), so every DSA
   suggested-program chunk has a new id and the frozen gold for those rows no longer resolves.
   See section 15a.

## 15a. Post-DSA regression check (2026-12-06, dev only)

The winner and the legacy baseline were re-scored on the dev split against the current corpus
(`outputs/retrieval_v2/dev__dev_post_dsa_regression`). The test split was not re-scored.

| Config (dev, scope policy) | Hit@1 | Hit@5 | nDCG@10 |
|---|---|---|---|
| winner, frozen run (`dev__grid_e5s_srcaware`) | 0.825 | 0.938 | 0.892 |
| winner, current corpus | 0.817 | 0.928 | 0.883 |
| `bm25f_meta_legacy`, current corpus | 0.676 | 0.827 | 0.756 |

Exactly 7 of 676 dev rows changed, all in one direction, and all 7 have gold in the DSA
suggested plan (`v2_01089`, `v2_01096`, `v2_01097`, `v2_01113`, `v2_01120`, `v2_01137`,
`v2_01145`). In each, the top-ranked chunk is the new chunk for the same course or semester
(for example, MATH 102 in semester 2 and the semester 6 and 8 plans). The ranking is right; the
frozen gold id is stale. With these 7 rows set aside, the two runs are identical, so the update
causes no retrieval regression. The frozen test split has 16 rows with DSA suggested-program
gold, so a test re-score on the current corpus would understate the winner by up to 16 rows.
The frozen datasets were not edited. A v3 dataset should key suggested-program gold on
`(program, plan, course_code | semester)` instead of the chunk digest.

## 16. Reproduce

```bash
H=/path/to/heavy.sh   # optional: serialize heavy jobs
# dev exploration
$H .venv/bin/python server/evaluation/run_retrieval_v2.py --split dev --grid dev --tag grid_e5s_srcaware
$H .venv/bin/python server/evaluation/run_reranking_v2.py --split dev \
   --first-stage hybrid_e5_small_meta_k10_w11_qxrewrite \
   --pools-from outputs/retrieval_v2/dev__grid_e5s_srcaware/rankings/scope_policy/hybrid_e5_small_meta_k10_w11_qxrewrite.jsonl \
   --rerankers identity,metadata_rule,mmarco_l12,fuse_mmarco_l12,gated_mmarco_l12,gated_fuse_mmarco_l12,mmarco_l12_int8,fuse_mmarco_l12_int8,gated_mmarco_l12_int8,gated_fuse_mmarco_l12_int8 \
   --latency-n 100 --tag dev_light
$H .venv/bin/python server/evaluation/run_chunking_ablation.py --split dev \
   --first-stage hybrid_e5_small_meta_k10_w11_qxrewrite --tag dev_hybrid_k10_qx
# test (each once)
$H .venv/bin/python server/evaluation/run_retrieval_v2.py --split test --tag final --configs \
   bm25,bm25f,bm25f_meta_legacy,bm25f_meta,bm25f_meta_qxrewrite,dense_e5_small,hybrid_e5_small,hybrid_e5_small_meta_legacy,hybrid_e5_small_meta,hybrid_e5_small_meta_k10_w11_qxrewrite,hybrid_e5_small_meta_k30_w11_qxrewrite
F=bm25f_meta_legacy,bm25f_meta_qxrewrite,hybrid_e5_small_meta_k10_w11_qxrewrite,hybrid_e5_small_meta_k30_w11_qxrewrite
$H .venv/bin/python server/evaluation/run_retrieval_v2.py --split test --configs $F --query-view production --tag final_prodview
$H .venv/bin/python server/evaluation/run_retrieval_v2.py --split test --latency --latency-n 200 --configs $F --tag latency
W=hybrid_e5_small_meta_k10_w11_qxrewrite
$H .venv/bin/python server/evaluation/run_reranking_v2.py --split test --first-stage $W \
   --pools-from outputs/retrieval_v2/test__final/rankings/scope_policy/$W.jsonl \
   --rerankers identity,gated_fuse_mmarco_l12 --latency-n 100 --e2e-latency --tag final
$H .venv/bin/python server/evaluation/run_chunking_ablation.py --split test --chunkers shipped,fixed_600_o15 --first-stage $W --tag final
.venv/bin/python server/evaluation/decide_retrieval_v2.py --first outputs/retrieval_v2/test__final \
   --latency outputs/retrieval_v2/test__latency --finalists $W,hybrid_e5_small_meta_k30_w11_qxrewrite,bm25f_meta_qxrewrite \
   --rerank outputs/retrieval_v2/rerank_test__final --rerankers gated_fuse_mmarco_l12@20,gated_fuse_mmarco_l12@10 \
   --chunking outputs/retrieval_v2/chunking_test__final --chunker fixed_600_o15
cd server && ../.venv/bin/python evaluation/run_retrieval_lab.py --split test \
   --methods metadata_bm25f,hybrid_bm25f_e5_meta --out-tag v1_regression_202612 --no-rerank
```

Artifacts: summaries, slices, significance, latency, decisions and manifests are committed. The
per-query rankings, frozen pools and cross-encoder scores are git-ignored (≈ 300 MB); every
manifest lists their sha256 under `artifacts_sha256`, so a regenerated file can be verified
byte for byte. The previous session's crashed bge run (`rerank_dev__dev_ce`, one empty file) and
two empty directories were removed; the earlier dev run `rerank_dev__dev_mmarco` (same pools,
before the gate and int8 existed, no score files kept) is retained for continuity; its numbers
equal the ungated rows of `rerank_dev__dev_light`.
