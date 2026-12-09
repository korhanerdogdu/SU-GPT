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
      tr: "Yapılandırılmış satırlar bölünmez; ders izlenceleri ders bilgisi ön ekiyle yaklaşık 1.400 karakterlik parçalara ayrılır. Ölçülen 13 alternatif bundan iyi çıkmadı.",
      en: "Structured rows are never split; syllabus prose is cut into ~1,400-character pieces with a course prelude. None of 13 measured alternatives beat it.",
    },
    files: ["server/modules/syllabus_pipeline.py", "server/retrieval_lab/chunking.py", "server/modules/load_vectorstore.py"],
  },
  {
    id: 2, phase: "offline",
    title: { tr: "Gömme ve indeksleme", en: "Embedding and indexing" },
    plain: {
      tr: "Her kayıt alan ağırlıklı BM25F ile indekslenir ve çok dilli e5-small vektörüne çevrilir; vektör önbelleği derlem parmak izine bağlıdır ve çevrimdışı kurulur.",
      en: "Every record gets a field-weighted BM25F entry and a multilingual e5-small vector; the vector cache is tied to the corpus fingerprint and built offline.",
    },
    files: ["server/retrieval_lab/corpus.py", "server/retrieval_lab/sparse.py", "server/retrieval_lab/dense.py", "server/retrieval_lab/build_cache.py"],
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
      tr: "Öğrenci ne istiyor? Kalibre edilmiş bir sınıflandırıcı karar verir; emin değilse kural tabanlı yönlendirme devreye girer. Kapsam dışı sorular aramaya gitmez.",
      en: "What does the student want? A calibrated classifier decides; when unsure, the rule-based router takes over. Out-of-scope questions never reach search.",
    },
    files: ["server/modules/intent_detector.py", "server/modules/intents.py", "server/modules/rag_router.py", "data/benchmark/intent_v2/model_selection.json"],
  },
  {
    id: 8, phase: "online",
    title: { tr: "Profil komutları ve sohbet bağlamı", en: "Profile commands and conversation context" },
    plain: {
      tr: "“CS 201'i aldım” gibi komutlar profile işlenir; “peki önkoşulu?” gibi takip soruları, öğrencinin dilinde bağımsız bir soruya çevrilir.",
      en: "Commands like “I took CS 201” update the profile; follow-ups such as “what about its prerequisite?” are rewritten into a standalone question in the student's language.",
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
      tr: "BM25F ve e5-small sonuçları RRF ile birleşir; soru neyi adlandırıyorsa (ders, kategori, program, plan) o kayıt türü öne alınır. Bu yönlendirmeden sonra cross-encoder fayda sağlamadığı için varsayılan olarak kapalı.",
      en: "BM25F and e5-small results are fused with RRF; the record type the question names (course, category, programme, plan) is boosted. After this routing the cross-encoder added nothing, so it is off by default.",
    },
    files: ["server/modules/lab_retriever.py", "server/retrieval_lab/pipeline.py", "server/retrieval_lab/fusion.py", "server/retrieval_lab/rerank.py", "server/modules/retrieval_modes.py"],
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
      tr: "Yanıt kaydedilmeden önce sır sızıntısı, kaynak etiketleri ve dil denetlenir; her iddiadaki ders kodu, sayı, ön koşul ve hoca adı kanıtta aranır.",
      en: "Before it is stored, the answer is checked for secret leakage, source labels and language; every claim's course codes, numbers, prerequisites and instructor names must appear in the evidence.",
    },
    files: ["server/modules/guardrails.py", "server/modules/claim_coverage.py", "server/modules/response_formatter.py"],
  },
  {
    id: 15, phase: "online",
    title: { tr: "Güven kapısı / çekimser kalma", en: "Confidence gate / abstention" },
    plain: {
      tr: "Kanıt yetersizse sistem tahmin etmez, açıkça “bilmiyorum” der. Güven, modelin kendi beyanından değil gözlenebilir sinyallerden hesaplanır.",
      en: "With insufficient evidence the system abstains instead of guessing. Confidence comes from observable signals, not model self-report.",
    },
    files: ["server/modules/confidence.py", "server/modules/claim_coverage.py"],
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
      tr: "Arama, niyet, yanıt doğruluğu, güvenlik ve dil; dondurulmuş bölmelerle, önceden kaydedilmiş kurallarla ve test kümesine tek bakışla ölçülür.",
      en: "Retrieval, intent, answer grounding, safety and language are measured on frozen splits, with preregistered rules and a single look at each test set.",
    },
    files: ["server/evaluation/", "server/retrieval_lab/metrics.py", "data/benchmark/", "docs/evaluation_summary_202612.md"],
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
    stage: 17, from: 88, to: 95, effort: "M",
    title: { tr: "Yeni test bölmeleri ve ikinci etiketleyici", en: "Fresh test splits and a second annotator" },
    body: {
      tr: "Arama v2, v3, v4 ve niyet v2 test kümeleri bir kez kullanıldı; yeni yöntem seçimi için yeni bölmeler, gerçek (izinli) öğrenci soruları ve bağımsız etiketleme gerekli.",
      en: "The retrieval v2, v3, v4 and intent v2 test sets have been spent; any further selection needs fresh splits, real (consented) student questions and an independent annotator.",
    },
  },
  {
    stage: 13, from: 45, to: 75, effort: "M",
    title: { tr: "Prompt aşamasını (Stage B) çalıştır", en: "Run the prompting stage (Stage B)" },
    body: {
      tr: "Few-shot, self-check ve JSON şeması kollarının ön kaydı hazır; sağlayıcının günlük token sınırı yüzünden üretim yapılamadı. Bütçe açılınca 25 dev maddesi, sonra tek test bakışı.",
      en: "Few-shot, self-check and JSON-schema arms are preregistered but blocked by the provider's daily token cap. Run the 25 dev items when budget allows, then one test look.",
    },
  },
  {
    stage: 15, from: 80, to: 88, effort: "M",
    title: { tr: "Açık uçlu yanıtlarda gereksiz reddi azalt", en: "Cut over-refusal on open-ended answers" },
    body: {
      tr: "Grounding v2 açık uçlu doğru yanıtların %17'sini reddediyor. Çok dilli bir doğal dil çıkarımı (NLI) modeliyle yumuşak denetimi ön kayıtlı olarak karşılaştır.",
      en: "Grounding v2 refuses 17% of supported open-ended answers. Compare a multilingual NLI soft check against it under a new preregistration.",
    },
  },
  {
    stage: 11, from: 82, to: 90, effort: "M",
    title: { tr: "Kayıt ayrıntı düzeyini öğren", en: "Learn record granularity" },
    body: {
      tr: "Arama hatalarının çoğu kapsam değil ayrıntı düzeyi: ders satırı, kategori veya kural satırının önüne geçiyor. v2 eğitim bölmesinde küçük bir soru→kayıt türü sınıflandırıcısı eğit.",
      en: "Most retrieval misses are granularity, not scope: a course row outranks the category or rule row. Train a small question-to-record-type classifier on the v2 train split.",
    },
  },
  {
    stage: 11, from: 78, to: 85, effort: "M",
    title: { tr: "Büyük modelleri daha güçlü makinede dene", en: "Try the larger models on a bigger host" },
    body: {
      tr: "bge-reranker-v2-m3, bge-m3 ve e5-base 8 GB makinede bellek yüzünden çalıştırılamadı; aynı kapı ve birleştirme ile dev üzerinde ölç.",
      en: "bge-reranker-v2-m3, bge-m3 and e5-base could not run on the 8 GB host; score them on dev with the same gate and fusion.",
    },
  },
  {
    stage: 7, from: 80, to: 88, effort: "M",
    title: { tr: "Niyet: e5-small, SetFit ve karışık dil", en: "Intent: e5-small, SetFit and mixed language" },
    body: {
      tr: "Testte e5-small daha yüksek çıktı ama test yeniden seçim yapamaz. Yeni bölmede e5-small, e5-base ve SetFit'i karşılaştır; karışık dilli örnekleri çoğalt.",
      en: "e5-small scored higher on test, but test cannot reselect. Compare e5-small, e5-base and SetFit on a fresh split; collect more code-switched questions.",
    },
  },
  {
    stage: 8, from: 75, to: 85, effort: "S",
    title: { tr: "Takip sorularında yönlendirme açığı", en: "Follow-up routing gap" },
    body: {
      tr: "Bağımsız yeniden yazım dersi ve dili koruyor, ama ayrılmış 27 takip sorusunda yönlendirme 0,59 (ek metinle 0,70). Gerçek çok turlu sohbetlerle ölç.",
      en: "The standalone rewrite keeps the course and the language, but routes 0.59 on 27 held-out follow-ups (0.70 with the old suffix). Measure on real multi-turn conversations.",
    },
  },
  {
    stage: 17, from: 40, to: 75, effort: "S",
    title: { tr: "Güvenilirlik: pass^k", en: "Reliability: pass^k" },
    body: {
      tr: "Uç nokta kümesini ve 25 dev üretimini k = 5 kez çalıştır; her denemenin başarılı olma oranını raporla.",
      en: "Run the endpoint set and the 25 dev generations k = 5 times; report the rate at which every run succeeds.",
    },
  },
  {
    stage: 15, from: null, to: 70, effort: "S",
    title: { tr: "Reddetmeden önce bir kez daha ara", en: "Retrieve once more before abstaining" },
    body: {
      tr: "Grounding düşük destek nedeniyle reddedecekse, profil kapsamında kalarak filtreyi genişletip bir kez daha ara; yakalama ve gereksiz ret oranını ölç.",
      en: "When grounding would refuse for low support, retrieve once more with a widened but still profile-scoped filter; measure catch and false refusal.",
    },
  },
  {
    stage: 13, from: 40, to: 80, effort: "M",
    title: { tr: "Gerçek token akışı", en: "True token streaming" },
    body: {
      tr: "/ask/stream doğrulanmış yanıtı karakter karakter yeniden oynatıyor; cümle tamponlu akışla her cümleyi yayından önce doğrula.",
      en: "/ask/stream replays the validated answer character by character; sentence-buffered streaming would validate each sentence before release.",
    },
  },
];
