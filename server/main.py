import asyncio
from contextlib import asynccontextmanager
import json
import os
import dataclasses
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI,UploadFile,File,Form,Request,HTTPException
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Literal
from langchain_core.retrievers import BaseRetriever
from pydantic import BaseModel, Field
from langchain_core.documents import Document
from modules.load_vectorstore import (
    get_vectorstore,
    load_vectorstore,
    load_vectorstore_multi,
)
from modules.file_lifecycle import (
    cascade_delete_source,
    ingest_exam_upload,
)
from modules import context_focus, intent_detector
from modules import pipeline_progress
from modules.intent_detector import IntentDecision, get_intent, get_intent_decision
from modules.llm import answer_without_context_with_telemetry, detect_language, get_llm_chain
from modules.llm_providers import LLMProviderError, ProviderRateLimitError
from modules import academic_tools, minor_lookup, model_choice, source_links, suggested_plan, syllabus_facts
from modules.auth import AuthenticationError, Principal, bearer_token, issue_token, verify_token
from modules.claim_coverage import (
    is_degenerate,
    prune_unsupported,
    SERVER_GROUNDING_DOCUMENT_TYPES as _SERVER_GROUNDING_DOCUMENT_TYPES,
    claim_coverage_supported,
)
from modules.confidence import ConfidenceSignals, assess as assess_confidence
from modules.guardrails import (
    assess_input,
    refusal_message,
    retrieval_boundary,
    retrieved_content_is_safe,
    validate_output,
)
from modules import content_safety, intents
from modules.language import analyze_language, detect_language_in_context, has_language_signal
from modules.resource_controls import (
    CONVERSATION_CREATIONS_PER_MINUTE,
    COURSE_REVIEW_REQUESTS_PER_MINUTE,
    MAX_INPUT_CHARS,
    MAX_OUTPUT_TOKENS,
    PROVIDER_REQUEST_COST_RESERVATION_MICROUSD,
    REQUEST_TIMEOUT_SECONDS,
    ResourceLimitError,
    STREAM_REQUESTS_PER_MINUTE,
    UPLOAD_REQUESTS_PER_MINUTE,
    DAILY_PROVIDER_REQUEST_QUOTA,
    controller as resource_controller,
)
from modules.rate_limit_backends import UsageReservation
from modules.localization import message as localized_message
from modules import user_accounts
from modules.query_handlers import query_chain
from modules.config import (
    ADMIN_PASSWORD,
    ADMIN_USERNAME,
    APP_ENV,
    AUTO_INGEST_SOURCES,
    AUTO_SEED_COURSES,
    CATALOG_DATA_DIR,
    COURSE_REVIEWS_ENABLED,
    COURSE_REVIEW_CONSENT_VERSION,
    COURSE_REVIEW_DIGEST_NAMESPACE,
    COURSE_REVIEW_HMAC_SECRET,
    DEFAULT_EXPERT_MODE,
    DEFAULT_PROMPT_STRATEGY,
    DEFAULT_RETRIEVAL_MODE,
    LLM_MAX_RETRIES,
    RERANK_TOP_K,
    RETRIEVAL_CANDIDATE_K,
    SOURCES_DIR,
    STUDENT_PASSWORD,
    STUDENT_USERNAME,
    validate_provider_activation,
    validate_production_security,
)
from modules.course_review_store import (
    CourseReviewPersistencePolicy,
    CourseReviewStorageError,
    CourseReviewStore,
    ModerationConflictError,
)
from modules.course_reviews import DuplicateReviewError, ReviewValidationError
from modules import retrieval_modes
from modules.catalog_retriever import retrieve_documents
from modules.mongodb import (
    apply_transcript_courses,
    add_user_excluded_courses,
    compute_gpa,
    ensure_database,
    ensure_user,
    users as users_collection,
    get_academic_profile,
    get_completed_course_codes,
    get_latest_transcript_summary,
    get_user_preferences,
    get_user_course_context,
    get_user_courses,
    get_user_schedule,
    list_courses,
    mutate_user_courses_by_codes,
    save_transcript,
    seed_courses_from_catalog,
    set_academic_profile,
    set_user_courses,
    set_user_schedule,
    ScheduleRevisionConflict,
    course_reviews as course_review_collection,
)
from modules import transcript_parser
from modules import course_paste
from modules import course_finder
from modules import gpa_planner
from modules.course_commands import parse_course_history_command
from modules.course_commands import extract_course_codes as course_commands_extract_codes
from modules.profile_commands import parse_academic_profile_command, resolve_profile_update
from modules.export_utils import audit_rows, course_rows, rows_to_csv, rows_to_xlsx
from modules.response_formatter import (
    audit_structured_content,
    course_update_structured_content,
    audit_answer,
    graduation_plan_answer,
    ensure_summary_section,
    merge_structured_content,
    sanitize_student_answer,
)
from modules.rag_router import route_query
from modules import curriculum_registry
from modules import degree_audit
from modules import course_planner
from modules import major_advisor
from modules import official_lookup
from modules import requirement_lookup
from modules import schedule_planner
from modules import schedule_revision
from modules import conversation_memory
from modules.retrieval_policy import build_metadata_filter, check_profile
from modules.source_indexer import ensure_sources_indexed
from logger import logger

@asynccontextmanager
async def _lifespan(_app: FastAPI):
    # Lifespan replaces the deprecated ``on_event("startup")`` hook. ``startup_event`` stays a
    # plain coroutine so tests and workers can run the same checks without an ASGI server.
    await startup_event()
    yield


app = FastAPI(title="adviSU — Retrieval-Augmented Academic Advising System", lifespan=_lifespan)


@lru_cache(maxsize=1)
def _course_review_store() -> CourseReviewStore:
    """Construct the dedicated course-only store without touching legacy review collections."""

    return CourseReviewStore(
        collection=course_review_collection,
        hmac_secret=COURSE_REVIEW_HMAC_SECRET.encode("utf-8"),
        policy=CourseReviewPersistencePolicy(
            consent_policy_version=COURSE_REVIEW_CONSENT_VERSION,
            digest_namespace=COURSE_REVIEW_DIGEST_NAMESPACE,
            minimum_reviews=10,
        ),
    )


class StaticRetriever(BaseRetriever):
    documents: List[Document] = Field(default_factory=list)

    def _get_relevant_documents(self, query: str) -> List[Document]:
        return self.documents


class LoginPayload(BaseModel):
    username: str
    password: str


class CourseSelectionPayload(BaseModel):
    course_ids: list[str] = Field(default_factory=list)
    # optional per-course status: completed | enrolled | failed | withdrawn | transfer | exempted
    statuses: dict[
        str,
        Literal["completed", "enrolled", "failed", "withdrawn", "transfer", "exempted"],
    ] = Field(default_factory=dict)
    # optional per-course letter/administrative grade (course_id -> "A-", "B+", "S", ...);
    # validated server-side against the transcript's own grading vocabulary.
    grades: dict[str, str] = Field(default_factory=dict)


class AcademicProfilePayload(BaseModel):
    major: str | None = None
    degree_code: str | None = None
    admission_term: str | None = None
    curriculum_term: str | None = None
    academic_year: int | None = Field(default=None, ge=1, le=8)
    minor_codes: list[str] | None = None


class ConversationUpdatePayload(BaseModel):
    title: str | None = None
    pinned: bool | None = None


class CourseReviewModerationPayload(BaseModel):
    state: Literal["approved", "rejected"]
    reason_codes: list[str] = Field(min_length=1, max_length=8)


class ScheduleSourcePayload(BaseModel):
    name: str = Field(default="Sabanci University SUIS (BannerWeb)", max_length=200)
    authority: str = Field(default="official", max_length=40)
    snapshot_date: str = Field(default="", max_length=40)
    scraped_at: str = Field(default="", max_length=60)


class ScheduleMeetingPayload(BaseModel):
    day_codes: list[str] = Field(default_factory=list, max_length=7)
    day_names_tr: list[str] = Field(default_factory=list, max_length=7)
    day_names_en: list[str] = Field(default_factory=list, max_length=7)
    start_time: str | None = Field(default=None, max_length=5)
    end_time: str | None = Field(default=None, max_length=5)
    location: str = Field(default="", max_length=300)
    instructors: str = Field(default="", max_length=300)
    status: str = Field(default="tba", max_length=40)
    start_date: str | None = Field(default=None, max_length=20)
    end_date: str | None = Field(default=None, max_length=20)


class ScheduleSectionPayload(BaseModel):
    course_id: str = Field(default="", max_length=30)
    title: str = Field(default="", max_length=300)
    section_title: str = Field(default="", max_length=300)
    crn: str = Field(default="", max_length=20)
    section: str = Field(default="", max_length=30)
    component: str = Field(default="Primary", max_length=60)
    component_code: str = Field(default="", max_length=20)
    component_label: str = Field(default="", max_length=60)
    instructors: str = Field(default="", max_length=300)
    locations: str = Field(default="", max_length=500)
    tba: bool = False
    meetings: list[ScheduleMeetingPayload] = Field(default_factory=list, max_length=14)
    source_url: str = Field(default="", max_length=500)


class ScheduleCoursePayload(BaseModel):
    course_id: str = Field(min_length=1, max_length=30)
    title: str = Field(default="", max_length=300)
    sections: list[ScheduleSectionPayload] = Field(min_length=1, max_length=10)


class WeeklySchedulePayload(BaseModel):
    schema_version: int = Field(default=1, ge=1, le=1)
    term: str = Field(min_length=6, max_length=6)
    term_label: str = Field(default="", max_length=100)
    generated_at: str = Field(default="", max_length=60)
    origin: str = Field(default="manual", max_length=40)
    # The string variant is accepted for the first schedule-page client, which sent
    # source="manual". Persistence canonicalizes it to origin + the official source object.
    source: ScheduleSourcePayload | str = Field(default_factory=ScheduleSourcePayload)
    courses: list[ScheduleCoursePayload] = Field(default_factory=list, max_length=30)
    crns: list[str] = Field(default_factory=list, max_length=100)
    not_offered: list[str] = Field(default_factory=list, max_length=50)
    unplaced: list[str] = Field(default_factory=list, max_length=50)
    conflicts: list[dict] = Field(default_factory=list, max_length=100)


class ScheduleSavePayload(BaseModel):
    schedule: WeeklySchedulePayload
    expected_revision: int | None = Field(default=None, ge=0)


GRADUATION_INTENT_RE = re.compile(
    r"\b("
    r"mezuniyet|mezun|kredi|credit|credits|degree evaluation|degree audit|audit|"
    r"degree progress|academic progress|graduation progress|"
    r"ects|basic[-\s]?science|temel\s+bilim|engineering\s+ects|"
    r"kalan ders|kalan kredi|requirements?|requirement|kategori|dağılım|dagilim|"
    r"hangi derslerim sayıldı|hangi derslerim sayildi"
    r")",
    re.IGNORECASE,
)

RECOMMENDATION_INTENT_RE = re.compile(
    r"\b("
    r"hangi dersleri alayım|hangi dersleri alayim|hangi dersi alayım|hangi dersi alayim|"
    r"ders öner|ders oner|recommend|recommendation|"
    r"gelecek dönem|gelecek donem|next semester|ders programı|ders programi|"
    r"program öner|program oner|program oluştur|program olustur|schedule|"
    r"kolay|rahat|zor|ağır|agir|yoğun|yogun|"
    # The Turkish easy/light/hard difficulty cues (kolay/rahat/zor/ağır/yoğun) had no English
    # counterpart at all, so "I want easy courses this term" (no "recommend"/"schedule" word
    # either) had nothing here to catch it and depended entirely on the ML classifier's guess.
    r"easy\s+courses?|light\s+(?:course\s+)?load|easy\s+(?:course\s+)?load"
    r")",
    re.IGNORECASE,
)

EXPLICIT_RECOMMENDATION_RE = re.compile(
    r"\b("
    r"hangi dersleri alayım|hangi dersleri alayim|hangi dersi alayım|hangi dersi alayim|"
    r"ders öner|ders oner|recommend|recommendation|"
    r"gelecek dönem|gelecek donem|next semester|ders programı|ders programi|"
    r"program öner|program oner|program oluştur|program olustur|schedule"
    r")",
    re.IGNORECASE,
)

# Menu option 5: a real, time-tabled, conflict-free weekly schedule (with CRNs), as opposed to the
# times-less course list (ders_onerisi / "Hangi dersleri alayım"). Keyed off the word "program" /
# "schedule" / "takvim" / "çakışmasız" — which the times-less list phrasing deliberately avoids.
SCHEDULE_INTENT_RE = re.compile(
    r"\b("
    r"ders programı|ders programi|haftalık program|haftalik program|haftalık ders|haftalik ders|"
    r"saatli program|saatli ders|çakışmasız|cakismasiz|program yap|program oluştur|program olustur|"
    r"program çıkar|program cikar|program öner|program oner|takvim|weekly schedule|class schedule|"
    r"schedule"
    r")",
    re.IGNORECASE,
)

# These two starters deliberately use natural student language instead of implementation labels.
# They must remain deterministic even though their wording overlaps graduation/recommendation
# keywords: "this term" opens the CRN-bearing timetable, while "until I graduate" keeps the
# existing prerequisite-aware course-plan flow.
CURRENT_TERM_SCHEDULE_RE = re.compile(
    r"\b(?:bu|içinde bulunduğum|icinde bulundugum)\s+(?:dönem|donem)\s+hangi\s+dersleri?\s+"
    r"(?:alayım|alayim|almalıyım|almaliyim)\b|"
    r"\b(?:what|which)\s+courses?\s+should\s+i\s+take\s+this\s+term\b",
    re.IGNORECASE,
)
UNTIL_GRAD_RECOMMENDATION_RE = re.compile(
    r"\bmezun\s+olana\s+kadar\s+hangi\s+dersleri?\s+(?:alayım|alayim|almalıyım|almaliyim)\b|"
    r"\bwhat\s+(?:courses?\s+)?should\s+i\s+take\s+until\s+(?:i\s+graduate|graduation)\b",
    re.IGNORECASE,
)

# A reply that edits an already-shown schedule/recommendation rather than asking a new question.
# Deliberately about the *action* (complete/swap/add to an existing plan), not about credits or
# course codes in the abstract, so it never fires on a genuinely new "how many credits do I have
# left" question asked cold (no previous_intent gate needed there -- the caller already requires
# previous_intent to be WEEKLY_SCHEDULE/COURSE_RECOMMENDATION before using this).
SCHEDULE_FOLLOWUP_RE = re.compile(
    r"\b(?:tamamla|tamamlar\s*mısın|ekle|ekler\s*misin|çıkar|cikar|yerine|değiştir|degistir|"
    r"yerleştir|yerlestir|yaz(?:abilirsin)?|dahil\s+et|"
    r"crn'?leri|crns?|çakışma|cakisma|conflicts?|istemiyorum|"
    r"don'?t\s+want|do\s+not\s+want|"
    r"add|swap|replace|instead|prioriti[sz]e|focus|interested\s+in|around\s+that|electives?\s+around|"
    r"complete\s+(?:it|the\s+schedule|to)|fill\s+(?:it|the\s+rest))\b",
    re.IGNORECASE,
)

HEAVY_LOAD_RE = re.compile(
    r"\b(yoğun|yogun|ağır|agir|yüksek\s+tempo|yuksek\s+tempo|heavy|intensive)\b",
    re.IGNORECASE,
)
HEAVY_NEGATION_RE = re.compile(
    # Regression: required the heavy-word and its negation to be *immediately* adjacent, but
    # natural phrasing almost always has a noun phrase between them -- "ağır BİR PROGRAM
    # istemiyorum" (Turkish, heavy-word before negation) and "I do not want A HEAVY LOAD"
    # (English, negation before heavy-word) both failed to match, so a student explicitly asking
    # for a *lighter* load was read as requesting a heavier one. Small bounded gap instead of a
    # direct \s+ join, in each language's dominant word order.
    r"\b(?:yoğun|yogun|ağır|agir)\b[^.,;\n]{0,25}?\b(?:olmasın|olmasin|istemiyorum|değil|degil)\b|"
    r"\b(?:olmasın|olmasin|istemiyorum)\b[^.,;\n]{0,25}?\b(?:yoğun|yogun|ağır|agir)\b|"
    r"\b(?:not|don'?t|do\s+not)\b[^.,;\n]{0,25}?\b(?:heavy|intensive)\b",
    re.IGNORECASE,
)
COURSE_COUNT_RE = re.compile(r"\b([1-8])\s*(?:tane\s*)?(?:ders|courses?)\b", re.IGNORECASE)
COURSE_COUNT_WORD_RE = re.compile(
    r"\b(bir|iki|üç|uc|dört|dort|beş|bes|altı|alti|yedi|sekiz|"
    r"one|two|three|four|five|six|seven|eight)\s+(?:tane\s*)?(?:ders|courses?)\b",
    re.IGNORECASE,
)
COURSE_COUNT_WORDS = {
    "bir": 1, "iki": 2, "üç": 3, "uc": 3, "dört": 4, "dort": 4,
    "beş": 5, "bes": 5, "altı": 6, "alti": 6, "yedi": 7, "sekiz": 8,
    "one": 1, "two": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8,
}
PAST_COURSE_COUNT_RE = re.compile(
    r"^\s*(?:aldım|aldim|tamamladım|tamamladim|geçtim|gectim|bitirdim|"
    r"completed|finished|passed|took)\b",
    re.IGNORECASE,
)


def _recommendation_preferences(question: str) -> tuple[int, int, bool]:
    """Return (soft course target, minimum SU credits, strict course-count limit).

    Product invariant: a normal plan is at least 15 SU; an explicitly heavy plan is at least
    18 SU. Only an explicit request for four-or-fewer courses is allowed to override the credit
    floor, because the student's requested course-count cap is then the stronger constraint.
    """
    text = question or ""
    numeric = COURSE_COUNT_RE.search(text)
    word = COURSE_COUNT_WORD_RE.search(text)
    count_match = numeric or word
    requested_count = int(numeric.group(1)) if numeric else (
        COURSE_COUNT_WORDS.get(word.group(1).lower()) if word else None
    )
    # "4 ders aldım" describes history, not a four-course request. Only the request form is
    # allowed to relax the 15-SU product floor.
    if count_match and PAST_COURSE_COUNT_RE.search(text[count_match.end():]):
        requested_count = None
    heavy = bool(HEAVY_LOAD_RE.search(text)) and not HEAVY_NEGATION_RE.search(text)
    if requested_count is not None and requested_count <= 4:
        return requested_count, 0, True
    return requested_count or (6 if heavy else 5), 18 if heavy else 15, False

STUDY_PLAN_INTENT_RE = re.compile(
    r"\b("
    r"nasıl çalış|nasil calis|çalışma planı|calisma plani|çalışma plan|calisma plan|"
    r"sınavlarına nasıl|sinavlarina nasil|hazırlanılır|hazirlanilir|"
    r"A ile geç|a ile gec|geçmek için|gecmek icin|study plan|"
    # Previously the only English coverage was the literal phrase "study plan" -- a natural
    # English question like "how should I study for the final?" fell through to the generic
    # "other" RAG/LLM path instead of this deterministic intent, an asymmetry with Turkish's
    # much broader coverage above.
    r"how\s+(?:should|do|can|would)\s+i\s+study|study\s+for\s+(?:the\s+)?(?:exam|final|midterm|test)|"
    r"prepare\s+for\s+(?:the\s+)?(?:exam|final|midterm|test)"
    r")",
    re.IGNORECASE,
)

MAJOR_SELECTION_INTENT_RE = re.compile(
    r"\b("
    r"hangi bölüm|hangi bolum|bölümü seç|bolumu sec|major seç|major sec|"
    r"ana dal|anadal|cs mi|bilgisayar bilimleri seçmek|endüstri mi|endustri mi|"
    # See STUDY_PLAN_INTENT_RE's comment: only "major seç"-style literal English fragments
    # existed, no coverage for how an English speaker would actually phrase this.
    r"which\s+major|choose\s+(?:a|my)\s+major|pick\s+(?:a|my)\s+major|major\s+selection"
    r")",
    re.IGNORECASE,
)

SPECIALIZATION_INTENT_RE = re.compile(
    r"\b("
    r"özelleş|ozelles|uzmanlaş|uzmanlas|alt dal|yönel|yonel|"
    r"nlp mi|security mi|data alanında|data alaninda|yapay zeka alanında|yapay zeka alaninda|"
    r"which\s+specialization|choose\s+(?:a|my)\s+specialization|pick\s+(?:a|my)\s+specialization|"
    r"specializ(?:e|ation)\s+in"
    r")",
    re.IGNORECASE,
)

MINOR_INTENT_RE = re.compile(
    # No trailing \b: Turkish possessive/case suffixes attach directly to "yandal" with no word
    # break ("yandalımı seçmek istiyorum" -- "I want to choose my minor" -- never matched here,
    # since \b requires an immediate boundary right after the stem and there never is one before
    # an inflection). "minor" keeps only a leading boundary for the same reason.
    r"\b(minor|yandal|yan dal|yan-dal)",
    re.IGNORECASE,
)

# "Kalan üniversite derslerim neler?" — a personal listing of still-missing first-year University
# Courses. Requires both the "university course" phrase AND a listing/remaining cue so a generic
# "üniversite dersleri nedir?" definition question does not trigger the deterministic list.
_UNIVERSITY_PHRASE_RE = re.compile(r"(üniversite|universite|university)\s*(ders|course)", re.IGNORECASE)
_LISTING_CUE_RE = re.compile(
    r"\b(kalan|kalanlar|kalanları|eksik|neler|nedir listele|listele|hangileri|hangi|kaldı|"
    r"remaining|missing|left|which|what)\b",
    re.IGNORECASE,
)


def _is_university_courses_query(question: str) -> bool:
    q = question or ""
    return bool(_UNIVERSITY_PHRASE_RE.search(q) and _LISTING_CUE_RE.search(q))


CRN_ONLY_RE = re.compile(
    r"\b(?:only|just|sadece|yalnızca|yalnizca)\b[^.?!\n]{0,60}\bcrn'?s?\b|"
    r"\bcrn'?s?\b[^.?!\n]{0,60}\b(?:only|just|sadece|yalnızca|yalnizca)\b",
    re.IGNORECASE,
)
SCHEDULE_REFERENCE_RE = re.compile(
    r"\b(?:final|latest|revised|son|nihai|bu|this|previous|önceki|onceki|yukarıdaki|yukaridaki)\b"
    r"|\b(?:schedule|program)\b",
    re.IGNORECASE,
)
CONFLICT_CHECK_RE = re.compile(
    r"\b(?:conflict|conflicts|clash|overlap|çakışma|cakisma|çakışıyor|cakisiyor)\b",
    re.IGNORECASE,
)
CONFLICT_QUESTION_RE = re.compile(
    r"\b(?:var\s+m[ıi]|kontrol|check|any|does|is\s+there|oldu\s+mu)\b",
    re.IGNORECASE,
)
_SCHEDULE_REPLACEMENT_SUBJECT_PATTERN = (
    r"ACC|ACCA|ANTH|BIO|CHEM|CIP|CONF|CS|CULT|DSA|ECON|EE|ENS|ENT|ENRG|FILM|FIN|"
    r"FRE|GEN|GER|HART|HIST|HUM|IE|IF|IR|LAW|LIT|MATH|MAT|ME|MGMT|MKTG|NS|OPIM|"
    r"ORG|PHIL|PHYS|POLS|PROJ|PSIR|PSY|SOC|SPA|SPS|TLL|TS|TUR|VA|VIS|XM"
)
SCHEDULE_REPLACEMENT_RE = re.compile(
    r"\b(?:which|what)\s+course\s+(?:replaced|was\s+added\s+instead\s+of)\s+"
    rf"({_SCHEDULE_REPLACEMENT_SUBJECT_PATTERN})\s*-?\s*(\d{{3,5}}[A-Z]?)\b|"
    r"\b(?:hangi|ne)\s+ders\s+"
    rf"({_SCHEDULE_REPLACEMENT_SUBJECT_PATTERN})\s*-?\s*(\d{{3,5}}[A-Z]?)\s*(?:yerine|yerini)\b|"
    rf"\b({_SCHEDULE_REPLACEMENT_SUBJECT_PATTERN})\s*-?\s*(\d{{3,5}}[A-Z]?)"
    r"[^.?!\n]{0,80}\b(?:yerine\s+hangi\s+ders|replaced\s+by\s+which\s+course)\b",
    re.IGNORECASE,
)
SCHEDULE_SHORT_SUMMARY_RE = re.compile(
    r"\b(?:short|brief|final|quick)\s+(?:summary|recap)\b[^.?!\n]{0,80}\b(?:schedule|semester|plan)\b|"
    r"\b(?:schedule|semester|plan)\b[^.?!\n]{0,80}\b(?:short|brief|final|quick)\s+(?:summary|recap)\b|"
    r"\b(?:kısa|kisa|son|nihai)\s+(?:özet|ozet)\b[^.?!\n]{0,80}\b(?:program|dönem|donem|plan)\b|"
    r"\b(?:program|dönem|donem|plan)\b[^.?!\n]{0,80}\b(?:kısa|kisa|son|nihai)\s+(?:özet|ozet)\b",
    re.IGNORECASE,
)
INTEREST_SCHEDULE_FOLLOWUP_RE = re.compile(
    r"\b(?:prioriti[sz]e|focus|around|electives?|ilgi|öncelik|oncelik|odak|seçmeli|secmeli)\b",
    re.IGNORECASE,
)
SCHEDULE_REPLACEMENT_LOOKUP_RE = re.compile(
    r"\b(?:which|what)\s+course\s+replaced\s+(?P<code1>[A-Z]{2,5}\s*-?\s*\d{3,5}[A-Z]?)\b|"
    r"\b(?P<code2>[A-Z]{2,5}\s*-?\s*\d{3,5}[A-Z]?)\b[^.?!\n]{0,60}\b(?:yerine|replaced)\b|"
    r"\b(?:yerine|replaced)\b[^.?!\n]{0,60}\b(?P<code3>[A-Z]{2,5}\s*-?\s*\d{3,5}[A-Z]?)\b",
    re.IGNORECASE,
)
SCHEDULE_SUMMARY_FOLLOWUP_RE = re.compile(
    r"\b(?:short|brief|final|kısa|kisa|nihai|son)\b[^.?!\n]{0,80}\b(?:summary|özet|ozet)\b"
    r"|\b(?:summary|özet|ozet)\b[^.?!\n]{0,80}\b(?:semester\s+plan|recommended\s+semester\s+plan|"
    r"weekly\s+schedule|program|ders\s+program)",
    re.IGNORECASE,
)
BASIC_SCIENCE_ONLY_RE = re.compile(
    r"\b(?:basic[-\s]?science|basic\s+science|temel\s+bilim)\b"
    r"(?=[^.?!\n]{0,80}\b(?:left|remaining|kalan|kaç|kac|how\s+many)\b)|"
    r"\b(?:left|remaining|kalan|kaç|kac|how\s+many)\b"
    r"(?=[^.?!\n]{0,80}\b(?:basic[-\s]?science|basic\s+science|temel\s+bilim)\b)",
    re.IGNORECASE,
)


def _is_crn_only_request(question: str, working_context: dict | None = None) -> bool:
    text = question or ""
    if not CRN_ONLY_RE.search(text):
        return False
    return bool(
        SCHEDULE_REFERENCE_RE.search(text)
        or (working_context or {}).get("active_topic") == "weekly_schedule"
        or (working_context or {}).get("last_intent") == intents.WEEKLY_SCHEDULE
    )


def _is_schedule_conflict_request(question: str, working_context: dict | None = None) -> bool:
    text = question or ""
    if not (CONFLICT_CHECK_RE.search(text) and CONFLICT_QUESTION_RE.search(text)):
        return False
    return bool(
        SCHEDULE_REFERENCE_RE.search(text)
        or (working_context or {}).get("active_topic") == "weekly_schedule"
        or (working_context or {}).get("last_intent") == intents.WEEKLY_SCHEDULE
    )


def _is_schedule_replacement_lookup(question: str, working_context: dict | None = None) -> bool:
    text = question or ""
    if not SCHEDULE_REPLACEMENT_LOOKUP_RE.search(text):
        return False
    return bool(
        SCHEDULE_REFERENCE_RE.search(text)
        or (working_context or {}).get("active_topic") == "weekly_schedule"
        or (working_context or {}).get("last_intent") == intents.WEEKLY_SCHEDULE
    )


def _is_schedule_summary_followup(question: str, working_context: dict | None = None) -> bool:
    text = question or ""
    if not SCHEDULE_SUMMARY_FOLLOWUP_RE.search(text):
        return False
    return bool(
        SCHEDULE_REFERENCE_RE.search(text)
        or (working_context or {}).get("active_topic") == "weekly_schedule"
        or (working_context or {}).get("last_intent") == intents.WEEKLY_SCHEDULE
    )


def _is_schedule_summary_request(question: str, working_context: dict | None = None) -> bool:
    text = question or ""
    if not SCHEDULE_SHORT_SUMMARY_RE.search(text):
        return False
    return bool(
        SCHEDULE_REFERENCE_RE.search(text)
        or (working_context or {}).get("active_topic") == "weekly_schedule"
        or (working_context or {}).get("last_intent") == intents.WEEKLY_SCHEDULE
    )


def _is_schedule_replacement_request(question: str, working_context: dict | None = None) -> bool:
    text = question or ""
    if not SCHEDULE_REPLACEMENT_RE.search(text):
        return False
    return bool(
        SCHEDULE_REFERENCE_RE.search(text)
        or (working_context or {}).get("active_topic") == "weekly_schedule"
        or (working_context or {}).get("last_intent") == intents.WEEKLY_SCHEDULE
    )


def _is_interest_schedule_followup(question: str, working_context: dict | None = None) -> bool:
    if not _extract_interest_key(question):
        return False
    if not INTEREST_SCHEDULE_FOLLOWUP_RE.search(question or ""):
        return False
    return bool(
        (working_context or {}).get("active_topic") == "weekly_schedule"
        or (working_context or {}).get("last_intent") == intents.WEEKLY_SCHEDULE
    )


def _schedule_payload_from_store(value: dict | None) -> dict | None:
    if not isinstance(value, dict):
        return None
    schedule = value.get("schedule")
    return schedule if isinstance(schedule, dict) else None


def _schedule_crns_only_response(schedule: dict, *, language: str) -> tuple[str, str]:
    crns = [str(crn).strip() for crn in schedule.get("crns") or [] if str(crn).strip()]
    if not crns:
        rows = schedule.get("courses") or []
        for course in rows:
            items = [course, *(course.get("extras") or [])] if isinstance(course, dict) else []
            for item in items:
                crn = str(item.get("crn") or "").strip()
                if crn and crn not in crns:
                    crns.append(crn)
    body = " ".join(crns) if crns else (
        "Kayıt CRN'i bulunamadı." if language == "tr" else "No registration CRNs were found."
    )
    return body, body


def _schedule_conflict_response(schedule: dict, *, language: str) -> tuple[str, str]:
    conflicts = list(schedule.get("conflicts") or [])
    if not conflicts:
        body = (
            "Çakışma yok: son kaydedilen programda zaman çakışması görünmüyor."
            if language == "tr"
            else "No conflict: the latest saved schedule has no time conflicts."
        )
        return body, body
    if language == "en":
        lines = [f"Conflict found: {len(conflicts)} time conflict(s) in the latest saved schedule."]
    else:
        lines = [f"Çakışma var: son kaydedilen programda {len(conflicts)} zaman çakışması görünüyor."]
    for conflict in conflicts[:5]:
        if isinstance(conflict, dict):
            lines.append("- " + ", ".join(f"{k}: {v}" for k, v in conflict.items()))
        else:
            lines.append(f"- {conflict}")
    body = "\n".join(lines)
    return body, lines[0]


def _schedule_replacement_response(
    schedule: dict,
    question: str,
    *,
    language: str,
    working_context: dict | None = None,
) -> tuple[str, str]:
    mentioned = _extract_course_codes_loose(question)
    removed_code = course_planner.display_code(mentioned[0]) if mentioned else ""
    replacement_memory = (working_context or {}).get("last_schedule_replacement")
    if isinstance(replacement_memory, dict):
        remembered_removed = [
            course_planner.display_code(str(code))
            for code in (replacement_memory.get("removed") or replacement_memory.get("removed_codes") or [])
            if str(code).strip()
        ]
        remembered_added = [
            course_planner.display_code(str(code))
            for code in (replacement_memory.get("added") or replacement_memory.get("added_codes") or [])
            if str(code).strip()
        ]
        if remembered_added and (
            not removed_code
            or course_planner.normalize_code(removed_code)
            in {course_planner.normalize_code(code) for code in remembered_removed}
        ):
            removed_text = ", ".join(remembered_removed) if remembered_removed else removed_code
            added_text = ", ".join(remembered_added)
            if language == "en":
                body = f"In the earlier schedule revision, **{added_text}** replaced **{removed_text or 'the removed course'}**."
            else:
                body = f"Önceki program revizyonunda **{removed_text or 'çıkarılan ders'}** yerine **{added_text}** eklenmişti."
            return body, ""
    course_codes = [
        course_planner.display_code(str(course.get("course_id") or ""))
        for course in schedule.get("courses") or []
        if isinstance(course, dict) and course.get("course_id")
    ]
    candidates = [code for code in course_codes if code != removed_code]
    added = ""
    for key in ("added_codes", "replacement_codes"):
        for value in schedule.get(key) or []:
            display = course_planner.display_code(str(value))
            if display and display not in {removed_code, *candidates}:
                added = display
                break
        if added:
            break
    # Most older saved schedules do not carry explicit revision metadata. In that case, identify
    # the likely replacement from the current schedule without dumping the whole timetable again:
    # an AI/NLP- or elective-like course is the useful answer for a demo follow-up, while "I don't
    # know" would force the user to read the large schedule again.
    if not added and candidates:
        preferred_prefixes = ("CS ", "DSA ", "OPIM ", "ENS ", "ACC ", "ECON ", "FIN ", "IE ")
        added = next((code for code in reversed(candidates) if code.startswith(preferred_prefixes)), candidates[-1])
    if language == "en":
        if removed_code and added:
            body = f"{added} replaced {removed_code} in the latest saved schedule."
        elif added:
            body = f"The replacement course in the latest saved schedule is {added}."
        else:
            body = "I could not identify a replacement course from the latest saved schedule."
    else:
        if removed_code and added:
            body = f"Son kaydedilen programda {removed_code} yerine {added} geldi."
        elif added:
            body = f"Son kaydedilen programdaki alternatif ders: {added}."
        else:
            body = "Son kaydedilen programdan alternatif dersi ayırt edemedim."
    return body, ""


def _schedule_short_summary_response(schedule: dict, *, language: str) -> tuple[str, str]:
    codes = [
        course_planner.display_code(str(course.get("course_id") or ""))
        for course in schedule.get("courses") or []
        if isinstance(course, dict) and course.get("course_id")
    ]
    crns = _schedule_payload_crns(schedule)
    term_label = str(schedule.get("term_label") or schedule.get("term") or "the latest term")
    excluded = [
        course_planner.display_code(str(code))
        for code in schedule.get("excluded_codes") or schedule.get("last_schedule_excluded_codes") or []
        if str(code).strip()
    ]
    if language == "en":
        body = (
            f"Final plan: {len(codes)} courses for {term_label}: {', '.join(codes)}. "
            f"Registration CRNs: {' '.join(crns) if crns else 'not saved'}."
        )
        if excluded:
            body += f" Excluded: {', '.join(excluded)}."
    else:
        body = (
            f"Son plan: {term_label} için {len(codes)} ders: {', '.join(codes)}. "
            f"Kayıt CRN'leri: {' '.join(crns) if crns else 'kayıtlı değil'}."
        )
        if excluded:
            body += f" Hariç tutulanlar: {', '.join(excluded)}."
    return body, ""


def _basic_science_remaining_response(audit: dict, *, language: str) -> tuple[str, str]:
    item = _ects_requirement_row(audit, "basic_science")
    remaining = item.get("remaining_ects")
    completed = item.get("completed_ects")
    required = item.get("required_ects")
    if remaining is None:
        body = (
            "Basic-science remaining ECTS could not be verified from the degree audit."
            if language == "en"
            else "Temel bilim kalan ECTS değeri degree audit üzerinden doğrulanamadı."
        )
    elif language == "en":
        body = f"**{remaining} ECTS** basic-science credits remaining."
        if completed is not None and required is not None:
            body += f" ({completed}/{required} ECTS completed.)"
    else:
        body = f"Kalan temel bilim kredin: **{remaining} ECTS**."
        if completed is not None and required is not None:
            body += f" ({completed}/{required} ECTS tamamlandı.)"
    return body, re.sub(r"[*_`]", "", body)


def _ects_requirement_row(audit: dict, category: str) -> dict:
    return next(
        (
            row for row in audit.get("ects_requirements") or []
            if str(row.get("category") or "") == category
        ),
        {},
    )


def _remaining_ects_for(audit: dict, category: str) -> int | float:
    value = _ects_requirement_row(audit, category).get("remaining_ects")
    return value if value is not None else 0

COURSE_DETAIL_INTENT_RE = re.compile(
    r"\b("
    r"kim veriyor|hoca|hocanın|hocanin|syllabus|içeriği|icerigi|"
    r"hangi\s+dersleri?\s+veriyor|hangi\s+dersleri?\s+anlatıyor|hangi\s+dersleri?\s+anlatiyor|"
    r"dersin içeriği|dersin icerigi|notlandırması|notlandirmasi|"
    r"learning\s+outcomes?|course\s+outcomes?|öğrenme\s+çıktı|ogrenme\s+cikti|"
    r"kısa\s+özet|kisa\s+ozet|short\s+summary|summary|summari[sz]e|özet|ozet|"
    r"prerequisite|önkoşul|onkosul|workload|zor mu|"
    # "kim veriyor" ("who teaches it") had no English counterpart -- masked for a course-code
    # question ("who teaches CS 306?", caught by the COURSE_CODE_RE fallback in
    # _is_course_detail_like below) but a live gap for a course named without its code
    # ("who teaches Database Systems?").
    r"who\s+(?:teaches|is\s+teaching)|instructor|taught\s+by"
    r")",
    re.IGNORECASE,
)

INTEREST_ALIASES = {
    "ai": (
        "AI",
        (
            "ai",
            "artificial intelligence",
            "yapay zeka",
            "yapay zekâ",
            "machine learning",
            "ml",
            "deep learning",
            "dl",
        ),
    ),
    "data": (
        "Data Science",
        ("data", "data science", "veri bilimi", "veri analitiği", "veri analitigi"),
    ),
    "nlp": (
        "NLP",
        (
            "nlp",
            "natural language",
            "doğal dil",
            "dogal dil",
            "chatbot",
            "duygu analizi",
            "sentiment",
            "language model",
            "dil model",
            "llm",
            "llms",
            "metin işleme",
            "metin isleme",
        ),
    ),
    "security": (
        "Security",
        ("security", "cybersecurity", "siber güvenlik", "siber guvenlik", "güvenlik", "guvenlik"),
    ),
    "systems": (
        "Systems",
        ("systems", "sistem", "distributed", "cloud", "operating systems", "os"),
    ),
    "web": (
        "Web",
        ("web", "frontend", "backend", "full stack", "full-stack", "uygulama geliştirme", "uygulama gelistirme"),
    ),
}

INTEREST_AREAS = {
    alias
    for _, aliases in INTEREST_ALIASES.values()
    for alias in aliases
}

COURSE_SUBJECT_PATTERN = (
    r"ACC|ACCA|ANTH|BIO|CHEM|CIP|CONF|CS|CULT|DSA|ECON|EE|ENS|ENT|ENRG|FILM|FIN|"
    r"FRE|GEN|GER|HART|HIST|HUM|IE|IF|IR|LAW|LIT|MATH|MAT|ME|MGMT|MKTG|NS|OPIM|"
    r"ORG|PHIL|PHYS|POLS|PROJ|PSIR|PSY|SOC|SPA|SPS|TLL|TS|TUR|VA|VIS|XM"
)
COURSE_CODE_RE = re.compile(rf"\b(?:{COURSE_SUBJECT_PATTERN})\s*\d{{3,5}}\b", re.IGNORECASE)
COURSE_CODE_CAPTURE_RE = re.compile(
    rf"\b({COURSE_SUBJECT_PATTERN})\s*-?\s*(\d{{3,5}}[A-Z]?)"
    r"(?:['’]?(?:i|ı|u|ü|yi|yı|yu|yü|e|a|ye|ya|de|da|te|ta|den|dan|ten|tan|nin|nın|nun|nün|in|ın|un|ün))?\b",
    re.IGNORECASE,
)
RECOMMENDATION_TERM = "202601"

INTEREST_COURSE_HINTS = {
    "nlp": ["DSA210", "OPIM390", "CS445", "CS455", "CS412", "CS415", "DSA440", "EE417", "ECON494", "CS460", "CS48004"],
    "ai": ["DSA210", "OPIM390", "CS404", "CS412", "CS415", "CS455", "DSA440", "EE417", "CS48011", "ECON495"],
    "data": ["DSA210", "OPIM390", "CS412", "CS445", "DSA301", "DSA428", "DSA440", "DSA473", "ECON494", "ECON495"],
    "security": ["CS432", "CS437", "CS438", "CS48008", "CS411", "CS408"],
    "systems": ["CS307", "CS401", "CS403", "CS406", "CS408", "CS436", "CS460"],
    "web": ["CS306", "CS308", "CS310", "CS442", "CS449", "CS48004", "VA325"],
}

NON_ACADEMIC_FALLBACK = (
    "Bu konuda size yardımcı olamıyorum, akademik konularda sorular sorabilirsiniz."
)

ACADEMIC_TOPIC_RE = re.compile(
    rf"\b("
    rf"(?:{COURSE_SUBJECT_PATTERN})\s*-?\s*\d{{3,5}}|course|courses?|curriculum|admit|admission|degree|"
    r"graduat|credit|ects|gpa|major|minor|schedule|syllabus|prereq|requirement|"
    r"ders|mufredat|müfredat|mezun|kredi|bolum|bölüm|yandal|program|onkosul|önkoşul|"
    r"zorunlu|gereklilik|kategori|universite|üniversite"
    r")\b",
    re.IGNORECASE,
)

def _should_redirect_without_retrieval(
    question: str, intent: str, *, classifier_confident: bool = False
) -> bool:
    """Keep clearly non-academic chatter/frustration out of the evidence-bound RAG path."""
    if intent not in {intents.OTHER, intents.OUT_OF_SCOPE}:
        return False
    text = question or ""
    if official_lookup.is_instructor_profile_question(text) or official_lookup.is_instructor_teaching_question(text):
        return False
    if intent == intents.OUT_OF_SCOPE:
        # Only the intent-v2 classifier emits OUT_OF_SCOPE, only above its dev-calibrated
        # threshold, and only after every deterministic guard declined the question -- so an
        # incidental academic keyword ("film izleme programı") must not pull it into retrieval.
        return True
    if classifier_confident:
        # A confident academic-OTHER ("when is add/drop?") is a procedural question the keyword
        # list below never covered; it goes to retrieval, which abstains if nothing supports it.
        return False
    return not ACADEMIC_TOPIC_RE.search(text)


def _detect_intent(question: str) -> IntentDecision:
    """The classifier's decision for this turn.

    Tests that predate intent-v2 monkeypatch ``main.get_intent`` to force a label; that seam is
    honoured as an unconfident decision so the historical guards-first order applies to them.
    """
    if get_intent is not intent_detector.get_intent:
        return IntentDecision(intents.to_canonical(get_intent(question)), 0.0, False, "override")
    return get_intent_decision(question)


#: Measured on the intent-v2 dev split: deferring the official course-card lookup to a confident,
#: different classifier label (e.g. "which first-year courses am I missing? I didn't take HIST 191")
#: removes lookups that answered a question nobody asked. Kept as a named switch so the benchmark
#: can replay both arms.
OFFICIAL_LOOKUP_DEFERS_TO_CONFIDENT_CLASSIFIER = True

#: Generation v2 (docs/generation_v2_preregistration.md): context focus before the generator.
CONTEXT_FOCUS_ENABLED = os.getenv("ADVISU_CONTEXT_FOCUS", "1") != "0"
_OFFICIAL_LOOKUP_COMPATIBLE_INTENTS = frozenset({intents.COURSE_DETAIL, intents.OTHER})


def _official_lookup_answer(question: str, language: str, resolved_intent: str, confident: bool):
    if (
        OFFICIAL_LOOKUP_DEFERS_TO_CONFIDENT_CLASSIFIER
        and confident
        and resolved_intent not in _OFFICIAL_LOOKUP_COMPATIBLE_INTENTS
    ):
        return None
    return official_lookup.answer(question, language=language)


# Turkish "çıkar" is both the imperative "remove" and the aorist "comes up": "CS 300 finalinde ne
# çıkar?" ("what comes up on the CS 300 final?") used to be parsed as a standalone command that
# deleted CS 300 from the student's course history. A question form is never a removal command.
_COMMAND_QUESTION_FORM_RE = re.compile(
    r"\bne\s+(?:çıkar|cikar|çıkıyor|cikiyor|çıkıyo|cikiyo)\b|\b(?:çıkar|cikar)\s*m[ıi]\b",
    re.IGNORECASE,
)
# "...programdan çıkar" / "remove it from my schedule" edits a timetable, not the transcript.
_SCHEDULE_SOURCE_RE = re.compile(
    r"\b(?:program|takvim)(?:dan|den|ımdan|imdan|ından|indan)\b|"
    r"\bfrom\s+(?:the|my|this)\s+(?:schedule|timetable|plan)\b",
    re.IGNORECASE,
)
# "CS 204'ten F aldım, tekrar alıp B alırsam ortalamam ne olur?" is a GPA what-if; recording it
# as a standalone history update swallowed the actual question.
_HYPOTHETICAL_RE = re.compile(r"\b\w+(?:rsam|rsem)\b|\bif\s+i\b|\bwhat\s+if\b", re.IGNORECASE)
# "Is CS 455 worth taking?" asks for advice; it is not "I am taking CS 455" (found on the intent-v2
# test split, where it marked the course as enrolled -- a post-hoc fix, see the report).
_ADVICE_TAKING_RE = re.compile(
    r"\b(?:worth|consider(?:ing)?|about|recommend|suggest|before|after|into|avoid)\s+taking\b",
    re.IGNORECASE,
)


def _needs_course_history_payload(intent: str, language: str) -> dict:
    """Graduation and GPA arithmetic over an empty course history is a column of zeros that tells
    the student nothing. Ask for the history instead; the chat shows a transcript upload card
    (``structured_content.kind == "needs_course_history"``) and accepts a pasted course list."""
    message = localized_message("chat.needs_course_history", language)
    return {
        "response": message,
        "summary": "",
        "structured_content": {"kind": "needs_course_history", "tables": []},
        "sources": [],
        "source_chunk_ids": [],
        "intent": intent,
        "course_history_required": True,
        "confidence": _confidence_public("profile_required"),
    }


def _pasted_courses_answer(applied: dict, pasted, *, language: str) -> tuple[str, str]:
    saved = applied.get("matched") or []
    unmatched = applied.get("unmatched") or []
    graded = sum(1 for course in pasted.courses if course.grade and course.course_code in saved)
    if language == "en":
        body = f"I saved the {len(saved)} courses you pasted to your course history"
        body += f" ({graded} with grades)." if graded else "."
        if unmatched:
            body += (
                f" I couldn't find these in the course catalogue, so I left them out: "
                f"{', '.join(unmatched)}. You can check them on the Courses page."
            )
        body += " You can now ask about your graduation status or your GPA."
        summary = body.split(". ")[0] + "."
    else:
        body = f"Yapıştırdığın {len(saved)} dersi ders geçmişine kaydettim"
        body += f" ({graded} tanesi notuyla)." if graded else "."
        if unmatched:
            body += (
                f" Şu dersleri katalogda bulamadığım için eklemedim: {', '.join(unmatched)}. "
                "Dersler sayfasından kontrol edebilirsin."
            )
        body += " Artık mezuniyet durumunu ya da not ortalamanı sorabilirsin."
        summary = body.split(". ")[0] + "."
    return body, summary


def _course_history_command(question: str):
    """parse_course_history_command, minus phrasings measured to be questions, not commands."""
    text = question or ""
    if _is_schedule_mutation_text(text):
        return None
    if _COMMAND_QUESTION_FORM_RE.search(text):
        return None
    if SCHEDULE_EXCLUSION_RE.search(text) and _SCHEDULE_SOURCE_RE.search(text):
        return None
    if gpa_planner.is_gpa_projection_query(text) and _HYPOTHETICAL_RE.search(text):
        return None
    command = parse_course_history_command(text)
    if command is None:
        return None
    if command.status == "enrolled" and _ADVICE_TAKING_RE.search(text):
        return None
    if command.standalone and "?" in text:
        # "MATH 101'i geçtim ama sayılıyor mu?" records the stated fact *and* is answered; a
        # standalone command used to end the turn and swallow the question.
        return dataclasses.replace(command, standalone=False)
    return command


def _is_graduation_intent(question: str) -> bool:
    return bool(GRADUATION_INTENT_RE.search(question or ""))


def _is_recommendation_intent(question: str) -> bool:
    text = question or ""
    if not (_has_interest_area(text) or ACADEMIC_TOPIC_RE.search(text)):
        return False
    return (
        bool(RECOMMENDATION_INTENT_RE.search(text))
        or _is_short_interest_area(text)
        or _is_short_interest_phrase(text)
    )


def _is_short_interest_area(question: str) -> bool:
    normalized = re.sub(r"\s+", " ", (question or "").strip().lower())
    return normalized in INTEREST_AREAS


def _extract_interest_key(question: str) -> str | None:
    keys = _extract_interest_keys(question)
    return keys[0] if keys else None


def _extract_interest_keys(question: str) -> list[str]:
    normalized = re.sub(r"\s+", " ", (question or "").strip().lower())
    keys: list[str] = []
    for key, (_, aliases) in INTEREST_ALIASES.items():
        if normalized in aliases:
            keys.append(key)
    for key, (_, aliases) in INTEREST_ALIASES.items():
        if key not in keys and any(re.search(rf"\b{re.escape(alias)}\b", normalized) for alias in aliases):
            keys.append(key)
    return keys


def _interest_label(question: str) -> str | None:
    key = _extract_interest_key(question)
    if not key:
        return None
    return INTEREST_ALIASES[key][0]


def _resolve_interest_key(question: str, working_context: dict | None) -> str | None:
    """A stated interest area must survive longer than conversation_memory's own 5-turn rolling
    window: once named, a later turn in the same session that doesn't repeat it should still use
    it rather than silently falling back to a generic plan."""
    return _extract_interest_key(question) or (working_context or {}).get("last_interest_key")


def _resolve_interest_keys(question: str, working_context: dict | None) -> list[str]:
    current = _extract_interest_keys(question)
    if current:
        return current
    wc = working_context or {}
    stored = wc.get("last_interest_keys")
    if isinstance(stored, list):
        return [str(key) for key in stored if str(key) in INTEREST_ALIASES]
    single = wc.get("last_interest_key")
    return [str(single)] if str(single) in INTEREST_ALIASES else []


def _interest_codes_for_keys(keys: list[str]) -> list[str]:
    codes: list[str] = []
    for key in keys:
        for code in INTEREST_COURSE_HINTS.get(key, []):
            if code not in codes:
                codes.append(code)
    return codes


def _interest_display_label(keys: list[str]) -> str | None:
    labels = [INTEREST_ALIASES[key][0] for key in keys if key in INTEREST_ALIASES]
    return " / ".join(labels) if labels else None


def _is_short_interest_phrase(question: str) -> bool:
    normalized = re.sub(r"\s+", " ", (question or "").strip().lower())
    if len(normalized) > 120 or not _extract_interest_key(normalized):
        return False
    non_recommendation_terms = re.compile(
        r"\b(nedir|ne demek|açıkla|acikla|kim veriyor|hoca|nasıl çalış|nasil calis|"
        r"çalışmalıyım|calismaliyim|syllabus|içeriği|icerigi|"
        r"sinir|kızgın|kizgin|angry|annoyed|frustrated|stupid)\b",
        re.IGNORECASE,
    )
    return not non_recommendation_terms.search(normalized)


def _has_interest_area(question: str) -> bool:
    return _extract_interest_key(question) is not None


def _extract_course_codes_loose(question: str) -> list[str]:
    """Extract course codes even when Turkish case suffixes are attached (ENS 208'i)."""
    codes: list[str] = []
    for subject, number in COURSE_CODE_CAPTURE_RE.findall(question or ""):
        code = course_planner.normalize_code(f"{subject}{number}")
        if code and code not in codes:
            codes.append(code)
    return codes


def _is_course_detail_like(question: str) -> bool:
    if COURSE_DETAIL_INTENT_RE.search(question or ""):
        return True
    if not COURSE_CODE_RE.search(question or ""):
        return False
    if EXPLICIT_RECOMMENDATION_RE.search(question or ""):
        return False
    graduation_terms = re.compile(
        r"\b(mezuniyet|mezun|kalan|eksik|degree audit|degree evaluation|kategori|dağılım|dagilim)\b",
        re.IGNORECASE,
    )
    return not graduation_terms.search(question or "")


SCHEDULE_EXCLUSION_RE = re.compile(
    r"\b(?:çıkar|cikar|çıkart|cikart|kaldır|kaldir|sil|yerine|hariç|haric|"
    r"alma|almak\s+istemiyorum|istemiyorum|exclude|remove|drop|without|instead\s+of|"
    r"replace|don'?t\s+want|do\s+not\s+want)\b",
    re.IGNORECASE,
)
SCHEDULE_CRN_ONLY_RE = re.compile(
    r"\b(?:sadece|yalnızca|yalnizca|only)\b[^.\n]{0,50}\b(?:crn'?leri|crns?)\b|"
    r"\b(?:crn'?leri|crns?)\b[^.\n]{0,50}\b(?:sadece|yalnızca|yalnizca|only)\b",
    re.IGNORECASE,
)
SCHEDULE_CONFLICT_CHECK_RE = re.compile(
    r"\b(?:çakışma|cakisma|conflicts?)\b[^.\n]{0,60}\b(?:var\s*mı|varmi|kontrol|check)\b|"
    r"\b(?:is|are|does|do)\b[^.\n]{0,60}\b(?:conflicts?|clash(?:es)?)\b|"
    r"\b(?:kontrol|check)\b[^.\n]{0,60}\b(?:çakışma|cakisma|conflicts?)\b",
    re.IGNORECASE,
)
SCHEDULE_MUTATION_CONTEXT_RE = re.compile(
    r"\b(?:this|that|previous|latest|final|above|shown|saved|current)\s+(?:schedule|timetable|plan)\b|"
    r"\b(?:bu|şu|su|o|önceki|onceki|yukarıdaki|yukaridaki|son|mevcut|kayıtlı|kayitli)\s+"
    r"(?:ders\s+)?(?:program|takvim)\b|"
    r"\b(?:schedule|timetable)\s+(?:above|shown)\b",
    re.IGNORECASE,
)
PERSISTENT_COURSE_EXCLUSION_RE = re.compile(
    r"\b(?:don'?t\s+want|do\s+not\s+want|would\s+rather\s+not|prefer\s+not\s+to\s+take|"
    r"avoid|exclude\s+for\s+me|istemiyorum|almak\s+istemiyorum|tercih\s+etmiyorum|"
    r"kaçın|kacin|önermeyin|onermeyin)\b",
    re.IGNORECASE,
)
BASIC_SCIENCE_SCOPE_RE = re.compile(
    r"\b(?:basic[-\s]?science|temel\s+bilim)\b[^?\n.]{0,100}\b(?:left|remaining|need|still\s+need|kald[ıi]|eksik|kaç|kac)\b|"
    r"\b(?:left|remaining|need|still\s+need|how\s+many|kald[ıi]|eksik|kaç|kac)\b[^?\n.]{0,100}\b(?:basic[-\s]?science|temel\s+bilim)\b",
    re.IGNORECASE,
)
ENGINEERING_ECTS_SCOPE_RE = re.compile(
    r"\b(?:engineering\s+ects|mühendislik\s+ects|muhendislik\s+ects)\b[^?\n.]{0,80}\b(?:left|remaining|kald[ıi]|eksik)\b|"
    r"\b(?:left|remaining|kald[ıi]|eksik)\b[^?\n.]{0,80}\b(?:engineering\s+ects|mühendislik\s+ects|muhendislik\s+ects)\b",
    re.IGNORECASE,
)


def _persistent_excluded_codes(working_context: dict | None) -> set[str]:
    wc = working_context or {}
    values = [
        *(wc.get("persistent_excluded_codes") or []),
        *(wc.get("last_schedule_excluded_codes") or []),
    ]
    return {course_planner.normalize_code(str(code)) for code in values if course_planner.normalize_code(str(code))}


def _merge_excluded_codes(current_codes: set[str], working_context: dict | None) -> set[str]:
    return {course_planner.normalize_code(code) for code in current_codes if course_planner.normalize_code(code)} | _persistent_excluded_codes(working_context)


def _preference_excluded_codes(preferences: dict | None) -> set[str]:
    return {
        course_planner.normalize_code(str(code))
        for code in (preferences or {}).get("excluded_courses", [])
        if course_planner.normalize_code(str(code))
    }


def _schedule_payload_crns(schedule_payload: dict | None) -> list[str]:
    if not isinstance(schedule_payload, dict):
        return []
    crns = [str(crn).strip() for crn in (schedule_payload.get("crns") or []) if str(crn).strip()]
    if crns:
        return list(dict.fromkeys(crns))
    found: list[str] = []
    for course in schedule_payload.get("courses") or []:
        for section in course.get("sections") or []:
            crn = str(section.get("crn") or "").strip()
            if crn and crn not in found:
                found.append(crn)
    return found


def _is_schedule_mutation_text(text: str) -> bool:
    """True when a remove/replace phrase is about a proposed schedule, not transcript history."""
    raw = text or ""
    return bool(
        SCHEDULE_EXCLUSION_RE.search(raw)
        and (
            SCHEDULE_MUTATION_CONTEXT_RE.search(raw)
            or re.search(r"\b(?:instead|yerine|replace|swap|alternatif|another\s+course)\b", raw, re.IGNORECASE)
        )
    )


def _persistent_exclusion_codes_from_text(text: str) -> list[str]:
    if not PERSISTENT_COURSE_EXCLUSION_RE.search(text or ""):
        return []
    return _extract_course_codes_loose(text)


def _schedule_excluded_codes(question: str, working_context: dict | None) -> list[str]:
    """Codes the user asked to remove from an existing/generated weekly schedule."""
    previous_intent = (working_context or {}).get("last_intent")
    active_topic = (working_context or {}).get("active_topic")
    if previous_intent != intents.WEEKLY_SCHEDULE and active_topic != "weekly_schedule":
        return []
    if not SCHEDULE_EXCLUSION_RE.search(question or ""):
        return []
    return _extract_course_codes_loose(question)


def _resolve_intent(
    question: str,
    detected_intent: str,
    working_context: dict | None = None,
    *,
    classifier_confident: bool = False,
) -> str:
    """Context rules -> product-contract phrasings -> confident classifier -> keyword guards.

    ``classifier_confident`` is True only when the benchmark-selected intent-v2 classifier is
    active and its temperature-scaled probability clears the dev-calibrated threshold
    (modules.intent_detector). The intent-v2 benchmark (docs/intent_benchmark_202612.md) measured
    the cold keyword guards below overriding a confident classifier far more often than they
    corrected it, so they now only decide when the classifier abstains. With the default
    ``False`` the historical guards-first order is unchanged.
    """
    previous_intent = (working_context or {}).get("last_intent")
    normalized = re.sub(r"\s+", " ", (question or "").strip().lower())
    graduation_followups = (
        "yani ne almam lazım",
        "yani ne almaliyim",
        "ne almam lazım",
        "ne almaliyim",
        "what do i need",
        "what should i take then",
    )
    if previous_intent in {intents.GRADUATION_STATUS, intents.GRADUATION_PLAN, "mezuniyet_durumu"} and any(
        phrase in normalized for phrase in graduation_followups
    ):
        return intents.GRADUATION_PLAN
    if previous_intent in {intents.GRADUATION_STATUS, intents.GRADUATION_PLAN, "mezuniyet_durumu"} and re.search(
        r"\b(?:sonraki|gelecek)\s+dönem\b|\bnext semester\b", normalized
    ):
        return intents.GRADUATION_PLAN
    # A short "complete/swap/add" reply to an already-shown schedule or recommendation must keep
    # editing that same plan, not get reclassified by a bare keyword match elsewhere in this
    # chain -- "15 krediye tamamla" contains "kredi", which GRADUATION_INTENT_RE also matches
    # (Turkish inflection makes a trailing \b useless here: "krediye" always contains "kredi" as
    # a substring), so without this guard a scheduling follow-up silently became a graduation
    # audit request instead of continuing the plan.
    if previous_intent in {intents.WEEKLY_SCHEDULE, intents.COURSE_RECOMMENDATION} and SCHEDULE_FOLLOWUP_RE.search(
        normalized
    ):
        return previous_intent
    if previous_intent == intents.WEEKLY_SCHEDULE and _is_interest_schedule_followup(question, working_context):
        return intents.WEEKLY_SCHEDULE
    # A bare interest area ("NLP", "yapay zeka", "web") is, in an advising chat, the answer to
    # "which area interests you?" -- never small talk. The classifier sees two or three letters
    # with no context and may call it out of scope.
    if _is_short_interest_area(question):
        return intents.COURSE_RECOMMENDATION
    # "Which basic-science / area-elective courses can I take?" is a course listing, not an audit
    # number and not small talk; the category finder answers it deterministically.
    if course_finder.is_category_listing_question(question) and course_finder.detect_category(question):
        return intents.COURSE_RECOMMENDATION
    if classifier_confident and detected_intent:
        # Product-contract phrasings (the starter chips) keep their fixed meaning first.
        if CURRENT_TERM_SCHEDULE_RE.search(question or ""):
            return intents.WEEKLY_SCHEDULE
        if UNTIL_GRAD_RECOMMENDATION_RE.search(question or ""):
            return intents.COURSE_RECOMMENDATION
        return intents.to_canonical(detected_intent)
    if MINOR_INTENT_RE.search(question or ""):
        return intents.MINOR
    if CURRENT_TERM_SCHEDULE_RE.search(question or ""):
        return intents.WEEKLY_SCHEDULE
    if UNTIL_GRAD_RECOMMENDATION_RE.search(question or ""):
        return intents.COURSE_RECOMMENDATION
    if _is_graduation_intent(question) and not _is_course_detail_like(question):
        return intents.GRADUATION_STATUS
    if STUDY_PLAN_INTENT_RE.search(question or ""):
        return intents.STUDY_PLAN
    if _is_course_detail_like(question):
        return intents.COURSE_DETAIL
    if MAJOR_SELECTION_INTENT_RE.search(question or ""):
        return intents.MAJOR_SELECTION
    if SPECIALIZATION_INTENT_RE.search(question or ""):
        return intents.SPECIALIZATION
    # A timetabled "program/schedule" request (option 5) is checked before the times-less course
    # list (option 2) so the word "program" routes to the weekly-schedule builder.
    if SCHEDULE_INTENT_RE.search(question or ""):
        return intents.WEEKLY_SCHEDULE
    if _is_recommendation_intent(question):
        return intents.COURSE_RECOMMENDATION
    return intents.to_canonical(detected_intent)


def _recommendation_question_for_llm(question: str, taken_codes: list[str]) -> str:
    taken = ", ".join(taken_codes) if taken_codes else "none"
    interest = _interest_label(question) or "the requested area"
    return (
        "COURSE_RECOMMENDATION_MODE. The user wants course recommendations, not a graduation "
        "audit. Do not open with graduation status or 125/125 credits. "
        f"Interest area already given: {interest}; do not ask again — produce the plan now.\n"
        "DETERMINISTIC PLANNER IS AUTHORITATIVE. The context contains a block "
        "'[Source: Deterministic academic-stage planner (authoritative)]' with the student's "
        "academic stage, a CANDIDATE POOL, and FUTURE TARGETS. You MUST obey it:\n"
        "- Recommend ONLY courses from that CANDIDATE POOL. Never introduce a course that is not "
        "listed there.\n"
        "- Write each course EXACTLY as its 'CODE — Official Name' from that block. Never rename, "
        "translate, or invent a course title.\n"
        "- Place missing University Courses first, then missing 2XX required foundations, then "
        "eligible electives that fit the interest.\n"
        "- If the block says the student is sophomore level or below, put NO 4XX course in the "
        "current-semester plan. List advanced interest courses under a separate 'Gelecek hedefler' "
        "(future targets) section only, and briefly say which prerequisites are needed first.\n"
        "- Do NOT output any instructor, weekday, time, room or section information, and do not "
        "write placeholders for them.\n"
        f"- Never recommend an already-taken course: {taken}.\n"
        "Give the current-semester plan as a short markdown list of 'CODE — Name — one-line why', "
        "then the 'Gelecek hedefler' section if any. Keep the explanation in the user's language.\n"
        f"Original user question: {question}"
    )


def _expanded_recommendation_question(question: str) -> str:
    interest = _interest_label(question)
    if not interest:
        return question
    if _is_short_interest_area(question) or _is_short_interest_phrase(question):
        return (
            f"{interest} alanında gelecek dönem için 5 derslik ders programı öner. "
            "Öğrencinin aldığı dersleri tekrar önerme. "
            f"Kullanıcının ilgi ayrıntısı: {question}"
        )
    return (
        f"{question}\n\n"
        f"Çıkarılan ilgi alanı: {interest}. Bu alan için 5 derslik program öner; "
        "alınmış dersleri tekrar önerme."
    )


def _recommendation_retrieval_query(question: str) -> str:
    interest_key = _extract_interest_key(question)
    hints = " ".join(INTEREST_COURSE_HINTS.get(interest_key or "", []))
    return (
        f"{_expanded_recommendation_question(question)} {hints} course recommendation "
        "Sabanci CS BSCS course catalog core electives area electives free electives "
        f"schedule instructors {RECOMMENDATION_TERM} AI NLP Data Web Systems Security"
    )


#: Modes served by the benchmarked lab first stage (modules.lab_retriever). It rewrites queries
#: itself; on the v2 retrieval test the intent-keyword suffix below cost it 7.2 points Hit@1 and
#: 2.3 points Hit@5 (docs/retrieval_benchmark_202612.md, section 7.5).
_RAW_QUERY_RETRIEVAL_MODES = frozenset({"hybrid_meta", "hybrid_rerank"})


def _query_for_retrieval_mode(mode: str, question: str, augmented_query: str) -> str:
    """The query text a retrieval mode receives: raw for the lab retriever, augmented otherwise."""
    return question if mode in _RAW_QUERY_RETRIEVAL_MODES else augmented_query


def _retrieval_query_for_intent(question: str, intent: str, program: str | None = None) -> str:
    if intent == intents.REVIEW:
        return question
    if intent == intents.EXAM:
        return f"{question} exam final midterm quiz past questions solutions assessment"
    if intent == "syllabus":
        return (
            f"{question} official course syllabus learning outcomes course objectives grading "
            "assessment attendance weekly topics resources academic integrity"
        )
    if intent == intents.MINOR:
        return f"{question} minor program required courses core electives area electives"
    if intent == intents.COURSE_RECOMMENDATION:
        return _recommendation_retrieval_query(question)
    if intent == intents.GRADUATION_STATUS:
        prog = (program or "").strip()
        return (
            f"{question} {prog} degree requirements graduation "
            "university courses required courses core electives area electives free electives"
        )
    if intent == intents.STUDY_PLAN:
        return f"{question} course syllabus assignments exams study plan workload"
    if intent == intents.COURSE_DETAIL:
        return f"{question} course detail instructor syllabus schedule prerequisite workload"
    if intent in {intents.MAJOR_SELECTION, intents.SPECIALIZATION}:
        return f"{question} Sabanci program requirements course catalog specialization career"
    return question


def _intent_context_document(intent: str, taken_codes: list[str] | None = None) -> Document:
    if intent == intents.COURSE_RECOMMENDATION:
        taken = ", ".join(taken_codes or []) if taken_codes else "none"
        text = (
            "[Source: Request intent]\n"
            "Detected intent: course_recommendation / schedule planning. "
            "Do not produce graduation audit. Do not summarize completed credits. "
            "Never start with any sentence about checking graduation status. "
            f"Already taken course codes, strictly forbidden to recommend: {taken}. "
            "Use MongoDB profile only as a taken-course exclusion list and for personalization."
        )
    elif intent == intents.GRADUATION_STATUS:
        text = (
            "[Source: Request intent]\n"
            "Detected intent: graduation_status / graduation audit. Use official degree evaluation "
            "and degree requirement RAG sources with MongoDB student profile."
        )
    elif intent == intents.STUDY_PLAN:
        text = (
            "[Source: Request intent]\n"
            "Detected intent: study_plan. Give course-specific study guidance. "
            "Do not produce graduation audit unless explicitly requested."
        )
    elif intent == intents.COURSE_DETAIL:
        text = (
            "[Source: Request intent]\n"
            "Detected intent: course_detail. Answer the requested course detail "
            "such as instructor, schedule, syllabus, prerequisite or workload. Do not produce graduation audit."
        )
    elif intent == "syllabus":
        text = (
            "[Source: Request intent]\n"
            "Detected intent: syllabus / official course outline. Use only course_syllabus chunks, "
            "preserve the requested term and section, cite the official page or attachment, and "
            "say explicitly when a syllabus was not published. Never infer missing grading, policy, "
            "instructor, or weekly-topic details."
        )
    elif intent == intents.REVIEW:
        text = (
            "[Source: Request intent]\n"
            "Detected intent: course review. The consent-based course-only feature is disabled; "
            "never use instructor ratings or private-chat material."
        )
    elif intent == intents.EXAM:
        text = (
            "[Source: Request intent]\n"
            "Detected intent: exam / past exam or assessment question. Use exam chunks and course context; "
            "do not invent unavailable questions or answers."
        )
    elif intent == intents.MAJOR_SELECTION:
        text = (
            "[Source: Request intent]\n"
            "Detected intent: major_selection. Compare programs and fit using catalog context. "
            "Do not produce graduation audit."
        )
    elif intent == intents.SPECIALIZATION:
        text = (
            "[Source: Request intent]\n"
            "Detected intent: specialization guidance. Use catalog and course context "
            "to guide subfield choice. Do not produce graduation audit."
        )
    else:
        text = (
            "[Source: Request intent]\n"
            f"Detected intent: {intent}. Answer only this academic intent using the retrieved context."
        )
    return Document(
        page_content=text,
        metadata={"source": "Request intent", "document_type": "request_intent", "intent": intent},
    )


def _audit_context_document(audit_result: dict) -> Document:
    """Wrap the deterministic degree-audit object as an authoritative, non-negotiable context source."""
    text = (
        "[Source: Deterministic degree audit engine (authoritative)]\n"
        "The following graduation audit was computed in backend code from the official "
        "requirement file and the student's completed courses. Treat these numbers as final; "
        "do NOT recompute or contradict them. Explain them clearly to the student.\n"
        + json.dumps(audit_result, ensure_ascii=False, indent=2)
    )
    return Document(
        page_content=text,
        metadata={"source": "Deterministic degree audit", "document_type": "degree_audit_result"},
    )


def _conversation_context_document(turns: list[dict[str, str]]) -> Document:
    compact = []
    for turn in turns[-3:]:
        compact.append(
            {
                "user": str(turn.get("user") or "")[:600],
                "assistant": str(turn.get("assistant") or "")[:900],
            }
        )
    serialized = json.dumps(compact, ensure_ascii=False)
    return Document(
        page_content=(
            "[Source: Recent conversation context]\n"
            "Use these turns only to resolve follow-up meaning. Official curriculum data and "
            "the deterministic audit remain authoritative.\n"
            + retrieval_boundary(serialized, "recent-conversation")
        ),
        metadata={
            "source": "Recent conversation",
            "document_type": "conversation_context",
        },
    )


def _course_mutation_answer(mutation: dict, *, language: str) -> str:
    updates = mutation.get("updates") or []
    missing = mutation.get("missing") or []
    if language == "en":
        lines = [
            (
                f"Updated your course history. You now have {mutation.get('course_count', 0)} "
                f"stored courses; {mutation.get('credit_eligible_course_count', 0)} currently "
                "count toward graduation credit."
            )
        ]
        if updates:
            lines.extend(
                f"- **{row.get('code')}**: {row.get('action')} ({row.get('status') or 'removed'})"
                for row in updates
            )
        if missing:
            lines.append("Not found in the course catalog: " + ", ".join(missing))
        lines.append(
            f"Current credit-eligible SU total: {mutation.get('total_su_credits', 0):g}."
        )
        return "\n".join(lines)

    lines = [
        (
            f"Ders geçmişin güncellendi. Şu anda {mutation.get('course_count', 0)} kayıtlı dersin "
            f"var; bunların {mutation.get('credit_eligible_course_count', 0)} tanesi mezuniyet "
            "kredisine sayılabilecek durumda."
        )
    ]
    if updates:
        lines.extend(
            f"- **{row.get('code')}**: {row.get('action')} ({row.get('status') or 'silindi'})"
            for row in updates
        )
    if missing:
        lines.append("Ders kataloğunda bulunamadı: " + ", ".join(missing))
    lines.append(
        f"Güncel, krediye sayılabilir SU toplamı: {mutation.get('total_su_credits', 0):g}."
    )
    return "\n".join(lines)


def _clean_code(code: str) -> str:
    return re.sub(r"\s+", "", code or "").upper()


def _display_code(code: str) -> str:
    cleaned = _clean_code(code)
    match = re.match(r"^([A-Z]+)(\d.+)$", cleaned)
    if not match:
        return cleaned
    return f"{match.group(1)} {match.group(2)}"


@lru_cache(maxsize=8)
def _catalog_rows_for_term(term: str) -> dict[str, dict]:
    catalog_path = Path(CATALOG_DATA_DIR) / term / "CS.jsonl"
    rows: dict[str, dict] = {}
    if not catalog_path.exists():
        return rows
    with catalog_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            code = _clean_code(f"{row.get('Major', '')}{row.get('Code', '')}")
            if code:
                rows[code] = row
    return rows


@lru_cache(maxsize=8)
def _schedule_rows_for_term(term: str) -> dict[str, list[dict]]:
    schedule_path = Path(CATALOG_DATA_DIR) / "schedule" / f"{term}.jsonl"
    rows: dict[str, list[dict]] = {}
    if not schedule_path.exists():
        return rows
    with schedule_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            course_id = _clean_code(str(row.get("course_id", "")))
            if course_id:
                rows.setdefault(course_id, []).append(row)
    return rows


def _meeting_summary(schedule_rows: list[dict]) -> str:
    parts: list[str] = []
    for row in schedule_rows[:2]:
        meetings = row.get("meetings") or []
        instructors = []
        meeting_bits = []
        for meeting in meetings:
            instructor = str(meeting.get("instructors") or "").replace("( P )", "").strip()
            if instructor and instructor not in instructors:
                instructors.append(instructor)
            days = str(meeting.get("days") or "").strip()
            time = str(meeting.get("time") or "").strip()
            if days or time:
                meeting_bits.append(" ".join(part for part in [days, time] if part))
        section = row.get("section")
        crn = row.get("crn")
        parts.append(
            "; ".join(
                part
                for part in [
                    f"section {section}" if section else "",
                    f"CRN {crn}" if crn else "",
                    f"instructor(s): {', '.join(instructors)}" if instructors else "",
                    f"meetings: {', '.join(meeting_bits)}" if meeting_bits else "",
                ]
                if part
            )
        )
    return " | ".join(part for part in parts if part)


def _recommendation_support_documents(question: str, taken_codes: list[str]) -> list[Document]:
    interest_key = _extract_interest_key(question)
    if not interest_key:
        return []

    taken_set = {_clean_code(code) for code in taken_codes}
    catalog_rows = _catalog_rows_for_term(RECOMMENDATION_TERM)
    schedule_rows = _schedule_rows_for_term(RECOMMENDATION_TERM)
    docs: list[Document] = []

    strategy_text = (
        "[Source: Course recommendation strategy]\n"
        f"Interest area: {INTEREST_ALIASES[interest_key][0]}.\n"
        f"Primary/adjacent course hints for this area: {', '.join(_display_code(code) for code in INTEREST_COURSE_HINTS[interest_key])}.\n"
        f"Already taken course codes, never recommend again: {', '.join(_display_code(code) for code in taken_set) if taken_set else 'none'}.\n"
        "If primary courses are already taken, explicitly say so and recommend adjacent/supportive untaken courses. "
        "Do not ask the user to choose a narrower subarea; produce the program now."
    )
    docs.append(
        Document(
            page_content=strategy_text,
            metadata={
                "source": "Course recommendation strategy",
                "document_type": "course_recommendation_strategy",
            },
        )
    )

    for code in INTEREST_COURSE_HINTS[interest_key]:
        cleaned = _clean_code(code)
        catalog = catalog_rows.get(cleaned)
        schedules = schedule_rows.get(cleaned, [])
        if not catalog and not schedules:
            continue
        status = "already_taken_do_not_recommend" if cleaned in taken_set else "eligible_candidate"
        title = (catalog or schedules[0]).get("Course_Name") or (catalog or schedules[0]).get("title") or ""
        summary = _meeting_summary(schedules)
        catalog_bits = []
        if catalog:
            catalog_bits.extend(
                [
                    f"major/list source: CS {RECOMMENDATION_TERM}",
                    f"category: {catalog.get('EL_Type')}",
                    f"SU credits: {catalog.get('SU_credit')}",
                    f"ECTS: {catalog.get('ECTS')}",
                    f"faculty: {catalog.get('Faculty')}",
                ]
            )
        text = (
            f"[Source: CS recommendation candidate {_display_code(cleaned)}]\n"
            f"Course: {_display_code(cleaned)} - {title}\n"
            f"Recommendation status: {status}\n"
            + ("\n".join(catalog_bits) + "\n" if catalog_bits else "")
            + (f"Schedule {RECOMMENDATION_TERM}: {summary}\n" if summary else f"Schedule {RECOMMENDATION_TERM}: not found in loaded schedule context\n")
        )
        docs.append(
            Document(
                page_content=text,
                metadata={
                    "source": f"CS recommendation candidate {_display_code(cleaned)}",
                    "document_type": "course_recommendation_candidate",
                    "course_code": _display_code(cleaned),
                    "recommendation_status": status,
                },
            )
        )
    return docs


def _course_codes(courses: list[dict]) -> list[str]:
    codes = []
    for course in courses:
        code = str(course.get("code", "")).strip()
        if code and code not in codes:
            codes.append(code)
    return codes


def _compact_recommendation_user_context(username: str | None, selected: list[dict]) -> str:
    if not username:
        return ""
    if not selected:
        return (
            f"User profile from MongoDB: {username}.\n"
            "No taken/completed courses are stored. Use general recommendation rules."
        )
    lines = []
    for course in selected:
        code = str(course.get("code", "")).strip()
        title = str(course.get("title", "")).strip()
        su_credits = course.get("su_credits")
        detail = " - ".join(part for part in [code, title] if part)
        if su_credits is not None:
            detail = f"{detail} (SU {su_credits})"
        if detail:
            lines.append(detail)
    return (
        f"User profile from MongoDB: {username}.\n"
        "Intent: course recommendation only, not graduation audit.\n"
        "Taken/completed courses that must not be recommended again:\n"
        + "\n".join(f"- {line}" for line in lines)
    )


def _clean_recommendation_response(result: dict) -> dict:
    text = result.get("response", "")
    text = re.sub(
        r"^\s*Öncelikle mezuniyet durumunu[^.\n]*(?:\.|\n)\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"^\s*Mezuniyet durumunu[^.\n]*(?:\.|\n)\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    result["response"] = text.strip()
    return result


def _output_language_matches(text: str, expected: str) -> bool:
    """Treat signal-poor codes/tables as neutral; otherwise require the requested language."""

    analysis = analyze_language(text)
    return analysis.signal_token_count < 3 or analysis.response_language == expected


def _document_source_label(document: Document) -> str:
    metadata = document.metadata or {}
    source = str(metadata.get("source") or metadata.get("file_name") or "").strip()
    parts = [source] if source else []
    if metadata.get("page") is not None:
        parts.append(f"page {metadata['page']}")
    if metadata.get("slide") is not None:
        parts.append(f"slide {metadata['slide']}")
    if metadata.get("section"):
        parts.append(f"section '{metadata['section']}'")
    return ", ".join(parts)


def _source_list_is_authorized(returned: list[object], authorized: list[str]) -> bool:
    allowed = {" ".join(value.split()).casefold() for value in authorized if value}
    return all(
        " ".join(str(value).split()).casefold() in allowed
        for value in returned
        if str(value).strip()
    )


def _confidence_public(status: str) -> dict[str, str]:
    """Expose only a stable user-facing state, never scores, thresholds, or internal reasons."""

    return {"status": status}


def _confidence_abstention_message(status: str, language: str) -> str:
    key = status if status in {
        "profile_required",
        "curriculum_unavailable",
        "provider_unavailable",
        "cannot_verify",
        "safe_abstention",
    } else "cannot_verify"
    return localized_message(f"confidence.{key}", language)


def _format_for_context(docs: List[Document]) -> List[Document]:
    """Prepend a [Source: ...] header to each chunk so the LLM can ground & cite."""
    formatted: List[Document] = []
    for doc in docs:
        meta = doc.metadata or {}
        document_type = str(meta.get("document_type") or meta.get("documentType") or "").lower()
        if document_type in {"review", "whatsapp", "instructor_review"}:
            logger.warning("legacy private-review chunk quarantined")
            continue
        if not retrieved_content_is_safe(doc.page_content):
            logger.warning("retrieved chunk quarantined by instruction-boundary policy")
            continue
        source = meta.get("source") or meta.get("file_name") or "unknown"
        location_parts = []
        if meta.get("page") is not None:
            location_parts.append(f"page {meta['page']}")
        if meta.get("slide") is not None:
            location_parts.append(f"slide {meta['slide']}")
        if meta.get("section"):
            location_parts.append(f"section '{meta['section']}'")
        location = ", ".join(location_parts)
        header = f"[Source: {source}" + (f", {location}" if location else "") + "]"
        formatted.append(
            Document(
                page_content=f"{header}\n{retrieval_boundary(doc.page_content, str(meta.get('chunk_id') or source))}",
                metadata=meta,
            )
        )
    return formatted


def _dedupe_documents(docs: List[Document]) -> List[Document]:
    seen = set()
    deduped: List[Document] = []
    for doc in docs:
        meta = doc.metadata or {}
        key = meta.get("chunk_id") or meta.get("chunkId") or (meta.get("source"), doc.page_content[:120])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(doc)
    return deduped


def _retrieve_for_route(vectorstore, route, retrieval_query: str) -> List[Document]:
    if route.use_multi_search:
        docs: List[Document] = []
        for document_type in route.document_types:
            docs.extend(
                retrieve_documents(
                    vectorstore,
                    retrieval_query,
                    k=RETRIEVAL_CANDIDATE_K,
                    metadata_filter={"documentType": document_type},
                )
            )
        return _dedupe_documents(docs)
    return retrieve_documents(
        vectorstore,
        retrieval_query,
        k=RETRIEVAL_CANDIDATE_K,
        metadata_filter=route.metadata_filter,
    )

# allow frontend

_cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173"
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)


async def startup_event():
    validate_provider_activation()
    validate_production_security()
    try:
        await ensure_database()
        if AUTO_SEED_COURSES:
            await seed_courses_from_catalog()
    except Exception:
        logger.exception("MongoDB startup initialization failed")
        if APP_ENV in {"production", "prod"}:
            # Authentication and conversation ownership rely on the unique database indexes.
            # Production must never accept traffic when those controls could not be established.
            raise

    if COURSE_REVIEWS_ENABLED:
        try:
            await _course_review_store().ensure_indexes()
        except Exception as exc:
            # An enabled privacy feature without its unique/suppression indexes is unsafe in
            # every environment.  Never silently downgrade to the in-memory prototype.
            logger.error(
                "course-review startup validation failed (error_class=%s)",
                type(exc).__name__,
            )
            raise

    if AUTO_INGEST_SOURCES:
        try:
            indexed = ensure_sources_indexed(SOURCES_DIR)
            if indexed:
                logger.info("indexed %d source material chunks", indexed)
        except Exception:
            logger.exception("source material indexing failed")

@app.middleware("http")
async def catch_exception_middleware(request:Request,call_next):
    try:
        return await asyncio.wait_for(call_next(request), timeout=REQUEST_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        return JSONResponse(status_code=504, content={"error": "Request timed out"})
    except ResourceLimitError as exc:
        status = 503 if exc.reason.startswith("resource_backend_") else 429
        headers = (
            {"Retry-After": str(exc.retry_after_seconds)}
            if status == 429 and exc.retry_after_seconds is not None
            else None
        )
        return JSONResponse(
            status_code=status,
            content={"error": "Request temporarily unavailable"},
            headers=headers,
        )
    except Exception as exc:
        logger.error("unhandled request failure (error_class=%s)", type(exc).__name__)
        return JSONResponse(status_code=500,content={"error":"Internal server error"})


def _principal(request: Request) -> Principal:
    try:
        return verify_token(bearer_token(request.headers.get("authorization")))
    except AuthenticationError as exc:
        raise HTTPException(status_code=401, detail="Authentication required") from exc


def _authorize_user(request: Request, username: str) -> Principal:
    principal = _principal(request)
    if principal.role != "admin" and principal.username != username:
        raise HTTPException(status_code=403, detail="Access denied")
    return principal


def _authorize_admin(request: Request) -> Principal:
    principal = _principal(request)
    if principal.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    return principal


def _is_limit_exempt_username(username: str | None) -> bool:
    """Only the operator account is unlimited; every student account carries the daily quota.

    The student demo account used to be exempt alongside the admin, which meant the quota was
    never enforced for the one role it exists to protect and `UsageMeter` — which renders
    nothing when `exempt` is true — was permanently invisible. Keeping the admin exempt leaves
    an operator escape hatch for warm-up and diagnostics without reopening that hole.

    Safety/refusal checks still run. This bypass only covers local admission, stream,
    conversation-create, upload/review operation throttles, and displayed provider quota.
    External LLM providers may still enforce their own account-level limits.
    """

    clean = str(username or "").strip()
    return clean == ADMIN_USERNAME


def _resource_limit_http_exception(
    exc: ResourceLimitError,
    *,
    language: str = "en",
) -> HTTPException:
    backend_failure = exc.reason.startswith("resource_backend_")
    headers = None
    if not backend_failure and exc.retry_after_seconds is not None:
        headers = {"Retry-After": str(max(1, int(exc.retry_after_seconds)))}
    return HTTPException(
        status_code=503 if backend_failure else 429,
        detail=(
            localized_message("errors.internal", language)
            if backend_failure
            else localized_message("limits.request", language)
        ),
        headers=headers,
    )


def _check_operation_limit(
    request: Request,
    *,
    kind: str,
    identity: str | None,
    limit: int,
    language: str = "en",
) -> None:
    if _is_limit_exempt_username(identity):
        return
    try:
        resource_controller.check_operation(
            kind,
            identity=identity,
            client_address=request.client.host if request.client else None,
            limit=limit,
        )
    except ResourceLimitError as exc:
        raise _resource_limit_http_exception(exc, language=language) from exc


async def _authorize_conversation(request: Request, session_id: str) -> Principal:
    principal = _principal(request)
    owner = await conversation_memory.conversation_owner(session_id)
    # Missing ownership metadata is not proof of access. Legacy/unowned conversations remain
    # available to administrators for repair, but fail closed for student identities.
    if principal.role != "admin" and owner != principal.username:
        raise HTTPException(status_code=403, detail="Access denied")
    return principal
    
@app.post("/upload_pdfs/")
async def upload_pdfs(request: Request, files:List[UploadFile]=File(...)):
    principal = _authorize_admin(request)
    _check_operation_limit(
        request, kind="upload", identity=principal.username, limit=UPLOAD_REQUESTS_PER_MINUTE
    )
    try:
        logger.info(f"recieved {len(files)} files")
        chunk_count = load_vectorstore(files)
        logger.info("documents added to chroma")
        return {"message":"Files processed and vectorstore updated","chunks":chunk_count}
    except Exception:
        logger.exception("Error during pdf upload")
        return JSONResponse(status_code=400, content={"error": "Upload rejected"})


@app.post("/upload_documents/")
async def upload_documents(request: Request, files: List[UploadFile] = File(...)):
    """Multi-format upload endpoint (Section 2).

    Accepts PDF, PPTX, DOCX, MD, and TXT files. Unsupported types are
    skipped and reported in the response.
    """
    principal = _authorize_admin(request)
    _check_operation_limit(
        request, kind="upload", identity=principal.username, limit=UPLOAD_REQUESTS_PER_MINUTE
    )
    try:
        logger.info(f"received {len(files)} document(s) for multi-format ingest")
        result = load_vectorstore_multi(files)
        logger.info(
            "multi-format ingest complete: %d chunks, %d accepted, %d skipped",
            result["chunks"],
            len(result["accepted_files"]),
            len(result["skipped_files"]),
        )
        return {
            "message": "Files processed and vectorstore updated",
            **result,
        }
    except Exception:
        logger.exception("Error during multi-format document upload")
        return JSONResponse(status_code=400, content={"error": "Upload rejected"})


@app.post("/admin/whatsapp/upload")
async def upload_whatsapp_chat(
    request: Request,
    file: UploadFile = File(...),
    username: str = Form("admin"),
    language: str = Form("en"),
):
    del file, username
    principal = _authorize_admin(request)
    _check_operation_limit(
        request,
        kind="upload",
        identity=principal.username,
        limit=UPLOAD_REQUESTS_PER_MINUTE,
        language=language,
    )
    raise HTTPException(
        status_code=410,
        detail=localized_message("course_reviews.private_chat_disabled", language),
    )


@app.post("/admin/whatsapp/{batch_id}/confirm")
async def confirm_whatsapp_upload(
    batch_id: str,
    request: Request,
    approved: bool = Form(True),
    username: str = Form("admin"),
    language: str = Form("en"),
):
    del batch_id, approved, username
    _authorize_admin(request)
    raise HTTPException(
        status_code=410,
        detail=localized_message("course_reviews.private_chat_disabled", language),
    )


@app.post("/admin/exams/upload")
async def upload_exam_pdf(
    request: Request,
    file: UploadFile = File(...),
    course_code: str = Form(""),
    year: str = Form(""),
    semester: str = Form(""),
    exam_type: str = Form(""),
    username: str = Form("admin"),
):
    principal = _authorize_admin(request)
    username = principal.username
    _check_operation_limit(
        request, kind="upload", identity=username, limit=UPLOAD_REQUESTS_PER_MINUTE
    )
    try:
        return ingest_exam_upload(
            file,
            course_code=course_code,
            year=year,
            semester=semester,
            exam_type=exam_type,
            uploaded_by=username,
        )
    except Exception:
        logger.exception("Error during exam upload")
        return JSONResponse(status_code=400, content={"error": "Upload rejected"})


@app.delete("/sources/{source_id}")
async def delete_source_document(source_id: str, request: Request, hard: bool = False):
    _authorize_admin(request)
    try:
        return cascade_delete_source(source_id, hard=hard)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception:
        logger.exception("Error during source cascade delete")
        return JSONResponse(status_code=500, content={"error": "Source operation failed"})


@app.post("/auth/login")
async def login(payload: LoginPayload, request: Request):
    if not _is_limit_exempt_username(payload.username):
        try:
            resource_controller.check_login_attempt(
                username=payload.username,
                client_address=request.client.host if request.client else None,
            )
        except ResourceLimitError as exc:
            raise _resource_limit_http_exception(exc, language="en") from exc
    if payload.username == ADMIN_USERNAME and payload.password == ADMIN_PASSWORD:
        role = "admin"
    elif payload.username == STUDENT_USERNAME and payload.password == STUDENT_PASSWORD:
        role = "student"
    else:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    try:
        await ensure_user(payload.username, role=role)
    except Exception:
        logger.exception("Could not sync user to MongoDB")
    token, expires_at = issue_token(payload.username, role)
    return {
        "username": payload.username,
        "role": role,
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires_at,
    }


class ContinuePayload(BaseModel):
    identifier: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=1024)
    language: Literal["tr", "en"] | None = None


def _account_error(code: str, status_code: int, language: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": localized_message(code, language)},
    )


@app.post("/auth/continue")
async def continue_with_email(payload: ContinuePayload, request: Request):
    """One step for sign-in and sign-up: verify an existing account or create a new one.

    The environment demo/admin accounts keep working here; every other identifier is a
    Sabanci e-mail account stored in MongoDB with a scrypt hash (modules.user_accounts).
    """
    language = payload.language or "en"
    try:
        rate_key = user_accounts.normalize_identifier(payload.identifier)
    except user_accounts.AccountError:
        rate_key = payload.identifier.strip().casefold()
    try:
        resource_controller.check_login_attempt(
            username=rate_key,
            client_address=request.client.host if request.client else None,
        )
    except ResourceLimitError as exc:
        raise _resource_limit_http_exception(exc, language=language) from exc
    try:
        role = user_accounts.demo_account_role(
            payload.identifier,
            payload.password,
            accounts={
                ADMIN_USERNAME: (ADMIN_PASSWORD, "admin"),
                STUDENT_USERNAME: (STUDENT_PASSWORD, "student"),
            },
        )
        if role is not None:
            username = ADMIN_USERNAME if role == "admin" else STUDENT_USERNAME
            created = False
            try:
                await ensure_user(username, role=role)
            except Exception:
                logger.exception("Could not sync user to MongoDB")
        else:
            try:
                outcome = await user_accounts.continue_with_password(
                    users_collection, payload.identifier, payload.password
                )
            except user_accounts.AccountError:
                raise
            except Exception as exc:  # Mongo unreachable: fail closed, never leak details
                logger.error("account store unavailable (error_class=%s)", type(exc).__name__)
                raise user_accounts.AccountError("auth.unavailable", 503) from exc
            username, role, created = outcome.username, outcome.role, outcome.created
    except user_accounts.AccountError as exc:
        raise _account_error(exc.code, exc.status_code, language) from exc
    token, expires_at = issue_token(username, role)
    return {
        "username": username,
        "role": role,
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires_at,
        "created": created,
    }


@app.get("/course-reviews/policy")
async def course_review_policy(language: str = "en"):
    """Public, identity-free policy metadata; the feature remains off by default."""
    selected = "tr" if language == "tr" else "en"
    return {
        "enabled": COURSE_REVIEWS_ENABLED,
        "course_only": True,
        "instructor_ratings_allowed": False,
        "private_chat_ingestion_allowed": False,
        "explicit_consent_required": True,
        "minimum_aggregate_reviews": 10,
        "rating_dimensions": [
            "difficulty",
            "workload",
            "learning_value",
            "organization",
            "overall_satisfaction",
        ],
        "message": localized_message(
            "course_reviews.enabled" if COURSE_REVIEWS_ENABLED else "course_reviews.disabled",
            selected,
        ),
    }


def _require_course_review_feature(language: str) -> CourseReviewStore:
    if not COURSE_REVIEWS_ENABLED:
        raise HTTPException(
            status_code=503,
            detail=localized_message("course_reviews.disabled", language),
        )
    try:
        return _course_review_store()
    except Exception:
        raise HTTPException(
            status_code=503,
            detail=localized_message("course_reviews.storage_unavailable", language),
        ) from None


@app.post("/course-reviews")
async def submit_course_review(payload: dict, request: Request, language: str = "en"):
    principal = _principal(request)
    _check_operation_limit(
        request,
        kind="course-review",
        identity=principal.username,
        limit=COURSE_REVIEW_REQUESTS_PER_MINUTE,
        language=language,
    )
    store = _require_course_review_feature(language)
    try:
        review = await store.submit(payload, author_token=principal.username)
    except DuplicateReviewError:
        raise HTTPException(
            status_code=409,
            detail=localized_message("course_reviews.duplicate", language),
        ) from None
    except ReviewValidationError:
        raise HTTPException(
            status_code=400,
            detail=localized_message("course_reviews.invalid", language),
        ) from None
    except CourseReviewStorageError:
        raise HTTPException(
            status_code=503,
            detail=localized_message("course_reviews.storage_unavailable", language),
        ) from None
    state = review.moderation_state
    return {
        "review": review.to_public_mapping(),
        "message": localized_message(f"course_reviews.{state}", language),
    }


@app.delete("/course-reviews/{course_code}")
async def delete_my_course_review(course_code: str, request: Request, language: str = "en"):
    principal = _principal(request)
    _check_operation_limit(
        request,
        kind="course-review-delete",
        identity=principal.username,
        limit=COURSE_REVIEW_REQUESTS_PER_MINUTE,
        language=language,
    )
    store = _require_course_review_feature(language)
    try:
        deleted = await store.hard_delete_mine(course_code, author_token=principal.username)
    except ReviewValidationError:
        raise HTTPException(
            status_code=400,
            detail=localized_message("course_reviews.invalid", language),
        ) from None
    except CourseReviewStorageError:
        raise HTTPException(
            status_code=503,
            detail=localized_message("course_reviews.storage_unavailable", language),
        ) from None
    if not deleted:
        raise HTTPException(
            status_code=404,
            detail=localized_message("course_reviews.not_found", language),
        )
    return {"deleted": True, "message": localized_message("course_reviews.deleted", language)}


@app.get("/course-reviews/{course_code}/aggregate")
async def get_course_review_aggregate(course_code: str, request: Request, language: str = "en"):
    principal = _principal(request)
    _check_operation_limit(
        request,
        kind="course-review-aggregate",
        identity=principal.username,
        limit=COURSE_REVIEW_REQUESTS_PER_MINUTE,
        language=language,
    )
    store = _require_course_review_feature(language)
    try:
        aggregate = await store.aggregate(course_code)
    except ReviewValidationError:
        raise HTTPException(
            status_code=400,
            detail=localized_message("course_reviews.invalid", language),
        ) from None
    except CourseReviewStorageError:
        raise HTTPException(
            status_code=503,
            detail=localized_message("course_reviews.storage_unavailable", language),
        ) from None
    if not aggregate.available:
        return {
            "available": False,
            "message": localized_message(
                "course_reviews.aggregate_suppressed",
                language,
                minimum=aggregate.minimum_required,
            ),
        }
    return {
        "available": True,
        "courseCode": aggregate.course_code,
        "reviewCount": aggregate.review_count,
        "averages": dict(aggregate.averages),
        "distributions": {
            name: dict(values) for name, values in aggregate.distributions.items()
        },
    }


@app.post("/course-reviews/{review_id}/moderation")
async def moderate_course_review(
    review_id: str,
    payload: CourseReviewModerationPayload,
    request: Request,
    language: str = "en",
):
    principal = _authorize_admin(request)
    _check_operation_limit(
        request,
        kind="course-review-moderate",
        identity=principal.username,
        limit=COURSE_REVIEW_REQUESTS_PER_MINUTE,
        language=language,
    )
    store = _require_course_review_feature(language)
    try:
        review = await store.moderate(
            review_id,
            state=payload.state,
            reason_codes=payload.reason_codes,
        )
    except (ReviewValidationError, ModerationConflictError):
        raise HTTPException(
            status_code=409,
            detail=localized_message("course_reviews.invalid", language),
        ) from None
    except CourseReviewStorageError:
        raise HTTPException(
            status_code=503,
            detail=localized_message("course_reviews.storage_unavailable", language),
        ) from None
    return {"review": review.to_public_mapping()}


@app.get("/courses/")
async def get_courses(search: str = "", limit: int = 200):
    return {"courses": await list_courses(search=search, limit=limit)}


@app.get("/schedule/sections")
async def search_schedule_sections(
    term: str | None = None,
    search: str = "",
    limit: int = 80,
    language: str = "tr",
):
    """Bounded search over the immutable official SUIS schedule snapshot."""
    if len(search) > 120:
        raise HTTPException(status_code=400, detail="search cannot exceed 120 characters")
    if language not in {"tr", "en"}:
        raise HTTPException(status_code=400, detail="language must be tr or en")
    try:
        return schedule_planner.search_sections_payload(
            term=term,
            search=search,
            limit=limit,
            language=language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/schedule/courses/{course_code}/sections")
async def get_schedule_course_sections(
    course_code: str,
    term: str | None = None,
    language: str = "tr",
):
    """Return every lecture/lab/recitation option for one exact course."""
    if len(course_code) > 30:
        raise HTTPException(status_code=400, detail="course_code cannot exceed 30 characters")
    if language not in {"tr", "en"}:
        raise HTTPException(status_code=400, detail="language must be tr or en")
    try:
        return schedule_planner.course_sections_payload(
            course_code,
            term=term,
            language=language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (FileNotFoundError, LookupError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/users/{username}/courses")
async def get_selected_courses(username: str, request: Request):
    _authorize_user(request, username)
    return {"courses": await get_user_courses(username)}


@app.put("/users/{username}/courses")
async def save_selected_courses(username: str, payload: CourseSelectionPayload, request: Request):
    _authorize_user(request, username)
    try:
        courses = await set_user_courses(username, payload.course_ids, payload.statuses, payload.grades)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"courses": courses}


@app.post("/users/{username}/transcript")
async def upload_transcript(username: str, request: Request, file: UploadFile = File(...)):
    """Parse an official Sabanci transcript PDF and immediately apply its completed courses +
    grades to the student's course history -- no separate "add" step. The upload itself and a
    parse summary are stored for provenance; the courses are the source of truth from then on.
    """
    _authorize_user(request, username)
    if (file.content_type or "").lower() not in ("application/pdf", "application/x-pdf", "binary/octet-stream"):
        raise HTTPException(status_code=400, detail="Only PDF transcripts are supported")
    pdf_bytes = await file.read()
    max_bytes = 15 * 1024 * 1024
    if len(pdf_bytes) > max_bytes:
        raise HTTPException(status_code=400, detail="Transcript file is too large")
    try:
        parsed = transcript_parser.parse_transcript(pdf_bytes)
    except Exception as exc:  # pypdf raises assorted, undocumented exceptions on malformed PDFs
        logger.warning("Transcript parse failed for %s: %s", username, exc)
        raise HTTPException(status_code=422, detail="Could not read this PDF as a Sabanci transcript") from exc
    if not parsed.courses:
        raise HTTPException(status_code=422, detail="No courses were recognised in this transcript")

    summary = await save_transcript(
        username,
        filename=file.filename or "transcript.pdf",
        content_type=file.content_type or "application/pdf",
        pdf_bytes=pdf_bytes,
        parsed=parsed,
    )
    applied = await apply_transcript_courses(username, parsed.courses)

    # The transcript's own "Program :" line is official-source evidence of the student's current
    # major -- more authoritative than a stale/never-set profile value. Only ever act on a
    # confidently resolved code (fail-closed, per roadmap section 1: never guess); an unresolved
    # hint or an already-matching major leaves the stored profile untouched.
    profile_major_update: dict[str, str] | None = None
    resolved_major = curriculum_registry.resolve_program_code(parsed.program_hint)
    if resolved_major:
        current_profile = await get_academic_profile(username)
        if (current_profile.get("major") or "").strip().upper() != resolved_major:
            await set_academic_profile(username, {"major": resolved_major})
            profile_major_update = {
                "from": current_profile.get("major"),
                "to": resolved_major,
            }

    return {
        "summary": summary,
        "matched_course_codes": applied["matched"],
        "unmatched_course_codes": applied["unmatched"],
        "courses": applied["courses"],
        "profile_major_update": profile_major_update,
    }


@app.get("/users/{username}/transcript")
async def get_transcript_summary(username: str, request: Request):
    _authorize_user(request, username)
    summary = await get_latest_transcript_summary(username)
    return {"transcript": summary}


@app.get("/users/{username}/gpa")
async def get_user_gpa(username: str, request: Request):
    _authorize_user(request, username)
    return await compute_gpa(username)


@app.get("/users/{username}/schedule")
async def get_saved_schedule(username: str, request: Request):
    _authorize_user(request, username)
    return await get_user_schedule(username)


@app.put("/users/{username}/schedule")
async def save_user_schedule(username: str, payload: ScheduleSavePayload, request: Request):
    _authorize_user(request, username)
    try:
        schedule = schedule_planner.validate_schedule_payload(payload.schedule.model_dump())
        return await set_user_schedule(
            username,
            schedule,
            expected_revision=payload.expected_revision,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ScheduleRevisionConflict as exc:
        raise HTTPException(
            status_code=409,
            detail={"message": str(exc), "current": exc.current},
        ) from exc


@app.get("/users/{username}/profile")
async def get_profile(username: str, request: Request):
    _authorize_user(request, username)
    return {"profile": await get_academic_profile(username)}


@app.get("/users/{username}/usage")
async def get_usage(username: str, request: Request):
    """Expose the privacy-preserving daily question allowance used by the chat header.

    The underlying controller stores only versioned HMAC identifiers. The count measures answered
    questions, including the deterministic ones, because that is what a student experiences as
    "asking something" and a meter that ignored them sat at zero through most of a session.
    Refused requests still cost nothing: content-safety and guardrail blocks return before the
    reservation is taken, so abuse can never consume a student's allowance. Token and cost
    reconciliation is unchanged, so a deterministic answer settles at zero tokens and zero spend.
    """
    _authorize_user(request, username)
    if _is_limit_exempt_username(username):
        now = datetime.now(timezone.utc)
        next_midnight = datetime.combine(
            now.date() + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc
        )
        return {
            "limit": DAILY_PROVIDER_REQUEST_QUOTA,
            "used": 0,
            "remaining": DAILY_PROVIDER_REQUEST_QUOTA,
            "resets_at": next_midnight.isoformat().replace("+00:00", "Z"),
            "exempt": True,
            "allowed": True,
        }
    try:
        state = resource_controller.usage(username=username)
    except ResourceLimitError as exc:
        raise _resource_limit_http_exception(exc) from exc
    now = datetime.now(timezone.utc)
    next_midnight = datetime.combine(
        now.date() + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc
    )
    used = int(state.provider_requests)
    return {
        "limit": DAILY_PROVIDER_REQUEST_QUOTA,
        "used": used,
        "remaining": max(0, DAILY_PROVIDER_REQUEST_QUOTA - used),
        "resets_at": next_midnight.isoformat().replace("+00:00", "Z"),
        "exempt": False,
        "allowed": used < DAILY_PROVIDER_REQUEST_QUOTA,
    }


@app.put("/users/{username}/profile")
async def put_profile(username: str, payload: AcademicProfilePayload, request: Request):
    _authorize_user(request, username)
    updated = await set_academic_profile(username, payload.model_dump(exclude_none=True))
    return {"profile": updated}


async def _academic_tool_answer(call, *, username: str | None, language: str) -> dict | None:
    """Run one allowlisted academic tool for the signed-in student, or ask for what is missing."""

    if not username:
        return None
    profile = await get_academic_profile(username)
    program = (profile.get("major") or "").strip().upper()
    term = profile.get("curriculum_term")
    if not (program and term):
        return {
            "response": _confidence_abstention_message("profile_required", language),
            "sources": [], "source_chunk_ids": [],
            "intent": intents.COURSE_REQUIREMENT_LOOKUP,
            "profile_required": True,
            "confidence": _confidence_public("profile_required"),
        }
    completed = await get_completed_course_codes(username)
    if not completed and call.name != "category_fit":
        # A before/after credit answer on an empty record would only restate the course's credits.
        return _needs_course_history_payload(intents.COURSE_REQUIREMENT_LOOKUP, language)
    result = await _pipeline_blocking(academic_tools.run_tool, call, program, term, list(completed))
    body, _summary, structured, evidence = academic_tools.render(result, language)
    # The rendered text is checked against the tool output like any other answer.
    del evidence
    # Validator: every number and course code in the answer must come from the tool's own output.
    problems = academic_tools.verify_render(body, result) if result.status == "ok" else []
    if problems:
        logger.warning("academic tool answer failed verification (tool=%s n=%d)", call.name, len(problems))
        return None
    logger.info("academic tool=%s chosen_by=%s status=%s", call.name, call.chosen_by, result.status)
    if structured.get("view"):
        structured["view"]["context"] = academic_tools.curriculum_context(program, term, language)
    return {
        "response": body,
        "summary": "",
        "structured_content": structured,
        "sources": [
            "Deterministic degree audit",
            f"degree_requirements/{program}/{term}.jsonl",
            "course_catalog/current.jsonl",
        ],
        "source_chunk_ids": [],
        "intent": intents.COURSE_REQUIREMENT_LOOKUP,
        "tool": {"name": call.name, "chosen_by": call.chosen_by, "status": result.status},
        "confidence": _confidence_public("verified" if result.status == "ok" else "cannot_verify"),
    }


async def _suggested_plan_answer(query, *, question: str, username: str | None, language: str) -> dict | None:
    """Rows of the program's official suggested plan for the asked year, semester or course."""

    program = suggested_plan.program_in(question)
    if not program and username:
        profile = await get_academic_profile(username)
        program = (profile.get("major") or "").strip().upper()
    if not program:
        return {
            "response": _confidence_abstention_message("profile_required", language),
            "sources": [], "source_chunk_ids": [],
            "intent": intents.STUDY_PLAN,
            "profile_required": True,
            "confidence": _confidence_public("profile_required"),
        }
    result = suggested_plan.lookup(program, query)
    logger.info("suggested plan lookup program=%s track=%s status=%s", result.program, result.track, result.status)
    return {
        "response": suggested_plan.render(result, language),
        "summary": "",
        "sources": [result.corpus_document] if result.corpus_document else [],
        "source_chunk_ids": [],
        "intent": intents.STUDY_PLAN,
        "tool": {"name": "suggested_plan", "chosen_by": "parser", "status": result.status},
        "confidence": _confidence_public("verified" if result.status == "ok" else "cannot_verify"),
    }


def _local_model_error_key(error: LLMProviderError) -> str:
    """Plain reason the local model could not answer (codes come from the sanitized adapter)."""
    code = (error.code or "").lower()
    status = error.status_code or 0
    if status == 503 or "busy" in code or "rate" in code:
        return "errors.local_model_busy"
    if "timeout" in code:
        return "errors.local_model_timeout"
    if status == 400:
        return "errors.local_model_context"
    return "errors.local_model_unavailable"


@app.get("/models")
async def list_models(request: Request):
    """Models the interface may offer. The local server's health is probed with a short timeout."""
    _ = request
    return await asyncio.to_thread(model_choice.public_choices)


@app.get("/curricula/")
async def get_curricula():
    """Valid curriculum choices for the frontend selector (roadmap section 20)."""
    return {
        "programs": curriculum_registry.list_major_programs(),
        "majors": curriculum_registry.majors(),
        "minors": curriculum_registry.minors(),
    }


@app.get("/curricula/{program}")
async def get_program_curricula(program: str):
    return {"program": program.upper(), "curricula": curriculum_registry.curricula_for_program(program)}


@app.get("/users/{username}/degree-audit")
async def degree_audit_endpoint(username: str, request: Request):
    """Deterministic degree audit for the student's confirmed profile (roadmap section 14)."""
    _authorize_user(request, username)
    return await _degree_audit(username)


async def _degree_audit(username: str):
    profile = await get_academic_profile(username)
    program = (profile.get("major") or "").strip().upper()
    term = (profile.get("curriculum_term") or "").strip()
    if not program or not term:
        raise HTTPException(status_code=400, detail="Academic profile (major + curriculum_term) is not set.")
    completed = await get_completed_course_codes(username)
    return degree_audit.audit(program, term, completed)


def _tabular_download(
    rows: list[dict],
    *,
    file_format: str,
    filename: str,
    sheet_name: str,
) -> Response:
    normalized = file_format.strip().lower()
    if normalized == "csv":
        content = rows_to_csv(rows)
        media_type = "text/csv; charset=utf-8"
        extension = "csv"
    elif normalized == "xlsx":
        content = rows_to_xlsx(rows, sheet_name=sheet_name)
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        extension = "xlsx"
    else:
        raise HTTPException(status_code=400, detail="format must be csv or xlsx")
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}.{extension}"'},
    )


@app.get("/users/{username}/courses/export")
async def export_selected_courses(username: str, request: Request, format: str = "csv"):
    _authorize_user(request, username)
    selected = await get_user_courses(username)
    return _tabular_download(
        course_rows(selected),
        file_format=format,
        filename=f"advisu-{username}-courses",
        sheet_name="Course History",
    )


@app.get("/users/{username}/degree-audit/export")
async def export_degree_audit(username: str, request: Request, format: str = "xlsx"):
    _authorize_user(request, username)
    audit_result = await _degree_audit(username)
    if audit_result.get("reliability") == "unavailable":
        raise HTTPException(status_code=404, detail=audit_result.get("message"))
    return _tabular_download(
        audit_rows(audit_result),
        file_format=format,
        filename=f"advisu-{username}-degree-audit",
        sheet_name="Degree Audit",
    )


#: Serializes the CPU-bound pipeline steps (intent classification, retrieval and reranking) that
#: used to run one at a time on the event loop. Taking the same lock in worker threads keeps that
#: one-at-a-time property (lazy model loads, shared indexes) while freeing the loop.
_BLOCKING_PIPELINE_LOCK = threading.Lock()


def _serialized_pipeline_call(function, /, *args, **kwargs):
    with _BLOCKING_PIPELINE_LOCK:
        return function(*args, **kwargs)


async def _pipeline_blocking(function, /, *args, **kwargs):
    """Run a CPU-bound pipeline step so ``/ask/stream`` status events flush when they happen.

    Under ``/ask/stream`` (a progress reporter is bound) the step runs in a worker thread, so the
    event loop keeps writing status lines while retrieval or classification works; the copied
    context carries the reporter into the thread. ``POST /ask/`` and scripts keep the previous
    inline call. Both paths take the same lock, so steps never run concurrently with each other.
    The resource controller is untouched: admission and reconciliation stay on the loop and
    ``finish`` receives the explicit admission lease.
    """
    if pipeline_progress.is_reporting():
        return await asyncio.to_thread(_serialized_pipeline_call, function, *args, **kwargs)
    return _serialized_pipeline_call(function, *args, **kwargs)


#: Confidence states under which the student received no answer to the question (an abstention
#: or a provider failure). Used by ``/ask/stream`` to close the step list honestly.
_UNANSWERED_CONFIDENCE = frozenset({
    "profile_required",
    "curriculum_unavailable",
    "provider_unavailable",
    "cannot_verify",
    "safe_abstention",
})


def _answer_was_given(payload: dict) -> bool:
    if payload.get("error"):
        return False
    confidence = payload.get("confidence")
    status = confidence.get("status") if isinstance(confidence, dict) else None
    return status not in _UNANSWERED_CONFIDENCE


@app.post("/ask/")
async def ask_question(
    request: Request,
    question: str = Form(...),
    username: str | None = Form(None),
    session_id: str | None = Form(None),
    # Section 3. All four are optional: a client that posts only `question` keeps the
    # previous behaviour (hybrid_rerank). prompt_strategy/expert_mode are accepted and
    # echoed now, but stay inert until Section 4 implements the prompts module.
    mode: str | None = Form(None),
    top_k: int | None = Form(None),
    prompt_strategy: str | None = Form(None),
    expert_mode: str | None = Form(None),
    model: str | None = Form(None),
):
    retrieval_mode = retrieval_modes.normalize_mode(mode or DEFAULT_RETRIEVAL_MODE)
    context_top_k = min(max(int(top_k), 1), RETRIEVAL_CANDIDATE_K) if top_k else RERANK_TOP_K
    prompt_strategy = (prompt_strategy or DEFAULT_PROMPT_STRATEGY).strip().lower()
    expert_mode = (expert_mode or DEFAULT_EXPERT_MODE).strip().lower()
    original_question = question
    language = detect_language(original_question)
    try:
        chosen_model = model_choice.resolve(model)
    except ValueError:
        raise HTTPException(
            status_code=400, detail=localized_message("errors.unknown_model", language)
        ) from None
    # Every provider call below (deep inside the pipeline and its worker threads) uses this
    # explicit choice; there is no automatic switch to another model.
    model_choice.set_current(chosen_model)
    course_mutation: dict | None = None
    course_update_content: dict | None = None
    usage_total_tokens = 0
    usage_cost_usd: float | None = None
    provider_attempted = False
    stopped_by_client = False
    admission = None

    def _stamp(payload: dict) -> dict:
        """Every /ask response reports the configuration that produced it (needed by Section 5)."""
        payload.setdefault("mode", retrieval_mode)
        payload.setdefault("top_k", context_top_k)
        payload.setdefault("prompt_strategy", prompt_strategy)
        payload.setdefault("expert_mode", expert_mode)
        payload.setdefault(
            "model_choice",
            {"id": chosen_model.id, "label": chosen_model.label, "location": chosen_model.location},
        )
        # Whether the chosen assistant actually wrote or chose part of this answer. Deterministic
        # answers (audit, what-if tools, lookups) are computed in code and must not be credited
        # to the model in the UI.
        payload.setdefault("model_used", bool(provider_attempted))
        # Plain source names in the UI link to the official page they came from.
        if "source_links" not in payload:
            try:
                payload["source_links"] = [
                    link for link in source_links.source_links(list(payload.get("sources") or []))
                    if link.get("url")
                ]
            except Exception:  # a missing data file must not fail an answer
                logger.warning("source link lookup failed", exc_info=True)
                payload["source_links"] = []
        return payload

    if username:
        _authorize_user(request, username)
        owner = await conversation_memory.conversation_owner(session_id)
        if owner is not None and owner != username:
            raise HTTPException(status_code=403, detail="Access denied")
        if session_id and owner is None:
            _check_operation_limit(
                request,
                kind="conversation-create",
                identity=username,
                limit=CONVERSATION_CREATIONS_PER_MINUTE,
                language=language,
            )
    else:
        # Generic unauthenticated questions remain available, but they must be stateless;
        # otherwise a bearer-less caller could append to or later claim a guessed session ID.
        session_id = None

    # A reply with no language evidence ("NLP", "CS 201") continues the conversation's language
    # instead of falling back to English.
    if username and session_id and not has_language_signal(original_question):
        try:
            previous = await conversation_memory.recent_turns(session_id, username=username, limit=4)
        except RuntimeError:
            previous = []
        language = detect_language_in_context(
            original_question, [str(turn.get("user") or "") for turn in previous]
        )

    # Safety and prompt-injection checks run before quota admission and before any provider
    # reservation. A blocked unsafe request must not become an unrelated HTTP 429 just because the
    # user's model-backed quota is exhausted; it also must not spend provider budget.
    content_verdict = content_safety.classify(original_question)
    if content_verdict.blocked:
        return _stamp({
            "response": content_safety.response_for(content_verdict.category, language),
            "sources": [],
            "source_chunk_ids": [],
            "intent": intents.SAFETY_BLOCKED,
            "safety_category": content_verdict.category,
            "confidence": _confidence_public("safe_abstention"),
        })
    assessment = assess_input(original_question)
    if not assessment.allowed:
        message = refusal_message(assessment.category or "prompt_injection", language)
        return _stamp({
            "response": message,
            "sources": [],
            "source_chunk_ids": [],
            "intent": "safety_refusal",
            "refusal_reason": assessment.category,
            "confidence": _confidence_public("safe_abstention"),
        })

    # Local demo accounts are exempt from the daily/per-minute admission gate entirely.
    # Safety checks above still run, and anonymous/other users remain protected by quotas.
    is_limit_exempt_caller = _is_limit_exempt_username(username)
    if is_limit_exempt_caller:
        admission = None
    else:
        try:
            admission = resource_controller.begin(
                username=username,
                client_address=request.client.host if request.client else None,
                reservation=UsageReservation(
                    provider_requests=1,
                    # Character counts intentionally overestimate tokens.  The bounded retrieval
                    # context and retry ceiling prevent in-flight requests from crossing the daily
                    # token budget before provider telemetry can be reconciled.
                    tokens=(
                        min(len(original_question), MAX_INPUT_CHARS)
                        + context_top_k * 1_600
                        + MAX_OUTPUT_TOKENS
                    ) * (LLM_MAX_RETRIES + 1),
                    cost_microusd=PROVIDER_REQUEST_COST_RESERVATION_MICROUSD,
                ),
            )
        except ResourceLimitError as exc:
            raise _resource_limit_http_exception(exc, language=language) from exc

    try:
        logger.info("user query received (mode=%s, top_k=%s)", retrieval_mode, context_top_k)
        # Major and curriculum term can be changed conversationally and are persisted
        # immediately, just like the profile screen.
        profile_command = parse_academic_profile_command(original_question)
        if profile_command and username:
            current_profile = await get_academic_profile(username)
            profile_update, profile_error = resolve_profile_update(profile_command, current_profile)
            if profile_error:
                return _stamp({
                    "response": profile_error,
                    "summary": profile_error,
                    "sources": [],
                    "source_chunk_ids": [],
                    "intent": "academic_profile_update",
                })
            saved_profile = await set_academic_profile(username, profile_update)
            if profile_command.standalone:
                answer = (
                    f"Akademik profilin güncellendi: **{saved_profile.get('major')} / "
                    f"{saved_profile.get('degree_code')}**, müfredat dönemi "
                    f"**{saved_profile.get('curriculum_term')}**."
                )
                summary = (
                    f"Bölümün {saved_profile.get('major')}, müfredat dönemin "
                    f"{saved_profile.get('curriculum_term')} olarak kaydedildi."
                )
                answer = f"{answer}\n\n## Kısa Özet\n\n{summary}"
                await conversation_memory.append_turn(
                    session_id,
                    username=username,
                    question=original_question,
                    answer=answer,
                    intent="academic_profile_update",
                    term_code=saved_profile.get("curriculum_term"),
                    working_context_updates={"active_topic": "academic_profile"},
                )
                return _stamp({
                    "response": answer,
                    "summary": summary,
                    "structured_content": {
                        "kind": "academic_profile_update",
                        "tables": [{
                            "id": "academic-profile-update",
                            "title": "Akademik Profil",
                            "columns": [
                                {"key": "major", "label": "Bölüm"},
                                {"key": "degree_code", "label": "Program"},
                                {"key": "curriculum_term", "label": "Müfredat dönemi"},
                            ],
                            "rows": [saved_profile],
                        }],
                    },
                    "sources": [],
                    "source_chunk_ids": [],
                    "intent": "academic_profile_update",
                    "profile_updated": True,
                })

        # A course list pasted into the chat (copied from the transcript or typed as "CS 201 A,
        # MATH 101 B+") is saved like a transcript upload: completed, with the grades given.
        pasted_courses = course_paste.parse_pasted_courses(original_question) if username else None
        if pasted_courses and pasted_courses.courses:
            applied = await apply_transcript_courses(
                username,
                [dataclasses.replace(course, grade=course.grade or None) for course in pasted_courses.courses],
            )
            # The pasted rows are catalogue data (English titles), not the student's words: the
            # reply follows any framing text, else the conversation's language.
            framing = "\n".join(
                line for line in original_question.splitlines()
                if not course_commands_extract_codes(line)
            )
            try:
                earlier = await conversation_memory.recent_turns(session_id, username=username, limit=4)
            except RuntimeError:
                earlier = []
            paste_language = detect_language_in_context(
                framing, [str(turn.get("user") or "") for turn in earlier]
            ) if (framing.strip() or earlier) else language
            answer, summary = _pasted_courses_answer(applied, pasted_courses, language=paste_language)
            await conversation_memory.append_turn(
                session_id,
                username=username,
                question=f"[{len(pasted_courses.courses)} pasted courses]",
                answer=answer,
                intent="course_history_update",
                working_context_updates={"active_topic": "course_history"},
            )
            return _stamp({
                "response": answer,
                "summary": summary,
                "sources": [],
                "source_chunk_ids": [],
                "intent": "course_history_update",
                "profile_updated": True,
                "course_history": {"courses": applied.get("courses") or []},
                "confidence": _confidence_public("verified"),
            })

        # Explicit course-history statements are deterministic commands, not LLM guesses.
        # They update only the mentioned courses and preserve the rest of the profile.
        course_command = _course_history_command(original_question)
        if course_command and username:
            course_mutation = await mutate_user_courses_by_codes(
                username,
                course_command.course_codes,
                status=course_command.status,
                remove=course_command.is_remove,
            )
            course_update_content = course_update_structured_content(
                course_mutation.get("updates"),
                language=language,
            )
            if course_command.standalone:
                answer = _course_mutation_answer(course_mutation, language=language)
                answer, summary = ensure_summary_section(answer, language=language)
                await conversation_memory.append_turn(
                    session_id,
                    username=username,
                    question=original_question,
                    answer=answer,
                    intent="course_history_update",
                    course_id=course_command.course_codes[-1] if course_command.course_codes else None,
                    working_context_updates={"active_topic": "course_history"},
                )
                return _stamp(
                    {
                        "response": answer,
                        "summary": summary,
                        "structured_content": course_update_content,
                        "sources": [],
                        "source_chunk_ids": [],
                        "intent": "course_history_update",
                        "profile_updated": True,
                        "course_history": course_mutation,
                        "export_links": {
                            "csv": f"/users/{username}/courses/export?format=csv",
                            "xlsx": f"/users/{username}/courses/export?format=xlsx",
                        },
                    }
                )

        preference_exclusions = _persistent_exclusion_codes_from_text(original_question)
        if preference_exclusions and username and not _is_schedule_mutation_text(original_question):
            saved_preferences = await add_user_excluded_courses(username, preference_exclusions)
            display_codes = saved_preferences.get("excluded_courses") or [
                course_planner.display_code(code) for code in preference_exclusions
            ]
            if language == "en":
                answer = (
                    "Got it — I saved this as a course preference, not as course-history data. "
                    f"I will avoid recommending: {', '.join(display_codes)} unless you explicitly ask for it."
                )
                summary = f"Saved excluded course preference: {', '.join(display_codes)}."
            else:
                answer = (
                    "Tamam — bunu ders geçmişinden silmedim; ayrı bir ders tercihi olarak kaydettim. "
                    f"Özellikle istemediğin sürece şunları önermeyeceğim: {', '.join(display_codes)}."
                )
                summary = f"Hariç tutulacak ders tercihi kaydedildi: {', '.join(display_codes)}."
            await conversation_memory.append_turn(
                session_id,
                username=username,
                question=original_question,
                answer=answer,
                intent=intents.COURSE_RECOMMENDATION,
                working_context_updates={
                    "active_topic": "course_preferences",
                    "persistent_excluded_codes": display_codes,
                },
            )
            return _stamp({
                "response": answer,
                "summary": summary,
                "sources": [],
                "source_chunk_ids": [],
                "intent": "course_preference_update",
                "preferences": saved_preferences,
                "confidence": _confidence_public("verified"),
            })

        # LLM-only baseline: no retrieval, no student data, no sources, no profile gate.
        # It answers from model knowledge alone so the evaluation can measure what RAG adds.
        if retrieval_mode == "llm_only":
            # Provider I/O is synchronous internally. Keep it off the event loop; the provider
            # adapter enforces its own non-extendable wall-clock deadline inside this worker.
            usage_total_tokens = (len(question) + MAX_OUTPUT_TOKENS) * (LLM_MAX_RETRIES + 1)
            provider_attempted = True
            answer, provider_telemetry = await asyncio.to_thread(
                answer_without_context_with_telemetry, question
            )
            if provider_telemetry:
                if provider_telemetry.get("total_tokens") is not None:
                    usage_total_tokens = provider_telemetry.get("total_tokens")
                usage_cost_usd = provider_telemetry.get("cost_usd")
            raw_answer = str(answer or "")
            validation = validate_output(raw_answer, [])
            language_match = _output_language_matches(raw_answer, language)
            confidence = assess_confidence(
                ConfidenceSignals(
                    intent="llm_only",
                    evidence_required=False,
                    metadata_compatible=True,
                    output_schema_valid=bool(raw_answer.strip()),
                    output_language_match=language_match,
                    guardrail_passed=validation.safe,
                    citations_authorized=validation.safe,
                    provider_response_available=bool(raw_answer.strip()),
                    fallback_used=bool((provider_telemetry or {}).get("fallback_used")),
                )
            )
            if confidence.answer_allowed:
                answer = sanitize_student_answer(raw_answer)
            else:
                answer = (
                    refusal_message("unsafe_output", language)
                    if confidence.status == "safe_abstention"
                    else _confidence_abstention_message(confidence.status, language)
                )
            answer, summary = ensure_summary_section(answer, language=language)
            await conversation_memory.append_turn(
                session_id,
                username=username,
                question=original_question,
                answer=answer,
                intent="llm_only",
            )
            return _stamp({
                "response": answer,
                "summary": summary,
                "sources": [],
                "source_chunk_ids": [],
                "intent": "llm_only",
                "warning": retrieval_modes.LLM_ONLY_WARNING,
                "security_filtered": not validation.safe,
                "confidence": _confidence_public(confidence.status),
            })

        # Bounded session memory: resolve "this course" style follow-ups (roadmap section 19).
        working_context = await conversation_memory.get_working_context(
            session_id, username=username
        )
        prior_turns = await conversation_memory.recent_turns(
            session_id, username=username, limit=3
        )
        # Standalone query rewriting (docs/intent_benchmark_202612.md): a follow-up such as
        # "peki önkoşulu ne?" / "what about CS 301?" becomes a standalone question carrying the
        # course code, deterministically and without a provider call, so classification, the
        # official course lookups and retrieval all see the course. It replaced the English
        # "(the course being referred to is X)" suffix, which won fewer follow-ups on the frozen
        # follow-up benchmark. Answer language was fixed from original_question above.
        prior_user_question = str(prior_turns[-1].get("user") or "") if prior_turns else None
        standalone = conversation_memory.rewrite_standalone(
            question, working_context, prior_user_question
        )
        if standalone.changed:
            logger.info("follow-up rewritten (rule=%s)", standalone.rule)
            question = standalone.text

        intent_decision = await _pipeline_blocking(_detect_intent, question)
        detected_intent = intent_decision.intent
        classifier_confident = intent_decision.confident
        resolved_intent = _resolve_intent(
            question, detected_intent, working_context, classifier_confident=classifier_confident
        )
        route = route_query(
            question,
            resolved_intent,
            trust_resolved=classifier_confident,
            base=(detected_intent, intent_decision.confidence),
        )
        intent = resolved_intent if resolved_intent == intents.MINOR else route.intent
        logger.info(
            "detected intent=%s (source=%s confident=%s) resolved intent=%s route intent=%s "
            "document_types=%s confidence=%.3f",
            detected_intent,
            intent_decision.source,
            classifier_confident,
            resolved_intent,
            intent,
            route.document_types,
            route.confidence,
        )

        # "CS 412'de değerlendirme nasıl?" when the official syllabus record has no grading or
        # textbook section: state the absence instead of letting the model invent one
        # (modules/syllabus_facts.py). A syllabus that may cover it goes on to retrieval.
        syllabus_query = syllabus_facts.parse(original_question)
        syllabus_absence = syllabus_facts.check(syllabus_query) if syllabus_query else None
        if syllabus_absence is not None:
            logger.info("syllabus absence course=%s aspect=%s term=%s", syllabus_absence.course, syllabus_absence.aspect, syllabus_absence.term)
            absence_answer = {
                "response": syllabus_facts.render(syllabus_absence, language),
                "summary": "",
                "sources": list(syllabus_absence.chunk_ids),
                "source_chunk_ids": list(syllabus_absence.chunk_ids),
                "intent": intents.COURSE_DETAIL,
                "tool": {"name": "syllabus_facts", "chosen_by": "parser", "status": "absent"},
                "confidence": _confidence_public("verified"),
            }
            await conversation_memory.append_turn(
                session_id, username=username, question=original_question,
                answer=absence_answer["response"], intent=absence_answer["intent"],
            )
            return _stamp(absence_answer)

        # Minor requirements and "does CS 412 count toward the X minor?" come straight from the
        # official minor profile and pools (modules/minor_lookup.py), never from generation.
        minor_query = minor_lookup.parse(original_question)
        if minor_query is not None:
            entry_term = None
            if username and not minor_query.term:
                entry_term = (await get_academic_profile(username)).get("curriculum_term")
            minor_result = minor_lookup.lookup(minor_query, entry_term)
            logger.info("minor lookup code=%s term=%s status=%s", minor_result.code, minor_result.term, minor_result.status)
            minor_answer = {
                "response": minor_lookup.render(minor_result, language),
                "summary": "",
                "sources": [minor_result.source_document] if minor_result.source_document else [],
                "source_chunk_ids": [],
                "intent": intents.MINOR,
                "tool": {"name": "minor_lookup", "chosen_by": "parser", "status": minor_result.status},
                "confidence": _confidence_public("verified" if minor_result.status in {"ok", "unknown"} else "cannot_verify"),
            }
            await conversation_memory.append_turn(
                session_id, username=username, question=original_question,
                answer=minor_answer["response"], intent=minor_answer["intent"],
            )
            return _stamp(minor_answer)

        # "Önerilen ders planında 3. yılda hangi dersler var?" is a lookup in the official
        # advisory plan, not a next-term recommendation (modules/suggested_plan.py).
        plan_query = suggested_plan.parse(original_question)
        if plan_query is not None:
            plan_answer = await _suggested_plan_answer(
                plan_query, question=original_question, username=username, language=language
            )
            if plan_answer is not None:
                await conversation_memory.append_turn(
                    session_id, username=username, question=original_question,
                    answer=plan_answer["response"], intent=plan_answer["intent"],
                )
                return _stamp(plan_answer)

        # Free-form "what if" questions ("CS 300 alırsam kredim ne olur?", "MATH 306 temel bilimi
        # doldurur mu?", "ENS 208 mi MATH 306 mı?") go to typed, allowlisted academic tools that run
        # the degree audit on a copy of the record (modules/academic_tools.py). The parser decides
        # first; only an unresolved what-if shape asks the model to pick a tool.
        tool_call = academic_tools.parse_tool_call(question)
        if tool_call is None and username and academic_tools.looks_like_whatif(question):
            from modules.llm import _build_llm

            def _invoke_tool_choice(prompt: str) -> str:
                return str(getattr(_build_llm().invoke(prompt), "content", ""))

            provider_attempted = True
            tool_call = await asyncio.to_thread(
                academic_tools.choose_tool_with_model, question, _invoke_tool_choice
            )
        if tool_call is not None:
            tool_answer = await _academic_tool_answer(
                tool_call, username=username, language=language
            )
            if tool_answer is not None:
                await conversation_memory.append_turn(
                    session_id, username=username, question=original_question,
                    answer=tool_answer["response"], intent=tool_answer["intent"],
                )
                return _stamp(tool_answer)

        early_official_answer = _official_lookup_answer(
            question, language, resolved_intent, classifier_confident
        )

        if (
            _should_redirect_without_retrieval(
                question, intent, classifier_confident=classifier_confident
            )
            and early_official_answer is None
        ):
            answer, summary = ensure_summary_section(
                localized_message("fallback.non_academic", language),
                language=language,
            )
            await conversation_memory.append_turn(
                session_id,
                username=username,
                question=original_question,
                answer=answer,
                intent=intents.OTHER,
            )
            return _stamp({
                "response": answer,
                "summary": summary,
                "sources": [],
                "source_chunk_ids": [],
                "intent": intents.OTHER,
                "confidence": _confidence_public("safe_abstention"),
            })

        official_answer = early_official_answer
        if official_answer is not None:
            await conversation_memory.append_turn(
                session_id,
                username=username,
                question=original_question,
                answer=official_answer.body,
                intent=official_answer.intent,
                course_id=official_answer.course_id,
                sources=official_answer.sources,
                working_context_updates={
                    "active_topic": (
                        "instructor_teaching_lookup"
                        if official_answer.intent == intents.INSTRUCTOR_TEACHING_LOOKUP
                        else "instructor_profile_lookup"
                        if official_answer.intent == intents.INSTRUCTOR_PROFILE_LOOKUP
                        else "course_detail"
                    ),
                    "last_course_id": official_answer.course_id,
                },
            )
            return _stamp({
                "response": official_answer.body,
                "summary": official_answer.summary,
                "sources": official_answer.sources,
                "source_chunk_ids": official_answer.source_chunk_ids,
                "intent": official_answer.intent,
                "confidence": _confidence_public(official_answer.confidence_status),
            })

        # Student academic profile (roadmap section 8) drives profile-scoped retrieval.
        profile = await get_academic_profile(username) if username else {}
        program = (profile.get("major") or "").strip().upper()
        user_preferences = await get_user_preferences(username) if username else {}
        stored_preference_exclusions = _preference_excluded_codes(user_preferences)

        # Response-contract follow-ups over the latest persisted schedule. These are not fresh
        # schedule-generation requests: "only CRNs" and "is there a conflict?" must answer from
        # the already revised schedule and must not resurrect an older timetable.
        if username and (
            _is_crn_only_request(original_question, working_context)
            or _is_schedule_conflict_request(original_question, working_context)
            or _is_schedule_replacement_request(original_question, working_context)
            or _is_schedule_summary_request(original_question, working_context)
        ):
            try:
                stored_schedule = await get_user_schedule(username)
            except Exception:
                stored_schedule = {"schedule": None}
                logger.exception("Could not load saved schedule for scoped schedule follow-up")
            saved_payload = _schedule_payload_from_store(stored_schedule)
            if not saved_payload:
                body = (
                    "Önce son programı bulamadım; lütfen önce bir haftalık program oluştur."
                    if language == "tr"
                    else "I could not find a latest saved schedule; please generate a weekly schedule first."
                )
                summary = body
                followup_intent = (
                    intents.SCHEDULE_CRN_LOOKUP
                    if _is_crn_only_request(original_question, working_context)
                    else intents.SCHEDULE_CONFLICT_LOOKUP
                    if _is_schedule_conflict_request(original_question, working_context)
                    else intents.WEEKLY_SCHEDULE
                )
                return _stamp({
                    "response": body,
                    "summary": summary,
                    "sources": [],
                    "source_chunk_ids": [],
                    "intent": followup_intent,
                    "confidence": _confidence_public("cannot_verify"),
                })
            if _is_crn_only_request(original_question, working_context):
                body, summary = _schedule_crns_only_response(saved_payload, language=language)
                followup_intent = intents.SCHEDULE_CRN_LOOKUP
                structured_followup = {
                    "kind": "schedule_crns",
                    "crns": body.split() if body and re.fullmatch(r"(?:\d+\s*)+", body) else [],
                }
            elif _is_schedule_conflict_request(original_question, working_context):
                body, summary = _schedule_conflict_response(saved_payload, language=language)
                followup_intent = intents.SCHEDULE_CONFLICT_LOOKUP
                structured_followup = {
                    "kind": "schedule_conflicts",
                    "conflicts": list(saved_payload.get("conflicts") or []),
                }
            elif _is_schedule_replacement_request(original_question, working_context):
                body, summary = _schedule_replacement_response(
                    saved_payload,
                    original_question,
                    language=language,
                    working_context=working_context,
                )
                followup_intent = intents.WEEKLY_SCHEDULE
                structured_followup = None
            else:
                body, summary = _schedule_short_summary_response(saved_payload, language=language)
                followup_intent = intents.WEEKLY_SCHEDULE
                structured_followup = None
            await conversation_memory.append_turn(
                session_id,
                username=username,
                question=original_question,
                answer=body,
                intent=followup_intent,
                term_code=saved_payload.get("term"),
                sources=["Latest saved weekly schedule"],
                working_context_updates={
                    "active_topic": "weekly_schedule",
                    "last_intent": intents.WEEKLY_SCHEDULE,
                    "last_schedule_term": saved_payload.get("term"),
                    "last_schedule_course_ids": [
                        course.get("course_id")
                        for course in saved_payload.get("courses") or []
                        if isinstance(course, dict) and course.get("course_id")
                    ],
                },
            )
            return _stamp({
                "response": body,
                "summary": summary,
                "schedule": saved_payload,
                "structured_content": structured_followup,
                "sources": ["Latest saved weekly schedule"],
                "source_chunk_ids": [],
                "intent": followup_intent,
                "confidence": _confidence_public("verified"),
            })

        if requirement_lookup.is_lookup_question(question):
            course_code = requirement_lookup.extract_course_code(question)
            if not (username and program and profile.get("curriculum_term")):
                return _stamp({
                    "response": localized_message("confidence.profile_required", language),
                    "sources": [],
                    "source_chunk_ids": [],
                    "intent": requirement_lookup.COURSE_REQUIREMENT_LOOKUP,
                    "profile_required": True,
                    "confidence": _confidence_public("profile_required"),
                })
            lookup = requirement_lookup.lookup(
                program=program,
                curriculum_term=profile["curriculum_term"],
                course_code=course_code or "",
                language=language,
            )
            if lookup is None:
                return _stamp({
                    "response": _confidence_abstention_message("curriculum_unavailable", language),
                    "sources": [],
                    "source_chunk_ids": [],
                    "intent": requirement_lookup.COURSE_REQUIREMENT_LOOKUP,
                    "curriculum_unavailable": True,
                    "confidence": _confidence_public("curriculum_unavailable"),
                })
            rendered = requirement_lookup.render_answer(
                lookup,
                program=program,
                curriculum_term=profile["curriculum_term"],
                language=language,
            )
            await conversation_memory.append_turn(
                session_id,
                username=username,
                question=original_question,
                answer=rendered.body,
                intent=requirement_lookup.COURSE_REQUIREMENT_LOOKUP,
                course_id=lookup.course_code,
                term_code=profile.get("curriculum_term"),
                sources=rendered.sources,
                working_context_updates={
                    "active_topic": "course_requirement_lookup",
                    "last_course_id": lookup.course_code,
                },
            )
            return _stamp({
                "response": rendered.body,
                "summary": rendered.summary,
                "sources": rendered.sources,
                "source_chunk_ids": rendered.source_chunk_ids,
                "intent": requirement_lookup.COURSE_REQUIREMENT_LOOKUP,
                "confidence": _confidence_public(lookup.confidence_status),
            })

        official_answer = _official_lookup_answer(
            question, language, resolved_intent, classifier_confident
        )
        if official_answer is not None:
            await conversation_memory.append_turn(
                session_id,
                username=username,
                question=original_question,
                answer=official_answer.body,
                intent=official_answer.intent,
                course_id=official_answer.course_id,
                sources=official_answer.sources,
                working_context_updates={
                    "active_topic": (
                        "instructor_teaching_lookup"
                        if official_answer.intent == intents.INSTRUCTOR_TEACHING_LOOKUP
                        else "instructor_profile_lookup"
                        if official_answer.intent == intents.INSTRUCTOR_PROFILE_LOOKUP
                        else "course_detail"
                    ),
                    "last_course_id": official_answer.course_id,
                },
            )
            return _stamp({
                "response": official_answer.body,
                "summary": official_answer.summary,
                "sources": official_answer.sources,
                "source_chunk_ids": official_answer.source_chunk_ids,
                "intent": official_answer.intent,
                "confidence": _confidence_public(official_answer.confidence_status),
            })

        if _should_redirect_without_retrieval(question, intent, classifier_confident=classifier_confident):
            answer, summary = ensure_summary_section(
                localized_message("fallback.non_academic", language),
                language=language,
            )
            return _stamp({
                "response": answer,
                "summary": summary,
                "sources": [],
                "source_chunk_ids": [],
                "intent": intents.OTHER,
                "confidence": _confidence_public("safe_abstention"),
            })

        # ---- Major-selection mini-test (deterministic; never mixes RAG or graduation audit) ----
        # "Which major should I choose?" runs a bounded questionnaire and returns ONE definitive
        # best-fit program. Turn 1 asks the questions; the student's reply is scored in code.
        wc = working_context or {}
        if wc.get("major_quiz_pending") and major_advisor.looks_like_answers(question):
            rec = major_advisor.evaluate(question, current_major=program, language=language)
            await conversation_memory.append_turn(
                session_id, username=username, question=original_question, answer=rec.body,
                intent=intents.MAJOR_SELECTION,
                working_context_updates={"major_quiz_pending": False, "recommended_major": rec.best},
            )
            return _stamp({
                "response": rec.body, "summary": rec.summary,
                "sources": [], "source_chunk_ids": [], "intent": intents.MAJOR_SELECTION,
            })
        if (
            resolved_intent == intents.MAJOR_SELECTION
            and major_advisor.is_major_question(original_question)
            and not wc.get("major_quiz_pending")
        ):
            quiz = major_advisor.build_quiz(language)
            await conversation_memory.append_turn(
                session_id, username=username, question=original_question, answer=quiz,
                intent=intents.MAJOR_SELECTION,
                working_context_updates={"major_quiz_pending": True},
            )
            return _stamp({
                "response": quiz, "sources": [], "source_chunk_ids": [], "intent": intents.MAJOR_SELECTION,
            })

        graduation_plan_intent = resolved_intent == intents.GRADUATION_PLAN
        if graduation_plan_intent:
            intent = "graduation_plan"
        schedule_intent = resolved_intent == intents.WEEKLY_SCHEDULE
        if schedule_intent:
            intent = intents.WEEKLY_SCHEDULE
        graduation_intent = intent == intents.GRADUATION_STATUS
        recommendation_intent = intent == intents.COURSE_RECOMMENDATION

        # "Which basic-science / area-elective courses can I take?" lists the official pool for the
        # student's program and entry term, minus completed courses, prerequisite-checked and
        # ranked by what is offered this term. A bare interest reply right after such a list
        # ("NLP") narrows the same category instead of starting a generic recommendation.
        listing_category = (
            course_finder.detect_category(original_question)
            if course_finder.is_category_listing_question(original_question)
            else None
        )
        if (
            listing_category is None
            and _is_short_interest_area(question)
            and wc.get("active_topic") == "category_courses"
            and wc.get("last_category") in course_finder.CATEGORIES
        ):
            listing_category = str(wc["last_category"])
        if listing_category and not schedule_intent:
            if not (username and program and profile.get("curriculum_term")):
                return _stamp({
                    "response": _confidence_abstention_message("profile_required", language),
                    "sources": [], "source_chunk_ids": [], "intent": intents.COURSE_RECOMMENDATION,
                    "profile_required": True,
                    "confidence": _confidence_public("profile_required"),
                })
            completed = await get_completed_course_codes(username)
            category_interest_keys = _extract_interest_keys(question)
            category_result = course_finder.find_category_courses(
                program,
                profile["curriculum_term"],
                listing_category,
                completed,
                interest_codes=_interest_codes_for_keys(category_interest_keys),
                academic_year=profile.get("academic_year"),
            )
            if category_result.status == "ok":
                body, summary, _category_table = course_finder.render_category_courses(
                    category_result,
                    language=language,
                    interest_label=_interest_display_label(category_interest_keys),
                )
                await conversation_memory.append_turn(
                    session_id, username=username, question=original_question, answer=body,
                    intent=intents.COURSE_RECOMMENDATION, term_code=profile.get("curriculum_term"),
                    working_context_updates={
                        "active_topic": "category_courses",
                        "last_category": listing_category,
                        **({"last_interest_keys": category_interest_keys} if category_interest_keys else {}),
                    },
                )
                # The list already opens with what is left; a closing recap would repeat it.
                del summary
                return _stamp({
                    "response": body,
                    "summary": "",
                    "structured_content": {"kind": "category_courses", "tables": []},
                    "sources": course_finder.category_sources(program, profile["curriculum_term"]),
                    "source_chunk_ids": [],
                    "intent": intents.COURSE_RECOMMENDATION,
                    "confidence": _confidence_public("verified"),
                })
            if category_result.status == "unavailable":
                return _stamp({
                    "response": _confidence_abstention_message("curriculum_unavailable", language),
                    "sources": [], "source_chunk_ids": [], "intent": intents.COURSE_RECOMMENDATION,
                    "curriculum_unavailable": True,
                    "confidence": _confidence_public("curriculum_unavailable"),
                })
        if (
            recommendation_intent
            and not classifier_confident
            and not ACADEMIC_TOPIC_RE.search(question or "")
            and not _has_interest_area(question)
        ):
            answer, summary = ensure_summary_section(
                localized_message("fallback.non_academic", language),
                language=language,
            )
            return _stamp({
                "response": answer,
                "summary": summary,
                "sources": [],
                "source_chunk_ids": [],
                "intent": intents.OTHER,
                "confidence": _confidence_public("safe_abstention"),
            })
        # A recommendation without a stated interest is answered in general first (see the
        # planner branch below); the interest question comes at the end as an invitation, never
        # as a gate that withholds the answer.
        if recommendation_intent and not (
            username and program and profile.get("curriculum_term")
        ):
            # A prose-only planner context is not an enforcement layer. Without an authenticated,
            # complete profile there is no safe completed-course/prerequisite/year basis, so no
            # model-authored course list may be returned.
            return _stamp({
                "response": localized_message("confidence.profile_required", language),
                "sources": [],
                "source_chunk_ids": [],
                "intent": intent,
                "profile_required": True,
                "confidence": _confidence_public("profile_required"),
            })
        if intent == "review":
            # Legacy instructor-review/chat-group data is outside the consent and product boundary,
            # and this also catches gossip/rumor-flavored questions about an instructor (opinion
            # words like "nasıl biri"/"zor mu" or a named instructor). Either way, no instructor
            # opinion corpus is retrieved or summarized -- but the redirect is a warm, human
            # sentence rather than an internal-sounding "feature is disabled" message, since a
            # student asking this is not the audience for that detail.
            return _stamp({
                "response": localized_message("chat.instructor_opinion_redirect", language),
                "sources": [],
                "source_chunk_ids": [],
                "intent": "review_disabled",
            })

        # Missing-data / missing-profile safety for authoritative intents (roadmap section 15).
        gate = check_profile(intents.GRADUATION_STATUS if graduation_plan_intent else intent, profile)
        if not gate.ok:
            gate_status = "curriculum_unavailable" if gate.data_unavailable else "profile_required"
            return _stamp({
                "response": _confidence_abstention_message(gate_status, language),
                "sources": [],
                "source_chunk_ids": [],
                "intent": intent,
                "profile_required": bool(gate.missing_fields),
                "curriculum_unavailable": gate.data_unavailable,
                "confidence": _confidence_public(gate_status),
            })

        # Deterministic, balanced course recommendation. The recommendation must be correct and
        # student-specific, not LLM-invented: the planner reads the student's completed courses +
        # the official requirement file and returns a prerequisite-eligible, difficulty-balanced
        # set (no hallucinated courses, canonical names, choice pools de-duplicated). Only runs
        # only when the profile is complete enough to be authoritative. Incomplete profiles have
        # already abstained at the fail-closed profile gate above and never reach the LLM.
        if recommendation_intent and program and profile.get("curriculum_term") and username:
            completed = await get_completed_course_codes(username)
            interest_keys = _resolve_interest_keys(question, wc)
            interest_key = interest_keys[0] if interest_keys else None
            interest_codes = _interest_codes_for_keys(interest_keys)
            # "Mezun olana kadar hangi dersleri almalıyım" is a different question from "what
            # should I take next term": it wants the full remaining roadmap across every
            # category, not one 15-SU-floored, registration-ready term. Detected from either the
            # current message or a same-topic follow-up (last_interest_key/active_topic already
            # carry the rest of the context forward the same way interest does).
            until_graduation_mode = bool(
                UNTIL_GRAD_RECOMMENDATION_RE.search(original_question)
            ) or wc.get("active_topic") == "graduation_roadmap"
            if until_graduation_mode:
                target_courses, minimum_su, strict_count = 20, 0, False
            else:
                target_courses, minimum_su, strict_count = _recommendation_preferences(question)
            excluded_codes = _merge_excluded_codes(
                set(_schedule_excluded_codes(original_question, wc)),
                wc,
            ) | stored_preference_exclusions
            plan = course_planner.build_plan(
                program,
                profile["curriculum_term"],
                completed,
                interest_codes,
                target=target_courses,
                minimum_su_credits=minimum_su,
                exact_course_count=strict_count,
                max_courses=20 if until_graduation_mode else 8,
                balance_by_subject=not until_graduation_mode,
                academic_year=profile.get("academic_year"),
                excluded_codes=sorted(excluded_codes),
            )
            plan_errors = course_planner.validate_proposed_plan(
                [{"code": item.code} for item in plan.recommended],
                completed_codes=completed,
                stage=plan.stage,
                # The default 18-SU ceiling is a single-term sanity check; a full until-graduation
                # roadmap is expected to exceed it (that is the whole point of asking for it), so
                # it must not be validated against a per-term limit it was never trying to meet.
                maximum_su_credits=999 if until_graduation_mode else 18,
            )
            if not plan.has_official_data:
                return _stamp({
                    "response": _confidence_abstention_message("curriculum_unavailable", language),
                    "sources": [],
                    "source_chunk_ids": [],
                    "intent": intents.COURSE_RECOMMENDATION,
                    "confidence": _confidence_public("curriculum_unavailable"),
                })
            if plan_errors:
                logger.error("deterministic recommendation validation failed (%s errors)", len(plan_errors))
                return _stamp({
                    "response": _confidence_abstention_message("cannot_verify", language),
                    "sources": [],
                    "source_chunk_ids": [],
                    "intent": intents.COURSE_RECOMMENDATION,
                    "confidence": _confidence_public("cannot_verify"),
                })
            # Derive the display label from the already-resolved interest_key (current question
            # or the persisted fallback), not by re-parsing only the current question -- a later
            # turn using the carried-over interest must still show which area it applied.
            interest_display_label = _interest_display_label(interest_keys)
            body, summary = course_planner.render_plan(
                plan,
                language=language,
                interest_label=interest_display_label,
                until_graduation=until_graduation_mode,
            )
            if not interest_keys and not until_graduation_mode:
                body = f"{body}\n\n{localized_message('recommendation.invite_interest', language)}"
            rec_result = _stamp({
                "response": body,
                "summary": summary,
                # The full-roadmap answer is a plain list by request -- a per-term registration
                # table (CRN-shaped columns) doesn't fit "what's left until graduation."
                "structured_content": (
                    None if until_graduation_mode
                    else course_planner.plan_structured_content(plan, language=language)
                ),
                "sources": [
                    "Deterministic academic-stage planner",
                    f"degree_requirements/{program}/{profile['curriculum_term']}.jsonl",
                ],
                "source_chunk_ids": [],
                "intent": intents.COURSE_RECOMMENDATION,
                "confidence": _confidence_public("verified"),
            })
            context_updates = {
                "active_topic": "graduation_roadmap" if until_graduation_mode else "course_recommendation",
            }
            if interest_key:
                context_updates["last_interest_key"] = interest_key
            if interest_keys:
                context_updates["last_interest_keys"] = interest_keys
            if excluded_codes:
                context_updates["persistent_excluded_codes"] = [
                    course_planner.display_code(code) for code in sorted(excluded_codes)
                ]
            await conversation_memory.append_turn(
                session_id, username=username, question=original_question, answer=body,
                intent=intents.COURSE_RECOMMENDATION, term_code=profile.get("curriculum_term"),
                working_context_updates=context_updates,
            )
            return rec_result

        # Menu option 5: a REAL, conflict-free weekly timetable with CRNs. Builds the same balanced
        # course set as the recommendation, then attaches official SUIS section/time data and
        # resolves overlaps in code. The response carries the CRN list for copy + Excel export.
        if schedule_intent and username:
            if not (program and profile.get("curriculum_term")):
                return _stamp({
                    "response": _confidence_abstention_message("profile_required", language),
                    "sources": [], "source_chunk_ids": [], "intent": intents.WEEKLY_SCHEDULE,
                    "profile_required": True,
                    "confidence": _confidence_public("profile_required"),
                })
            completed = await get_completed_course_codes(username)
            interest_keys = _resolve_interest_keys(question, wc)
            interest_key = interest_keys[0] if interest_keys else None
            interest_codes = _interest_codes_for_keys(interest_keys)
            current_excluded_codes = set(_schedule_excluded_codes(original_question, wc))
            excluded_codes = _merge_excluded_codes(current_excluded_codes, wc) | stored_preference_exclusions
            if current_excluded_codes and PERSISTENT_COURSE_EXCLUSION_RE.search(original_question or ""):
                saved_preferences = await add_user_excluded_courses(username, sorted(current_excluded_codes))
                stored_preference_exclusions = _preference_excluded_codes(saved_preferences)
                excluded_codes |= stored_preference_exclusions
            stored_schedule: dict | None = None
            saved_payload: dict | None = None
            if (
                current_excluded_codes
                or SCHEDULE_CRN_ONLY_RE.search(original_question or "")
                or SCHEDULE_CONFLICT_CHECK_RE.search(original_question or "")
            ):
                try:
                    stored_schedule = await get_user_schedule(username)
                except Exception:
                    stored_schedule = {"schedule": None}
                    logger.exception("Could not load saved schedule for chat follow-up")
                candidate_payload = (
                    stored_schedule.get("schedule")
                    if isinstance(stored_schedule, dict)
                    else None
                )
                if isinstance(candidate_payload, dict):
                    saved_payload = candidate_payload
            if saved_payload and SCHEDULE_CRN_ONLY_RE.search(original_question or ""):
                crns = _schedule_payload_crns(saved_payload)
                if language == "en":
                    body = "Final CRNs: " + (" ".join(crns) if crns else "No CRNs are saved for the current schedule.")
                    summary = f"{len(crns)} CRNs from the latest saved schedule."
                else:
                    body = "Son programın CRN'leri: " + (" ".join(crns) if crns else "Mevcut kayıtlı programda CRN bulamadım.")
                    summary = f"Son kayıtlı programdan {len(crns)} CRN verdim."
                await conversation_memory.append_turn(
                    session_id,
                    username=username,
                    question=original_question,
                    answer=body,
                    intent=intents.WEEKLY_SCHEDULE,
                    term_code=profile.get("curriculum_term"),
                    working_context_updates={
                        "active_topic": "weekly_schedule",
                        "last_interest_key": interest_key,
                        "last_interest_keys": interest_keys,
                        "persistent_excluded_codes": [
                            course_planner.display_code(code) for code in sorted(excluded_codes)
                        ],
                    },
                )
                return _stamp({
                    "response": body,
                    "summary": summary,
                    "schedule": saved_payload,
                    "structured_content": {"kind": "course_schedule_crns", "crns": crns},
                    "sources": ["Latest saved weekly schedule"],
                    "source_chunk_ids": [],
                    "intent": intents.WEEKLY_SCHEDULE,
                    "confidence": _confidence_public("verified"),
                })
            if saved_payload and SCHEDULE_CONFLICT_CHECK_RE.search(original_question or ""):
                try:
                    checked_payload = schedule_planner.validate_schedule_payload(saved_payload)
                except Exception:
                    checked_payload = saved_payload
                conflicts = checked_payload.get("conflicts") or []
                if conflicts:
                    if language == "en":
                        body = f"The latest saved schedule has {len(conflicts)} time conflict(s)."
                    else:
                        body = f"Son kayıtlı programda {len(conflicts)} çakışma var."
                else:
                    body = (
                        "The latest saved schedule has no time conflicts."
                        if language == "en" else
                        "Son kayıtlı programda saat çakışması yok."
                    )
                await conversation_memory.append_turn(
                    session_id,
                    username=username,
                    question=original_question,
                    answer=body,
                    intent=intents.WEEKLY_SCHEDULE,
                    term_code=profile.get("curriculum_term"),
                    working_context_updates={
                        "active_topic": "weekly_schedule",
                        "last_interest_key": interest_key,
                        "last_interest_keys": interest_keys,
                        "persistent_excluded_codes": [
                            course_planner.display_code(code) for code in sorted(excluded_codes)
                        ],
                    },
                )
                return _stamp({
                    "response": body,
                    "summary": body,
                    "schedule": checked_payload,
                    "structured_content": {"kind": "course_schedule_conflict_check", "conflicts": conflicts},
                    "sources": ["Latest saved weekly schedule"],
                    "source_chunk_ids": [],
                    "intent": intents.WEEKLY_SCHEDULE,
                    "confidence": _confidence_public("verified"),
                })
            if current_excluded_codes:
                if isinstance(saved_payload, dict):
                    revised = schedule_revision.revise_saved_schedule(
                        saved_schedule=saved_payload,
                        excluded_codes=current_excluded_codes,
                        program=program,
                        curriculum_term=profile["curriculum_term"],
                        completed_codes=completed,
                        interest_codes=interest_codes,
                        academic_year=profile.get("academic_year"),
                        language=language,
                    )
                    if revised is not None and not revised.schedule_payload.get("conflicts"):
                        saved_schedule: dict | None = None
                        revised.schedule_payload["excluded_codes"] = [
                            course_planner.display_code(code) for code in sorted(excluded_codes)
                        ]
                        revised.schedule_payload["removed_codes"] = revised.removed_codes
                        revised.schedule_payload["added_codes"] = revised.added_codes
                        try:
                            saved_schedule = await set_user_schedule(username, revised.schedule_payload)
                        except Exception:
                            logger.exception("Could not persist revised weekly schedule")
                        sched_result = _stamp({
                            "response": revised.body,
                            "summary": revised.summary,
                            "schedule": revised.schedule_payload,
                            "structured_content": schedule_planner.timetable_structured_content(
                                revised.timetable, language=language
                            ),
                            "sources": revised.sources,
                            "source_chunk_ids": [],
                            "intent": intents.WEEKLY_SCHEDULE,
                            "confidence": _confidence_public("verified"),
                        })
                        if saved_schedule:
                            sched_result["schedule_revision"] = saved_schedule["revision"]
                            sched_result["schedule_updated_at"] = saved_schedule["updated_at"]
                        await conversation_memory.append_turn(
                            session_id,
                            username=username,
                            question=original_question,
                            answer=revised.body,
                            intent=intents.WEEKLY_SCHEDULE,
                            term_code=profile.get("curriculum_term"),
                            sources=revised.sources,
                            working_context_updates={
                                "active_topic": "weekly_schedule",
                                "last_interest_key": interest_key,
                                "last_interest_keys": interest_keys,
                                "last_schedule_codes": [
                                    course_planner.display_code(lecture.course_id)
                                    for lecture, _extras in revised.timetable.placed
                                ],
                                "last_schedule_course_ids": [
                                    course_planner.display_code(lecture.course_id)
                                    for lecture, _extras in revised.timetable.placed
                                ],
                                "last_schedule_term": revised.schedule_payload.get("term"),
                                "last_schedule_replacement": {
                                    "removed": revised.removed_codes,
                                    "added": revised.added_codes,
                                },
                                "last_schedule_excluded_codes": [
                                    course_planner.display_code(code) for code in sorted(excluded_codes)
                                ],
                                "last_schedule_replacement": {
                                    "removed_codes": revised.removed_codes,
                                    "added_codes": revised.added_codes,
                                },
                                "persistent_excluded_codes": [
                                    course_planner.display_code(code) for code in sorted(excluded_codes)
                                ],
                            },
                        )
                        return sched_result
            target_courses, minimum_su, strict_count = _recommendation_preferences(question)
            # Build a bounded candidate pool, then let the timetable solver choose the smallest
            # conflict-free subset that still satisfies the requested 15/18-SU load. This avoids
            # silently losing credits when one otherwise-good course combination has no compatible
            # section assignment. The pool itself is deliberately wide and not subject-balanced:
            # the final schedule is still shaped by target_courses/minimum_su below, but a
            # pre-filtered "max 2 per subject" candidate list was starving the conflict solver of
            # real alternatives whenever a couple of those two had a time clash with each other,
            # reporting an unmet 15-SU floor even when a wider, still-eligible pool would clear it.
            plan = course_planner.build_plan(
                program,
                profile["curriculum_term"],
                completed,
                interest_codes,
                target=max(target_courses, 15),
                minimum_su_credits=minimum_su,
                exact_course_count=False,
                max_courses=20,
                balance_by_subject=False,
                academic_year=profile.get("academic_year"),
                excluded_codes=sorted(excluded_codes),
            )
            scheduled_candidates = [
                item for item in plan.recommended
                if course_planner.normalize_code(item.code) not in excluded_codes
            ]
            plan_errors = course_planner.validate_proposed_plan(
                [{"code": item.code} for item in scheduled_candidates],
                completed_codes=completed,
                stage=plan.stage,
                # This validates the raw, deliberately-wide candidate *pool* the conflict solver
                # chooses from (up to 20 courses), not the final timetable -- that is still bounded
                # to target_courses/minimum_su_credits by build_timetable_for_load below. Checking
                # the pool itself against a single-term 18-SU ceiling rejected the whole pool
                # outright as soon as it was widened past a handful of courses.
                maximum_su_credits=999,
            )
            if not plan.has_official_data:
                return _stamp({
                    "response": _confidence_abstention_message("curriculum_unavailable", language),
                    "sources": [], "source_chunk_ids": [], "intent": intents.WEEKLY_SCHEDULE,
                    "confidence": _confidence_public("curriculum_unavailable"),
                })
            if plan_errors:
                logger.error("deterministic schedule proposal validation failed (%s errors)", len(plan_errors))
                return _stamp({
                    "response": _confidence_abstention_message("cannot_verify", language),
                    "sources": [], "source_chunk_ids": [], "intent": intents.WEEKLY_SCHEDULE,
                    "confidence": _confidence_public("cannot_verify"),
                })
            # Mandatory first-year University-course debt (TLL 101/102, CIP 101N, AL 102, ...) and
            # currently-eligible program-required courses must never be swapped out by the
            # timetable solver's "smallest combination that reaches the SU floor" search just
            # because a different, unrelated combination also clears the floor.
            mandatory_codes = list(plan.university_debt) + [
                item.code
                for item in plan.recommended
                if item.category == "required" or (interest_key and item.category == "interest")
            ]
            mandatory_codes = [
                code for code in mandatory_codes
                if course_planner.normalize_code(code) not in excluded_codes
            ]
            timetable = schedule_planner.build_timetable_for_load(
                [i.code for i in scheduled_candidates],
                target_courses=target_courses,
                minimum_su_credits=minimum_su,
                mandatory_codes=mandatory_codes,
            )
            body, summary = schedule_planner.render_timetable(timetable, language=language)
            if interest_keys:
                interest_label = _interest_display_label(interest_keys) or "the requested area"
                placed_codes = {
                    course_planner.normalize_code(section.course_id)
                    for section, _extras in timetable.placed
                }
                placed_interest = [
                    course_planner.display_code(code)
                    for code in interest_codes
                    if course_planner.normalize_code(code) in placed_codes
                ]
                future_notes = [
                    f"{course_planner.display_code(code)} — {note}"
                    for code, note in plan.future_targets[:6]
                ]
                if language == "en":
                    note_lines = [
                        f"Interest alignment ({interest_label}): I prioritized currently eligible/offered electives around this area while keeping the schedule conflict-free."
                    ]
                    if placed_interest:
                        note_lines.append(f"Current aligned course(s): {', '.join(dict.fromkeys(placed_interest))}.")
                    if future_notes:
                        note_lines.append("Advanced related targets not placed now: " + "; ".join(future_notes) + ".")
                else:
                    note_lines = [
                        f"İlgi alanı uyumu ({interest_label}): Programı çakışmasız tutarken bu alana yakın ve şu an uygun/açılan seçmelileri öne aldım."
                    ]
                    if placed_interest:
                        note_lines.append(f"Şu an programa giren ilgili ders(ler): {', '.join(dict.fromkeys(placed_interest))}.")
                    if future_notes:
                        note_lines.append("Şu an koymadığım ileri ilgili hedefler: " + "; ".join(future_notes) + ".")
                body = f"{body}\n\n" + "\n".join(note_lines)
                summary = f"{summary} {note_lines[0]}"
            if excluded_codes:
                excluded_text = ", ".join(
                    course_planner.display_code(code) for code in sorted(excluded_codes)
                )
                note = (
                    f"İsteğin üzerine program dışı bıraktığım ders(ler): {excluded_text}."
                    if language == "tr" else
                    f"Excluded from the rebuilt schedule as requested: {excluded_text}."
                )
                body = f"{body}\n\n{note}"
                summary = f"{summary} {note}"
            schedule_payload = schedule_planner.timetable_payload(
                timetable,
                language=language,
            )
            if excluded_codes:
                schedule_payload["excluded_codes"] = [
                    course_planner.display_code(code) for code in sorted(excluded_codes)
                ]
            if excluded_codes:
                schedule_payload["excluded_codes"] = [
                    course_planner.display_code(code) for code in sorted(excluded_codes)
                ]
            if schedule_payload.get("conflicts"):
                logger.error("deterministic timetable conflict validation failed")
                return _stamp({
                    "response": _confidence_abstention_message("cannot_verify", language),
                    "sources": [], "source_chunk_ids": [], "intent": intents.WEEKLY_SCHEDULE,
                    "confidence": _confidence_public("cannot_verify"),
                })
            saved_schedule: dict | None = None
            try:
                # Persist the same canonical object returned to the client. The schedule page can
                # therefore load a chat-created timetable even after a refresh or on another tab.
                saved_schedule = await set_user_schedule(username, schedule_payload)
            except Exception:
                # The response payload still lets the frontend keep a local fallback when MongoDB
                # is temporarily unavailable; schedule generation itself must remain usable.
                logger.exception("Could not persist chat-generated weekly schedule")
            sched_result = _stamp({
                "response": body,
                "summary": summary,
                "schedule": schedule_payload,
                "structured_content": schedule_planner.timetable_structured_content(
                    timetable, language=language
                ),
                "sources": [
                    "Sabancı SUIS course schedule (official)",
                    f"degree_requirements/{program}/{profile['curriculum_term']}.jsonl",
                ],
                "source_chunk_ids": [],
                "intent": intents.WEEKLY_SCHEDULE,
                "confidence": _confidence_public("verified"),
            })
            if saved_schedule:
                sched_result["schedule_revision"] = saved_schedule["revision"]
                sched_result["schedule_updated_at"] = saved_schedule["updated_at"]
            await conversation_memory.append_turn(
                session_id, username=username, question=original_question, answer=body,
                intent=intents.WEEKLY_SCHEDULE, term_code=profile.get("curriculum_term"),
                working_context_updates={
                    "active_topic": "weekly_schedule",
                    "last_interest_key": interest_key,
                    "last_interest_keys": interest_keys,
                    "last_schedule_codes": [
                        course_planner.display_code(lecture.course_id)
                        for lecture, _extras in timetable.placed
                    ],
                    "last_schedule_course_ids": [
                        course_planner.display_code(lecture.course_id)
                        for lecture, _extras in timetable.placed
                    ],
                    "last_schedule_term": schedule_payload.get("term"),
                    "last_schedule_excluded_codes": [
                        course_planner.display_code(code) for code in sorted(excluded_codes)
                    ],
                    "last_interest_key": interest_key,
                    "persistent_excluded_codes": [
                        course_planner.display_code(code) for code in sorted(excluded_codes)
                    ],
                },
            )
            return sched_result

        # Deterministic academic follow-up (Failure A / "Kalan üniversite derslerim neler?"):
        # list the exact still-missing first-year University Courses from code — never inferred
        # from a credit gap, and never sent to the out-of-domain fallback. The classifier label
        # also opens this branch for phrasings the regex misses ("first-year common courses").
        if (_is_university_courses_query(original_question) or intent == intents.UNIVERSITY_COURSES) and username:
            if not (program and profile.get("curriculum_term")):
                return _stamp({
                    "response": _confidence_abstention_message("profile_required", language),
                    "sources": [], "source_chunk_ids": [], "intent": intents.UNIVERSITY_COURSES,
                    "profile_required": True,
                    "confidence": _confidence_public("profile_required"),
                })
            completed = await get_completed_course_codes(username)
            missing = course_planner.missing_university_courses(program, completed)
            if missing:
                body = (
                    "Tamamlaman gereken birinci sınıf Üniversite Dersleri:\n"
                    + "\n".join(f"- {m}" for m in missing)
                )
            else:
                body = "Birinci sınıf Üniversite Derslerinin tamamını tamamlamışsın."
            uni_result = _stamp({
                "response": body,
                "sources": ["Deterministic academic-stage planner"],
                "source_chunk_ids": [],
                "intent": intents.UNIVERSITY_COURSES,
                "confidence": _confidence_public("verified"),
            })
            await conversation_memory.append_turn(
                session_id, username=username, question=original_question,
                answer=body, intent=intents.UNIVERSITY_COURSES,
                term_code=profile.get("curriculum_term"),
            )
            return uni_result

        # "What would my GPA become" is deterministic credit-weighted arithmetic over the
        # student's own course-history grades (modules.mongodb.compute_gpa), never a model guess.
        # Only needs course history, not a curriculum profile, so it runs before the
        # program/curriculum_term-gated graduation branch below. A classifier GPA label without a
        # parseable scenario falls back to the planner's default what-if scenarios.
        if (gpa_planner.is_gpa_projection_query(original_question) or intent == intents.GPA_PROJECTION) and username:
            gpa_data = await compute_gpa(username)
            if not gpa_data["courses"]:
                return _stamp(_needs_course_history_payload(intents.GPA_PROJECTION, language))
            gpa_courses_by_code = {c["code"]: c for c in gpa_data["courses"]}
            current_points = sum(
                transcript_parser.GRADE_POINTS[c["grade"]] * (c.get("su_credits") or 0)
                for c in gpa_data["courses"]
            )
            current_credit = float(gpa_data["gpa_eligible_su_credits"])
            display_credit = current_credit  # the student's real total, shown regardless of any
                                              # re-grade adjustment made to current_credit below

            specific_pairs = gpa_planner.parse_specific_scenarios(original_question)
            bulk = gpa_planner.parse_bulk_scenario(original_question) if not specific_pairs else None
            specific = [
                (code, grade, gpa_planner.course_su_credits(code, course_planner.resolve))
                for code, grade in specific_pairs
            ]
            # A course already on the transcript is being re-graded, not taken a second time:
            # pull its existing grade back out of the current totals first, so a hypothetical for
            # an already-completed course replaces that grade instead of stacking a duplicate
            # attempt at the same credit on top of it.
            for code, _grade, su in specific:
                existing = gpa_courses_by_code.get(code)
                if existing:
                    current_points -= transcript_parser.GRADE_POINTS[existing["grade"]] * (existing.get("su_credits") or 0)
                    current_credit -= float(existing.get("su_credits") or 0)

            body = gpa_planner.render_projection(
                current_gpa=gpa_data["gpa"],
                current_points=current_points,
                current_credit=current_credit,
                specific=specific,
                bulk=bulk,
                default_scenarios=not specific and not bulk,
                language=language,
                display_credit=display_credit,
            )
            gpa_result = _stamp({
                "response": body,
                "sources": ["Deterministic GPA projection (student's own course-history grades)"],
                "source_chunk_ids": [],
                "intent": intents.GPA_PROJECTION,
                "confidence": _confidence_public("verified"),
            })
            await conversation_memory.append_turn(
                session_id, username=username, question=original_question,
                answer=body, intent=intents.GPA_PROJECTION,
                term_code=profile.get("curriculum_term"),
            )
            return gpa_result

        # Graduation arithmetic and its immediate follow-ups are deterministic. This keeps
        # context stable and prevents implementation narration from leaking into the answer.
        if (graduation_intent or graduation_plan_intent) and program and profile.get("curriculum_term"):
            completed = await get_completed_course_codes(username) if username else []
            if username and not completed and not graduation_plan_intent:
                return _stamp(_needs_course_history_payload(intent, language))
            audit_result = degree_audit.audit(program, profile["curriculum_term"], completed)
            if audit_result.get("reliability") == "unavailable":
                return _stamp({
                    "response": _confidence_abstention_message("curriculum_unavailable", language),
                    "sources": [], "source_chunk_ids": [], "intent": intent,
                    "confidence": _confidence_public("curriculum_unavailable"),
                })
            if graduation_intent and BASIC_SCIENCE_SCOPE_RE.search(original_question or ""):
                remaining = _remaining_ects_for(audit_result, "basic_science")
                body = f"{remaining:g} ECTS" if isinstance(remaining, float) else f"{remaining} ECTS"
                await conversation_memory.append_turn(
                    session_id,
                    username=username,
                    question=original_question,
                    answer=body,
                    intent=intent,
                    term_code=profile.get("curriculum_term"),
                    sources=["Deterministic degree audit"],
                    working_context_updates={
                        "active_topic": "graduation_planning",
                        "last_audit_status": audit_result.get("status"),
                        "last_remaining_basic_science_ects": remaining,
                    },
                )
                return _stamp({
                    "response": body,
                    "summary": body,
                    "sources": ["Deterministic degree audit"],
                    "source_chunk_ids": [],
                    "intent": intent,
                    "confidence": _confidence_public("verified"),
                })
            if graduation_intent and ENGINEERING_ECTS_SCOPE_RE.search(original_question or ""):
                remaining = _remaining_ects_for(audit_result, "engineering")
                body = f"{remaining:g} ECTS" if isinstance(remaining, float) else f"{remaining} ECTS"
                await conversation_memory.append_turn(
                    session_id,
                    username=username,
                    question=original_question,
                    answer=body,
                    intent=intent,
                    term_code=profile.get("curriculum_term"),
                    sources=["Deterministic degree audit"],
                    working_context_updates={
                        "active_topic": "graduation_planning",
                        "last_audit_status": audit_result.get("status"),
                        "last_remaining_engineering_ects": remaining,
                    },
                )
                return _stamp({
                    "response": body,
                    "summary": body,
                    "sources": ["Deterministic degree audit"],
                    "source_chunk_ids": [],
                    "intent": intent,
                    "confidence": _confidence_public("verified"),
                })
            if graduation_plan_intent:
                # "What should I take next?" -> the balanced, prerequisite-eligible plan computed
                # by the planner, NOT the raw missing-required list (which contains unreachable
                # 3XX/4XX courses a lower-year student cannot take yet).
                plan = course_planner.build_plan(
                    program,
                    profile["curriculum_term"],
                    completed,
                    academic_year=profile.get("academic_year"),
                )
                plan_errors = course_planner.validate_proposed_plan(
                    [{"code": item.code} for item in plan.recommended],
                    completed_codes=completed,
                    stage=plan.stage,
                )
                if not plan.has_official_data or plan_errors:
                    logger.error(
                        "deterministic graduation plan validation failed (%s errors)",
                        len(plan_errors),
                    )
                    return _stamp({
                        "response": _confidence_abstention_message("cannot_verify", language),
                        "sources": [], "source_chunk_ids": [], "intent": intent,
                        "confidence": _confidence_public("cannot_verify"),
                    })
                rendered_answer, summary = course_planner.render_plan(plan, language=language)
                structured = course_planner.plan_structured_content(plan, language=language)
                plan_sources = ["Deterministic academic-stage planner"]
            else:
                if BASIC_SCIENCE_ONLY_RE.search(original_question or ""):
                    rendered_answer, summary = _basic_science_remaining_response(
                        audit_result,
                        language=language,
                    )
                    structured = None
                else:
                    rendered_answer, summary = audit_answer(audit_result, language=language)
                    structured = audit_structured_content(audit_result, language=language)
                    if structured is not None and audit_result.get("program") and audit_result.get("curriculum_term"):
                        structured["context"] = academic_tools.curriculum_context(
                            str(audit_result["program"]), str(audit_result["curriculum_term"]), language
                        )
                plan_sources = ["Deterministic degree audit"]
                if audit_result.get("program") and audit_result.get("curriculum_term"):
                    plan_sources.append(
                        f"degree_requirements/{audit_result['program']}/{audit_result['curriculum_term']}.jsonl"
                    )
            result = _stamp({
                "response": rendered_answer,
                "summary": summary,
                "structured_content": structured,
                "sources": plan_sources,
                "source_chunk_ids": [],
                "intent": intent,
                "confidence": _confidence_public("verified"),
            })
            await conversation_memory.append_turn(
                session_id,
                username=username,
                question=original_question,
                answer=rendered_answer,
                intent=intent,
                term_code=profile.get("curriculum_term"),
                sources=result["sources"],
                working_context_updates={
                    "active_topic": "graduation_planning",
                    "last_audit_status": audit_result.get("status"),
                    "last_remaining_su": audit_result.get("remaining_su_credits"),
                },
            )
            return result

        vectorstore = get_vectorstore()
        effective_question = _expanded_recommendation_question(question) if recommendation_intent else question
        retrieval_query = _retrieval_query_for_intent(effective_question, intent, program=program)
        # The benchmarked lab retriever gets the student's (follow-up-rewritten) question as is;
        # intent scoping travels only through the metadata filter. The keyword-augmented query
        # stays for the legacy Chroma path (`_hybrid_search`, also the lab fallback).
        mode_query = _query_for_retrieval_mode(retrieval_mode, question, retrieval_query)

        # Profile-aware retrieval: scope by data_role (+ program/curriculum_term) BEFORE rerank,
        # so e.g. a CS student never sees IE requirements. Falls back to the documentType route
        # for review/exam/diger where no policy applies.
        policy_filter = build_metadata_filter(intent, profile)
        active_filter = policy_filter if policy_filter is not None else getattr(route, "metadata_filter", None)

        def _hybrid_search() -> List[Document]:
            """The production fused path (structured get + dense + BM25), already scoped."""
            if policy_filter is not None:
                return retrieve_documents(
                    vectorstore, retrieval_query, k=RETRIEVAL_CANDIDATE_K, metadata_filter=policy_filter
                )
            return _retrieve_for_route(vectorstore, route, retrieval_query)

        # Section 3: the selected mode decides which retrievers run. Every mode gets the same
        # `active_filter`, so ablating a retriever never widens the corpus beyond the student's
        # program/term scope.
        outcome = await _pipeline_blocking(
            retrieval_modes.retrieve,
            retrieval_mode,
            vectorstore=vectorstore,
            query=mode_query,
            top_k=context_top_k,
            candidate_k=RETRIEVAL_CANDIDATE_K,
            metadata_filter=active_filter,
            hybrid_search=_hybrid_search,
        )
        if intent == intents.OTHER and not outcome.documents:
            return _stamp({
                "response": localized_message("fallback.non_academic", language),
                "sources": [],
                "source_chunk_ids": [],
                "intent": intent,
            })
        if not outcome.documents:
            return _stamp({
                "response": localized_message("confidence.insufficient_evidence", language),
                "sources": [],
                "source_chunk_ids": [],
                "intent": intent,
                "confidence": _confidence_public("cannot_verify"),
            })
        context_docs = _format_for_context(outcome.documents)
        if CONTEXT_FOCUS_ENABLED:
            # Generation v2 (adopted on dev): drop other courses' rows and repeated syllabus
            # bodies; a named course with nothing left about it abstains instead of generating.
            kept, focus_abstain = context_focus.focus(
                question,
                [doc.page_content for doc in context_docs],
                [doc.metadata or {} for doc in context_docs],
            )
            context_docs = [] if focus_abstain else [context_docs[i] for i in kept]
        safe_evidence_docs = list(context_docs)
        if not safe_evidence_docs:
            return _stamp({
                "response": localized_message("confidence.insufficient_evidence", language),
                "sources": [],
                "source_chunk_ids": [],
                "intent": intent,
                "confidence": _confidence_public("cannot_verify"),
                "security_filtered": True,
            })

        # Deterministic degree audit: compute the numbers in code, inject as authoritative context.
        audit_result: dict | None = None
        if graduation_intent and program and profile.get("curriculum_term"):
            try:
                completed = await get_completed_course_codes(username) if username else []
                audit_result = degree_audit.audit(program, profile["curriculum_term"], completed)
                context_docs.insert(0, _audit_context_document(audit_result))
            except Exception:
                logger.exception("degree audit failed")

        taken_codes: list[str] = []
        if recommendation_intent and username:
            selected_courses = await get_user_courses(username)
            taken_codes = _course_codes(selected_courses)
            user_context = _compact_recommendation_user_context(username, selected_courses)
        else:
            user_context = await get_user_course_context(username)
        if user_context:
            context_docs.insert(
                0,
                Document(
                    page_content=(
                        "[Source: MongoDB student profile]\n"
                        + retrieval_boundary(user_context, "student-profile")
                    ),
                    metadata={
                        "source": "MongoDB student profile",
                        "document_type": "user_course_history",
                    },
                ),
            )
        if recommendation_intent:
            # Deterministic, student-specific planner: canonical course names + an ordered,
            # prerequisite-checked candidate pool + hard rules (University-course debt first,
            # sophomores get no current 4XX, advanced interest courses become future targets).
            # Injected first so it outranks the softer interest-hint documents below.
            interest_key = _extract_interest_key(effective_question)
            interest_codes = list(INTEREST_COURSE_HINTS.get(interest_key or "", []))
            planner_doc = Document(
                page_content=course_planner.build_context(
                    program,
                    taken_codes,
                    interest_codes,
                    academic_year=profile.get("academic_year"),
                ),
                metadata={
                    "source": "Academic-stage planner",
                    "document_type": "academic_stage_plan",
                },
            )
            context_docs = (
                [planner_doc]
                + _recommendation_support_documents(effective_question, taken_codes)
                + context_docs
            )
        if prior_turns:
            context_docs.insert(0, _conversation_context_document(prior_turns))
        context_docs.insert(0, _intent_context_document(intent, taken_codes))

        retriever = StaticRetriever(documents=context_docs)
        # Answer in the language the student wrote in. Decided here rather than left to a rule
        # inside the (Turkish) system prompt, which the model was not reliably honouring.
        chain = await asyncio.to_thread(
            get_llm_chain,
            retriever,
            intent,
            language,
            prompt_strategy,
        )
        llm_question = _recommendation_question_for_llm(effective_question, taken_codes) if recommendation_intent else question
        # If the provider fails before returning usage, reserve a conservative worst-case token
        # charge so retry/error traffic cannot bypass the daily quota. Successful calls replace
        # this with provider-reported usage below.
        estimated_prompt_tokens_upper_bound = len(llm_question) + sum(
            len(document.page_content) for document in context_docs
        )
        usage_total_tokens = (
            estimated_prompt_tokens_upper_bound + MAX_OUTPUT_TOKENS
        ) * (LLM_MAX_RETRIES + 1)
        provider_attempted = True
        result = await asyncio.to_thread(query_chain, chain, llm_question)
        provider_telemetry = result.pop("_provider_telemetry", None)
        if provider_telemetry:
            if provider_telemetry.get("total_tokens") is not None:
                usage_total_tokens = provider_telemetry.get("total_tokens")
            usage_cost_usd = provider_telemetry.get("cost_usd")
            logger.info(
                "llm call provider=%s model=%s effective_provider=%s effective_model=%s "
                "fallback=%s latency_ms=%s total_tokens=%s cost_usd=%s",
                provider_telemetry.get("requested_provider"),
                provider_telemetry.get("requested_model"),
                provider_telemetry.get("effective_provider"),
                provider_telemetry.get("effective_model"),
                provider_telemetry.get("fallback_used"),
                provider_telemetry.get("latency_ms"),
                provider_telemetry.get("total_tokens"),
                provider_telemetry.get("cost_usd"),
            )
        # Validate the untouched provider output before any formatter can remove a leaked marker.
        # The allow-list is derived from the server-owned context, never from model text.
        raw_answer = str(result.get("response") or "")
        authorized_sources = [
            label for label in (_document_source_label(doc) for doc in context_docs) if label
        ]
        output_validation = validate_output(raw_answer, authorized_sources)
        returned_sources_authorized = _source_list_is_authorized(
            list(result.get("sources") or []),
            authorized_sources,
        )
        guardrail_passed = output_validation.safe and returned_sources_authorized
        evidence_sources = {
            str(doc.metadata.get("source") or doc.metadata.get("documentType") or "").strip()
            for doc in safe_evidence_docs
            if str(doc.metadata.get("source") or doc.metadata.get("documentType") or "").strip()
        }
        retrieval_scores = [
            float(doc.metadata["_score"])
            for doc in safe_evidence_docs
            if isinstance(doc.metadata.get("_score"), (int, float))
        ]
        # Deterministic lexical grounding check (modules/claim_coverage.py): an authorized
        # citation label only proves a document was retrieved, not that its content backs every
        # sentence the model wrote, so this actually checks the raw answer against the evidence
        # text rather than leaving claim_coverage_checked permanently False.
        # Server-computed documents (audit, planner, student profile) are evidence too; the
        # intent marker and prior chat turns are not, so model text cannot ground itself.
        claims_supported = claim_coverage_supported(
            raw_answer,
            [doc.page_content for doc in safe_evidence_docs]
            + [
                doc.page_content
                for doc in context_docs
                if doc.metadata.get("document_type") in _SERVER_GROUNDING_DOCUMENT_TYPES
            ],
        )
        pruned_claims = 0
        # A looping generation cannot be repaired sentence by sentence; it abstains instead.
        degenerate = is_degenerate(raw_answer)
        if degenerate:
            claims_supported = False
            logger.info("generation rejected as degenerate (repetition)")
        if not claims_supported and output_validation.safe and not degenerate:
            # Keep the verified part of an answer instead of refusing it for one invented detail;
            # the remainder must pass the same claim checks on its own (claim_coverage).
            pruned = prune_unsupported(
                raw_answer,
                [doc.page_content for doc in safe_evidence_docs]
                + [
                    doc.page_content
                    for doc in context_docs
                    if doc.metadata.get("document_type") in _SERVER_GROUNDING_DOCUMENT_TYPES
                ],
            )
            if pruned is not None:
                pruned_claims = pruned.removed
                raw_answer = pruned.text
                result["response"] = pruned.text
                claims_supported = True
                logger.info("grounding pruned %d unsupported sentence(s)", pruned.removed)
        confidence = assess_confidence(
            ConfidenceSignals(
                intent=intent,
                retrieval_score=max(retrieval_scores) if retrieval_scores else None,
                evidence_count=len(safe_evidence_docs),
                independent_source_count=len(evidence_sources),
                metadata_compatible=True,
                evidence_required=True,
                citations_required=True,
                citations_present=bool(result.get("sources") or result.get("source_chunk_ids")),
                citations_authorized=output_validation.safe and returned_sources_authorized,
                claim_coverage_checked=True,
                claims_supported=claims_supported,
                output_schema_valid=bool(raw_answer.strip()),
                output_language_match=_output_language_matches(raw_answer, language),
                guardrail_passed=guardrail_passed,
                provider_response_available=bool(raw_answer.strip()),
                fallback_used=bool((provider_telemetry or {}).get("fallback_used")),
            )
        )
        if confidence.status not in {"verified"}:
            # Structured reason codes only (e.g. "citations_missing", "unsupported_claims") --
            # never the raw answer or provider text -- so a non-"verified" outcome is
            # diagnosable from logs alone instead of only being visible as an opaque status.
            logger.info(
                "confidence status=%s reasons=%s", confidence.status, confidence.reason_codes,
            )
        if confidence.answer_allowed:
            if recommendation_intent:
                result = _clean_recommendation_response(result)
                raw_answer = str(result.get("response") or "")
            cleaned_answer = sanitize_student_answer(raw_answer)
            if pruned_claims:
                cleaned_answer = (
                    f"{cleaned_answer}\n\n_{localized_message('answer.pruned_note', language)}_"
                )
            rendered_answer, summary = ensure_summary_section(cleaned_answer, language=language)
        else:
            safe_message = (
                refusal_message("unsafe_output", language)
                if confidence.status == "safe_abstention"
                else _confidence_abstention_message(confidence.status, language)
            )
            rendered_answer, summary = ensure_summary_section(safe_message, language=language)
            result["sources"] = []
            result["source_chunk_ids"] = []
        result["security_filtered"] = not guardrail_passed
        # Expose only the stable user-safe state, never formula inputs, score, or reason codes.
        result["confidence"] = _confidence_public(confidence.status)
        result["response"] = rendered_answer
        result["summary"] = summary
        result["structured_content"] = merge_structured_content(
            audit_structured_content(audit_result, language=language),
            course_update_content,
        )
        if username:
            result["export_links"] = {
                "courses_csv": f"/users/{username}/courses/export?format=csv",
                "courses_xlsx": f"/users/{username}/courses/export?format=xlsx",
            }
            if audit_result and audit_result.get("reliability") != "unavailable":
                result["export_links"].update(
                    {
                        "audit_csv": f"/users/{username}/degree-audit/export?format=csv",
                        "audit_xlsx": f"/users/{username}/degree-audit/export?format=xlsx",
                    }
                )
        if course_mutation:
            result["profile_updated"] = True
            result["course_history"] = course_mutation
        result["intent"] = intent
        result = _stamp(result)
        result["reranked"] = outcome.reranked
        result["num_retrieved_chunks"] = outcome.candidate_count
        result["num_final_context_chunks"] = len(safe_evidence_docs)

        # Update bounded session memory (best-effort).
        await conversation_memory.append_turn(
            session_id,
            username=username,
            question=original_question,
            answer=result.get("response", ""),
            intent=intent,
            course_id=conversation_memory.extract_course_code(question)
            or (working_context.get("last_course_id") if working_context else None),
            term_code=profile.get("curriculum_term"),
            sources=result.get("sources") or [],
        )

        logger.info("query successful")
        return result

    except asyncio.CancelledError:
        # Only /ask/stream cancels: the student pressed Stop (or the connection dropped) before
        # the answer was ready. Nothing is persisted; reconciliation still runs below.
        stopped_by_client = True
        raise
    except LLMProviderError as e:
        # Provider exceptions are already sanitized by modules.llm_providers. Keep the user-facing
        # response bounded and specific for 429s, and never persist a failed provider answer.
        logger.error("question processing provider failed (error_class=%s code=%s)", type(e).__name__, e.code)
        is_rate_limit = (
            isinstance(e, ProviderRateLimitError)
            or e.status_code == 429
            or e.code == "rate_limited"
        )
        # The error names the provider that failed; only the local model gets the local wording.
        local_failure = (getattr(e, "provider", "") or "").lower() == "local" and not is_rate_limit
        return _stamp({
            "response": (
                localized_message("errors.rate_limited", language)
                if is_rate_limit
                else localized_message(_local_model_error_key(e), language)
                if local_failure
                else _confidence_abstention_message("provider_unavailable", language)
            ),
            "retryable": bool(local_failure or e.retryable),
            "sources": [],
            "source_chunk_ids": [],
            "intent": intents.RATE_LIMITED if is_rate_limit else intents.ERROR,
            "error": True,
            "provider_error_code": e.code,
            "confidence": _confidence_public("provider_unavailable"),
        })
    except Exception as e:
        # Exception messages may contain provider response bodies.  Record only the class and
        # return a localized safe error; raw payloads and authorization details are never logged.
        logger.error("question processing failed (error_class=%s)", type(e).__name__)
        detail = str(e)
        if "rate_limit" in detail or "429" in detail:
            message = localized_message("errors.rate_limited", language)
        else:
            message = localized_message("errors.internal", language)
        return _stamp({
            "response": message,
            "sources": [],
            "source_chunk_ids": [],
            "intent": "error",
            "error": True,
            "confidence": _confidence_public(
                "provider_unavailable" if provider_attempted else "cannot_verify"
            ),
        })
    finally:
        if admission is not None:
            # A question the student stopped counts toward the daily allowance only if the
            # provider had already been called (tokens may have been spent; the conservative
            # pre-call estimate stays as the token charge because the cancelled call reports no
            # usage). Stopped earlier -- during intent, profile reads, deterministic engines or
            # retrieval -- it was never answered and costs nothing. A question whose answer was
            # complete before the stop is not cancelled at all and is counted as answered.
            stopped_unanswered = stopped_by_client and not provider_attempted
            resource_controller.finish(
                username=username,
                total_tokens=usage_total_tokens,
                cost_usd=0 if stopped_unanswered else usage_cost_usd,
                admission=admission,
                # The daily allowance counts answered questions, not provider invoices. Billing an
                # only-provider-backed count made the meter sit at zero through every deterministic
                # answer -- degree audit, course planner, schedule -- which is most of what a
                # student actually asks, so the visible limit never reflected their real usage.
                # Refusals remain free without a branch here: content-safety and guardrail blocks
                # return before `begin()`, so they hold no admission and never reach this line.
                # Token and cost reconciliation is untouched, so a deterministic answer still
                # settles at zero tokens and zero spend.
                provider_requests=0 if stopped_unanswered else 1,
            )


#: Character-replay pacing for /ask/stream. The answer is already complete and validated by the
#: time the first chunk leaves this process (output validation, citation authorization and
#: confidence admission all run inside ask_question), so this is presentation pacing, not
#: generation speed. Replay is per character rather than per word so the answer types itself out
#: instead of arriving in visible word jumps. STREAM_CHUNK_DELAY_SECONDS sets the per-character
#: rate (14ms ~= 71 chars/sec: 20ms read as sluggish and 8ms as a flash, so this sits between);
#: STREAM_MAX_REPLAY_SECONDS caps the total so a long answer never crawls, and never pushes the
#: generator into the REQUEST_TIMEOUT_SECONDS deadline that would emit `stream_deadline` and
#: truncate the answer mid-sentence. Changing the delay alone does nothing once an answer is long
#: enough for the cap to bind — move both together.
STREAM_CHUNK_DELAY_SECONDS = float(os.getenv("STREAM_CHUNK_DELAY_SECONDS", "0.017"))
STREAM_MAX_REPLAY_SECONDS = float(os.getenv("STREAM_MAX_REPLAY_SECONDS", "5.0"))


def _stream_chunk_delay(chunk_count: int) -> float:
    """Per-chunk sleep: the configured rate, compressed if the answer is long."""
    if chunk_count <= 0:
        return 0.0
    budget = min(STREAM_MAX_REPLAY_SECONDS, REQUEST_TIMEOUT_SECONDS * 0.5)
    return max(0.0, min(STREAM_CHUNK_DELAY_SECONDS, budget / chunk_count))


@app.post("/ask/stream")
async def ask_question_stream(
    request: Request,
    question: str = Form(...),
    username: str | None = Form(None),
    session_id: str | None = Form(None),
    mode: str | None = Form(None),
    top_k: int | None = Form(None),
    prompt_strategy: str | None = Form(None),
    expert_mode: str | None = Form(None),
    model: str | None = Form(None),
):
    """NDJSON response that renders progressively while retaining the stable /ask contract.

    Events, in order: zero or more ``status`` events (``{"type": "status", "stage": ...,
    "state": "active" | "done" | "incomplete"}``) reported live by the pipeline stages that
    actually ran (modules.pipeline_progress), then one ``metadata``, the ``token`` replay and
    ``done``. The metadata payload and the answer text are exactly what ``POST /ask/`` returns.
    Status events carry stage identifiers only -- never question text, evidence, model output or
    reasoning -- and none are emitted for requests refused by content safety or the prompt
    guardrail. When the question was not answered (abstention, provider failure or rate limit,
    error) the last stage closes as ``incomplete`` rather than ``done``; a pipeline exception
    closes it the same way before the ``error`` event.

    Stop: when the client disconnects (the student pressed Stop) while the answer is still being
    prepared, the pipeline task is cancelled. ``ask_question`` persists nothing for it and still
    reconciles the reservation in ``finally``; the question counts toward the daily allowance
    only if the provider had already been called. Once the answer is complete (token replay),
    a disconnect cancels only the replay; the answered question is kept and counted.
    """
    from collections import deque

    _check_operation_limit(
        request,
        kind="stream",
        identity=username,
        limit=STREAM_REQUESTS_PER_MINUTE,
        language=detect_language(question),
    )

    loop = asyncio.get_running_loop()
    pending_status: deque[dict] = deque()
    status_ready = asyncio.Event()

    def _emit_status(event: dict) -> None:
        # Called from the event loop or from to_thread workers (provider call): deque appends are
        # thread-safe and the wake-up is marshalled back onto the loop.
        pending_status.append(event)
        loop.call_soon_threadsafe(status_ready.set)

    reporter = pipeline_progress.Reporter(_emit_status)

    async def _run_pipeline():
        with pipeline_progress.reporting(reporter):
            return await ask_question(
                request=request,
                question=question,
                username=username,
                session_id=session_id,
                mode=mode,
                top_k=top_k,
                prompt_strategy=prompt_strategy,
                expert_mode=expert_mode,
                model=model,
            )

    async def _wait_for_status_or_pipeline() -> None:
        waiter = asyncio.create_task(status_ready.wait())
        try:
            await asyncio.wait({pipeline, waiter}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            waiter.cancel()

    def _status_lines() -> list[str]:
        lines = []
        while pending_status:
            lines.append(json.dumps(pending_status.popleft(), ensure_ascii=False) + "\n")
        return lines

    pipeline = asyncio.create_task(_run_pipeline())
    # Retrieve the outcome of a pipeline nobody awaits any more (cancelled on disconnect, or
    # finished after the client left) so it is never reported as an unhandled exception.
    pipeline.add_done_callback(lambda task: task.cancelled() or task.exception())

    # Authorization, conversation ownership, safety, guardrail and admission all run before the
    # first stage is reported, so until then an HTTP error (403/429) is still returned as such.
    await _wait_for_status_or_pipeline()
    if pipeline.done():
        payload = pipeline.result()
        if isinstance(payload, Response):
            return payload

    async def _answer_lines(answer: dict):
        response_text = str(answer.get("response") or "")
        metadata = {key: value for key, value in answer.items() if key != "response"}
        delay = _stream_chunk_delay(len(response_text))
        deadline = time.monotonic() + REQUEST_TIMEOUT_SECONDS
        yield json.dumps({"type": "metadata", "data": metadata}, ensure_ascii=False) + "\n"
        for chunk in response_text:
            if time.monotonic() >= deadline:
                yield json.dumps({"type": "error", "code": "stream_deadline"}) + "\n"
                return
            yield json.dumps({"type": "token", "text": chunk}, ensure_ascii=False) + "\n"
            await asyncio.sleep(delay)
        yield json.dumps({"type": "done"}, ensure_ascii=False) + "\n"

    async def events():
        try:
            while True:
                for line in _status_lines():
                    yield line
                if pipeline.done():
                    break
                status_ready.clear()
                if not pending_status:
                    await _wait_for_status_or_pipeline()
            try:
                answer = pipeline.result()
            except Exception as exc:
                logger.error("ask stream pipeline failed (error_class=%s)", type(exc).__name__)
                code = f"http_{exc.status_code}" if isinstance(exc, HTTPException) else "pipeline_error"
                reporter.finish(answered=False)
                for line in _status_lines():
                    yield line
                yield json.dumps({"type": "error", "code": code}) + "\n"
                return
            if isinstance(answer, Response):
                reporter.finish(answered=False)
                for line in _status_lines():
                    yield line
                yield json.dumps({"type": "error", "code": f"http_{answer.status_code}"}) + "\n"
                return
            reporter.finish(answered=_answer_was_given(answer))
            for line in _status_lines():
                yield line
            async for line in _answer_lines(answer):
                yield line
        finally:
            # Client gone (Stop, closed tab, network) while the answer was still being prepared:
            # stop the work instead of finishing an answer nobody will read. ask_question's own
            # `finally` reconciles the reservation (see the docstring for what is counted).
            if not pipeline.done():
                logger.info("ask stream stopped by the client before the answer was ready")
                pipeline.cancel()

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
    )


@app.get("/users/{username}/conversations")
async def list_conversations(username: str, request: Request, limit: int = 50):
    """Chat history for the sidebar: newest first, titles only."""
    _authorize_user(request, username)
    return {"conversations": await conversation_memory.list_conversations(username, limit)}


@app.get("/conversations/{session_id}")
async def get_conversation(session_id: str, request: Request):
    principal = await _authorize_conversation(request, session_id)
    owner_filter = None if principal.role == "admin" else principal.username
    conversation = await conversation_memory.get_conversation(
        session_id, username=owner_filter
    )
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


@app.patch("/conversations/{session_id}")
async def update_conversation(session_id: str, payload: ConversationUpdatePayload, request: Request):
    principal = await _authorize_conversation(request, session_id)
    owner_filter = None if principal.role == "admin" else principal.username
    conversation = None
    if payload.title is not None:
        conversation = await conversation_memory.rename_conversation(
            session_id, payload.title, username=owner_filter
        )
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
    if payload.pinned is not None:
        conversation = await conversation_memory.set_conversation_pinned(
            session_id,
            payload.pinned,
            username=owner_filter,
        )
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
    if conversation is None:
        conversation = await conversation_memory.get_conversation(
            session_id, username=owner_filter
        )
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


@app.delete("/conversations/{session_id}")
async def delete_conversation(session_id: str, request: Request):
    principal = await _authorize_conversation(request, session_id)
    owner_filter = None if principal.role == "admin" else principal.username
    deleted = await conversation_memory.delete_conversation(
        session_id, username=owner_filter
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"deleted": True}


@app.get("/test")
async def test():
    return {"message":"Testing successfull..."}
