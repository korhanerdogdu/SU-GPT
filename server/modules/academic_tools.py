"""Typed, allowlisted academic tools for free-form "what if" questions.

Questions such as "Bu dersi alırsam kredim ne olur?", "CS 300 Basic Science'ı doldurur mu?" or
"MATH 306 mı ENS 208 mi mezuniyetime daha çok katkı sağlar?" need arithmetic over the student's
own record, which the model must never do. This module turns such a question into one call to a
small fixed set of tools and computes the answer with the existing degree audit
(modules.degree_audit), the single source of truth for allocation and credit rules.

Design:
* Tools are a closed allowlist (``TOOLS``); arguments are typed and validated (course codes must
  appear in the question and exist in the official catalogue). No code is generated or executed.
* Intent and arguments come from a deterministic parser first. When the parser recognises a
  what-if shape but not which tool fits, the language model may pick one through a constrained
  JSON choice (``choose_tool_with_model``); its output is accepted only if it names an allowlisted
  tool and only course codes the student wrote.
* What-if runs are pure: the audit runs on a copy of the completed-course list with the
  hypothetical courses appended. Nothing is saved; the transcript is never modified.
* The rendered answer states before/after values, what each course counts toward, the remaining
  gap and the assumptions. The same numbers are returned as a server-computed evidence document so
  the grounding validator can check the final text against the tool output.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable

from modules import course_planner, degree_audit

TOOLS = ("whatif_add_courses", "category_fit", "compare_courses")

_CODE_RE = re.compile(r"\b([A-Za-zÇĞİÖŞÜçğıöşü]{2,5})\s?-?\s?(\d{3}[A-Za-z]?)\b")

# Categories a student may name ("Basic Science dolar mı?").
_CATEGORY_WORDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("basic_science", re.compile(r"basic\s*science|temel\s*bilim")),
    ("engineering", re.compile(r"\bengineering\b|m[uü]hendislik")),
    ("area_electives", re.compile(r"area\s*elective|alan\s*se[cç]meli")),
    ("core_electives", re.compile(r"core\s*elective|[cç]ekirdek\s*se[cç]meli")),
    ("free_electives", re.compile(r"free\s*elective|serbest\s*se[cç]meli")),
    ("faculty_courses", re.compile(r"faculty\s*course|fak[uü]lte\s*ders")),
    ("required_courses", re.compile(r"required\s*course|zorunlu\s*ders")),
    ("university_courses", re.compile(r"university\s*course|[uü]niversite\s*ders")),
)

_WHATIF_RE = re.compile(
    r"al[ıi]rsam|alsam|al[ıi]nca|aldığımda|ald[ıi]ğ[ıi]mda|eklersem|eklesem|"
    r"if i take|if i add|were i to take|after taking|what happens .* take|"
    r"kredim ne olur|kredim nasıl|ne kadar kal[ıi]r|nas[ıi]l etkiler|etkisi ne|"
    r"how (?:would|does|will) .* (?:affect|change)|affect my"
)
_FIT_RE = re.compile(
    r"doldur(?:ur)?\s*mu|dolar m[ıi]|tamamlar m[ıi]|say[ıi]l[ıi]r m[ıi]|say[ıi]l[ıi]yor mu|ge[cç]er mi|"
    r"kar[sş][ıi]lar m[ıi]|hangi kategori|nereye say|"
    r"count(?:s)? (?:toward|towards|for|as)|fill|satisf(?:y|ies)|which category"
)
_COMPARE_RE = re.compile(
    r"hangisi|hangi(?:si)? daha|m[ıi]\s+yoksa|yoksa .* m[ıi]|\bm[ıi]\b.*\bm[ıi]\b|ile .* aras[ıi]nda|"
    r"which (?:one|is better|helps more|contributes more)|\bor\b.*\?|versus|\bvs\.?\b|compare"
)


# A comparison of what the courses teach ("konuları", "syllabus", "fark ne") is a content question
# for retrieval, not a graduation-contribution comparison.
_CONTENT_COMPARE_RE = re.compile(
    r"konu|i[cç]erik|syllabus|m[uü]fredat[ıi]n[ıi]? i[cç]|ne [oö][gğ]ret|fark(?:ı|i)? ne|farklar[ıi]|"
    r"topic|content|syllabi|overlap|cover|what (?:is|are) the difference|difference between|teach"
)
_GRADUATION_CUE_RE = re.compile(
    r"mezuniyet|kredi|ects|gereklilik|ihtiya[cç]|i[sş]ime|katk|say[ıi]l|a[cç][ıi]k|"
    r"graduat|credit|requirement|count|contribut|gap|helps? (?:me )?more"
)


# Short words that precede a number in prose ("of 125", "ve 3", "toplam 26") and are not subjects.
_NOT_SUBJECTS = frozenset({
    "VE", "VEYA", "MI", "MU", "ILE", "AND", "THE", "FOR", "OF", "TO", "IN", "ON", "AT", "IS",
    "BY", "OR", "AS", "FROM", "WITH", "ALL", "SU", "ECTS", "TOTAL", "ONLY", "DAHA", "TOPLAM",
    "KALAN", "SON", "ILK", "HER", "BU", "ŞU", "SADECE", "YANI", "ARE", "WAS", "HAS", "NOW",
})


@dataclass(frozen=True)
class ToolCall:
    name: str
    course_codes: tuple[str, ...]
    category: str | None = None
    chosen_by: str = "parser"  # "parser" | "model"


@dataclass
class ToolResult:
    call: ToolCall
    status: str  # "ok" | "unknown_course" | "unavailable" | "already_completed"
    before: dict[str, Any] = field(default_factory=dict)
    after: dict[str, Any] = field(default_factory=dict)
    per_course: list[dict[str, Any]] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    unknown_codes: list[str] = field(default_factory=list)


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").replace("İ", "i").replace("I", "ı").lower()


def course_codes_in(question: str) -> tuple[str, ...]:
    seen: list[str] = []
    for subject, number in _CODE_RE.findall(question or ""):
        subject_up = subject.upper().replace("İ", "I")
        if subject_up in _NOT_SUBJECTS:
            continue
        code = f"{subject_up} {number.upper()}"
        if code not in seen:
            seen.append(code)
    return tuple(seen)


def detect_category(question: str) -> str | None:
    folded = _fold(question)
    for category, pattern in _CATEGORY_WORDS:
        if pattern.search(folded):
            return category
    return None


def parse_tool_call(question: str) -> ToolCall | None:
    """Deterministic intent + argument extraction; None when the question is not a what-if."""

    codes = course_codes_in(question)
    if not codes:
        return None
    folded = _fold(question)
    category = detect_category(question)
    if len(codes) >= 2 and _COMPARE_RE.search(folded):
        if _CONTENT_COMPARE_RE.search(folded) and not _GRADUATION_CUE_RE.search(folded):
            return None
        return ToolCall("compare_courses", codes[:3], category)
    if category and _FIT_RE.search(folded):
        return ToolCall("category_fit", codes[:4], category)
    if _FIT_RE.search(folded) and re.search(r"hangi kategori|which category|nereye say", folded):
        return ToolCall("category_fit", codes[:4], None)
    if _WHATIF_RE.search(folded):
        return ToolCall("whatif_add_courses", codes[:6], category)
    return None


def looks_like_whatif(question: str) -> bool:
    """A what-if shape the parser could not resolve to one tool (the model may pick)."""

    folded = _fold(question)
    if _CONTENT_COMPARE_RE.search(folded) and not _GRADUATION_CUE_RE.search(folded):
        return False
    codes = course_codes_in(question)
    # "Is CS 306 mandatory or elective?" names one course: a requirement lookup, not a comparison.
    return bool(codes) and bool(
        _WHATIF_RE.search(folded) or _FIT_RE.search(folded)
        or (len(codes) >= 2 and _COMPARE_RE.search(folded))
    )


_TOOL_CHOICE_PROMPT = (
    "You route a student's question to exactly one academic tool. Reply with JSON only: "
    '{"tool": one of ["whatif_add_courses", "category_fit", "compare_courses", "none"], '
    '"courses": [course codes copied from the question], "category": one of '
    '["basic_science", "engineering", "area_electives", "core_electives", "free_electives", '
    '"faculty_courses", "required_courses", "university_courses", null]}.\n'
    "whatif_add_courses: how taking course(s) changes credits or remaining requirements.\n"
    "category_fit: whether/where a course counts (e.g. does it fill Basic Science).\n"
    "compare_courses: which of two or more courses helps graduation more.\n"
    "none: anything else.\n\nQuestion: "
)


def choose_tool_with_model(question: str, invoke: Callable[[str], str]) -> ToolCall | None:
    """Let the language model pick a tool; accept only allowlisted, question-grounded output."""

    allowed_codes = set(course_codes_in(question))
    try:
        raw = invoke(_TOOL_CHOICE_PROMPT + question)
        match = re.search(r"\{.*\}", raw or "", re.S)
        data = json.loads(match.group(0)) if match else {}
    except Exception:
        return None
    tool = data.get("tool")
    if tool not in TOOLS:
        return None
    codes = tuple(
        code for code in (course_codes_in(" ".join(map(str, data.get("courses") or []))))
        if code in allowed_codes
    )
    if not codes:
        return None
    category = data.get("category")
    if category not in {name for name, _ in _CATEGORY_WORDS}:
        category = None
    if tool == "compare_courses" and len(codes) < 2:
        return None
    return ToolCall(tool, codes, category, chosen_by="model")


# ----------------------------------------------------------------------------- computation

def _snapshot(audit: dict) -> dict[str, Any]:
    categories = {
        row["category"]: {
            "required": row.get("required_su_credits"),
            "completed": row.get("completed_su_credits"),
            "remaining": row.get("remaining_su_credits"),
            "courses": list(row.get("completed_courses") or []),
        }
        for row in audit.get("categories") or []
    }
    ects = {
        row["category"]: {
            "required": row.get("required_ects"),
            "completed": row.get("completed_ects"),
            "remaining": row.get("remaining_ects"),
        }
        for row in audit.get("ects_requirements") or []
    }
    faculty = audit.get("faculty_courses") or {}
    return {
        "total_required": audit.get("total_min_su_credits"),
        "total_completed": audit.get("completed_su_credits"),
        "total_remaining": audit.get("remaining_su_credits"),
        "categories": categories,
        "ects": ects,
        "faculty_completed": faculty.get("completed_count"),
        "faculty_required": faculty.get("required_courses"),
        "not_counted": list(audit.get("not_counted_courses") or []),
        "missing_required": list(audit.get("missing_required_course_codes") or []),
    }


def _where_counted(after: dict, code: str) -> str | None:
    for category, row in after["categories"].items():
        if code in row["courses"]:
            return category
    return None


def run_tool(call: ToolCall, program: str, curriculum_term: str, completed: list[str]) -> ToolResult:
    """Execute an allowlisted tool on a copy of the student's record (never persisted)."""

    if call.name not in TOOLS:
        raise ValueError(f"tool {call.name!r} is not allowlisted")
    completed_norm = [code.upper() for code in completed]
    known: list[str] = []
    unknown: list[str] = []
    for code in call.course_codes:
        (known if course_planner.resolve(code) else unknown).append(code)
    result = ToolResult(call=call, status="ok", unknown_codes=unknown)
    if not known:
        result.status = "unknown_course"
        return result
    base = degree_audit.audit(program, curriculum_term, list(completed_norm))
    if base.get("status") == "unavailable":
        result.status = "unavailable"
        return result
    result.before = _snapshot(base)
    already = [code for code in known if code in completed_norm]
    candidates = [code for code in known if code not in completed_norm]
    if not candidates:
        result.status = "already_completed"
        result.per_course = [{"code": code, "already_completed": True} for code in already]
        return result

    scenarios = [candidates] if call.name != "compare_courses" else [[code] for code in candidates]
    for scenario in scenarios:
        after_audit = degree_audit.audit(program, curriculum_term, completed_norm + scenario)
        after = _snapshot(after_audit)
        for code in scenario:
            row = course_planner.resolve(code) or {}
            prereq = _prerequisite_status(code, completed_norm)
            result.per_course.append(
                {
                    "code": code,
                    "name": row.get("course_name") or row.get("title") or course_planner.official_name(code),
                    "su_credits": row.get("su_credits"),
                    "basic_science_ects": row.get("basic_science_ects"),
                    "engineering_ects": row.get("engineering_ects"),
                    "counted_in": _where_counted(after, code),
                    "not_counted": code in after["not_counted"],
                    "prerequisites": prereq,
                    "after": after if call.name == "compare_courses" else None,
                }
            )
        if call.name != "compare_courses":
            result.after = after
    result.assumptions = [
        "passed",  # the hypothetical course is assumed passed; GPA is not projected
        "catalog_credits",
        "audit_rules",
    ]
    if already:
        result.assumptions.append("already_completed:" + ",".join(already))
    return result


def _prerequisite_status(code: str, completed: list[str]) -> dict[str, Any]:
    try:
        source = course_planner.prerequisite_source(code)
    except Exception:
        source = {}
    try:
        normalized = {course_planner.normalize_code(item) for item in completed}
        missing = course_planner._missing_prereqs(  # noqa: SLF001 - the planner's own rule
            course_planner.normalize_code(code), normalized
        )
        missing = [_display_clause(str(item)) for item in missing]
    except Exception:
        missing = []
    return {"known": bool(source.get("verified") or source.get("known") or source), "missing": missing}


def _display_clause(clause: str) -> str:
    """'MATH 201 or MATH 212' -> 'MATH 201 / MATH 212'; free text (credit thresholds) unchanged."""
    parts = [part.strip() for part in re.split(r"\s+or\s+|\s*/\s*", clause, flags=re.I) if part.strip()]
    if parts and all(re.fullmatch(r"[A-Za-z]{2,5}\s?\d{3}[A-Za-z]?", part) for part in parts):
        return " / ".join(course_planner.display_code(part) for part in parts)
    return clause


def contribution(before: dict, after: dict) -> dict[str, float]:
    """How much an after-state closes gaps: SU credits that count, and ECTS toward minimums."""

    su = sum(
        max(0, (before["categories"][cat]["remaining"] or 0) - (row["remaining"] or 0))
        for cat, row in after["categories"].items()
        if cat in before["categories"]
    )
    ects = {
        cat: max(0, (before["ects"][cat]["remaining"] or 0) - (row["remaining"] or 0))
        for cat, row in after["ects"].items()
        if cat in before["ects"]
    }
    return {"su": su, **{f"{cat}_ects": value for cat, value in ects.items()}}


# ----------------------------------------------------------------------------- rendering

_CAT_TR = {
    "university_courses": "Üniversite dersleri",
    "required_courses": "Bölüm zorunlu dersleri",
    "core_electives": "Çekirdek seçmeliler",
    "area_electives": "Alan seçmelileri",
    "free_electives": "Serbest seçmeliler",
    "faculty_courses": "Fakülte dersleri",
    "basic_science": "Temel bilim (ECTS)",
    "engineering": "Mühendislik (ECTS)",
}
_CAT_EN = {
    "university_courses": "University courses",
    "required_courses": "Required courses",
    "core_electives": "Core electives",
    "area_electives": "Area electives",
    "free_electives": "Free electives",
    "faculty_courses": "Faculty courses",
    "basic_science": "Basic Science (ECTS)",
    "engineering": "Engineering (ECTS)",
}


def _cat(category: str | None, language: str) -> str:
    table = _CAT_TR if language == "tr" else _CAT_EN
    return table.get(category or "", category or "")


def render(result: ToolResult, language: str = "tr") -> tuple[str, str, dict, str]:
    """Return (markdown body, one-line summary, structured_content, evidence text)."""

    tr = language == "tr"
    call = result.call
    lines: list[str] = []
    if result.status == "unknown_course":
        codes = ", ".join(result.unknown_codes)
        text = (
            f"{codes} kodlu dersi resmî ders kataloğunda bulamadım; kodu kontrol eder misin?"
            if tr
            else f"I couldn't find {codes} in the official course catalogue. Could you check the code?"
        )
        return text, "", {"kind": "academic_tool", "tables": []}, text
    if result.status == "unavailable":
        text = (
            "Programın ve giriş dönemin için resmî mezuniyet koşullarını bulamadığım için bu hesabı yapamıyorum."
            if tr
            else "I can't run this calculation: the official requirements for your program and entry term aren't available."
        )
        return text, "", {"kind": "academic_tool", "tables": []}, text
    if result.status == "already_completed" and call.name == "category_fit" and result.before:
        parts = []
        for item in result.per_course:
            where = _where_counted(result.before, item["code"])
            parts.append(
                (f"{item['code']} zaten ders geçmişinde ve şu an **{_cat(where, language)}** içinde sayılıyor."
                 if where else f"{item['code']} ders geçmişinde var ama şu an hiçbir kategoride sayılmıyor.")
                if tr else
                (f"{item['code']} is already in your history and currently counts toward **{_cat(where, language)}**."
                 if where else f"{item['code']} is in your history but doesn't currently count toward any category.")
            )
        text = " ".join(parts)
        return text, "", {"kind": "academic_tool", "tables": []}, text
    if result.status == "already_completed":
        codes = ", ".join(item["code"] for item in result.per_course)
        text = (
            f"{codes} zaten ders geçmişinde görünüyor; tekrar almak mezuniyet kredini artırmaz."
            if tr
            else f"{codes} is already in your course history; taking it again doesn't add graduation credits."
        )
        return text, "", {"kind": "academic_tool", "tables": []}, text

    before = result.before
    if call.name == "compare_courses":
        rows = []
        scored = []
        for item in result.per_course:
            gain = contribution(before, item["after"])
            scored.append((gain["su"], gain.get("basic_science_ects", 0) + gain.get("engineering_ects", 0), item))
            rows.append([
                item["code"],
                str(item.get("su_credits") or "—"),
                _cat(item.get("counted_in"), language) if item.get("counted_in") else ("Sayılmıyor" if tr else "Doesn't count"),
                str(gain["su"]),
                str(gain.get("basic_science_ects", 0)),
                str(gain.get("engineering_ects", 0)),
                _prereq_text(item["prerequisites"], language),
            ])
        scored.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
        best, runner = scored[0], scored[1] if len(scored) > 1 else None
        if runner and best[0] == runner[0]:
            lead = (
                f"{best[2]['code']} ile {runner[2]['code']} toplam mezuniyet açığını aynı miktarda kapatıyor "
                f"({best[0]} SU kredi); fark, sayıldıkları yerde ve önkoşullarda:"
                if tr
                else f"{best[2]['code']} and {runner[2]['code']} close the same total gap ({best[0]} SU credits); "
                "they differ in where they count and in prerequisites:"
            )
            for _, _, item in scored:
                gain = contribution(before, item["after"])
                ects_bits = [
                    f"{gain[key]} {('temel bilim' if 'basic' in key else 'mühendislik') if tr else ('Basic Science' if 'basic' in key else 'Engineering')} ECTS"
                    for key in ("basic_science_ects", "engineering_ects")
                    if gain.get(key)
                ]
                lead += (
                    f"\n- {item['code']}: {_cat(item.get('counted_in'), language) or ('sayılmıyor' if tr else 'not counted')}"
                    + (f", {' + '.join(ects_bits)}" if ects_bits else "")
                    + f"; {('önkoşul' if tr else 'prerequisites')}: {_prereq_text(item['prerequisites'], language)}"
                )
        else:
            lead = (
                f"Mezuniyet açığını en çok **{best[2]['code']}** kapatıyor: {best[0]} SU kredi "
                f"{_cat(best[2].get('counted_in'), language).lower() or 'bir kategoriye'} olarak sayılıyor."
                if tr
                else f"**{best[2]['code']}** closes the larger gap: {best[0]} SU credits count toward "
                f"{_cat(best[2].get('counted_in'), language).lower() or 'a category'}."
            )
        lines.append(lead)
        view = {
            "type": "compare",
            "headline": lead.split("\n", 1)[0].rstrip(":") + ("." if not lead.split("\n", 1)[0].rstrip(":").endswith(".") else ""),
            "courses": [
                {
                    "code": item["code"],
                    "name": item.get("name") or None,
                    "su_credits": _num(item.get("su_credits")),
                    "counted_in": item.get("counted_in"),
                    "counted_in_label": _cat(item.get("counted_in"), language) if item.get("counted_in") else None,
                    "gap_closed_su": _num(contribution(before, item["after"])["su"]),
                    "basic_science_ects": _num(contribution(before, item["after"]).get("basic_science_ects", 0)),
                    "engineering_ects": _num(contribution(before, item["after"]).get("engineering_ects", 0)),
                    "prerequisites_missing": list(item["prerequisites"].get("missing") or []),
                    "prerequisites_text": _prereq_text(item["prerequisites"], language),
                }
                for item in result.per_course
            ],
        }
        headers = (
            ["Ders", "SU kredi", "Sayıldığı yer", "Kapanan açık (SU)", "Temel bilim ECTS", "Mühendislik ECTS", "Önkoşul"]
            if tr
            else ["Course", "SU credits", "Counts toward", "Gap closed (SU)", "Basic Science ECTS", "Engineering ECTS", "Prerequisites"]
        )
        table = {"title": "Karşılaştırma" if tr else "Comparison", "headers": headers, "rows": rows}
    else:
        after = result.after
        added = ", ".join(item["code"] for item in result.per_course)
        lines.append(
            (f"**{added}** dersini aldığını varsayarsak:" if tr else f"If you take **{added}**:")
        )
        lines.append(
            (
                f"- Toplam SU kredin {before['total_completed']} → {after['total_completed']} olur; "
                f"mezuniyete {after['total_remaining']} SU kredi kalır ({before['total_required']} gerekli)."
            )
            if tr
            else (
                f"- Your total goes from {before['total_completed']} to {after['total_completed']} SU credits; "
                f"{after['total_remaining']} remain of {before['total_required']}."
            )
        )
        for item in result.per_course:
            where = item.get("counted_in")
            if where:
                lines.append(
                    f"- {item['code']} ({item.get('su_credits') or '?'} SU) **{_cat(where, language)}** içinde sayılır."
                    if tr
                    else f"- {item['code']} ({item.get('su_credits') or '?'} SU) counts toward **{_cat(where, language)}**."
                )
            else:
                lines.append(
                    f"- {item['code']} şu anki durumunda hiçbir kategoride açık kapatmıyor (fazla kredi olarak kalır)."
                    if tr
                    else f"- {item['code']} doesn't close any open category now (it stays as extra credit)."
                )
        focus = call.category
        if call.name == "category_fit":
            item = result.per_course[0]
            where = item.get("counted_in")
            if focus in ("basic_science", "engineering"):
                gain = (after["ects"].get(focus, {}).get("completed") or 0) - (before["ects"].get(focus, {}).get("completed") or 0)
                met = (after["ects"].get(focus, {}).get("remaining") or 0) == 0
                lead = (
                    (f"Evet, **{item['code']}** {_cat(focus, language).replace(' (ECTS)', '').lower()} koşuluna **{gain} ECTS** katkı yapar"
                     + (" ve koşulu tamamlar." if met else ", ama tek başına doldurmaz.")) if gain else
                    f"Hayır, **{item['code']}** {_cat(focus, language).replace(' (ECTS)', '').lower()} ECTS'i taşımıyor."
                ) if tr else (
                    (f"Yes, **{item['code']}** adds **{gain} ECTS** to {_cat(focus, language).replace(' (ECTS)', '')}"
                     + (" and completes it." if met else ", but doesn't complete it on its own.")) if gain else
                    f"No, **{item['code']}** carries no {_cat(focus, language).replace(' (ECTS)', '')} ECTS."
                )
            elif focus:
                lead = (
                    (f"Evet, **{item['code']}** programında {_cat(focus, language).lower()} olarak sayılır." if where == focus else
                     f"Hayır, **{item['code']}** şu anki durumunda {_cat(focus, language).lower()} olarak değil, "
                     f"{_cat(where, language).lower() if where else 'hiçbir kategoride'} sayılır.")
                ) if tr else (
                    (f"Yes, **{item['code']}** counts toward {_cat(focus, language).lower()} in your program." if where == focus else
                     f"No, **{item['code']}** would count toward {_cat(where, language).lower() if where else 'no category'}, "
                     f"not {_cat(focus, language).lower()}, given your current record.")
                )
            else:
                lead = (
                    f"**{item['code']}** programında {_cat(where, language).lower() if where else 'şu an hiçbir kategoride'} sayılır."
                    if tr else
                    f"**{item['code']}** would count toward {_cat(where, language).lower() if where else 'no category right now'}."
                )
            lines.insert(0, lead)
        if focus in ("basic_science", "engineering"):
            b, a = before["ects"].get(focus, {}), after["ects"].get(focus, {})
            done = (a.get("remaining") or 0) == 0
            lines.append(
                (
                    f"- {_cat(focus, language)}: {b.get('completed')} → {a.get('completed')} ECTS; "
                    + ("koşul **tamamlanır**." if done else f"koşulun dolması için **{a.get('remaining')} ECTS** daha gerekir.")
                )
                if tr
                else (
                    f"- {_cat(focus, language)}: {b.get('completed')} → {a.get('completed')} ECTS; "
                    + ("the requirement is **met**." if done else f"**{a.get('remaining')} ECTS** still needed.")
                )
            )
        elif focus and focus in after["categories"]:
            b, a = before["categories"][focus], after["categories"][focus]
            done = (a.get("remaining") or 0) == 0
            lines.append(
                (
                    f"- {_cat(focus, language)}: {b.get('completed')} → {a.get('completed')} SU; "
                    + ("koşul **tamamlanır**." if done else f"**{a.get('remaining')} SU** daha gerekir.")
                )
                if tr
                else (
                    f"- {_cat(focus, language)}: {b.get('completed')} → {a.get('completed')} SU; "
                    + ("the requirement is **met**." if done else f"**{a.get('remaining')} SU** still needed.")
                )
            )
        headers = ["Koşul", "Şimdi", "Dersi geçersem", "Kalan"] if tr else ["Requirement", "Now", "If I pass it", "Remaining"]
        rows = []
        for cat, row in after["categories"].items():
            prev = before["categories"].get(cat, {})
            rows.append([_cat(cat, language), f"{prev.get('completed')}/{row.get('required')} SU", f"{row.get('completed')}/{row.get('required')} SU", f"{row.get('remaining')} SU"])
        for cat, row in after["ects"].items():
            prev = before["ects"].get(cat, {})
            rows.append([_cat(cat, language), f"{prev.get('completed')}/{row.get('required')}", f"{row.get('completed')}/{row.get('required')}", f"{row.get('remaining')} ECTS"])
        table = {"title": "Önce / sonra" if tr else "Before / after", "headers": headers, "rows": rows}
        view = _whatif_view(result, language, lead=lines[0] if call.name == "category_fit" else None)
        prereq_notes = [
            f"{item['code']}: {_prereq_text(item['prerequisites'], language)}"
            for item in result.per_course
            if item["prerequisites"].get("missing")
        ]
        if prereq_notes:
            lines.append(("- Önkoşul: " if tr else "- Prerequisites: ") + "; ".join(prereq_notes))

    lines.append(
        (
            "_Varsayım: ders geçilmiş sayılır (not ortalaması hesaplanmaz), krediler resmî katalogdan, "
            "sayılacağı kategori programının mezuniyet kurallarından gelir. Ders geçmişin değiştirilmedi._"
        )
        if tr
        else (
            "_Assumptions: the course is counted as passed (GPA is not projected), credits come from the "
            "official catalogue and the category from your program's graduation rules. Your course history "
            "was not changed._"
        )
    )
    body = "\n".join(lines)
    structured = {
        "kind": "academic_tool",
        "tool": call.name,
        "tables": [_frontend_table(call.name, table)],
        # Typed view of the same tool output for the chat's academic tables (numbers, not text).
        "view": {**view, "assumption": lines[-1].strip("_")},
    }
    evidence = body + "\n" + "\n".join(" | ".join(map(str, row)) for row in table["rows"])
    return body, "", structured, evidence


def curriculum_context(program: str, curriculum_term: str, language: str = "tr") -> dict[str, Any]:
    """Which curriculum the numbers belong to, with its official page (shown next to the table)."""

    from modules import source_links

    tr = language == "tr"
    label = curriculum_term
    try:
        year = int(curriculum_term[:4])
        season = {"01": ("Güz", "Fall"), "02": ("Bahar", "Spring"), "03": ("Yaz", "Summer")}[curriculum_term[4:]]
        label = f"{year}-{year + 1} {season[0 if tr else 1]}"
    except (ValueError, KeyError, TypeError):
        pass
    document = f"degree_requirements/{program}/{curriculum_term}.jsonl"
    try:
        url = source_links.source_url(document)
    except Exception:  # a missing data file must not fail an answer
        url = None
    return {
        "program": program,
        "curriculum_term": curriculum_term,
        "label": (f"{program} · {label} müfredatı" if tr else f"{program} · {label} curriculum"),
        "url": url,
    }


def _num(value: Any) -> int | float | None:
    """A credit value as a JSON number (None stays None: unknown is never shown as zero)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() else round(number, 1)


def _whatif_view(result: ToolResult, language: str, lead: str | None = None) -> dict[str, Any]:
    """Before/after rows as numbers, with the change per requirement and the course's own credits."""

    tr = language == "tr"
    before, after = result.before, result.after
    rows: list[dict[str, Any]] = [{
        "key": "total",
        "label": "Toplam SU kredisi" if tr else "Total SU credits",
        "unit": "SU",
        "before": _num(before.get("total_completed")),
        "after": _num(after.get("total_completed")),
        "required": _num(before.get("total_required")),
        "remaining_after": _num(after.get("total_remaining")),
        "total": True,
    }]
    for cat, row in after["categories"].items():
        prev = before["categories"].get(cat, {})
        rows.append({
            "key": cat, "label": _cat(cat, language), "unit": "SU",
            "before": _num(prev.get("completed")), "after": _num(row.get("completed")),
            "required": _num(row.get("required")), "remaining_after": _num(row.get("remaining")),
        })
    for cat, row in after["ects"].items():
        prev = before["ects"].get(cat, {})
        rows.append({
            "key": f"{cat}_ects", "label": _cat(cat, language).replace(" (ECTS)", ""), "unit": "ECTS",
            "before": _num(prev.get("completed")), "after": _num(row.get("completed")),
            "required": _num(row.get("required")), "remaining_after": _num(row.get("remaining")),
        })
    for row in rows:
        row["delta"] = (
            _num(row["after"] - row["before"])
            if isinstance(row["after"], (int, float)) and isinstance(row["before"], (int, float))
            else None
        )
    # SU credits that land in each requirement (a course's own credits can be split or overflow).
    counted = {
        row["label"]: row["delta"] for row in rows
        if row["unit"] == "SU" and not row.get("total") and row["delta"]
    }
    courses = [
        {
            "code": item["code"],
            "name": item.get("name") or None,
            "su_credits": _num(item.get("su_credits")),
            "counted_in": item.get("counted_in"),
            "counted_in_label": _cat(item.get("counted_in"), language) if item.get("counted_in") else None,
            "basic_science_ects": _num(item.get("basic_science_ects")),
            "engineering_ects": _num(item.get("engineering_ects")),
            "prerequisites_missing": list(item["prerequisites"].get("missing") or []),
        }
        for item in result.per_course
    ]
    total = rows[0]
    codes = ", ".join(item["code"] for item in result.per_course)
    if lead:
        headline = lead.replace("**", "")
    elif tr:
        headline = (
            f"{codes} dersini geçersen toplam SU kredin {total['before']} → {total['after']} olur "
            f"(+{total['delta']} SU); mezuniyete {total['remaining_after']} SU kalır."
            if total["delta"] else
            f"{codes} toplam mezuniyet kredini artırmaz; mezuniyete {total['remaining_after']} SU kalır."
        )
    else:
        headline = (
            f"If you pass {codes}, your total goes from {total['before']} to {total['after']} SU credits "
            f"(+{total['delta']} SU); {total['remaining_after']} SU remain."
            if total["delta"] else
            f"{codes} doesn't raise your graduation total; {total['remaining_after']} SU remain."
        )
    return {"type": "whatif", "headline": headline, "courses": courses, "rows": rows, "counted_su": counted}


def tool_facts(result: ToolResult) -> tuple[set[str], set[str]]:
    """Every number and course code the tool computed or was given (the verifier's ground truth)."""

    numbers: set[str] = set()
    codes: set[str] = set(result.call.course_codes)

    def add(value: Any) -> None:
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, (int, float)):
            numbers.add(str(int(value)) if float(value).is_integer() else str(value))
        elif isinstance(value, str):
            numbers.update(re.findall(r"\d+", value))
            codes.update(course_codes_in(value))
        elif isinstance(value, dict):
            for item in value.values():
                add(item)
        elif isinstance(value, (list, tuple, set)):
            for item in value:
                add(item)

    add(result.before)
    add(result.after)
    for item in result.per_course:
        add(item)
        gains = contribution(result.before, item["after"]) if item.get("after") else {}
        add(gains)
    if result.after:
        add(contribution(result.before, result.after))
    return numbers, codes


def _frontend_table(tool: str, table: dict) -> dict:
    """Convert a headers/list-rows table to the stable StructuredTable contract (keyed columns)."""
    keys = [f"c{i}" for i in range(len(table["headers"]))]
    return {
        "id": f"academic-tool-{tool}",
        "title": table["title"],
        "columns": [{"key": k, "label": str(h)} for k, h in zip(keys, table["headers"])],
        "rows": [dict(zip(keys, row)) for row in table["rows"]],
        "exportable": True,
    }


def verify_render(body: str, result: ToolResult) -> list[str]:
    """Numbers and course codes in the answer that the tool did not produce (empty = verified).

    The closing assumptions line carries no figures; course codes are compared after the same
    normalisation the parser uses.
    """

    numbers, codes = tool_facts(result)
    text = re.sub(r"_(?:Varsayım|Assumptions):.*?_", " ", body, flags=re.S)
    problems = [f"code:{code}" for code in course_codes_in(text) if code not in codes]
    stripped = _CODE_RE.sub(" ", text)
    problems += [f"number:{num}" for num in re.findall(r"\d+", stripped) if num not in numbers]
    return problems


def _prereq_text(prereq: dict, language: str) -> str:
    missing = prereq.get("missing") or []
    if missing:
        return ("önce " if language == "tr" else "first ") + ", ".join(missing)
    if not prereq.get("known"):
        return "SUIS'ten kontrol et" if language == "tr" else "check SUIS"
    return "uygun" if language == "tr" else "met"
