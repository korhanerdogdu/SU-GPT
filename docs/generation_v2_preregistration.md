# Local generation v2 preregistration (2026-12-09)

Written before any v2 answer was generated. The v1 local test split was scored once on
2026-12-08 (`docs/local_generation_202612.md` section 6: served acceptable 0.62, faithful 0.62).

## 1. Why v2

- v1 contexts were frozen from the retrieval stack of 2026-12-05; retrieval v4 changes what the
  generator sees.
- v1 test is read. Its dominant failures were (a) answers built from other courses' rows that
  sat in the context ("CS 300 ... değerlendirme" got ENG 300, POLS 250 and CS 532 syllabi), and
  (b) several sections of one course repeating the same syllabus text, which drives the 8B
  model to its 512-token limit; the degeneration guard then withholds the answer (observed in
  the live chat on 2026-12-09: "CS 300 dersinde hangi konular işleniyor?").

## 2. Data

- Questions: `data/benchmark/generation_questions_v2.jsonl`, 59 new questions (32 Turkish,
  27 English) in 52 clusters, eight types (syllabus content, unanswerable, programme
  explanation, advice, comparison, false premise, lookup, multi-hop); none repeats v1 wording.
- Contexts: `server/evaluation/generation_dataset_v2.py` sends each question through the real
  `/ask/` route with a capture stub (zero model calls) under the deployed configuration
  (retrieval v4 selection). Questions answered by a deterministic path never reach the
  generator and are not scored here.
- Split: clusters alternate dev/test within each type (seed 20261209). Test is generated once
  per arm (`--confirm-single-test-run`).
- `expected_behavior` (answer / abstain / partial / correct_premise) is hand-labelled from the
  frozen context before any answer exists.

## 3. Arms

| Arm | Definition |
|---|---|
| G0 | production local prompt `local_compact_v1` on the frozen context (baseline) |
| G1 | the same prompt on the context after `modules.context_focus` (drop retrieved rows about a course the question does not name unless they mention a named course; collapse identical syllabus bodies; abstain without a model call when nothing about a named course is left) |

Prompt, decoding (greedy, 512 tokens, repetition penalty 1.1), post-processing (grounding v2,
pruning, degeneration guard, admission) and model are identical between arms.

## 4. Grading and metrics

The v1 rubric (`docs/generation_benchmark_202612.md` section 5): acceptable = no unsupported
Sabancı-specific claim, relevance >= 1 of 2, abstention consistent with the hand label; empty
answers unacceptable. `served_acceptable` = what the student sees after post-processing.
Faithful = no unsupported claim. Hand labels by Claude Opus 5.5 from the answer and the frozen
evidence (not the generator); no hosted or paid judge. Labels for both arms are written from the
same evidence; the grader sees which arm produced an answer (a stated limitation).
Bootstrap 95% CIs (10,000, `rag_eval.mean_ci`).

## 5. Selection rule (dev)

G1 is adopted if, on dev, its served acceptable is at least G0's and its faithful rate is not
lower by more than 0.05, and it does not lower Turkish language match. Otherwise G0 stays.

## 6. Test

The adopted arm and G0 are generated once on test and graded with the same rubric. Targets:
served acceptable >= 0.90 and faithful >= 0.90. Missed targets are reported with the gap and the
dominant failure; nothing further is selected on v2 test.

## Addendum A (2026-12-09, before any answer was generated)

The first capture showed that only 27 of 59 questions reach the generator (the rest are answered
by deterministic paths), too few for a 0.90 claim. 45 more questions (ids `g2_060` to `g2_104`,
origin `authored_2026-12-09`; syllabus content, unanswerable course specifics, comparison, false
premise, advice, minor, multi-hop) were added and the contexts were re-frozen after the
retrieval subject-prefix fix (retrieval v4 addendum B). The split rule and arms are unchanged.

## Addendum B (2026-12-09, after dev grading of G0/G1, before any test answer)

Dev result under section 5: G1 served acceptable 0.606 vs G0 0.576, faithful 0.636 vs 0.606,
Turkish language match 1.0 for both, so **G1 is adopted** over G0. Both are far below 0.90.

Dominant dev failures: (a) five single-course syllabus questions whose correct answer was
withheld (a Turkish paraphrase of English official outcomes fails span support, or the 8B model
repeats itself to the token limit) although production already has a deterministic official
course card for the same data; its trigger missed topic / skill / aim wording; (b) six answers
that accept a false premise or assert an unsupported fact (prerequisites "none", a class average).

Arm G2 (added here): G1 plus the widened official course-card trigger in
`modules.official_lookup` (topic, skill, aim and overview wording in Turkish and English; a
question naming two different courses is not given a one-course card). Routes are re-captured
through the real `/ask/` path (`local_generation_v2 routes`, zero model calls) and stored in
`data/benchmark/generation_g2_routes_v2.json`; a routed item is answered by the official card
(no model call), every other item keeps its G1 answer (same prompt, context and greedy
decoding, so the record is reused rather than regenerated). Official cards are hand graded with
the same rubric.

Selection: G2 replaces G1 if its dev served acceptable is higher and its faithful rate is not
lower. Test: G0, G1 and the selected arm are generated once and graded; the selected arm's
numbers are the reported result. Limits: (b) has no fix in this round (the local prompt is
frozen); the two-course guard moves a few comparison questions from the card to the model, and
those questions are not in the frozen generator set.

## Results (2026-12-09)

Test, generated and graded once per arm (n = 24): G2 served acceptable 0.708 [0.542, 0.875],
faithful 0.583 [0.375, 0.792]; G0 0.500 / 0.458; G1 0.500 / 0.417. Targets 0.90 missed. Full
table and failure analysis: `local_generation_202612.md` section 9.
