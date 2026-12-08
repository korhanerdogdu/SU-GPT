from __future__ import annotations

"""Deterministic, non-ML claim grounding (confidence.py's verifier).

``confidence.assess`` fails an evidence-bound answer closed unless ``claim_coverage_checked`` is
True: an authorised citation label only proves a document was retrieved, never that its content
backs what the model wrote. This module is that check.

Version 2 (2026-12, docs/generation_benchmark_202612.md) is claim-level attribution rather than
answer-level vocabulary overlap:

1. **Claim units with context.** The answer is split into sentences, list items and table cells.
   A bullet inherits the course code of the heading it sits under, and a table cell inherits its
   row label and column header, so "Supervised learning" under "**CS 412**" is checked as a claim
   about CS 412 (decontextualisation, as in FActScore's atomic facts).
2. **Check-worthiness.** Only claims that assert something institution-specific are checked: a
   course code, a number, or an academic-rule term (credits, ECTS, prerequisite, elective pool,
   syllabus, grading, instructor, ...). Generic study or career guidance ("NLP works with text")
   asserts no Sabancı fact and is not an academic claim under CLAUDE.md section 1.2. Honest gap
   statements ("the sources do not specify ...") are exempt, as before.
3. **Identifier consistency.** Every course code in a checked claim must occur in the evidence.
4. **Numeric consistency.** Every number in a checked claim must occur in an evidence record that
   mentions the same course (per code segment, so swapped values in a comparison are caught), or
   anywhere in the evidence when the claim names no course.
5. **Best-span attribution.** The claim's content tokens are matched against the single best
   evidence span (a sentence window of one record), after mapping Turkish academic vocabulary and
   suffixes onto the English evidence vocabulary. The support score is the covered fraction; the
   threshold was selected on the development split of the labelled grounding set.

An answer is supported only if every checked claim passes. The legacy lexical check is kept as
``legacy_claim_coverage_supported`` for benchmarking; it is not used by the request path.
"""

import re
import unicodedata
from dataclasses import dataclass, field

_WORD_RE = re.compile(r"[a-zA-Z0-9çğıöşüÇĞİÖŞÜâîûÂÎÛ]+")

# Deliberately small: only high-frequency function words in each language.
_STOPWORDS = frozenset({
    # English
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being", "of", "in", "on", "to",
    "for", "and", "or", "with", "this", "that", "it", "as", "by", "at", "from", "your", "you",
    "i", "we", "they", "he", "she", "not", "no", "yes", "if", "then", "so", "but", "which",
    "who", "what", "when", "where", "how", "do", "does", "did", "has", "have", "had", "will",
    "would", "can", "could", "should", "may", "might", "these", "those", "there", "here",
    "its", "their", "both", "each", "also", "any", "all", "such", "than", "into", "about",
    "more", "most", "other", "only", "very", "just", "while", "whereas", "however",
    # generic discourse / advice vocabulary: carries no checkable institutional content
    "overlap", "overlaps", "involve", "involves", "include", "includes", "including", "cover",
    "covers", "covered", "covering", "focus", "focuses", "focused", "main", "mainly", "key",
    "provide", "provides", "use", "uses", "using", "used", "based", "related", "aspect",
    "aspects", "practice", "student", "students", "good", "great", "well", "choice", "option",
    "options", "help", "helps", "useful", "important", "interested", "interest", "like",
    "want", "need", "first", "next", "start", "build", "builds", "building", "taught", "teach",
    "teaches", "offers", "offered", "listed", "lists", "list", "according", "say", "says",
    "said", "specifically", "particular", "generally", "typically", "e.g", "etc", "summary",
    "worth", "carries", "carry",
    # Turkish
    "bir", "bu", "şu", "o", "ve", "ile", "için", "de", "da", "mi", "mı", "mu", "mü", "ne",
    "gibi", "ama", "fakat", "ise", "olan", "olarak", "var", "yok", "değil", "evet", "hayır",
    "göre", "kadar", "daha", "çok", "az", "her", "hiç", "ki", "ya", "veya", "sen", "ben", "biz",
    "siz", "onlar", "olduğu", "olduğunu", "üzerinden", "hem", "ayrıca", "yani", "dir", "dır",
    "tir", "tır", "dur", "dür", "ın", "in", "un", "ün", "nin", "nın", "dan", "den", "tan", "ten",
    "iki", "derstir", "dersidir", "öğrenci", "öğrenciler", "ilgili", "içerir", "işler", "işlenir",
    "işleniyor", "odaklanır", "yer", "alır", "alıyor", "bakmalısın", "uygun", "olur", "olabilir",
    "kapsar", "kapsıyor", "kapsamaktadır", "iyi", "güzel", "önemli", "konularını", "konuları",
})

# Turkish academic vocabulary -> English evidence vocabulary. Keys are matched as token prefixes
# so inflected forms ("kredisi", "seçmeliler", "önkoşulu") map too. Values may be multi-word.
_TR_EN_PREFIXES = (
    ("önkoşul", "prerequisite"), ("onkosul", "prerequisite"), ("ön", "prerequisite"),
    ("eşkoşul", "corequisite"), ("koşul", "prerequisite"),
    ("seçmeli", "electives"), ("secmeli", "electives"), ("çekirdek", "core"), ("cekirdek", "core"),
    ("serbest", "free"), ("zorunlu", "required"), ("gerekli", "required"), ("gerek", "required"),
    ("kredi", "credits"), ("akts", "ects"), ("ders", "course"), ("dönem", "semester term"),
    ("donem", "semester term"), ("yarıyıl", "semester"), ("yıl", "year"), ("havuz", "pool"),
    ("yan", "minor"), ("anadal", "major"), ("program", "program"), ("müfredat", "curriculum"),
    ("mufredat", "curriculum"), ("toplam", "total"), ("asgari", "minimum"), ("en", "minimum"),
    ("değerlendir", "assessment grading"), ("notlandır", "grading"), ("not", "grade"),
    ("sınav", "exam"), ("sinav", "exam"), ("vize", "midterm"), ("ara", "midterm"),
    ("final", "final"), ("ödev", "homework assignments"), ("odev", "homework assignments"),
    ("proje", "project"), ("katılım", "attendance"), ("devam", "attendance"),
    ("öğrenme", "learning"), ("çıktı", "outcomes"), ("cikti", "outcomes"), ("konu", "topics"),
    ("içerik", "content"), ("öğretim", "instructor"), ("hoca", "instructor"),
    ("makine", "machine"), ("öğrenmesi", "learning"), ("doğal", "natural"), ("dil", "language"),
    ("işleme", "processing"), ("bilgisayar", "computer"), ("görü", "vision"), ("görüntü", "image"),
    ("veri", "data"), ("yapı", "structures"), ("algoritma", "algorithms"), ("güvenlik", "security"),
    ("ağ", "networks"), ("istatistik", "statistics statistical"), ("olasılık", "probability"),
    ("üniversite", "university"), ("fakülte", "faculty"), ("mühendislik", "engineering"),
    ("bilim", "science sciences"), ("matematik", "mathematics"), ("fizik", "physics"),
    ("önerilen", "suggested recommended"), ("öneri", "suggested recommended"),
    ("bitirme", "graduation project"), ("mezuniyet", "graduation"), ("kural", "rule"),
    ("taşma", "overflow"), ("fazla", "beyond extra"), ("aşan", "beyond"), ("sayılır", "count"),
    ("sayıl", "count"), ("alan", "area"), ("temel", "basic fundamentals"), ("ileri", "advanced"),
    ("giriş", "introduction"), ("uygulama", "applications applied"), ("model", "model models"),
    ("sinir", "neural"), ("derin", "deep"), ("metin", "text textual"), ("anlam", "semantic"),
    ("denetimsiz", "unsupervised"), ("denetimli", "supervised"), ("kelime", "word words"),
    ("gömme", "embeddings"), ("sınıflandır", "classification"), ("siniflandir", "classification"),
    ("ağlar", "networks"), ("ağı", "networks"), ("çeviri", "translation"), ("regresyon", "regression"),
    ("karar", "decision"), ("ağaç", "trees"), ("optimizasyon", "optimization"), ("görsel", "visual"),
)

# English morphological variants collapse to one key so "credit"/"credits", "elective"/"electives"
# and "requirement"/"required" match.
_EN_VARIANTS = (
    ("credit", "credits"), ("elective", "electives"), ("require", "required"),
    ("prerequisit", "prerequisite"), ("course", "course"), ("topic", "topics"),
    ("outcome", "outcomes"), ("assignment", "assignments"), ("homework", "assignments"),
    ("exam", "exam"), ("grad", "grading"), ("assess", "grading"), ("semester", "semester"),
    ("learn", "learning"), ("algorithm", "algorithms"), ("structure", "structures"),
    ("network", "networks"), ("model", "models"), ("statistic", "statistics"),
    ("program", "program"), ("minor", "minor"), ("pool", "pool"), ("count", "count"),
    ("recommend", "suggested"), ("suggest", "suggested"), ("project", "project"),
    ("catalog", "curriculum"), ("catalogue", "curriculum"),
)

_COURSE_CODE_RE = re.compile(r"\b([A-Z]{2,5})\s?(\d{3,5}[A-Z]?)\b")
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9])(\d+(?:[.,]\d+)?)(?![0-9])(?![A-Za-z]\b)")  # not "3D"
# Sentence boundaries, plus "; " which separates independent clauses in either language.
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-ZÇĞİÖŞÜ0-9\"'(*])|(?<=;)\s+|\n+")
_MARKDOWN_RE = re.compile(r"[*_`#>]+")
_ANAPHOR_RE = re.compile(
    r"^(?:it|its|this|these|they|their|the course|this course|the class|both|"
    r"bu|bunun|bunlar|ders|dersin|dersi|dersler|o|onun|her iki)\b",
    re.IGNORECASE,
)

# Academic-rule vocabulary that makes an otherwise code-free sentence an institutional claim.
_ANCHOR_TERMS = (
    "su credit", "su kredi", "ects", "akts", "prerequisite", "corequisite", "önkoşul", "ön koşul",
    "core elective", "area elective", "free elective", "required course", "çekirdek seçmeli",
    "alan seçmeli", "serbest seçmeli", "zorunlu ders", "university course", "üniversite ders",
    "faculty course", "fakülte ders", "minor", "yan dal", "curriculum", "müfredat", "syllabus",
    "grading", "graded", "midterm", "final exam", "vize", "instructor", "öğretim üyesi", "hoca",
    "learning outcome", "öğrenme çıktı", "sabancı", "sabanci", "fens", "fass", "sbs",
    "this course", "the course covers", "bu ders", "dersin içeriği", "dersinde", "the syllabus",
    "graduation requirement", "mezuniyet", "overflow", "credits of", "kredisi",
)

# Honest gap statements are not claims to ground (CLAUDE.md section 1: abstain, never guess).
_HEDGE_PHRASES = (
    # English
    "not specified", "not mentioned", "not provided", "not available", "no information",
    "cannot determine", "unable to determine", "does not specify", "do not specify",
    "is not clear", "please provide", "more information is needed", "to give a precise answer",
    "for a more accurate answer", "we don't have", "we do not have", "cannot verify",
    "not found in", "no specific information", "do not contain", "does not contain",
    "do not include", "does not include", "not included in", "not listed", "not stated",
    "does not list", "do not list",
    "is not in the", "are not in the", "not in the available", "no details", "isn't available",
    "aren't available", "could not find", "couldn't find", "not covered by the", "no data",
    "not present in", "sources do not", "source does not", "records do not", "record does not",
    "context does not", "context do not", "not provided in", "you may check", "check the official",
    "please check", "please contact", "contact the course", "contact your", "if you need that",
    # Turkish
    "bilgi bulunmamaktadır", "bilgi verilmemiştir", "bilgi yer almamaktadır",
    "belirtilmemiştir", "belirtilmediği için", "bulunmamaktadır", "netleştirmek için",
    "daha doğru bir cevap için", "kesin bir cevap için", "lütfen belirtin",
    "doğrulayamıyorum", "bilgi bulunmuyor", "yer almıyor", "bulunmuyor", "belirtilmemiş",
    "bilgi yok", "verilmemiş", "kaynaklarda yok", "kaynaklarda bu", "erişemiyorum",
    "doğrulanamıyor", "teyit edemiyorum", "mevcut değil", "iletişime geç", "danışmanınıza",
    # Referrals: they point the student to where a fact can be confirmed and assert nothing.
    "danışmanına danış", "danışmanından", "danışmanın yardım", "yardım etmesi gerek",
    "öğretim üyesiyle görüş", "öğretim üyesi ile görüş", "öğretim üyesine danış",
    "syllabus sayfasından", "syllabus sayfasını", "syllabus sayfasına", "doğrulayabilirsin",
    "teyit edebilirsin", "bulamadım", "elimde yok",
    "ask your advisor", "check with your advisor", "the syllabus page", "ask the instructor",
    "confirm with the instructor", "you can confirm", "i could not find",
)

# Below this many content tokens a fragment is a heading, label or connective.
_MIN_CLAIM_TOKENS = 3

# Support threshold on best-span token coverage. Selected on the development split only
# (authored + hand-labelled pipeline answers + perturbations; evaluation/grounding_benchmark.py)
# by the preregistered rule: maximum fabrication catch with false refusal <= 10%; ties -> lower.
# Dev sweep: 0.5 -> catch 0.952 / FR 0.028; 0.6 -> 0.968 / 0.056; 0.7 -> 0.984 / 0.194.
DEFAULT_SUPPORT_THRESHOLD = 0.6

# Server-computed context documents that count as grounding evidence in addition to retrieved
# records (main.py). ``request_intent`` and ``conversation_context`` are deliberately absent:
# the first is a routing marker and the second contains earlier model output, which must never
# be able to ground a new answer.
SERVER_GROUNDING_DOCUMENT_TYPES = frozenset({
    "degree_audit_result",
    "academic_stage_plan",
    "user_course_history",
    "course_recommendation_strategy",
    "course_recommendation_candidate",
})

# Legacy (v1) constants, kept for the benchmark comparison only.
_LEGACY_MIN_CLAIM_TOKENS = 4
_LEGACY_MIN_OVERLAP = 0.3
_LEGACY_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


@dataclass(frozen=True)
class ClaimCheck:
    text_sha_prefix: str
    checkworthy: bool
    support: float | None
    reason: str | None = None


@dataclass(frozen=True)
class GroundingReport:
    supported: bool
    claims: tuple[ClaimCheck, ...] = field(default_factory=tuple)
    reasons: tuple[str, ...] = field(default_factory=tuple)

    @property
    def checked(self) -> int:
        return sum(claim.checkworthy for claim in self.claims)

    @property
    def min_support(self) -> float | None:
        values = [claim.support for claim in self.claims if claim.checkworthy and claim.support is not None]
        return min(values) if values else None


# ----------------------------------------------------------------------------- normalisation

def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").replace("İ", "i").lower()


_TR_CHARS = frozenset("çğıöşü")
_TR_SUFFIX_RE = re.compile(
    r"(?:lar|ler|ları|leri|nın|nin|nun|nün|dır|dir|dur|dür|tır|tir|ını|ini|ında|inde|yla|yle|"
    r"dan|den|tan|ten|sı|su|sü|mak|mek|iyor|ıyor)$"
)
_EN_SUFFIXES = ("ations", "ation", "ings", "ing", "ions", "ion", "ed", "es", "s", "e", "ly")


def _stem_en(token: str) -> str:
    for suffix in _EN_SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            return token[: -len(suffix)]
    return token


def _token_info(token: str) -> tuple[list[str], bool]:
    """Canonical forms of a token and whether it is Turkish with no English mapping."""

    for prefix, mapped in _TR_EN_PREFIXES:
        if token.startswith(prefix) and (len(prefix) >= 4 or token == prefix):
            return [_stem_en(part) for part in mapped.split()], False
    for prefix, mapped in _EN_VARIANTS:
        if token.startswith(prefix):
            return [_stem_en(mapped)], False
    if any(ch in _TR_CHARS for ch in token) or _TR_SUFFIX_RE.search(token):
        return [token], True
    return [_stem_en(token)], False


def _claim_tokens(text: str) -> tuple[set[str], set[str]]:
    """(comparable tokens, unmapped Turkish tokens) of a claim; numbers and codes excluded."""

    comparable: set[str] = set()
    turkish: set[str] = set()
    for match in _WORD_RE.finditer(_fold(text)):
        token = match.group(0)
        if token in _STOPWORDS or len(token) <= 2 or token.isdigit():
            continue
        canonicals, unmapped = _token_info(token)
        for canonical in canonicals:
            if canonical in _STOPWORDS or len(canonical) <= 2:
                continue
            (turkish if unmapped else comparable).add(canonical)
    return comparable, turkish


def _content_tokens(text: str) -> set[str]:
    comparable, turkish = _claim_tokens(text)
    return comparable | turkish


def normalize_code(subject: str, number: str) -> str:
    return f"{subject.upper()} {number.upper()}"


def course_codes(text: str) -> list[str]:
    return [normalize_code(s, n) for s, n in _COURSE_CODE_RE.findall(text or "")]


def _numbers(text: str) -> set[str]:
    """Numbers outside course codes, normalised (3.0 -> 3, 3,5 -> 3.5)."""

    stripped = _COURSE_CODE_RE.sub(" ", text or "")
    values = set()
    for raw in _NUMBER_RE.findall(stripped):
        value = raw.replace(",", ".")
        try:
            number = float(value)
        except ValueError:
            continue
        values.add(str(int(number)) if number.is_integer() else str(number))
    return values


# ----------------------------------------------------------------------------- claim units

def _is_hedge(sentence: str) -> bool:
    lowered = _fold(sentence)
    return any(phrase in lowered for phrase in _HEDGE_PHRASES)


_HEDGE_CLAUSE_SPLIT_RE = re.compile(r"\s[|—–]\s|\s-\s|;\s|\|")


def _non_hedge_remainder(sentence: str) -> str:
    """Clauses of a hedged sentence that still assert something.

    "CS 411 - Computer Security | instructor information not available" abstains about the
    instructor but still asserts that CS 411 is a security course; only the abstaining clause is
    exempt from checking.
    """

    clauses = _HEDGE_CLAUSE_SPLIT_RE.split(sentence)
    if len(clauses) < 2:
        return ""
    return " ".join(clause for clause in clauses if clause.strip() and not _is_hedge(clause))


def _clean(line: str) -> str:
    line = re.sub(r"^\s*(?:[-*+•]|\d+[.)])\s+", "", line)
    return _MARKDOWN_RE.sub("", line).strip()


def _table_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


_HTML_BREAK_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)


def claim_units(answer: str) -> list[str]:
    """Split an answer into decontextualised claim strings."""

    units: list[str] = []
    heading_context = ""
    blank_since_heading = False
    table_header: list[str] | None = None
    answer = _HTML_BREAK_RE.sub("; ", answer or "")
    for raw_line in answer.splitlines():
        line = raw_line.rstrip()
        if not line.strip():
            table_header = None
            blank_since_heading = True
            continue
        if line.strip().startswith("|"):
            cells = _table_cells(line)
            if all(re.fullmatch(r":?-{2,}:?", cell or "-") for cell in cells):
                continue  # separator row
            if table_header is None:
                table_header = [_clean(cell) for cell in cells]
                continue
            cleaned = [_clean(cell) for cell in cells]
            row_label = cleaned[0] if cleaned else ""
            header_has_codes = any(course_codes(h) for h in table_header[1:])
            if header_has_codes:
                for header, cell in zip(table_header[1:], cleaned[1:]):
                    if cell:
                        units.append(f"{header} {row_label}: {cell}")
            else:
                units.append(" ".join(
                    f"{header}: {cell}" for header, cell in zip(table_header, cleaned) if cell
                ))
            continue
        table_header = None
        stripped = line.strip()
        is_heading = bool(re.match(r"^(#{1,6}\s|\*\*[^*]+\*\*\s*:?\s*$)", stripped)) or (
            stripped.endswith(":") and len(stripped) < 90
        )
        is_bullet = bool(re.match(r"^\s*(?:[-*+•]|\d+[.)])\s+", line))
        text = _clean(line)
        if is_heading:
            codes = course_codes(text)
            heading_context = " ".join(codes) if codes else ""
            blank_since_heading = False
            if len(_content_tokens(text)) >= _MIN_CLAIM_TOKENS + 2 and not text.endswith(":"):
                units.append(text)
            continue
        inherits = bool(heading_context) and (is_bullet or not blank_since_heading)
        previous_codes: list[str] = []
        for sentence in _SENTENCE_SPLIT_RE.split(text):
            sentence = sentence.strip()
            if not sentence:
                continue
            own_codes = course_codes(sentence)
            if not own_codes:
                if previous_codes and _ANAPHOR_RE.match(sentence):
                    # Coreference-lite: "It also ..." after a sentence about CS 306 is a claim
                    # about CS 306.
                    sentence = f"{' '.join(previous_codes)}: {sentence}"
                elif inherits:
                    sentence = f"{heading_context}: {sentence}"
            else:
                previous_codes = own_codes
            units.append(sentence)
    return units


def _checkworthy(claim: str) -> bool:
    if course_codes(claim) or _numbers(claim):
        return True
    lowered = _fold(claim)
    return any(term in lowered for term in _ANCHOR_TERMS)


# ----------------------------------------------------------------------------- evidence index

@dataclass
class _Evidence:
    records: list[str]
    spans: list[tuple[int, set[str]]]
    record_tokens: list[set[str]]
    prerequisites: set[tuple[str, str]]
    category_quantities: set[tuple[str, str]]
    codes: set[str]
    numbers_by_record: list[set[str]]
    codes_by_record: list[set[str]]
    all_numbers: set[str]


def _index_evidence(evidence_texts: list[str]) -> _Evidence:
    records = [text or "" for text in evidence_texts if (text or "").strip()]
    spans: list[tuple[int, set[str]]] = []
    for index, record in enumerate(records):
        sentences = [s for s in re.split(r"(?<=[.!?:;])\s+|\n+", record) if s.strip()]
        for position in range(len(sentences)):
            window = " ".join(sentences[position:position + 2])
            spans.append((index, _content_tokens(window)))
        spans.append((index, _content_tokens(record)))
    codes_by_record = [set(course_codes(record)) for record in records]
    numbers_by_record = [_numbers(record) for record in records]
    return _Evidence(
        records=records,
        spans=spans,
        record_tokens=[_content_tokens(record) for record in records],
        prerequisites=_evidence_prerequisites(records),
        category_quantities=set().union(*(_category_quantities(r) for r in records)) if records else set(),
        codes=set().union(*codes_by_record) if codes_by_record else set(),
        numbers_by_record=numbers_by_record,
        codes_by_record=codes_by_record,
        all_numbers=set().union(*numbers_by_record) if numbers_by_record else set(),
    )


def _code_segments(claim: str) -> list[tuple[list[str], str]]:
    """Split a claim at each course-code mention so values bind to the nearest preceding code."""

    matches = list(_COURSE_CODE_RE.finditer(claim))
    if not matches:
        return [([], claim)]
    segments: list[tuple[list[str], str]] = []
    prefix = claim[: matches[0].start()]
    for position, match in enumerate(matches):
        end = matches[position + 1].start() if position + 1 < len(matches) else len(claim)
        segment = claim[match.start():end]
        segments.append(([normalize_code(*match.groups())], segment))
    if prefix.strip() and _numbers(prefix):
        segments.insert(0, ([normalize_code(*m.groups()) for m in matches], prefix))
    return segments


_UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9.])(\d+(?:[.,]\d+)?)\s*(?:-\s*)?"
    r"(su\b|ects\b|akts\b|credits?\b|kredi\w*|courses?\b|ders\w*|%|percent\b)",
    re.IGNORECASE,
)
_UNIT_LABEL_RE = re.compile(
    r"\b(su|ects|akts)(?:\s+credits?)?\s*:\s*(\d+(?:[.,]\d+)?)", re.IGNORECASE
)
_PERCENT_PREFIX_RE = re.compile(r"%\s*(\d+(?:[.,]\d+)?)")
_ENUMERATOR_RE = re.compile(r"(?:^|(?<=\s))(\d{1,2})[.)](?=\s)")


def _strip_enumerators(text: str) -> str:
    """Remove list enumerators ('1. describe ... 2. contrast') but keep 'credits: 18. Total'.

    A number followed by '.' or ')' is an enumerator only when a neighbouring value (n-1 or n+1)
    is also enumerator-shaped in the same text.
    """

    values = {int(m.group(1)) for m in _ENUMERATOR_RE.finditer(text)}
    enumerators = {v for v in values if v - 1 in values or v + 1 in values}
    if not enumerators:
        return text
    return _ENUMERATOR_RE.sub(
        lambda m: " " if int(m.group(1)) in enumerators else m.group(0), text
    )


def _norm_number(raw: str) -> str:
    number = float(raw.replace(",", "."))
    return str(int(number)) if number.is_integer() else str(number)


def _unit_name(raw: str) -> str:
    unit = raw.lower()
    if unit in {"ects", "akts"}:
        return "ects"
    if unit.startswith(("course", "ders")):
        return "course"
    if unit in {"%", "percent"}:
        return "percent"
    return "su"


def _quantities(text: str) -> tuple[set[tuple[str, str]], set[str]]:
    """(value, unit) pairs and unit-less values; list enumerators and course codes excluded."""

    stripped = _COURSE_CODE_RE.sub(" ", text or "")
    stripped = _strip_enumerators(stripped)
    pairs = {(_norm_number(v), _unit_name(u)) for v, u in _UNIT_RE.findall(stripped)}
    pairs |= {(_norm_number(v), "percent") for v in _PERCENT_PREFIX_RE.findall(stripped)}
    pairs |= {(_norm_number(v), _unit_name(u)) for u, v in _UNIT_LABEL_RE.findall(stripped)}
    bound = {value for value, _ in pairs}
    plain = {value for value in _numbers(stripped)} - bound
    return pairs, plain


_SUBCLAUSE_SPLIT_RE = re.compile(r"[.;:\n]|,|\band\b|\bve\b", re.IGNORECASE)


# "a 3 SU course", "3 SU kredilik", "3 SU'luk", "3-credit": a per-course credit, not a minimum.
_COURSE_CREDIT_ADJECTIVE_RE = re.compile(
    r"\b(?:a|an|bir)\s+\d+\s*SU\b|\d+\s*SU\s*(?:kredilik|'?l[ıi]k\b|-?credit\b)|\d+-credit\b",
    re.IGNORECASE,
)


def _category_quantities(text: str) -> set[tuple[str, str]]:
    """(category, SU value) pairs stated in one sub-clause, e.g. 'Core Electives 31 SU'.

    A pair is recorded only when a sub-clause names exactly one curriculum category and states
    exactly one SU quantity, so enumerations such as 'Core Electives 31 SU, Area Electives 9 SU'
    bind each value to its own category. Sub-clauses naming a course code are skipped.
    """

    pairs: set[tuple[str, str]] = set()
    for clause in _SUBCLAUSE_SPLIT_RE.split(text or ""):
        if _COURSE_CODE_RE.search(clause) or _COURSE_CREDIT_ADJECTIVE_RE.search(clause):
            continue  # 'CS 300 is a 3 SU required course' states a course credit, not a minimum
        su_values = {_norm_number(m.group(1)) for m in _UNIT_RE.finditer(clause)
                     if _unit_name(m.group(2)) == "su"}
        names = _categories(clause)
        if len(su_values) == 1 and len(names) == 1:
            pairs.add((next(iter(names)), next(iter(su_values))))
    return pairs


def _numbers_ok(claim: str, evidence: _Evidence) -> bool:
    for codes, segment in _code_segments(claim):
        pairs, plain = _quantities(segment)
        if not pairs and not plain:
            continue
        records = evidence.records
        if codes:
            scoped = [r for r, rc in zip(evidence.records, evidence.codes_by_record) if rc & set(codes)]
            records = scoped or evidence.records
        allowed_pairs: set[tuple[str, str]] = set()
        allowed_values: set[str] = set()
        for record in records:
            record_pairs, record_plain = _quantities(record)
            allowed_pairs |= record_pairs
            allowed_values |= record_plain | {value for value, _ in record_pairs}
        if not pairs <= allowed_pairs or not plain <= allowed_values:
            return False
    stated = _category_quantities(claim)
    if stated:
        known = evidence.category_quantities
        known_categories = {category for category, _ in known}
        for category, value in stated:
            if category in known_categories and (category, value) not in known:
                return False
    return True


def _support(claim: str, evidence: _Evidence) -> float:
    """Covered fraction of the claim's comparable tokens in its best evidence span.

    Candidate spans: every one- or two-sentence window of a record, and - for claims naming
    courses - the union of the records that mention those courses (a comparison or a summary
    sentence draws on the whole record of the course it talks about). Turkish words with no
    mapping onto the English evidence vocabulary are left out of the denominator unless they
    literally occur in the evidence; numbers and codes are checked separately and exactly.
    """

    comparable, turkish = _claim_tokens(_COURSE_CODE_RE.sub(" ", claim))
    candidates = [span for _, span in evidence.spans if span]
    codes = set(course_codes(claim))
    if codes:
        scoped: set[str] = set()
        for record_codes, tokens in zip(evidence.codes_by_record, evidence.record_tokens):
            if record_codes & codes:
                scoped |= tokens
        if scoped:
            candidates.append(scoped)
    best = 0.0
    for span in candidates:
        matched_turkish = turkish & span
        denominator = len(comparable) + len(matched_turkish)
        if denominator == 0:
            return 1.0
        coverage = (len(comparable & span) + len(matched_turkish)) / denominator
        if coverage > best:
            best = coverage
            if best >= 1.0:
                break
    if not comparable and not (turkish & set().union(*candidates) if candidates else set()):
        return 1.0
    return best


_CATEGORY_PATTERNS = (
    ("core", re.compile(r"\bcore electives?\b|çekirdek seçmeli", re.IGNORECASE)),
    ("area", re.compile(r"\barea electives?\b|alan seçmeli", re.IGNORECASE)),
    ("free", re.compile(r"\bfree electives?\b|serbest seçmeli", re.IGNORECASE)),
    ("required", re.compile(
        r"\brequired courses?\b|\brequired\b(?= pool)|course type: required|\bzorunlu\b(?! üniversite)",
        re.IGNORECASE,
    )),
    ("university", re.compile(r"\buniversity courses?\b|üniversite ders", re.IGNORECASE)),
    ("faculty", re.compile(r"\bfaculty courses?\b|fakülte ders", re.IGNORECASE)),
)


def _categories(text: str) -> set[str]:
    return {name for name, pattern in _CATEGORY_PATTERNS if pattern.search(text or "")}


def _categories_ok(claim: str, evidence: _Evidence) -> bool:
    for codes, segment in _code_segments(claim):
        if not codes:
            continue
        stated = _categories(segment)
        if not stated:
            continue
        allowed: set[str] = set()
        for record, record_codes in zip(evidence.records, evidence.codes_by_record):
            if record_codes & set(codes):
                allowed |= _categories(record)
        if allowed and not stated <= allowed:
            return False
    return True


_PREREQ_EVIDENCE_RE = re.compile(
    r"([A-Z]{2,5}\s?\d{3,5}[A-Z]?)\s*[-–][^\n]*?(?:prerequisite|önkoşul)[^:]*:\s*((?:[A-Z]{2,5}\s?\d{3,5}[A-Z]?(?:\s*(?:,|and|or|ve|veya)\s*)?)+)",
    re.IGNORECASE,
)
_RELATION_RE = re.compile(
    r"prerequisite|corequisite|önkoşul|ön koşul|eşkoşul|\brequires?\b|before taking|almadan",
    re.IGNORECASE,
)
_REVERSE_RELATION_RE = re.compile(
    r"is (?:a |the )?(?:prerequisite|requirement) (?:for|of)|önkoşulu olduğu|için önkoşul",
    re.IGNORECASE,
)
_CLAUSE_SPLIT_RE = re.compile(r";|,\s*(?:and|while|whereas)\s|\s(?:ise|and)\s(?=[A-Z]{2,5}\s?\d)", re.IGNORECASE)


def _evidence_prerequisites(records: list[str]) -> set[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    for record in records:
        for course, prereqs in _PREREQ_EVIDENCE_RE.findall(record):
            for prereq in course_codes(prereqs):
                pairs.add((course_codes(course)[0], prereq))
    return pairs


def _relations_ok(claim: str, evidence: _Evidence) -> bool:
    """A prerequisite statement between two courses must match an evidence record's direction."""

    for clause in _CLAUSE_SPLIT_RE.split(claim):
        codes = list(dict.fromkeys(course_codes(clause)))
        if len(codes) < 2 or not _RELATION_RE.search(clause):
            continue
        subject, other = codes[0], codes[1]
        if _REVERSE_RELATION_RE.search(clause):
            subject, other = other, subject
        if re.search(r"almadan|without", clause, re.IGNORECASE):
            # "you can take A without B" asserts B is NOT a prerequisite of A.
            if (codes[1], codes[0]) in evidence.prerequisites or (codes[0], codes[1]) in evidence.prerequisites:
                return False
            continue
        if (subject, other) in evidence.prerequisites:
            continue
        if any(course == subject for course, _ in evidence.prerequisites):
            return False  # the evidence states this course's prerequisites, and not this one
        # Free-text evidence: accept only if one evidence sentence relates the two courses.
        related = any(
            subject in course_codes(sentence) and other in course_codes(sentence)
            and _RELATION_RE.search(sentence)
            for record in evidence.records
            for sentence in re.split(r"(?<=[.!?])\s+|\n+", record)
        )
        if not related:
            return False
    return True


_INSTRUCTOR_RE = re.compile(
    r"taught by|instructor|lecturer|hoca|öğretim üyesi|tarafından|veriyor|dersi veren",
    re.IGNORECASE,
)
_NAME_RE = re.compile(r"\b([A-ZÇĞİÖŞÜ][a-zçğıöşü]{2,})\s+([A-ZÇĞİÖŞÜ][a-zçğıöşü]{2,})\b")


def _names_ok(claim: str, evidence: _Evidence) -> bool:
    if not _INSTRUCTOR_RE.search(claim):
        return True
    haystack = _fold(" ".join(evidence.records))
    for first, last in _NAME_RE.findall(claim):
        if _fold(f"{first} {last}") not in haystack and _fold(last) not in haystack:
            return False
    return True


def assess_grounding(
    answer: str,
    evidence_texts: list[str],
    *,
    support_threshold: float = DEFAULT_SUPPORT_THRESHOLD,
) -> GroundingReport:
    """Claim-level grounding report; ``supported`` is False if any checked claim fails."""

    import hashlib

    evidence = _index_evidence(list(evidence_texts or []))
    if not evidence.records:
        return GroundingReport(False, (), ("no_evidence",))
    checks: list[ClaimCheck] = []
    reasons: list[str] = []
    for unit in claim_units(answer):
        digest = hashlib.sha256(unit.encode()).hexdigest()[:12]
        if _is_hedge(unit):
            remainder = _non_hedge_remainder(unit)
            if not remainder or not (course_codes(remainder) or _numbers(remainder)):
                checks.append(ClaimCheck(digest, False, None, "hedge"))
                continue
            unit = remainder
        content = _content_tokens(_COURSE_CODE_RE.sub(" ", unit))
        if not _checkworthy(unit) or (len(content) < _MIN_CLAIM_TOKENS and not course_codes(unit) and not _numbers(unit)):
            checks.append(ClaimCheck(digest, False, None, "not_checkworthy"))
            continue
        unknown_codes = [code for code in course_codes(unit) if code not in evidence.codes]
        if unknown_codes:
            checks.append(ClaimCheck(digest, True, 0.0, "unknown_course_code"))
            reasons.append("unknown_course_code")
            continue
        if not _numbers_ok(unit, evidence):
            checks.append(ClaimCheck(digest, True, 0.0, "unsupported_number"))
            reasons.append("unsupported_number")
            continue
        if not _categories_ok(unit, evidence):
            checks.append(ClaimCheck(digest, True, 0.0, "unsupported_category"))
            reasons.append("unsupported_category")
            continue
        if not _relations_ok(unit, evidence):
            checks.append(ClaimCheck(digest, True, 0.0, "unsupported_relation"))
            reasons.append("unsupported_relation")
            continue
        if not _names_ok(unit, evidence):
            checks.append(ClaimCheck(digest, True, 0.0, "unknown_name"))
            reasons.append("unknown_name")
            continue
        support = _support(unit, evidence)
        if support < support_threshold:
            checks.append(ClaimCheck(digest, True, support, "low_support"))
            reasons.append("low_support")
            continue
        checks.append(ClaimCheck(digest, True, support, None))
    # Headings and labels are too short to be claim units, but a course code there still names
    # what the answer is about ("**CS 302 - Data Structures**"). Codes outside abstention lines
    # must exist in the evidence.
    if "unknown_course_code" not in reasons:
        for line in _HTML_BREAK_RE.sub("; ", answer or "").splitlines():
            asserting = _non_hedge_remainder(line) if _is_hedge(line) else line
            if asserting.strip():
                if any(code not in evidence.codes for code in course_codes(asserting)):
                    reasons.append("unknown_course_code")
                    break
    return GroundingReport(not reasons, tuple(checks), tuple(dict.fromkeys(reasons)))


_DEGENERATE_WORD_RE = re.compile(r"\w+", re.UNICODE)


def is_degenerate(answer: str, *, truncated: bool = False) -> bool:
    """A looping or cut-off generation that no sentence-level check can repair.

    A small local model sometimes repeats a phrase until the token limit. Its sentences may each
    look harmless, so grounding alone does not catch it. Degenerate when the answer was cut at the
    token limit, when a non-empty line repeats three times, when a prose sentence repeats three
    times or two sentences repeat twice, or when fewer than 45% of the word 4-grams of a 60+ word
    answer are distinct.
    """

    text = answer or ""
    if truncated:
        return True
    lines = [line.strip().lower() for line in text.splitlines() if len(line.strip()) > 12]
    if lines and max(lines.count(line) for line in set(lines)) >= 3:
        return True
    # Prose sentences (table rows excluded: cells legitimately repeat) that come back verbatim:
    # one sentence three times, or two different sentences twice each.
    prose = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("|"))
    sentences = [
        " ".join(_DEGENERATE_WORD_RE.findall(part.lower()))
        for part in re.split(r"(?<=[.!?])\s+|\n+", prose)
    ]
    counts: dict[str, int] = {}
    for sentence in sentences:
        if len(sentence) >= 30:
            counts[sentence] = counts.get(sentence, 0) + 1
    repeated = [n for n in counts.values() if n >= 2]
    if repeated and (max(repeated) >= 3 or len(repeated) >= 2):
        return True
    words = [w.lower() for w in _DEGENERATE_WORD_RE.findall(text)]
    if len(words) >= 60:
        grams = [tuple(words[i:i + 4]) for i in range(len(words) - 3)]
        if len(set(grams)) / len(grams) < 0.45:
            return True
    return False


_PRUNE_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[\"'(*A-ZÇĞİÖŞÜ0-9])")


@dataclass(frozen=True)
class PrunedAnswer:
    text: str
    removed: int
    kept_checked: int
    report: GroundingReport


def prune_unsupported(answer: str, evidence_texts: list[str]) -> PrunedAnswer | None:
    """Remove sentences that fail the claim checks; return None when nothing verifiable remains.

    Grounding v2 rejects a whole answer for one unsupported sentence. A small local model often
    writes a correct, supported core plus one invented detail (a percentage, a name). Dropping
    exactly the sentences that fail the same hard checks and span-support threshold keeps the
    verified part. The pruned answer is re-assessed as a whole and must pass on its own and keep
    at least one checked, supported claim; otherwise the caller abstains as before.
    """

    evidence = list(evidence_texts or [])
    if not evidence or not (answer or "").strip():
        return None
    kept_lines: list[str] = []
    removed = 0
    for line in answer.splitlines():
        if not line.strip():
            kept_lines.append(line)
            continue
        kept_parts: list[str] = []
        for part in _PRUNE_SENTENCE_RE.split(line):
            if not part.strip():
                continue
            if assess_grounding(part, evidence).supported:
                kept_parts.append(part)
            else:
                removed += 1
        if kept_parts:
            kept_lines.append(" ".join(kept_parts))
    if not removed:
        return None
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(kept_lines)).strip()
    if not text:
        return None
    report = assess_grounding(text, evidence)
    kept_checked = sum(1 for check in report.claims if check.checkworthy and check.reason is None)
    if not report.supported or kept_checked < 1:
        return None
    return PrunedAnswer(text=text, removed=removed, kept_checked=kept_checked, report=report)


def claim_coverage_supported(answer: str, evidence_texts: list[str]) -> bool:
    """Request-path entry point used by ``main.py``; see ``assess_grounding``."""

    return assess_grounding(answer, evidence_texts).supported


# ----------------------------------------------------------------------------- legacy (v1)

_LEGACY_WORD_RE = re.compile(r"[a-zA-Z0-9çğıöşüÇĞİÖŞÜ]+")
_LEGACY_STOPWORDS = frozenset({
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being", "of", "in", "on", "to",
    "for", "and", "or", "with", "this", "that", "it", "as", "by", "at", "from", "your", "you",
    "i", "we", "they", "he", "she", "not", "no", "yes", "if", "then", "so", "but", "which",
    "who", "what", "when", "where", "how", "do", "does", "did", "has", "have", "had", "will",
    "would", "can", "could", "should", "may", "might", "these", "those", "there", "here",
    "bir", "bu", "şu", "o", "ve", "ile", "için", "de", "da", "mi", "mı", "mu", "mü", "ne",
    "gibi", "ama", "fakat", "ise", "olan", "olarak", "var", "yok", "değil", "evet", "hayır",
    "göre", "kadar", "daha", "çok", "az", "her", "hiç", "ki", "ya", "veya", "sen", "ben", "biz",
    "siz", "onlar", "olduğu", "olduğunu", "üzerinden",
})


def _legacy_significant_tokens(text: str) -> set[str]:
    return {
        token
        for token in (match.group(0).lower() for match in _LEGACY_WORD_RE.finditer(text or ""))
        if len(token) > 2 and token not in _LEGACY_STOPWORDS
    }


_LEGACY_HEDGES = (
    "not specified", "not mentioned", "not provided", "not available", "no information",
    "cannot determine", "unable to determine", "does not specify", "is not clear",
    "please provide", "more information is needed", "to give a precise answer",
    "for a more accurate answer", "we don't have", "we do not have", "cannot verify",
    "not found in", "no specific information",
    "bilgi bulunmamaktadır", "bilgi verilmemiştir", "bilgi yer almamaktadır",
    "belirtilmemiştir", "belirtilmediği için", "bulunmamaktadır", "netleştirmek için",
    "daha doğru bir cevap için", "kesin bir cevap için", "lütfen belirtin",
    "doğrulayamıyorum", "bilgi bulunmuyor",
)


def legacy_claim_coverage_supported(answer: str, evidence_texts: list[str]) -> bool:
    """The pre-2026-12 answer-level lexical check, reproduced exactly for comparison."""

    evidence_vocab = _legacy_significant_tokens(" ".join(evidence_texts))
    if not evidence_vocab:
        return False
    for sentence in _LEGACY_SENTENCE_SPLIT_RE.split(answer or ""):
        lowered = sentence.lower()
        if any(phrase in lowered for phrase in _LEGACY_HEDGES):
            continue
        tokens = _legacy_significant_tokens(sentence)
        if len(tokens) < _LEGACY_MIN_CLAIM_TOKENS:
            continue
        if len(tokens & evidence_vocab) / len(tokens) < _LEGACY_MIN_OVERLAP:
            return False
    return True
