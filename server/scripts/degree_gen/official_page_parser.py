"""Parse official Sabanci degree-detail and faculty-pool pages (untrusted HTML, text only).

Pure functions over already-downloaded HTML; no network, no execution of page content. Used by
``enrich_degree_rules.py`` to verify the committed requirement files against the official pages
and to add the structured faculty-course rule and FASS areas that the audit needs.
"""

from __future__ import annotations

import html as htmllib
import re

_ANCHOR = re.compile(r'<a name="([^"]+)"></a><b>([^<]+)</b>')
_ROW = re.compile(
    r"<tr>\s*<td>(?P<mark>.*?)</td>\s*"
    r"<td nowrap=\"nowrap\".*?subj_code=(?P<subj>[A-Za-z]+)&crse_numb=(?P<num>[0-9A-Za-z]+)&lang=eng\"[^>]*>"
    r"\s*(?P<code>[^<]+?)\s*</a>\s*</td>\s*"
    r"<td>\s*<a[^>]*>\s*(?P<title>.*?)\s*</a>\s*</td>\s*"
    r"<td>\s*(?P<ects>[0-9.]+)\s*</td>\s*"
    r"<td>\s*(?P<su>[0-9.]+)\s*</td>\s*"
    r"<td>\s*(?P<fac>[A-Za-z/]*)\s*</td>"
    r"(?:\s*<td>\s*(?P<area>[^<]*?)\s*</td>)?",
    re.DOTALL,
)


def strip_html(fragment: str) -> str:
    fragment = re.sub(r"<script.*?</script>|<style.*?</style>", " ", fragment, flags=re.S)
    text = htmllib.unescape(re.sub(r"<[^>]+>", " ", fragment))
    return re.sub(r"\s+", " ", text).strip()


def norm_code(code: str) -> str:
    cleaned = re.sub(r"\s+", "", code or "").upper()
    match = re.match(r"^([A-Z]+)(\d.*)$", cleaned)
    return f"{match.group(1)} {match.group(2)}" if match else cleaned


def course_rows(fragment: str) -> list[dict]:
    rows = []
    for m in _ROW.finditer(fragment):
        rows.append({
            "course_id": norm_code(f"{m.group('subj')}{m.group('num')}"),
            "course_title": strip_html(m.group("title")),
            "ects": float(m.group("ects")),
            "su_credits": float(m.group("su")),
            "faculty": m.group("fac"),
            "faculty_course_marker": "*" in strip_html(m.group("mark")),
            "area": strip_html(m.group("area") or "") or None,
        })
    return rows


def sections(page_html: str) -> dict[str, dict]:
    """Split a degree-detail page into its anchored sections: anchor -> {title, notes, rows}."""
    anchors = list(_ANCHOR.finditer(page_html))
    out: dict[str, dict] = {}
    for index, match in enumerate(anchors):
        end = anchors[index + 1].start() if index + 1 < len(anchors) else len(page_html)
        body = page_html[match.end():end]
        table_start = body.find("<thead>")
        notes = strip_html(body[: table_start if table_start >= 0 else len(body)])
        out[match.group(1)] = {
            "title": strip_html(match.group(2)),
            "notes": notes,
            "rows": course_rows(body),
        }
    return out


def section_by_title(page_html: str, title: str) -> dict | None:
    for section in sections(page_html).values():
        if section["title"].lower() == title.lower():
            return section
    return None


_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}


def _num(token: str) -> int:
    token = token.lower()
    return int(token) if token.isdigit() else _WORDS[token]


def parse_faculty_rule(notes: str) -> dict:
    """Structured faculty-course constraints from the official paragraph (missing -> absent key).

    Every constraint here is read from the official sentence; anything the patterns do not
    recognise is left out and reported by the caller as an unparsed sentence, never guessed.
    """
    text = re.sub(r"\s+", " ", notes)
    rule: dict = {}
    m = re.search(r"(?:total of )?at least (\w+) courses should be completed", text, re.I) or re.search(
        r"minimum of (\w+) courses in total", text, re.I)
    if m:
        rule["min_courses"] = _num(m.group(1))
    m = re.search(r"at least (\w+) of these courses must be MATH coded", text, re.I)
    if m:
        rule["min_math_courses"] = _num(m.group(1))
    for faculty, key in (("FENS", "min_fens_courses"), ("FASS", "min_fass_courses"),
                         ("SOM", "min_sbs_courses"), ("SBS", "min_sbs_courses")):
        m = re.search(rf"at least (\w+) of these courses must be from the pool of {faculty} Faculty Courses",
                      text, re.I)
        if m:
            rule[key] = _num(m.group(1))
    m = re.search(r"distributed over at least (\w+) out of (\w+) areas", text, re.I)
    if m:
        rule["min_distinct_areas"] = _num(m.group(1))
        rule["area_count"] = _num(m.group(2))
    if re.search(r"at least one course from each of (the )?(FASS, FENS and S(OM|BS)|FENS, FASS and S(OM|BS))",
                 text, re.I) or re.search(r"at least (1|one) course is taken from each", text, re.I):
        rule["min_per_faculty"] = 1
    return rule


def faculty_rule_sentence(page_html: str) -> str:
    section = section_by_title(page_html, "Faculty Courses")
    if section is None:
        return ""
    text = section["notes"]
    cut = text.find("Click For")
    return text[:cut].strip() if cut >= 0 else text
