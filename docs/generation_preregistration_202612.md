# Generation, grounding and confidence preregistration (2026-12, gpt-oss)

Status: **registered 2026-12-05, before any test-split generation or grounding-test result was
observed.** Development-split generation for arm `P0_baseline` had started (needed to size the
budget); no development result had been analysed when the decision rules below were fixed.

Template: `docs/openrouter_deepseek_preregistration.md`. That protocol is bound to
`llama-3.3-70b-versatile`, which Groq has retired; it stays as a historical record and is **not**
edited. Its recorded prompt hash is not changed by this protocol.

## Why a new protocol

* The configured generator is now `openai/gpt-oss-20b` (development) and the production target is
  `openai/gpt-oss-120b`. Both are reasoning models whose hidden reasoning tokens count against the
  output ceiling (`LLM_MAX_TOKENS=1024`). A smoke run on 2026-12-05 returned
  `finish_reason=length` with 727 reasoning tokens for one Turkish advice question: the
  user-visible answer was truncated.
* `modules/claim_coverage.py` refused grounded and ungrounded answers alike (lexical overlap,
  no cross-lingual support, no numeric/identifier check).
* RAG generation evaluation did not exist (technique audit score 12).

## Frozen inputs

| Item | Value |
|---|---|
| Base commit when registered | `981b4ff4f6e1a92b20d1835a7c465cb770191540` (parallel agents edit the tree; contexts are frozen by digest instead) |
| Question bank | `data/benchmark/generation_questions_v1.jsonl` SHA-256 `2909d7aa29690fb6099aec95bd9f2a34d4fa0f7799575f38e57afdb397684992` |
| Generation dataset | `data/benchmark/generation_eval_v1.jsonl` SHA-256 `c9f842c0deccaeee4f510ccab5ed6d12ae07793b234fa7882955130b83823f0b` |
| Items reaching the generator | 51 (dev 25, test 26); 136 further questions were answered by deterministic paths or abstained before generation and are out of scope |
| Split | by `cluster_id`; authored clusters dealt within category with seed `20261205`; rows from `retrieval_{dev,test}.jsonl` keep their existing split |
| Contexts | captured once through the real `/ask/` route with a provider stub (zero calls), stored by SHA-256 in the local evaluation cache, re-verified on every load |
| Expected behaviour labels | `answer` / `partial` / `abstain`, hand-assigned from the frozen context before any answer was read (dev 11/6/8, test 12/4/10) |
| Application prompt template | SHA-256 `29bae5340a76c1291005477132a55053d177a27ee8f58a462a7fbbc29d7028c3` (unchanged) |
| `structured_lookup` directive | `15a27de0228dc32279acde9e6731d5ceb16a7aa54a4efdf0f28de47323ce9cef` |
| `few_shot_grounded` directive | `59756354b8eff570affeb4ed61ddb0e36309ffab6998c5891193ddce6b2bb774` |
| `self_check` directive | `39fa8fec1e544afe8e5bdcff46552f5a7b549f8ac33d8c281cc2dcc2dc92e216` |
| `json_structured` directive | `d9d703cf1625279676ec6cc39c41a970550759130738e511ff9ac3ed9b19bff5` (+ provider JSON-schema mode, `modules/llm.py:JSON_ANSWER_SCHEMA`) |
| Temperature / output ceiling | `0` / `1024` for every arm |
| Judge | `openai/gpt-oss-120b`, reasoning effort `low`, 2048 output tokens, JSON-object mode, instructions SHA in the run manifest |

All calls go through `modules.llm_providers.build_chat_model` (Groq). Every response is cached
locally, so re-running a stage never spends budget twice.

## Arms and order

1. **Stage A - decoding.** `P0_baseline` (production: `structured_lookup`, provider-default
   reasoning effort) vs `P1_low_effort` (same prompt, `reasoning_effort=low`).
2. **Stage B - prompting** (on the Stage-A winner's decoding): `P2_few_shot`
   (`few_shot_grounded`), `P3_self_check` (`self_check`), `P4_json` (`json_structured`).
3. **Stage C - cascade.** 20b answer first; if it is truncated, empty, or fails the deterministic
   grounding gate, re-generate with `C1_120b_low` (`gpt-oss-120b`, same prompt). Reported against
   20b-only and 120b-only.
4. **Grounding** (`claim_coverage` v2) and **confidence calibration**, below.

## Metrics

Primary generation endpoint, per item: **`acceptable`** = judge finds no unsupported
institution-specific claim **and** answer relevance >= 1 of 2 **and** the abstention behaviour is
consistent with the hand label (`answer` -> not a full refusal; `abstain` -> full or partial
refusal; `partial` -> either). Empty or provider-failed answers count as not acceptable; they are
never dropped.

Secondary: RAGAS-style faithfulness (strict = generic claims count as unsupported; policy =
generic claims excluded), answer relevance, context precision, context recall (retrieval-bound,
identical across arms), abstention correctness, answer correctness on reference items, truncation
rate (`finish_reason=length`), language match, admission rate under legacy and v2 grounding,
end-to-end provider latency p50/p95, prompt/completion/reasoning tokens.

The judge is trusted only after validation: at least 50 judged development answers are labelled by
hand (faithful yes/no, relevance 0/1/2, abstained full/partial/none). Agreement (accuracy, Cohen's
kappa) is reported. If kappa for `faithful` is below 0.4 the judge-based primary endpoint is
reported as unreliable and no prompt change may be adopted on it.

## Statistics

* Paired candidate-minus-baseline mean over clusters with a 95% **cluster bootstrap** interval,
  10,000 resamples, seed `20261205`.
* Exact McNemar p-values on binary metrics as diagnostics.
* Wilson 95% intervals for single proportions.
* Overall, TR and EN reported separately.

## Decision rules

**Stage A (decoding).** Adopt `reasoning_effort=low` if, on dev, the truncation rate is lower with
exact McNemar p < 0.05 **and** the `acceptable` delta has a 95% CI lower bound > -0.10
(non-inferiority, 10-point margin) **and** provider p95 latency is not more than 20% higher. It must
then hold on test with the same three conditions. Otherwise keep the provider default.

**Stage B (prompting).** The single candidate with the highest dev `acceptable` mean (ties: fewer
completion tokens) is eligible if its dev delta vs the Stage-A configuration has a 95% CI lower
bound > 0, neither language subgroup has a delta below -0.10, and (JSON arm) at least 98% of
outputs parse. It is run once on test and adopted only if the test delta is > 0 with a 95% CI lower
bound > 0. Otherwise `structured_lookup` stays the default. An adopted directive's SHA-256 replaces
the default directive hash in the manifest; the application template hash above is unchanged.

**Stage C (cascade).** Reported only. A production model or routing change is an owner decision;
the report states quality, p50/p95 latency and tokens for 20b-only, cascade and 120b-only.

**Grounding (claim_coverage v2).** The labelled grounding set (below) is split by question
cluster into dev and test. The support threshold is chosen on dev as the value that maximises the
fabrication catch rate subject to a false-refusal rate <= 10% on supported answers; ties go to the
lower threshold. v2 replaces the legacy check if, on test, its catch rate exceeds the legacy catch
rate and its false-refusal rate does not exceed the legacy false-refusal rate by more than 2
points. Independently of the numbers, the two reported examples ("Compare the topics covered by
CS 412 and CS 445." and "NLP mi computer vision mı, hangisine yönelmeliyim?") must be admitted when
their claims are stated in the evidence and refused when a number, course code or prerequisite in
them is fabricated; these are regression tests, not tuning data.

**Confidence gate.** Only observable signals may enter (no model self-report). A numeric admission
threshold on the observable score / grounding support is selected on dev labels (maximum Youden J
for predicting `acceptable`). It is adopted only if on test it lowers the admitted-unacceptable rate
and raises the refused-acceptable rate by at most 5 points; otherwise no threshold is set
(current behaviour).

## Labelled grounding set

Sources, each row labelled `supported` or `unsupported` with an error type:

1. Real pipeline answers from the development and test arms (sentence-level labels by hand).
2. Controlled perturbations of supported real answers: fabricated number, wrong course code,
   wrong prerequisite/category, fabricated topic, plus meaning-preserving paraphrases.
3. Hand-authored cases for comparisons, advice and Turkish answers over English evidence.

Committed artifacts store labels, error types and digests; answer text derived from model outputs
stays in the local cache.

## Budget and stop rules

At most 2,500 provider calls in total. Groq free-tier limits observed on 2026-12-05: 1,000 requests
per day and 8,000 tokens per minute per model; a tokens-per-day cap is expected. The client paces
on `x-ratelimit-*` headers, backs off on 429 and **stops** on a daily cap. Stopping never shrinks
a denominator silently: unrun arms are reported as "not run"; a Stage whose test run is incomplete
is **BLOCKED**, not a tie and not a loss.

## Privacy

Committed artifacts contain item ids, labels, scores, token counts, latencies and SHA-256 digests
only - never prompts, retrieved context, answers, judge text or reasoning (CLAUDE.md sections 1.7
and 9).
