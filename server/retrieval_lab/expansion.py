from __future__ import annotations

"""
Deterministic query expansion: no model call, no guessing.

The corpus is overwhelmingly English and keyed by codes (programme `CS`, term `202401`,
course `CS 201`), while students write Turkish, English or both, and name things the way they
say them ("Bilgisayar Mühendisliği", "Fall 2024-2025", "yandal", "öğrenme çıktıları").
Three rewrites close that gap and nothing else:

1. Entity normalisation. A human term label ("Fall 2024-2025", "2024-2025 Güz") is mapped to
   the corpus term code (202401); a programme surface form (short English name, previous
   name, official Turkish name) is mapped to its code. Only exact, unambiguous surface forms
   are mapped, the same "nothing is guessed" contract as `fusion.extract_query_metadata`.
   Without this a natural-phrasing question carries two bare years and the metadata boost
   either fires on both terms or on none.
2. Turkish -> English domain glossary. Folded Turkish tokens are matched by stem prefix
   (a light stemmer: "müfredatında" -> "mufredat" -> "curriculum") and the English corpus
   vocabulary is appended. The glossary is a fixed list of curriculum/syllabus terms; it is
   not fitted to benchmark templates and contains no course codes.
3. Nothing is removed. The original query is always kept, so expansion can only add
   evidence for BM25F and the dense encoder; whether that helps is measured, not assumed.

`variants()` returns the query strings a first stage should run: `none` -> [q],
`rewrite` -> [q + additions], `multi` -> [q, q + additions] (each run separately and fused
with RRF, the deterministic analogue of RAG-Fusion multi-query retrieval).
"""

import re
from dataclasses import dataclass, field

from .text import fold

# --- term labels -------------------------------------------------------------------------

_SEASON = {"fall": "01", "autumn": "01", "guz": "01", "spring": "02", "bahar": "02"}
_LABEL_RE = re.compile(
    r"\b(fall|autumn|spring|guz|bahar)\s+(20\d{2})\s*[-/]\s*(20\d{2})\b"
    r"|\b(20\d{2})\s*[-/]\s*(20\d{2})\s+(fall|autumn|spring|guz|bahar)\b"
)


def term_codes_from_labels(folded: str) -> list[str]:
    """'fall 2024-2025' / '2024-2025 guz' -> '202401'; 'spring 2024-2025' -> '202402'."""
    out: list[str] = []
    for m in _LABEL_RE.finditer(folded):
        season, y1 = (m.group(1), m.group(2)) if m.group(1) else (m.group(6), m.group(4))
        code = f"{y1}{_SEASON[season]}"
        if code not in out:
            out.append(code)
    return out


# --- programme aliases ---------------------------------------------------------------------

# Official Turkish programme names (Sabancı University undergraduate catalogue). Mapped only
# when the code exists in the loaded corpus.
TURKISH_PROGRAM_NAMES: dict[str, str] = {
    "bilgisayar bilimi ve muhendisligi": "CS",
    "bilgisayar muhendisligi": "CS",
    "veri bilimi ve analitigi": "DSA",
    "elektronik muhendisligi": "EE",
    "endustri muhendisligi": "IE",
    "yonetim bilimleri": "MAN",
    "malzeme bilimi ve nano muhendislik": "MAT",
    "mekatronik muhendisligi": "ME",
    "siyaset bilimi ve uluslararasi iliskiler": "PSIR",
    "molekuler biyoloji, genetik ve biyomuhendislik": "BIO",
    "molekuler biyoloji genetik ve biyomuhendislik": "BIO",
}

_PREVIOUS_NAME_RE = re.compile(r"\(previous name:\s*([^)]*)\)")


def build_alias_lexicon(program_names: dict[str, str]) -> dict[str, str]:
    """Surface form (folded) -> programme code, from the corpus's own programme names.

    Adds what `fusion.build_program_lexicon` lacks: the short name a student uses
    ("industrial engineering"), the previous name, and the official Turkish name.
    Ambiguous surface forms (shared by two codes) are dropped rather than guessed.
    """
    candidates: dict[str, set[str]] = {}

    def add(surface: str, code: str) -> None:
        surface = re.sub(r"\s+", " ", surface).strip(" ,")
        # Single words ("economics", "management", "psychology") also occur inside course
        # titles ("Operations Management"); mapping them would boost the wrong programme.
        if len(surface.split()) >= 2:
            candidates.setdefault(surface, set()).add(code)

    for code, name in program_names.items():
        folded = fold(name)
        prev = _PREVIOUS_NAME_RE.search(folded)
        short = _PREVIOUS_NAME_RE.sub("", folded)
        short = re.sub(r"\s*(minor\s+)?undergraduate program$", "", short).strip()
        names = [short] + ([prev.group(1).strip()] if prev else [])
        for n in names:
            if code.endswith("-MINOR"):
                # A minor is only named as such: "finance minor", "finans yandal".
                add(f"{n} minor", code)
                add(f"{n} yandal", code)
            else:
                add(n, code)
    for tr, code in TURKISH_PROGRAM_NAMES.items():
        if code in program_names:
            add(tr, code)
    return {s: next(iter(c)) for s, c in candidates.items() if len(c) == 1}


_ALIAS_RE_CACHE: dict[str, re.Pattern[str]] = {}


def _alias_pattern(surface: str) -> re.Pattern[str]:
    """Word-bounded match; the LAST word may carry a Turkish suffix ("yandalini", "muhendisligine")."""
    pat = _ALIAS_RE_CACHE.get(surface)
    if pat is None:
        words = re.sub(r"[^a-z0-9& ]+", " ", surface).split()
        head = r"\s+".join(re.escape(w) for w in words[:-1])
        last = re.escape(words[-1]) + r"[a-z]*"
        pat = re.compile(rf"(?<![a-z0-9]){head + r'\s+' if head else ''}{last}(?![a-z0-9])")
        _ALIAS_RE_CACHE[surface] = pat
    return pat


def programs_from_aliases(folded: str, aliases: dict[str, str]) -> list[str]:
    out: list[str] = []
    text = re.sub(r"[^a-z0-9& ]+", " ", folded)
    text = re.sub(r"\s+", " ", text)
    for surface in sorted(aliases, key=len, reverse=True):
        m = _alias_pattern(surface).search(text)
        if m:
            code = aliases[surface]
            if code not in out:
                out.append(code)
            text = text[: m.start()] + " " + text[m.end():]
    return out


# --- Turkish -> English glossary --------------------------------------------------------------

# Folded Turkish stem -> English corpus vocabulary. Stems are matched as token prefixes, which
# covers Turkish suffixation (ders, dersi, dersin, dersleri, derslerinden ...).
GLOSSARY: tuple[tuple[str, str], ...] = (
    ("ogrenme ciktilari", "learning outcomes"),
    ("ders ciktilari", "learning outcomes"),
    ("ders izlence", "syllabus"),
    ("izlence", "syllabus"),
    ("kazanim", "learning outcomes"),
    ("surdurulebilir kalkinma", "sustainable development goals"),
    ("serbest secmeli", "free electives"),
    ("alan secmeli", "area electives"),
    ("cekirdek secmeli", "core electives"),
    ("universite dersleri", "university courses"),
    ("fakulte dersleri", "faculty courses"),
    ("on kosul", "prerequisite"),
    ("onkosul", "prerequisite"),
    ("odak alan", "concentration track focus area"),
    ("oneril", "suggested recommended plan"),
    ("mufredat", "curriculum"),
    ("katalog", "catalog"),
    ("kredi", "credits"),
    ("akts", "ects"),
    ("zorunlu", "required mandatory"),
    ("secmeli", "elective"),
    ("cekirdek", "core"),
    ("mezun", "graduate graduation"),
    ("toplam", "total"),
    ("yandal", "minor"),
    ("anadal", "major"),
    ("sube", "section"),
    ("donem", "semester term"),
    ("guz", "fall"),
    ("bahar", "spring"),
    ("kural", "rule"),
    ("sart", "requirements conditions"),
    ("gereklilik", "requirement"),
    ("gerekli", "required"),
    ("kategori", "category"),
    ("uzmanlas", "specialization concentration"),
    ("ogretim uyesi", "instructor"),
    ("hoca", "instructor"),
    ("notlandirma", "grading"),
    ("degerlendirme", "assessment"),
    ("ders", "course"),
)


def glossary_terms(folded: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", folded)
    text = " ".join(tokens)
    out: list[str] = []
    consumed: set[int] = set()
    for stem, english in GLOSSARY:
        parts = stem.split()
        n = len(parts)
        for i in range(len(tokens) - n + 1):
            if any(j in consumed for j in range(i, i + n)):
                continue
            if all(tokens[i + j].startswith(parts[j]) if j == n - 1 else tokens[i + j] == parts[j]
                   for j in range(n)):
                consumed.update(range(i, i + n))
                for w in english.split():
                    if w not in out:
                        out.append(w)
    del text
    return out


# --- public API --------------------------------------------------------------------------------

@dataclass
class Expansion:
    original: str
    terms: list[str] = field(default_factory=list)
    programs: list[str] = field(default_factory=list)
    glossary: list[str] = field(default_factory=list)

    @property
    def additions(self) -> list[str]:
        out: list[str] = []
        for x in [*self.terms, *self.programs, *self.glossary]:
            if x not in out:
                out.append(x)
        return out

    @property
    def rewritten(self) -> str:
        add = self.additions
        return f"{self.original} {' '.join(add)}" if add else self.original


def expand(query: str, aliases: dict[str, str]) -> Expansion:
    folded = fold(query or "")
    return Expansion(
        original=query or "",
        terms=term_codes_from_labels(folded),
        programs=programs_from_aliases(folded, aliases),
        glossary=glossary_terms(folded),
    )


EXPANSION_MODES = ("none", "rewrite", "multi")


def variants(query: str, mode: str, aliases: dict[str, str]) -> tuple[list[str], str]:
    """(query strings to run, the string metadata extraction should read)."""
    if mode == "none":
        return [query], query
    exp = expand(query, aliases)
    if mode == "rewrite":
        return [exp.rewritten], exp.rewritten
    if mode == "multi":
        if exp.rewritten == query:
            return [query], query
        return [query, exp.rewritten], exp.rewritten
    raise ValueError(f"unknown expansion mode {mode!r}; known: {EXPANSION_MODES}")
