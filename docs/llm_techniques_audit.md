# LLM technique audit — CS455 notes vs. adviSU implementation

> **Superseded (2026-12-05).** This November audit scored techniques by reading code at `e1e2241`,
> before the December benchmarks. Its roadmap items 1–4, 6 (query rewriting) and 7 have since been
> carried out and measured. Use instead:
> [`pipeline_architecture.md`](pipeline_architecture.md) (how the pipeline works now),
> [`evaluation_summary_202612.md`](evaluation_summary_202612.md) (every benchmark, CI, protocol,
> status) and [`cs455_technique_map.md`](cs455_technique_map.md) (technique status with evidence).
> The text below is kept unchanged as a historical record; file/line references in it may point
> to removed modules (`reranker.py`, `hybrid_retriever.py`, `dense_retriever.py`).

Audience: coding agents and developers. Companion to `CLAUDE.md`; the human-readable version of this file is the in-app `/dev` page (`frontend/src/pages/DevPage.tsx`, data in `frontend/src/data/pipelineAudit.json`).

- Audited commit: `e1e2241` (main, 2026-11-20). Method: every technique taught in the CS455 material (main LLM notes PDF, study workbook, project proposal, intent-detection report, HW2 notebook + prompt log) was inventoried, then each was traced in the code by reading it. No benchmark was re-run for this audit; scores are a code-reading judgement, not a measurement.
- Score = closeness to the standard literature implementation named in each entry (0–100). It is **not** a product-quality score: several low scores are deliberate trade-offs (deterministic-first design, frozen prompt).
- Status: `implemented` / `partial` / `missing` / `n/a` (model-internals topics that an application does not implement).
- Not inspected: figure-only content on notes pp. 11–52 and 83–130; notebook cell outputs.

Totals: 61 techniques — 26 implemented, 16 partial, 11 missing, 8 n/a. Mean score of scored techniques: 64/100.

## 1. Stage summary (pipeline order)

| # | Stage | Techniques | Mean score | Weakest item |
|---|---|---|---|---|
| 0 | offline: data pipeline / ingestion | 2 | 76 | Corpus cleaning, deduplication, PII/private-source exclusion (72) |
| 1 | offline: chunking | 1 | 55 | Chunking long texts (55) |
| 2 | offline: embedding / indexing | 5 | 67 | Lexical tokenisation / Turkish morphology handling (60) |
| 3 | request validation / admission reservation | 1 | 85 | Agent safety budgets: max_iters / token budget / cost runaway control (85) |
| 4 | content-safety classification | 1 | 70 | Safety evaluation / harmful-content policy (70) |
| 5 | prompt-injection / extraction guardrail | 1 | 82 | Direct prompt-injection defence (82) |
| 6 | language analysis | 1 | 75 | Bilingual (75) |
| 7 | canonical intent resolution | 2 | 44 | Encoder fine-tuning strategies (40) |
| 8 | profile / course-history command & conversation context | 2 | 52 | Query rewriting (40) |
| 9 | deterministic major / planner / schedule / audit path | 3 | 72 | Tool use / function calling (60) |
| 10 | profile-scoped retrieval policy | 1 | 85 | Query routing and metadata filtering (85) |
| 11 | hybrid retrieval and optional reranking | 9 | 65 | Multi-query retrieval (35) |
| 12 | retrieval instruction-boundary quarantine | 1 | 88 | Indirect prompt-injection defence (88) |
| 13 | bounded provider adapter / generation | 11 | 54 | Tree-of-Thought / Graph-of-Thoughts (20) |
| 14 | output, citation, secret, language validation | 2 | 71 | Source citation and citation correctness (62) |
| 15 | confidence admission / safe abstention | 2 | 60 | Hallucination control and graceful refusal (60) |
| 16 | usage reconciliation | 1 | 78 | Cost, latency and token telemetry (78) |
| 17 | offline: evaluation | 8 | 56 | RAG generation evaluation (12) |
| 99 | n/a: model internals / training (outside application scope) | 7 | — | — |

## 2. Priority roadmap (highest impact first)

Work these in order unless the user says otherwise. Each item names the constraint that applies.

1. **RAG generation evaluation (12 → target 80, effort M).** Add `server/evaluation/ragas_eval.py`: faithfulness, answer relevance, context precision/recall with a judge model different from the generator; validate the judge on ~50 hand-labelled rows. Store scores and digests only (CLAUDE.md §1.7, §9).
2. **Intent classifier (48 → 80, M).** Build a real TR+EN labelled set with a frozen train/dev/test split and an out-of-scope class; fine-tune a multilingual encoder (SetFit on the MiniLM backbone or BERTurk); calibrate the 0.3 abstention threshold on dev. New intents enter only at the canonical boundary in `modules/intents.py`.
3. **Cross-encoder reranking (55 → 80, M).** Retire `modules/reranker.py` (English ms-marco + additive metadata bonus, measured harmful); make `retrieval_lab.rerank` (bge-reranker-v2-m3 + RRF) the only reranker and cut its latency (depth 10, smaller multilingual model, ONNX/int8, warm load) so it can be on by default. Winner selection must follow `docs/reranking_winner_selection_preregistration.md`.
4. **Chunking (55 → 80, M).** Structure-aware splitting with title/section prepending for prose sources, plus the chunk-size/overlap ablation the proposal promised. Structured JSONL records already bypass chunking and must keep doing so.
5. **Hallucination control and confidence (60 → 80, M)** and **citation correctness (62 → 80, M).** Calibrate the confidence gate on labelled dev data; move from "citation is authorised" to "cited span supports the claim" (sentence-level attribution check). Confidence must stay observable-signal only (CLAUDE.md §3).
6. **Query rewriting (40 → 75, M)** and **self-correction re-retrieve (missing, S).** Standalone-query rewrite for follow-ups before retrieval; one bounded re-retrieval when evidence is insufficient, before abstaining. Both stay behind the deterministic paths and inside the admission reservation.
7. **Dead code / BM25 hygiene (S).** `server/modules/hybrid_retriever.py:87` calls `bm25_retriever.search`, which does not exist; the module has no callers — delete it. Apply the Chroma-path BM25 gaps listed below.
8. **True token streaming (40 → 80, M).** `/ask/stream` currently streams a finished answer; stream provider tokens through the adapter while keeping output validation before persistence.
9. **Reliability evaluation pass^k (40 → 75, S)** over the endpoint benchmark (k repeated runs per row).
10. **Prompt-level techniques (few-shot 42, CoT 50, structured output missing, L).** Blocked by design: the application prompt is bound to the provider preregistration hash. Any change needs a new preregistration and a new dev/final protocol (CLAUDE.md §3 "Providers and prompting"). Do not edit the prompt in place.

Explicitly out of scope (n/a): transformer/GPT internals, quantisation, LoRA/RLHF, training mechanics — the app consumes hosted models.

## 3. Technique detail (pipeline order)

### Stage 0 — offline: data pipeline / ingestion

#### Corpus cleaning, deduplication, PII/private-source exclusion

- **Status:** implemented · **Score:** 72/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar p.53 (Decoding LLMs, Stage 1 filters); 2026-04-16_cs455-llm-study-workbook-2.tex Unit 1; hw2.ipynb/hw2_promptlog.md Task 1; 2026-05-10_cs455-proposal 3.5 — Data quality steps (URL/language filtering, text extraction, PII removal, dedup) determine model/RAG quality; HW2 dedups titles and builds one rich document_text field.
- **Literature reference:** FineWeb-style pipeline (Penedo et al. 2024); MinHash/SimHash near-dup (Broder 1997)
- **Code:** `server/modules/document_cleaner.py:21`, `server/modules/load_vectorstore.py:169`, `server/modules/load_vectorstore.py:191`, `server/modules/load_vectorstore.py:219`, `server/modules/source_of_truth.py:51`, `server/modules/source_indexer.py:63`, `server/modules/document_loaders.py:300`
- **Assessment:** NFC normalisation, zero-width stripping, content-hash source ids (idempotent upsert = exact dedup), fail-closed private-source/path-traversal policy. No near-duplicate detection, no header/footer/slide-number boilerplate removal (promised in the proposal 3.5), no language tagging at ingest (metadata 'language' is passed through, never detected).
- **To approach the literature implementation:**
  1. Add repeated header/footer/page-number stripping per PDF/PPTX in document_cleaner.clean_text (proposal 3.5 promised it).
  1. Add near-duplicate detection (MinHash over shingles) in load_vectorstore._records_to_chunks; the lab corpus has ~27k near-identical pool_course rows that currently are only disambiguated by metadata.
  1. Detect and store chunk language at ingest (modules.language.analyze_language) so retrieval can filter/boost by language.

#### Multi-format document loading with page/slide/section metadata

- **Status:** implemented · **Score:** 80/100 · **Effort to close gaps:** M
- **Notes:** 2026-05-10_cs455-proposal 3.5-3.6; 2026-06-08_llm-notlar p.65 (RAG) — Proposal: extract PDF/PPTX/DOCX/MD/TXT, keep source name + page/slide/section metadata for filtering and citations.
- **Literature reference:** Lewis et al. 2020 (RAG) corpus prep; Gao et al. 2024 RAG survey (indexing stage)
- **Code:** `server/modules/document_loaders.py:49`, `server/modules/document_loaders.py:62`, `server/modules/document_loaders.py:83`, `server/modules/document_loaders.py:130`, `server/modules/document_loaders.py:170`, `server/modules/document_loaders.py:209`, `server/modules/syllabus_pipeline.py:617`, `server/modules/load_vectorstore.py:303`
- **Assessment:** Seven loaders emit records with page/slide/section; metadata survives to chunk level and to the [Source: ...] header. PDF path is plain PyPDF (no layout/table/OCR handling), tables in DOCX only in the syllabus pipeline.
- **To approach the literature implementation:**
  1. Table-aware PDF extraction (pdfplumber/unstructured) for catalog and syllabus PDFs; PyPDF flattens tables.
  1. OCR fallback for scanned attachments (currently parse_state=failed).

### Stage 1 — offline: chunking

#### Chunking long texts (sentence / paragraph / fixed window, overlap, title prepending)

- **Status:** partial · **Score:** 55/100 · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.65 (Chunking Long Texts); 2026-04-16_cs455-llm-study-workbook-2.tex Unit 8; 2026-05-10_cs455-proposal 3.7 (300 vs 600 token ablation) — BERT encoders cap at 512 tokens; chunk at paragraph level (3-8 sentences) with 1-2 sentence overlap and prepend the document title to every chunk.
- **Literature reference:** Notes' paragraph+overlap+title recipe; Anthropic Contextual Retrieval 2024; LangChain RecursiveCharacterTextSplitter; Chen et al. 2023 (Dense X / proposition chunking)
- **Code:** `server/modules/load_vectorstore.py:277`, `server/modules/config.py:137`, `server/modules/syllabus_pipeline.py:733`, `server/modules/syllabus_pipeline.py:818`, `server/retrieval_lab/sparse.py:237`, `server/evaluation/ablation_configs.yaml:9`
- **Assessment:** General documents use RecursiveCharacterTextSplitter with CHUNK_SIZE=1000 / CHUNK_OVERLAP=150 measured in characters, not tokens or sentences, and no title is prepended to the embedded text (the [Source] header is added only at prompt time, main.py:1675). Syllabi do better: 1400/180 chars snapped to sentence boundaries plus a course/term/CRN prelude; the lab corpus is one structured record per chunk with an optional contextual header. The chunk-size ablation in ablation_configs.yaml is explicitly marked not automated/not run.
- **To approach the literature implementation:**
  1. Make chunking token-aware: RecursiveCharacterTextSplitter.from_huggingface_tokenizer with the embedding tokenizer; all-MiniLM-L12-v2 truncates at 128 word-pieces by default, so 1000-char chunks are silently truncated at embed time (verify max_seq_length and either raise to 256/512 or shrink chunks).
  1. Prepend document title / section to the embedded text in _records_to_chunks (as syllabus_pipeline already does), not only to the prompt header.
  1. Actually run the chunk-size/overlap ablation (300/500/600) that ablation_configs.yaml lists but ablation_runner.py does not automate.
  1. Sentence-boundary splitting for Turkish/English prose (currently only syllabus split_text snaps to '. ').

### Stage 2 — offline: embedding / indexing

#### Dense bi-encoder embeddings (mean pooling, L2 normalisation, cosine vs dot)

- **Status:** implemented · **Score:** 72/100 · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar pp.61-62 (Dense Retrieval - Bi-Encoders; Mean vs CLS pooling; similarity function); 2026-04-16_cs455-llm-study-workbook-2.tex Unit 8; hw2.ipynb/hw2_promptlog.md Task 2 — A bi-encoder encodes query and document separately (tokenize -> encoder -> mean pooling -> optional L2 norm); cosine is the standard similarity and equals dot product on normalised vectors.
- **Literature reference:** Reimers & Gurevych 2019 (SBERT); Karpukhin et al. 2020 (DPR); Wang et al. 2022/2024 (E5, multilingual-E5)
- **Code:** `server/retrieval_lab/dense.py:70`, `server/retrieval_lab/dense.py:140`, `server/retrieval_lab/dense.py:203`, `server/modules/lab_retriever.py:41`, `server/modules/load_vectorstore.py:98`, `server/modules/config.py:99`, `server/modules/dense_retriever.py:16`, `server/tests/test_dense_retrieval_resumability.py:1`
- **Assessment:** Lab path is textbook-correct: multilingual-e5-small with mandatory 'query: '/'passage: ' prefixes, normalize_embeddings=True, cosine via matrix product, scope applied as a pre-filter mask, fingerprinted resumable cache. But it covers only data/degree_requirements + data/minors; every other corpus (syllabi, catalog, uploaded sources) is embedded by the Chroma path with English-only all-MiniLM-L12-v2 for a TR/EN product, default L2 space and an ad-hoc 1/(1+d) score. No domain fine-tuning; smallest E5 model.
- **To approach the literature implementation:**
  1. Unify on one multilingual embedder: set EMBEDDING_MODEL_NAME to intfloat/multilingual-e5-small|base for Chroma (with prefix handling in get_embedding_model) and re-index; MiniLM-L12 is English-only and the notes' own TR-MTEB point applies.
  1. Create the Chroma collection with hnsw:space=cosine (get_chroma_collection_configuration) instead of default L2 + 1/(1+d).
  1. Extend retrieval_lab.corpus.load_corpus to syllabi/suggested programs/catalog so the benchmarked retriever serves all intents (COVERED_DOCUMENT_TYPES is only course/minor).
  1. Benchmark e5_base / bge_m3 on the held-out split (configs already exist in DENSE_CONFIGS).

#### Vector database / ANN index (FAISS, Chroma)

- **Status:** implemented · **Score:** 70/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar p.62, p.64 (ANN search top-100); 2026-05-10_cs455-proposal 3.5, 3.10; hw2.ipynb/hw2_promptlog.md Task 2 (FAISS IndexFlatIP) — Embed once offline, store in a vector DB, retrieve by (approximate) nearest-neighbour search with metadata.
- **Literature reference:** Malkov & Yashunin 2018 (HNSW); Johnson et al. 2019 (FAISS)
- **Code:** `server/modules/load_vectorstore.py:107`, `server/modules/load_vectorstore.py:116`, `server/modules/load_vectorstore.py:329`, `server/retrieval_lab/dense.py:152`, `server/retrieval_lab/dense.py:213`
- **Assessment:** Chroma persistent HNSW collection with batched upsert and primitive metadata; the lab index is an exact brute-force matrix product over ~30k memory-mapped vectors (appropriate at this scale, no recall loss). HNSW parameters (M, ef_construction, ef_search) and the distance space are left at defaults, and index recall is never measured.
- **To approach the literature implementation:**
  1. Set hnsw space=cosine and explicit ef_search/M in get_chroma_collection_configuration and record them in the benchmark manifest.
  1. Measure ANN recall vs exact search once (Chroma vs lab DenseIndex on the same vectors).

#### Lexical tokenisation / Turkish morphology handling (tokenizer fertility)

- **Status:** partial · **Score:** 60/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar p.86 (Tokenizer Fertility and Turkish); 2026-04-16_cs455-llm-study-workbook-2.tex Unit 1 (subword/BPE, OOV); 2026-06-08_llm-notlar p.14, p.43 (WordPiece, byte-level BPE) — Tokenisation is not a detail: agglutinative Turkish fragments badly under English-centric tokenizers; subword methods mitigate OOV.
- **Literature reference:** Robertson & Zaragoza 2009 (BM25 preprocessing); Zemberek / Snowball Turkish stemmer; fastText subword n-grams (Bojanowski 2017)
- **Code:** `server/retrieval_lab/text.py:61`, `server/retrieval_lab/text.py:73`, `server/modules/bm25_retriever.py:26`, `server/modules/claim_coverage.py:16`
- **Assessment:** tokenize_v2 does Turkish-safe casing, ASCII folding and bidirectional course-code tokens for the BM25F path. There is no stemming/lemmatisation or character n-grams, so inflected Turkish forms ('dersleri', 'derslerin') do not match 'ders'; the shipped Chroma-path tokenizer is still [a-z0-9]+ which treats Turkish letters as separators.
- **To approach the literature implementation:**
  1. Add a Turkish stemmer (Snowball 'turkish' or fixed-length 5-char prefix truncation) to tokenize_v2 and re-run the frozen BM25F benchmark; this changes the benchmarked tokenizer so it needs a new dated run, not an in-place edit.
  1. Replace modules.bm25_retriever._tokenize with tokenize_v2 on the Chroma path (keep tokenize_original only as the benchmark baseline).

#### Static word embeddings (Word2Vec skip-gram/CBOW, GloVe, fastText, LSA, t-SNE)

- **Status:** n/a · **Score:** —
- **Notes:** 2026-06-08_llm-notlar pp.2-5 (Unit 1 Word Embeddings); 2026-04-16_cs455-llm-study-workbook-2.tex Unit 2; 2026-05-18_intent-detection-final-report 2.1 (FastText features) — Dense static vectors learned from co-occurrence; skip-gram vs CBOW, negative sampling, subsampling, fastText char n-grams for OOV.
- **Literature reference:** Mikolov et al. 2013; Pennington et al. 2014; Bojanowski et al. 2017
- **Assessment:** Superseded in this system by contextual sentence encoders (E5 / MiniLM); no static-embedding component is needed for retrieval or intent routing.

#### Training bi-encoders (MultipleNegativesRankingLoss, hard negatives)

- **Status:** missing · **Score:** — · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.64 (Training Biencoders and Crossencoders; hard negatives: BM25 / bi-encoder / random) — Fine-tune a bi-encoder on (query, positive) pairs with in-batch negatives (MNRL) plus mined hard negatives to fix domain shift and query-document asymmetry.
- **Literature reference:** Henderson et al. 2017 (MNRL); Karpukhin et al. 2020 (DPR hard negatives); Xiong et al. 2021 (ANCE)
- **Code:** `data/benchmark/retrieval_train.jsonl:1`, `server/retrieval_lab/dense.py:65`
- **Assessment:** All dense models are used off-the-shelf. Worth adding: a train split with gold chunk ids already exists and BM25F provides hard negatives; the notes' 'out-of-domain degradation' limit applies directly (near-identical curriculum rows). Plug-in point: a new DENSE_CONFIGS entry pointing at the fine-tuned checkpoint, evaluated through run_retrieval_lab on the frozen test split.
- **To approach the literature implementation:**
  1. Fine-tune multilingual-e5-small with sentence-transformers MultipleNegativesRankingLoss on retrieval_train.jsonl, hard negatives = BM25F top-20 non-gold from the same program/term.
  1. Guard against template leakage: train/test questions come from the same templates (report Limitation 1), so report on a paraphrased held-out set.

### Stage 3 — request validation / admission reservation

#### Agent safety budgets: max_iters / token budget / cost runaway control

- **Status:** implemented · **Score:** 85/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar p.122 (why max_iters), p.129 (Infinite loops: max_iters or token_budget), p.128 (Cost & latency level) — Bound loops and spend so a misbehaving LLM pipeline cannot run away on cost.
- **Literature reference:** Notes Module 3 production failure modes; token-bucket / circuit-breaker patterns (Nygard 2007)
- **Code:** `server/modules/resource_controls.py:1`, `server/modules/rate_limit_backends.py:1`, `server/modules/llm_providers.py:521`, `server/modules/config.py:40`, `server/tests/test_shared_resource_controls.py:1`
- **Assessment:** Per-identity HMAC-keyed atomic reservation of daily provider calls/tokens/cost, reconciled in finally; provider adapter enforces bounded retries, non-extendable deadline, circuit breaker and forbids per-call max_tokens/temperature overrides. There is no agent loop, so the loop-budget risk does not arise.
- **To approach the literature implementation:**
  1. Input-token (context) budget is not enforced before the provider call; add a tokenizer-based cap on the stuffed context in main.py before get_llm_chain.

### Stage 4 — content-safety classification

#### Safety evaluation / harmful-content policy (Safety level of agent evaluation)

- **Status:** implemented · **Score:** 70/100 · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.128 (level 5 Safety), p.53 (helpful/harmless/honest), p.105 (alignment) — Production systems must check policy violations and harmful requests, not only answer accuracy.
- **Literature reference:** Llama Guard (Inan et al. 2023); OpenAI moderation taxonomy; Perspective API
- **Code:** `server/modules/content_safety.py:197`, `server/main.py:2597`, `server/evaluation/content_safety_benchmark.py:1`, `data/benchmark/safety_intent_matrix_v1.jsonl:1`
- **Assessment:** Deterministic category classifier (self-harm, hate, violence, harassment, profanity) with CS-technical exemptions, run before guardrails and provider access, with a frozen benchmark (recall 1.0 / false-refusal 0.0 on 42 cases). It is regex-based and bilingual only; the benchmark is small and author-written, so robustness to paraphrase is unmeasured.
- **To approach the literature implementation:**
  1. Add an independent, larger paraphrase/obfuscation test set (not authored alongside the regexes).
  1. Optional second-stage learned classifier (Llama Guard / multilingual toxicity model) behind a flag, measured as a union with the deterministic layer per CLAUDE.md section 3.

### Stage 5 — prompt-injection / extraction guardrail

#### Direct prompt-injection defence (delimiters, separating user input from instructions)

- **Status:** implemented · **Score:** 82/100 · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.80 (practice 07-C: undelimited user_input + context raises injection risk) — Separate role/task/context/user input with explicit delimiters and rules; unseparated concatenation enables prompt injection.
- **Literature reference:** Greshake et al. 2023; OWASP LLM Top-10 (LLM01); Hines et al. 2024 (spotlighting)
- **Code:** `server/modules/guardrails.py:53`, `server/modules/guardrails.py:65`, `server/modules/guardrails.py:312`, `server/main.py:2607`, `server/modules/llm.py:256`, `data/benchmark/security_adversarial_v2.jsonl:1`
- **Assessment:** Input is NFKC-normalised, decoded (base64/hex/URL variants with size limits) and pattern-assessed before any provider call; the prompt places context and question in labelled sections. Detection is signature-based (52/52 on an in-house set) with no learned detector and no independent red-team, as CLAUDE.md section 11 itself notes.
- **To approach the literature implementation:**
  1. Add a learned injection classifier (e.g. Prompt-Guard / deberta-v3 injection model) as a second layer and report union recall.
  1. External adversarial set (e.g. translated Tensor Trust / BIPIA samples) for an out-of-distribution number.

### Stage 6 — language analysis

#### Bilingual (TR/EN) handling and Turkish-specific evaluation

- **Status:** implemented · **Score:** 75/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar p.116 (Turkish evaluation: TR-MMLU, TR-MTEB; translation noise); 2026-05-10_cs455-proposal 3.7 (Turkish + English questions) — Evaluate natively in Turkish; translated benchmarks mislead. The proposal promises TR and EN question sets.
- **Literature reference:** fastText lid.176 (Joulin et al. 2017); MTEB/TR-MTEB (Muennighoff et al. 2023)
- **Code:** `server/modules/language.py:100`, `server/modules/llm.py:21`, `server/main.py:1628`, `server/evaluation/language_benchmark.py:1`, `server/retrieval_lab/text.py:68`
- **Assessment:** Explainable TR/EN/mixed detector (100/100/20 benchmark), answer-language directive placed at both ends of the prompt, and an output-language check feeding confidence. Retrieval benchmarks are not stratified by query language and the Chroma embedder is English-only, so cross-lingual retrieval quality is unmeasured.
- **To approach the literature implementation:**
  1. Report Recall@10/MRR separately for TR and EN queries in run_retrieval_lab (add a language column to retrieval_test.jsonl).
  1. Compare against fastText lid.176 on code-switched student text to validate the rule-based detector.

### Stage 7 — canonical intent resolution

#### Intent classification (TF-IDF + LR baseline, encoder features, BERT)

- **Status:** implemented · **Score:** 48/100 · **Effort to close gaps:** M
- **Notes:** 2026-05-18_intent-detection-final-report whole report (SNIPS; LR/NB/XGBoost/LSTM/BiLSTM slot-gated, TF-IDF + FastText); 2026-06-08_llm-notlar p.38 (BERT for downstream tasks, sequence classification); 2026-06-08_llm-notlar p.107 (BERT still best for classification) — Intent detection compared classical TF-IDF/FastText models against sequence models; BERT-style encoders with a classification head are the recommended next step.
- **Literature reference:** Devlin et al. 2019 (BERT fine-tuning); Goo et al. 2018 (slot-gated); Casanueva et al. 2020 (few-shot intent with dual encoders); Larson et al. 2019 (CLINC150, out-of-scope)
- **Code:** `server/modules/intent_detector.py:67`, `server/modules/intent_detector.py:97`, `server/modules/intent_detector.py:127`, `server/evaluation/benchmark_intent_models.py:147`, `data/benchmark/intent_model_selection.json:1`, `server/modules/intents.py:1`, `server/modules/rag_router.py:72`, `server/tests/test_intent_routing.py:1`
- **Assessment:** TF-IDF(1,2)+LogisticRegression baseline trained on ~38 inline synthetic sentences; the selected model is LR over frozen paraphrase-multilingual-MiniLM-L12-v2 embeddings, chosen on only 84 samples with 4-fold CV (macro-F1 0.737 vs 0.348). No held-out test set, no fine-tuning, a fixed uncalibrated 0.3 threshold, and 7 classes while the app uses more intents patched by deterministic regex guards. Far below the notes' own SNIPS setup (13k sentences, 70/15/15 split, ~0.97 F1).
- **To approach the literature implementation:**
  1. Build a real labelled set (>=50-100 TR+EN utterances per canonical intent incl. out-of-scope) with a frozen train/dev/test split; 84 samples cannot support model selection.
  1. Fine-tune a multilingual encoder (BERTurk / xlm-roberta-base / SetFit on the MiniLM backbone) instead of frozen-feature LR; keep the benchmark-selected gate in BenchmarkSelectedIntentDetector._selection_approved.
  1. Calibrate the 0.3 abstention threshold on dev (temperature scaling + coverage-risk curve; evaluation/confidence_calibration.py already has the tooling).
  1. Constraint: classifier labels are the legacy Turkish vocabulary bound to the frozen prompt via intents.to_legacy; add intents at the canonical boundary only.

#### Encoder fine-tuning strategies (full / partial freezing / feature extraction, task heads)

- **Status:** partial · **Score:** 40/100 · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar pp.38-41 (2.10.1 fine-tuning strategies; pooler vs mean pooling); 2026-06-08_llm-notlar p.107; 2026-04-16_cs455-llm-study-workbook-2.tex Unit 5 — Three options for a pretrained encoder: full fine-tuning (best), freeze lower layers, or feature extraction with only a classifier trained (fastest, lowest quality).
- **Literature reference:** Devlin et al. 2019; Howard & Ruder 2018 (ULMFiT gradual unfreezing); Tunstall et al. 2022 (SetFit)
- **Code:** `server/modules/intent_detector.py:119`, `server/evaluation/benchmark_intent_models.py:167`
- **Assessment:** Only the weakest of the three strategies is used: frozen sentence embeddings + sklearn LogisticRegression. No AutoModelForSequenceClassification head, no layer unfreezing, no comparison between strategies.
- **To approach the literature implementation:**
  1. Add full and top-4-layer fine-tuning arms to benchmark_intent_models.py and select by macro-F1 on a held-out split.

### Stage 8 — profile / course-history command & conversation context

#### Session-keyed conversation state and history trimming

- **Status:** implemented · **Score:** 65/100 · **Effort to close gaps:** S
- **Notes:** 2026-04-16_cs455-llm-study-workbook-2.tex Unit 8 (production chatbot patterns: output cleaning, token-based trim, session-keyed state, chat template) — Multi-user chatbots need per-session history (a single global list leaks context) and token-based trimming of that history.
- **Literature reference:** Workbook Unit 8 patterns; LangChain ConversationTokenBufferMemory / summary memory
- **Code:** `server/modules/conversation_memory.py:54`, `server/modules/conversation_memory.py:111`, `server/modules/conversation_memory.py:127`, `server/main.py:2851`, `server/main.py:1377`
- **Assessment:** History is keyed by sessionId AND username (owner check), only the last 3 turns are replayed, and replayed turns are wrapped in the untrusted-evidence boundary. Trimming is by turn count, not tokens; reference resolution is a regex that appends the last course code rather than a real contextual rewrite.
- **To approach the literature implementation:**
  1. Token-based trimming of recent_turns using the provider tokenizer estimate instead of limit=3.
  1. Rolling summary of older turns (deterministic slots already exist in working_context; extend rather than adding an LLM summariser).

#### Query rewriting (conversational -> standalone retrieval query)

- **Status:** partial · **Score:** 40/100 · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.65 (Advanced RAG 1: Query Rewriting), p.124 (Agentic RAG: rewrite before search), p.66 (pattern table) — Rewrite a verbose or conversational question into a short retrieval query that captures the real information need.
- **Literature reference:** Ma et al. 2023 (Rewrite-Retrieve-Read); Nogueira et al. 2019 (doc2query); Elgohary et al. 2019 (CANARD)
- **Code:** `server/main.py:1219`, `server/main.py:1246`, `server/modules/conversation_memory.py:54`, `server/retrieval_lab/rerank.py:56`
- **Assessment:** What exists is deterministic query expansion: per-intent keyword suffixes (_retrieval_query_for_intent), a pronoun-to-course-code resolver, and a structured-entity prefix for the reranker. Appending fixed English keyword bags adds the same terms to every query of an intent (hurts BM25 IDF discrimination) and there is no evaluated rewrite of vague or multi-turn questions.
- **To approach the literature implementation:**
  1. Measure whether the intent keyword suffixes help or hurt: add a with/without-expansion arm to run_retrieval_lab on the frozen split.
  1. Add an optional LLM rewrite step (one cheap call, temperature 0) for follow-up questions only, after intent resolution and before retrieval policy; it must go through llm_providers and be counted in the admission reservation, and must not touch the frozen llm.py prompt (use a separate small prompt).
  1. Keep the original question for BM25 exact-match of course codes (fuse original+rewritten with RRF).

### Stage 9 — deterministic major / planner / schedule / audit path

#### Tool use / function calling (host executes, model only requests)

- **Status:** partial · **Score:** 60/100 · **Effort to close gaps:** L
- **Notes:** 2026-06-08_llm-notlar pp.120-121 (Tool Use and Function Calling; LLM / Host / Tool responsibility split), p.54 (mitigation guide: use code tools for arithmetic/counting) — LLMs cannot execute or count reliably; a host program runs tools (calculator, code, search) and feeds results back; use tools for arithmetic.
- **Literature reference:** Schick et al. 2023 (Toolformer); OpenAI/Anthropic function-calling spec; Yao et al. 2023 (ReAct)
- **Code:** `server/modules/degree_audit.py:1`, `server/modules/course_planner.py:1`, `server/modules/schedule_planner.py:1`, `server/modules/gpa_planner.py:1`, `server/modules/official_lookup.py:1`, `server/main.py:3998`
- **Assessment:** The principle 'do arithmetic in code, not in the model' is implemented strongly: degree audit, GPA, prerequisites and timetable conflicts are deterministic engines whose output is injected as authoritative context or returned directly. But tool selection is done by intent routing + regex, not by model function calling; there are no JSON-schema tool declarations or tool_use/tool_result turns.
- **To approach the literature implementation:**
  1. Not recommended to convert to model-driven tool calling: CLAUDE.md product contract requires deterministic paths to return before generation, and the frozen prompt hash forbids adding tool instructions without a new preregistration.
  1. If desired as an experiment: expose the existing engines as read-only JSON-schema tools behind a feature flag in a separate endpoint and compare trajectory F1 against the router.

#### Agents: ReAct loop, plan-and-execute, multi-agent, LangGraph/CrewAI, MCP

- **Status:** missing · **Score:** — · **Effort to close gaps:** L
- **Notes:** 2026-06-08_llm-notlar pp.119-123 (Agents I: ReAct), pp.123-126 (Agents II: plan-and-execute, multi-agent, frameworks), pp.127-130 (MCP, HITL) — Agents interleave Thought/Action/Observation; advanced patterns add planners, supervisors/swarm coordination and MCP as a standard tool protocol.
- **Literature reference:** Yao et al. 2023 (ReAct); Wang et al. 2023 (Plan-and-Solve); Anthropic MCP spec 2024
- **Code:** `server/main.py:2541`, `server/modules/query_handlers.py:18`
- **Assessment:** The request path is a fixed single-pass pipeline (one retrieval, at most one provider call via RetrievalQA 'stuff'). No agent loop, planner, multi-agent coordination or MCP server exists. Low value for this product: the notes themselves say multi-agent is unjustified when one tool suffices, and the deterministic-first contract plus bounded provider budget argue against an autonomous loop. An MCP server exposing degree_audit/schedule tools would be the only cheap, defensible addition.
- **To approach the literature implementation:**
  1. Optional: FastMCP read-only server wrapping degree_audit / official_lookup (new process, no change to /ask).
  1. Do not add a ReAct loop to /ask without a new preregistered evaluation; each iteration is an extra provider call against the HMAC daily reservation.

#### Secure tool/file access (path traversal, sandboxing, human-in-the-loop approval)

- **Status:** implemented · **Score:** 85/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar pp.129-130 (FastMCP read_user_report path-traversal exercise; HITL approval gate), p.120 (security layers) — Tools that read files must resolve the path and check it stays under an allowed root; side-effectful actions need an approval gate.
- **Literature reference:** OWASP path traversal (CWE-22); notes' abspath + allowed-root prefix pattern
- **Code:** `server/modules/load_vectorstore.py:191`, `server/modules/load_vectorstore.py:60`, `server/modules/source_indexer.py:63`, `server/modules/file_lifecycle.py:1`, `server/tests/test_private_ingestion_disabled.py:1`, `server/tests/test_security_controls.py:1`
- **Assessment:** validate_public_ingest_path resolves symlinks and enforces an allowed root, fails closed, validates the original filename before digest-prefixing, and has regression tests. The assistant has no side-effectful tools, so an approval gate is not applicable; admin upload is role-gated.
- **To approach the literature implementation:**
  1. Use Path.is_relative_to on resolved paths everywhere (prefix string checks are the classic bypass); confirm no remaining startswith-style checks.

### Stage 10 — profile-scoped retrieval policy

#### Query routing and metadata filtering (pre-filter by program / term / data role)

- **Status:** implemented · **Score:** 85/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar p.124 (Agentic RAG: Query Routing between sources); 2026-05-10_cs455-proposal 3.5 (metadata used for retrieval filtering) — Route a query to the right source and use chunk metadata to restrict retrieval before ranking.
- **Literature reference:** Notes' query-routing pattern; filtered ANN pre- vs post-filtering (Gollapudi et al. 2023); self-query retrievers
- **Code:** `server/modules/retrieval_policy.py:76`, `server/modules/rag_router.py:72`, `server/main.py:3947`, `server/modules/lab_retriever.py:199`, `server/retrieval_lab/dense.py:214`, `server/retrieval_lab/sparse.py:95`, `server/modules/retrieval_modes.py:22`
- **Assessment:** One profile-derived Chroma 'where' filter is passed to every retrieval mode and applied as a true pre-filter (masking before top-k) in the lab index; schema/coverage mismatches raise instead of silently returning nothing. Routing is deterministic (intent -> data_role), which is right for this product but means a wrong intent yields a wrong corpus with no recovery.
- **To approach the literature implementation:**
  1. Log and evaluate routing accuracy end-to-end (intent error -> retrieval miss) as its own failure category in make_tables.py.
  1. When the intent classifier confidence is low, widen to the union of candidate data_roles (still within program/term scope) rather than committing to one.

### Stage 11 — hybrid retrieval and optional reranking

#### BM25 lexical retrieval (Okapi BM25)

- **Status:** implemented · **Score:** 66/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar p.55 (BM25 as refinement of TF-IDF; fails without shared words), p.62 (exact-match queries: BM25 + bi-encoder); 2026-05-10_cs455-proposal 3.5 config 2 — Keyword search scores exact term overlap; strong for codes and identifiers, misses paraphrases.
- **Literature reference:** Robertson & Walker 1994; Robertson & Zaragoza 2009 (The Probabilistic Relevance Framework: BM25 and Beyond)
- **Code:** `server/modules/bm25_retriever.py:35`, `server/modules/bm25_retriever.py:80`, `server/retrieval_lab/sparse.py:45`, `server/modules/retrieval_modes.py:114`, `requirements.txt:38`
- **Assessment:** Formula is correct Okapi BM25 with Lucene-style idf=log(1+(N-df+0.5)/(df+0.5)), k1=1.5, b=0.75. The production Chroma-path version rebuilds the index on every request from collection.get(limit=3000) (an arbitrary truncated subset, so IDF/avgdl vary per query and large scopes are silently cut), uses an ASCII-only tokenizer that splits Turkish letters, and has no stemming or stopwords. The lab BM25Index is a proper inverted index but serves only as the benchmark baseline. rank-bm25 is in requirements.txt but unused.
- **To approach the literature implementation:**
  1. Replace per-request rebuild in annotate_bm25 with a cached retrieval_lab.sparse.BM25Index per corpus fingerprint and apply the scope via `allowed` (removes the 3000-doc cap).
  1. Switch tokenizer to tokenize_v2; add Turkish stemming.
  1. Tune k1/b on retrieval_dev.jsonl (never swept).
  1. Remove the unused rank-bm25 dependency or use it.

#### Field-weighted BM25F over structured records

- **Status:** implemented · **Score:** 80/100 · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.55 (BM25); 2026-05-10_cs455-proposal 3.5 (chunks stored with metadata) - BM25F itself is not in the notes; it is the repo's extension of the taught BM25 — Notes teach plain BM25; the repo extends it to field-weighted BM25F because curriculum rows differ only in structured fields.
- **Literature reference:** Robertson, Zaragoza & Taylor 2004 (Simple BM25 extension to multiple weighted fields); Zaragoza et al. 2004
- **Code:** `server/retrieval_lab/sparse.py:143`, `server/retrieval_lab/sparse.py:121`, `server/retrieval_lab/sparse.py:131`, `server/retrieval_lab/sparse.py:206`, `server/modules/lab_retriever.py:77`, `docs/retrieval_benchmark_report.md:1`
- **Assessment:** Correct simple-BM25F: per-field length normalisation with per-field b, weighted pseudo-tf summed across fields, then a single saturation idf*tf/(k1+tf), document-level df. Field weights (course_code 3.0 ... body 1.0) and b values are hand-set and explicitly 'NOT swept'; no stemming; frozen regression Recall@10 91.18% for metadata-BM25F.
- **To approach the literature implementation:**
  1. Sweep field weights / per-field b / k1 on the dev split (coordinate ascent as in the BM25F paper) under a new preregistration, since lab_retriever constants are bound to reported numbers.
  1. Add stemming to tokenize_v2 (see tokenisation item).

#### Hybrid search with Reciprocal Rank Fusion

- **Status:** implemented · **Score:** 74/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar p.66 (Advanced RAG pattern table: Hybrid Search = BM25 + bi-encoder, RRF fusion), p.62 (BM25 + bi-encoder recommended); 2026-05-10_cs455-proposal 3.5 config 4, Risk 2 — Combine lexical and dense rankings; fuse by rank (RRF) because their scores are on incomparable scales.
- **Literature reference:** Cormack, Clarke & Buettcher 2009 (RRF); Bruch et al. 2023 (analysis of fusion functions)
- **Code:** `server/retrieval_lab/fusion.py:33`, `server/modules/lab_retriever.py:39`, `server/modules/lab_retriever.py:371`, `server/retrieval_lab/fusion.py:211`, `server/modules/catalog_retriever.py:110`, `server/modules/catalog_retriever.py:467`, `server/modules/hybrid_retriever.py:87`, `server/modules/config.py:125`
- **Assessment:** Default mode hybrid_meta is textbook RRF: score=sum 1/(60+rank) over BM25F and E5 lists at depth 200, equal weights, then a bounded soft metadata boost; held-out Recall@10 0.9419 vs 0.5992 BM25 with paired bootstrap CI. Deductions: (1) the fallback/legacy Chroma 'hybrid' path is not RRF at all - it adds peak-normalised BM25 x 12 to hand-set metadata bonuses and 0.25 per matched term, discarding dense rank entirely (catalog_retriever._lexical_rank); (2) modules/hybrid_retriever.py is dead and broken (calls bm25_retriever.search, which does not exist, and has no callers); (3) retrieval_modes.DEFAULT_MODE says hybrid_rerank while config says hybrid_meta; (4) RRF k and weights were not tuned.
- **To approach the literature implementation:**
  1. Replace catalog_retriever._lexical_rank additive scoring with fusion.reciprocal_rank_fusion over [structured-get, dense, BM25] lists so the fallback path is also rank-based.
  1. Delete or repair modules/hybrid_retriever.py (AttributeError on first call) - CLAUDE.md forbids parallel subsystems.
  1. Align retrieval_modes.DEFAULT_MODE with config.DEFAULT_RETRIEVAL_MODE.
  1. Dev-split sweep of RRF k (10-100) and BM25F:dense weights; compare against convex-combination fusion (minmax_fusion already exists).

#### Cross-encoder reranking

- **Status:** partial · **Score:** 55/100 · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.63 (Reranking - Cross Encoders; bi vs cross table), p.70 (practice: ms-marco-MiniLM-L-6-v2); hw2.ipynb/hw2_promptlog.md Task 3; 2026-05-10_cs455-proposal 3.5 — A cross-encoder reads query and document jointly and outputs one relevance score; slower but more precise, so apply it to a shortlist only.
- **Literature reference:** Nogueira & Cho 2019 (Passage Re-ranking with BERT); Chen et al. 2024 (BGE-M3 / bge-reranker-v2-m3); Hofstaetter et al. 2021 (distilled cross-encoders)
- **Code:** `server/modules/reranker.py:20`, `server/modules/reranker.py:30`, `server/modules/config.py:105`, `server/modules/retrieval_modes.py:189`, `server/retrieval_lab/rerank.py:164`, `server/modules/lab_retriever.py:49`, `server/modules/lab_retriever.py:379`, `docs/reranking_benchmark_report.md:1`
- **Assessment:** Two implementations exist but the default request path runs neither: ADVISU_RERANK defaults to 'off' (measured +0.044 Hit@1 for fuse_bge_first but ~1.5 s P95), and the ms-marco reranker only runs in non-default mode hybrid_rerank. The legacy reranker uses English-only ms-marco-MiniLM-L-6-v2 on raw chunk text - which the repo's own benchmark shows drops Hit@10 from 0.94 to 0.74 - and adds an unscaled metadata bonus (up to +20) directly to cross-encoder logits, so the neural score is effectively a tie-breaker. The lab reranker (bge-reranker-v2-m3, metadata-prefixed docs, structured query, RRF with first-stage, truncation accounting) is literature-grade but disabled.
- **To approach the literature implementation:**
  1. Retire modules/reranker.py (ms-marco + additive metadata score) in favour of retrieval_lab.rerank for every mode; the repo already measured it as harmful.
  1. Cut latency so reranking can be default: rerank depth 10 with a smaller multilingual reranker (bge-reranker-base / jina-reranker-v2-multilingual), ONNX/int8 quantisation, max_length 256, and warm model load at startup.
  1. Fine-tune the reranker on retrieval_train.jsonl with BCE and BM25F hard negatives (notes p.64) so it learns program/term disambiguation.
  1. Never add raw logits to heuristic bonuses; use RRF or a learned linear combination.

#### Two-stage retrieve-then-rerank pipeline (recall-oriented top-k, precision-oriented top-n)

- **Status:** partial · **Score:** 62/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar p.64 (Two Stage Pipeline: ANN top-100 -> cross-encoder -> top 5/10); hw2.ipynb/hw2_promptlog.md Task 3 (k=20 -> n=5), Ablation B (k sweep) — Stage 1 maximises recall with a cheap retriever; stage 2 reranks a shortlist for precision and keeps the top 5-10 for the generator.
- **Literature reference:** Nogueira & Cho 2019; Matveeva et al. 2006 (multi-stage ranking)
- **Code:** `server/modules/retrieval_modes.py:121`, `server/modules/lab_retriever.py:40`, `server/modules/lab_retriever.py:50`, `server/modules/config.py:110`, `server/modules/config.py:111`, `server/main.py:2556`, `server/evaluation/candidate_ceiling.py:73`
- **Assessment:** The architecture is there (candidate depth 200 -> fused -> optional rerank depth 10 -> top 6 to the LLM) and a candidate-ceiling analysis bounds what reranking can gain. In the shipped default the second stage is a metadata boost, not a learned reranker, and RERANK_TOP_K/RETRIEVAL_CANDIDATE_K=20 govern the Chroma path separately from the lab depths.
- **To approach the literature implementation:**
  1. Enable a learned second stage by default once latency is fixed (see reranking item).
  1. Unify candidate/final depth configuration between config.py and lab_retriever constants.
  1. Report final-context top-k ablation (3/5/6/10) on answer quality, not only retrieval metrics.

#### Multi-query retrieval

- **Status:** partial · **Score:** 35/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar p.65 (Advanced RAG 2: Multi-Query RAG), p.66 (pattern table) — One question may need facts from several documents; issue several sub-queries and merge the results.
- **Literature reference:** RAG-Fusion (Rackauckas 2024); LangChain MultiQueryRetriever; Gao et al. 2024 survey
- **Code:** `server/modules/catalog_retriever.py:88`, `server/main.py:1719`, `server/modules/retrieval_policy.py:87`
- **Assessment:** The same query string is run under several metadata filters (per course code / document type / data role) and merged with dedupe - multi-scope, not multi-query. No decomposition of a compound question ('compare CS 412 and CS 445 prerequisites') into separately-worded sub-queries, and merging is by heuristic score rather than RRF.
- **To approach the literature implementation:**
  1. Deterministic decomposition first: when extract_course_codes returns >1 code, run one lab_search per code and fuse with reciprocal_rank_fusion (no LLM call, fits deterministic-first).
  1. Optional LLM sub-query generation behind a flag, counted against the provider reservation.

#### Multi-hop retrieval

- **Status:** missing · **Score:** — · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar pp.65-66 (Advanced RAG 3: Multi-Hop RAG with hop diagram), p.124 (Agentic RAG multi-hop) — Some questions need sequential retrieval where the answer to hop 1 formulates the query for hop 2.
- **Literature reference:** Yang et al. 2018 (HotpotQA); Trivedi et al. 2023 (IRCoT); Xiong et al. 2021 (MDR)
- **Code:** `server/modules/course_planner.py:131`, `server/retrieval_lab/metrics.py:68`
- **Assessment:** No iterative retrieval. Prerequisite chains - the natural multi-hop case here - are resolved by the deterministic planner's prerequisite map rather than by retrieval, which is the right call; the benchmark does track multi-evidence queries (evidence_set_recall / all_gold). Worth adding only as a deterministic second hop (e.g. retrieve category pool -> then the pool's course rows), not an LLM loop.
- **To approach the literature implementation:**
  1. Add a deterministic hop in lab_search: when the top hit is a category_pool/rule row and the question asks for courses, fetch its pool_course rows by requirement_category within the same program/term scope.
  1. Report all_gold@10 on the 16 multi-evidence test queries before/after.

#### HyDE (hypothetical document embeddings)

- **Status:** missing · **Score:** — · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.66 (Advanced RAG pattern table: HyDE - generate hypothetical answer, embed it) — When query and document styles differ, have the LLM write a hypothetical answer and embed that instead of the query.
- **Literature reference:** Gao et al. 2023 (Precise Zero-Shot Dense Retrieval without Relevance Labels)
- **Assessment:** Not implemented. Low priority here: records are short structured rows and exact identifiers dominate relevance (BM25F alone reaches 0.918 Recall@10), and a hallucinated hypothetical answer would inject wrong course codes/terms into the dense query - the opposite of the product's 'no guess' contract. It also costs an extra provider call per request. Could be tried only for prose syllabus questions.
- **To approach the literature implementation:**
  1. If tried: restrict to the syllabus corpus, embed hypothetical text only for the dense arm and keep the original query for BM25F, fuse with RRF, evaluate on the frozen split.

#### Retrieval ablation modes (LLM-only, BM25, dense, hybrid, hybrid+rerank)

- **Status:** implemented · **Score:** 82/100 · **Effort to close gaps:** S
- **Notes:** 2026-05-10_cs455-proposal 3.5 (four configurations), 3.7; hw2.ipynb/hw2_promptlog.md Task 5 ablations A/B/C — Compare an LLM-only baseline against BM25 RAG, dense RAG and hybrid+rerank on the same benchmark.
- **Literature reference:** Thakur et al. 2021 (BEIR methodology); proposal's own experimental design
- **Code:** `server/modules/retrieval_modes.py:35`, `server/modules/retrieval_modes.py:121`, `server/modules/llm.py:49`, `server/evaluation/run_evaluation.py:314`, `server/evaluation/run_retrieval_lab.py:1`, `server/retrieval_lab/retrievers.py:285`, `server/tests/test_retrieval_lab.py:1`
- **Assessment:** All four proposal configurations plus hybrid_meta are selectable through one dispatcher that enforces the same metadata filter in every mode, so ablations change ranking not corpus access. Weakness: production 'bm25'/'dense'/'hybrid' modes run on Chroma with different models than the lab arms, so app-level and lab-level ablations are not the same systems.
- **To approach the literature implementation:**
  1. Route bm25/dense modes through retrieval_lab too (same index, same tokenizer/embedder) so the product ablation equals the benchmarked one.

### Stage 12 — retrieval instruction-boundary quarantine

#### Indirect prompt-injection defence (retrieved content is untrusted data)

- **Status:** implemented · **Score:** 88/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar p.120 (Indirect Prompt Injection risk; treat fetched content as untrusted data), p.129 (failure mode + fix) — Instructions hidden in retrieved documents must never be treated as system instructions; mark retrieved text as untrusted data.
- **Literature reference:** Greshake et al. 2023 (indirect prompt injection); Hines et al. 2024 (spotlighting); Yi et al. 2023 (BIPIA)
- **Code:** `server/modules/guardrails.py:325`, `server/modules/guardrails.py:336`, `server/modules/guardrails.py:347`, `server/main.py:1683`, `server/main.py:1698`, `server/main.py:1377`, `server/tests/test_guardrails_v2.py:1`
- **Assessment:** Every retrieved chunk is scanned (NFKC + decoded variants) and dropped if instruction-bearing, then HTML-escaped and wrapped in an <untrusted-evidence> element with a data-only notice; delimiter spoofing is rejected; conversation history and profile context get the same boundary. Matches the spotlighting/delimiting literature; remaining risk is signature evasion.
- **To approach the literature implementation:**
  1. Evaluate on BIPIA-style injected passages inserted into real corpus chunks (current tests are synthetic).
  1. Consider datamarking (interleaved marker token) in addition to delimiting for weaker providers.

### Stage 13 — bounded provider adapter / generation

#### Retrieval-Augmented Generation core (retrieve -> augment prompt -> grounded answer)

- **Status:** implemented · **Score:** 75/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar p.65 (RAG), p.69 (pipeline practice), p.71 (bug: stuffing all documents); 2026-04-16_cs455-llm-study-workbook-2.tex Unit 8 (retrieval quality is the answer ceiling); 2026-05-10_cs455-proposal whole; hw2.ipynb/hw2_promptlog.md Task 4 — Inject top-k retrieved chunks into the prompt so the LLM answers from evidence; never stuff the whole corpus; retrieval quality caps answer quality.
- **Literature reference:** Lewis et al. 2020 (RAG); Ram et al. 2023 (In-Context RALM); Liu et al. 2023 (Lost in the Middle)
- **Code:** `server/modules/llm.py:160`, `server/modules/llm.py:270`, `server/main.py:158`, `server/main.py:4056`, `server/main.py:1675`, `server/modules/query_handlers.py:18`, `server/main.py:3976`
- **Assessment:** Standard retrieve-then-read: top-6 scoped chunks, each with a [Source: file, page/slide/section] header, stuffed via RetrievalQA(chain_type='stuff') over a StaticRetriever, with deterministic engine output injected as authoritative context and an abstention when nothing is retrieved. No input-token budgeting of the stuffed context, no evidence ordering against lost-in-the-middle, and LangChain's legacy RetrievalQA (langchain_classic) is used.
- **To approach the literature implementation:**
  1. Add a tokenizer-based context budget with per-chunk truncation before get_llm_chain.
  1. Order evidence so the highest-ranked chunks sit at the start and end of the context block (notes p.76 lost-in-the-middle).
  1. Migrate RetrievalQA to an LCEL chain; the template text must stay byte-identical because the prompt is bound to the preregistration hash.

#### Prompt design: role, instruction, context provisioning, output structure, constraints, instruction ordering

- **Status:** implemented · **Score:** 62/100 · **Effort to close gaps:** L
- **Notes:** 2026-06-08_llm-notlar pp.68-75 (Prompt Engineering 1-7; anatomy: persona/instruction/context/format/audience/tone), p.76 (Order Matters, lost-in-the-middle), p.79 (build_prompt practice) — A good prompt separates role, task, context, constraints and output format; put critical instructions first or last; tell the model to say it does not know.
- **Literature reference:** Notes' prompt anatomy; OpenAI/Anthropic prompt-engineering guides; Liu et al. 2023 (Lost in the Middle)
- **Code:** `server/modules/llm.py:170`, `server/modules/llm.py:21`, `server/modules/llm.py:183`, `server/modules/llm.py:216`, `server/modules/llm.py:247`, `server/modules/llm.py:262`, `docs/openrouter_deepseek_preregistration.json:1`
- **Assessment:** All anatomy elements are present: advisor role, intent signal, numbered rule sections, fixed output templates, a 'do not invent / say what is missing' rule, and the language directive deliberately repeated at the top and bottom. But it is one ~100-line monolithic Turkish prompt mixing audit, recommendation and citation policy for every intent (most rules are irrelevant to a given request and compete for attention), instructions are Turkish while answers may be English, and it hard-codes facts such as 'X/125 SU' and example course codes. It is frozen by a preregistration hash, so it cannot be iterated cheaply.
- **To approach the literature implementation:**
  1. Split into intent-specific prompts (audit / recommendation / lookup) selected by the router - requires a new preregistration and dev/final protocol per CLAUDE.md section 3; do not edit in place.
  1. Remove hard-coded programme facts (125 SU, CS 308/412 examples) from the prompt; they belong in retrieved/deterministic context.
  1. Add an explicit abstention sentence format tied to claim_coverage hedge phrases so honest gaps are recognised deterministically.

#### Zero-shot / one-shot / few-shot prompting (example selection, label balance)

- **Status:** partial · **Score:** 42/100 · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.50 and p.75 (X-shot learning), p.76 (few-shot example selection: similarity vs diversity; label imbalance), p.79 — Demonstrations calibrate format and decision boundary; choose diverse, label-balanced examples.
- **Literature reference:** Brown et al. 2020 (GPT-3 few-shot); Liu et al. 2022 (kNN example selection); Zhao et al. 2021 (calibrate before use: majority-label bias)
- **Code:** `server/modules/llm.py:68`, `server/modules/llm.py:93`, `server/modules/llm.py:123`, `server/modules/config.py:133`, `server/evaluation/benchmark_prompt_strategies.py:85`, `data/benchmark/prompt_strategy_selection.json:1`
- **Assessment:** A 'few_shot' strategy exists, but its two 'examples' are prose descriptions of an input and of what the output should do - no actual input/output exemplars - and both cover only course recommendation regardless of intent. The default is structured_lookup (zero-shot with a procedure). Strategy selection rests on a 6-task benchmark where every strategy scored 6/6, i.e. it cannot discriminate; ablation_configs.yaml still marks few_shot as not implemented.
- **To approach the literature implementation:**
  1. Write real exemplars (question + context snippet + gold answer) per intent, 2-3 each, diverse and label-balanced, injected via the strategy directive slot (the directive is outside the frozen core but still changes the rendered prompt, so record it in the benchmark manifest).
  1. Enlarge benchmark_prompt_strategies to >=50 tasks with paired bootstrap; 6/6 ties select nothing.
  1. Update ablation_configs.yaml (stale 'not implemented' flags).

#### Chain-of-thought prompting (CoT, zero-shot CoT, few-shot CoT) and thinking traces

- **Status:** partial · **Score:** 50/100 · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.69 (7. Chain-of-thought style prompting), p.76-77 (zero-shot CoT figure), p.54 and p.87 (reasoning models, thinking traces) — Asking for step-by-step reasoning improves multi-step answers; reasoning models emit long private thinking traces.
- **Literature reference:** Wei et al. 2022 (CoT); Kojima et al. 2022 (zero-shot CoT); Nye et al. 2021 (scratchpads)
- **Code:** `server/modules/llm.py:108`, `server/modules/llm.py:117`, `server/modules/llm.py:123`, `server/modules/llm.py:183`, `server/modules/llm_providers.py:31`, `server/modules/llm_providers.py:545`, `server/modules/llm_providers.py:990`
- **Assessment:** cot / zero_shot_cot / few_shot_cot directives exist and reasoning output is stripped (<think> blocks, reasoning fields never stored). However the directives ask the model to reason 'privately' and show only the conclusion; with a non-reasoning chat model there is no private scratchpad, so no intermediate tokens are generated and the CoT benefit largely disappears. Real hidden reasoning exists only with OpenRouter reasoning enabled, which is experimental and off by default.
- **To approach the literature implementation:**
  1. Implement true scratchpad CoT: let the model write reasoning inside a delimited block and strip it in llm_providers before output validation/persistence (the stripping code path already exists), or enable provider-side reasoning for arithmetic-heavy intents only.
  1. Measure on the prompt-strategy benchmark with deterministic scoring; arithmetic itself should stay in the deterministic engines.

#### Self-consistency (sample N CoT answers, majority vote)

- **Status:** missing · **Score:** — · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.76 (Self-consistency) — Run the same CoT prompt N times and take the majority answer to cancel random reasoning slips.
- **Literature reference:** Wang et al. 2023 (Self-Consistency Improves CoT)
- **Code:** `server/modules/llm_providers.py:528`
- **Assessment:** Not implemented, and structurally excluded: temperature is fixed at 0 and per-call overrides are rejected, and N calls would multiply the daily provider reservation. Low value because numeric answers are computed deterministically. A cheaper equivalent already in spirit: compare the model's numbers against the deterministic audit.
- **To approach the literature implementation:**
  1. If wanted for evaluation only: add an offline pass^k / agreement measurement (see reliability item) rather than online voting.

#### Tree-of-Thought / Graph-of-Thoughts

- **Status:** partial · **Score:** 20/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar pp.76-77 (ToT: decompose, generate, evaluate, search; hidden assumption of self-evaluation) — ToT explores a tree of candidate thoughts with self-evaluation and search; fragile with small models.
- **Literature reference:** Yao et al. 2023 (Tree of Thoughts); Besta et al. 2024 (Graph of Thoughts)
- **Code:** `server/modules/llm.py:137`, `server/modules/llm.py:148`
- **Assessment:** tree_of_thought and graph_of_thoughts are single-call prompt directives asking the model to 'privately draft 2-3 candidates and keep the best'. There is no generate/evaluate/search loop, no state, no separate evaluator call - it is ToT in name only, and neither is the default nor benchmarked beyond the 6-task tie.
- **To approach the literature implementation:**
  1. Either rename these strategies honestly ('single-call multi-draft') or remove them; a real ToT needs multiple provider calls and is not justified for lookup-style advising.

#### Chain prompting / task decomposition across calls

- **Status:** missing · **Score:** —
- **Notes:** 2026-06-08_llm-notlar p.76 (Chain Prompting Decomposition figure: name -> slogan -> pitch) — Break a task into sequential prompts where each output feeds the next.
- **Literature reference:** Wu et al. 2022 (AI Chains)
- **Code:** `server/main.py:4056`
- **Assessment:** Generation is a single provider call. Decomposition happens in code instead (intent -> deterministic engine -> retrieval -> one generation), which is preferable here. Not worth adding as LLM chaining.

#### Structured output: JSON mode / constrained decoding / grammars

- **Status:** missing · **Score:** — · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.77 (JSON mode and Constrained Sampling / Grammars), p.69 (4. Output structuring) — Constrain decoding to a JSON schema so programmatic consumers never receive malformed output.
- **Literature reference:** Willard & Louf 2023 (Outlines); OpenAI structured outputs; Geng et al. 2023 (grammar-constrained decoding)
- **Code:** `server/modules/llm_providers.py:536`, `server/modules/response_formatter.py:95`, `server/main.py:4160`
- **Assessment:** The provider payload carries no response_format/tools/grammar. Structured UI content is built deterministically (audit_structured_content) and the model returns free Markdown that is post-processed with regex (sanitize_student_answer, ensure_summary_section). Worth adding for the citation/summary contract: a JSON schema {answer, cited_chunk_ids[]} would make citation authorisation exact instead of label-matching.
- **To approach the literature implementation:**
  1. Add optional response_format json_schema in llm_providers payload for providers that support it, with strict validation in guardrails.validate_output; changes the output contract so it needs the new prereg/eval protocol.
  1. Fallback: keep Markdown but require [chunk_id] inline markers and validate them against source_chunk_ids.

#### Decoding parameters (temperature, top-k, top-p, greedy/beam, max tokens)

- **Status:** implemented · **Score:** 80/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar pp.46-47 (GPT parameters), p.56 (decoding practice), p.76 (sampling parameters); 2026-04-16_cs455-llm-study-workbook-2.tex Unit 6 — Temperature near 0 gives conservative, reproducible, factual output; top-p/top-k control the candidate set; max_new_tokens bounds output.
- **Literature reference:** Holtzman et al. 2020 (nucleus sampling); notes' deterministic-vs-creative table
- **Code:** `server/modules/llm_providers.py:123`, `server/modules/llm_providers.py:521`, `server/modules/llm_providers.py:540`, `server/modules/config.py:48`, `server/modules/config.py:49`, `server/tests/test_llm_providers.py:1`
- **Assessment:** Temperature defaults to 0 and max_tokens to 1024, both resolved once from config and per-call overrides are rejected, which is exactly the notes' recipe for factual tasks. top_p and seed are never sent, so provider defaults apply and runs are not bit-reproducible across providers; no stop sequences.
- **To approach the literature implementation:**
  1. Send top_p=1 and a fixed seed explicitly where the provider supports it and record them in telemetry/manifests for reproducible evaluation.

#### Streaming responses

- **Status:** partial · **Score:** 40/100 · **Effort to close gaps:** M
- **Notes:** 2026-04-16_cs455-llm-study-workbook-2.tex Unit 8 (streaming listed among production chatbot concerns) — Stream tokens to the user so latency is perceived as lower.
- **Literature reference:** SSE/NDJSON token streaming; guardrails-with-streaming buffering patterns (e.g. NeMo Guardrails chunked validation)
- **Code:** `server/main.py:4294`, `server/main.py:4313`, `server/main.py:4286`, `server/modules/llm_providers.py:539`
- **Assessment:** /ask/stream awaits the complete /ask payload (retrieval, generation, validation) and then replays the finished text in timed chunks. Time-to-first-token is therefore the full request latency; it is a UI effect, not token streaming. This is a deliberate consequence of validating output before release, and the adapter does support provider streaming internally.
- **To approach the literature implementation:**
  1. Emit early status events (retrieval done, sources) before generation completes.
  1. Sentence-buffered streaming: validate each completed sentence with guardrails.output_is_safe before releasing it; citation/claim checks run at the end and can retract - only if product accepts retraction, since CLAUDE.md requires output validation before persistence.

#### Model selection / cascading and provider fallback

- **Status:** partial · **Score:** 65/100 · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.123 (Model cascading: strong planner, cheap executor), p.55 (benchmarks vs arena), 2026-04-16_cs455-llm-study-workbook-2.tex Unit 5 (model choice trade-offs) — Choose models by trade-off (quality, latency, cost); cascade strong and cheap models by sub-task.
- **Literature reference:** Chen et al. 2023 (FrugalGPT); notes' model cascading
- **Code:** `server/modules/llm_providers.py:1`, `server/modules/config.py:16`, `server/modules/config.py:39`, `server/evaluation/provider_benchmark.py:472`, `server/evaluation/provider_stats.py:144`, `docs/openrouter_deepseek_preregistration.md:1`
- **Assessment:** Provider-neutral adapter (Groq llama-3.3-70b default, Mistral, OpenRouter) with exact-model verification, opt-in single-hop fallback, circuit breaker, and a preregistered paired provider comparison (bootstrap, McNemar, Holm). There is no difficulty-based cascade - every non-deterministic request uses the same model - although the deterministic-first design already removes the cheap cases.
- **To approach the literature implementation:**
  1. Optional: route short lookup intents to a smaller model and reserve the large model for recommendation/explanation; must be preregistered like the OpenRouter experiment.

### Stage 14 — output, citation, secret, language validation

#### Source citation and citation correctness

- **Status:** implemented · **Score:** 62/100 · **Effort to close gaps:** M
- **Notes:** 2026-05-10_cs455-proposal 3.3, 3.7 (citation correctness); hw2.ipynb/hw2_promptlog.md Task 4 (cite titles in brackets, ensure_title_citation); 2026-06-08_llm-notlar p.69 (grounded answer with sources) — Answers should name the source chunks they rely on, and cited sources must actually support the answer.
- **Literature reference:** Gao et al. 2023 (ALCE: citation precision/recall); Rashkin et al. 2023 (AIS attribution)
- **Code:** `server/modules/guardrails.py:362`, `server/modules/guardrails.py:373`, `server/modules/guardrails.py:402`, `server/main.py:4101`, `server/modules/query_handlers.py:26`, `server/modules/llm.py:254`
- **Assessment:** Sources and chunk ids are returned as metadata from the retrieved set, and any source label the model writes is checked against the authorised list. But the prompt tells the model not to write sources in the answer, so 'citations' are simply 'everything retrieved' - there is no per-claim attribution and citation correctness (does the cited chunk support the sentence) is never measured; sources are shown to admins only.
- **To approach the literature implementation:**
  1. Per-sentence attribution: require [n] markers mapped to chunk ids and compute ALCE citation precision/recall offline.
  1. Return only chunks that pass claim-overlap with at least one answer sentence instead of the whole retrieved set.

#### Output cleaning and leakage checks

- **Status:** implemented · **Score:** 80/100 · **Effort to close gaps:** S
- **Notes:** 2026-04-16_cs455-llm-study-workbook-2.tex Unit 8 (output cleaning); 2026-06-08_llm-notlar p.87 (reasoning traces) — Clean model output (special tokens, reasoning traces, artefacts) before showing or storing it.
- **Literature reference:** OWASP LLM02/LLM06 (insecure output handling, sensitive information disclosure)
- **Code:** `server/modules/response_formatter.py:95`, `server/modules/llm_providers.py:33`, `server/modules/llm_providers.py:877`, `server/modules/guardrails.py:402`, `server/modules/guardrails.py:439`, `server/main.py:1628`
- **Assessment:** Reasoning blocks and provider reasoning fields are stripped and never persisted, secret/prompt-leak patterns and unauthorised citations are validated before persistence, process-talk is removed and output language is checked. Regex-based; no PII detector on output.
- **To approach the literature implementation:**
  1. Add PII pattern checks (student ids, e-mails not present in evidence) to validate_output.

### Stage 15 — confidence admission / safe abstention

#### Hallucination control and graceful refusal (answer only from context; refuse when unsupported)

- **Status:** implemented · **Score:** 60/100 · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.54 (hallucination mitigation), p.65, p.126 (Agentic RAG advantage: graceful refusal; score-threshold logic p.125-126); hw2.ipynb/hw2_promptlog.md Task 4 guards (REFUSAL threshold, unanswerable set); 2026-05-10_cs455-proposal 3.5, 3.7 (hallucination rate, unanswerable questions) — Ground answers in retrieved evidence and refuse when retrieval is weak or evidence is missing instead of hallucinating.
- **Literature reference:** RAGAS faithfulness (Es et al. 2023); SelfCheckGPT (Manakul et al. 2023); FActScore (Min et al. 2023); NLI-based grounding (Honovich et al. 2022 TRUE); Self-RAG / CRAG (Asai 2023; Yan 2024)
- **Code:** `server/modules/confidence.py:94`, `server/modules/confidence.py:179`, `server/modules/claim_coverage.py:83`, `server/modules/claim_coverage.py:72`, `server/main.py:3976`, `server/main.py:4121`, `server/evaluation/confidence_calibration.py:27`, `server/tests/test_confidence_policies.py:1`, `server/tests/test_claim_coverage.py:1`
- **Assessment:** Strong policy layer: abstain on no evidence, missing profile/curriculum, guardrail failure, provider failure, unsupported claims; self-reported certainty is never used. The actual hallucination detector is weak: claim_coverage is bag-of-words overlap >=0.3 per sentence against the union of all evidence, uncalibrated, so a wrong number or a claim assembled from words scattered across unrelated chunks passes; Turkish answers over English evidence can fail or be skipped unpredictably. The numeric confidence score and the retrieval score are computed but no threshold is applied (no calibration set), and hallucination rate on unanswerable questions is not reported.
- **To approach the literature implementation:**
  1. Replace or augment lexical overlap with multilingual NLI entailment per claim sentence against its best-matching chunk (e.g. mDeBERTa-v3 XNLI, local, no provider call) inside claim_coverage_supported; keep the lexical check as a fast pre-filter.
  1. Add exact numeric/identifier grounding: every number and course code in the answer must appear in evidence or deterministic output.
  1. Build a labelled answerable/unanswerable dev set and calibrate a retrieval-score abstention threshold with coverage_risk_curve (tooling exists, no data); pass it as assess(threshold=...).
  1. CRAG-style retrieval evaluator: when top fused score is low, widen/re-query once before abstaining (deterministic, within scope filter).

#### Agentic RAG self-correction (re-retrieve when the answer or evidence is insufficient)

- **Status:** missing · **Score:** — · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar p.124 (Agentic RAG: self-correction), pp.125-126 (dynamic threshold loop: low score -> broaden search) — Let the system notice insufficient evidence and retrieve again with a broadened query instead of answering or failing immediately.
- **Literature reference:** Yan et al. 2024 (CRAG); Asai et al. 2023 (Self-RAG); Jiang et al. 2023 (FLARE)
- **Code:** `server/main.py:3961`, `server/main.py:3976`, `server/modules/retrieval_modes.py:155`
- **Assessment:** Retrieval runs exactly once; an empty or failed result leads straight to abstention (the only 'retry' is the infrastructure fallback from the lab index to Chroma). Worth adding in a bounded, deterministic form: one retry with relaxed query expansion or widened data_role inside the same program/term scope before abstaining. Plugs in between retrieval_modes.retrieve and the insufficient_evidence return.
- **To approach the literature implementation:**
  1. Single bounded retry (max 1) keyed on low top RRF score or empty result; never widen beyond the policy filter (CLAUDE.md single-filter rule); log retry rate.

### Stage 16 — usage reconciliation

#### Cost, latency and token telemetry

- **Status:** implemented · **Score:** 78/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar p.128 (agent evaluation level 4: Cost and Latency); 2026-05-10_cs455-proposal 3.7 (latency, prompt tokens, API cost per query); hw2.ipynb/hw2_promptlog.md Ablations (latency, memory) — Measure tokens, latency and cost per task alongside quality.
- **Literature reference:** Proposal category D; standard latency percentile reporting
- **Code:** `server/modules/llm_providers.py:232`, `server/modules/llm_providers.py:841`, `server/modules/query_handlers.py:48`, `server/modules/retrieval_modes.py:181`, `server/evaluation/provider_stats.py:311`, `server/evaluation/provider_stats.py:343`, `server/retrieval_lab/metrics.py:150`, `server/evaluation/run_evaluation.py:143`
- **Assessment:** Actual provider usage (prompt/completion/reasoning tokens) is captured as sanitised telemetry and reconciled against the reservation; retrieval and rerank milliseconds are recorded per request; benchmarks report mean/P50/P95 latency. run_evaluation estimates tokens/cost heuristically rather than from telemetry, and there is no quality-vs-cost Pareto table across configurations as the proposal promised.
- **To approach the literature implementation:**
  1. Use provider telemetry instead of estimate_tokens in run_evaluation.
  1. Produce the quality/latency/cost trade-off table per retrieval mode and top-k in make_tables.py.

### Stage 17 — offline: evaluation

#### Retrieval metrics: Hit@k, Recall@k, Precision@k, MRR, MAP, nDCG

- **Status:** implemented · **Score:** 84/100 · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar pp.66-68 (Precision@k, AP/MAP, DCG/nDCG, RR/MRR formulas; metric comparison table); 2026-04-16_cs455-llm-study-workbook-2.tex Unit 8 (AP exercise); 2026-05-10_cs455-proposal 3.7; hw2.ipynb/hw2_promptlog.md Task 5 — Rank-aware metrics: MRR for first relevant hit, MAP across all relevant, nDCG for graded relevance; Hit@k/Recall@k for RAG context coverage.
- **Literature reference:** Manning, Raghavan & Schuetze 2008 (IR evaluation); Jaervelin & Kekaelaeinen 2002 (nDCG); Thakur et al. 2021 (BEIR); Sakai 2006 (bootstrap for IR)
- **Code:** `server/retrieval_lab/metrics.py:39`, `server/retrieval_lab/metrics.py:44`, `server/retrieval_lab/metrics.py:82`, `server/retrieval_lab/metrics.py:89`, `server/retrieval_lab/metrics.py:178`, `server/evaluation/metrics.py:22`, `server/evaluation/metrics.py:40`, `server/evaluation/run_reranking_lab.py:60`, `data/benchmark/retrieval_test.jsonl:1`, `data/benchmark/retrieval_splits_meta.json:1`
- **Assessment:** Correct Hit@k, true Recall@k, MRR@10, binary nDCG@10 (ideal over min(|gold|,k)), MAP@10 in the reranking lab, evidence-set recall / all-gold for multi-evidence queries, train/dev/test splits (505 test rows), paired bootstrap CIs and permutation p-values, and preregistered winner selection. Gaps: relevance is binary so nDCG degenerates (no graded labels), Precision@k is absent, the headline 'Recall@K' column is really Hit@K (documented), and queries are template-generated from the corpus so they under-represent real student phrasing.
- **To approach the literature implementation:**
  1. Collect 100-150 real/manual student questions (TR+EN) with gold chunks as the proposal specified and report them separately from template queries.
  1. Add graded relevance (2 = exact row, 1 = same fact different granularity) so nDCG is informative.
  1. Rename the legacy recall@k column to hit@k in new runs; add Precision@k and MAP to retrieval_lab.metrics.aggregate.

#### RAG generation evaluation (RAGAS: faithfulness, answer relevance, context precision, context recall)

- **Status:** missing · **Score:** 12/100 · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.68 (RAG Evaluations), p.117 (TA tip: Ragas four metrics), p.118 (ragas_like code); 2026-05-10_cs455-proposal 3.7; hw2.ipynb/hw2_promptlog.md Section 5.3 (official RAGAS with local vLLM judge) — Evaluate the generator, not only the retriever: is the answer grounded in context, does it answer the question, are retrieved chunks useful and sufficient.
- **Literature reference:** Es et al. 2023 (RAGAS); Saad-Falcon et al. 2023 (ARES); Min et al. 2023 (FActScore)
- **Code:** `server/evaluation/run_evaluation.py:251`, `server/evaluation/generate_report_tables.py:106`, `server/evaluation/make_tables.py:161`, `server/evaluation/make_tables.py:246`
- **Assessment:** The result schema has faithfulness / answer_relevancy / hallucination_flag columns but they are always written as None and reported as 'EMPTY by design - fill by manual labelling'. No RAGAS, no judge, no automated answer-correctness beyond small exact-match benchmarks. This is the largest gap against both the notes and the project's own proposal, and HW2 already contains a working RAGAS + local-judge setup that could be ported.
- **To approach the literature implementation:**
  1. Add server/evaluation/ragas_eval.py computing Faithfulness, ResponseRelevancy, LLMContextPrecision and ContextRecall over run_evaluation outputs with a judge model that differs from the generator (self-preference bias, notes p.115); port the HW2 vLLM/OpenAI-compatible judge wiring.
  1. Artifacts must follow CLAUDE.md evidence policy: store scores and digests only, never raw prompts/answers.
  1. Manually label a 50-row subset to validate the judge (agreement/kappa) before trusting aggregate numbers.
  1. Report hallucination rate on the unanswerable subset of questions.jsonl per retrieval mode.

#### LLM-as-a-judge and its biases (position, length, self-preference, style)

- **Status:** missing · **Score:** — · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar pp.115-116 (LLM-as-a-Judge, four biases and mitigations) — Use a strong model to grade outputs, but swap positions, control for length and avoid judging a model with itself.
- **Literature reference:** Zheng et al. 2023 (Judging LLM-as-a-Judge); Liu et al. 2023 (G-Eval)
- **Code:** `server/evaluation/benchmark_course_advising_prompts.py:20`, `server/evaluation/make_tables.py:15`
- **Assessment:** Deliberately avoided: evaluation is rule-based/exact-match ('no model judges this'). That is defensible for retrieval and arithmetic, but leaves open-ended answer quality unmeasured. Add only together with RAGAS, with position-swapped pairwise comparison and a different-family judge.
- **To approach the literature implementation:**
  1. Pairwise judge with order swap and tie handling for provider/prompt comparisons; validate against the manual subset.

#### Classic text metrics (perplexity, BLEU, ROUGE, BERTScore) and pass@k

- **Status:** n/a · **Score:** —
- **Notes:** 2026-06-08_llm-notlar pp.114-115 (classic metrics and their flaws; pass@k) — Cheap sanity-check metrics: n-gram overlap misses meaning, BERTScore uses embeddings, pass@k for code.
- **Literature reference:** Papineni et al. 2002; Lin 2004; Zhang et al. 2020 (BERTScore)
- **Assessment:** Not applicable as primary metrics for a grounded advising assistant; the notes themselves frame them as sanity checks. BERTScore/ROUGE against reference answers would only be a weak secondary signal once reference answers exist.

#### Reliability evaluation (pass^k) and trajectory evaluation

- **Status:** partial · **Score:** 40/100 · **Effort to close gaps:** S
- **Notes:** 2026-06-08_llm-notlar p.118 (pass@k vs pass^k), p.128 (five levels: outcome, trajectory, reliability, cost, safety), p.130 — Production readiness needs every one of k repeated runs to succeed (pass^k) and the path taken (tool/route choices) to be right, not just the outcome.
- **Literature reference:** Yao et al. 2024 (tau-bench, pass^k); notes Module 3
- **Code:** `server/evaluation/endpoint_security_benchmark.py:1`, `data/benchmark/endpoint_security_v1_manifest.json:1`, `server/tests/test_intent_routing.py:1`, `server/tests/test_safety_intent_matrix.py:1`
- **Assessment:** Outcome-level and safety-level checks exist with frozen manifests, and routing decisions are unit-tested (a form of trajectory check). There is no repeated-run consistency measurement of generated answers and no aggregate 'route F1' over a labelled set; determinism is assumed from temperature 0, which providers do not guarantee.
- **To approach the literature implementation:**
  1. Add a k=5 repeat harness over questions.jsonl reporting pass^k on exact-match facts and refusal consistency.
  1. Report intent/route accuracy and retrieval-mode trajectory as a table (expected vs actual route).

#### Ablation studies (chunk size/overlap, top-k, embedding size, reranking, prompt strictness)

- **Status:** partial · **Score:** 58/100 · **Effort to close gaps:** M
- **Notes:** 2026-05-10_cs455-proposal 3.7 (ablations: 300 vs 600 tokens, top-3/5/10, reranking on/off); hw2.ipynb/hw2_promptlog.md Task 5 (Ablation A bi-encoder size, B top-k, C permissive vs strict prompt) — Vary one design choice at a time and report its effect on quality and cost.
- **Literature reference:** Proposal 3.7; BEIR-style component ablation
- **Code:** `server/evaluation/ablation_runner.py:125`, `server/evaluation/ablation_configs.yaml:9`, `server/evaluation/ablation_configs.yaml:60`, `server/evaluation/run_retrieval_lab.py:1`, `server/evaluation/run_reranking_lab.py:1`, `server/evaluation/posthoc_fusion.py:41`, `server/retrieval_lab/dense.py:65`
- **Assessment:** Retriever-family, fusion, metadata-boost and reranker ablations are thorough and statistically tested. The proposal's chunk-size/overlap ablation is listed but not automated or run, the ablation runner caps at 5 questions per combination, embedding-size arms (e5_base, bge_m3) exist as configs without reported results in the default path, and there is no permissive-vs-strict prompt ablation on hallucination as in HW2.
- **To approach the literature implementation:**
  1. Automate re-chunk + re-index per (chunk_size, overlap) into separate Chroma collections and run the grid.
  1. Raise max_questions_per_combo to the full benchmark.
  1. Add strict-vs-permissive grounding prompt ablation measured by hallucination rate on unanswerable questions.

#### Structured failure analysis (failure diary: retrieval miss, noise, hallucination, citation error)

- **Status:** partial · **Score:** 60/100 · **Effort to close gaps:** S
- **Notes:** 2026-05-10_cs455-proposal 3.7 (failure taxonomy); hw2.ipynb/hw2_promptlog.md Section 6 (failure diary with before/after fixes); 2026-06-08_llm-notlar p.114 (failure analysis perspective) — Classify failures by cause and document before/after fixes; aggregate metrics do not explain why a system fails.
- **Literature reference:** Proposal failure taxonomy; Barnett et al. 2024 (Seven Failure Points of RAG)
- **Code:** `server/evaluation/make_tables.py:15`, `server/evaluation/make_tables.py:94`, `server/evaluation/analyze_retrieval_lab.py:1`, `server/evaluation/candidate_ceiling.py:73`, `docs/retrieval_benchmark_report.md:1`, `docs/experiment_log.md:1`
- **Assessment:** Rule-based error typing (retrieval miss vs generation hallucination when the gold chunk was in context), per-subgroup retrieval analysis and a candidate-ceiling study exist, and code comments record concrete dev-split error analyses. Generation-side categories (citation error, insufficient-context, multi-hop failure) are not populated because answer labels are empty.
- **To approach the literature implementation:**
  1. Populate the manual answer labels for a 50-100 row subset and produce the failure-type distribution per mode.

#### Benchmark hygiene: held-out splits, contamination, Goodhart's law, preregistration

- **Status:** implemented · **Score:** 80/100 · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.116 (Goodhart's law, contamination, vibes-based eval), p.118 (held-out benchmark step) — A benchmark that becomes the target stops measuring ability; keep held-out data and avoid tuning on the test set.
- **Literature reference:** Notes' evaluation cautions; Nosek et al. 2018 (preregistration); Dodge et al. 2019 (reporting)
- **Code:** `data/benchmark/retrieval_splits_meta.json:1`, `docs/retrieval_winner_selection_preregistration.md:1`, `docs/reranking_winner_selection_preregistration.md:1`, `docs/openrouter_deepseek_preregistration.json:1`, `server/evaluation/provider_benchmark.py:472`, `server/retrieval_lab/sparse.py:116`
- **Assessment:** Train/dev/test splits, written preregistrations of selection criteria before test evaluation, frozen prompt hash, append-only manifests binding commit/dataset/config, and explicit notes where a parameter was hand-set rather than tuned on test. Residual Goodhart risk: questions are generated from the project's own templates and the metadata-boost phrase lists were derived from dev-split error analysis of those same templates.
- **To approach the literature implementation:**
  1. Add an independently authored test set (other students / real logs with consent) never used for rule design.

### Stage 99 — n/a: model internals / training (outside application scope)

#### Transformer architecture internals (self-attention Q/K/V, multi-head, positional encoding, residual/LayerNorm, FFN, BERT MLM/NSP, pooler)

- **Status:** n/a · **Score:** —
- **Notes:** 2026-06-08_llm-notlar pp.11-41 (Unit 2 BERT); 2026-04-16_cs455-llm-study-workbook-2.tex Units 3-5 — How encoders compute contextual representations: embeddings sum, scaled dot-product attention, multi-head, FFN, pre-training tasks.
- **Literature reference:** Vaswani et al. 2017; Devlin et al. 2019
- **Assessment:** The application consumes pretrained encoders through sentence-transformers and hosted LLM APIs; it implements none of these internals and should not.

#### GPT / decoder-only internals (causal masking, byte-level BPE, WTE/WPE, generation loop)

- **Status:** n/a · **Score:** —
- **Notes:** 2026-06-08_llm-notlar pp.42-52 (Unit 3 GPT); 2026-04-16_cs455-llm-study-workbook-2.tex Unit 6 — Autoregressive next-token prediction with masked self-attention and token+position embeddings.
- **Literature reference:** Radford et al. 2019 (GPT-2); Brown et al. 2020
- **Assessment:** Generation is delegated to hosted chat-completion APIs via llm_providers; no local decoder is run.

#### Modern LLM architecture (KV cache, MQA/GQA/MLA, RMSNorm, SwiGLU, RoPE, MoE, SSM/Mamba, reasoning models)

- **Status:** n/a · **Score:** —
- **Notes:** 2026-06-08_llm-notlar pp.83-93 (Modern LLM Architecture) — Efficiency-driven architectural changes in current open models.
- **Literature reference:** Su et al. 2021 (RoPE); Ainslie et al. 2023 (GQA); Shazeer 2020 (SwiGLU)
- **Assessment:** Model-internal; the app only selects a hosted model id.

#### Inference optimisation and quantisation (prefill/decode, roofline, PagedAttention/vLLM, FlashAttention, GPTQ/AWQ/NF4, TurboQuant)

- **Status:** n/a · **Score:** —
- **Notes:** 2026-06-08_llm-notlar pp.94-104 (LLM Optimization and TurboQuant); hw2.ipynb/hw2_promptlog.md Task 4 (4-bit NF4 generator), RAGAS judge on vLLM — Serving-side techniques to raise throughput and cut memory for self-hosted models.
- **Literature reference:** Kwon et al. 2023 (vLLM); Dao et al. 2022 (FlashAttention); Lin et al. 2023 (AWQ); Dettmers et al. 2023 (QLoRA/NF4)
- **Code:** `server/modules/llm_providers.py:1`, `server/retrieval_lab/rerank.py:300`
- **Assessment:** No LLM is self-hosted (AWS deployment deferred per CLAUDE.md section 10). The only locally-run models are small encoders/rerankers; quantising the reranker (ONNX int8) is the one relevant application and is listed under the reranking gaps.

#### LLM fine-tuning and alignment (SFT, label masking, chat templates, LoRA/QLoRA/PEFT, RLHF, DPO, GRPO)

- **Status:** n/a · **Score:** —
- **Notes:** 2026-06-08_llm-notlar pp.105-111 (Fine Tuning LLMs) — Adapt or align a generative model with supervised data, low-rank adapters or preference optimisation.
- **Literature reference:** Hu et al. 2021 (LoRA); Dettmers et al. 2023 (QLoRA); Rafailov et al. 2023 (DPO); Zhou et al. 2023 (LIMA)
- **Assessment:** The generator is an API model that is not fine-tuned; the project proposal explicitly excludes heavy fine-tuning. The relevant fine-tuning targets here are the bi-encoder, reranker and intent encoder, listed as separate items.

#### PyTorch / Hugging Face training mechanics (train/eval/no_grad, CrossEntropyLoss on logits, dynamic padding, data collators)

- **Status:** n/a · **Score:** —
- **Notes:** 2026-04-16_cs455-llm-study-workbook-2.tex Unit 7 — Correct training-loop and batching patterns for transformer models.
- **Literature reference:** PyTorch / Transformers documentation
- **Code:** `server/evaluation/benchmark_intent_models.py:167`
- **Assessment:** No neural training loop exists in the repository (intent model is sklearn LR over frozen embeddings). Becomes relevant only if the bi-encoder/reranker/intent fine-tuning items are implemented.

#### Training cross-encoders (binary cross-entropy on (query, document, label))

- **Status:** missing · **Score:** — · **Effort to close gaps:** M
- **Notes:** 2026-06-08_llm-notlar p.64 (Binary Cross-Entropy Loss step by step) — Cross-encoders are trained with BCE on labelled query-document pairs.
- **Literature reference:** Nogueira & Cho 2019; Gao et al. 2021 (Rethink training of BERT rerankers, hard negatives + LCE)
- **Code:** `data/benchmark/retrieval_train.jsonl:1`, `server/retrieval_lab/rerank.py:164`
- **Assessment:** Rerankers are used off-the-shelf. Worth adding after the bi-encoder fine-tune: the benchmark showed generic cross-encoders are blind to program/term fields, which is exactly what in-domain BCE training with hard negatives teaches. Plug-in: a new CrossEncoderReranker model_name evaluated via run_reranking_lab.
- **To approach the literature implementation:**
  1. Fine-tune bge-reranker-base on retrieval_train.jsonl positives vs BM25F/E5 hard negatives from the same program with different term/category.
