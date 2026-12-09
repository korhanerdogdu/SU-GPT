# CS455 technique map (December 2026)

Every method from the CS455 course material and from the December stage reports, with its status
in adviSU and the evidence. Supersedes the scoring in `docs/llm_techniques_audit.md` (November,
code-reading judgement); this map uses measured results wherever a measurement exists.

Sources for the technique list: the CS455/555 syllabus (ten units), the course notes and study
workbook already inventoried by the November audit, the two homeworks (Word2Vec; movie RAG with a
RAGAS judge), the term-project report and demo notes, and the end-of-term review sheet (units on
prompting, RAG, fine-tuning/alignment, inference optimization, LLM/agent evaluation and agents).
Only method names and evaluation vocabulary were taken from them.

Status values:

- **adopted**: in the request path or the evaluation protocol, with the evidence cited.
- **tested, rejected**: measured on a frozen split and not adopted.
- **deferred**: not run or not adopted yet; the row names the concrete next experiment.
- **BLOCKED**: preregistered but could not run (provider daily token cap or memory).
- **not applicable**: model internals or training mechanics the application does not implement,
  or a technique the product contract rules out.

Evidence abbreviations: **R** = [`retrieval_benchmark_202612.md`](retrieval_benchmark_202612.md),
**I** = [`intent_benchmark_202612.md`](intent_benchmark_202612.md),
**G** = [`generation_benchmark_202612.md`](generation_benchmark_202612.md),
**S** = [`safety_confidence_reviews_continuation_report.md`](safety_confidence_reviews_continuation_report.md),
**A** = [`pipeline_architecture.md`](pipeline_architecture.md).

## 1. Course units (syllabus order)

### Unit 1 — word embeddings

| Technique | Status | Evidence / next experiment |
|---|---|---|
| Word2Vec skip-gram / CBOW, analogies, visualisation | not applicable | Homework topic; the product uses contextual sentence encoders. |
| Training own vector representations | deferred | See "fine-tuned bi-encoder" (section 2). Static vectors are not planned. |

### Unit 2 — attention, transformers, tokenization

| Technique | Status | Evidence / next experiment |
|---|---|---|
| Self-attention, multi-head, positional encoding, residual/LayerNorm, FFN | not applicable | Model internals; consumed through hosted and sentence-transformer models. |
| Tokenization strategy (subword, Turkish fertility) | adopted (lexical side) | Turkish-safe, course-code-aware tokenizer for BM25/BM25F; diacritic folding in intent and grounding. Next: add a Turkish stemmer to the BM25F tokenizer and score it on v2 dev (TR slice). |

### Unit 3 — BERT (NLU)

| Technique | Status | Evidence / next experiment |
|---|---|---|
| Encoder features + classification head (sequence classification) | adopted | Intent v2: frozen multilingual-e5-base + LR; test macro-F1 0.779 [0.663, 0.832] (I §5). |
| Lexical baseline (TF-IDF + LR) | tested, rejected | dev stack macro-F1 0.713 vs 0.860 (I §4). |
| kNN over sentence embeddings | tested, rejected | dev 0.678 to 0.778 (I §4). |
| Fine-tuning strategies (full, partial freezing, SetFit) | BLOCKED (memory) | Implemented in `benchmark_intent_v2.py --heavy`, 3 seeds, not run on the 8 GB host. Next: run SetFit on MiniLM and e5-small on a fresh intent split (v3) with the same family-cluster bootstrap. |
| Token classification / BERT QA | not applicable | Entities are parsed deterministically (course codes, terms, programmes). |
| BERT flavours (DistilBERT, RoBERTa, ...) | not applicable | Choice is among multilingual sentence encoders (MiniLM, e5-small, e5-base). |

### Unit 4 — GPT (NLG)

| Technique | Status | Evidence / next experiment |
|---|---|---|
| Causal masking, pre-training, generation loop | not applicable | Hosted gpt-oss models. |
| Few-shot prompting | BLOCKED | `few_shot_grounded` directive registered (hash `59756354...`); Stage B not generated (G §5). Next: run P2 on the 25 dev items when the daily cap allows, then test once if the dev rule passes. |
| Fine-tuning with the HF Trainer | not applicable | No model training in the application. |

### Unit 5 — semantic search

| Technique | Status | Evidence / next experiment |
|---|---|---|
| Retriever / generator split | adopted | A §2.7, §2.9. |
| Dense bi-encoder (mean pooling, L2, cosine) | adopted inside hybrid | multilingual-e5-small with `query:`/`passage:` prefixes; alone test Hit@5 0.539, fused +1.7 pts (R §11). |
| Vector index | adopted | Exact cosine over a 58 MB matrix per corpus fingerprint (no ANN needed at 38k chunks); Chroma kept for the legacy path. |
| BM25 / BM25F | adopted (BM25F) | +21 pts Hit@5 over BM25 on test (R §13). Next: sweep field weights and k1/b on v2 dev. |

### Unit 6 — advanced prompting and RAG

| Technique | Status | Evidence / next experiment |
|---|---|---|
| Prompt design (role, instruction, context, output structure, constraints) | adopted | Frozen application prompt, hash `29bae534...`; changes need a new preregistration. |
| Chain-of-thought | adopted (hidden) | gpt-oss hidden reasoning; never stored. Effort varied in Stage A: low effort rejected (acceptable -0.09 [-0.25, +0.07], TR -0.44; G §5). |
| Cross-encoder reranking | tested; off by default since v4 | test Hit@1 +0.012 [+0.003, +0.021] gated (R §8); unconditional use rejected (dev Hit@1 -0.161). v4 (R §18): after structural routing the gated fusion adds no Hit@5 on dev (0.974 vs 0.976 off), so it is not loaded; `ADVISU_RERANK` restores it. |
| Two-stage retrieve-then-rerank | adopted | depth 200 first stage, rerank depth 10, top 6 to the generator. |
| Chunking (fixed, overlap, structure-aware, title prepending) | tested, rejected (alternatives); shipped kept | Rule C: `fixed_600_o15` test Hit@5 -0.008, Hit@1 -0.040; course prelude worth 5.2 pts dev Hit@5 (R §8). |
| Query rewriting | adopted (deterministic) | retrieval rewrite (+2.4 Hit@1, R §11; v3 dev: dropping it costs 2.1 pts Hit@5) and follow-up rewrite (I §8). LLM rewrite tested, rejected (stale ids). |
| Multi-query RAG | tested, rejected | deterministic multi-query RRF never above the single rewrite (R §11). |
| Multi-hop RAG | not applicable (for now) | Multi-step academic reasoning is done by deterministic engines. Next, if needed: a bounded second retrieval for comparison questions (CS 412 vs CS 445 gets no syllabus rows today, G §4). |
| Fine-tuning an embedding model | deferred | See "fine-tuned bi-encoder" (section 2). |
| RAG chatbot with open / closed LLMs | adopted | Provider-neutral adapter (Groq, Mistral, OpenRouter). |

### Unit 7 — evaluation

| Technique | Status | Evidence / next experiment |
|---|---|---|
| Retrieval metrics (Hit@k, Recall@k, MRR, nDCG) | adopted | v2 report, paired bootstrap + permutation (R §6). v3 reports Hit@k and capped Recall@k separately at k = 1, 5, 6 (the real context budget), 10 with bootstrap CIs and n (R §17). Next: graded relevance so nDCG is informative; Precision@k/MAP in `retrieval_lab.metrics`. |
| RAG generation evaluation (faithfulness, answer relevance, context precision / recall) | adopted | `server/evaluation/rag_eval.py` (G §3, §5). |
| LLM-as-a-judge, validated against humans | adopted | 50 hand labels, `faithful` kappa 0.75 (G §3). |
| Judge bias (self-preference, position) | partially controlled | Pointwise judging has no position bias; self-preference risk remains (same gpt-oss family). Next: re-judge the 50 rows with a different-family judge and report kappa. |
| Classification evaluation (macro-F1, per class, calibration) | adopted | I §5, §6 (ECE, reliability bins, risk-coverage). |
| Benchmarks, saturation, contamination | adopted as practice | Preregistration, single test look, post-hoc flags (evaluation summary §7). |
| Turkish-specific evaluation | adopted | TR/EN slices in every study; mixed-language slice too small. Next: collect 50+ consented real code-switched questions. |

### Unit 8 — local deployment (Ollama, vLLM, quantization)

| Technique | Status | Evidence / next experiment |
|---|---|---|
| Local LLM inference (Ollama / vLLM) | deferred | All generation is hosted (Groq). Next: run the Stage A/B dev arms against a local gpt-oss-20b through the same adapter to remove the daily-cap blocker; compare `acceptable` with a paired test. |
| Quantization | tested, rejected (reranker) | Dynamic int8 mmarco: worse and 7x slower on CPU (R §8). LLM quantization not applicable while hosted. |
| KV cache, PagedAttention, continuous batching, roofline | not applicable | Server-side inference internals. |

### Unit 9 — knowledge graphs

| Technique | Status | Evidence / next experiment |
|---|---|---|
| Knowledge graph / GraphRAG | deferred | Prerequisites are a deterministic graph inside the planner, now built from the official SUIS catalog (`data/prerequisites/202601.jsonl`: 621/821 courses verified, parsed and/or trees, every edge with its catalog URL; 202401 pool coverage required 118/124, core 286/298, area 838/883, free 5,099/5,645, was 64, 60, 107, 243). Next: expose that graph (no LLM-built edges) as a retrieval view for "what does X unlock" questions and score it on new items. |

### Unit 10 — agents

| Technique | Status | Evidence / next experiment |
|---|---|---|
| Tool use (host executes, model never decides facts) | adopted (inverted) | Deterministic engines run before the model; the model explains verified results (CLAUDE.md §1). |
| ReAct loop, plan-and-execute, multi-agent frameworks | not applicable | Contract forbids model-decided academic facts; no autonomous loop. |
| Secure tool / file access (path traversal, allowed roots) | adopted | Ingestion fails closed on traversal, symlink escape, private markers (CLAUDE.md §5). |
| Agentic RAG self-correction (re-retrieve before refusing) | deferred | Next: one bounded re-retrieval with a widened data-role filter when grounding fails on `low_support`; preregister on the grounding dev rows, measure false refusal and catch. |
| Graceful refusal | adopted | Abstention statuses (A §1); grounding v2 catch 14/14 (G §4). |
| Trajectory vs outcome evaluation | partially adopted | Intent errors are attributed to the deciding stage (I §5.2). Next: log the per-request stage path (now emitted by the progress hooks) in endpoint benchmarks and score it. |

### Review-sheet extras (decoding, alignment, reliability)

| Technique | Status | Evidence / next experiment |
|---|---|---|
| Decoding (temperature, top-p, max tokens, seed) | adopted | T = 0, max 1024, seed plumbed, `finish_reason` logged (G §8). Next: preregistered arm raising `LLM_MAX_TOKENS` against truncation. |
| Structured output (JSON mode / schema) | BLOCKED | `json_structured` + strict schema + adapter `response_format` registered; Stage B not run. |
| SFT, label masking, DPO, GRPO, LoRA | not applicable | No model training. |
| pass@k / pass^k reliability | deferred | Next: k = 5 repeated runs of the 12-row endpoint set and the 25 dev generation items; report pass^5 for `acceptable`. Needs a non-capped provider. |
| Model selection / cascade | tested, not recommended | 20b to 120b cascade: acceptable 0.48 vs 0.56, p95 4.6 s (G §5). |

## 2. Beyond the course

| Technique | Status | Evidence / next experiment |
|---|---|---|
| Source-aware metadata / record-type boost | adopted | Largest single effect: +8.2 pts test Hit@5 (R §1). |
| Source-gated reranking (route the cross-encoder by query cue) | adopted | R §8, Rule B. |
| Academic-term filter for syllabus evidence (one term per course: asked term, else newest) | adopted (correctness rule) | An older syllabus is never evidence for the current term. v3 test (R §17): newest-term syllabus Hit@5 0.725 -> 0.907 within the deployed stack, explicit-term questions Hit@1 0.469 -> 0.922; alone +0.006 Hit@5 [+0.003, +0.009], +0.061 Hit@1. |
| Course-delivery cue vocabulary (assessment, exams, assignments, textbook -> syllabus) | adopted | From one end-to-end failure (CS 412 assessment question got only other programmes' pool rows). v3 dev +5.0 pts Hit@5 alone; test assessment questions 0.315 -> 0.842, all 29 remaining misses on cue-free test-only wording. |
| Course-duplicate collapse (at most 2 pool rows per named course in the head) | adopted | v3 dev +3.0 pts Hit@5 alone, suggested-plan Hit@5 0.730 -> 0.836 with cues; nothing is removed, only reordered. |
| Course-code exact-match bonus 2.0 (vs 1.0) | tested, not selected | v3 dev +2.1 pts Hit@5 alone, below cues + dedup (+7.1); not combined. |
| Reciprocal Rank Fusion with tuned k and weights | adopted | k = 10, 1:1 (R §11). |
| Temperature scaling + selective classification | adopted | ECE 0.212 to 0.069; tau 0.40 (I §6). |
| Claim decomposition with structured hard checks | adopted | Grounding v2 (G §4). |
| HyDE | deferred | Needs a provider call per query. Next: dev-only pilot on the v2 TR slice with a local generator; adopt only if Hit@5 gain CI excludes 0 and p95 stays under 300 ms. |
| SPLADE (learned sparse) | deferred | No multilingual SPLADE at CPU budget. Next: score a multilingual SPLADE checkpoint as an extra RRF arm on v2 dev on a larger host. |
| ColBERT / late interaction | deferred | Index size and CPU latency. Next: PLAID index on the 661 syllabus chunks only (where prose matters), as a gated arm. |
| bge-m3 (dense + sparse + multi-vector) | deferred (memory) | About 2.2 GB; fails the 60-min cache rule here. Next: build on a 16 GB+ host, score on v2 dev, then a v3 test. |
| bge-reranker-v2-m3 | deferred (memory) | Crashed host context (R prereg entry 2). Next: seeded 150-query dev subset on a larger host, gated and fused like the winner. |
| Contextual retrieval headers (prepend course/section context to chunks) | adopted (course prelude) | Removing the prelude costs 5.2 pts dev Hit@5 (R §13). Next: add programme/term headers to structured-row embeddings and re-score dense alone. |
| Structural record routing (rule-based, corpus lexicons) | adopted | v4 test Hit@5 0.978 [0.971, 0.984], Recall@10 0.972 vs 0.835 / 0.851; aggregate/rule questions 0.21 -> 0.90, category minimums 0.43 -> 0.97 (R §18). Fixes the dominant v2/v3 error (record granularity). |
| Learned record-granularity router | deferred | The rule-based router reached the target; a learned router needs fresh splits and logged student questions to show it generalises better. |
| RAPTOR (recursive summaries) | not applicable | Summaries would be model-generated academic facts (CLAUDE.md §1.2). |
| GraphRAG over prerequisites | deferred | See unit 9; deterministic graph only. |
| LLM listwise reranking | deferred | Provider cost per query; earlier pointwise pilot ran about 3.3 s/query. Next: listwise rerank of the top 10 on a 150-query dev sample with a local model; compare Hit@1 with the gated cross-encoder. |
| Self-consistency | deferred | k-fold token cost under the daily cap; arithmetic is deterministic anyway. Next: k = 5 samples at T = 0.7 on the 25 dev items, majority on the grounded claim set; adopt only with a non-inferior `acceptable`. |
| Constrained decoding / JSON schema | BLOCKED | Same as structured output above. |
| DSPy-style prompt optimization under preregistration | deferred | Next: optimize the directive (never the frozen template) on generation train items only, freeze the result, run one dev comparison against `structured_lookup`, then one test look. |
| Conformal abstention | deferred | Next: split-conformal threshold on grounding support using the dev rows, target false-refusal coverage 90%, validated on a fresh grounding test split. |
| Fine-tuned bi-encoder on the train split | deferred | v2 train (694 items) is unused by design. Next: MultipleNegativesRankingLoss on e5-small with BM25F hard negatives, selected on a fresh dev split, tested on v4 (v3 test is read) to avoid template fitting. |
| Active learning for intent labels | deferred | Next: rank unlabeled real (consented) questions by intent-v2 entropy below tau, label the top 100 with a second annotator, retrain, and report agreement. |
| NLI / entailment grounding | deferred (download not approved) | Would address open-ended over-refusal (0.17). Next: multilingual NLI on the 24 open-ended rows as a soft-check replacement, preregistered against v2. |

## 3. Counts

By the first status word of each row. Course units (section 1), 49 rows: 22 adopted, 2 partial,
5 tested and rejected, 1 tested and not recommended, 3 BLOCKED, 6 deferred, 10 not
applicable. Beyond the course (section 2), 26 rows: 9 adopted, 1 tested and not selected, 1 BLOCKED, 14
deferred, 1 not applicable. The counts are a reading aid; the evidence column is what matters.
