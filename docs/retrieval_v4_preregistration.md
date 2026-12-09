# Retrieval v4 preregistration (2026-12-09)

Written before any v4 number was computed. The v3 test split was scored once on 2026-12-08 and
may no longer select methods (`docs/retrieval_v3_preregistration.md` section 6); v4 is a fresh
benchmark on the same live corpus (`9c32907f3a8ad633`, 38,643 chunks).

## 1. Why v4

v3 test (deployed stack): Hit@5 0.877, Recall@10 0.887, both below the 0.90 target. The misses
are concentrated, by family and template (v3 test rankings, deployed stack):

| Family, held-out wording | Hit@5 |
|---|---|
| rule | 0/52 |
| category minimum | 0/59 |
| minor profile | 0/17 |
| programme total | 0/12 |
| syllabus assessment ("How will my grade in X be computed?") | 60/89 |
| syllabus title only ("X dersi hangi becerileri kazandırmayı amaçlıyor?") | 45/65 |

The same families with shared wording score 0.93 to 1.00. Cause: the record type a question asks
for (programme profile, category summary, rule, a course's syllabus) is chosen from cue lists,
and held-out wording uses none of their words, so the 27k single-course pool rows win on mass.
These numbers were read on v3 test, which is why the method below must be judged on a new split.

## 2. Data

- Builder: `server/evaluation/build_retrieval_benchmark_v4.py`, seed 20261209, the v3 fact
  builder (deterministic gold over authoritative rows; term-aware syllabus gold; no model
  output). Output `data/benchmark/retrieval_v4_{dev,test}.jsonl`, `retrieval_v4_meta.json`.
- Split: gold-chunk connected components, stratified by family, 40% dev / 60% test; dev 1,276,
  test 2,013 (979 held-out-template items). Turkish share 0.5 (v3: 0.4).
- Every template is new; the builder refuses any v2 or v3 question.
- New: profile-style templates for the programme-scoped families (programme total, category
  minimum, rule) that name neither programme nor catalog year ("Çekirdek seçmeliler için kaç
  kredi almam gerekiyor?"), scored under the production profile scope. Course-level families
  keep the programme in the wording because the production `course_detail` scope is not
  programme-filtered (a profile-style course question would have no unique gold). Test has
  186 profile-style items.
- Held-out templates avoid the cue words of every current and candidate method ("syllabus",
  "izlence", "minimum", "toplam", "kural", "assessment", "not").

Known limitation, stated in advance: the same author wrote the v4 templates and the candidate
method. The method is structural (it routes on what the question names, from corpus-derived
lexicons) to limit this, and its effect on the v3 test wording, written before the method, is
reported as an external check (section 6).

## 3. Systems

First stages (`retrieval_lab.pipeline.FirstStageConfig`):

| Name | Definition |
|---|---|
| `fs_v2` | BM25F + e5-small, RRF k=10, deterministic rewrite, `source_aware` boost (reference) |
| `fs_v3` | + syllabus term policy, `source_aware_v3` cues, course dedup 2 (deployed; **P0** with `gated_fuse@10`) |
| `fs_v4` | `fs_v3` with `record_policy="structural_v4"` |
| `fs_v4_nodedup` | `fs_v4` without course dedup |
| `fs_v4_cb2` | `fs_v4` with course-code bonus 2.0 |

`structural_v4` (`retrieval_lab.fusion.structural_record_types`):

1. Syllabus cue (the v3 extended vocabulary) -> syllabus rows.
2. A named suggested plan or track (corpus lexicon of plan/track names) or a plan cue -> plan
   rows.
3. A named course (code, or a unique syllabus title of at least two words, corpus lexicon):
   with a requirement context (a programme name typed as a code or written out, a minor, or a
   requirement concept from the closed requirement vocabulary: credit, elective, required,
   count, category, catalog, curriculum, degree, ...) -> requirement pool rows; without one ->
   the course's syllabus. A named term alone is not requirement context for a course.
4. No course: a named requirement category (corpus category keys, English words and the
   production Turkish labels) -> that category's summary and rule rows, plus a category bonus
   (0.8 units) for rows of that category; otherwise a programme, minor, catalog year or
   requirement concept -> the programme / minor profile row.
5. Seasons ("Fall 2023") are not course codes (the shared extractor matches them; fixed only
   inside this policy so measured configurations are unchanged).

Second stages: `off`, `gated_fuse@10` (production), `fuse@10` (ungated). For `structural_v4`
the gate opens exactly when the router sends the question to syllabus or plan rows
(`fusion.structural_route`), so gate and boost cannot disagree.

## 4. Metrics

As v3: Hit@k, Recall@k (k = 1, 5, 6, 10; Recall capped at min(|gold|, k)), recall_full@10,
MRR@10; n and 95% bootstrap CIs; paired bootstrap and sign-flip permutation against P0.
Slices: family, source, language, template held-out, profile-style, hard negative, terms.

## 5. Selection rule (dev only)

Eligible if, against P0 on dev: the paired 95% CI lower bound of the Hit@5 or Recall@10 delta
is above 0; no primary metric (Hit@5, Recall@10, Hit@1) has a mean delta below -0.01; and no
source slice (curriculum, minor, suggested programme, syllabus) loses more than 0.02 Hit@5
(the per-slice guard v3 lacked; see its addendum A). Among eligible systems: highest Hit@5, then
Recall@10, then Hit@1 (3 decimals), then fewest components. None eligible -> P0 stays.
(`run_retrieval_v4.py --decide`.)

## 6. Test and external check

The selected system and P0 are scored once on v4 test (`--split test
--confirm-single-test-run`; the runner refuses a second run). Targets: Hit@5 >= 0.90 and
Recall@10 >= 0.90. If missed, the real value, gap and dominant error are reported and no further
method is selected on v4 test.

External check, reported only: the same two systems on the v3 test split (`--bench
retrieval_v3`), whose wording predates the method. It cannot select anything (v3 test is
already read); it shows whether the gain depends on v4 wording.

Production follows the selection: if a `structural_v4` system is selected it ships as
`ADVISU_LAB_RECORD_POLICY=structural_v4` with the routed gate; the decision does not depend on
the test result.

## Addendum B (2026-12-09, after the v4 test was scored)

While freezing generation v2 contexts, "MATH 201 ile MATH 203 arasında ne fark var?" was routed
to pool rows: the subject prefix `MATH` matched the Mathematics minor because the same subject
appeared twice. Fix: a subject prefix counts as a programme only if it also appears outside the
course codes (`structural_record_types`; regression test in `test_retrieval_v4_structural.py`).
The scored test numbers belong to the system before this fix. The fix was checked on v4 dev only
(`outputs/retrieval_v4/dev__subjectfix`); v4 test is not re-run.
Dev result with the fix: Hit@5 0.976, Recall@10 0.973, Hit@1 0.848 (unchanged).
