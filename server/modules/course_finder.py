from __future__ import annotations

"""
Deterministic "which <category> courses can I take?" finder.

Students ask for the courses they can still take in one requirement category ("alabileceğim temel
bilim dersleri", "which free electives can I take"). Everything returned here is computed in code
from official data; no model is involved and no course is invented:

  * category membership comes from the official requirement file
    (data/degree_requirements/<PROGRAM>/<TERM>.jsonl) -- its pool rows for the SU-credit
    categories, and, for Basic Science / Engineering, the per-course ``basic_science_ects`` /
    ``engineering_ects`` in data/course_catalog/current.jsonl restricted to courses that appear in
    one of the program's own pools;
  * how much of the category is left comes from ``degree_audit.audit`` (the same arithmetic the
    degree audit shows), so the two answers can never disagree;
  * eligibility reuses the course planner's fail-closed prerequisite model and its stage level cap.
    A course whose prerequisite data is unavailable is never presented as eligible; it is kept in a
    separate, clearly labelled ``unverified`` list so the student can check it on SUIS;
  * "offered this term" comes from the latest official schedule snapshot.

The caller abstains when ``status == "unavailable"`` (no requirement file for program/term).
"""

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from modules import course_planner as cp
from modules import degree_audit
from modules.config import DEGREE_DATA_DIR

CATEGORIES: tuple[str, ...] = (
    "basic_science",
    "engineering",
    "area_electives",
    "core_electives",
    "free_electives",
    "required_courses",
    "university_courses",
    "faculty_courses",
)
ELECTIVE_CATEGORIES = frozenset({"area_electives", "core_electives", "free_electives"})
_ECTS_CATEGORIES = {"basic_science": "basic_science_ects", "engineering": "engineering_ects"}
_UNIVERSITY_POOLS = ("university_courses_mandatory", "university_courses_hum_pool")
# Most courses listed as prerequisite-unverified alternatives (kept short: they are a pointer to
# SUIS, not a recommendation).
_MAX_UNVERIFIED = 6

# (Turkish, English) labels, written to read naturally inside a sentence.
CATEGORY_LABELS: dict[str, tuple[str, str]] = {
    "basic_science": ("temel bilim", "Basic Science"),
    "engineering": ("mühendislik", "Engineering"),
    "area_electives": ("alan seçmeli", "area electives"),
    "core_electives": ("çekirdek seçmeli", "core electives"),
    "free_electives": ("serbest seçmeli", "free electives"),
    "required_courses": ("bölüm zorunlu ders", "required courses"),
    "university_courses": ("üniversite dersi", "University courses"),
    "faculty_courses": ("fakülte dersi", "Faculty courses"),
}
_TABLE_TITLES: dict[str, tuple[str, str]] = {
    "basic_science": ("Alabileceğin temel bilim dersleri", "Basic Science courses you can take"),
    "engineering": ("Alabileceğin mühendislik dersleri", "Engineering courses you can take"),
    "area_electives": ("Alabileceğin alan seçmelileri", "Area electives you can take"),
    "core_electives": ("Alabileceğin çekirdek seçmeliler", "Core electives you can take"),
    "free_electives": ("Alabileceğin serbest seçmeliler", "Free electives you can take"),
    "required_courses": ("Alabileceğin bölüm zorunlu dersleri", "Required courses you can take"),
    "university_courses": ("Alabileceğin üniversite dersleri", "University courses you can take"),
    "faculty_courses": ("Alabileceğin fakülte dersleri", "Faculty courses you can take"),
}


# ---------------------------------------------------------------------------------------------
# Question understanding (bilingual, diacritic- and suffix-tolerant)
# ---------------------------------------------------------------------------------------------

_FOLD = str.maketrans({
    "ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u",
})


def _fold(text: str) -> str:
    """Lower-case and strip Turkish diacritics so "Seçmelilerini" and "secmelilerini" match."""
    raw = (text or "").replace("İ", "i").replace("I", "i").lower()
    return raw.translate(_FOLD).replace("’", "'")


# Checked in order: the more specific phrases first ("üniversite zorunlu dersleri" is a University
# question, not a program-required one).
_CATEGORY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("university_courses", re.compile(
        r"\buniversite\s+(?:zorunlu\s+)?ders|\buniversity\s+(?:required\s+|mandatory\s+)?(?:course|class)")),
    ("faculty_courses", re.compile(r"\bfakulte\s+ders|\bfaculty\s+(?:course|class)")),
    ("core_electives", re.compile(
        r"\bcekirdek\s+(?:se\w*m\w*l|ders)|\bcore\s*-?\s*elec?t|\bcore\s+(?:course|class)")),
    ("area_electives", re.compile(r"\balan\s+se\w*m\w*l|\barea\s*-?\s*elec?t")),
    ("free_electives", re.compile(r"\bserbest\s+(?:se\w*m\w*l|ders)|\bfree\s*-?\s*elec?t")),
    ("basic_science", re.compile(r"\btemel\s*bilim|\btemel\s+fen\b|\bbasic\s*-?\s*scien")),
    ("engineering", re.compile(
        r"\bmuhendislik\s*(?:ders|ects|akts|kredi)|\bengineering\s*(?:course|class|ects|credit)"
        r"|\b(?:ects|akts)\w*\s+(?:of\s+)?engineering")),
    ("required_courses", re.compile(
        r"\b(?:bolum\s+)?zorunlu\s+(?:bolum\s+)?ders|\b(?:required|mandatory)\s+(?:course|class)")),
)

_LISTING_STRONG_RE = re.compile(
    r"\balab\w*l|\balin\w*bil|\bsecebil|\balmali|\bhangi\w*|\boner\w*|\btavsiye|\blistele"
    r"|\bwhich\b|\bcan\s+i\s+take|\bcould\s+i\s+take|\bshould\s+i\s+take|\brecommend|\bsuggest"
)
_LISTING_WEAK_RE = re.compile(
    r"\bneler\w*|\bnedir\b|\bsirala|\bgoster|\bsecenek|\bveren\b|\bsayilan\b|\bwhat\s+are\b"
    r"|\boptions?\b|\blist\b|\bshow\b|\bavailable\b|\beligible\b|\bthat\s+count|\bgiv(?:e|ing)\b"
)
_QUANTITY_RE = re.compile(
    r"\bkac\b|\bne\s+kadar\b|\bhow\s+(?:many|much)\b|\byeterli\b|\benough\b|\bkaldi\s+mi\b"
    r"|\btamamla\w*\s+mi"
)
_BARE_TAIL_RE = re.compile(r"(?:ders\w*|course\w*|class\w*|elective\w*|se\w*m\w*l\w*)$")


def detect_category(question: str) -> str | None:
    """Requirement category the question is about, or None when it names none."""
    folded = _fold(question)
    for category, pattern in _CATEGORY_PATTERNS:
        if pattern.search(folded):
            return category
    return None


def is_category_listing_question(question: str) -> bool:
    """True only when the student wants a list of courses to take/pick from one category.

    "Kaç temel bilim kredim kaldı" / "how many credits are left" are quantity questions that the
    degree audit answers; they return False unless a strong take/pick cue is present too.
    """
    if detect_category(question) is None:
        return False
    folded = _fold(question)
    strong = bool(_LISTING_STRONG_RE.search(folded))
    if _QUANTITY_RE.search(folded) and not strong:
        return False
    if strong or _LISTING_WEAK_RE.search(folded):
        return True
    # A bare noun phrase such as "temel bilim dersleri" / "free electives" is a listing request.
    words = re.findall(r"[a-z0-9']+", folded.replace("?", " "))
    return 0 < len(words) <= 5 and bool(_BARE_TAIL_RE.search(words[-1]))


# ---------------------------------------------------------------------------------------------
# Result model
# ---------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class CategoryCourse:
    code: str                      # display form, e.g. "MATH 101"
    title: str                     # official title (catalog, else the requirement file)
    su_credits: float | None
    ects: float | None
    category_ects: float | None    # Basic Science / Engineering ECTS this course contributes
    offered: bool                  # present in the latest official schedule snapshot
    interest_match: bool
    level: int
    pool: str = ""                 # "required" | "university" when the course is also mandatory
    alternatives: tuple[str, ...] = ()  # official choice alternatives; only one of them counts


@dataclass
class CategoryCourses:
    status: str                    # "ok" | "unavailable" | "unknown_category"
    program: str
    curriculum_term: str
    category: str
    courses: list[CategoryCourse] = field(default_factory=list)
    unverified: list[CategoryCourse] = field(default_factory=list)
    blocked: list[tuple[str, list[str]]] = field(default_factory=list)  # (code, missing prereqs)
    above_level: list[str] = field(default_factory=list)
    completed_in_category: list[str] = field(default_factory=list)
    eligible_total: int = 0        # eligible before ``limit`` was applied
    remaining: dict | None = None  # {"unit", "required", "completed", "remaining", ...}
    missing_required: list[str] = field(default_factory=list)
    missing_required_count: int = 0  # choice alternatives (MATH 201 / MATH 212) counted once
    overflow_target: str | None = None
    narrowed_to_interest: bool = False
    interest_unmatched: bool = False
    level_cap: int = 0             # highest course level listed for the student's stage
    offered_term: str | None = None
    offered_term_label: str | None = None
    message: str = ""


# ---------------------------------------------------------------------------------------------
# Official data helpers
# ---------------------------------------------------------------------------------------------

@lru_cache(maxsize=32)
def _requirement_extras(path_str: str) -> dict:
    """Pool minimum-course counts, faculty sub-minimums and overflow rules (not kept by
    ``degree_audit.load_requirements``)."""
    pool_min_courses: dict[str, int] = {}
    faculty_rule: dict = {}
    overflow: dict[str, str] = {}
    path = Path(path_str)
    if not path.exists():
        return {"pool_min_courses": {}, "faculty_rule": {}, "overflow": {}}
    for line in path.open(encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        dtype = row.get("document_type")
        if dtype == "degree_requirement_category_pool" and row.get("min_courses") is not None:
            pool_min_courses[row.get("requirement_category", "")] = int(row["min_courses"])
        elif dtype == "degree_requirement_rule":
            if row.get("rule_id") == "faculty_courses_rule":
                faculty_rule = row
            if row.get("source_category") and row.get("target_category"):
                overflow[row["source_category"]] = row["target_category"]
    return {"pool_min_courses": pool_min_courses, "faculty_rule": faculty_rule, "overflow": overflow}


@lru_cache(maxsize=2)
def _latest_schedule_term(data_dir: str) -> tuple[str | None, str | None]:
    latest = Path(data_dir) / "schedule" / "latest.json"
    try:
        meta = json.loads(latest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    return meta.get("term"), meta.get("term_label")


def category_sources(program: str, term: str) -> list[str]:
    return [
        "Deterministic category course finder",
        f"degree_requirements/{str(program).strip().upper()}/{str(term).strip()}.jsonl",
        "course_catalog/current.jsonl",
    ]


def _candidate_pool(category: str, model: dict, extras: dict, completed: set[str]) -> tuple[list[str], dict[str, str]]:
    """Official candidate codes (display form) for a category, plus a mandatory-pool tag map."""
    pools: dict[str, list[str]] = model["pools"]
    required = set(pools.get("required_courses", []))
    university = set().union(*(set(pools.get(p, [])) for p in _UNIVERSITY_POOLS))
    tags = {code: "required" for code in required}
    tags.update({code: "university" for code in university})

    if category in _ECTS_CATEGORIES:
        catalog = degree_audit._course_credit_catalog(str(DEGREE_DATA_DIR))
        field_name = _ECTS_CATEGORIES[category]
        every = set().union(*(set(codes) for codes in pools.values())) if pools else set()
        codes = [c for c in every if (catalog.get(c, {}).get(field_name) or 0) > 0]
    elif category == "university_courses":
        codes = list(pools.get("university_courses_mandatory", []))
        hum = pools.get("university_courses_hum_pool", [])
        hum_min = extras["pool_min_courses"].get("university_courses_hum_pool", 1)
        if sum(1 for c in hum if cp.normalize_code(c) in completed) < hum_min:
            codes += hum
    elif category == "faculty_courses":
        codes = [c for p, cs in pools.items() if p.startswith("faculty_courses") for c in cs]
    elif category == "core_electives":
        codes = [c for p, cs in pools.items() if p.startswith("core_electives") for c in cs]
    else:
        codes = list(pools.get(category, []))
        if category in ELECTIVE_CATEGORIES:
            # Mandatory courses are taken anyway and count in their own category first.
            codes = [c for c in codes if c not in required and c not in university]
    return list(dict.fromkeys(codes)), tags


def _remaining(category: str, audit_result: dict, model: dict, extras: dict, completed: set[str]) -> dict | None:
    if category in _ECTS_CATEGORIES:
        for row in audit_result.get("ects_requirements", []):
            if row.get("category") == category:
                return {"unit": "ects", "required": row["required_ects"],
                        "completed": row["completed_ects"], "remaining": row["remaining_ects"]}
        return None
    if category == "faculty_courses":
        minimum = (model["category_min"].get("faculty_courses") or {}).get("min_courses")
        if minimum is None:
            return None
        pools = model["pools"]
        faculty_codes = {c for p, cs in pools.items() if p.startswith("faculty_courses") for c in cs}
        done = sorted(c for c in faculty_codes if cp.normalize_code(c) in completed)
        rule = extras["faculty_rule"]
        return {
            "unit": "courses", "required": int(minimum), "completed": len(done),
            "remaining": max(int(minimum) - len(done), 0),
            "min_math_courses": rule.get("min_math_courses"),
            "min_fens_courses": rule.get("min_fens_courses"),
        }
    wanted = (lambda name: name.startswith("core_electives")) if category == "core_electives" \
        else (lambda name: name == category)
    rows = [r for r in audit_result.get("categories", []) if wanted(r.get("category", ""))]
    rows = [r for r in rows if r.get("required_su_credits") is not None]
    if not rows:
        return None
    return {
        "unit": "su",
        "required": sum(r["required_su_credits"] for r in rows),
        "completed": sum(r.get("completed_su_credits") or 0 for r in rows),
        "remaining": sum(r.get("remaining_su_credits") or 0 for r in rows),
    }


def _course(code: str, model: dict, category: str, offered: frozenset[str],
            interest: set[str], tags: dict[str, str], groups: list[set[str]]) -> CategoryCourse:
    norm = cp.normalize_code(code)
    alternatives = tuple(sorted(
        cp.display_code(other) for g in groups if norm in g for other in g if other != norm
    ))
    rec = cp.resolve(norm) or {}
    catalog = degree_audit._course_credit_catalog(str(DEGREE_DATA_DIR))
    su = rec.get("su_credits")
    if su is None:
        su = model["su_of"].get(code)
    category_ects = None
    if category in _ECTS_CATEGORIES:
        category_ects = catalog.get(code, {}).get(_ECTS_CATEGORIES[category])
    return CategoryCourse(
        code=rec.get("display_code") or cp.display_code(norm),
        title=rec.get("official_name") or model["title_of"].get(code, ""),
        su_credits=su,
        ects=rec.get("ects"),
        category_ects=category_ects,
        offered=norm in offered,
        interest_match=norm in interest,
        level=cp.course_level(norm),
        pool=tags.get(code, ""),
        alternatives=alternatives,
    )


def _rank(course: CategoryCourse) -> tuple:
    return (not course.offered, not course.interest_match, course.level, course.code)


# ---------------------------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------------------------

def find_category_courses(
    program: str,
    curriculum_term: str,
    category: str,
    completed_codes: list[str],
    *,
    interest_codes: list[str] | None = None,
    limit: int = 12,
    academic_year: int | None = None,
) -> CategoryCourses:
    """Courses the student can still take in ``category``, ranked offered-first.

    ``academic_year`` (optional, authoritative when known) feeds the planner's stage level cap;
    without it the stage is inferred conservatively from the completed courses.
    """
    program = str(program or "").strip().upper()
    curriculum_term = str(curriculum_term or "").strip()
    result = CategoryCourses(status="ok", program=program, curriculum_term=curriculum_term,
                             category=category)
    if category not in CATEGORIES:
        result.status = "unknown_category"
        result.message = f"Unknown requirement category: {category!r}."
        return result
    model = degree_audit.load_requirements(program, curriculum_term) if program and curriculum_term else None
    if model is None:
        result.status = "unavailable"
        result.message = (
            f"Official degree requirement data for {program or '?'} curriculum "
            f"{curriculum_term or '?'} is not available."
        )
        return result

    extras = _requirement_extras(str(degree_audit.requirement_path(program, curriculum_term)))
    completed_display = list(dict.fromkeys(cp.display_code(c) for c in completed_codes if c))
    completed = {cp.normalize_code(c) for c in completed_display}
    interest = {cp.normalize_code(c) for c in (interest_codes or []) if c}
    data_dir = str(DEGREE_DATA_DIR)
    offered = cp._offered_course_codes(data_dir)
    result.offered_term, result.offered_term_label = _latest_schedule_term(data_dir)

    audit_result = degree_audit.audit(program, curriculum_term, completed_display)
    result.remaining = _remaining(category, audit_result, model, extras, completed)
    result.overflow_target = extras["overflow"].get(category)
    if category == "required_courses":
        missing = [cp.normalize_code(c) for c in audit_result.get("missing_required_courses", [])]
        result.missing_required = [cp.display_code(c) for c in missing]
        count = len(missing)
        for choice in model["choices"]:
            alternatives = {cp.normalize_code(c) for c in choice["courses"]}
            open_alternatives = len(alternatives & set(missing))
            count -= max(0, open_alternatives - int(choice.get("max_count", 1)))
        result.missing_required_count = count

    freshman_done = sum(1 for c in cp.UNIVERSITY_FRESHMAN if c in completed)
    stage = cp._detect_stage(completed, freshman_done, academic_year)
    level_cap = cp._STAGE_LEVEL_CAP.get(stage, 300)
    result.level_cap = level_cap
    groups = cp._choice_groups(model)

    codes, tags = _candidate_pool(category, model, extras, completed)
    eligible: list[CategoryCourse] = []
    unverified: list[CategoryCourse] = []
    for code in sorted(codes, key=lambda c: (cp.course_level(c), c)):
        norm = cp.normalize_code(code)
        if norm in completed:
            result.completed_in_category.append(cp.display_code(norm))
            continue
        if any(norm in g and g & completed for g in groups):
            continue  # an alternative of this choice (MATH 201 / MATH 212) is already done
        if cp.course_level(norm) > level_cap:
            result.above_level.append(cp.display_code(norm))
            continue
        course = _course(code, model, category, offered, interest, tags, groups)
        if not cp._prerequisite_data_known(norm):
            unverified.append(course)
            continue
        if not cp._prereqs_met(norm, completed):
            result.blocked.append((course.code, cp._missing_prereqs(norm, completed)))
            continue
        eligible.append(course)

    if interest:
        matches = [c for c in eligible if c.interest_match]
        if matches:
            eligible = matches
            unverified = [c for c in unverified if c.interest_match]
            result.narrowed_to_interest = True
        else:
            result.interest_unmatched = True

    eligible.sort(key=_rank)
    result.eligible_total = len(eligible)
    result.courses = eligible[: max(0, int(limit))]
    # Unverified courses are only a pointer to SUIS: offered ones (when schedule data exists),
    # and only as many as fit next to the verified list.
    if offered:
        unverified = [c for c in unverified if c.offered]
    unverified.sort(key=_rank)
    room = min(_MAX_UNVERIFIED, max(0, int(limit) - len(result.courses)))
    result.unverified = unverified[:room]
    return result


# ---------------------------------------------------------------------------------------------
# Rendering (deterministic, bilingual)
# ---------------------------------------------------------------------------------------------

def _num(value) -> str:
    if value is None:
        return "?"
    value = float(value)
    return str(int(value)) if value.is_integer() else f"{value:.1f}"


def _unit(unit: str, tr: bool) -> str:
    if unit == "ects":
        return "ECTS"
    if unit == "courses":
        return "ders" if tr else "courses"
    return "SU kredi" if tr else "SU credits"


def _remaining_line(result: CategoryCourses, tr: bool) -> str:
    label_tr, label_en = CATEGORY_LABELS[result.category]
    rem = result.remaining
    if result.category == "required_courses" and result.missing_required:
        count = result.missing_required_count
        return (f"Bölüm zorunlu derslerinden {count} ders daha alman gerekiyor." if tr
                else f"You still need {count} required course{'s' if count != 1 else ''}.")
    if rem is None:
        return (f"Programın için {label_tr} kategorisinde resmi bir alt sınır tanımlı değil." if tr
                else f"Your program defines no official minimum for {label_en}.")
    unit = _unit(rem["unit"], tr)
    if rem["remaining"] <= 0:
        if tr:
            line = f"{label_tr.capitalize()} gereksinimini tamamlamışsın."
            if result.overflow_target:
                line += (f" Bu havuzdan fazladan alacağın dersler "
                         f"{CATEGORY_LABELS.get(result.overflow_target, (result.overflow_target, ''))[0]} "
                         f"olarak sayılır.")
        else:
            line = f"You have completed the {label_en} requirement."
            if result.overflow_target:
                line += (f" Extra courses from this pool count as "
                         f"{CATEGORY_LABELS.get(result.overflow_target, ('', result.overflow_target))[1]} "
                         f"credits.")
        return line
    if rem["unit"] == "courses":
        extra_tr = extra_en = ""
        if rem.get("min_math_courses") or rem.get("min_fens_courses"):
            extra_tr = (f" (en az {rem.get('min_math_courses') or 0} MATH ve "
                        f"{rem.get('min_fens_courses') or 0} FENS dersi olmalı)")
            extra_en = (f" (at least {rem.get('min_math_courses') or 0} MATH and "
                        f"{rem.get('min_fens_courses') or 0} FENS courses)")
        return (f"Fakülte dersleri için en az {rem['required']} ders gerekiyor{extra_tr}; "
                f"şu ana kadar {rem['completed']} tane tamamladın." if tr else
                f"Faculty courses need at least {rem['required']} courses{extra_en}; "
                f"you have completed {rem['completed']}.")
    return (f"{label_tr.capitalize()} için {_num(rem['remaining'])} {unit} daha gerekiyor "
            f"(gereken {_num(rem['required'])}, tamamladığın {_num(rem['completed'])} {unit})." if tr else
            f"You need {_num(rem['remaining'])} more {unit} of {label_en} "
            f"(required {_num(rem['required'])}, completed {_num(rem['completed'])}).")


def _bullet(course: CategoryCourse, category: str, tr: bool) -> str:
    head = f"**{course.code}**" + (f" — {course.title}" if course.title else "")
    facts: list[str] = []
    if category in _ECTS_CATEGORIES and course.category_ects:
        label = CATEGORY_LABELS[category][0 if tr else 1]
        facts.append(f"{_num(course.category_ects)} {label} ECTS")
    credit_bits = []
    if course.su_credits is not None:
        credit_bits.append(f"{_num(course.su_credits)} SU")
    if course.ects is not None:
        credit_bits.append(f"{_num(course.ects)} ECTS")
    if credit_bits:
        facts.append(" / ".join(credit_bits))
    if course.pool == "required":
        facts.append("bölüm zorunlu dersi" if tr else "required course")
    elif course.pool == "university":
        facts.append("üniversite dersi" if tr else "University course")
    if course.alternatives:
        others = ", ".join(course.alternatives)
        facts.append(f"{others} ile alternatif, yalnızca biri sayılır" if tr
                     else f"alternative to {others}, only one counts")
    if course.offered:
        facts.append("bu dönem açılıyor" if tr else "offered this term")
    return f"- {head}" + (f" · {' · '.join(facts)}" if facts else "")


def _empty_reason(result: CategoryCourses, tr: bool) -> str:
    if result.blocked:
        examples = []
        for code, missing in result.blocked[:4]:
            need = ", ".join(m for m in missing if m) or ("önkoşul" if tr else "a prerequisite")
            examples.append(f"{code} ({'önce' if tr else 'needs'} {need})")
        return ("Kalan derslerin önkoşulları henüz tamamlanmamış: " if tr
                else "The remaining courses still have unmet prerequisites: ") + "; ".join(examples) + "."
    if result.above_level:
        return ("Kalan dersler üst sınıf dersleri; önce alt seviyedeki dersleri tamamlaman gerekiyor." if tr
                else "The remaining courses are upper-year courses; complete the lower-level ones first.")
    if result.unverified:
        return ("Kalan seçeneklerin önkoşul bilgisini sistemimde doğrulayamadım." if tr
                else "I could not verify the prerequisites of the remaining options in my data.")
    return ("Bu kategorideki dersleri tamamlamışsın; listelenecek yeni bir ders kalmadı." if tr
            else "You have completed the courses in this category; there is nothing new to list.")


def render_category_courses(
    result: CategoryCourses, *, language: str, interest_label: str | None = None,
) -> tuple[str, str, dict | None]:
    """(markdown body, one-sentence summary, structured_content). Never calls a model."""
    tr = language == "tr"
    label_tr, label_en = CATEGORY_LABELS.get(result.category, (result.category, result.category))
    if result.status != "ok":
        msg = (
            f"{result.program} {result.curriculum_term} müfredatının resmi gereksinim verisine "
            "ulaşamadığım için bu listeyi güvenilir şekilde hazırlayamıyorum."
            if tr else
            f"I can't build this list reliably: the official requirement data for {result.program} "
            f"curriculum {result.curriculum_term} is not available."
        )
        return msg, msg, None

    lines: list[str] = [_remaining_line(result, tr)]
    is_elective = result.category in ELECTIVE_CATEGORIES
    if interest_label and result.narrowed_to_interest:
        lines.append(f"Listeyi {interest_label} ilgine göre daralttım." if tr
                     else f"I narrowed the list to your interest in {interest_label}.")
    elif interest_label and result.interest_unmatched:
        lines.append(
            f"{interest_label} ile eşleşen, şu an alabileceğin bir ders bulamadım; "
            "kategorideki diğer seçenekleri listeledim." if tr else
            f"I found no course matching {interest_label} that you can take now; "
            "here are the other options in this category."
        )
    lines.append("")

    if result.courses:
        lines.append("Önkoşullarını karşıladığın ve alabileceğin dersler:" if tr
                     else "Courses you can take now (prerequisites met):")
        lines.extend(_bullet(c, result.category, tr) for c in result.courses)
        hidden = result.eligible_total - len(result.courses)
        if hidden > 0:
            lines.append(f"- … ve {hidden} uygun ders daha." if tr else f"- … and {hidden} more eligible courses.")
        if result.above_level:
            higher = result.level_cap + 100
            lines.append("")
            lines.append(
                f"Not: {higher} ve üzeri seviyedeki dersleri, şu anki dönemine göre henüz listelemedim." if tr
                else f"Note: I left out {higher}-level and higher courses for now, given your current stage."
            )
    else:
        lines.append(
            f"Şu an {label_tr} kategorisinde önkoşullarını karşıladığın bir ders bulamadım. "
            if tr else
            f"I found no course in {label_en} whose prerequisites you meet right now. "
        )
        lines[-1] += _empty_reason(result, tr)

    if result.unverified:
        lines.append("")
        lines.append(
            "Önkoşul bilgisini doğrulayamadığım, bu dönem açılan diğer seçenekler "
            "(kayıt olmadan önce önkoşullarını SUIS'ten kontrol etmen iyi olur):" if tr else
            "Other options offered this term whose prerequisites I could not verify "
            "(check them on SUIS before registering):"
        )
        lines.extend(
            f"- {c.code}" + (f" — {c.title}" if c.title else "") for c in result.unverified
        )

    if is_elective and not interest_label:
        lines.append("")
        lines.append(
            "Hangi alanla ilgilendiğini söylersen (ör. yapay zekâ, NLP, web, veri bilimi, güvenlik) "
            "listeyi buna göre daraltabilirim." if tr else
            "Tell me which area interests you (e.g. AI, NLP, web, data science, security) and I can "
            "narrow the list down."
        )

    body = "\n".join(lines).strip()
    summary = _summary(result, tr)
    return body, summary, _structured(result, tr)


def _summary(result: CategoryCourses, tr: bool) -> str:
    label_tr, label_en = CATEGORY_LABELS[result.category]
    rem = result.remaining
    left = ""
    if result.category == "required_courses" and result.missing_required_count:
        count = result.missing_required_count
        left = (f"Bölüm zorunlu derslerinden {count} ders kaldı; " if tr
                else f"{count} required course{'s' if count != 1 else ''} remain; ")
    elif rem is not None and rem["remaining"] > 0:
        unit = _unit(rem["unit"], tr)
        left = (f"{label_tr.capitalize()} için {_num(rem['remaining'])} {unit} kaldı; " if tr
                else f"{_num(rem['remaining'])} {unit} of {label_en} remain; ")
    if result.courses:
        first = ", ".join(c.code for c in result.courses[:3])
        return (f"{left}önkoşullarını karşıladığın {result.eligible_total} ders var (ör. {first})." if tr
                else f"{left}{result.eligible_total} courses are open to you (e.g. {first}).")
    return (f"{left}şu an {label_tr} kategorisinde önkoşullarını karşıladığın bir ders bulamadım." if tr
            else f"{left}no course in {label_en} is open to you right now.")


def _structured(result: CategoryCourses, tr: bool) -> dict | None:
    if not result.courses:
        return None
    ects_category = result.category in _ECTS_CATEGORIES
    columns = [
        {"key": "code", "label": "Ders" if tr else "Course"},
        {"key": "title", "label": "Ders adı" if tr else "Title"},
        {"key": "su", "label": "SU"},
        {"key": "ects", "label": "ECTS"},
    ]
    if ects_category:
        label = CATEGORY_LABELS[result.category][0 if tr else 1]
        columns.append({"key": "category_ects",
                        "label": f"{label.capitalize()} ECTS" if tr else f"{label} ECTS"})
    columns.append({"key": "offered", "label": "Bu dönem" if tr else "This term"})
    rows = []
    for course in result.courses:
        row = {
            "code": course.code,
            "title": course.title,
            "su": course.su_credits,
            "ects": course.ects,
            "offered": ("Açılıyor" if tr else "Offered") if course.offered else "—",
        }
        if ects_category:
            row["category_ects"] = course.category_ects
        rows.append(row)
    title_tr, title_en = _TABLE_TITLES[result.category]
    return {
        "kind": "category_courses",
        "category": result.category,
        "remaining": result.remaining,
        "offered_term": result.offered_term,
        "tables": [{
            "id": f"category-courses-{result.category.replace('_', '-')}",
            "title": title_tr if tr else title_en,
            "columns": columns,
            "rows": rows,
            "exportable": False,
        }],
    }
