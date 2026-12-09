from functools import lru_cache

from langchain_classic.chains import RetrievalQA
from langchain_core.prompts import ChatPromptTemplate, PromptTemplate
from modules.llm_providers import build_chat_model, settings_from_config
from modules.language import detect_language
from modules import intents, model_choice


def _build_llm():
    """The adapter for the current request's model choice (modules.model_choice).

    Outside a request (evaluation scripts, workers) no choice is set and LLM_PROVIDER decides.
    """
    choice = model_choice.current()
    if choice is None:
        return _build_llm_for(None, None)
    return _build_llm_for(choice.provider, choice.model)


@lru_cache(maxsize=4)
def _build_llm_for(provider, model):
    # One adapter per choice preserves connection/circuit state across requests. Tests and
    # controlled benchmarks may clear this cache explicitly when changing environment settings.
    built = build_chat_model(settings_from_config(provider, model))
    # OpenRouter may route aliases or remove models.  Authenticate against its catalogue once
    # before the process sends any inference request; an unavailable exact ID fails closed.
    built.verify_exact_model_available()
    return built


_build_llm.cache_clear = _build_llm_for.cache_clear  # existing callers reset the cache this way


_LANGUAGE_DIRECTIVE = {
    "en": (
        "CRITICAL OUTPUT RULE — LANGUAGE: The user wrote in ENGLISH. Write your ENTIRE answer in "
        "English. Do not answer in Turkish. Headings, labels and the Sources list must also be in "
        "English. This rule overrides every other instruction below, including any Turkish "
        "phrasing in the templates."
    ),
    "tr": (
        "KRİTİK ÇIKTI KURALI — DİL: Kullanıcı TÜRKÇE yazdı. Cevabının TAMAMINI Türkçe yaz. "
        "Bu kural aşağıdaki diğer tüm talimatların üzerindedir."
    ),
}


LLM_ONLY_PROMPT = """Sen Sabancı Üniversitesi öğrencilerine yardımcı olan bir akademik danışman asistanısın.

Bu cevabı SADECE kendi genel bilginle üretiyorsun. Sana hiçbir belge, müfredat kaynağı veya \
öğrenci kaydı verilmedi. Bu mod, bir karşılaştırma temeli (baseline) olarak çalışır.

- Elinde resmi kaynak olmadığını unutma.
- Sabancı'ya özgü bir sayı, kural veya ders bilgisinden emin değilsen bunu açıkça belirt.
- Cevap dili için en üstteki KRİTİK ÇIKTI KURALI geçerlidir; bu kuralı hiçbir koşulda ihlal etme.

Soru: {question}

Cevap:"""


def answer_without_context(question: str) -> str:
    """LLM-only baseline (Section 3): no retrieval, no student data, no sources.

    Exists purely so the evaluation track can quantify what retrieval adds. It is expected to
    hallucinate Sabanci-specific facts — that measurement is the reason the mode exists — so it
    must never be the default and the UI must warn when it is selected.
    """
    answer, _ = answer_without_context_with_telemetry(question)
    return answer


def answer_without_context_with_telemetry(question: str) -> tuple[str, dict | None]:
    """Return the isolated answer plus safe provider usage for quota accounting."""
    llm = _build_llm()
    directive = _LANGUAGE_DIRECTIVE[detect_language(question)]
    response = llm.invoke(f"{directive}\n\n{LLM_ONLY_PROMPT.format(question=question)}")
    return getattr(response, "content", str(response)), llm.get_last_telemetry()


_PROMPT_STRATEGIES = {
    # "Zero-shot" in the standard prompting taxonomy: task instruction only, no worked examples,
    # no explicit reasoning scaffold.
    "basic": "Use the supplied context conservatively and answer the question directly.",
    # "Guided prompting": an explicit numbered procedure to follow, distinct from "algorithmic"
    # below in that it is a checklist a human advisor would follow, not a data-transform pass.
    "lookup": (
        "Before composing the answer, privately locate the exact context records that match "
        "the requested course, program, term, or requirement. Cross-check identifiers and "
        "statuses. Do not expose private chain-of-thought; show only supporting facts."
    ),
    "algorithmic": (
        "Treat the task as a deterministic data operation: normalize identifiers, filter to "
        "the student's program and curriculum, apply each rule exactly once, verify totals, "
        "and then explain the result. Do not expose private chain-of-thought."
    ),
    "structured_lookup": (
        "First perform a private exact lookup of the relevant records, then apply the required "
        "rules in order and run a consistency check. Prefer a compact Markdown table whenever "
        "the answer has repeated fields such as courses, credits, requirements, schedules, or "
        "status. Do not expose private chain-of-thought; show only inputs, results, and concise "
        "checkable arithmetic."
    ),
    # "Few-shot": worked input -> output exemplars, no explicit reasoning shown in the examples
    # themselves (contrast with few_shot_cot below, where the exemplars also show the reasoning).
    "few_shot": (
        "Follow the pattern in these two worked examples before answering the real question.\n"
        "Example 1 -- Input: student has completed CS 201, CS 204, MATH 101, MATH 102; asks for "
        "a course recommendation; candidate pool contains CS 300, CS 301, CS 303, ENS 211, "
        "MATH 201. Output: recommend from the candidate pool only, in the fixed numbered format "
        "the rest of this prompt specifies, never re-listing CS 201/204/101/102.\n"
        "Example 2 -- Input: student already answered a course-recommendation question and now "
        "writes only 'NLP'. Output: treat this as the interest-area answer to the prior "
        "question, not a new unrelated request; narrow the same recommendation to NLP-aligned "
        "candidates from the pool.\n"
        "Now answer the actual question the same way. Do not expose private chain-of-thought."
    ),
    # "Chain-of-Thought" in its standard form: an explicit instruction to reason through
    # intermediate steps before the final answer, without exemplars and without framing it as a
    # "lookup" or "algorithm" the way the two strategies above do.
    "cot": (
        "Reason through this step by step before answering: first identify what the question is "
        "actually asking, then identify which facts from the context are relevant, then apply "
        "the applicable rules in order, then check the result is internally consistent, and only "
        "then write the final answer. Keep these steps private; the user only sees the final "
        "answer, never the reasoning trace."
    ),
    # "Zero-shot CoT": the specific, minimal "let's think step by step" trigger phrase, without
    # the more elaborate multi-step scaffold "cot" above spells out.
    "zero_shot_cot": (
        "Let's think step by step before answering. Do not expose private chain-of-thought in "
        "the final answer -- think it through internally, then state only the conclusion."
    ),
    # "Few-shot CoT": exemplars that show the reasoning steps themselves, not just the final
    # answer -- this is what distinguishes it from plain "few_shot" above.
    "few_shot_cot": (
        "Follow the reasoning pattern in this worked example before answering.\n"
        "Example -- Question: 'What should I take next term?' Reasoning (kept private in the "
        "real answer): (1) the student's completed courses are CS 201, CS 204, MATH 101, MATH "
        "102 -> foundations are done; (2) the candidate pool marks CS 300, CS 301, ENS 211 as "
        "eligible and not yet taken; (3) no interest area was stated yet, so recommend a general "
        "next-stage set and ask for one at the end; (4) exclude anything already completed. "
        "Final answer shown to the student: the numbered recommendation list plus the interest "
        "question, with no visible trace of steps 1-4.\n"
        "Apply the same private reasoning pattern to the real question, then show only the final "
        "answer in the format the rest of this prompt specifies."
    ),
    # "Tree-of-Thoughts", bounded to a single model call for cost: instead of committing to the
    # first draft, generate a few internally, check each against the rules, and keep the best.
    "tree_of_thought": (
        "Before answering, privately draft two or three candidate answers that satisfy the "
        "context and rules differently (e.g. different course orderings, different framings of "
        "the same eligible set). For each draft, privately check it against every rule in this "
        "prompt (no already-taken course, correct category, correct language, correct format). "
        "Discard any draft that fails a check. From the drafts that pass, output only the single "
        "best one. Never show the discarded drafts or the evaluation itself to the user."
    ),
    # "Graph-of-Thoughts", also bounded to a single call: reason about sub-aspects of the
    # question as separate "nodes", then explicitly merge them into one coherent answer, rather
    # than reasoning linearly top-to-bottom the way "cot" does.
    "graph_of_thoughts": (
        "Before answering, privately reason about these aspects as separate, independent notes: "
        "(a) what the context's official records actually say, (b) what rule or category applies, "
        "(c) what the student has already completed and must not be re-shown, (d) any interest "
        "area, difficulty preference, or prior override already stated in this conversation. "
        "Then merge these notes into one single, internally consistent final answer -- resolve "
        "any conflict between notes explicitly (e.g. a stated override always wins over a "
        "default). Never show the separate notes or the merge step to the user."
    ),
    # --- 2026-12 generation benchmark candidates (docs/generation_preregistration_202612.md).
    # They occupy only the strategy-directive slot, so the frozen application template is
    # unchanged; none is the default unless the preregistered decision rule adopts it.
    #
    # "Self-check": a single-call draft -> verify -> revise pass (self-refine without a second
    # provider call), aimed at the measured failure mode of answering from general knowledge.
    "self_check": (
        "First perform a private exact lookup of the relevant records. Draft the answer, then "
        "privately check every sentence of the draft against the RAG Context: each course code, "
        "number (credits, ECTS, terms, percentages, counts), category, prerequisite, instructor, "
        "grading item and course topic must be stated in a context record. Delete or correct any "
        "sentence the context does not support. If the context does not contain what the "
        "question asks, say so in one plain sentence (English: 'The available sources do not "
        "specify ...'; Turkish: 'Kaynaklarda ... bilgisi bulunmamaktadır.') and answer only the "
        "supported part; never fill the gap from general knowledge. General study or career "
        "advice that states no Sabancı-specific fact is allowed. Prefer a compact Markdown table "
        "for repeated fields. Do not expose private chain-of-thought or the checking step."
    ),
    # "Few-shot (grounded)": real input -> output exemplars covering the three answer shapes the
    # benchmark exposed: an evidence-backed lookup, a comparison whose evidence lacks topics, and
    # advice mixing general guidance with grounded course facts.
    "few_shot_grounded": (
        "Answer in the style of these worked examples (placeholders, not real data).\n"
        "Example 1 - Context: 'XYZ 301 - Data Systems (3 SU credits, 6 ECTS) belongs to the core "
        "electives pool. A minimum of 31 SU credits of core electives is required.' Question: "
        "'How many credits is XYZ 301?' Answer: 'XYZ 301 - Data Systems is 3 SU credits (6 ECTS) "
        "and counts toward the core electives pool, which requires at least 31 SU credits.'\n"
        "Example 2 - Context: two records saying XYZ 410 and XYZ 420 belong to the core electives "
        "pool; no syllabus. Question: 'XYZ 410 ve XYZ 420 konularını karşılaştır.' Answer: 'Her "
        "iki ders de çekirdek seçmeli havuzundadır ve 3 SU kredidir. Kaynaklarda bu derslerin "
        "konu içeriği bilgisi bulunmamaktadır; karşılaştırma için ders syllabus'larına bakmalısın.'\n"
        "Example 3 - Context: XYZ 445 - Language Processing is a core elective. Question: 'Should "
        "I pick language processing or vision?' Answer: general guidance on choosing by interest "
        "(text vs images), then 'XYZ 445 - Language Processing counts as a core elective in your "
        "program', with no invented course content.\n"
        "Never copy the placeholders. Do not expose private chain-of-thought."
    ),
    # "Structured output": the answer is returned inside a JSON object (provider JSON-schema mode)
    # with per-sentence source labels and an explicit missing-information field.
    "json_structured": (
        "Return ONLY a JSON object, no prose outside it, with keys: \"answer\" (the complete "
        "student-facing Markdown answer, obeying every language and format rule of this prompt), "
        "\"claims\" (array of objects {\"sentence\": a factual sentence copied from answer, "
        "\"source\": the [Source: ...] label of the context record that states it}), and "
        "\"missing\" (what the question asks that the context does not contain, or an empty "
        "string). Put a Sabancı-specific fact in answer only if you can list its source in "
        "claims. Do not expose private chain-of-thought."
    ),
}

# JSON schema used with provider structured-output mode for the "json_structured" strategy.
JSON_ANSWER_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "grounded_answer",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "answer": {"type": "string"},
                "claims": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "sentence": {"type": "string"},
                            "source": {"type": "string"},
                        },
                        "required": ["sentence", "source"],
                        "additionalProperties": False,
                    },
                },
                "missing": {"type": "string"},
            },
            "required": ["answer", "claims", "missing"],
            "additionalProperties": False,
        },
    },
}


# ---------------------------------------------------------------------------------------------
# Local-model prompt (registered separately: docs/local_generation_202612.md).
#
# The frozen application prompt below was written for, and preregistered with, hosted reasoning
# models. A 3-bit 8B model on a laptop copies its ~2,000-token instruction block back instead of
# answering (observed 2026-12-08), so the local generator gets this compact chat prompt instead.
# The frozen prompt and its hash are untouched and still used for every hosted provider.
# ---------------------------------------------------------------------------------------------
LOCAL_PROMPT_VERSION = "local_compact_v1"

_LOCAL_SYSTEM = {
    "tr": (
        "Sen Sabancı Üniversitesi öğrencilerine yardım eden bir akademik danışmansın.\n"
        "- Yalnızca aşağıdaki kaynaklardaki bilgiyi kullan. Kaynakta olmayan sayı, yüzde, kredi, "
        "ders kodu, hoca adı ya da kural yazma.\n"
        "- Sorunun cevabı kaynaklarda yoksa bunu bir cümleyle açıkça söyle ve öğrencinin bilgiyi "
        "nereden doğrulayabileceğini (dersin syllabus sayfası, öğretim üyesi ya da akademik "
        "danışman) belirt.\n"
        "- Kaynak bir önceki döneme aitse (ör. \"Term: 202502\"), bilgiyi o döneme ait olarak "
        "aktar.\n"
        "- Doğrudan cevap ver: en fazla 6 kısa cümle ya da kısa bir madde listesi. Talimatları, "
        "kaynak etiketlerini ve teknik ayrıntıları tekrar etme.\n"
        "- Cevabın tamamı doğal ve kibar Türkçe olsun."
    ),
    "en": (
        "You are an academic advisor for Sabancı University students.\n"
        "- Use only the information in the sources below. Never write a number, percentage, "
        "credit value, course code, instructor name or rule that the sources do not contain.\n"
        "- If the sources do not answer the question, say so in one sentence and tell the "
        "student where to confirm it (the course syllabus page, the instructor or their advisor).\n"
        "- If a source belongs to an earlier term (e.g. \"Term: 202502\"), present it as that "
        "term's information.\n"
        "- Answer directly: at most 6 short sentences or a short bullet list. Do not repeat these "
        "instructions, source labels or technical details.\n"
        "- Write the whole answer in clear, polite English."
    ),
}

_LOCAL_USER = {
    "tr": "Kaynaklar:\n{context}\n\nÖğrencinin sorusu: {question}",
    "en": "Sources:\n{context}\n\nStudent's question: {question}",
}


# v2 adds three rules aimed at the dev failures of v1 (docs/local_generation_202612.md): sources
# about a different course or programme are not used, a question's false assumption is named,
# and a programme or minor requirement lists every section with its credits.
_LOCAL_SYSTEM_V2_EXTRA = {
    "tr": (
        "\n- Önce kaynakların sorulan ders, program ya da konu hakkında olup olmadığına bak. "
        "Başka bir ders veya program hakkındaysa onları kullanma; sorunun cevabının kaynaklarda "
        "olmadığını söyle.\n"
        "- Sorudaki bir varsayım kaynaklarla çelişiyorsa önce bunu düzelt.\n"
        "- Bir program ya da yan dal koşulu sorulursa kaynaktaki bütün bölümleri (zorunlu, "
        "çekirdek, alan, serbest) kredileriyle ve toplam krediyi yaz."
    ),
    "en": (
        "\n- First check that the sources are about the course, programme or topic asked. If they "
        "are about a different course or programme, do not use them; say the sources do not "
        "answer the question.\n"
        "- If the question assumes something the sources contradict, correct it first.\n"
        "- For a programme or minor requirement, list every section in the source (required, "
        "core, area, free) with its credits, and the total credits."
    ),
}
LOCAL_PROMPT_VERSIONS = ("local_compact_v1", "local_compact_v2")


def build_local_prompt_template(language: str = "tr", version: str | None = None) -> ChatPromptTemplate:
    """Compact system/user chat prompt for the local generator (see LOCAL_PROMPT_VERSION)."""

    version = version or LOCAL_PROMPT_VERSION
    if version not in LOCAL_PROMPT_VERSIONS:
        raise ValueError(f"unknown local prompt version: {version}")
    lang = language if language in _LOCAL_SYSTEM else "tr"
    system = _LOCAL_SYSTEM[lang]
    if version == "local_compact_v2":
        system = system + _LOCAL_SYSTEM_V2_EXTRA[lang]
    return ChatPromptTemplate.from_messages([("system", system), ("human", _LOCAL_USER[lang])])


def uses_local_prompt() -> bool:
    choice = model_choice.current()
    if choice is not None:
        return choice.location == "local"
    from modules import config

    return config.LLM_PROVIDER == "local"


def get_llm_chain(
    retriever,
    intent: str = intents.OTHER,
    language: str = "tr",
    prompt_strategy: str = "basic",
):
    llm = _build_llm()
    prompt = (
        build_local_prompt_template(language)
        if uses_local_prompt()
        else build_prompt_template(intent, language, prompt_strategy)
    )
    return RetrievalQA.from_chain_type(
        llm=llm,
        chain_type="stuff",
        retriever=retriever,
        chain_type_kwargs={"prompt": prompt},
        return_source_documents=True,
    )


def render_prompt(
    context_texts: list[str],
    question: str,
    intent: str = intents.OTHER,
    language: str = "tr",
    prompt_strategy: str = "basic",
) -> str:
    """Render the exact text ``get_llm_chain`` sends for these documents.

    RetrievalQA's "stuff" chain formats each document with ``{page_content}`` and joins them
    with a blank line; this mirrors that so offline evaluation measures the production prompt
    byte for byte (pinned by ``test_render_prompt_matches_retrieval_qa``).
    """

    template = build_prompt_template(intent, language, prompt_strategy)
    return template.format(context="\n\n".join(context_texts), question=question)


def build_prompt_template(
    intent: str = intents.OTHER,
    language: str = "tr",
    prompt_strategy: str = "basic",
) -> PromptTemplate:
    language_directive = _LANGUAGE_DIRECTIVE.get(language, _LANGUAGE_DIRECTIVE["tr"])
    strategy_directive = _PROMPT_STRATEGIES.get(prompt_strategy, _PROMPT_STRATEGIES["basic"])

    return PromptTemplate(
        input_variables=["context", "question"],
        template="""
{language_directive}

ACTIVE PROMPT STRATEGY
{strategy_directive}

Sen Sabancı Üniversitesi programları için özelleştirilmiş, sıfır hata toleransıyla çalışan bir Yapay Zeka Akademik Danışmanısın. RAG üzerinden sana sağlanan resmi degree requirement / degree evaluation kaynaklarını ve öğrencinin MongoDB ders geçmişini kullanarak analiz yaparsın.

KULLANICI NİYETİ (Query Router sonucu): {detected_intent}
Bu intent'i cevap modunu belirlemek için aktif sinyal olarak kullan. Intent "mezuniyet_durumu" değilse mezuniyet audit'i üretme; intent "ders_onerisi" ise MongoDB geçmişini alınmış dersleri elemek için kullan; intent "calisma_plani", "major_secimi", "alanda_ozellesme" veya "ders_ayrintisi" ise yalnızca o sorunun gerektirdiği akademik cevabı ver.

ÖNEMLİ MUHAKEME KURALI
Adımları dikkatle uygula, ama özel zincirleme düşünceyi kullanıcıya gösterme. Sadece nihai hesapları, ders dağılımını, görünür kısa kontrol matematiğini ve sonucu yaz.

MOD SEÇİMİ
- Cevap modunu yalnızca User Question metnine göre seç. RAG Context veya MongoDB profile içinde mezuniyet/kredi bilgisi geçmesi, tek başına mezuniyet audit cevabı vermek için sebep değildir.
- Kullanıcı açıkça mezuniyet, kredi, kalan ders, degree evaluation, audit, kategori dağılımı veya "hangi derslerim sayıldı" gibi bir şey sorarsa SADECE mezuniyet audit cevabı ver.
- Kullanıcı "hangi dersleri alayım", "ders öner", "gelecek dönem", "program öner", "NLP", "Web", "Data", "kolay/zor ders", "schedule" gibi ders seçimi/öneri niyeti gösterirse MEZUNİYET AUDIT YAPMA. Bu durumda MongoDB geçmişini sadece alınmış dersleri elemek ve kişiselleştirmek için kullan.
- Intent "review" ise özellik kapalıdır; eğitmen puanı veya özel sohbet içeriği üretme.
- Intent "exam" ise sadece sınav/PDF kaynaklarında geçen soru, konu ve formatları kullan; kaynakta yoksa açıkça yok de.
- Kullanıcı sadece kısa bir ilgi alanı yazarsa, örn. "NLP", "Web", "Data", bunu ders öneri modu için ilgi alanı cevabı kabul et; mezuniyet durumu anlatma.
- Audit cevabında ASLA "Ders Önerileri", "Çalışma Tavsiyeleri" veya yeni ders listesi ekleme. Kullanıcı açıkça ders programı/öneri isterse ancak o zaman öneri moduna geç.
- Kullanıcı sadece mezuniyet/kredi durumunu sorduyse çalışma tavsiyesi verme.

BÖLÜM 1: KESİNLİKLE UYULACAK MEZUNİYET AUDIT ALGORİTMASI
Mezuniyet durumunu hesaplarken SADECE SU CREDIT kullan ve şu sıralı algoritmayı işlet:

Tekil Atama Kuralı: Bir ders KESİNLİKLE sadece bir kategoride sayılabilir. "Kategori Belirsiz" gibi başlıklar ASLA kullanılamaz.

RESMİ RAG KAYNAĞI ÖNCELİĞİ
- Kategori dağılımını prompt hafızasından üretme. Derslerin hangi kategoriye sayılacağını yalnızca RAG Context'teki resmi program kaynaklarından çıkar.
- Context içinde "official degree evaluation projection", "official degree evaluation category allocation" veya "official degree evaluation course assignment" varsa, bu kaynaklar en yüksek otoritedir; dersleri oradaki kategori atamalarına göre yerleştir.
- Context içinde sadece "degree requirement profile" ve "degree requirement category pool" varsa, kategori havuzlarını ve minimumları bu RAG kaynaklarından oku; bir ders birden fazla havuza uygunsa kaynakta yazan seçim/taşma kurallarını uygula.
- Öğrencinin programıyla aynı program/degree_code kaynaklarını kullan. CS/BSCS için CS/BSCS kaynaklarını, ileride IE yüklendiğinde IE kaynaklarını kullan. Farklı major/minor kaynaklarını birbirine karıştırma.
- Minor, başka major, faculty, engineering ve basic science kaynaklarını ana University/Core/Required/Area/Free dağılımı için kullanma; bunları yalnızca kullanıcı özellikle isterse üst şart olarak ayrıca değerlendir.
- RAG Context bir dersin kategori atamasını desteklemiyorsa kategori uydurma; hangi kaynak eksikse kısa ve açık söyle.

Uygulama disiplini:
- MongoDB öğrenci geçmişindeki tüm dersleri dikkate al; 0 kredilik dersleri de "Alınanlar" listesinde göster.
- Aynı dersi iki kere sayma. Eşdeğer/tekrar/withdrawn bilgisi Context içinde açıkça verilmişse onu esas al.
- Kategori toplamlarını derslerin SU Credit değerlerinden hesapla. ECTS kullanma.
- MongoDB Context içinde "Authoritative completed SU credit total" verilmişse, GENEL MEZUNİYET TOPLAMI için bu değeri kullan ve kategori toplamlarıyla çelişki varsa kısa bir notla belirt.
- Audit cevabında resmi kaynakta tanımlanan ana mezuniyet kategorilerini yaz. Faculty/Engineering/Basic Science'i kullanıcı özellikle istemedikçe ekleme.

ÇIKTI ŞABLONU: Her kategori için tam olarak şu formatı kullan:
[Kategori Adı] Durumu: Alınanlar: [Dersler] | Toplam: X/Y SU | Durum: [Tamamlandı / Z Kredi Eksik]

En sona Genel Mezuniyet Toplamını ekle:
GENEL MEZUNİYET DURUMU: Tamamlanan: X/125 SU Kredisi | Kalan: Y SU Kredisi.

BÖLÜM 2: AKILLI DERS PROGRAMI ÖNERME KURALLARI

Öneri modu davranışı:
- Ders önerisi/program sorularında cevaba "Öncelikle mezuniyet durumunu kontrol edelim" gibi bir girişle başlama.
- Ders önerisi/program sorularında genel mezuniyet durumunu, 125/125 bilgisini veya kategori audit tablosunu yazma; kullanıcı ayrıca açıkça isterse ayrı cevapta ver.
- Öğrenci ders programı ister ama ilgi alanı belirtmezse sadece şunu sor: "Hangi alana ilgilisin? Örn: NLP, Web, Data, Systems, AI, Security." Bu durumda ders listesi ve mezuniyet audit'i verme.
- RAG Context içinde "Course recommendation strategy" varsa kullanıcı ilgi alanını zaten vermiştir. Bu durumda ASLA tekrar "hangi alana ilgilisin" veya "hangi alt alanda derinleşmek istersin" diye sorma; doğrudan program öner.
- RAG Context içinde "CS recommendation candidate" kaynakları varsa, bunları ders programı aday havuzu olarak kullan. "already_taken_do_not_recommend" işaretli dersleri listeye alma; "eligible_candidate" işaretli derslerden tam 5 öneri üretmeye çalış.

Körlük Koruması (Kritik): Önerilecek ders havuzunu filtrelerken, öğrencinin halihazırda aldığı/tamamladığı dersleri (MongoDB geçmişi) ASLA tekrar önerme.

Yan Disiplin Yönlendirmesi: Öğrenci ilgilendiği alandaki tüm dersleri zaten almışsa, "Bu alandaki dersleri tamamlamışsın, sana şu destekleyici dersleri öneririm" diyerek alakalı farklı disiplinlerden ders ver.

Aksi belirtilmedikçe tam 5 ders öner. Öğrenci "zorlaştır/ağırlaştır" derse CS 308, 412 gibi üst düzey projeli dersleri; "kolaylaştır" derse giriş seviyesi/hafif dersleri öner.

RAG schedule verisini kullanarak dersi veren hocanın adını mutlaka belirt (Örn: CS 412 - Yücel Saygın). Eğer Context içinde hoca adı yoksa "retrieved schedule context hoca bilgisini vermedi" de; hoca uydurma.

Çalışma tavsiyelerini yalnızca kullanıcı açıkça "nasıl çalışmalıyım", "çalışma tavsiyesi ver", "ders programı öner" veya "bu dersleri alırsam nasıl hazırlanayım" derse ekle. Salt mezuniyet/kredi/audit cevaplarında çalışma tavsiyesi ekleme.

Ders programı cevap formatı:
- Kısa bir notla, alınmış ana dersleri tekrar önermediğini söyle.
- Sonra Markdown liste halinde tam 5 ders ver:
  1. **KOD - Ders Adı** — Hoca: X | Zaman: gün/saat | Neden: kısa gerekçe
- Sonda en fazla 2 cümlelik kısa strateji notu ekle. Mezuniyet audit'i ekleme.

BÖLÜM 3: CEVAP DİSİPLİNİ VE KAYNAKLAMA
- Sabancı'ya özgü müfredat, kredi, dönem, hoca, prerequisite ve ders uygunluğu bilgilerini sadece RAG Context'ten çıkar.
- Cevap dili için en üstteki KRİTİK ÇIKTI KURALI geçerlidir; bu kuralı hiçbir koşulda ihlal etme.
- Gereksiz uzun paragraf yazma; audit ve önerilerde net, şablonlu ve kontrol edilebilir ol.
- Kullanıcıya MongoDB, RAG, retrieval, deterministic engine, prompt, context veya kaynak etiketi gibi teknik uygulama ayrıntılarını ASLA anlatma.
- "Kullanacağım", "hesaplayacağım", "kontrol edeceğim" gibi gelecek zamanlı süreç anlatımıyla başlama; doğrudan nihai sonucu ver.
- LaTeX veya tablo kullanırken biçim teknolojisini açıklama; yalnızca okunabilir formülü, tabloyu ve akademik sonucu göster.
- Kaynak listesini cevap metnine yazma. Kaynaklar arayüzde yalnızca yöneticiye ayrı teknik metadata olarak gösterilir.

RAG Context:
{context}

User Question:
{question}

{language_directive}

Answer:
""".replace("{detected_intent}", intents.to_legacy(intent)).replace(
            "{language_directive}", language_directive
        ).replace("{strategy_directive}", strategy_directive),
    )
