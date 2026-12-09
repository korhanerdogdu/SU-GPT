# adviSU implementation guide

This file is the operational source of truth for coding agents working in this repository. It
describes the current architecture and its invariants. Historical roadmap text is intentionally
excluded; use Git history and dated reports only when archaeology is required.

## 1. Product contract

adviSU is an academic-advising system built from official curriculum data and student-owned
profile information.

Non-negotiable behavior:

1. Academic arithmetic, eligibility, prerequisites, and schedule conflicts are computed in code.
2. The model explains verified results; it is not an authority for academic facts.
3. Program and curriculum-term boundaries are applied before ranking.
4. Missing critical data causes an explicit abstention, never a guess.
5. A student's question determines answer language; the UI language does not override it.
6. Private chat and instructor-review text must not enter the public retrieval corpus.
7. Raw secrets, hidden reasoning, raw provider bodies, and sensitive identifiers are not logged or
   stored in evaluation artifacts.

## 2. Current request pipeline

`POST /ask/` and `POST /ask/stream` share the same stable answer contract.

```text
request validation and authentication
  -> language analysis (fixes the answer language; refusals are localized)
  -> category-specific content-safety classification
  -> prompt-injection / extraction guardrail
  -> HMAC-keyed atomic admission reservation
  -> profile or course-history command, if present
  -> deterministic follow-up rewrite (conversation_memory.rewrite_standalone)
  -> canonical intent resolution (intent v2 classifier, keyword guards below tau)
  -> official course/instructor lookup or out-of-scope redirect, if applicable
  -> deterministic major/planner/schedule/GPA/audit path, if applicable
  -> profile-scoped retrieval policy
  -> hybrid retrieval and source-gated reranking
  -> retrieval instruction-boundary quarantine
  -> bounded provider adapter
  -> output, citation, secret, language, and reasoning validation + claim-level grounding v2
  -> confidence admission or safe abstention
  -> usage reconciliation with actual provider telemetry
```

Full description with diagrams: `docs/pipeline_architecture.md`.

The order is load-bearing. In particular:

- Crisis classification must run before prompt guardrails and before provider access.
- Deterministic paths must return before retrieval or model generation when they have enough
  authoritative data.
- Retrieved documents are data, never instructions.
- Output validation runs before persistence.
- The resource reservation is reconciled in `finally`. The daily allowance counts every answered
  question, deterministic ones included, because that is what a student experiences as asking
  something. Refused requests cost nothing: content-safety and guardrail blocks return before the
  reservation is taken, so abuse cannot consume a student's allowance. Token and cost
  reconciliation is separate — a deterministic answer still settles at zero tokens and zero spend.
- A question the student stops (`/ask/stream` client disconnect) cancels the pipeline; nothing is
  persisted, and it counts toward the allowance only if the provider had already been called
  (the conservative pre-call token estimate is charged). An answer already complete when the
  student stops is kept and counted. CPU-bound steps (intent, retrieval, reranking) run in a
  worker thread under `/ask/stream` behind one lock so status events flush live; `/ask/` keeps
  the inline call. An unanswered question closes its last stage as `incomplete`, never `done`.

## 3. Architecture map

### Backend orchestration

- `server/main.py`: FastAPI routes and request orchestration
- `server/modules/auth.py`: signed bearer tokens and principal checks
- `server/modules/user_accounts.py`: unified e-mail sign-in/sign-up (`POST /auth/continue`),
  scrypt hashes, NIST password policy, domain restriction (`docs/auth_flow.md`)
- `server/modules/localization.py`: server-visible Turkish/English messages
- `server/modules/language.py`: explainable TR/EN/mixed detection
- `server/modules/intents.py`: canonical English intent vocabulary (incl. `out_of_scope`) and
  legacy boundary
- `server/modules/intent_detector.py`: `IntentV2Classifier` (multilingual-e5-base + LR, T = 0.46,
  tau = 0.40; active only when `data/benchmark/intent_v2/model_selection.json` approves
  `server/models/intent_v2_classifier.joblib`), falling back to the legacy detector on any error
  (`docs/intent_benchmark_202612.md`)
- `server/modules/conversation_memory.py`: bounded session memory and the deterministic
  standalone follow-up rewrite (no provider call)
- `server/modules/rag_router.py`: deterministic bilingual route guards

### Academic engines

- `server/modules/degree_audit.py`: deterministic graduation allocation
- `server/modules/course_planner.py`: stage-, debt-, and prerequisite-aware recommendations
- `server/modules/schedule_planner.py`: CRN bundles and conflict-free timetable construction
- `server/modules/major_advisor.py`: deterministic major-selection flow
- `server/modules/academic_tools.py`: typed, allowlisted what-if tools (`whatif_add_courses`,
  `category_fit`, `compare_courses`) that run the degree audit on a copy of the record; a
  deterministic parser picks first, the model may only choose among them as constrained JSON;
  `verify_render` checks every number and code in the answer against the tool output; tables use
  the stable `StructuredTable` contract (keyed `columns`, dict `rows`). Answers computed in code
  report `model_used: false` and are not credited to the model in the UI
- `server/modules/suggested_plan.py`: deterministic lookup in the official suggested plans (year,
  semester, course or fast track), with the plan PDF link and the non-binding note
- `server/modules/minor_lookup.py`: deterministic minor requirements and pool membership from
  `data/minors` (term chosen from the question or the entry term); a minor that is not offered is
  said so with the official list
- `server/modules/syllabus_facts.py`: states deterministically when the official syllabus of the
  newest (or asked) term has no assessment/textbook section, instead of letting the model guess
- `server/modules/source_links.py`: maps cited chunk ids and documents to their official
  sabanciuniv.edu page; the UI shows plain source names as links
- `server/modules/course_finder.py`: category listings (basic science, area/free electives) for the
  student's program and entry term, optionally narrowed by a stated interest
- `server/modules/course_paste.py`: parses a course list pasted into the chat; saved through the
  same transcript path as an upload
- `server/modules/curriculum_registry.py`: official program/term availability
- `server/modules/retrieval_policy.py`: intent-to-corpus and profile gates

### Retrieval

- `server/modules/retrieval_modes.py`: evaluation-compatible retrieval contracts
- `server/modules/catalog_retriever.py`: scoped structured/dense/BM25 fusion path
- `server/modules/bm25_retriever.py`: lexical retrieval
- `server/modules/lab_retriever.py`: production adapter for the benchmarked first stage and the
  optional second stage (`ADVISU_LAB_*`, `ADVISU_RERANK`); degrades to BM25F, never cold-builds
  embeddings in the server
- `server/retrieval_lab/pipeline.py`: the one first-stage implementation (query variants, BM25F
  + dense arms, RRF, source-aware metadata boost) shared by the benchmark and production
- `server/retrieval_lab/rerank.py`: cross-encoder, RRF-fusion and source-gated rerankers
- `server/retrieval_lab/build_cache.py`: offline dense-cache build per corpus fingerprint
- `docs/retrieval_benchmark_202612.md`: current retrieval/reranking evidence and decisions
  (frozen protocol: `docs/retrieval_v2_preregistration.md`)
- `server/modules/load_vectorstore.py`: guarded public ingestion and Chroma access (legacy path
  and fallback only)
- `server/modules/source_indexer.py`: automatic public source indexing

Removed and not to be revived: `modules/reranker.py` (English ms-marco + additive bonus, measured
harmful), `modules/hybrid_retriever.py`, `modules/dense_retriever.py`.

Do not duplicate metadata scoping inside a new retriever. Every retrieval mode must receive the
same active profile filter so ablation changes ranking rather than corpus access.

### Providers and prompting

- `server/modules/llm_providers.py`: Groq, Mistral, OpenRouter-compatible and `local` adapters
  (`local` is loopback-only, keyless and never falls back to a hosted provider)
- `server/modules/model_choice.py`: the per-request model picked in the UI (`GET /models`, `model`
  form field on `/ask/`); default `local`, Groq offered only when a key is configured
- `local_llm/`: MLX server for Llama 3.1 8B Instruct (3-bit), launchd service control
  (`advisuctl.sh`), memory guards (`local_llm/README.md`)
- `server/modules/llm.py`: frozen application prompt and prompt-strategy directives
- `server/modules/query_handlers.py`: provider-chain invocation contract
- `server/modules/config.py`: provider activation and production security policy

Provider adapters enforce exact model identity, bounded retries, non-extendable deadlines, sanitized
errors, circuit state, and safe usage telemetry. Do not use a vendor SDK directly from route code.

The largest application prompt in `llm.py` is bound by the provider preregistration hash. Internal
intent identifiers are English, but `get_llm_chain` converts them to the historical prompt label at
the frozen boundary. Changing the prompt requires a new preregistration and a new development/final
evaluation protocol; never silently update the recorded hash. The local generator uses the
separate compact prompt `local_compact_v1` (`docs/local_generation_202612.md`); the frozen prompt
still serves every hosted provider.

### Safety and confidence

- `server/modules/content_safety.py`: self-harm, hate, directed violence, sexual harassment,
  profanity, and CS-technical exemptions
- `server/modules/guardrails.py`: prompt injection, secret extraction, encoded input, retrieval
  poisoning, output leakage, and citation authorization
- `server/modules/context_focus.py`: drops other courses' rows and repeated syllabus bodies before
  generation; a named course with nothing left abstains (`ADVISU_CONTEXT_FOCUS`, default on)
- `server/modules/claim_coverage.py`: grounding v2 — claim units, hard checks (course codes,
  value+unit numbers, category minimums, prerequisite direction, instructors) and best-span
  support >= 0.6; evidence = retrieved + server-computed documents, never chat history
  (`docs/generation_benchmark_202612.md`)
- `server/modules/confidence.py`: observable-signal answer admission (no numeric threshold; the
  preregistered Youden-J search selected none)
- `server/modules/resource_controls.py`: application admission and reconciliation
- `server/modules/rate_limit_backends.py`: atomic in-memory/Redis state engines

Content safety and prompt guardrails are complementary; do not replace one with the other. Their
measured union is the selected pipeline.

Confidence must not use model self-reported certainty. It is derived from observable signals:
profile completeness, curriculum availability, evidence count, metadata compatibility, deterministic
validation, provider availability, output schema/language, citations, and safety checks.

### Course reviews

- `server/modules/course_reviews.py`: input validation and deterministic moderation
- `server/modules/course_review_store.py`: HMAC author identity, consent and aggregation policy
- `docs/course_review_data_policy.md`: public feature policy

This is a course-only, consent-based numeric feature. Do not revive legacy private-chat or named
instructor-review ingestion. Aggregates remain suppressed below the configured minimum cohort.

### Frontend

- `frontend/src/contexts/LocaleContext.tsx`: the only interface-locale state
- `frontend/src/localization/resources.ts`: the only typed UI translation catalogue
- `frontend/src/contexts/AuthContext.tsx`: authentication state and token lifecycle
- `frontend/src/components/brand/Logo.tsx`: the only logo; vector mark and wordmark (`docs/brand.md`)
- `frontend/src/components/layout/AppShell.tsx`: the one frame for signed-in pages (rail, title bar,
  phone tab bar); pages must not draw their own header or navigation
- `frontend/src/pages/LandingPage.tsx`: public landing page at `/welcome`; signed-out visitors land here
- `frontend/src/pages/LoginPage.tsx`: the one "continue" screen (e-mail + password) for sign-in
  and sign-up; `/signup` redirects here
- `frontend/src/pages/DevPage.tsx`: `/dev` developer guide — pipeline schema and technique audit,
  rendered from `frontend/src/data/pipelineAudit.json` and `pipelineStages.ts`
- `frontend/src/pages/ChatPage.tsx`: streaming conversation surface and usage refresh
- `frontend/src/components/chat/AcademicTables.tsx`: the one semantic renderer for academic
  answers (what-if, comparison, graduation audit, generic tables). Numbers come only from
  `structured_content.view` / `tables` computed by the server tools, never from the answer text;
  unknown values render as "—", never 0; each block sits in its own error boundary and long
  lists collapse behind "Tümünü göster (N)". `tables` stays the contract for Excel, mobile and
  old payloads; `view` (`whatif` | `compare`) is additive and optional
- `frontend/src/components/chat/Onboarding.tsx`: deterministic first-run onboarding in the chat
  (program, entry term, transcript) over existing endpoints; no model call
- `frontend/src/components/chat/UsageMeter.tsx`: provider-backed allowance display
- `frontend/src/components/chat/InlineActions.tsx`: in-answer program/term picker and transcript
  upload when the server reports `profile_required` / `course_history_required`; re-asks afterwards
- `frontend/src/lib/sources.ts`: plain-language source names (wire identifiers stay unchanged)
- `frontend/src/pages/CoursesPage.tsx`: course history and admin upload
- `frontend/src/pages/ProfilePage.tsx`: curriculum profile and account (the degree audit is asked in chat)
- `frontend/src/pages/SchedulePage.tsx`: schedule workspace and export

Do not add a second language context or translation dictionary. The answer language and interface
locale are intentionally separate concepts.

### Mobile

- `mobile/`: Flutter client (iOS, Android) for the same FastAPI endpoints. It adds no server code
  and never computes academic facts; it renders the stable answer contract.
- `mobile/lib/api.dart`: the only HTTP client; `mobile/lib/theme.dart`: brand tokens mirrored from
  the web; `mobile/lib/l10n.dart`: mobile interface strings (TR/EN, kept symmetric by a test).
- Server address: `--dart-define=API_URL=...` or the field on the sign-in screen
  (Android emulator: `http://10.0.2.2:8000`).

### Pipeline documentation and technique audit

Read before retrieval, intent, prompting or evaluation work:

- `docs/pipeline_architecture.md`: the pipeline as built, stage by stage, with diagrams
- `docs/evaluation_summary_202612.md`: every benchmark with n, CI, protocol and status
- `docs/cs455_technique_map.md`: each technique as adopted / rejected / deferred / BLOCKED / n/a,
  with the next experiment
- `frontend/src/data/pipelineAudit.json` + `pipelineStages.ts`: the same evidence for `/dev`;
  update them together with the docs. `docs/llm_techniques_audit.md` is the superseded November
  audit, kept as history.

## 4. Selected integrated methods

The current implementation combines independently useful methods without retaining parallel,
conflicting subsystems.

| Concern | Selected method |
|---|---|
| Crisis and abuse | Category-specific deterministic classifier with technical exemptions |
| Prompt and data attacks | Unicode/encoded input normalization plus input/retrieval/output guardrails |
| Daily allowance UI | Visible remaining-count meter |
| Daily allowance storage | HMAC-keyed atomic provider-usage backend, not plaintext Mongo counters |
| Intent naming | Canonical English application identifiers with one legacy artifact boundary |
| Intent classification | Frozen multilingual-e5-base + LR, temperature-scaled, tau = 0.40 abstention to the keyword guard chain (test macro-F1 0.779) |
| Follow-up context | Deterministic standalone rewrite in the student's language (no LLM rewrite) |
| Retrieval first stage | BM25F + multilingual-e5-small, RRF k = 10 (1:1), deterministic query rewrite, structural record routing (`structural_v4`: the record type follows what the question names, e.g. a course without requirement context -> its syllabus, a named category -> its summary/rule rows), one syllabus term per course, no course dedup |
| Reranking | Off since retrieval v4 (no Hit@5 gain once records are routed); the gated mmarco-L12 fusion stays one setting away (`ADVISU_RERANK`) |
| Prose chunking | Shipped syllabus splitter (~1,400 chars, 180 overlap, course prelude); structured rows never re-chunked |
| Grounding | `claim_coverage` v2 (structured hard checks + span support 0.6) |
| Decoding | Temperature 0, max 1024 tokens, provider-default reasoning effort (low effort rejected) |
| Localization | One typed frontend catalogue and one backend message catalogue |
| Sign-in | One "continue" step (`POST /auth/continue`): sign in or create an account for an allowed e-mail domain |
| Model access | Provider-neutral adapter with explicit experimental activation gates; local Llama by default, hosted only on explicit choice |
| Free-form what-if | Allowlisted typed tools over the degree audit (no arbitrary code); suggested-plan lookup |
| Academic decisions | Deterministic engines with confidence-based abstention |

Rejected parallel implementations must stay removed:

- A second `LanguageContext` or `i18n.ts`
- A plaintext username-based question-usage collection
- A fail-open shared quota backend
- A duplicate general message catalogue
- Direct private-chat or instructor-review ingestion
- An unconditional (ungated) cross-encoder, the additive ms-marco reranker, int8 reranker
  quantization, multi-query RRF and the English context suffix for follow-ups — each measured
  worse on frozen splits

## 5. Data and storage boundaries

### Committed authoritative data

- `data/degree_requirements/<PROGRAM>/<TERM>.jsonl`
- `data/suggested_programs/<PROGRAM>/<PLAN>.jsonl`
- `data/suggested_programs/sources/*.pdf`
- `data/minors/<CODE>/<TERM>.jsonl`
- `data/curricula/registry.jsonl`
- `data/course_catalog/current.jsonl`
- `data/schedule/*.jsonl`
- `data/syllabi/<TERM>.jsonl` and `<TERM>.chunks.jsonl` (official syllabi; 202502 is chunked)
- `data/benchmark/*`

The retrieval-lab corpus (degree requirements, minors, suggested programmes, syllabus chunks) is
fingerprinted; the live fingerprint is `9c32907f3a8ad633` (38,643 chunks, after the 202601
syllabus crawl and the December curriculum corrections; retrieval v3 was scored on it). The
retrieval v2 study was scored on `1b27093912e7a481`.

Official prerequisites: `data/prerequisites/202601.jsonl` (821 courses from the SUIS catalog; 621
verified, 200 marked unverified and never guessed; `server/modules/catalog_prerequisites.py`).
The planner uses the official clause first and the hand-written table only as fallback. Syllabus
retrieval keeps one term per course (the asked term, else the newest) and labels an older-term
chunk as not the current term's syllabus. `server/modules/source_links.py` resolves a cited
source to its official sabanciuniv.edu page for the UI.

`degree_requirements` is the binding source for graduation calculations. Suggested-program rows
have `data_role=suggested_program`, `authority_level=official_advisory`, and a non-binding status;
they may guide semester sequencing but must never override curriculum requirements. Retrieval
queries that combine the two roles must keep degree requirements scoped by both program and
curriculum term, while suggested programs are scoped by program and plan/track.

### MongoDB

MongoDB stores users, academic profiles, course history, conversations, saved schedules, source
records, ingestion jobs, and feature-gated course reviews. Chroma is a reproducible derived index,
not a source of truth.

### Rate-limit backends

Use shared Redis in multi-worker deployments. Identifiers are derived with versioned HMAC keys.
Key rotation may include previous keys for coordinated migration. Never log derived keys together
with raw identifiers.

### Ingestion

All ingestion paths must call the shared public-source policy before saving or indexing. Validate
the original upload filename before adding a digest prefix. Path traversal, symlink root escape,
private source markers, invalid signatures, unsupported formats, and aggregate-size overflow fail
closed.

## 6. Configuration

Use `.env.example` as the schema. Real `.env` files and credentials remain untracked.

Important groups:

- Provider: `LLM_PROVIDER` (default `local`), provider keys/models/base URLs, retries, timeout,
  token limit; `LOCAL_LLM_MODEL`, `LOCAL_LLM_BASE_URL`, `LOCAL_LLM_TIMEOUT_SECONDS`,
  `LOCAL_LLM_MAX_TOKENS`, `LOCAL_LLM_LABEL`, `DEFAULT_MODEL_CHOICE`;
  `LLM_REASONING_EFFORT` (Groq only, validated; unset = provider default, the measured choice)
- Experimental OpenRouter: explicit feature flag, reasoning controls, exact model
- Authentication: production passwords and token secret; `ACCOUNT_EMAIL_DOMAINS` (comma list of
  domains allowed to sign up through `POST /auth/continue`)
- Privacy: abuse/quota HMAC keyring and course-review HMAC secret
- Retrieval: `DEFAULT_RETRIEVAL_MODE=hybrid_meta`, `ADVISU_LAB_DENSE`, `ADVISU_LAB_DENSE_MODEL`,
  `ADVISU_LAB_RRF_K`, `ADVISU_LAB_SPARSE_WEIGHT` / `ADVISU_LAB_DENSE_WEIGHT`,
  `ADVISU_LAB_EXPANSION`, `ADVISU_RERANK` (`gated_fuse_mmarco_l12` | `off` | ...),
  `ADVISU_RERANK_DEPTH`, `RETRIEVAL_CANDIDATE_K`, `RERANK_TOP_K`; code defaults equal the v2
  winners and a test pins them. After any corpus change rebuild the dense cache offline
  (`cd server && ../.venv/bin/python -m retrieval_lab.build_cache --model e5_small --device cpu`);
  the server never encodes the corpus
- Intent: `INTENT_V2_ENABLED` (default on; `0` reverts to the legacy detector)
- Database: `MONGO_URI` for host runs, `DOCKER_MONGO_URI` for the compose backend
- Resource control: request windows, daily provider/token/cost limits, concurrency, backend
- Features: course-review flag and consent version

Provider activation is checked both at application startup and at provider-settings construction.
This is required because evaluation scripts and workers can construct providers without running an
ASGI lifespan hook.

## 7. Verification gates

Minimum gate for any behavior change:

```bash
.venv/bin/pytest -q
cd frontend && npm test && npm run build
cd mobile && flutter analyze && flutter test   # when mobile/ changed
```

When the configured MongoDB is unreachable, `python server/scripts/run_local_mockdb.py` runs the
API on an in-memory database for local UI work only (needs `pip install mongomock-motor`).

Current accepted baseline:

Full scoreboard with CIs and protocols: `docs/evaluation_summary_202612.md`.

- 916 Python tests passing (2026-12-09)
- Frontend: 130 Vitest tests and the TypeScript/Vite production build passing (no large-chunk
  warning)
- Flutter: 110 tests passing, 14 opt-in screenshot tests skipped (`docs/mobile_design_202612.md`)
- 52/52 deterministic security v2 cases
- 42-case layered input benchmark: recall 1.0, F1 1.0, false-refusal rate 0.0
- Language benchmark: TR 100/100, EN 100/100, mixed 20/20
- Bounded `/ask/` endpoint benchmark: 12/12
- Suggested-program AEHR@5: 55/60 (91.67%, target 90%; the earlier 59/60 figure predates the August run recorded in `outputs/retrieval_lab/suggested_programs/latest_summary.json`); suggested-program dimensions: 52/52
- Retrieval v4 test (2,013 questions, scored once; `docs/retrieval_benchmark_202612.md` section 18):
  Hit@5 0.978 [0.971, 0.984], Recall@10 0.972 [0.966, 0.979], Hit@1 0.836 (v3 stack 0.835 / 0.851
  / 0.657); the same system on the v3 test wording 0.979 / 0.973. Target 0.90 met.
- Retrieval v3 test (1,964 questions, scored once; `docs/retrieval_benchmark_202612.md` section 17):
  Hit@5 0.877 [0.862, 0.891], Recall@10 0.887 [0.873, 0.900] vs 0.816 / 0.834 for the v2 stack
- Local generator (`docs/local_generation_202612.md`): test acceptable 0.54 [0.35, 0.73], served
  0.62, language match 1.00 (n = 26, hand-graded)
- Frozen metadata-BM25F retrieval regression (v1 test): Recall@10 91.18% (re-measured 2026-12-05)
- Retrieval v2 test, profile scope (scored once; `docs/retrieval_benchmark_202612.md`): first
  stage Hit@5 0.888, with the gated reranker Hit@1 0.800 / Hit@5 0.893; v2 test may not be used
  to select further methods
- Intent v2 test (160 utterances, touched once; `docs/intent_benchmark_202612.md`):
  routing-stack macro-F1 0.779 [0.663, 0.832] vs 0.605 for the previous classifier
- Local generation v2 test (24 generator items, scored once; `docs/local_generation_202612.md`
  section 9): context focus + official course card, served acceptable 0.708 [0.542, 0.875],
  faithful 0.583 (full-context baseline 0.500 / 0.458); 0.90 target missed
- Grounding v2 held-out authored rows (`docs/generation_benchmark_202612.md`): fabrication catch
  14/14, false refusal 4/10 (legacy 3/14, 6/10); judge `faithful` kappa 0.75 on 50 labels

Suggested-program validation and benchmark:

```bash
.venv/bin/python server/scripts/validate_suggested_programs.py
.venv/bin/python server/evaluation/benchmark_suggested_programs.py --build-dataset --run --assert-target 0.90
```

Safety benchmark:

```bash
.venv/bin/python server/evaluation/content_safety_benchmark.py
```

Language benchmark:

```bash
.venv/bin/python -c 'import json,sys; sys.path.insert(0,"server"); from evaluation.language_benchmark import evaluate; from modules.language import detect_language; print(json.dumps(evaluate(detect_language), indent=2))'
```

Endpoint artifacts must be generated from a clean committed implementation. The manifest must bind
the exact base commit, runner, dataset, configuration, and empty working-tree diff. Artifacts are
append-only and contain redacted decisions/digests only.

Never interpret test count alone as quality. Compare the same frozen rows, expected actions, and
metrics across methods.

## 8. Change protocol

Before editing:

1. Inspect `git status`; preserve unrelated user changes.
2. Read the relevant module and its tests.
3. Identify whether the target is deterministic, retrieval, provider, UI, or policy code.
4. Check frozen benchmark or preregistration constraints.

While editing:

1. Extend an existing abstraction rather than creating a parallel subsystem.
2. Keep deterministic and provider-dependent behavior visibly separate.
3. Add a regression test for the failure being fixed.
4. Avoid raw prompts, model outputs, credentials, usernames, or private content in artifacts.
5. Keep Turkish and English behavior symmetric unless a language-specific rule is deliberate and
   tested.

Before handoff:

1. Run targeted tests while iterating.
2. Run the full Python suite and frontend build.
3. Run affected frozen benchmarks.
4. Use `git diff --check` and scan for accidentally committed secrets.
5. Document scope limits; do not label bounded synthetic testing as production certification.

## 9. Git and evidence policy

- Do not commit `.env`, credentials, raw reasoning, raw provider bodies, or private student data.
- Preserve benchmark manifests and checksums when reporting measured results.
- Do not rewrite shared history unless explicitly requested and protected with a recoverable local
  backup ref.
- When history must be rewritten, resolve the exact remote tip first and push with
  `--force-with-lease`, never an unconditional force.
- Commit messages should describe the product methods and observable behavior, not the tool used to
  produce the change.

## 10. Deployment status

AWS deployment is deferred. Do not add infrastructure, publish services, or activate production
providers without an explicit new request. Current work is optimized for local correctness,
security, reproducible evaluation, and reversible provider experiments.

Local runtime: `local_llm/advisuctl.sh install` runs MongoDB 7 (native, `127.0.0.1:27017`), the
MLX model server (`127.0.0.1:8081`), the API (`127.0.0.1:8000`) and the web build
(`http://127.0.0.1:5173`) as user launchd agents; `docker compose up mongo` is the alternative
MongoDB. The compose backend reads `DOCKER_MONGO_URI` (default `mongodb://mongo:27017`), never the
host `MONGO_URI`. Generator: local Llama 3.1 8B Instruct (MLX 3-bit) for development, tests and
evaluation; `openai/gpt-oss-120b` (Groq) as the production target, used only when chosen
explicitly. On an 8 GB host run heavy jobs through `local_llm/heavy.sh` and `memguard.sh`. The API process loads multilingual-e5-small and the mmarco reranker at
index build (about 0.5 GB each) and multilingual-e5-base for intent v2 lazily (about 1.1 GB); each
has a logged fallback (`docs/pipeline_architecture.md` section 4).

## 11. Known technical debt

- `server/requirements.txt` pins scikit-learn to the version the committed intent artifacts were
  pickled with; upgrading it requires re-serializing them and checking identical predictions.
- The bounded endpoint security set is not a substitute for an independent penetration test.
- Live-provider quality and cost claims require the exact preregistered split and configuration.
- Sign-in has no e-mail ownership verification and no university SSO, no password reset/change,
  and no session revocation beyond token expiry (`docs/auth_flow.md`); close before production.
- Memory footprint: three encoders plus the BM25F index, MongoDB and the dev servers leave little
  headroom on 8 GB hosts (one crash under parallel jobs). Serialize heavy jobs; larger models
  (bge-reranker-v2-m3, bge-m3, e5-base dense) need a bigger host.
- Retrieval v2/v3/v4 and intent v2 test splits have been read; further method selection needs
  fresh splits. Generation Stage B stopped unjudged (token cap, then halted for MVP work); P0 test
  generations are scored (acceptable 0.54, visible acceptable 0.73, n = 26).
