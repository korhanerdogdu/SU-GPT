"""Deterministic "is it in the syllabus?" answers for grading and textbook questions.

Most public Sabancı syllabi list only the instructor and the learning outcomes (11 of 1,276
202601 records mention grading at all). Asked "CS 412'de değerlendirme nasıl?", a small model
then invents a grading scheme from the learning outcomes. When none of the course's syllabus
sections for the term contains the asked aspect, the absence is stated from the official records,
with the instructors and links; when any section does, the question goes on to retrieval.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "syllabi"

_CODE_RE = re.compile(r"\b([A-Za-z]{2,5})\s?(\d{3}[A-Za-z]?)\b")
_TERM_RE = re.compile(r"\b(20\d\d0[123])\b")
_ASPECT_CUES = {
    "assessment": re.compile(
        r"degerlendirme|notlandirma|not dagilimi|nasil not|notu nasil|agirlik|yuzde|"
        r"grading|graded|grade breakdown|assessment|evaluation|weight"
    ),
    "textbook": re.compile(r"ders kitabi|kaynak kitap|kitap|textbook|reading list|required reading"),
}
# Words that, if present anywhere in a section's text, mean the aspect may be covered.
_ASPECT_EVIDENCE = {
    "assessment": re.compile(
        r"(?i)grading|assessment|midterm|final exam|quiz|homework|assignment|%|percent|"
        r"weight|değerlendirme|sınav|ödev|vize|not dağılımı"
    ),
    "textbook": re.compile(r"(?i)textbook|text book|reading|book|kitap|kaynak"),
}
_TIMING = re.compile(r"ne zaman|tarih|when|date|saat")


def _fold(text: str) -> str:
    text = (text or "").replace("İ", "i").replace("I", "ı").lower().replace("ı", "i")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


@dataclass(frozen=True)
class SyllabusQuery:
    course: str
    aspect: str
    term: str | None = None


def parse(question: str) -> SyllabusQuery | None:
    codes = list(dict.fromkeys(
        f"{m.group(1).upper()} {m.group(2).upper()}" for m in _CODE_RE.finditer(question or "")
        if not m.group(2).startswith("20")
    ))
    if len(codes) != 1:
        return None
    folded = _fold(question)
    if _TIMING.search(folded):
        return None
    for aspect, cue in _ASPECT_CUES.items():
        if cue.search(folded):
            term = _TERM_RE.search(question or "")
            return SyllabusQuery(codes[0], aspect, term.group(1) if term else None)
    return None


@lru_cache(maxsize=4)
def _term_rows(term: str) -> tuple[dict, ...]:
    path = DATA_DIR / f"{term}.jsonl"
    if not path.exists():
        return ()
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        out.append({
            "course_id": row.get("course_id"),
            "section": row.get("section"),
            "text": row.get("text") or "",
            "chunk_id": row.get("chunk_id"),
            "instructors": tuple(row.get("instructor_names") or ()),
            "published": row.get("publication_state") == "published",
        })
    return tuple(out)


def _terms() -> list[str]:
    return sorted(
        p.stem for p in DATA_DIR.glob("2*.jsonl") if re.fullmatch(r"20\d\d0[123]", p.stem)
    )


@dataclass(frozen=True)
class SyllabusAbsence:
    course: str
    aspect: str
    term: str
    sections: tuple[str, ...]
    instructors: tuple[str, ...]
    chunk_ids: tuple[str, ...]


def check(query: SyllabusQuery) -> SyllabusAbsence | None:
    """The absence finding, or None when the aspect may be present or no syllabus exists."""

    terms = [query.term] if query.term else list(reversed(_terms()))
    for term in terms:
        rows = [r for r in _term_rows(term) if r["course_id"] == query.course and r["published"]]
        if not rows:
            continue
        if any(_ASPECT_EVIDENCE[query.aspect].search(_body(r["text"])) for r in rows):
            return None
        return SyllabusAbsence(
            query.course, query.aspect, term,
            tuple(sorted({str(r["section"]) for r in rows if r["section"]})),
            tuple(dict.fromkeys(name for r in rows for name in r["instructors"])),
            tuple(r["chunk_id"] for r in rows if r["chunk_id"]),
        )
    return None


def _body(text: str) -> str:
    """Drop the record header (term, course, publication lines) the crawler adds."""
    return text.split("Attachments:", 1)[-1]


def _term_label(term: str, tr: bool) -> str:
    year = int(term[:4])
    season = {"01": ("Güz", "Fall"), "02": ("Bahar", "Spring"), "03": ("Yaz", "Summer")}[term[4:]]
    return f"{year}-{year + 1} {season[0 if tr else 1]}"


def render(found: SyllabusAbsence, language: str = "tr") -> str:
    tr = language == "tr"
    what = {
        "assessment": ("değerlendirme ve not dağılımı", "grading or assessment"),
        "textbook": ("ders kitabı ya da okuma listesi", "a textbook or reading list"),
    }[found.aspect][0 if tr else 1]
    sections = ", ".join(x for x in found.sections if x not in {"0", ""})
    term = _term_label(found.term, tr)
    many = "," in sections
    if tr:
        section_text = f" ({sections} {'bölümleri' if many else 'bölümü'})" if sections else ""
    else:
        section_text = f" ({'sections' if many else 'section'} {sections})" if sections else ""
    people_label = ("Öğretim üyeleri" if len(found.instructors) > 1 else "Öğretim üyesi") if tr else "Instructor(s)"
    people = ", ".join(found.instructors)
    if tr:
        lines = [
            f"{found.course} dersinin {term} ({found.term}) resmî syllabus kaydında{section_text} "
            f"{what} bilgisi yer almıyor.",
            "Bu bilgi genellikle dönem başında dersin SUCourse sayfasında ya da ilk derste paylaşılır."
            + (f" {people_label}: {people}." if people else ""),
        ]
    else:
        lines = [
            f"The official {term} ({found.term}) syllabus record for {found.course}{section_text} "
            f"does not include {what}.",
            "It is usually shared on the course's SUCourse page or in the first lecture."
            + (f" {people_label}: {people}." if people else ""),
        ]
    return "\n\n".join(lines)
