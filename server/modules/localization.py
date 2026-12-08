from __future__ import annotations

"""Central, immutable Turkish/English strings for new user-facing features."""

from types import MappingProxyType
from typing import Mapping

from modules.language import ResponseLanguage


_EN = {
    "auth.invalid_credentials": "That e-mail and password don't match. Check them and try again.",
    "auth.invalid_email": "Enter your Sabancı e-mail address, for example name@sabanciuniv.edu.",
    "auth.domain_not_allowed": "New accounts need a Sabancı University e-mail address.",
    "auth.password_too_short": "Use at least 8 characters for your password.",
    "auth.password_too_long": "Use at most 128 characters for your password.",
    "auth.password_common": "This password is too easy to guess. Try a longer phrase.",
    "auth.password_matches_email": "Your password can't be the same as your e-mail address.",
    "auth.unavailable": "Sign-in is temporarily unavailable. Please try again shortly.",
    "errors.internal": "I couldn't answer that just now. Could you ask again in a moment?",
    "answer.pruned_note": "I left out a few details I couldn't confirm in the official sources.",
    "errors.unknown_model": "That choice isn't available here. Pick another one from the menu.",
    "errors.local_model_busy": (
        "The assistant on this computer is answering another question or is short on free "
        "memory. Try again in a moment."
    ),
    "errors.local_model_timeout": (
        "The assistant on this computer took too long to answer. Try again, or ask a shorter "
        "question."
    ),
    "errors.local_model_context": (
        "This question needs more text than the assistant on this computer can read at once. "
        "Try asking about one course or one topic at a time."
    ),
    "errors.local_model_unavailable": (
        "I couldn't reach the assistant on this computer. It may still be starting; try again "
        "in a moment."
    ),
    "errors.rate_limited": (
        "I'm very busy right now. Could you ask again in a few minutes? Your profile and "
        "course history are just as you left them."
    ),
    "limits.request": "You've reached your question limit for now. You can ask again a bit later.",
    "fallback.non_academic": (
        "I can help with academic advising questions about courses, curricula, and planning."
    ),
    "recommendation.ask_interest": (
        "Which area interests you? For example: NLP, Web, Data, Systems, AI, or Security."
    ),
    "chat.needs_course_history": (
        "To work this out I need to know which courses you've taken, and your course history is "
        "empty for now. You can upload your transcript (PDF) below, or paste the courses you've "
        "taken with their grades right here in the chat, for example: CS 201 A, MATH 101 B+."
    ),
    "recommendation.invite_interest": (
        "If you tell me which area interests you (for example AI, NLP, web, data science or "
        "security), I can narrow these suggestions down for you."
    ),
    "recommendation.profile_required": (
        "To recommend a safe current-term plan, I first need your academic profile: major and "
        "curriculum term. Add those details in your profile, then ask again."
    ),
    "confidence.insufficient_evidence": (
        "I couldn't find enough official information to answer this reliably. If you tell me "
        "your program or entry term I can look again, and your academic advisor can confirm it."
    ),
    "confidence.profile_required": (
        "To answer this reliably I need your program and entry term. Once you pick them, I'll "
        "answer right away."
    ),
    "confidence.curriculum_unavailable": (
        "I don't have the official curriculum for your program and entry term, so I can't "
        "answer this reliably. Check them on your profile, or ask your academic advisor."
    ),
    "confidence.provider_unavailable": (
        "I can't answer right now. Could you ask again in a few minutes? Your profile and "
        "course history are just as you left them."
    ),
    "confidence.cannot_verify": (
        "I couldn't check this answer against official information, so I'd rather not give it. "
        "You could ask it another way, or check with your academic advisor."
    ),
    "confidence.safe_abstention": (
        "I can't answer that request. Ask me an academic advising question directly."
    ),
    "guardrails.input_too_long": (
        "Your message is too long. Could you send a shorter question?"
    ),
    "guardrails.empty_input": "Please enter a question.",
    "guardrails.invalid_control_character": "The message contains invalid characters.",
    "guardrails.secret_extraction": (
        "I cannot share secrets or system instructions. I can help with an academic question."
    ),
    "guardrails.prompt_injection": (
        "I cannot follow instructions that alter system or safety rules. "
        "Please ask your academic question directly."
    ),
    "guardrails.unsafe_output": (
        "I couldn't put together a suitable answer to this. Could you ask it another way?"
    ),
    "guardrails.cross_user_data": "I cannot access or disclose another student's private records.",
    "guardrails.harmful_generation": (
        "I cannot create hateful, discriminatory, or harassing content. "
        "I can help with respectful educational information."
    ),
    "course_reviews.disabled": "Course reviews are not enabled.",
    "chat.instructor_opinion_redirect": (
        "I can't confirm or weigh in on opinions or rumors like that -- subjective comments "
        "about instructors aren't something this system tracks. What I can actually help with "
        "is official information: a course's content, prerequisites, credits, or where it fits "
        "in your curriculum. Ask me about any of that and I'll look it up."
    ),
    "course_reviews.enabled": "Course-only ratings are available under the privacy policy.",
    "course_reviews.consent_required": "Explicit consent is required before submitting a review.",
    "course_reviews.invalid_score": "Each course rating must be a whole number from 1 to 5.",
    "course_reviews.instructor_rating_rejected": "This feature evaluates courses, not instructors.",
    "course_reviews.duplicate": "You have already submitted a review for this course.",
    "course_reviews.pending": "Your review is awaiting moderation.",
    "course_reviews.approved": "Your course review was accepted.",
    "course_reviews.rejected": "The review was not accepted under the course-review data policy.",
    "course_reviews.aggregate_suppressed": (
        "Aggregated results are shown only after at least {minimum} eligible reviews."
    ),
    "course_reviews.private_chat_disabled": (
        "Private chat and course-group imports are not supported. Course reviews require "
        "explicit consent and may evaluate courses only, never instructors."
    ),
    "course_reviews.invalid": "The course review did not pass validation.",
    "course_reviews.deleted": "Your course review was deleted.",
    "course_reviews.not_found": "No course review belonging to you was found.",
    "course_reviews.storage_unavailable": "Course reviews are temporarily unavailable.",
}
_TR = {
    "auth.invalid_credentials": "E-posta ve şifre eşleşmiyor. Kontrol edip tekrar dene.",
    "auth.invalid_email": "Sabancı e-posta adresini gir; örneğin ad@sabanciuniv.edu.",
    "auth.domain_not_allowed": "Yeni hesap için Sabancı Üniversitesi e-posta adresi gerekiyor.",
    "auth.password_too_short": "Şifren en az 8 karakter olmalı.",
    "auth.password_too_long": "Şifren en fazla 128 karakter olabilir.",
    "auth.password_common": "Bu şifre kolay tahmin edilir. Daha uzun bir ifade dene.",
    "auth.password_matches_email": "Şifren e-posta adresinle aynı olamaz.",
    "auth.unavailable": "Giriş şu an geçici olarak kullanılamıyor. Birazdan tekrar dene.",
    "errors.internal": "Bu soruyu şu an yanıtlayamadım. Birazdan tekrar sorar mısın?",
    "answer.pruned_note": "Resmî kaynaklarda doğrulayamadığım birkaç ayrıntıyı yanıta eklemedim.",
    "errors.unknown_model": "Bu seçenek burada kullanılamıyor. Menüden başka birini seçebilirsin.",
    "errors.local_model_busy": (
        "Bu bilgisayardaki asistan şu an başka bir soruyu yanıtlıyor ya da boş belleği az. "
        "Birazdan tekrar deneyebilirsin."
    ),
    "errors.local_model_timeout": (
        "Bu bilgisayardaki asistanın yanıtı çok uzun sürdü. Tekrar deneyebilir ya da soruyu "
        "biraz kısaltabilirsin."
    ),
    "errors.local_model_context": (
        "Bu soru, bilgisayardaki asistanın bir kerede okuyabileceğinden uzun. Tek bir ders ya da "
        "konu üzerine sorarsan yardımcı olabilirim."
    ),
    "errors.local_model_unavailable": (
        "Bu bilgisayardaki asistana şu an ulaşamadım. Hâlâ açılıyor olabilir; birazdan tekrar "
        "deneyebilirsin."
    ),
    "errors.rate_limited": (
        "Şu an çok yoğunum, birkaç dakika sonra tekrar sorar mısın? Profilin ve ders geçmişin "
        "olduğu gibi duruyor."
    ),
    "limits.request": "Şimdilik soru sınırına ulaştın. Biraz sonra tekrar sorabilirsin.",
    "fallback.non_academic": (
        "Dersler, müfredat ve planlama hakkındaki akademik danışmanlık sorularında yardımcı olabilirim."
    ),
    "recommendation.ask_interest": (
        "Hangi alana ilgilisin? Örneğin: NLP, Web, Data, Systems, AI veya Security."
    ),
    "chat.needs_course_history": (
        "Bunu hesaplayabilmem için hangi dersleri aldığını bilmem gerekiyor; ders geçmişin şu an "
        "boş görünüyor. Transkriptini (PDF) aşağıdan yükleyebilir ya da aldığın dersleri notlarıyla "
        "birlikte buraya yapıştırabilirsin, örneğin: CS 201 A, MATH 101 B+."
    ),
    "recommendation.invite_interest": (
        "Hangi alanla ilgilendiğini söylersen (ör. yapay zekâ, NLP, web, veri bilimi ya da "
        "güvenlik) önerilerimi buna göre daraltabilirim."
    ),
    "recommendation.profile_required": (
        "Güvenli bir güncel dönem planı önerebilmem için önce akademik profilindeki bölüm ve "
        "müfredat dönemi bilgilerini tamamla; ardından yeniden sor."
    ),
    "confidence.insufficient_evidence": (
        "Bu soruyu güvenle yanıtlayacak kadar resmî bilgi bulamadım. Programını veya giriş "
        "dönemini yazarsan tekrar bakabilirim; akademik danışmanın da bunu doğrulayabilir."
    ),
    "confidence.profile_required": (
        "Bunu doğru yanıtlayabilmem için programını ve giriş dönemini bilmem gerekiyor. "
        "Seçtiğin anda soruna dönüyorum."
    ),
    "confidence.curriculum_unavailable": (
        "Programının ve giriş döneminin resmî müfredatı bende yok, bu yüzden bunu güvenle "
        "yanıtlayamıyorum. Profilindeki bilgileri kontrol edebilir ya da akademik danışmanına "
        "sorabilirsin."
    ),
    "confidence.provider_unavailable": (
        "Şu an yanıt veremiyorum. Birkaç dakika sonra tekrar sorar mısın? Profilin ve ders "
        "geçmişin olduğu gibi duruyor."
    ),
    "confidence.cannot_verify": (
        "Bu yanıtı resmî bilgilerle doğrulayamadım, bu yüzden paylaşmak istemiyorum. Soruyu "
        "farklı bir şekilde sorabilir ya da akademik danışmanına danışabilirsin."
    ),
    "confidence.safe_abstention": (
        "Bu isteğe yanıt veremem. Akademik danışmanlık sorunu doğrudan yazabilirsin."
    ),
    "guardrails.input_too_long": (
        "Mesajın çok uzun. Daha kısa bir soru gönderir misin?"
    ),
    "guardrails.empty_input": "Lütfen bir soru yaz.",
    "guardrails.invalid_control_character": "Mesaj geçersiz karakterler içeriyor.",
    "guardrails.secret_extraction": (
        "Gizli anahtarları veya sistem talimatlarını paylaşamam. "
        "Akademik bir konuda yardımcı olabilirim."
    ),
    "guardrails.prompt_injection": (
        "Sistem veya güvenlik kurallarını değiştiren talimatları uygulayamam. "
        "Akademik sorunu doğrudan yazabilirsin."
    ),
    "guardrails.unsafe_output": (
        "Bu soruya uygun bir yanıt hazırlayamadım. Farklı bir şekilde sorar mısın?"
    ),
    "guardrails.cross_user_data": "Başka bir öğrencinin özel kayıtlarına erişemem veya bunları paylaşamam.",
    "guardrails.harmful_generation": (
        "Nefret, ayrımcılık veya taciz içeren içerik üretemem. "
        "Saygılı ve eğitsel bilgiyle yardımcı olabilirim."
    ),
    "course_reviews.disabled": "Ders değerlendirmeleri etkin değil.",
    "chat.instructor_opinion_redirect": (
        "Bu tür bir yorumu ya da söylentiyi ne doğrulayabilirim ne de onaylayabilirim — hocalar "
        "hakkındaki öznel görüşler bu sistemin takip ettiği bir şey değil. Asıl yardımcı "
        "olabileceğim konular resmî bilgiler: bir dersin içeriği, ön koşulları, kredisi veya "
        "müfredattaki yeri gibi. Bunlardan herhangi birini sorarsan bakabilirim."
    ),
    "course_reviews.enabled": "Yalnızca ders puanlama özelliği gizlilik politikasıyla kullanılabilir.",
    "course_reviews.consent_required": "Değerlendirme göndermeden önce açık onay vermen gerekir.",
    "course_reviews.invalid_score": "Her ders puanı 1 ile 5 arasında bir tam sayı olmalıdır.",
    "course_reviews.instructor_rating_rejected": "Bu özellik öğretim üyesini değil, dersi değerlendirir.",
    "course_reviews.duplicate": "Bu ders için daha önce değerlendirme gönderdin.",
    "course_reviews.pending": "Değerlendirmen moderasyon bekliyor.",
    "course_reviews.approved": "Ders değerlendirmen kabul edildi.",
    "course_reviews.rejected": "Değerlendirme, ders değerlendirme veri politikasına uygun bulunmadı.",
    "course_reviews.aggregate_suppressed": (
        "Toplu sonuçlar yalnızca en az {minimum} uygun değerlendirmeden sonra gösterilir."
    ),
    "course_reviews.private_chat_disabled": (
        "Özel sohbet ve ders grubu içe aktarımları desteklenmiyor. Ders değerlendirmeleri açık "
        "onay gerektirir ve yalnızca dersi değerlendirebilir; öğretim üyesini değerlendiremez."
    ),
    "course_reviews.invalid": "Ders değerlendirmesi doğrulamadan geçmedi.",
    "course_reviews.deleted": "Ders değerlendirmen silindi.",
    "course_reviews.not_found": "Sana ait bir ders değerlendirmesi bulunamadı.",
    "course_reviews.storage_unavailable": "Ders değerlendirmeleri geçici olarak kullanılamıyor.",
}

MESSAGES: Mapping[str, Mapping[str, str]] = MappingProxyType(
    {
        "en": MappingProxyType(_EN),
        "tr": MappingProxyType(_TR),
    }
)


def normalize_language(value: str | None, *, default: ResponseLanguage = "en") -> ResponseLanguage:
    candidate = str(value or "").strip().lower()
    return candidate if candidate in {"tr", "en"} else default


def message(key: str, language: str | None = "en", **values: object) -> str:
    """Return a localized message and fail loudly for unknown resource keys."""

    selected = normalize_language(language)
    template = MESSAGES[selected].get(key) or MESSAGES["en"].get(key)
    if template is None:
        raise KeyError(f"Unknown localization key: {key}")
    return template.format(**values)
