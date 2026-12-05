import type { Locale } from "@/localization/resources";

/**
 * Narrative for the /dev pipeline page. This is long-form developer documentation, not UI
 * chrome, so it lives next to the audit data instead of in the UI translation catalogue.
 * Stage numbers match `stage` in pipelineAudit.json and the order in CLAUDE.md §2.
 */

export type Phase = "offline" | "online" | "eval";
type Text = Record<Locale, string>;

export interface StageInfo {
  id: number;
  phase: Phase;
  title: Text;
  /** One plain sentence: what happens to the student's question here. */
  plain: Text;
  files: string[];
}

export const PHASES: Record<Phase, { title: Text; body: Text }> = {
  offline: {
    title: { tr: "Hazırlık (çevrimdışı)", en: "Preparation (offline)" },
    body: {
      tr: "Öğrenci soru sormadan önce bir kez yapılır: resmî belgeler temizlenir, parçalanır, vektöre çevrilir ve indekslenir.",
      en: "Done once, before any student asks: official documents are cleaned, chunked, embedded and indexed.",
    },
  },
  online: {
    title: { tr: "Bir sorunun yolculuğu (canlı istek)", en: "The life of a question (live request)" },
    body: {
      tr: "Her /ask isteği bu adımlardan sırayla geçer. Sıra önemlidir: güvenlik önce, deterministik hesap modelden önce, doğrulama kayıttan önce.",
      en: "Every /ask request passes through these steps in order. The order is load-bearing: safety first, deterministic maths before the model, validation before persistence.",
    },
  },
  eval: {
    title: { tr: "Ölçüm (çevrimdışı)", en: "Measurement (offline)" },
    body: {
      tr: "Sistemin gerçekten iyi olup olmadığını dondurulmuş veri kümeleriyle ölçen kısım.",
      en: "Where frozen datasets tell us whether the system is actually good.",
    },
  },
};

export const STAGES: StageInfo[] = [
  {
    id: 0, phase: "offline",
    title: { tr: "Veri toplama ve temizlik", en: "Ingestion and cleaning" },
    plain: {
      tr: "Müfredat PDF'leri, katalog ve program verileri yüklenir; özel sohbetler ve kişisel veriler içeri alınmaz.",
      en: "Curriculum PDFs, the catalogue and programme data are loaded; private chats and personal data are kept out.",
    },
    files: ["server/modules/document_loaders.py", "server/modules/document_cleaner.py", "server/modules/load_vectorstore.py"],
  },
  {
    id: 1, phase: "offline",
    title: { tr: "Parçalama (chunking)", en: "Chunking" },
    plain: {
      tr: "Uzun belgeler, aramada bulunabilecek küçük parçalara bölünür.",
      en: "Long documents are split into small pieces that search can find.",
    },
    files: ["server/modules/load_vectorstore.py", "server/modules/config.py"],
  },
  {
    id: 2, phase: "offline",
    title: { tr: "Gömme ve indeksleme", en: "Embedding and indexing" },
    plain: {
      tr: "Her parça anlamını taşıyan bir vektöre çevrilir ve Chroma'ya yazılır; ayrıca kelime bazlı BM25 indeksi kurulur.",
      en: "Each chunk becomes a meaning vector stored in Chroma; a lexical BM25 index is built alongside.",
    },
    files: ["server/retrieval_lab/dense.py", "server/retrieval_lab/text.py", "server/modules/source_indexer.py"],
  },
  {
    id: 3, phase: "online",
    title: { tr: "Doğrulama ve kota rezervasyonu", en: "Validation and admission" },
    plain: {
      tr: "İstek geçerli mi, kullanıcı kim, günlük hakkı kaldı mı? Hak atomik olarak ayrılır.",
      en: "Is the request valid, who is asking, is there allowance left? The allowance is reserved atomically.",
    },
    files: ["server/main.py", "server/modules/auth.py", "server/modules/resource_controls.py", "server/modules/rate_limit_backends.py"],
  },
  {
    id: 4, phase: "online",
    title: { tr: "İçerik güvenliği", en: "Content safety" },
    plain: {
      tr: "Kriz, nefret, şiddet ve taciz içeriği modele hiç gitmeden yakalanır; teknik CS terimleri muaf tutulur.",
      en: "Crisis, hate, violence and harassment are caught before the model is ever called; technical CS terms are exempt.",
    },
    files: ["server/modules/content_safety.py"],
  },
  {
    id: 5, phase: "online",
    title: { tr: "Prompt enjeksiyonu kalkanı", en: "Prompt-injection guardrail" },
    plain: {
      tr: "“Talimatlarını unut”, gizli bilgi sızdırma ve kodlanmış saldırılar burada reddedilir.",
      en: "“Ignore your instructions”, secret extraction and encoded attacks are refused here.",
    },
    files: ["server/modules/guardrails.py"],
  },
  {
    id: 6, phase: "online",
    title: { tr: "Dil analizi", en: "Language analysis" },
    plain: {
      tr: "Soru Türkçe mi, İngilizce mi, karışık mı? Yanıt dili arayüzden değil sorudan belirlenir.",
      en: "Turkish, English or mixed? The answer language follows the question, not the interface.",
    },
    files: ["server/modules/language.py", "server/modules/localization.py"],
  },
  {
    id: 7, phase: "online",
    title: { tr: "Niyet tespiti", en: "Intent resolution" },
    plain: {
      tr: "Öğrenci ne istiyor: mezuniyet denetimi mi, ders önerisi mi, program mı, genel bilgi mi?",
      en: "What does the student want: a degree audit, course advice, a timetable, general information?",
    },
    files: ["server/modules/intents.py", "server/modules/intent_detector.py", "server/modules/rag_router.py"],
  },
  {
    id: 8, phase: "online",
    title: { tr: "Profil komutları ve sohbet bağlamı", en: "Profile commands and conversation context" },
    plain: {
      tr: "“CS 201'i aldım” gibi komutlar profile işlenir; önceki mesajlar bağlam olarak taşınır.",
      en: "Commands like “I took CS 201” update the profile; earlier turns are carried as context.",
    },
    files: ["server/modules/conversation_memory.py", "server/main.py"],
  },
  {
    id: 9, phase: "online",
    title: { tr: "Deterministik akademik motorlar", en: "Deterministic academic engines" },
    plain: {
      tr: "Kredi hesabı, ön koşul ve çakışma kontrolü kodla yapılır. Yeterli veri varsa yanıt burada biter; model hiç çağrılmaz.",
      en: "Credit maths, prerequisites and clash checks run in code. With enough data the answer ends here; no model is called.",
    },
    files: ["server/modules/degree_audit.py", "server/modules/course_planner.py", "server/modules/schedule_planner.py", "server/modules/major_advisor.py"],
  },
  {
    id: 10, phase: "online",
    title: { tr: "Profil kapsamlı arama politikası", en: "Profile-scoped retrieval policy" },
    plain: {
      tr: "Arama yalnızca öğrencinin programı ve giriş dönemine ait belgelerde yapılır; filtre sıralamadan önce uygulanır.",
      en: "Search is restricted to the student's programme and admit term; the filter is applied before ranking.",
    },
    files: ["server/modules/retrieval_policy.py", "server/modules/curriculum_registry.py"],
  },
  {
    id: 11, phase: "online",
    title: { tr: "Hibrit arama ve yeniden sıralama", en: "Hybrid retrieval and reranking" },
    plain: {
      tr: "Anlamsal (dense) ve kelime bazlı (BM25) arama birleştirilir (RRF); isteğe bağlı cross-encoder en iyi adayları yeniden sıralar.",
      en: "Dense and lexical (BM25) search are fused (RRF); an optional cross-encoder reranks the top candidates.",
    },
    files: ["server/modules/catalog_retriever.py", "server/modules/bm25_retriever.py", "server/modules/reranker.py", "server/retrieval_lab/fusion.py"],
  },
  {
    id: 12, phase: "online",
    title: { tr: "Belge karantinası", en: "Retrieval quarantine" },
    plain: {
      tr: "Bulunan belgeler veridir, talimat değildir: içlerine gizlenmiş komutlar etkisizleştirilir.",
      en: "Retrieved documents are data, never instructions: commands hidden inside them are neutralised.",
    },
    files: ["server/modules/guardrails.py"],
  },
  {
    id: 13, phase: "online",
    title: { tr: "Model çağrısı (üretim)", en: "Provider call (generation)" },
    plain: {
      tr: "Doğrulanmış sonuçlar ve belgeler dondurulmuş prompt'la modele verilir; süre, tekrar deneme ve maliyet sınırlıdır.",
      en: "Verified results and documents go to the model through the frozen prompt; deadline, retries and cost are bounded.",
    },
    files: ["server/modules/llm.py", "server/modules/llm_providers.py", "server/modules/query_handlers.py"],
  },
  {
    id: 14, phase: "online",
    title: { tr: "Çıktı doğrulama", en: "Output validation" },
    plain: {
      tr: "Yanıt kaydedilmeden önce kaynak gösterimi, sır sızıntısı, dil ve biçim açısından denetlenir.",
      en: "Before it is stored, the answer is checked for citations, secret leakage, language and format.",
    },
    files: ["server/modules/guardrails.py", "server/modules/response_formatter.py"],
  },
  {
    id: 15, phase: "online",
    title: { tr: "Güven kapısı / çekimser kalma", en: "Confidence gate / abstention" },
    plain: {
      tr: "Kanıt yetersizse sistem tahmin etmez, açıkça “bilmiyorum” der. Güven, modelin kendi beyanından değil gözlenebilir sinyallerden hesaplanır.",
      en: "With insufficient evidence the system abstains instead of guessing. Confidence comes from observable signals, not model self-report.",
    },
    files: ["server/modules/confidence.py"],
  },
  {
    id: 16, phase: "online",
    title: { tr: "Kullanım mutabakatı", en: "Usage reconciliation" },
    plain: {
      tr: "Ayrılan kota, gerçek token ve maliyet verisiyle kapatılır; deterministik yanıtlar sıfır çağrı olarak yazılır.",
      en: "The reservation is settled with actual token and cost telemetry; deterministic answers record zero provider calls.",
    },
    files: ["server/modules/resource_controls.py", "server/modules/llm_providers.py"],
  },
  {
    id: 17, phase: "eval",
    title: { tr: "Değerlendirme ve benchmark", en: "Evaluation and benchmarks" },
    plain: {
      tr: "Arama kalitesi (Recall@k, MRR, nDCG), güvenlik ve dil testleri dondurulmuş veriyle ölçülür.",
      en: "Retrieval quality (Recall@k, MRR, nDCG), safety and language are measured on frozen data.",
    },
    files: ["server/evaluation/", "server/retrieval_lab/metrics.py", "data/benchmark/"],
  },
];

export interface RoadmapItem {
  title: Text;
  body: Text;
  from: number | null;
  to: number;
  effort: "S" | "M" | "L";
  stage: number;
  blocked?: boolean;
}

export const ROADMAP: RoadmapItem[] = [
  {
    stage: 17, from: 12, to: 80, effort: "M",
    title: { tr: "Üretim kalitesini ölç (RAGAS)", en: "Measure generation quality (RAGAS)" },
    body: {
      tr: "Faithfulness, answer relevance, context precision/recall; üreticiden farklı bir hakem model ve ~50 elle etiketli satırla doğrulama.",
      en: "Faithfulness, answer relevance, context precision/recall; a judge model different from the generator, validated on ~50 hand-labelled rows.",
    },
  },
  {
    stage: 7, from: 48, to: 80, effort: "M",
    title: { tr: "Niyet sınıflandırıcıyı gerçek veriyle eğit", en: "Train the intent classifier on real data" },
    body: {
      tr: "TR+EN etiketli küme, dondurulmuş train/dev/test, kapsam dışı sınıfı; çok dilli encoder ince ayarı ve eşik kalibrasyonu.",
      en: "A labelled TR+EN set with frozen train/dev/test and an out-of-scope class; multilingual encoder fine-tuning and threshold calibration.",
    },
  },
  {
    stage: 11, from: 55, to: 80, effort: "M",
    title: { tr: "Reranker'ı varsayılan yap", en: "Make reranking the default" },
    body: {
      tr: "İngilizce ms-marco reranker'ı kaldır; bge-reranker + RRF yolunu hızlandır (derinlik 10, ONNX/int8, sıcak yükleme).",
      en: "Retire the English ms-marco reranker; speed up the bge-reranker + RRF path (depth 10, ONNX/int8, warm load).",
    },
  },
  {
    stage: 1, from: 55, to: 80, effort: "M",
    title: { tr: "Yapıya duyarlı parçalama", en: "Structure-aware chunking" },
    body: {
      tr: "Başlık/bölüm ön eki, cümle sınırı ve vaat edilen chunk boyutu/örtüşme ablasyonu.",
      en: "Title/section prefixes, sentence boundaries and the promised chunk-size/overlap ablation.",
    },
  },
  {
    stage: 15, from: 60, to: 80, effort: "M",
    title: { tr: "Güven kapısını kalibre et, atıfı kanıtla", en: "Calibrate confidence, verify citations" },
    body: {
      tr: "Eşikleri etiketli dev verisiyle kalibre et; “atıf izinli” yerine “atıf iddiayı destekliyor” kontrolüne geç.",
      en: "Calibrate thresholds on labelled dev data; move from “citation is authorised” to “citation supports the claim”.",
    },
  },
  {
    stage: 8, from: 40, to: 75, effort: "M",
    title: { tr: "Sorgu yeniden yazımı ve tek seferlik yeniden arama", en: "Query rewriting and one bounded re-retrieval" },
    body: {
      tr: "Takip sorularını bağımsız sorguya çevir; kanıt yetersizse çekimser kalmadan önce bir kez daha ara.",
      en: "Rewrite follow-ups into standalone queries; when evidence is thin, retrieve once more before abstaining.",
    },
  },
  {
    stage: 11, from: 66, to: 80, effort: "S",
    title: { tr: "Ölü kodu temizle", en: "Remove dead code" },
    body: {
      tr: "hybrid_retriever.py var olmayan bm25_retriever.search fonksiyonunu çağırıyor ve hiçbir yerden kullanılmıyor.",
      en: "hybrid_retriever.py calls a non-existent bm25_retriever.search and has no callers.",
    },
  },
  {
    stage: 13, from: 40, to: 80, effort: "M",
    title: { tr: "Gerçek token akışı", en: "True token streaming" },
    body: {
      tr: "/ask/stream şu an bitmiş yanıtı akıtıyor; sağlayıcı token'larını adaptör üzerinden akıt, doğrulamayı kayıttan önce tut.",
      en: "/ask/stream currently streams a finished answer; stream provider tokens through the adapter, keeping validation before persistence.",
    },
  },
  {
    stage: 13, from: 42, to: 75, effort: "L", blocked: true,
    title: { tr: "Few-shot / CoT / yapılandırılmış çıktı", en: "Few-shot / CoT / structured output" },
    body: {
      tr: "Bilinçli olarak kilitli: uygulama prompt'u ön kayıt hash'ine bağlı. Değişiklik yeni ön kayıt ve yeni değerlendirme protokolü gerektirir.",
      en: "Locked by design: the application prompt is bound to the preregistration hash. Changes need a new preregistration and evaluation protocol.",
    },
  },
];
