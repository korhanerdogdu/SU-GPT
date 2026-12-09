from __future__ import annotations

"""
Deterministic parser for a list of taken courses pasted into the chat.

Students paste what they took -- a SUIS transcript copied from the web page or PDF, or a typed list
such as ``CS 201 A 3`` / ``MATH 101 Calculus I B+ 3.00`` / ``Aldığım dersler: CS 201 (A), NS 101
(A-)``. ``parse_pasted_courses`` returns the courses (with grades and SU credits when given) or
None when the message is not clearly a pasted list -- a question or a single-course command
("CS 201'i aldım", "CS 201 ve CS 204 hangisi zor") is left to the existing parsers.

Order of attempts:

1. ``transcript_parser.parse_transcript_text`` -- a full transcript text with "Fall 2023-2024
   Status:" headers keeps its terms, credits and grades exactly as the PDF importer would.
2. A line/segment parser for typed or partially copied lists.

Both paths de-duplicate through ``transcript_parser._build_result`` (latest attempt per course
wins; a withdrawal that was never retaken is not a completed course). No model call, no invented
course, credit or grade: a credit that is neither pasted nor in the official catalog is 0 with a
warning, a missing grade stays "" (does not count in GPA).
"""

import re
from dataclasses import dataclass, field
from functools import lru_cache

from modules import course_commands, course_planner, transcript_parser
from modules.config import DEGREE_DATA_DIR
from modules.transcript_parser import ALL_GRADES, TranscriptAttempt, TranscriptCourse


@dataclass
class PastedCourses:
    courses: list[TranscriptCourse]
    with_grades: int
    warnings: list[str] = field(default_factory=list)
    source: str = "list"                     # "transcript_text" | "list"
    unresolved_codes: list[str] = field(default_factory=list)  # not in the official catalog


# Same shape as course_commands.COURSE_RE (subject 2-5 letters + 3-5 digits + optional suffix
# letter, optional space/hyphen), anchored so it cannot start or end inside a longer token.
_CODE_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-z]{2,5})\s*-?\s*(\d{3,5})([A-Za-z]?)(?![A-Za-z0-9])"
)
# A Turkish case suffix glued to a code ("CS 201'i", "MATH 101’den") is part of the code token.
_SUFFIX_RE = re.compile(r"^['’][A-Za-zçğıöşüÇĞİÖŞÜ]+")
_TOKEN_RE = re.compile(r"[A-Za-zçğıöşüÇĞİÖŞÜ]+[+-]?|\d+(?:[.,]\d+)?")
_LEVEL_TOKENS = frozenset({"UG", "FDY", "MA", "DR", "SP"})
_STATUS_TOKENS = {"repeated": "Repeated", "excluded": "Excluded"}
_TERM_RE = re.compile(r"\b(Fall|Spring|Summer|Güz|Guz|Bahar|Yaz)\s+(\d{4})\s*[-/]\s*(\d{4})\b", re.IGNORECASE)
_SEASON = {"fall": "Fall", "güz": "Fall", "guz": "Fall", "spring": "Spring", "bahar": "Spring",
           "summer": "Summer", "yaz": "Summer"}
_MAX_CREDIT = 20.0

_FOLD = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u"})

# Framing words around a pasted list; they do not make it a question.
_FRAMING = frozenset("""
aldigim aldiklarim aldim dersler ders derslerim dersleri derslerimi notlarim notlar notum notlarimla
notlariyla transkript transkriptim transcript transkriptimdeki my courses course i took taken
completed complete aldigim gectigim gectim tamamladigim tamamladim list listem listesi listesidir
here are these sunlar bunlar sunlardir ve and ile grades grade with the previous onceki donem
donemi term semester gecen bu ive i've have done passed of so far simdiye kadar kadar simdiye
cs bolum gpa su kredi kredisi credit credits ects akts harf notu letter
""".split())

# Words that make the message a question or a request, never a paste.
_QUESTION_RE = re.compile(
    r"^(?:hangi\w*|nedir|neler\w*|nasil|niye|neden|kac|mi|mu|misin|miyim|midir|musun|oner\w*"
    r"|tavsiye\w*|istiyorum|isterim|almak|alsam|alayim|almali\w*|alacag\w*|alabilir\w*|zor|kolay"
    r"|sence|karsilastir\w*|fark\w*|which|what|how|why|should|could|would|recommend\w*"
    r"|suggest\w*|versus|vs|compare\w*|harder|easier|better|want|wanna|help)$"
)


def _fold(word: str) -> str:
    return word.replace("İ", "i").replace("I", "i").lower().translate(_FOLD)


@lru_cache(maxsize=2)
def _known_subjects(data_dir: str) -> frozenset[str]:
    """Subjects of the official catalog and the latest schedule; filters "FALL 2023"-like noise."""
    subjects: set[str] = set()
    for code in list(course_planner._catalog(data_dir)) + list(course_planner._offered_course_codes(data_dir)):
        match = re.match(r"^([A-Z]+)\d", code)
        if match:
            subjects.add(match.group(1))
    return frozenset(subjects)


@dataclass
class _Hit:
    code: str          # display form, "CS 201"
    start: int
    end: int           # end of the code token, case suffix included


def _codes_in_line(line: str, subjects: frozenset[str]) -> list[_Hit]:
    hits: list[_Hit] = []
    for match in _CODE_RE.finditer(line):
        subject = match.group(1).upper()
        if subject not in subjects:
            continue
        number, suffix = match.group(2), match.group(3).upper()
        end = match.end()
        if suffix:
            # "CS201A" with no space: keep the suffix only if that exact course exists; otherwise
            # the letter is a glued grade and goes back to the tail.
            if course_planner.resolve(f"{subject}{number}{suffix}") is None and \
                    course_planner.resolve(f"{subject}{number}") is not None:
                end = match.end(2)
                suffix = ""
        code = course_planner.display_code(f"{subject}{number}{suffix}")
        tail = line[end:]
        suffix_match = _SUFFIX_RE.match(tail)
        if suffix_match:
            end += suffix_match.end()
        hits.append(_Hit(code, match.start(), end))
    return hits


def _title_words(code: str) -> list[str]:
    return [_fold(w) for w in _TOKEN_RE.findall(course_planner.official_name(code) or "")]


def _parse_tail(code: str, tail: str) -> tuple[str, float | None, str | None, list[str]]:
    """(grade, credit, status, residual words) from the text after a course code.

    The grade is the LAST grade-looking token, followed only by an optional credit/ECTS number or a
    status word. "I" is a valid grade code but also a Roman numeral ("Calculus I"), so it counts
    as a grade only when it stands alone, follows a level token (UG I 3.00), or follows the
    complete official title ("Calculus I I").
    """
    tokens = _TOKEN_RE.findall(tail)
    idx = len(tokens) - 1
    status = None
    numbers: list[str] = []
    trailing_framing: list[str] = []
    while idx >= 0:
        token = tokens[idx]
        if token.lower() in _STATUS_TOKENS and status is None and not numbers:
            status = _STATUS_TOKENS[token.lower()]
        elif token[0].isdigit():
            numbers.insert(0, token)
        elif _fold(token) in _FRAMING and token.upper() not in ALL_GRADES:
            trailing_framing.insert(0, token)  # "CS 204 B aldım", "CS 201 A ve ..."
        else:
            break
        idx -= 1
    grade = ""
    alpha = [t for t in tokens if not t[0].isdigit()]
    if idx >= 0:
        candidate = tokens[idx]
        before = [t for t in tokens[:idx] if not t[0].isdigit()]
        is_grade = False
        if candidate in ALL_GRADES:
            if candidate != "I":
                is_grade = True
            else:
                is_grade = (
                    not before
                    or before[-1] in _LEVEL_TOKENS
                    or [_fold(w) for w in before] == _title_words(code)
                )
        elif len(alpha) == 1 and candidate.upper() in ALL_GRADES and candidate.upper() != "I":
            is_grade = True  # "cs 201 (b+)" -- a lone lower-case grade is unambiguous
        if is_grade:
            grade = candidate.upper()
            idx -= 1
    credit = None
    if grade and numbers:
        value = float(numbers[0].replace(",", "."))
        if 0 <= value <= _MAX_CREDIT:
            credit = value
    residual = [t for t in tokens[: idx + 1] if not t[0].isdigit() and t not in _LEVEL_TOKENS]
    residual += trailing_framing
    return grade, credit, status, residual


def _from_transcript(text: str) -> PastedCourses | None:
    parsed = transcript_parser.parse_transcript_text([text])
    if not parsed.courses:
        return None
    return PastedCourses(
        courses=parsed.courses,
        with_grades=sum(1 for c in parsed.courses if c.grade),
        warnings=list(parsed.warnings),
        source="transcript_text",
    )


def parse_pasted_courses(text: str) -> PastedCourses | None:
    raw = (text or "").strip()
    if not raw:
        return None
    transcript = _from_transcript(raw)
    if transcript is not None:
        return transcript
    if "?" in raw:
        return None

    data_dir = str(DEGREE_DATA_DIR)
    subjects = _known_subjects(data_dir)
    attempts: list[TranscriptAttempt] = []
    pasted_credit: dict[str, float] = {}
    residual_words: list[str] = []
    code_lines = 0
    current_term = ""

    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        hits = _codes_in_line(line, subjects)
        term_match = _TERM_RE.search(line)
        if not hits:
            if term_match:
                season = _SEASON[_fold(term_match.group(1))]
                current_term = f"{season} {term_match.group(2)}-{term_match.group(3)}"
                continue
            residual_words += _TOKEN_RE.findall(line)
            continue
        code_lines += 1
        residual_words += _TOKEN_RE.findall(line[: hits[0].start])
        for i, hit in enumerate(hits):
            tail_end = hits[i + 1].start if i + 1 < len(hits) else len(line)
            grade, credit, status, residual = _parse_tail(hit.code, line[hit.end:tail_end])
            residual_words += residual
            attempts.append(TranscriptAttempt(
                course_code=hit.code,
                title=course_planner.official_name(hit.code),
                grade=grade,
                credit=credit if credit is not None else 0.0,
                ects=0.0,
                term=current_term,
                status=status,
            ))
            if credit is not None:
                pasted_credit[hit.code] = credit

    distinct = {a.course_code for a in attempts}
    if len(distinct) < 2:
        return None
    folded = [_fold(w).rstrip("+-") for w in residual_words]
    if any(_QUESTION_RE.match(w) for w in folded):
        return None
    graded = any(a.grade for a in attempts)
    command = course_commands.parse_course_history_command(raw)
    if command is not None and (command.is_remove or command.status != "completed"):
        return None  # "CS 201, CS 204 sil" / "... kaldım" belong to the course-history command
    if code_lines < 2:
        if command is not None and not graded:
            return None  # "CS 201 ve CS 204'ü aldım" is a single-line course command
        remaining = [w for w in folded if w and w not in _FRAMING and w not in ALL_GRADES]
        if len(remaining) > 4:
            return None

    result = transcript_parser._build_result(attempts)
    warnings: list[str] = []
    unresolved: list[str] = []
    courses: list[TranscriptCourse] = []
    for course in result.courses:
        record = course_planner.resolve(course.course_code)
        catalog_su = record.get("su_credits") if record else None
        if record is None:
            unresolved.append(course.course_code)
        su = pasted_credit.get(course.course_code)
        if su is None:
            if isinstance(catalog_su, (int, float)):
                su = float(catalog_su)
            else:
                su = 0.0
                warnings.append(
                    f"{course.course_code}: SU credits unknown (not pasted and not in the official "
                    "catalog); recorded as 0."
                )
        elif isinstance(catalog_su, (int, float)) and float(catalog_su) != su:
            warnings.append(
                f"{course.course_code}: pasted {su:g} SU credits differ from the official catalog "
                f"({float(catalog_su):g})."
            )
        ects = record.get("ects") if record else None
        courses.append(TranscriptCourse(
            course_code=course.course_code,
            title=course.title or (record.get("official_name", "") if record else ""),
            grade=course.grade,
            su_credits=su,
            ects=float(ects) if isinstance(ects, (int, float)) else 0.0,
            term=course.term,
            counts_in_gpa=course.counts_in_gpa,
        ))
    if unresolved:
        warnings.append("Not found in the official course catalog: " + ", ".join(unresolved) + ".")
    withdrawn = sorted(distinct - {c.course_code for c in courses})
    if withdrawn:
        warnings.append(
            "Not counted as completed (withdrawn with W, or excluded): " + ", ".join(withdrawn) + "."
        )
    return PastedCourses(
        courses=courses,
        with_grades=sum(1 for c in courses if c.grade),
        warnings=warnings,
        source="list",
        unresolved_codes=unresolved,
    )
