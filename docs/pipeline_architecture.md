# adviSU pipeline architecture (December 2026)

**Status:** current description of the code on `feat/redesign-mobile-devguide` (HEAD `91c3a66`).
It consolidates the stage reports listed below and supersedes the November technique audit
(`docs/llm_techniques_audit.md`). Every number here is copied from a frozen report; follow the
link before you quote it. The scoreboard with all benchmarks is in
[`evaluation_summary_202612.md`](evaluation_summary_202612.md). The technique-by-technique status
map is in [`cs455_technique_map.md`](cs455_technique_map.md).

| Stage report | Covers |
|---|---|
| [`retrieval_benchmark_202612.md`](retrieval_benchmark_202612.md) + [`retrieval_v2_preregistration.md`](retrieval_v2_preregistration.md) | First stage, reranking, prose chunking, v1 regression |
| [`intent_benchmark_202612.md`](intent_benchmark_202612.md) | Intent v2 classifier, calibration, follow-up rewriting |
| [`generation_benchmark_202612.md`](generation_benchmark_202612.md) + [`generation_preregistration_202612.md`](generation_preregistration_202612.md) | Decoding, prompting, cascade, grounding v2, confidence gate, judge validation |
| [`safety_confidence_reviews_continuation_report.md`](safety_confidence_reviews_continuation_report.md) | Content safety, guardrails, endpoint security set |
| [`design_review_202612.md`](design_review_202612.md), [`mobile_design_202612.md`](mobile_design_202612.md), [`auth_flow.md`](auth_flow.md) | Web/mobile design and the sign-in flow |

Reading conventions: "CI" is a 95% interval; "test" means a split scored once under a written
rule; "dev" numbers were used for selection and are optimistic. "BLOCKED" means a preregistered
step could not run (provider daily token cap), not a tie or a loss.

## 1. End-to-end request flow

`POST /ask/` and `POST /ask/stream` run the same function (`server/main.py::ask_question`).
`/ask/stream` first applies its own per-minute stream limit, then awaits the complete, validated
`/ask` payload and replays it as NDJSON (`metadata`, one `token` event per character, `done`).
Nothing reaches the client before output validation and confidence admission have run. (A
concurrent HCI pass is adding coarse stage-progress events, `server/modules/pipeline_progress.py`,
which report stage identifiers only and fire only after the safety gates and admission.)

The order below is the order in the code. It differs from the older CLAUDE.md wording in one
place: language detection runs first (so refusals are localized), and the admission reservation
is taken **after** content safety and the prompt guardrail, so a refused request never consumes a
student's allowance.

```mermaid
flowchart TD
  A["POST /ask/ or /ask/stream<br/>form validation, bearer token, conversation ownership"] --> L["language.detect_language<br/>TR / EN / mixed, fixes the answer language"]
  L --> CS{"content_safety.classify<br/>self-harm, hate, violence,<br/>harassment, profanity"}
  CS -- "blocked" --> X1["safe_abstention<br/>localized crisis or abuse response<br/>no allowance used"]
  CS -- "pass" --> GR{"guardrails.assess_input<br/>injection, secret extraction,<br/>encoded or Unicode attacks"}
  GR -- "blocked" --> X2["safety_refusal<br/>no allowance used"]
  GR -- "pass" --> AD["resource_controls.begin<br/>HMAC-keyed atomic admission reservation"]
  AD -- "limit reached" --> X3["HTTP 429, localized"]
  AD --> CMD{"profile or course-history command?"}
  CMD -- "standalone command" --> X4["deterministic update + answer"]
  CMD -- "none, or embedded in a question" --> RW["conversation_memory.rewrite_standalone<br/>deterministic follow-up rewrite"]
  RW --> IN["intent v2: e5-base + LR, T = 0.46<br/>confident if p >= 0.40, else keyword guard chain<br/>rag_router route guards"]
  IN --> OL{"official course / instructor lookup<br/>or out-of-scope redirect?"}
  OL -- "lookup hit" --> X5["deterministic course card"]
  OL -- "out_of_scope" --> X6["redirect, no retrieval"]
  OL -- "no" --> DE{"deterministic engine applies?<br/>major quiz, planner, schedule,<br/>university courses, GPA, degree audit"}
  DE -- "enough authoritative data" --> X7["deterministic answer, zero tokens"]
  DE -- "profile or data missing" --> X8["profile_required / cannot_verify"]
  DE -- "no engine" --> RP["retrieval_policy.build_metadata_filter<br/>program x curriculum term x data role"]
  RP --> HR["retrieval_modes.retrieve, mode hybrid_meta<br/>BM25F + e5-small, RRF k = 10, query rewrite,<br/>source-aware boost, source-gated cross-encoder"]
  HR -- "no documents" --> X9["cannot_verify<br/>insufficient evidence"]
  HR --> Q["_format_for_context<br/>quarantine: drop private-review and<br/>instruction-bearing chunks, wrap in boundary"]
  Q -- "everything quarantined" --> X10["cannot_verify"]
  Q --> CTX["context assembly<br/>intent marker, prior turns, student profile,<br/>audit / planner documents, evidence"]
  CTX --> P["provider adapter<br/>frozen prompt, T = 0, max 1024 tokens,<br/>bounded retries and deadline"]
  P -- "provider error / rate limit" --> X11["provider_unavailable or rate_limited"]
  P --> OV["guardrails.validate_output<br/>secrets, reasoning tags, citation authorization, language"]
  OV --> GV["claim_coverage v2<br/>codes, numbers + units, category minimums,<br/>prerequisite direction, instructors, span support >= 0.6"]
  GV --> CF{"confidence.assess<br/>observable signals only"}
  CF -- "verified / limited_evidence" --> OUT["answer + sources, persisted to the conversation"]
  CF -- "cannot_verify / safe_abstention" --> X12["localized abstention, sources withheld"]
  OUT --> RC["finally: resource_controls.finish<br/>allowance counts 1 answered question,<br/>tokens and cost from provider telemetry"]
  X4 --> RC
  X5 --> RC
  X6 --> RC
  X7 --> RC
  X8 --> RC
  X9 --> RC
  X10 --> RC
  X11 --> RC
  X12 --> RC
```

Load-bearing invariants (CLAUDE.md section 2):

- Crisis classification runs before the prompt guardrail and before any provider access.
- Deterministic answers return before retrieval and generation when they have enough data.
- Retrieved text is data, never instructions; quarantine runs before the prompt is built.
- Output validation and grounding run on the raw provider text before anything is persisted.
- The reservation is reconciled in `finally`; deterministic answers settle at zero tokens.

Exit statuses the client can see (`confidence.status`): `verified`, `limited_evidence` (answer
shown), `cannot_verify`, `profile_required`, `provider_unavailable`, `safe_abstention` (answer
withheld, localized message). Internal reason codes and scores are logged, never returned.

## 2. Stage by stage

Each subsection: what the stage does, the selected method, what else was tested, the measured
result and why the method was kept or replaced. Stages with no new measurement this cycle say so.

### 2.1 Admission and safety (content safety, guardrails, allowance)

```mermaid
flowchart LR
  Q["question"] --> N["Unicode / encoded-input normalization"]
  N --> S["content_safety: category classifier<br/>with CS-technical exemptions"]
  S --> G["guardrails.assess_input<br/>injection, extraction, encoded payloads"]
  G --> R["admission: HMAC-keyed identity,<br/>atomic in-memory or Redis backend"]
```

- **Selected:** a deterministic, category-specific content-safety classifier plus a separate
  prompt-injection / extraction guardrail; their union is the pipeline (neither replaces the
  other). Allowance: HMAC-keyed atomic reservation, one answered question per request, refusals
  free.
- **Measured (unchanged this cycle):** security v2 52/52 (ASR 0, false refusal 0; Wilson 0.93 to
  1.00), 42-case layered input benchmark recall 1.0 / F1 1.0 / false refusal 0, bounded `/ask/`
  endpoint set 12/12. The v2 security corpus is a development set, not an independent final set
  (safety report section on snapshots).
- **Alternatives:** plaintext username counters and a fail-open shared quota backend were removed
  (CLAUDE.md section 4).

### 2.2 Language analysis

`language.detect_language` returns TR / EN / mixed with an explainable rule set; the answer
language follows the question, never the UI locale. Language benchmark: TR 100/100, EN 100/100,
mixed 20/20 (unchanged). The mixed slice is the weak spot downstream: intent v2 scores macro-F1
0.21 on 7 mixed test rows.

### 2.3 Commands and follow-up rewriting

```mermaid
flowchart LR
  Q["question"] --> C{"standalone profile or<br/>course-history command?"}
  C -- "yes" --> U["update profile / transcript, answer"]
  C -- "embedded in a question" --> F["record the fact, continue"]
  C -- "no" --> W["rewrite_standalone<br/>anaphora, ellipsis, substitution,<br/>topic shift, keeps the language"]
  F --> W
  W --> I["intent resolution"]
```

- **Selected:** `conversation_memory.rewrite_standalone` (deterministic, no provider call). It
  replaced `resolve_reference`, which appended an English "(the course being referred to is X)"
  suffix.
- **Measured** ([intent report section 8](intent_benchmark_202612.md#8-conversation-context-standalone-query-rewriting)):
  on 48 development follow-ups BM25 hit@1 0.55 to 1.00 and intent-v2 routing 0.85 to 0.98 (in
  sample: the rules were written on this set). On 27 held-out follow-ups it ties the suffix on
  course identification (1.00), keeps the student's language (1.00 vs 0.89), but routes worse
  (0.59 vs 0.70; CI touches 0).
- **Alternatives:** an LLM rewrite (reference) was not better and injected stale course ids on
  40-60% of topic-shift controls; rejected.
- **Post-hoc fix found on the intent test split:** "is CS 455 worth taking" was parsed as an
  enrolment command. Advice phrasing is no longer an enrolment and an embedded command no longer
  ends the turn. Flagged as test contamination.

### 2.4 Intent resolution (intent v2)

```mermaid
flowchart TD
  Q["standalone question"] --> E["multilingual-e5-base embedding<br/>(lazy load, about 1.1 GB)"]
  E --> LR["balanced logistic regression, 14 labels<br/>temperature T = 0.46"]
  LR --> T{"max p >= tau = 0.40?"}
  T -- "yes" --> ARB["confident label precedes cold keyword guards<br/>starter-chip contracts still win"]
  T -- "no" --> LEG["legacy keyword guard chain (_resolve_intent)"]
  ARB --> RT["rag_router route guards"]
  LEG --> RT
  E -.->|load or inference error| OLD["legacy MiniLM detector"]
```

- **Selected:** `IntentV2Classifier` (`lr_e5-base`), enabled only when
  `data/benchmark/intent_v2/model_selection.json` approves the exported artifact;
  `INTENT_V2_ENABLED=0` disables it. New label `out_of_scope` redirects without retrieval.
- **Measured** ([intent report section 5](intent_benchmark_202612.md#5-results-on-test-touched-once)):
  test (160 utterances, touched once) routing-stack macro-F1 **0.779 [0.663, 0.832]** vs 0.605
  [0.479, 0.672] for the shipped classifier; paired +0.181 [0.075, 0.282]; exact McNemar 42 vs 15,
  p = 0.0005. Temperature scaling: test ECE 0.212 to 0.069. Coverage at tau 0.925.
- **Alternatives tested on dev:** TF-IDF + LR (0.713), MiniLM + LR (0.757), e5-small + LR (0.816),
  kNN variants (0.678 to 0.778), `guards_first` stack mode (0.720). e5-small scored higher on test
  (0.825) but test cannot reselect; it is the first candidate for a fresh split. SetFit and
  fine-tuning arms are implemented but not run (memory). LLM zero/few-shot reference: BLOCKED and
  ineligible by cost.

### 2.5 Deterministic academic engines

Degree audit, course planner, schedule planner, major advisor, GPA planner, university-course
debt, requirement and official course/instructor lookups. They compute every academic fact in
code and return before retrieval when they have authoritative data; missing profile or curriculum
data produces `profile_required` / `cannot_verify` rather than a guess. Planner output is
validated (`cannot_verify` on a failed validation). No new benchmark this cycle; correctness is
pinned by the Python suite. Suggested-programme rows (`official_advisory`, non-binding) may guide
sequencing but never override `degree_requirements`.

### 2.6 Retrieval policy (profile scope)

`retrieval_policy.build_metadata_filter(intent, profile)` produces one filter (program x
curriculum term x data role; suggested programmes by program and plan) that **every** retrieval
mode receives as a pre-filter. Measured effect inside the v2 study: without it the incumbent falls
from Hit@5 0.781 to 0.589, the selected first stage only from 0.888 to 0.884
([retrieval report section 13](retrieval_benchmark_202612.md#13-technique-map-cs455-framing)).

### 2.7 Hybrid retrieval and gated reranking

```mermaid
flowchart LR
  Q["question (rewritten, not intent-augmented)"] --> X["deterministic rewrite<br/>TR to EN glossary, term label to code,<br/>programme aliases"]
  P["profile filter"] --> S
  P --> D
  X --> S["BM25F within filter, depth 200"]
  X --> D["e5-small cosine within filter, depth 200<br/>cache per corpus fingerprint"]
  S --> R["RRF k = 10, weights 1:1"]
  D --> R
  R --> B["source-aware metadata boost<br/>programme, term, course, record type"]
  B --> G{"source cue in question?<br/>syllabus or suggested plan"}
  G -- "no" --> T["top 6 to the generator"]
  G -- "yes" --> C["mmarco-mMiniLMv2-L12 cross-encoder,<br/>RRF-fused with first-stage order, depth 10"]
  C --> T
  D -.->|cache or model missing| W["WARNING: serve BM25F + rewrite + boost"]
```

- **Selected first stage (Rule A):** `hybrid_e5_small_meta_k10_w11_qxrewrite`. Test (n = 1,408,
  profile scope, scored once) Hit@5 **0.888 vs 0.781** for the previously deployed BM25F +
  source-blind boost: +0.107 [+0.089, +0.124], p = 0.0001; nDCG@10 0.842 vs 0.715; warm p95
  135 ms. All five preregistered conditions pass.
- **Largest single effect:** making the metadata boost source-aware: +8.2 points Hit@5 on test
  (suggested-programme slice 0.551 to 0.924). Dense fusion plus the query rewrite add +2.4 more.
- **Selected second stage (Rule B):** `gated_fuse_mmarco_l12`, depth 10, on by default. Test Hit@1
  **0.800 vs 0.788** (+0.012 [+0.003, +0.021]), Hit@5 0.893, rerank p95 140 ms, end to end 168 ms.
  The gate is the point: unconditional cross-encoding lost 16 points of Hit@1 on dev (it demotes
  exact structured rows) while helping prose.
- **Rejected / deferred:** dense alone (test Hit@5 0.539), multi-query RRF (never above the single
  rewrite), unconditional cross-encoder, int8 dynamic quantization (worse and 7x slower on CPU),
  smaller/structure-aware syllabus chunking (Rule C fails: test Hit@5 -0.008, Hit@1 -0.040),
  e5-base dense (cache build over 82 min, fails A.5), bge-reranker-v2-m3 and bge-m3 (memory on
  8 GB), HyDE / LLM multi-query (provider call per query).
- **Query view fix:** the lab retriever now receives the (rewritten) question **without** the
  intent keyword suffix; the suffix cost the winner 7.2 points Hit@1 on test
  ([section 7.5](retrieval_benchmark_202612.md#75-production-query-view-secondary-declared-in-entry-1)).
  The suffix remains only on the legacy Chroma path.
- **Fallback chain:** missing dense cache or encoder → BM25F + rewrite + boost (test Hit@5 0.871),
  logged at WARNING; reranker load failure → first-stage order, logged at ERROR; lab index build
  failure → legacy Chroma path, logged at ERROR. The server never encodes the corpus.
- **Remaining error:** 158 test misses; 120 use held-out templates. The dominant error is record
  granularity (a course row outranks the category, rule or profile row of the right programme and
  term), not scope.

### 2.8 Retrieval quarantine

`main._format_for_context` drops any legacy private-review / chat chunk, drops chunks that fail
`guardrails.retrieved_content_is_safe` (instruction-bearing text), and wraps the rest in
`retrieval_boundary` with a `[Source: ...]` header. If nothing survives, the request abstains
(`cannot_verify`). Covered by the security sets above; no new measurement this cycle.

### 2.9 Generation (provider adapter)

```mermaid
flowchart LR
  C["context: intent marker, prior turns,<br/>profile, audit / planner docs, evidence"] --> PR["frozen application prompt<br/>sha256 29bae534..., directive structured_lookup"]
  PR --> AD["llm_providers adapter<br/>exact model id, T = 0, max 1024,<br/>bounded retries, deadline, circuit state"]
  AD --> M["gpt-oss-20b (dev) / gpt-oss-120b (prod target)"]
  M --> TL["safe telemetry: tokens, latency,<br/>finish_reason, cost"]
```

- **Selected:** the frozen prompt and `structured_lookup` directive, temperature 0, provider-default
  reasoning effort. The adapter now supports `reasoning_effort` (Groq only), `seed`,
  `response_format` (JSON object / JSON schema) and reports `finish_reason`;
  `LLM_REASONING_EFFORT` is wired but unset.
- **Stage A, decoding (dev, 25 pairs):** low reasoning effort removed truncation (0.08 to 0.00) and
  empty answers (0.16 to 0.00) but `acceptable` fell 0.56 to 0.44 (delta -0.09 [-0.25, +0.07];
  Turkish -0.44) and truncation reduction was not significant (McNemar p = 0.50). Fails the
  non-inferiority rule; **not adopted, final** (no test run needed).
- **Stage B, prompting (few-shot, self-check, JSON schema):** **BLOCKED** by the provider daily
  token cap; nothing generated. The directive hashes are registered.
- **Stage C, 20b to 120b cascade (reported only):** `acceptable` 0.48 vs 0.56 for 20b alone, p95
  latency 1.8 s to 4.6 s; 120b fabricated institution facts on the same questions. Not recommended.

### 2.10 Output validation and grounding v2

```mermaid
flowchart TD
  A["raw provider answer"] --> V["validate_output<br/>secrets, reasoning tags, source labels<br/>vs server-owned allow-list, language"]
  V --> U["claim units: table cells bound to headers,<br/>bullets inherit headings, anaphora inherit codes"]
  U --> H{"hard checks<br/>course codes in evidence, value + unit numbers,<br/>category minimum binding, prerequisite direction,<br/>instructor names"}
  H -- "any fails" --> NO["cannot_verify"]
  H -- "pass" --> SO{"best-span support >= 0.6<br/>TR to EN lexicon, stemming"}
  SO -- "below" --> NO
  SO -- "pass" --> OK["admitted to confidence"]
```

- **Selected:** `claim_coverage` v2. Evidence = retrieved documents plus server-computed documents
  (audit, planner, profile, candidates); never the intent marker or earlier chat turns, so model
  text cannot ground itself. About 12 ms p50 on CPU, no model.
- **Measured** ([generation report section 4](generation_benchmark_202612.md#4-grounding-modulesclaim_coveragepy-v2)):
  held-out authored test rows (n = 24, once) catch **14/14 (Wilson 0.78 to 1.00)** vs 3/14 for
  the legacy lexical check; false refusal **4/10 (0.17 to 0.69)** vs 6/10. Adopted under the
  preregistered rule. Dev operating point tau = 0.6 (catch 0.973, false refusal 0.079, in sample).
- **Overfitting signal:** false refusal rose from 7.9% (dev) to 40% (test). Three of four were
  Turkish per-course credit phrases misread as category minimums; fixed post hoc (exploratory
  re-score 1/10, not a held-out estimate).
- **Known weakness:** over-refusal of open-ended answers (advice, comparison): 4/24 refused
  (0.17, Wilson 0.07 to 0.36) vs 0/25 lookups, all on the soft span check. Entailment (NLI) is
  deferred until a model download is approved.

### 2.11 Confidence admission and abstention

`confidence.assess` maps observable signals (evidence count, citations authorized, claims
supported, output language, guardrail, provider availability, profile completeness) to a status;
it never reads model self-reported certainty. The preregistered threshold search (maximum Youden J
on dev) selected **0.0**, so no numeric threshold was added; the test confirmation is BLOCKED (no
test generations). Under the v2 gate, the exploratory dev estimate of "student sees an acceptable
result" is 0.84 vs 0.82 legacy and 0.54 with no gate (in sample for v2).

### 2.12 Usage reconciliation

`resource_controls.finish` runs in `finally`: one answered question against the daily allowance,
tokens and cost from provider telemetry (or a conservative upper bound if the provider failed
before reporting usage). Deterministic answers cost zero tokens. Refusals never took a
reservation. Unchanged this cycle.

## 3. Data and corpus

```mermaid
flowchart LR
  subgraph AUTH["Committed authoritative data (data/)"]
    DR["degree_requirements/PROGRAM/TERM.jsonl<br/>11 programmes, binding"]
    MI["minors/CODE/TERM.jsonl<br/>17 minors"]
    SP["suggested_programs/PROGRAM/PLAN.jsonl<br/>official_advisory, non-binding<br/>DSA: 2026 FENS revision"]
    SY["syllabi/202502.chunks.jsonl<br/>661 prose chunks (202601: no chunks)"]
    CA["course_catalog/current.jsonl<br/>816 courses"]
    SC["schedule/202502, 202601.jsonl<br/>sections, CRNs, meetings"]
    RG["curricula/registry.jsonl"]
  end
  subgraph DERIVED["Derived, reproducible"]
    LC["retrieval_lab.corpus.load_corpus<br/>38,061 chunks, fingerprint 5e15f8aa3b53a049"]
    BM["BM25F index (in memory, per process)"]
    DC["outputs/retrieval_cache/e5_small__5e15f8aa3b53a049.npy<br/>58 MB, 384-d, built offline"]
    CH["Chroma su_knowledge<br/>legacy path and fallback"]
  end
  subgraph MONGO["MongoDB (local, docker compose)"]
    US["users, profiles, course history"]
    CV["conversations, saved schedules"]
    SR["source records, ingestion jobs,<br/>feature-gated course reviews"]
  end
  DR --> LC
  MI --> LC
  SP --> LC
  SY --> LC
  LC --> BM
  LC --> DC
  CA --> CH
  SC --> ENG["deterministic engines"]
  CA --> ENG
  DR --> ENG
  RG --> ENG
  SP --> ENG
  US --> ENG
```

- The retrieval-lab corpus (production first stage) holds degree requirements, minors, suggested
  programmes and syllabus prose. Structured JSONL rows are one record per chunk and are never
  re-chunked; syllabus prose uses the shipped splitter (about 1,400 characters, 180 overlap, course
  prelude), which Rule C kept.
- **Fingerprints.** The retrieval v2 study ran on corpus `1b27093912e7a481`. The 2026 DSA
  suggested-plan revision (`d66cc73`) changed only DSA rows (the one substantive change: DSA 301
  now requires "DSA 210 or CS210"). The current corpus is `5e15f8aa3b53a049`, still 38,061 chunks;
  the e5-small cache was rebuilt incrementally (38,007 rows reused, 54 re-encoded; manifest
  `outputs/retrieval_cache/e5_small__5e15f8aa3b53a049.manifest.json`). The v2 numbers were not
  re-measured on the new fingerprint.
- The suggested-programme benchmark (AEHR@5 55/60) builds its own corpus view (fingerprint
  `c9690390a3c28fee`); its summary is `outputs/retrieval_lab/suggested_programs/latest_summary.json`.
- MongoDB is the system of record for users and student data. Chroma and the dense cache are
  derived and rebuildable; neither is a source of truth. Private chat and instructor-review text
  never enter the public corpus.

## 4. Deployment and runtime view

```mermaid
flowchart TB
  subgraph HOST["Developer host (Apple M2, 8 GB) or container"]
    FE["Vite dev server / nginx static build<br/>React web client"]
    MO["Flutter client (iOS / Android)"]
    API["FastAPI (uvicorn), server/main.py"]
    subgraph MODELS["Models loaded in the API process"]
      E5S["multilingual-e5-small, query encoder<br/>about 0.5 GB, warmed at index build"]
      CE["mmarco-mMiniLMv2-L12-H384 cross-encoder<br/>about 0.5 GB, warmed at index build"]
      E5B["multilingual-e5-base, intent v2 encoder<br/>about 1.1 GB, lazy on first routed question"]
      LEG["legacy MiniLM intent detector / Chroma embedder<br/>loaded only on fallback paths"]
    end
    DB["MongoDB 7 (docker compose, 127.0.0.1:27017)"]
  end
  PRV["Groq: openai/gpt-oss-20b (dev), openai/gpt-oss-120b (prod target)"]
  RD["Redis (multi-worker admission, optional)"]
  FE --> API
  MO --> API
  API --> DB
  API --> PRV
  API -.-> RD
```

| Component | Where | Memory (approximate, fp32 weights) | Failure behaviour |
|---|---|---|---|
| e5-small query encoder + 58 MB cache | lab retriever, warmed at index build | about 0.5 GB | WARNING, serve BM25F + rewrite + boost |
| mmarco-mMiniLMv2-L12 reranker | lab retriever, warmed at index build | about 0.5 GB | ERROR, first-stage order |
| multilingual-e5-base (intent v2) | `IntentV2Classifier`, lazy | about 1.1 GB | legacy detector |
| BM25F index | lab retriever, per process | not measured (38,061 chunks) | lab build failure → Chroma path, ERROR |
| Provider | Groq via `llm_providers` | n/a | `provider_unavailable` / `rate_limited` |

Model sizes are parameter-count estimates, not measured resident memory. On an 8 GB host the
three encoders, the BM25F index, the Vite server, MongoDB and an IDE leave little headroom; this
host crashed once under parallel benchmark jobs, which is why heavy work is serialized
(`heavy.sh` lock) and why bge-reranker-v2-m3 / bge-m3 / e5-base dense were not run.

Runtime configuration (see `.env.example`):

- MongoDB: `docker compose up mongo` exposes Mongo on loopback for host (`.venv`) runs
  (`MONGO_URI=mongodb://localhost:27017`); the containerized backend uses `DOCKER_MONGO_URI`
  (default `mongodb://mongo:27017`), so the two never fight over one variable.
- Retrieval: `DEFAULT_RETRIEVAL_MODE=hybrid_meta`, `ADVISU_LAB_DENSE=true`,
  `ADVISU_LAB_DENSE_MODEL=e5_small`, `ADVISU_LAB_RRF_K=10`, `ADVISU_LAB_EXPANSION=rewrite`,
  `ADVISU_RERANK=gated_fuse_mmarco_l12`, `ADVISU_RERANK_DEPTH=10`. After any corpus change, build
  the dense cache offline: `cd server && ../.venv/bin/python -m retrieval_lab.build_cache --model e5_small --device cpu`.
- Intent: `INTENT_V2_ENABLED` (default on, gated by the selection file).
- Provider: `LLM_PROVIDER`, `GROQ_MODEL_NAME` (`openai/gpt-oss-20b` in development; production
  target `openai/gpt-oss-120b`), `LLM_MAX_TOKENS=1024`, `LLM_REASONING_EFFORT` (unset).
- Accounts: `ACCOUNT_EMAIL_DOMAINS` (e.g. `sabanciuniv.edu`) restricts `POST /auth/continue`.

AWS deployment remains deferred (CLAUDE.md section 10).

## 5. What changed on this branch (pipeline-relevant)

| Commit | Change |
|---|---|
| `6960847` | Source-aware hybrid first stage and source-gated cross-encoder become the default; `reranker.py`, `hybrid_retriever.py`, `dense_retriever.py` removed |
| `7bde9ca`, `fe01a6f` | Frozen retrieval v2 benchmark, dev/test evidence, report and preregistration addendum |
| `250425f` | Claim-level grounding v2; provider decoding controls (`reasoning_effort`, `seed`, `response_format`, `finish_reason`) |
| `859b159` | Calibrated intent-v2 classifier, deterministic standalone follow-up rewrite, unaugmented lab query |
| `b96f943` | Preregistered generation, grounding and confidence benchmark |
| `4bd3874` | Family-split intent-v2 benchmark, single test look, follow-up rewriting study |
| `d66cc73` | 2026 DSA suggested course plan; AEHR@5 re-run 55/60 |
| `91c3a66` | Dense cache for corpus `5e15f8aa3b53a049`; one retrieval default |
| `6368c32` | Unified e-mail sign-in / sign-up (`user_accounts.py`, `POST /auth/continue`) |
