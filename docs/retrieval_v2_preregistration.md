# Pre-registration: retrieval v2 (first stage, reranking, prose chunking)

**Frozen 2026-12-05, after the v2 benchmark was built and before any retriever, reranker or
chunker was scored on any v2 split.** Nothing below may be changed after a test-split number
has been seen. Additions made after dev results exist but before test scoring go into the
dated addendum at the end and say so.

## Why a new preregistration

The two July preregistrations (`docs/retrieval_winner_selection_preregistration.md`,
`docs/reranking_winner_selection_preregistration.md`) were written for corpus
`9918ab2b1f34ebe9` (30,343 chunks: degree requirements + minors). The corpus the shipped
retriever indexes is now `1b27093912e7a481` (38,061 chunks) and adds two sources those rules
never saw: official syllabi (661 prose chunks) and suggested programmes (967 rows). The v1
test split has also been scored three times (see `docs/retrieval_benchmark_report.md`
limitation 9). A fresh benchmark and a fresh rule are therefore required. v1 is kept frozen
and is reported only as a regression check.

## Benchmark (frozen)

`data/benchmark/retrieval_v2_{train,dev,test}.jsonl`, built by
`server/evaluation/build_retrieval_benchmark_v2.py` (seed 20261205). Digests in
`data/benchmark/retrieval_v2_meta.json`:

| Split | n | sha256 |
|---|---:|---|
| train | 694 | `0e5e51b6beb22d467fdbe100c4ea884eead0c8210b3772f0256890e5ab1f663f` |
| dev | 676 | `38fc288cc6133cca408eebf84f3208f06a0df4a89b63475881ddd08971c9c236` |
| test | 1408 | `a904caf0a019cfaa1755a4b3ffd242714c7a7305ced69dd212960f6d5c59f7aa` |

All items are answerable; gold is derived from corpus rows by deterministic predicates. Split by
gold-chunk component; no v1 train/dev gold row in v2 test; ~50% of test items use templates
that never appear in train/dev.

Use of splits: **dev** for all exploration and selection; **train** unused except, if needed,
for fitting fusion weights (must be declared in the addendum); **test** scored once, only for
the frozen finalists listed in the addendum plus the declared reference systems.

## Scoping (identical for every system)

Each item carries `scope_policy` = `modules.retrieval_policy.build_metadata_filter(intent,
profile)` with the item's programme/term as profile, and `scope_none` = no filter. Every
system receives the same filter as a pre-filter (CLAUDE.md section 3). **Primary condition:
`scope_policy`.** `scope_none` is a stress condition.

## Systems

- **Incumbent (deployed default): `bm25f_meta`** — BM25F + soft metadata/record-type boost.
  This is what production serves today, because `.env` sets `ADVISU_LAB_DENSE=false` and no
  dense cache exists for the current corpus.
- **Code default: `hybrid_e5s_meta`** — BM25F + multilingual-e5-small, RRF k=60, depth 200,
  then the metadata boost (what `hybrid_meta` serves when dense is enabled).
- **Reference baselines (reported, not eligible to win):** plain BM25 (Turkish-safe tokenizer,
  full corpus), each dense model alone.
- **Candidate space explored on dev:** dense models multilingual-e5-small, multilingual-e5-base,
  paraphrase-multilingual-MiniLM-L12-v2, bge-m3 (if CPU-feasible); RRF k in {10, 30, 60, 100};
  sparse:dense weights in {2:1, 1:1, 1:2}; metadata boost on/off; deterministic query
  expansion (TR->EN glossary, term-label/programme-alias normalisation, course-code variants)
  as a rewritten query or as multi-query RRF. HyDE / LLM multi-query: optional dev pilot only.

At most **three** first-stage finalists go to test (named in the addendum before test scoring).

## Metrics

Any-gold Hit@k (= the legacy "Recall@k" column), true Recall@k (fraction of the gold set),
MRR@10, nDCG@10 (binary), Hit@1; single-query warm latency p50/p95. Paired bootstrap over
queries, 10,000 resamples, seed 20261205, percentile 95% CI; two-sided paired sign-flip
permutation p (10,000).

**Primary metric: Hit@5 on test, `scope_policy`.** Rationale: the generator receives the top
`RERANK_TOP_K` = 6 documents, so evidence below rank ~5 does not reach the model.

## Rule A — first stage

A finalist replaces the incumbent only if all hold:

1. Hit@5 delta vs `bm25f_meta` > 0, 95% CI excludes 0, and permutation p < 0.05.
2. On `scope_none` its Hit@5 delta vs `bm25f_meta` is not significantly negative
   (CI not entirely below 0).
3. No pre-declared slice loses more than 5 absolute points of Hit@5 vs `bm25f_meta`
   (point estimate). Slices: source in {curriculum, minor, suggested_program, syllabus};
   language in {en, tr}; `hard_negative`; `template_heldout`.
4. First-stage single-query warm p95 <= 300 ms on this machine (Apple M2, 8 GB), measured
   in-process on a 200-item test sample with the production device setting.
5. Its dense cache for the current corpus builds offline on this machine in <= 60 min and is
   <= 500 MB.

Several qualifiers: rank by Hit@5, then nDCG@10, MRR@10, Hit@1, p95 latency, operational
simplicity; two systems are tied on a metric when the paired CI of their difference contains
0, and ties fall through. If none qualifies, `bm25f_meta` stays.

## Rule B — reranking

First stage = the Rule A winner; candidate pools (top 20) frozen once and shared by every
reranker. Candidates: `BAAI/bge-reranker-v2-m3`, `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`
(fp32 and dynamically quantised int8), alone or RRF-fused with the first-stage order, rerank
depth 10 or 20. At most two reranker finalists go to test.

Accept as default only if all hold, vs no reranking on the same pools:

1. Hit@1 delta > 0 with 95% CI excluding 0.
2. Hit@5 >= baseline Hit@5 - 0.005 (point estimate).
3. MRR@10 point estimate >= baseline.
4. No slice (as in Rule A) loses more than 5 points of Hit@1.
5. Warm single-query p95 of the rerank step <= 700 ms **and** first stage + rerank p95
   <= 1000 ms on this machine, with the device production would use.

A reranker that passes 1-4 but fails 5 ships behind `ADVISU_RERANK` only, as before. If none
passes 1-4, reranking stays off. `modules/reranker.py` (ms-marco + additive bonus) is retired
whether or not a new reranker wins, because it is measured harmful and has no default caller.

## Rule C — prose chunking (syllabus slice)

Chunkers compared on identical syllabus text (official ledger sections): the shipped splitter
(1400/180 chars + prelude); fixed windows of 300/600/1000 characters with 0% and ~15% overlap;
structure-aware (section-bounded, sentence-snapped, section title + course prelude prepended)
at 400/800 characters. Gold for every chunking is re-derived by the frozen document-level
predicate (`syllabus_gold_ids`). Retriever = the Rule A winner, everything else identical.

The dev-selected chunker replaces the shipped one only if, on the test syllabus slice
(`scope_policy`): Hit@5 delta >= 0 and either the Hit@5 CI excludes 0, or the MRR@10 CI
excludes 0 with the Hit@5 CI lower bound >= -0.02. Structured JSONL rows are never re-chunked.

## Declared limitations (in advance)

1. Templated questions favour lexical retrievers; held-out templates reduce, not remove, it.
2. Turkish items are template renderings over a mostly English corpus, not student logs.
3. Latency is one laptop with other services and agents running; numbers are contended.
4. The syllabus slice covers one term (202502); 202601 has no published chunks.
5. Faculty profiles (one record, deterministic lookup path) are not a retrieval slice.

## Addendum (dated entries only; before test scoring)

### 2026-12-05, entry 1 — first-stage finalists (written after dev, before any test scoring)

**Code change found on dev, and what "incumbent" means.** The dev slices showed that the July
metadata boost is source-blind: any course code in the question adds the course-level
*degree/minor requirement* record types, so "learning outcomes of CS 412" or "when is CS 201
in the suggested plan" promoted CS 412's curriculum rows over the syllabus / plan row asked for
(dev, `scope_policy`: suggested-programme Hit@5 0.586, `sp_semester` 0.000, `syl_sdg` 0.406).
`retrieval_lab.fusion.infer_record_types` is now source-aware (explicit syllabus vocabulary ->
syllabus chunk types; explicit suggested-plan vocabulary -> plan course / semester / track
rows; otherwise unchanged). Every `*_meta` configuration below uses it. The deployed code is
kept selectable as `record_policy="legacy"`; **in Rules A and B, `bm25f_meta` (the incumbent)
means the deployed code, which the runner names `bm25f_meta_legacy`.** The runner's paired
significance is computed against `bm25f_meta_legacy`.

**Dense models.** Only `multilingual-e5-small` has a cache for the current corpus (cold build
461 s on CPU, 58 MB). `multilingual-e5-base`: its cold build had encoded 34,816 / 38,061 rows
after 82 min on this machine (contended), so it fails Rule A.5 as measured and is not
eligible; dev numbers, if the build completes, are reported as exploratory only. `bge-m3`
(256 tokens) was not built: it is ~2x e5-base in parameters, so it cannot meet A.5 here.
`paraphrase-multilingual-MiniLM-L12-v2` was queued behind e5-base and has no dev result at
freeze time, so it is not a finalist.

**Finalists (at most three):**

1. `hybrid_e5_small_meta_k10_w11_qxrewrite` — BM25F + e5-small, RRF k=10, equal weights,
   deterministic query rewrite, source-aware metadata boost. Dev Hit@5 0.938, Hit@1 0.825,
   MRR 0.874, Hit@10 0.964.
2. `hybrid_e5_small_meta_k30_w11_qxrewrite` — same with k=30. Dev Hit@5 0.942 (best),
   Hit@1 0.818.
3. `bm25f_meta_qxrewrite` — dense-free: BM25F + rewrite + source-aware boost. Dev Hit@5 0.917.
   Included because the deployment currently runs without a dense cache.

**Reference systems also scored on test (not eligible):** `bm25`, `bm25f`,
`bm25f_meta_legacy` (incumbent), `bm25f_meta` (source-aware boost, no expansion),
`dense_e5_small`, `hybrid_e5_small`, `hybrid_e5_small_meta_legacy` (the July code default),
`hybrid_e5_small_meta`.

**Secondary condition (declared now, not part of Rule A):** `/ask` does not hand retrieval
the student's question but `main._retrieval_query_for_intent(question, intent)`, which appends
intent keywords (e.g. "... course detail instructor syllabus schedule prerequisite workload").
On dev this suffix cost the source-aware finalists ~11 points of Hit@1 (it contains source
vocabulary such as "syllabus"). The incumbent and the three finalists are therefore also
scored on test with `--query-view production`; the result decides only whether to recommend
passing the raw question to the lab retriever, never the Rule A winner.

**Splits.** Train unused. Fusion weights and k were chosen on dev only.

Rule B and Rule C finalists will be named in later dated entries, each before its test run.

### 2026-12-05, entry 2 — reranker and chunker finalists, test protocol (written before any test scoring)

**State at resume.** The previous session's machine crashed during a dev reranking run that
loaded `bge-reranker-v2-m3` on the full dev split (`rerank_dev__dev_ce`: one empty score file,
deleted). `test__final` existed but was empty: **no test-split number had been computed.**
Entry 1 is unchanged.

**Rule B — dev (n = 676, `scope_policy`, pools = top 20 of finalist 1 on dev,
`outputs/retrieval_v2/rerank_dev__dev_light`).** Unconditional cross-encoding hurts: mmarco
fp32 at depth 10 Hit@1 0.664 vs 0.825 without reranking; RRF-fused with the first-stage order
0.762. The loss is concentrated on curriculum/minor rows (fused: curriculum -14.3, minor -22.0
points Hit@1) while syllabus (+4.3) and suggested-programme (+5.1) questions gain. A
**source gate** (`retrieval_lab.rerank.SourceGatedReranker`) therefore joins the candidate space:
the reranker runs only when `fusion.source_cue` (the deterministic syllabus / suggested-plan
vocabulary declared in entry 1) fires, otherwise the first-stage order is kept. Dev results vs
no reranking:

| Reranker | Hit@1 Δ [95% CI] | Hit@5 Δ | MRR@10 Δ | rerank p95 |
|---|---|---|---|---:|
| `gated_fuse_mmarco_l12@20` | +0.0133 [+0.0015, +0.0266] | +0.0074 | +0.0105 | 259 ms |
| `gated_fuse_mmarco_l12@10` | +0.0104 [-0.0015, +0.0222] | +0.0059 | +0.0087 | 134 ms |
| `gated_mmarco_l12@10` | +0.0074 [-0.0089, +0.0237] | +0.0074 | +0.0063 | 134 ms |
| `fuse_mmarco_l12@10` | -0.0636 [-0.0932, -0.0340] | -0.0044 | -0.0416 | 152 ms |

Dynamic int8 quantisation (`mmarco_l12_int8`, CPU/qnnpack, the only engine on this machine) is
both worse (ungated Hit@1 0.565 vs 0.664 fp32) and slower (p95 1,109 ms at depth 10 vs 151 ms
fp32 on MPS); it is rejected and not a finalist.

**`bge-reranker-v2-m3` deferred.** The resource policy for this resumed session allows it only on
a seeded dev subset of <= 150 queries and only if memory permits. At the decision point the
machine (8 GB) had 65 MB free pages and 1.57 of 2.0 GB swap in use with another agent's work
resident; loading a 2.3 GB fp32 model would have forced heavy swapping on the machine that had
just crashed. It was not run on any v2 split and is not a finalist (future work).

**Rule B finalists (at most two):**

1. `gated_fuse_mmarco_l12@20` — mmarco-mMiniLMv2-L12 fp32 (production device: MPS),
   RRF(k=60) with the first-stage order, depth 20, applied only on syllabus / plan cues.
2. `gated_fuse_mmarco_l12@10` — the same at depth 10 (half the rerank cost).

Test pools: the top 20 of the **Rule A winner** from its own test ranking file
(`test__final/rankings/scope_policy/<winner>.jsonl`), frozen once and shared by both finalists
and the no-rerank baseline. If the incumbent wins Rule A, its pools are used. Rule B.5 latency is
measured on a seeded 100-item test sample, warm, one query at a time, both for the rerank step
and end to end (live first stage + rerank in one process, `--e2e-latency`); B.5 is judged on
those two p95 values.

**Rule C — dev re-run with the current code.** The earlier chunking dev run
(`chunking_dev__dev_bm25f_meta`) predates the source-aware boost and used `bm25f_meta`, which is
not a finalist. It was re-run on dev with finalist 1 as the retriever
(`chunking_dev__dev_hybrid_k10_qx`). Syllabus slice (n = 210): shipped Hit@5 0.929 / Hit@1 0.862 /
MRR 0.894. Best Hit@5 = 0.952 (+0.024, CI [+0.005, +0.048], p 0.063), shared by `fixed_600_o15`,
`struct_800` and `struct_800_keepchrome`; all three lose Hit@1 (-5.7, -12.9, -12.4 points, CIs
exclude 0). Tie broken by MRR@10 (0.874 vs 0.827 vs 0.826). **Rule C finalist: `fixed_600_o15`**
(600-character windows, ~15% overlap, course prelude prepended). Its dev Hit@1 cost is recorded
here so the test outcome is read with it; Rule C itself is unchanged.

**Latency protocol (Rule A.4).** `run_retrieval_v2.py --latency` on a 200-item test sample
(seed 20261205), warm, in-process, single query, `scope_policy`, device as production resolves
it (`RETRIEVAL_LAB_DEVICE` unset: MPS for e5-small queries), for the incumbent and the three
finalists. The machine is shared with another agent; numbers are contended (limitation 3).

**Regression and stress, reported only (not rules):** `scope_none` for every system; the v1
frozen test split (499 items) re-scored with the current `metadata_bm25f` and
`hybrid_bm25f_e5_meta` code on the current corpus, against the 91.18% Recall@10 (AllGold@10)
baseline recorded in CLAUDE.md.

**Test runs, in order, each exactly once:** first stage (finalists + references, both scopes),
production query view (incumbent + finalists), first-stage latency, Rule A decision, reranking
(baseline + two finalists on the winner's pools), chunking (shipped vs the Rule C finalist with
the Rule A winner), v1 regression. Decisions are computed by
`server/evaluation/decide_retrieval_v2.py` from the saved artifacts.
