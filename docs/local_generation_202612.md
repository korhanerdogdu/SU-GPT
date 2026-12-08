# Local generation (December 2026): Llama 3.1 8B Instruct, MLX 3-bit

Development, tests and evaluation now run on a local generator so the hosted provider's daily
allowance is never spent by accident. This report registers the local prompt, gives the measured
baseline on the frozen generation set and states what is and is not comparable with the hosted
results in [`generation_benchmark_202612.md`](generation_benchmark_202612.md).

## 1. Configuration

| Item | Value |
|---|---|
| Weights | `meta-llama/Llama-3.1-8B-Instruct`, bf16 safetensors (index sha256 prefix `146776fce3f6db11`) |
| Runtime | MLX 0.32.5 / mlx-lm 0.32.2, streaming per-tensor quantization, 3 bits, group 64 (3.5 GB) |
| Host | 13" M2, 8 GB unified memory (4-bit swapped to 2 tok/s; 3-bit decodes 17-20 tok/s) |
| Decoding | greedy, repetition penalty 1.1 over 64 tokens, 8-bit KV cache, 512 new tokens |
| Prompt | `local_compact_v1` (sha256 prefixes TR `dab1be9c566be4cc`, EN `da5cae1be747b57c`), chat system + user messages |
| Post-processing | grounding v2, sentence pruning (`prune_unsupported`), degeneration guard, confidence admission |
| Server | `local_llm/mlx_server.py`, loopback only, no fallback to a hosted provider |

Why a separate prompt: the frozen application prompt (~2,000 instruction tokens, preregistered for
hosted reasoning models) is copied back verbatim by the 3-bit model instead of being followed. The
frozen prompt and its hash are unchanged and still serve every hosted provider.

## 2. Protocol

- Items: `data/benchmark/generation_eval_v1.jsonl`, rows that reach the generator; dev 25, test 26.
  Frozen contexts (`context_sha256`) are the same bytes the hosted arms saw.
- Runner: `server/evaluation/local_generation_benchmark.py` (`generate`, `analyze`). It waits until
  the model is idle and pauses between items, so chat is delayed by at most one item.
- Grading: the section-5 rubric of the hosted report. `acceptable` = no unsupported
  Sabancı-specific claim, relevance >= 1 (of 2), abstention consistent with the hand label; empty
  answers count as unacceptable. Labels are hand labels written from the cached answer and the
  frozen evidence by Claude Opus 5.5, which is not the generator. The validated
  gpt-oss-120b judge (kappa 0.75) was not called: no hosted or paid judge calls were allowed.
- `served_acceptable`: what the student sees after production post-processing. An answer the
  confidence gate refuses becomes a full abstention (acceptable unless an answer was due); a
  pruned answer is judged as pruned.
- Deterministic signals (language match, grounding v2, admission, pruning, degeneration) are
  computed in code from the same answers.
- CIs: 95% bootstrap (10,000 resamples, seed 20261205), `rag_eval.mean_ci`.

Comparability. Same items, contexts and rubric as the hosted P0 arm; different generator, prompt,
token limit and grader. The hosted judge disagreed with the hand grader on 2 of 10 re-graded P0
answers (both "information is not in the syllabus" answers, which the judge scored as not
abstaining), so cross-grader differences of about 0.2 on n = 10 are within grader noise.

## 3. Stage B answers, scored without regeneration

The 10 `P2_few_shot` dev answers generated before the token cap were never judged. Their cached
text was scored with the same rubric, and P0 on the same 10 items was re-graded by the same grader
(`outputs/local_generation_202612/stage_b_handscore.json`):

| Arm, same 10 dev items | Acceptable | Grader |
|---|---|---|
| P2 few-shot (20b) | 0.70 | hand |
| P0 structured_lookup (20b) | 0.70 | hand |
| P0 structured_lookup (20b) | 0.50 | gpt-oss-120b judge (original) |

No difference between the prompt arms; Stage B remains without a decision.

## 4. Local baseline (dev, n = 25)

| Metric | Local L0 (3-bit, v1 prompt) | Hosted P0 (20b, frozen prompt), for reference |
|---|---|---|
| Acceptable (raw answer) | **0.72** [0.56, 0.88] | 0.56 [0.36, 0.76] (judge) |
| Acceptable (served) | **0.80** [0.64, 0.96] | n/a |
| Faithful (no unsupported claim) | 0.80 [0.64, 0.96] | 0.68 |
| Answer correct (answer items, n = 19) | 0.47 [0.26, 0.68] | n/a |
| Abstention correct | 0.88 [0.76, 1.00] | n/a |
| Language match (all / Turkish) | 1.00 / 1.00 (n = 25 / 9) | 0.92 (P0 test) |
| Grounding v2 pass, raw / served | 0.72 / 0.80 | n/a |
| Empty / truncated | 0.00 / 0.04 | 0.16 / 0.08 |
| Latency p50 / p95 | 14.9 s / 26.5 s | 1.1 s / 1.8 s |

By question type (served acceptable): lookup 9/9, syllabus content 4/4, false premise 2/2,
program explanation 2/3, advice 2/4, unanswerable 1/2, comparison 0/1.

Dominant failure: the frozen context for open advice questions holds unrelated rows (MGMT 491 for
"security" or "IE or CS?"), and the local model talks about them instead of saying the sources do
not answer. Second: minor-requirement answers that list one section and omit the others (correct
but incomplete; `answer_correct` 0.47).

## 5. Changes measured on dev

| Change | Effect on dev |
|---|---|
| Degeneration guard (`is_degenerate`: cut at the limit, a line repeated 3x, or < 45% distinct word 4-grams) | 1/25 dev answers looped; it is now refused instead of pruned into fragments. 0 of 89 cached hosted answers flagged. |
| Sentence pruning | 2/25 answers pruned; neither became acceptable (the remaining sentences were off-topic), so pruning is kept for single invented details but is not a quality lever here. |
| Prompt `local_compact_v2` (three added rules: ignore sources about another course or programme, correct a false assumption, list every requirement section) | **Rejected.** Acceptable 0.60 [0.40, 0.80] vs 0.72; paired delta -0.11 [-0.25, 0.00] (cluster bootstrap, 22 clusters); served 0.64 vs 0.80. Completeness rose (answer correct 0.53 vs 0.47; minor answers list all sections) but the 3-bit model echoed the new conditional rules ("Bu sorunun cevabı kaynaklarda yoksa ...") and invented more. `LOCAL_PROMPT_VERSION` stays v1 (pinned by a test). |

## 6. Test (n = 26, scored once, configuration fixed on dev: v1 prompt, pruning, degeneration guard)

| Metric | Local L0, test | Hosted P0 (20b), test, earlier report |
|---|---|---|
| Acceptable (raw) | **0.54** [0.35, 0.73] | 0.54 [0.35, 0.73] (judge) |
| Acceptable (served) | **0.62** [0.42, 0.81] | n/a |
| Faithful | 0.62 [0.42, 0.81] | 0.58 |
| Answer correct (answer items, n = 19) | 0.37 [0.16, 0.58] | n/a |
| Abstention correct | 0.81 [0.65, 0.96] | n/a |
| Language match, all / Turkish | **1.00** / 1.00 (n = 26 / 6) | 0.92 |
| Grounding v2 pass, raw / served | 0.50 / 0.62 | n/a |
| Empty / truncated / pruned | 0.00 / 0.00 / 0.12 | n/a |
| Latency p50 / p95 | 12.3 s / 23.0 s | about 1 s |

By question type (served acceptable): lookup 7/8, syllabus content 2/4, comparison 2/4,
program explanation 2/4, unanswerable 1/3, false premise 1/2, advice 1/1.

Reading: on the same frozen contexts a 3-bit 8B model on a laptop matches the hosted 20b
generator's acceptability (0.54 vs 0.54, different graders) and beats it on language match and
empty answers, at about 12x the latency. It does not reach the 0.90 targets.

## 7. Gap to the 0.90 targets and its causes

| Target | Value (test) | Gap | Dominant cause |
|---|---|---|---|
| Acceptable >= 0.90 | 0.54 raw / 0.62 served | -0.28 to -0.36 | answers built on off-topic context; invented comparisons and workload judgements |
| Faithfulness >= 0.90 | 0.62 | -0.28 | lexical grounding passes a wrong relation built from supported words (e.g. "two from the FENS pool" where the rule says MATH-coded; a pass-rate question answered with pool rules) |
| Turkish language match >= 0.90 | 1.00 (n = 6 test, 9 dev) | met | n is small |
| Recall@k / Hit@k >= 0.90 | see `evaluation_summary_202612.md` (retrieval v3) | | |

What moves the served number in the product is routing, not the generator: of the 10 test
failures, the suggested-plan question (`gen039`) is now answered deterministically from the plan
file (`modules/suggested_plan.py`), and minor-requirement questions are answered from the
official minor profile rows (`modules/minor_lookup.py`, section 8); the frozen set measures only
the generator path. A relation-level
check (subject-predicate-object against the structured row, not word overlap) is the next
grounding experiment; an NLI model needs a download and memory this host does not have.

## 8. Deterministic routing added after the measurement

Two lookups now answer questions the frozen set sent to the generator:

- `modules/minor_lookup.py`: minor requirements (every section with min SU and course count, the
  total, the pools, the official page link) and "does course X count toward minor Y" from the
  official minor rows; term from the question, else the student's entry term, else the latest.
- `modules/suggested_plan.py`: year, semester, course or fast-track rows of the official
  suggested plan, with the plan PDF link and the non-binding note.
- `modules/syllabus_facts.py`: "how is CS 412 graded / which textbook" when no published
  section of the course's syllabus for the term mentions it (1,265 of 1,276 202601 records list
  only instructors and learning outcomes): the absence is stated with the instructors and links;
  a syllabus that may cover it goes on to retrieval. Added after a live answer invented a
  grading scheme from the learning outcomes; the degeneration guard now also refuses an answer
  whose prose sentences repeat (one three times or two twice; table rows excluded; 0 of 89
  cached hosted answers flagged).

A routing bug was fixed at the same time: `compare_courses` (graduation contribution) also caught
topic comparisons ("CS 300 ile CS 301 arasındaki fark ne?", "compare the syllabi of CS 412 and
CS 445"); those now go to retrieval.

| Served acceptable, routing-aware | dev (n = 25) | test (n = 26) |
|---|---|---|
| Items answered by a lookup | 10 (3 syllabus-absence, already acceptable when served) | 4 |
| Served acceptable | **0.84** [0.68, 0.96] | **0.65** [0.46, 0.85] |

Lookup answers were checked by hand against the rows. Two of them (`gen036`, `gen_q015`) were
labelled "abstain" because their frozen context lacked the minor; with the official rows the
correct behaviour is to answer, and they are counted as acceptable. Protocol caveat: the lookups
were written after the test answers had been read, so the routing-aware test figure is not a
clean held-out measurement; the clean test figures are those of section 6. Artifact:
`outputs/local_generation_202612/routing_aware_served.json`.
