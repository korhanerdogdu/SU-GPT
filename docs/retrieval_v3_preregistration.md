# Retrieval v3 preregistration (2026-12-08)

Written before any v3 number was computed. The v2 test split was scored on 2026-12-05 and may
no longer select methods (`docs/retrieval_benchmark_202612.md`); v3 is a fresh benchmark.

## 1. Why v3

- The corpus changed: official syllabi now cover more than one academic term (202502 and
  202601), and the degree-requirement files gained verified rules (CS 303 / EE 321 choice,
  faculty-course rules, superseded rows kept as notes).
- An end-to-end failure from the main session: the profile-less question
  "CS 412 Machine Learning dersinde değerlendirme nasıl yapılıyor, ödev ve sınavların ağırlığı
  ne kadar?" (intent `course_detail`) retrieved only other programmes' requirement-pool rows that
  list CS 412 (MAN, PSIR, ...) and no CS 412 syllabus. Cause: there is no syllabus cue in that
  wording, so the course code alone gave the requirement-pool record type its boost, and the
  same pool row exists once per programme and catalog year.

## 2. Data

- Builder: `server/evaluation/build_retrieval_benchmark_v3.py`, seed 20261208. Output:
  `data/benchmark/retrieval_v3_{dev,test}.jsonl` and `retrieval_v3_meta.json` (corpus
  fingerprint, sha256 per split, builder sha256).
- Gold is computed by deterministic predicates over authoritative corpus rows (curriculum,
  minors, suggested programmes: the v2 fact generators; syllabi: section text anchors). No model
  output. Syllabus gold is term-aware: if the question names no term, the gold is the newest
  academic term that has a syllabus for the course; if it names a term, that term.
- Families (19): the v2 curriculum, minor, suggested-plan and syllabus families, re-worded, plus
  `syl_assessment` (how a named course is assessed; gold = the course's newest-term syllabus)
  and `syl_term` (a named older term must return that term's syllabus; the newer term is the hard
  negative).
- Split: gold-chunk connected components, stratified by family, 40% dev / 60% test. Every
  template is new (the builder refuses any v2 wording). About half of the test items use
  held-out templates that never render a dev item; the `syl_assessment` held-out wording avoids
  the assessment vocabulary ("How will my grade in X be computed?", "X dersinde notum nasıl
  hesaplanıyor?") so a cue list cannot be fitted to it.
- Fields: `curriculum_term` (student entry / catalog year, curriculum and minor items) and
  `academic_term` (the term a syllabus documents, syllabus items) are separate.
- Scope: each item's `scope_policy` = `modules.retrieval_policy.build_metadata_filter(intent,
  profile)`, identical for every system.

## 3. Systems

First stages (`retrieval_lab.pipeline.FirstStageConfig`):

| Name | Definition |
|---|---|
| `fs_prod` | BM25F + e5-small, RRF k=10 (1:1), deterministic rewrite, source-aware boost (v2 winner) |
| `fs_prod_term` | + syllabus academic-term policy (`retrieval_lab.syllabus_terms`) |
| `fs_prod_term_cb2` | + course-code match bonus 2.0 (default 1.0) |
| `fs_prod_term_cue3` | + course-delivery cue vocabulary (`record_policy=source_aware_v3`; the reranker gate uses the same vocabulary) |
| `fs_prod_term_dedup2` | + at most 2 requirement-pool rows per named course in place, other copies moved behind |
| `fs_prod_term_cue3_dedup2` | both |
| `fs_prod_term_qxnone` | no query rewrite |
| `fs_prod_term_k30` | RRF k=30 |
| `fs_bm25f_term` | BM25F only (the server's degraded mode) |

Second stages: `off`, `gated_fuse@10` (production), `gated_fuse@20`, `fuse@10` (ungated),
`gated_ce@10` (cross-encoder order without fusion). Cross-encoder:
`cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`, pool depth 20. The tail beyond the reranked depth is
kept, as in production.

**P0** = `fs_prod+gated_fuse@10`, the stack deployed before this study.

## 4. Metrics

- Hit@k and Recall@k reported separately for k = 1, 5, 6, 10. k = 6 is the real context budget
  (`RERANK_TOP_K = FINAL_CONTEXT_TOP_K = 6`).
- Recall@k = |gold in top k| / min(|gold|, k) (capped, so k = 1 is reachable when several
  chunks are equally valid evidence); `recall_full@10` = |gold in top 10| / |gold|. MRR@10.
- Every number with n and a 95% percentile-bootstrap CI (2,000 query resamples). Paired
  bootstrap (10,000) and sign-flip permutation p against P0 for Hit@5, Recall@10 and Hit@1.
- Slices: question type, family, source, language, academic term, curriculum term, held-out
  template, hard negative, multi-evidence.

## 5. Selection rule (dev only)

A system is eligible if, against P0 on dev, the paired 95% CI lower bound of the Hit@5 delta or
the Recall@10 delta is above 0, and no primary metric (Hit@5, Recall@10, Hit@1) has a mean delta
below -0.01. Among eligible systems, select the highest Hit@5, then Recall@10, then Hit@1 (each
rounded to 3 decimals), then the fewest components. If none is eligible, P0 stays.
(`run_retrieval_v3.py --decide`.)

The syllabus academic-term policy is a correctness requirement (an older syllabus must never be
evidence for the current term), so production keeps it on regardless of the selection; its
quality effect is still reported.

## 6. Test

The selected system and P0 are scored once on test (`--split test --confirm-single-test-run`;
the runner refuses a second test run). Targets: Hit@5 >= 0.90 and Recall@10 >= 0.90. If a target
is missed, the real value, the dominant error cause and the gap are reported; no further method
is selected on v3 test.

## 7. Addendum A (2026-12-08, after dev, before any test run)

Dev result (`outputs/retrieval_v3/dev__select`, n = 1,335): the section 5 rule selects
`fs_prod_term_cue3_dedup2+fuse@10` (Hit@5 0.977 vs P0 0.895). The rule compares overall means
only; unlike v2 Rule B it has no per-slice guard, and the selected system is the ungated
cross-encoder, which on dev loses against P0 on structured rows: curriculum Hit@1 0.874 -> 0.734,
minor Hit@5 0.947 -> 0.863, aggregate-question Hit@5 0.928 -> 0.832 (the failure that made v2
gate the reranker). Its gated sibling `fs_prod_term_cue3_dedup2+gated_fuse@10` has dev Hit@5
0.971, Recall@10 0.987, Hit@1 0.795, and no slice below P0.

Deviation, fixed now before the test split is read:

- The rule's selection is reported as selected and scored on test as declared.
- Production deploys the gated sibling (`ADVISU_LAB_RECORD_POLICY=source_aware_v3`,
  `ADVISU_LAB_COURSE_DEDUP=2`, `ADVISU_RERANK=gated_fuse_mmarco_l12` at depth 10), because a
  slice loss of 8 to 14 points on curriculum and minor rows is not acceptable for an advising
  product whatever the overall mean says. This choice does not depend on the test result.
- Test run, once: P0, the rule's selection, the deployed sibling, and `fs_prod_term+gated_fuse@10`
  (the term policy alone, reported only, to separate its effect). None of the four is selected or
  rejected on test.
