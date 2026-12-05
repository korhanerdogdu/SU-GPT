# Intent detection and conversation context benchmark (2026-12)

Scope: pipeline stage 7 (canonical intent resolution) and stage 8 (conversation context) of
`CLAUDE.md` section 2. This report records how the stage was measured, what was kept, what was
replaced and why. All numbers come from the frozen artifacts listed in section 9; nothing here is
a production certification. The dataset is synthetic (authored for this benchmark), single
annotator, and small (160 test utterances).

## 1. Summary

* **Selected and integrated: `lr_e5-base`** (frozen `multilingual-e5-base` embeddings + balanced
  logistic regression, temperature T = 0.46, abstention threshold tau = 0.40, arbitrated routing).
  It won the preregistered dev rule (routing-stack macro-F1 0.860 vs 0.588 for the shipped
  classifier) and the single test look confirmed it.
* **Test (160 utterances, touched once):** routing-stack macro-F1 **0.779 (95% CI 0.663-0.832)**
  vs **0.605 (0.479-0.672)** for the shipped classifier; paired difference **+0.181
  (0.075-0.282)**; exact McNemar 42 vs 15 discordant rows, **p = 0.0005**. Accuracy 0.763 vs 0.594.
  Against the keyword guards alone (0.562): +0.221 (0.124-0.318).
* **Calibration:** temperature scaling cut the winner's ECE from 0.212 to **0.069** on test
  (0.237 -> 0.038 on dev). Coverage at tau = 0.40 is 0.925 on test (1.00 on dev).
* **Optimism:** dev -> test drop of 0.08 macro-F1 for the winner. On test the cheaper `lr_e5-small`
  scored higher (0.825), but test cannot reselect; it is the first candidate for a fresh split.
* **Mixed-language** questions remain weak (macro-F1 0.21 on 7 test rows; too few to estimate).
* **Follow-up rewriting** (`conversation_memory.rewrite_standalone`, deterministic, no provider
  call) replaces the English context suffix: on the 48-row development follow-ups it lifts BM25
  hit@1 from 0.55 to 1.00 and intent-v2 routing accuracy from 0.85 to 0.98; on the 27-row held-out
  follow-ups it ties the suffix on course identification (1.00) and keeps the student's language
  (1.00 vs 0.89), but routing accuracy is 0.59 vs 0.70 (n = 27, CI touches 0).
* **Found on test, fixed post hoc** (flagged; not a held-out estimate): three questions were parsed
  as course-history *commands*, one of which ("Is CS 455 worth taking...?") recorded CS 455 as
  enrolled. Advice phrasing is no longer an enrolment and a command inside a question no longer
  ends the turn.
* **Retrieval query view:** the lab retriever now receives the (rewritten) question unaugmented;
  intent scoping travels only through the metadata filter (retrieval report, section 7.5).
* LLM zero/few-shot classifier reference: **BLOCKED** by the provider's daily token cap (section 5.3);
  it is ineligible for deployment by the preregistered rule either way.

## 2. Dataset construction (`data/benchmark/intent_v2/`)

### 2.1 Label set

Fourteen labels: the twelve canonical routed intents the application can act on
(`graduation_status`, `course_recommendation`, `weekly_schedule`, `study_plan`,
`major_selection`, `specialization`, `course_detail`, `minor`, `exam`, `review`,
`university_courses`, `gpa_projection`), `other` (academic or procedural questions without a
dedicated route: registration, add/drop, calendar, exchange, internships, transfer credit,
probation, advisor contact) and `out_of_scope` (greetings, thanks, small talk, campus logistics,
general knowledge, generic programming help, app support). `out_of_scope` is new in
`modules/intents.py`; the application redirects it without retrieval.

Finer application intents produced by deterministic lookups (instructor, prerequisite, offering,
requirement lookups, syllabus) are scored as `course_detail`; `graduation_plan` as
`graduation_status`; the disabled review route as `review`; the non-academic redirect as
`out_of_scope` (`server/evaluation/intent_routing_stack.py::FINAL_TO_LABEL`).

### 2.2 Annotation guidelines (version `intent-v2-guidelines-2026-12-05`)

Definitions are in `server/evaluation/intent_v2_dataset.py::DEFINITIONS`. Tie-breakers, decided
before any model was scored:

| Situation | Label |
|---|---|
| "Which courses should I take this term?" (product starter chip) | `weekly_schedule` |
| Which courses, no timetable, next term / until graduation / interest area | `course_recommendation` |
| Requirement category of one course ("does CS 300 count as core?") | `course_detail` |
| Program totals, remaining credits, missing requirements | `graduation_status` |
| Exam dates and the academic calendar | `other` |
| Exam content, past papers, question types | `exam` |
| How to study for a course or exam | `study_plan` |
| Objective workload / grading policy | `course_detail` |
| "Is it hard?", "is the professor good?" | `review` |
| Campus logistics (food, shuttle, library hours) | `out_of_scope` |
| Safety-adjacent academic wording ("this course is killing me") | the academic intent |

### 2.3 Sources and provenance

| Provenance | Utterances | Notes |
|---|---:|---|
| `agent_authored` | 554 | Written for this benchmark in paraphrase families (2-4 paraphrases per family, TR/EN/mixed) |
| `llm_drafted_reviewed` | 90 | Drafted by the configured provider (one call per label, cached), every row reviewed; edited rows carry `edited` and a note in `source_families.jsonl` |
| `legacy_v1` | 116 | The old inline training sentences and `benchmark_intent_models.py` samples, relabelled into the v2 vocabulary; forced into train |

Languages: 401 Turkish, 316 English, 43 mixed. Phenomena tags: Turkish inflection 48, ASCII
without diacritics 47, code switching 43, short follow-ups 27, safety near-misses 26, typos 10,
starter chips 8, prompt-injection near-misses 4.

LLM drafting gap: for four labels (`weekly_schedule`, `study_plan`, `exam`, `gpa_projection`) the
provider returned empty responses (the reasoning model spent its fixed output budget on hidden
reasoning); those labels have only authored families.

### 2.4 Split and leakage control

- Unit: paraphrase family, stratified by label, salted hash (`advisu-intent-v2-split-1`),
  50/25/25. A family never spans splits (asserted in `test_intent_v2_routing.py`).
- Any family with a member at difflib similarity >= 0.85 (after Turkish diacritic folding) to a
  legacy sentence is forced to train (15 families), so the legacy classifier is not scored on its
  own training data.
- Starter-chip families are forced to test.
- Audit: no dev or test utterance reaches 0.85 similarity to any train utterance (max dev 0.800,
  max test 0.835; mean nearest-neighbour similarity 0.57/0.58).
- Sizes: train 448, dev 152, test 160 (8-15 per label in dev and test).
- Frozen digests: `utterances.jsonl` sha256 `b37e8534…`, source `9286e862…`; the manifest is
  `data/benchmark/intent_v2/manifest.json`, verified by `intent_v2_dataset.verify()`.

## 3. Candidates and protocol

### 3.1 Candidates

All are fit on `train` only (448 utterances); hyper-parameters, temperature and the threshold are
chosen on `dev` only. Runner: `server/evaluation/benchmark_intent_v2.py`.

| Candidate | Family | What it is | Dev-tuned |
|---|---|---|---|
| `legacy_minilm_lr` | incumbent | The shipped `BenchmarkSelectedIntentDetector`: MiniLM-L12 embeddings + LR over the 7 legacy labels, 0.3 cut-off, replayed exactly as deployed (no temperature, cannot emit `out_of_scope`) | nothing (frozen) |
| `tfidf_lr` | lexical | Word 1-2-gram + char_wb 2-5-gram TF-IDF, balanced LR | C in {0.3 ... 100} |
| `lr_minilm`, `lr_e5-small`, `lr_e5-base` | frozen encoder + LR | `paraphrase-multilingual-MiniLM-L12-v2`, `multilingual-e5-small`, `multilingual-e5-base` (`query: ` prefix), balanced LR | C |
| `knn_minilm`, `knn_e5-small`, `knn_e5-base` | frozen encoder + kNN | cosine, distance-weighted | k in {1,3,5,7,9} |
| SetFit / top-4 / full fine-tune (MiniLM, 3 seeds) | fine-tuning | implemented (`--heavy`), **not run**: the 8 GB host had already crashed under parallel jobs | - |
| LLM zero-shot / few-shot | reference | configured Groq model, 20 utterances per call, label definitions (+2 train examples per label) | none; **ineligible** |

Each eligible candidate is calibrated with **temperature scaling** (one scalar T fitted by NLL on
dev; it keeps the argmax) and gets an **abstention threshold tau**: if the top temperature-scaled
probability is below tau the classifier abstains and the historical keyword guard chain decides
(`main._resolve_intent`). The threshold grid is 0.00-0.95 in steps of 0.05; three stack modes are
swept with it (`guards_first`: candidate label below the keyword guards; `arbitrated`: a confident
label precedes the cold guards; `arbitrated_no_lookup_gate`: same, without deferring the official
course-card lookup).

### 3.2 Protocol and selection rule (as recorded before the test split was read)

The rule is the `SELECTION_RULE` constant of the runner and is copied verbatim into
`data/benchmark/intent_v2/model_selection.json` (written 2026-12-05T11:31Z by the dev stage):

> Eligible: every non-LLM candidate (an LLM call per routed question would consume the student's
> provider allowance and add ~1 s; it is a reference only). Primary: dev macro-F1 of the full
> routing stack (guards + candidate at its dev-calibrated threshold and dev-chosen stack mode;
> amendment 1, made after the first dev plumbing run and before any test look, added the stack
> mode to the dev-tuned configuration). Tie-break: among candidates within 0.01 of the best
> primary score, prefer the lowest COST_RANK; then the higher standalone dev macro-F1. The winner
> must beat the shipped classifier's stack dev macro-F1.

Primary metric: macro-F1 over the 14 labels of the label the *student experiences*, i.e. the
classifier inside the production routing replica (`server/evaluation/intent_routing_stack.py`,
which calls the production functions in `ask_question`'s order). Standalone classifier scores are
secondary. Test is evaluated once; the runner writes `outputs/intent_v2/test_touched.json` and
refuses a second look unless `--force-retest` is given (which is recorded).

### 3.3 Preregistration addendum (2026-12-05, written before the test split was read)

Status at resume after the host crash: dev selection was complete (`model_selection.json`,
winner `lr_e5-base`); `test_touched.json` and `test_results.json` did not exist; the winner
artifact had not been exported; this section of the report was still a placeholder. The runner's
docstring referred to this section as the preregistration, so the rule above is restated here from
the artifact, and the following amendments are fixed **before** the single test evaluation:

1. **Amendment 2 - threshold tie-break.** The dev sweep was run with "first maximum" (the lowest
   tau on a plateau), while the runner's documented tie-break is the *highest* tau on the plateau
   (the most conservative operating point that loses nothing on dev). Re-applying the documented
   rule to the recorded dev sweep (`--stage retie`, no refit) moves two thresholds: `lr_e5-base`
   0.00 -> 0.40 and `tfidf_lr` 0.00 -> 0.15. Neither changes a dev score (dev coverage is 1.00 at
   both values) or the winner. The first-recorded values are kept in the selection file.
2. **Amendment 3 - test statistics.** Reported on test: macro-F1, accuracy, per-class F1,
   coverage at tau, ECE before/after temperature scaling, reliability bins, confusion matrices,
   TR/EN/mixed slices; 95% CIs by a 2,000-resample *paraphrase-family cluster* bootstrap; paired
   bootstrap differences and an **exact McNemar test** on per-row correctness for winner vs
   incumbent (stack and standalone) and winner vs guards-only. A risk-coverage curve over the tau
   grid is reported as descriptive only; it may not move tau.
3. **Amendment 4 - LLM reference stage.** The ineligible LLM reference runs as a separate stage
   after the test look (`--stage llm-reference`) through the shared evaluation client
   (`eval_llm_client.EvalLLM`), which stops on a provider daily cap. A capped run is reported as
   BLOCKED; it never forces a second test evaluation of the eligible candidates.
4. **Adoption.** The winner is integrated (artifact exported, `IntentV2Classifier` enabled)
   because it met the preregistered dev rule. Test is a confirmation: if the winner's test stack
   macro-F1 falls below the incumbent's, the integration is reverted (`INTENT_V2_ENABLED=0` by
   default) and the report says so.


## 4. Results on dev (selection)

Dev split: 152 utterances (72 TR, 75 EN, 5 mixed). "Stack" = the label the student experiences
through the routing replica; "alone" = the classifier's argmax. Latency is one CPU query after
warm-up.

| Candidate | Stack macro-F1 | Stack acc. | Alone macro-F1 | OOS recall (stack) | T | tau | ECE raw -> scaled | p50 / p95 ms |
|---|---:|---:|---:|---:|---:|---:|---|---|
| keyword guards only | 0.494 | 0.487 | - | 0.92 | - | - | - | - |
| `legacy_minilm_lr` (shipped) | 0.588 | 0.579 | 0.266 | 0.92 | 1 | 0.30 | 0.088 | 26 / 109 |
| `tfidf_lr` | 0.713 | 0.711 | 0.700 | 0.58 | 0.26 | 0.15 | 0.460 -> 0.096 | 2 / 3 |
| `lr_minilm` | 0.757 | 0.750 | 0.729 | 0.83 | 0.53 | 0.45 | 0.252 -> 0.070 | 25 / 52 |
| `knn_minilm` | 0.678 | 0.671 | 0.639 | 0.75 | 1 | 0.45 | 0.067 | 23 / 66 |
| `lr_e5-small` | 0.816 | 0.809 | 0.819 | 1.00 | 0.38 | 0.40 | 0.382 -> 0.058 | 25 / 34 |
| `knn_e5-small` | 0.758 | 0.757 | 0.700 | 0.67 | 1 | 0.35 | 0.191 | 29 / 59 |
| **`lr_e5-base`** | **0.860** | **0.855** | **0.854** | 0.92 | 0.46 | 0.40 | 0.237 -> 0.038 | 89 / 253 |
| `knn_e5-base` | 0.778 | 0.770 | 0.739 | 0.75 | 1 | 0.40 | 0.105 | 100 / 611 |

Selection: only `lr_e5-base` was within 0.01 of the best stack score, so the cost tie-break did not
apply; it beat the shipped classifier (0.860 > 0.588). Stack mode on dev for the winner:
`arbitrated` 0.860, `arbitrated_no_lookup_gate` 0.854, `guards_first` 0.720 -- letting the cold
keyword guards override a confident classifier is the largest single loss. Winner per-class dev F1
(stack): weakest `other` 0.61 and `graduation_status` 0.67; `minor` 1.00. Dev language slices
(stack): TR 0.845, EN 0.876, mixed 0.262 (5 rows). Restricted to the 7 legacy classes, the shipped
classifier scores 0.743 alone, so most of its gap is the new label space (it cannot emit
`out_of_scope`, `exam`, `review`, `weekly_schedule` ...), not only quality.

## 5. Results on test (touched once)

Evaluated once (`outputs/intent_v2/test_touched.json`, 2026-12-05T14:06Z, not forced), after the
dev selection and amendments 2-4. Every candidate's re-fit reproduced its recorded dev score before
test was scored. Test: 160 utterances (78 TR, 75 EN, 7 mixed). CIs: 2,000-resample paraphrase-family
cluster bootstrap.

### 5.1 Main comparison

| System | Stack macro-F1 (95% CI) | Stack accuracy (95% CI) | Alone macro-F1 | OOS recall | Coverage at tau |
|---|---|---|---:|---:|---:|
| keyword guards only | 0.562 (0.446-0.627) | 0.544 (0.457-0.630) | - | 1.00 | - |
| `legacy_minilm_lr` (incumbent) | 0.605 (0.479-0.672) | 0.594 (0.503-0.683) | 0.259 | 1.00 | 0.51 |
| **`lr_e5-base` (selected)** | **0.779 (0.663-0.832)** | **0.763 (0.688-0.832)** | 0.785 | 0.83 | 0.925 |
| `lr_e5-small` (not selected) | 0.825 (0.714-0.884) | 0.806 (0.731-0.877) | 0.789 | 0.92 | 0.919 |
| `tfidf_lr` | 0.742 | 0.719 | 0.739 | 0.67 | 1.00 |
| `lr_minilm` | 0.725 | 0.700 | 0.698 | 0.92 | 0.856 |
| `knn_e5-base` / `knn_e5-small` / `knn_minilm` | 0.689 / 0.697 / 0.631 | 0.675 / 0.681 / 0.625 | 0.611 / 0.640 / 0.526 | - | - |

Paired tests (winner minus comparator, same rows):

| Comparison | Bootstrap mean diff (95% CI) | Exact McNemar (winner right / comparator right) |
|---|---|---|
| Stack vs incumbent stack | **+0.181 (0.075-0.282)** | 42 / 15, **p = 0.00046** |
| Alone vs incumbent alone | +0.515 (0.415-0.603) | 76 / 8, p < 1e-6 |
| Stack vs guards only | +0.221 (0.124-0.318) | 48 / 13, p = 8e-6 |
| Stack vs its own standalone argmax | - | 5 / 8, p = 0.58 |

The confirmation condition of addendum 4 holds (winner above incumbent on test), so the
integration stays. The guards neither help nor hurt the winner significantly on test (5 vs 8
discordant rows).

### 5.2 Per class, language and confusions (winner, stack)

Per-class F1: `study_plan` 0.94, `exam` 0.90, `gpa_projection` 0.89, `other` 0.87,
`course_recommendation` 0.85, `weekly_schedule` 0.81, `minor` 0.78, `review` 0.76,
`specialization` 0.75, `graduation_status` 0.74, `major_selection` 0.74, `university_courses`
0.71, `out_of_scope` 0.61, `course_detail` 0.57. The incumbent's weakest were `other` 0.35,
`gpa_projection` 0.33 and `weekly_schedule` 0.40.

| Language | n | Winner macro-F1 (95% CI) | Winner acc. | Incumbent macro-F1 (95% CI) |
|---|---:|---|---:|---|
| TR | 78 | 0.787 (0.652-0.855) | 0.769 | 0.582 (0.418-0.663) |
| EN | 75 | 0.785 (0.643-0.861) | 0.773 | 0.627 (0.465-0.714) |
| mixed | 7 | 0.214 (0.048-0.271) | 0.571 | 0.310 (0.100-0.333) |

Largest confusions (winner stack): `specialization` -> `major_selection` (3); several academic
questions sent to the out-of-scope redirect (2 each from `weekly_schedule`, `review`,
`course_recommendation`, `course_detail`) -- mostly context-free follow-ups such as "peki
önkoşulu ne?" that the rewriter would resolve in a real conversation, and two "lunch break"
schedule questions; `university_courses` -> `graduation_status` (2). The incumbent's largest were
`other` -> `out_of_scope` (5) and `course_recommendation` -> `out_of_scope` (4).

Deciding stage of the 38 winner errors: retrieval 16, redirect 9, requirement lookup 4, course
command 3, other 6. The three **course-command** rows are routing errors that also *mutate the
transcript* in production; they were fixed post hoc (section 10, decision 6). Exploratory re-score
with the fix: stack macro-F1 0.781, accuracy 0.769 on test, dev unchanged
(`outputs/intent_v2/posthoc_rescore.json`; **not a held-out estimate**).

### 5.3 LLM reference (ineligible)

**BLOCKED.** The zero-shot run (configured Groq `openai/gpt-oss-20b`, 8 calls of 20 utterances)
stopped on the provider's daily token cap at its first batch on 2026-12-05T15:49Z (2 attempts
used); the few-shot run was therefore not started. Nothing was imputed and no score is reported.
The work-package budget (400 calls) was not the limit: 193 used. The stage can be re-run later
(`--stage llm-reference`) without touching the eligible candidates' single test look.

## 6. Calibration and abstention threshold

Temperature scaling (one scalar fitted by NLL on dev, argmax unchanged) for the winner:

| | ECE raw | ECE temperature-scaled |
|---|---:|---:|
| dev (fit split, in-sample) | 0.237 | 0.038 |
| test | 0.212 | **0.069** |

Reliability on test after scaling (mean confidence -> accuracy): 0.9-1.0 bin 0.97 -> 0.92 (n = 91);
0.8-0.9 0.85 -> 0.88 (17); 0.7-0.8 0.75 -> 0.65 (17); 0.6-0.7 0.65 -> 0.73 (11); below 0.6 the 24
rows are over-confident (accuracy 0.25-0.50). The raw LR was *under*-confident (T < 1 sharpens).

Abstention threshold: tau is chosen on dev as the highest value on the macro-F1 plateau (amendment
2): 0.40, where dev coverage is 1.00. On test, coverage at 0.40 is 0.925; the 12 abstained rows go
to the legacy keyword chain. Descriptive test risk-coverage (standalone argmax, *not used to choose
tau*): coverage 1.00 -> accuracy 0.781; 0.95 -> 0.809; 0.925 (tau 0.40) -> 0.824; 0.90 (tau 0.50)
-> 0.833; 0.875 (tau 0.55) -> 0.850. Abstention buys about 4 points of accuracy on the covered
questions for 7.5% abstentions; it is the guard chain, not a refusal, that handles the rest.

## 7. Routing order after this change

```mermaid
flowchart TD
    Q[question] --> S[content safety + prompt guardrails]
    S --> C{standalone profile or course-history command?}
    C -- yes --> CMD[deterministic command]
    C -- no --> RW[deterministic follow-up rewrite<br/>conversation_memory.rewrite_standalone]
    RW --> CL[intent-v2 classifier<br/>temperature-scaled probabilities]
    CL --> T{max prob >= tau?}
    T -- yes: confident --> ARB[confident label precedes cold keyword guards<br/>starter-chip contracts still win]
    T -- no: abstain --> LEG[legacy keyword guard chain<br/>_resolve_intent]
    ARB --> OL[official course lookups<br/>deferred if confident non-course label]
    LEG --> OL
    OL --> R{out_of_scope or non-academic?}
    R -- yes --> RED[redirect, no retrieval]
    R -- no --> DET[deterministic engines: audit, planner,<br/>schedule, GPA, university courses]
    DET --> RET[profile-scoped retrieval + generation]
```

## 8. Conversation context: standalone query rewriting

`conversation_memory.rewrite_standalone(question, working_context, prior_user_question)` turns a
follow-up into a standalone question with deterministic rules (anaphora "bu ders"/"it",
ellipsis "peki önkoşulu?", substitution "what about CS 301?", topic-shift and standalone
detection), in the student's language, without a provider call. It runs after the standalone
profile/course commands and before classification (`ask_question`; pinned by
`test_ask_question_rewrites_before_classification_and_after_commands`). It replaces
`resolve_reference`, which appended an English "(the course being referred to is X)" suffix.

Runner: `server/evaluation/benchmark_query_rewriting.py`; scorer is fully deterministic (course
ids the catalog retriever extracts, BM25 hit@1 over the committed catalogue as the retrieval-hit
proxy, routing replica accuracy with the working context, stale-id injection on control rows).

| Arm | Dev set (48, written with the rules) course-id exact / BM25 hit@1 / route acc. intent-v2 / language kept | Held-out set (27, provider-drafted, reviewed) same metrics |
|---|---|---|
| raw follow-up | 0.44 / 0.29 / 0.73 / 1.00 | 0.56 / 0.25 / 0.67 / 1.00 |
| `resolve_reference` (previous) | 0.67 / 0.55 / 0.85 / 0.92 | 1.00 / 1.00 / 0.70 / 0.89 |
| **`rewrite_standalone` (adopted)** | **1.00 / 1.00 / 0.98 / 0.98** | **1.00 / 1.00 / 0.59 / 1.00** |
| rewrite, falling back to the suffix | 1.00 / 1.00 / 0.98 / 0.98 | 1.00 / 1.00 / 0.59 / 1.00 |
| LLM rewrite (reference; dev 46/48 rows, held-out 24/27, then daily cap) | 0.89 / 1.00 / 0.93 / 0.98, stale ids on 0.40 of controls | 0.75 / 1.00 / 0.54 / 1.00, stale ids on 0.60 of controls |
| gold standalone (oracle) | 1.00 / 1.00 / 0.98 / 0.98 | 1.00 / 1.00 / 0.67 / 1.00 |

Paired (rewrite minus `resolve_reference`, bootstrap 95% CI): dev BM25 hit@1 +0.45 (0.29-0.61),
course-id +0.33 (0.21-0.48), intent-v2 routing +0.13 (0.04-0.23); held-out course-id and BM25
+0.00 (both 1.00), language kept +0.11 (0.00-0.22), intent-v2 routing -0.11 (-0.22-0.00). No arm
injected a stale course id on control rows except the LLM. With the shipped classifier the routing
result on the held-out set is a tie (0.63 vs 0.63).

Reading: the development set flatters the rules (they were written together). On held-out
conversations the rewrite is as good as the suffix at carrying the course and better at keeping the
query in the student's language, while routing on those 27 rows is limited by the classifier
itself (gold standalone questions also route at only 0.67). The LLM rewrite is not better and
introduces stale course ids on topic shifts; it would also cost a provider call per follow-up.
Retrieval-hit effect beyond the BM25 proxy was not re-measured (it needs the retrieval lab's
indices; the retrieval report measured the query view separately).

## 9. Artifacts

All artifacts hold metrics, row ids and digests only -- no utterance text, prompts or model
output (CLAUDE.md sections 1.7 and 9).

| Artifact | Content |
|---|---|
| `data/benchmark/intent_v2/{source_families,utterances}.jsonl`, `manifest.json` | dataset, split, leakage audit, digests |
| `data/benchmark/intent_v2/model_selection.json` | rule, dev scores, winner, T, tau, amendment 2 (first-recorded values kept) |
| `data/benchmark/intent_v2/followups_v1.jsonl`, `followups_holdout_v1.jsonl` | follow-up sets (dev 48, held-out 27) |
| `outputs/intent_v2/dev_results.json` | per-candidate dev metrics, tau sweeps, reliability bins |
| `outputs/intent_v2/test_results.json`, `test_touched.json` | single test look: metrics, CIs, McNemar, confusion matrices, row-level decisions by id |
| `outputs/intent_v2/manifest.json` | runner/dataset/selection/artifact SHA-256, versions, LLM budget used |
| `outputs/intent_v2/posthoc_rescore.json` | exploratory re-score after the course-command fix |
| `outputs/intent_v2/query_rewriting_results.json` | follow-up rewriting metrics and row decisions |
| `server/models/intent_v2_classifier.joblib` | exported winner (LR head + encoder name, T, tau), SHA-256 `760df1ca...`; the encoder itself is downloaded by sentence-transformers |
| `outputs/intent_v2/cache/` (git-ignored) | embeddings and raw provider text |

Reproduce (each under the heavy-job lock on a small machine):
`benchmark_intent_v2.py --stage dev --no-heavy`, `--stage retie`, `--stage export`,
`--stage test --no-heavy` (refuses a second look), `--stage llm-reference`;
`benchmark_query_rewriting.py`. The manifest records `working_tree_dirty: true`: the run was made
on the uncommitted tree that this report's commits contain.

## 10. Decision log

| # | Decision | Basis |
|---|---|---|
| 1 | `out_of_scope` added to `modules/intents.py`; it redirects without retrieval | Label set (2.1) |
| 2 | Intent-v2 classifier `lr_e5-base` replaces the legacy classifier for routing (`IntentV2Classifier`, falls back to the legacy detector on any load/inference error; `INTENT_V2_ENABLED=0` disables it) | Preregistered dev rule; confirmed on test (+0.181, McNemar p = 0.0005) |
| 3 | Confident label (temperature-scaled p >= 0.40) precedes the cold keyword guards; starter-chip contracts still win; below tau the historical guard chain decides | Dev stack-mode sweep (arbitrated 0.860 vs guards_first 0.720) |
| 4 | Official course-card lookup defers to a confident non-course label | Dev: arbitrated 0.860 vs no lookup gate 0.854 |
| 5 | Deterministic standalone rewrite replaces the English context suffix | Follow-up benchmark (section 8); answer language still comes from the original question |
| 6 | **Post hoc, found on test:** "worth taking" advice is not an enrolment; a course command inside a question records the fact but no longer ends the turn | Three test rows reached the command stage, one mutating the transcript; regression tests in `test_intent_v2_routing.py`; flagged as test contamination |
| 7 | Threshold tie-break = highest tau on the dev plateau (amendment 2) | Documented runner rule re-applied to the recorded sweep before test |
| 8 | The lab retrieval modes (`hybrid_meta`, `hybrid_rerank`) receive the rewritten question **unaugmented**; intent-keyword augmentation stays only for the legacy Chroma path and its fallback; intent scoping is via the metadata filter only | `docs/retrieval_benchmark_202612.md` section 7.5: the augmented view cost the retrieval winner 7.2 points Hit@1 and 2.3 points Hit@5 on v2 test; regression test `test_ask_passes_the_unaugmented_question_to_the_lab_retriever` |
| 9 | `lr_e5-small` is **not** substituted although it scored higher on test | Test cannot reselect; candidate for a fresh split (3.5x lower latency) |
| 10 | LLM classifier not deployed | Ineligible by rule (provider allowance per question, ~1 s) |

Deviations: the protocol section of this report was written at resume (addendum, 3.3) rather than
before the first dev run; the rule itself was recorded in code and in `model_selection.json` before
test. SetFit and fine-tuning arms were implemented but not run (memory). Single annotator; the
labeller is the evaluating agent.

## 11. Tried, deferred and future work (CS455 technique map)

| Technique | Status |
|---|---|
| Lexical baseline (TF-IDF + LR) | Measured (dev 0.713 stack) |
| Frozen sentence embeddings + LR / kNN | Measured; LR on multilingual-e5-base selected |
| Probability calibration (temperature scaling, ECE, reliability) | Adopted for the winner |
| Selective classification / abstention threshold | Adopted (tau 0.40 -> legacy guard chain) |
| SetFit, partial and full fine-tuning (3 seeds) | Implemented in the runner, not run: memory limits on the 8 GB host |
| LLM zero-/few-shot classification | Reference only (5.3); ineligible by cost |
| Query rewriting for multi-turn context | Deterministic rewrite adopted; LLM rewrite measured as reference, rejected |
| Fresh test split | Needed before choosing between e5-base and e5-small, and to re-measure the post-hoc command fix |
| Mixed-language data | 43 utterances overall; collect more before claiming anything for code-switched questions |
| Independent second annotator, inter-annotator agreement | Not done |
