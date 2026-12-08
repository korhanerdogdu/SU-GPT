"""Academic-term policy for syllabus evidence (one implementation, benchmark and production).

A syllabus describes one offering of a course in one academic term. The corpus keeps several
terms, so without a policy a Spring 2025-2026 syllabus could be ranked as evidence for a
question about the course today. Rule:

  * For every course that has syllabus chunks in the ranking, keep only the chunks of ONE term:
    the term the question names explicitly (when the corpus has that course in that term),
    otherwise the newest term that has a syllabus for the course anywhere in the corpus.
  * Chunks of other terms are removed from the ranking, never just demoted.
  * Non-syllabus chunks (curriculum, minors, suggested plans) are untouched: their applicable
    term is the student's curriculum (entry) term, a different concept handled by the profile
    scope.

Term codes: ``YYYY01`` Fall YYYY-YYYY+1, ``YYYY02`` Spring YYYY-YYYY+1, ``YYYY03`` Summer.
"""

from __future__ import annotations

import re
from typing import Sequence

_INDEX_CACHE: dict[str, dict[str, list[str]]] = {}

_SEASONS = {
    "fall": "01", "autumn": "01", "güz": "01", "guz": "01",
    "spring": "02", "bahar": "02",
    "summer": "03", "yaz": "03",
}


def is_syllabus(meta: dict) -> bool:
    return meta.get("data_role") == "course_syllabus"


def syllabus_term(meta: dict) -> str:
    return str(meta.get("term") or meta.get("term_code") or meta.get("curriculum_term") or "")


def term_label(term: str, language: str = "en") -> str:
    if not re.fullmatch(r"\d{6}", term or ""):
        return term or ""
    year, part = int(term[:4]), term[4:]
    names = {"01": ("Fall", "Güz"), "02": ("Spring", "Bahar"), "03": ("Summer", "Yaz")}
    en, tr = names.get(part, (part, part))
    return f"{tr if language == 'tr' else en} {year}-{year + 1}"


def course_terms(corpus) -> dict[str, list[str]]:
    """course_id -> syllabus terms present in the corpus, newest first (cached per fingerprint)."""
    key = corpus.fingerprint
    cached = _INDEX_CACHE.get(key)
    if cached is None:
        terms: dict[str, set[str]] = {}
        for chunk in corpus.chunks:
            if is_syllabus(chunk.meta) and chunk.course_id:
                terms.setdefault(chunk.course_id, set()).add(syllabus_term(chunk.meta))
        cached = _INDEX_CACHE[key] = {c: sorted(t, reverse=True) for c, t in terms.items()}
    return cached


def requested_term(query: str) -> str | None:
    """The academic term a question names explicitly (TR/EN), else None.

    Accepts a raw term code ("202502"), "Spring 2026" / "2026 Bahar" (spring/summer of a
    calendar year belong to the academic year that started the previous autumn), and
    "Fall 2025-2026" / "2025-2026 Güz" style academic-year labels.
    """
    text = (query or "").casefold()
    code = re.search(r"\b(20\d{2})(0[123])\b", text)
    if code:
        return code.group(1) + code.group(2)
    season = r"(fall|autumn|spring|summer|güz|guz|bahar|yaz)"
    academic = re.search(rf"{season}\s*(?:term|dönemi?|yarıyılı?)?\s*(20\d{{2}})\s*[-/–]\s*(?:20)?\d{{2}}", text) or \
        re.search(rf"(20\d{{2}})\s*[-/–]\s*(?:20)?\d{{2}}\s*{season}", text)
    if academic:
        groups = academic.groups()
        name, year = (groups[0], groups[1]) if not groups[0].isdigit() else (groups[1], groups[0])
        return f"{year}{_SEASONS[name]}"
    single = re.search(rf"{season}\s*(20\d{{2}})", text) or re.search(rf"(20\d{{2}})\s*{season}", text)
    if single:
        groups = single.groups()
        name, year = (groups[0], int(groups[1])) if not groups[0].isdigit() else (groups[1], int(groups[0]))
        part = _SEASONS[name]
        start = year if part == "01" else year - 1
        return f"{start}{part}"
    return None


def apply_term_policy(ranking: Sequence[tuple[str, float]], corpus, query: str = "") -> list[tuple[str, float]]:
    """Drop syllabus chunks that are not from the chosen term of their course."""
    by_id = corpus.by_id
    index = course_terms(corpus)
    asked = requested_term(query)
    chosen: dict[str, str] = {}
    out: list[tuple[str, float]] = []
    for cid, score in ranking:
        chunk = by_id.get(cid)
        if chunk is None or not is_syllabus(chunk.meta):
            out.append((cid, score))
            continue
        course = chunk.course_id
        if course not in chosen:
            available = index.get(course) or [syllabus_term(chunk.meta)]
            chosen[course] = asked if asked in available else available[0]
        if syllabus_term(chunk.meta) == chosen[course]:
            out.append((cid, score))
    return out


def evidence_label(meta: dict, current_term: str | None) -> dict:
    """Metadata telling the generator/UI which term a syllabus chunk documents."""
    term = syllabus_term(meta)
    return {
        "syllabus_term": term,
        "syllabus_term_label": term_label(term),
        "syllabus_term_label_tr": term_label(term, "tr"),
        "syllabus_is_current_term": bool(current_term) and term == current_term,
    }
