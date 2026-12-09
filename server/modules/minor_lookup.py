"""Deterministic minor requirements from the official minor profile rows (data/minors).

"İş analitiği yan dalı için hangi dersler gerekiyor?" and "What does the Philosophy minor require
for 202201?" are lookups: the official profile lists every section (required, core, area) with
its minimum SU credits and course count, plus the course pools. A small model reading the same
rows often lists one section and drops the others, so the answer is rendered from the rows.
"Can I count CS 412 towards the Business Analytics minor?" is answered from the pools.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "minors"

_MINOR_CUE = re.compile(r"\bminor\b|\byan\s*dal|\byandal")
_TERM_RE = re.compile(r"\b(20\d\d0[123])\b")
_CODE_RE = re.compile(r"\b([A-Za-z]{2,5})\s?(\d{3}[A-Za-z]?)\b")

# Turkish names students use; English names come from the official program_name.
_TR_ALIASES = {
    "ANALY-MINOR": ("is analitigi", "isletme analitigi"),
    "ARTTC-MINOR": ("sanat kurami", "sanat teorisi", "sanat elestirisi"),
    "BSE-MINOR": ("batarya", "pil bilimi"),
    "CHEM-MINOR": ("kimya",),
    "CONF-MINOR": ("catisma analizi", "catisma cozumu", "uyusmazlik"),
    "DECB-MINOR": ("karar ve davranis", "karar verme"),
    "ENERG-MINOR": ("enerji",),
    "ENTREP-MINOR": ("girisimcilik",),
    "FIN-MINOR": ("finans",),
    "GENDER-MINOR": ("toplumsal cinsiyet", "kadin calismalari", "gender"),
    "IS-MINOR": ("uluslararasi calismalar", "uluslararasi iliskiler"),
    "MATH-MINOR": ("matematik", "mathematics", "math"),
    "MKTG-MINOR": ("pazarlama",),
    "PHIL-MINOR": ("felsefe",),
    "PHYS-MINOR": ("fizik",),
    "SCP-MINOR": ("toplum kultur ve siyaset", "toplum, kultur ve siyaset"),
    "SUST-MINOR": ("surdurulebilirlik",),
}

_CATEGORY = {
    "required_courses": ("Zorunlu dersler", "Required courses"),
    "core_electives": ("Çekirdek seçmeliler", "Core electives"),
    "area_electives": ("Alan seçmelileri", "Area electives"),
}


def _fold(text: str) -> str:
    text = (text or "").replace("İ", "i").replace("I", "ı").lower().replace("ı", "i")
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return text.replace("&", " and ")


def _short_name(program_name: str) -> str:
    name = re.sub(r"\(Previous Name:[^)]*\)", "", program_name or "")
    return re.sub(r"\s+Minor Undergraduate Program\s*$", "", name).strip()


@lru_cache(maxsize=1)
def _catalogue() -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not DATA_DIR.is_dir():
        return out
    for folder in sorted(p for p in DATA_DIR.iterdir() if p.is_dir()):
        terms = sorted(p.stem for p in folder.glob("*.jsonl"))
        if not terms:
            continue
        first = json.loads((folder / f"{terms[-1]}.jsonl").read_text(encoding="utf-8").splitlines()[0])
        name = _short_name(first.get("program_name", ""))
        aliases = {_fold(name)} | set(_TR_ALIASES.get(folder.name, ()))
        out[folder.name] = {"name": name, "terms": terms, "aliases": aliases}
    return out


@dataclass(frozen=True)
class MinorQuery:
    code: str
    term: str | None = None
    courses: tuple[str, ...] = ()
    defines: bool = False
    # A minor the student named that the official list does not contain ("işletme yan dalı").
    unknown_name: str | None = None


# Words that may precede "yan dal"/"minor" without naming one ("bir yan dal", "which minor").
_NOT_A_NAME = {
    "bir", "hangi", "herhangi", "bu", "su", "o", "ikinci", "cift", "ve", "veya", "icin", "kac",
    "the", "a", "an", "which", "any", "my", "your", "second", "and", "or", "what", "do", "can",
    "to", "of", "for", "about", "kendi", "benim", "yeni", "baska", "another", "other", "hepsi",
    "ben", "ile", "olarak", "hakkinda", "uygun", "kolay", "iyi", "en", "hangisi", "good", "best",
    "easy", "easiest", "popular", "possible", "take", "doing", "pursue", "get", "add", "mi", "mu",
}
_NAMED_BEFORE = re.compile(r"\b((?:[a-z]{2,}\s+)?[a-z]{2,})\s+(?:yan\s*dal|yandal|minor\b)")
_NAMED_AFTER = re.compile(r"\bminor\s+in\s+([a-z]{3,}(?:\s+[a-z]{3,})?)")


def _named_minor(folded: str) -> str | None:
    """The name a student gave to a minor that is not in the catalogue, else None."""

    after = _NAMED_AFTER.search(folded)
    if after:
        return after.group(1)
    before = _NAMED_BEFORE.search(folded)
    if before:
        words = before.group(1).split()
        while words and words[0] in _NOT_A_NAME:
            words.pop(0)
        if words and words[-1] not in _NOT_A_NAME:
            return " ".join(words)
    return None


def parse(question: str) -> MinorQuery | None:
    """A minor named in a minor question, or None. Longest alias wins ("business analytics")."""

    folded = _fold(question)
    if not _MINOR_CUE.search(folded):
        return None
    best: tuple[int, str] | None = None
    for code, entry in _catalogue().items():
        for alias in entry["aliases"]:
            if alias and re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", folded):
                if best is None or len(alias) > best[0]:
                    best = (len(alias), code)
    if best is None:
        named = _named_minor(folded)
        return MinorQuery("", unknown_name=named) if named else None
    term = _TERM_RE.search(question or "")
    courses = tuple(dict.fromkeys(
        f"{m.group(1).upper()} {m.group(2).upper()}" for m in _CODE_RE.finditer(question or "")
        if not m.group(2).startswith("20")
    ))
    defines = bool(re.search(r"what is a minor|yan ?dal nedir|minor nedir|yan ?dal ne demek", folded))
    return MinorQuery(best[1], term.group(1) if term else None, courses, defines)


@dataclass(frozen=True)
class MinorResult:
    status: str  # ok | no_term | unknown
    code: str
    name: str
    term: str | None
    asked_term: str | None
    total_su: float | None = None
    categories: tuple[dict, ...] = ()
    rules: tuple[str, ...] = ()
    pools: dict = field(default_factory=dict)
    titles: dict = field(default_factory=dict)
    source_url: str | None = None
    source_document: str | None = None
    course_checks: tuple[tuple[str, str | None], ...] = ()
    defines: bool = False


def _pick_term(terms: list[str], wanted: str | None) -> str | None:
    if not terms:
        return None
    if wanted is None:
        return terms[-1]
    if wanted in terms:
        return wanted
    earlier = [t for t in terms if t <= wanted]
    return earlier[-1] if earlier else None


def lookup(query: MinorQuery, entry_term: str | None = None) -> MinorResult:
    if not query.code:
        return MinorResult("unknown", "", query.unknown_name or "", None, query.term or entry_term)
    entry = _catalogue()[query.code]
    asked = query.term or entry_term
    term = _pick_term(entry["terms"], asked)
    if term is None:
        return MinorResult("no_term", query.code, entry["name"], None, asked, defines=query.defines)
    rows = [
        json.loads(line)
        for line in (DATA_DIR / query.code / f"{term}.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    profile = next(r for r in rows if r["document_type"] == "minor_requirement_profile")
    pools = {
        r["requirement_category"]: list(r.get("course_ids") or [])
        for r in rows if r["document_type"] == "minor_requirement_category_pool"
    }
    titles = {
        r["course_id"]: r.get("course_title") or ""
        for r in rows if r["document_type"] == "minor_requirement_pool_course"
    }
    rules = tuple(
        str(r.get("text") or "").split("): ", 1)[-1]
        for r in rows if r["document_type"] == "minor_requirement_rule"
    )
    checks = tuple(
        (code, next((cat for cat, ids in pools.items() if code in ids), None))
        for code in query.courses
    )
    return MinorResult(
        "ok", query.code, entry["name"], term, asked,
        profile.get("total_min_su_credits"), tuple(profile.get("categories") or ()), rules,
        pools, titles, profile.get("source_url"), profile.get("source_document"), checks,
        query.defines,
    )


def _num(value) -> str:
    if value is None:
        return "—"
    return str(int(value)) if float(value).is_integer() else str(value)


def _term_label(term: str, tr: bool) -> str:
    year = int(term[:4])
    season = {"01": ("Güz", "Fall"), "02": ("Bahar", "Spring"), "03": ("Yaz", "Summer")}[term[4:]]
    return f"{year}-{year + 1} {season[0 if tr else 1]} ({term})"


def render(result: MinorResult, language: str = "tr") -> str:
    tr = language == "tr"
    name = result.name
    if result.status == "unknown":
        names = sorted(_short_name(entry["name"]) for entry in _catalogue().values())
        listing = "\n".join(f"- {n}" for n in names)
        return (
            f"Sabancı Üniversitesi'nin resmî yan dal listesinde “{name}” adında bir yan dal "
            f"bulamadım. Açık yan dallar şunlar:\n\n{listing}\n\nBirinin koşullarını görmek "
            "için adıyla sorabilirsin (ör. “Finans yan dalı için hangi dersler gerekiyor?”)."
            if tr else
            f"I could not find a minor called “{name}” in Sabancı University's official minor "
            f"list. The minors offered are:\n\n{listing}\n\nAsk about one by name to see its "
            "requirements (e.g. “What does the Finance minor require?”)."
        )
    if result.status == "no_term":
        return (
            f"{name} yan dalı için {result.asked_term} ve öncesine ait resmî koşul kaydım yok."
            if tr else f"I have no official {name} minor requirements for {result.asked_term} or earlier."
        )
    lines: list[str] = []
    if result.course_checks:
        for code, category in result.course_checks:
            if category:
                label = _CATEGORY.get(category, (category, category))[0 if tr else 1]
                lines.append(
                    f"Evet: {code}, {name} yan dalında **{label.lower()}** havuzunda yer alıyor."
                    if tr else f"Yes: {code} is in the **{label.lower()}** pool of the {name} minor."
                )
            else:
                lines.append(
                    f"Hayır: {code}, {name} yan dalının ders havuzlarında yok."
                    if tr else f"No: {code} is not in any course pool of the {name} minor."
                )
        lines.append("")
    if result.defines:
        lines.append(
            "Yan dal (minor), ana dalının yanında tamamlayıp diplomana ekletebildiğin ikinci bir "
            "alandaki kısa programdır."
            if tr else
            "A minor is a short programme in a second field that you complete alongside your "
            "major and that is recorded with your degree."
        )
        lines.append("")
    term_text = _term_label(result.term, tr)
    note = ""
    if result.asked_term and result.asked_term != result.term:
        note = (
            f" ({result.asked_term} için ayrı kayıt yok; en yakın önceki dönem gösteriliyor.)"
            if tr else f" (No separate record for {result.asked_term}; the nearest earlier term is shown.)"
        )
    lines.append(
        f"{name} yan dalı, {term_text} koşulları: toplam en az **{_num(result.total_su)} SU** kredi.{note}"
        if tr else
        f"{name} minor, {term_text}: at least **{_num(result.total_su)} SU** credits in total.{note}"
    )
    lines.append("")
    lines.append("| Bölüm | En az SU | En az ders | Havuz |" if tr else "| Section | Min SU | Min courses | Pool |")
    lines.append("|---|---|---|---|")
    for cat in result.categories:
        key = cat.get("category")
        label = _CATEGORY.get(key, (key, key))[0 if tr else 1]
        pool = result.pools.get(key, [])
        shown = ", ".join(pool[:8]) + (f" (+{len(pool) - 8})" if len(pool) > 8 else "")
        lines.append(
            f"| {label} | {_num(cat.get('min_su_credits'))} | {_num(cat.get('min_courses'))} | {shown or '—'} |"
        )
    extra = [rule for rule in result.rules if "directly counted" in rule or "doğrudan" in rule]
    if extra:
        lines.append("")
        lines.append(
            "Not: çekirdek seçmeli havuzundan fazladan alınan dersler alan seçmelisi sayılır."
            if tr else "Note: extra courses from the core-elective pool count as area electives."
        )
    if result.source_url:
        lines.append("")
        label = "Yan dal koşulları (resmî sayfa)" if tr else "Minor requirements (official page)"
        lines.append(f"{'Kaynak' if tr else 'Source'}: [{label}]({result.source_url})")
    return "\n".join(lines)
