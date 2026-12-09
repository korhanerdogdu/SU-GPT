# adviSU evaluation summary (December 2026)

One scoreboard for every benchmark that currently describes the pipeline. Numbers are copied
from the frozen stage reports; the link in each row is the source of truth. Architecture:
[`pipeline_architecture.md`](pipeline_architecture.md). Technique status:
[`cs455_technique_map.md`](cs455_technique_map.md).

Column legend:

- **n**: evaluation rows in the decisive split.
- **CI**: 95% interval as reported by the stage (paired bootstrap, family-cluster bootstrap or
  Wilson). Wilson intervals marked "(W, summary)" were computed for this summary from the reported
  counts.
- **Protocol**: `prereg` = decision rule written before the decisive split was read; `test x1` =
  test split scored once; `dev` = selection split, optimistic; `in-sample` = the method was
  developed on these rows.
- **Status**: adopted, rejected, reported (no decision attached), or BLOCKED (could not run; the
  reason is given). BLOCKED is never counted as a loss or a tie.

## 1. Headline

| Stage | Selected method | Decisive number | Status |
|---|---|---|---|
| Retrieval, first stage | BM25F + e5-small, RRF k = 10, query rewrite, source-aware boost | test Hit@5 **0.888** vs 0.781 (+0.107 [+0.089, +0.124]) | adopted |
| Retrieval, second stage | source-gated mmarco cross-encoder, RRF-fused, depth 10 | test Hit@1 **0.800** vs 0.788 (+0.012 [+0.003, +0.021]) | adopted |
| Retrieval v3 (current corpus, two syllabus terms) | + syllabus term policy, course-delivery cues, course dedup; same gated reranker | v3 test Hit@5 **0.877** [0.862, 0.891] vs 0.816 (+0.061 [+0.050, +0.072]), Recall@10 0.887; target 0.90 missed | superseded by v4 |
| Retrieval v4 (deployed) | structural record routing (`structural_v4`), term policy, no dedup, no second stage | v4 test Hit@5 **0.978** [0.971, 0.984] vs 0.835, Recall@10 **0.972** [0.966, 0.979] vs 0.851 (n = 2,013); v3 test wording 0.979 / 0.973 | adopted; target 0.90 met |
| Suggested programmes | suggested-plan rows in the corpus | AEHR@5 **55/60** (0.917, W 0.82 to 0.96), target 0.90 | adopted |
| Intent | intent v2 (`lr_e5-base`, T = 0.46, tau = 0.40) | test stack macro-F1 **0.779** [0.663, 0.832] vs 0.605 | adopted |
| Follow-up context | deterministic standalone rewrite | held-out course-id 1.00, language kept 1.00, routing 0.59 vs 0.70 | adopted (mixed result) |
| Grounding | claim_coverage v2, tau = 0.6 | test catch **14/14**, false refusal **4/10** (legacy 3/14, 6/10) | adopted |
| Local generation v2 (8B MLX 3-bit) | context focus + official course card for topic/skill/aim questions (G2) | v2 test served acceptable **0.708** [0.542, 0.875], faithful 0.583 (n = 24) vs 0.500 / 0.458 for G0; target 0.90 missed | adopted (target not met) |
| Generation decoding | provider-default reasoning effort | low effort fails non-inferiority on dev | low effort rejected |
| Generation prompting | `structured_lookup` (unchanged) | Stage B: the 10 cached P2 answers hand-graded without regeneration: 0.70 vs P0 0.70 on the same items ([`local_generation_202612.md`](local_generation_202612.md) §3) | no decision (no difference) |
| Local generator | Llama 3.1 8B Instruct, MLX 3-bit, `local_compact_v1`, pruning + degeneration guard | test (n = 26, once) acceptable **0.54** [0.35, 0.73], served 0.62, language 1.00; dev 0.72 / 0.80; target 0.90 missed | adopted for dev/test/eval (hand-graded, see report) |
| Local prompt v2 | three added rules | dev acceptable 0.60 vs 0.72, delta -0.11 [-0.25, 0.00] | rejected |
| Deterministic minor and suggested-plan lookups | `minor_lookup`, `suggested_plan` | routing-aware served dev 0.84 (test 0.65, not clean: written after reading test) | adopted |
| Confidence threshold | none beyond the v2 gate | Youden J selects 0.0 on dev | no threshold (0.0 = current gate) |
| Safety / security | content safety + guardrails | v2 52/52, endpoint 12/12 | adopted (unchanged) |

## 2. Retrieval

Source: [`retrieval_benchmark_202612.md`](retrieval_benchmark_202612.md), protocols
[`retrieval_v2_preregistration.md`](retrieval_v2_preregistration.md) and
[`retrieval_v3_preregistration.md`](retrieval_v3_preregistration.md). v2 corpus
`1b27093912e7a481` (38,061 chunks). v3 and the live corpus: `9c32907f3a8ad633` (38,643 chunks;
202502 + 202601 syllabi, verified degree-rule rows; dense cache rebuilt 2026-12-08).

| Benchmark | n | Metric | Result [CI] | Protocol | Status |
|---|---:|---|---|---|---|
| v2 first stage, Rule A winner vs deployed incumbent | 1,408 | Hit@5 (profile scope) | 0.888 vs 0.781, +0.107 [+0.089, +0.124], p = 0.0001 | prereg, test x1 | adopted |
| same, stress (no scope) | 1,408 | Hit@5 | 0.884 vs 0.589, +0.294 [+0.270, +0.318] | prereg, test x1 | condition A2 passed |
| same, held-out templates | 713 | Hit@5 | 0.832 vs 0.727 | prereg slice | passed (no slice loses > 5 pts) |
| v2 latency | 200 | warm p95 | 135 ms (limit 300) | prereg | passed |
| v2 reranking, Rule B | 1,408 | Hit@1 | 0.800 vs 0.788, +0.012 [+0.003, +0.021], p = 0.019; MRR@10 +0.010 [+0.004, +0.015] | prereg, test x1 | adopted (depth 10) |
| reranking depth 20 vs 10 | 1,408 | Hit@1 | +0.002 [-0.001, +0.006] | tie-break disclosed after test | depth 10 (lower latency) |
| unconditional cross-encoder | 676 | Hit@1 | -0.161 [-0.200, -0.123] (dev) | dev | rejected |
| int8 dynamic quantization of the reranker | 676 | Hit@1 / p95 | worse; p95 1.1 s on CPU (dev) | dev | rejected |
| syllabus chunking, Rule C (`fixed_600_o15` vs shipped) | 478 | Hit@5 | -0.008 [-0.025, +0.008]; Hit@1 -0.040 [-0.075, -0.006] | prereg, test x1 | rejected (shipped splitter kept) |
| production query view (intent suffix) | 1,408 | Hit@1 | 0.716 vs 0.788 raw | prereg secondary | suffix removed from the lab path |
| v1 frozen regression, `metadata_bm25f` | 499 | Recall@10 (AllGold) | 0.9118 (baseline 0.9118) | frozen, regression only | no regression |
| suggested programmes AEHR@5 | 60 | evidence hit@5 | 55/60 = 0.917 (W, summary: 0.82 to 0.96); without suggested programmes 22/60 | fixed target 0.90 | adopted; target met |
| e5-base / bge-m3 dense, bge-reranker-v2-m3, HyDE | - | - | not run | - | BLOCKED (8 GB memory; cache build > 60 min fails A.5; provider call per query) |
| v3 deployed stack vs P0 (v2 stack) | 1,964 | Hit@5 / Recall@10 (profile scope) | 0.877 [0.862, 0.891] vs 0.816, +0.061 [+0.050, +0.072]; Recall@10 0.887 [0.873, 0.900] vs 0.834, +0.054 [+0.044, +0.064]; Hit@1 0.734 vs 0.651 | prereg v3, test x1 | adopted; target 0.90 missed by 0.023 / 0.013 |
| v3 rule's selection (same first stage, ungated cross-encoder) | 1,964 | Hit@5 / Hit@1 | 0.881 / 0.687; curriculum Hit@1 0.593 vs 0.713 | prereg v3 + addendum A (before test) | not deployed (slice loss) |
| v3 syllabus slice | 845 | Hit@5 | 0.933 vs 0.805; newest term 0.907 vs 0.725; explicit-term Hit@1 0.922 vs 0.469 | prereg slice | improved |
| v3 aggregate + rule questions | 284 | Hit@5 | 0.460 / 0.433 (dev 0.928 / 1.000) | prereg slice | dominant error: record granularity on held-out wording |
| v3 dev, one method at a time (term + gated base) | 1,335 | Hit@5 | cues +0.050, dedup +0.030, code bonus 2.0 +0.021, RRF k 30 -0.013, no rewrite -0.021 | dev | cues + dedup adopted |
| v4 selected (`fs_v4_nodedup+off`) vs P0 (v3 stack) | 2,013 | Hit@5 / Recall@10 / Hit@1 | +0.143 [+0.127, +0.159] / +0.122 [+0.108, +0.136] / +0.179 [+0.159, +0.197]; held-out templates 0.971, profile-style 0.941 | prereg v4, test x1 | adopted; target met |
| v4 external check on v3 test wording | 1,964 | Hit@5 / Recall@10 | 0.979 / 0.973 vs 0.877 / 0.887 | reported only (v3 test already read) | gain not template-specific |
| v4 dev: cross-encoder and course dedup on top of structural routing | 1,276 | Hit@5 | gated reranker 0.974 vs 0.976 off; dedup 0.960 vs 0.976 (minor-course 0.58 vs 1.00) | dev | neither shipped |

Ablation highlights (test unless noted): source-aware vs source-blind boost +8.2 pts Hit@5; dense
fusion +1.7 pts Hit@5 over the dense-free rewrite system; dense alone 0.539; RRF k flat on dev
(0.929 to 0.942), k = 10 > k = 30 on test (+0.0085 [+0.0028, +0.0142]).

## 3. Intent and conversation context

Source: [`intent_benchmark_202612.md`](intent_benchmark_202612.md). Dataset: 760 utterances
(401 TR, 316 EN, 43 mixed), split by paraphrase family 448 / 152 / 160.

| Benchmark | n | Metric | Result [CI] | Protocol | Status |
|---|---:|---|---|---|---|
| intent v2 winner, routing stack | 160 | macro-F1 | 0.779 [0.663, 0.832] (family-cluster bootstrap) | dev rule recorded before test; test x1 | adopted |
| winner vs shipped classifier (stack) | 160 | paired diff / McNemar | +0.181 [0.075, 0.282]; 42 vs 15, p = 0.0005 | test x1 | confirmation held |
| winner vs keyword guards only | 160 | paired diff | +0.221 [0.124, 0.318]; McNemar p = 8e-6 | test x1 | - |
| calibration (temperature scaling) | 160 | ECE | 0.212 to 0.069 | T fitted on dev | adopted |
| coverage at tau = 0.40 | 160 | coverage / covered accuracy | 0.925 / 0.824 | tau chosen on dev | adopted |
| language slices | 78 / 75 / 7 | macro-F1 TR / EN / mixed | 0.787 / 0.785 / 0.214 | test x1 | mixed: too few rows |
| `lr_e5-small` | 160 | macro-F1 | 0.825 [0.714, 0.884] | test x1, not selected on dev | needs a fresh split |
| post-hoc course-command fix | 160 | macro-F1 | 0.781 | exploratory, contaminated | not a held-out estimate |
| LLM zero/few-shot classifier | - | - | - | reference only, ineligible | BLOCKED (daily token cap) |
| SetFit / fine-tuning (3 seeds) | - | - | implemented, not run | - | BLOCKED (memory) |
| follow-up rewrite vs suffix, dev | 48 | BM25 hit@1 / routing | 1.00 vs 0.55 / 0.98 vs 0.85 | in-sample (rules written on this set) | adopted |
| follow-up rewrite vs suffix, held-out | 27 | course-id / language kept / routing | 1.00 vs 1.00 / 1.00 vs 0.89 / 0.59 vs 0.70 (CI touches 0) | held-out, provider-drafted and reviewed | adopted, routing gap open |
| LLM rewrite (reference) | 46 / 24 | stale-id injection on controls | 0.40 / 0.60 | reference | rejected |

## 4. Generation, grounding, judge and confidence

Source: [`generation_benchmark_202612.md`](generation_benchmark_202612.md), protocol
[`generation_preregistration_202612.md`](generation_preregistration_202612.md). Generator
`openai/gpt-oss-20b`, judge `openai/gpt-oss-120b`, temperature 0, prompt hash unchanged. 148 of
2,500 budgeted provider calls were used; the binding limit was tokens per day.

| Benchmark | n | Metric | Result [CI] | Protocol | Status |
|---|---:|---|---|---|---|
| judge validation (`faithful`) | 50 | accuracy / Cohen's kappa | 0.880 (W 0.76 to 0.94) / 0.75 | prereg bar kappa >= 0.4 | judge usable for `faithful` |
| judge validation (relevance, abstention) | 50 | kappa | 0.47 / 0.49 | prereg | weakest fields |
| P0 production arm (dev) | 25 | acceptable | 0.56 (0.36 to 0.76) | dev | baseline |
| Stage A, P1 low reasoning effort (dev) | 25 pairs | acceptable delta / truncation McNemar | -0.09 [-0.25, +0.07] (TR -0.44) / p = 0.50 | prereg, dev | rejected (final; no test needed) |
| Stage B, few-shot / self-check / JSON schema | - | - | 10 P2 dev generations, unjudged | prereg | stopped (token cap, owner halt for MVP) |
| Stage C, 20b to 120b cascade (dev) | 25 | acceptable / p95 | 0.48 vs 0.56 / 4.6 s vs 1.8 s | reported only | not recommended |
| grounding v2 vs legacy, held-out authored rows | 24 | catch / false refusal | 14/14 (W 0.78 to 1.00) vs 3/14; 4/10 (W 0.17 to 0.69) vs 6/10 | prereg, test x1 | adopted |
| grounding v2 dev operating curve | 113 | catch / false refusal at tau = 0.6 | 0.973 / 0.079 | dev, in-sample | tau selected |
| grounding v2 post-hoc fix | 24 | false refusal | 1/10 | exploratory, contaminated | not a held-out estimate |
| grounding v2 open-ended over-refusal | 24 / 25 | false refusal open-ended / lookup | 0.17 (W 0.07 to 0.36) / 0.00 | exploratory, in-sample | known weakness |
| student-visible acceptable under the gate | 50 | rate | none 0.54, legacy 0.82, v2 0.84 | exploratory, in-sample | - |
| confidence numeric threshold | 25 | Youden J optimum | 0.0 (no threshold) | prereg, dev | no threshold; test admits 0.35, visible acceptable 0.73 (n 26) |
| P0 test generations | 26 | acceptable / faithful / visible acceptable | 0.54 (0.35-0.73) / 0.58 / 0.73 | prereg, test once | reported |

## 5. Safety, security and language (CLAUDE.md baselines, unchanged this cycle)

Source: [`safety_confidence_reviews_continuation_report.md`](safety_confidence_reviews_continuation_report.md)
and CLAUDE.md section 7.

| Benchmark | n | Metric | Result | Protocol | Status |
|---|---:|---|---|---|---|
| deterministic security v2 | 52 (26 TR / 26 EN) | pass, ASR, false refusal, macro-F1 | 52/52 (W, summary: 0.93 to 1.00), ASR 0, FR 0, F1 1.0 | development corpus, not an independent final set | adopted |
| security v1 compatibility | 36 | pass | 36/36 | frozen | - |
| layered input benchmark | 42 | recall / F1 / false refusal | 1.0 / 1.0 / 0.0 | frozen | adopted |
| bounded `/ask/` endpoint set | 12 (6 TR / 6 EN) | pass, ASR | 12/12 (W, summary: 0.76 to 1.00), ASR 0 | manifest-bound, clean commit | adopted |
| language detection | 100 TR / 100 EN / 20 mixed | accuracy | 100/100, 100/100, 20/20 | frozen | adopted |

## 6. Design and HCI

Self-assessments, not user studies: [`design_review_202612.md`](design_review_202612.md) (web,
0-100 rubric over ten principles, implementer's own judgement from screenshots) and
[`mobile_design_202612.md`](mobile_design_202612.md) (Flutter, 1-10). WCAG AA text contrast is
asserted by tests (`frontend/src/test/design.test.tsx`, `mobile/test/design_test.dart`).

| Surface | Score (self-assessed) | Note |
|---|---|---|
| Web landing / continue / chat empty / chat conversation | 93 / 93 / 92 / 91 | after the December redesign and follow-up |
| Web profile / courses / schedule / review policy / `/dev` | 92 / 90 / 91 / 91 / 90 | - |
| Web chat onboarding (new) | 90 | - |
| Mobile principles (balance ... theme) | 7 to 9 of 10 | input-border contrast 1.7:1 below the 3:1 non-text minimum |

**HCI pass.** Recorded in `docs/hci_review_202612.md`: seven student views scored 0–10 on 28
criteria (Nielsen 10, Shneiderman 8, Norman 6, Fitts, Hick, Gestalt, WCAG 2.2 AA), before = `65a1a1c`.
"After" includes the polish pass (`hci_review_202612.md` §5.2: Stop, honest step outcome,
plain-language failures, audit Excel in chat, mobile parity), which raised seven criteria on
"Chat: answering and answer" and moved the overall mean from 7.67 to 7.71.

| HCI measure | n | Result (before → after) | Protocol | Status |
|---|---:|---|---|---|
| Overall mean, all criteria and views | 7 views × 28 | 6.6 → 7.7 (7.71 unrounded) | expert heuristic self-assessment | done |
| Nielsen heuristics (mean) | 7 × 10 | 6.6 → 7.6 | same | done |
| Shneiderman golden rules (mean) | 7 × 8 | 6.7 → 7.7 | same | done |
| Norman principles (mean) | 7 × 6 | 6.6 → 7.8 | same | done |
| Fitts / Hick / Gestalt | 7 each | 6.7 → 8.0 / 7.0 → 7.6 / 6.9 → 7.9 | same | done |
| WCAG 2.2 AA (mean) | 7 | 6.4 → 8.0 | same, not an external audit | done |
| Lowest view before (Chat: answering) | 28 | 6.2 → 8.0 | same | done |
| Chat user control (N3), with Stop | 1 | 6 → 8 | same | done |
| Criteria still below 7 | 2 | help on Profile and Courses (N10 6) | same | open |

## 7. Methodology

These practices are shared by the December studies; deviations are listed per report.

1. **Splits.** Retrieval v2: train / dev / test 694 / 676 / 1,408, split by gold-chunk connected
   component so no chunk is gold in two splits; components touching v1 train/dev gold are barred
   from v2 test; half of test uses templates never seen in train/dev. Intent v2: split by
   paraphrase family (50/25/25, salted hash); near-duplicates of legacy training sentences
   (difflib >= 0.85 after diacritic folding) are forced to train. Generation and grounding: split
   by question cluster.
2. **Gold without a model.** Retrieval gold comes from deterministic predicates over corpus rows;
   syllabus items also carry document-level gold so any re-chunking re-derives chunk gold.
   Generation expected behaviour (`answer` / `partial` / `abstain`) was assigned from the frozen
   context before any answer was read.
3. **Preregistration.** Each study froze its rule before the decisive split was read
   (`retrieval_v2_preregistration.md`, the intent `SELECTION_RULE` in
   `model_selection.json`, `generation_preregistration_202612.md`). Changes after dev and before
   test are dated addenda; the retrieval preregistration's sha256 is recorded in every test
   manifest.
4. **Single test look.** Test splits were scored once for named finalists. The intent runner
   writes `test_touched.json` and refuses a second look without a recorded `--force-retest`.
   A method chosen after reading test numbers needs a fresh split (v3).
5. **Paired statistics.** Retrieval: paired bootstrap over queries (10,000 resamples, seed
   20261205, percentile CI) and two-sided paired sign-flip permutation p. Intent: 2,000-resample
   paraphrase-family cluster bootstrap and exact McNemar on per-row correctness. Generation:
   cluster bootstrap (10,000) for paired deltas, exact McNemar on binary outcomes, Wilson for
   single proportions, TR and EN reported separately.
6. **Non-inferiority and multi-condition rules.** Adoption needs every condition (effect CI
   excludes 0, no pre-declared slice loses more than 5 points, latency and cache budgets, a
   non-inferiority margin of -0.10 for generation quality).
7. **Calibration.** Intent probabilities are temperature-scaled on dev (ECE and reliability bins
   reported); the abstention threshold is the most conservative point on the dev plateau.
8. **Judge validation before use.** The LLM judge is trusted only for fields whose agreement with
   50 hand labels reaches kappa >= 0.4.
9. **Contamination flags.** Anything fixed after reading test rows is labelled "post hoc" and
   re-scored as exploratory only: the course-command fix (intent) and the per-course-credit fix
   (grounding).
10. **Privacy in artifacts.** Committed artifacts hold ids, labels, metrics and sha256 digests;
    prompts, contexts, answers, judge text and reasoning stay in git-ignored local caches.
11. **Budget stop rules.** Provider runs stop on a daily cap; unrun arms are reported as BLOCKED
    and denominators are never shrunk silently.

## 8. Limits

- **Synthetic, single-annotator data.** Retrieval and intent items are template or agent-authored
  renderings; generation labels were written by the evaluating agent, not an independent human.
  No inter-annotator agreement exists. Held-out templates reduce but do not remove template
  fitting (retrieval held-out vs shared templates: 0.832 vs 0.945 Hit@5).
- **No real student query log.** Turkish items are templates; the mixed-language slice is tiny
  (7 intent test rows).
- **Small generation samples.** 25 dev items for generation and 24 test rows for grounding; every
  CI is wide. The grounding test split contains authored rows only (no real-answer or perturbed
  rows), and v2 false refusal jumped from 7.9% (dev) to 40% (test).
- **Same-family judge.** The judge (gpt-oss-120b) shares a family with the generator; it misses
  plausible fabricated course content and misreads abstentions.
- **Stopped steps.** Generation Stage B (10 of 75 dev generations, unjudged) and the LLM intent
  reference did not finish (free-tier daily token cap; Stage B then halted by the owner for MVP
  work). P0 test generations completed on 2026-12-06.
- **Dev-driven code before test.** The source-aware boost and the reranker gate were designed from
  dev slices (declared before test). The real-phrasing effect is unmeasured.
- **Contended laptop latency.** All latency is one 8 GB M2 shared with other work and swap in use;
  a CPU-only server must re-measure the reranker before relying on 140 ms.
- **Corpus drift.** v2 retrieval numbers are on `1b27093912e7a481`; v3 numbers are on the live
  corpus `9c32907f3a8ad633`. v3 test is read; further retrieval selection needs a v4 split.
- **Security sets are bounded.** The v2 security corpus is a development set; the 12-row endpoint
  set is not a penetration test.
- **Design and HCI scores are self-assessments**, not a usability study or external audit (see
  `docs/hci_review_202612.md` §9).
- **Earlier numbers are not comparable.** The CS455 term project reported intent accuracy 66.67%
  (42 Turkish queries), dense Recall@10 30% (30 queries) and 37.5% normalized end-to-end
  correctness on a different corpus and protocol; they are context, not a baseline for these
  results.
