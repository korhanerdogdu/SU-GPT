"""Official course prerequisites from the public SUIS catalog (parse, store, evaluate).

Source: the Banner course-detail page of the public SUIS catalog,
``https://suis.sabanciuniv.edu/prod/bwckctlg.p_disp_course_detail?cat_term_in=<TERM>&subj_code_in=<SUBJ>&crse_numb_in=<NUM>``.
``cat_term_in`` is the academic term whose catalog entry is shown; it is stored as
``catalog_term`` and is deliberately a different field from a student's curriculum (entry)
term. The registration rule is a course-catalog fact, not a curriculum fact, so records carry
``program: null`` unless a source is program-specific.

Policy (fail-closed, CLAUDE.md section 1):
  * ``verified``   -- the page was fetched and every prerequisite clause was parsed.
  * ``unverified`` -- unreachable page, "No course to display", an empty or unparsable
    prerequisite clause, or ambiguous and/or precedence. An unverified record never means
    "no prerequisite"; the planner keeps treating such a course as unknown.

The dataset lives in ``data/prerequisites/<TERM>.jsonl`` with ``latest.json`` naming the file
the planner reads. Parsing is pure and deterministic; the scraper only adds fetching.
"""

from __future__ import annotations

import html as htmllib
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA_ROLE = "course_prerequisite"
DOCUMENT_TYPE = "suis_course_catalog_entry"
SOURCE_AUTHORITY = "Sabanci University (SUIS public course catalog)"
CATALOG_URL = ("https://suis.sabanciuniv.edu/prod/bwckctlg.p_disp_course_detail?"
               "cat_term_in={term}&subj_code_in={subj}&crse_numb_in={num}")

_LABEL = re.compile(r'<SPAN class="fieldlabeltext">\s*([^<:]+?)\s*:\s*</SPAN>', re.I)
_ATOM = re.compile(
    r"(?:(?P<level>Undergraduate|Graduate|Masters|Doctorate|Undeclared)\s+level\s+)?"
    r"(?P<subj>[A-Z]{2,5})\s+(?P<num>[0-9]{3,5}[A-Z]?)"
    r"(?:\s+Minimum Grade of\s+(?P<grade>[A-Z][+-]?|S|P))?"
    r"(?P<concurrent>\s+\[?May be taken concurrently\.?\]?)?"
)


def norm_code(code: str) -> str:
    cleaned = re.sub(r"\s+", "", code or "").upper()
    match = re.match(r"^([A-Z]+)(\d.*)$", cleaned)
    return f"{match.group(1)} {match.group(2)}" if match else cleaned


def catalog_url(term: str, code: str) -> str:
    subj, num = norm_code(code).split(" ", 1)
    return CATALOG_URL.format(term=term, subj=subj, num=num)


def _text(fragment: str) -> str:
    fragment = re.sub(r"<script.*?</script>|<style.*?</style>", " ", fragment, flags=re.S | re.I)
    text = htmllib.unescape(re.sub(r"<[^>]+>", " ", fragment))
    return re.sub(r"\s+", " ", text).strip()


def page_sections(page_html: str) -> dict[str, str]:
    """``{label: text}`` for every labelled field of a course-detail page."""
    parts = _LABEL.split(page_html)
    out: dict[str, str] = {}
    for index in range(1, len(parts), 2):
        body = parts[index + 1]
        body = re.split(r"</TD>", body, maxsplit=1, flags=re.I)[0]
        out[parts[index].strip()] = _text(body)
    return out


def page_title(page_html: str) -> str | None:
    match = re.search(r'<td CLASS="nttitle"[^>]*>(.*?)</td>', page_html, re.I | re.S)
    if not match:
        return None
    title = _text(match.group(1))
    return title.split(" - ", 1)[1].strip() if " - " in title else title


# ---- expression parsing ------------------------------------------------------------------

class ParseError(ValueError):
    pass


def _tokenize(text: str) -> list[Any]:
    tokens: list[Any] = []
    pos = 0
    text = text.strip()
    while pos < len(text):
        if text[pos].isspace():
            pos += 1
            continue
        if text[pos] in "()":
            tokens.append(text[pos])
            pos += 1
            continue
        word = re.match(r"(and|or)\b", text[pos:], re.I)
        if word:
            tokens.append(word.group(1).lower())
            pos += len(word.group(0))
            continue
        atom = _ATOM.match(text, pos)
        if atom and atom.group("subj") and atom.end() > pos:
            tokens.append({
                "course": f"{atom.group('subj')} {atom.group('num')}",
                "level": atom.group("level"),
                "min_grade": atom.group("grade"),
                "concurrent": bool(atom.group("concurrent")),
            })
            pos = atom.end()
            continue
        raise ParseError(f"unparsed clause near: {text[pos:pos + 60]!r}")
    return tokens


def parse_expression(text: str) -> dict | None:
    """Prerequisite clause -> tree of ``{"op": "and"|"or", "args": [...]}`` / atom dicts.

    Mixed and/or at one parenthesis level is rejected (ambiguous precedence) rather than
    resolved by an assumed operator precedence.
    """
    tokens = _tokenize(text)
    if not tokens:
        return None
    position = 0

    def group() -> Any:
        nonlocal position
        items: list[Any] = []
        ops: set[str] = set()
        expect_operand = True
        while position < len(tokens):
            token = tokens[position]
            if token == ")":
                break
            position += 1
            if expect_operand:
                if token == "(":
                    items.append(group())
                    if position >= len(tokens) or tokens[position] != ")":
                        raise ParseError("unbalanced parenthesis")
                    position += 1
                elif isinstance(token, dict):
                    items.append(token)
                else:
                    raise ParseError(f"operator where an operand was expected: {token}")
                expect_operand = False
            else:
                if token not in ("and", "or"):
                    raise ParseError(f"operand where an operator was expected: {token}")
                ops.add(token)
                expect_operand = True
        if expect_operand:
            raise ParseError("dangling operator")
        if len(ops) > 1:
            raise ParseError("mixed and/or without parentheses")
        if len(items) == 1:
            return items[0]
        return {"op": ops.pop(), "args": items}

    tree = group()
    if position != len(tokens):
        raise ParseError("unbalanced parenthesis")
    return tree


def expression_string(tree: Any, top: bool = True) -> str:
    if tree is None:
        return ""
    if isinstance(tree, dict) and "course" in tree:
        return tree["course"]
    inner = f" {tree['op']} ".join(expression_string(arg, False) for arg in tree["args"])
    return inner if top else f"({inner})"


def tree_courses(tree: Any) -> list[str]:
    if tree is None:
        return []
    if "course" in tree:
        return [tree["course"]]
    return list(dict.fromkeys(c for arg in tree["args"] for c in tree_courses(arg)))


def parse_course_page(page_html: str) -> dict:
    """Structured catalog facts from one course-detail page (status included)."""
    if "No course to display" in page_html or 'CLASS="nttitle"' not in page_html.replace("class=", "CLASS="):
        return {"status": "unverified", "status_reason": "course_not_in_catalog_for_term"}
    sections = page_sections(page_html)
    record: dict[str, Any] = {"course_title": page_title(page_html)}
    restrictions = sections.get("Restrictions", "")
    classes = re.search(r"Classifications:\s*(.*?)(?:Must be|$)", restrictions)
    record["restrictions"] = {
        "text": restrictions or None,
        "classifications": classes.group(1).split() if classes else [],
    }
    record["corequisites"] = re.findall(r"[A-Z]{2,5} \d{3,5}[A-Z]?", sections.get("Corequisites", ""))
    general = sections.get("General Requirements", "")
    credits = re.search(r"([0-9]+(?:\.[0-9]+)?) credits", general)
    record["min_completed_su_credits"] = int(float(credits.group(1))) if credits else None
    record["general_requirements_text"] = general or None

    raw = sections.get("Prerequisites")
    record["prerequisite_text"] = raw
    if raw is None:
        record.update(status="verified", status_reason="no_prerequisite_section", prerequisite_tree=None)
        return record
    clause = re.sub(r"\b[A-Z]{2,5} \d{3,5}[A-Z]?>\s*Pre-?requi?s?i?te\b", "", raw).strip()
    if not clause:
        if raw.strip() and raw.strip() != clause:
            # "SPS 303>Pre-requiste": a placeholder pointing at the General Requirements block.
            if record["min_completed_su_credits"] is not None:
                record.update(status="verified", status_reason="credit_threshold_only", prerequisite_tree=None)
                return record
        record.update(status="unverified", status_reason="empty_prerequisite_clause", prerequisite_tree=None)
        return record
    try:
        tree = parse_expression(clause)
    except ParseError as exc:
        record.update(status="unverified", status_reason=f"unparsed: {exc}", prerequisite_tree=None)
        return record
    record.update(status="verified", status_reason="parsed", prerequisite_tree=tree)
    return record


# ---- evaluation ----------------------------------------------------------------------------

def _key(code: str) -> str:
    return re.sub(r"\s+", "", code or "").upper()


def evaluate(tree: Any, completed: set[str]) -> bool:
    """``completed`` holds normalized codes without spaces (planner convention, e.g. CS204)."""
    if tree is None:
        return True
    if "course" in tree:
        return _key(tree["course"]) in completed
    results = [evaluate(arg, completed) for arg in tree["args"]]
    return all(results) if tree["op"] == "and" else any(results)


def missing_clauses(tree: Any, completed: set[str]) -> list[str]:
    """Human-readable unmet clauses: an unmet OR is one clause ("MATH 201 or MATH 212")."""
    if tree is None or evaluate(tree, completed):
        return []
    if "course" in tree:
        return [tree["course"]]
    if tree["op"] == "or":
        return [expression_string(tree)]
    return [clause for arg in tree["args"] for clause in missing_clauses(arg, completed)]


def _default_dir() -> Path:
    from modules.config import DEGREE_DATA_DIR

    return Path(DEGREE_DATA_DIR) / "prerequisites"


@lru_cache(maxsize=4)
def load_prerequisites(data_dir: str | None = None) -> dict[str, dict]:
    """``{CODE_WITHOUT_SPACE: record}`` for the dataset ``latest.json`` names (empty if absent)."""
    root = Path(data_dir) if data_dir else _default_dir()
    latest = root / "latest.json"
    if not latest.exists():
        return {}
    meta = json.loads(latest.read_text(encoding="utf-8"))
    path = root / str(meta.get("jsonl_file") or "")
    if not path.is_file():
        return {}
    out: dict[str, dict] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            out[_key(row["course_id"])] = row
    # Older catalogs fill ONLY courses the primary catalog does not list. The record keeps its own
    # catalog_term, so callers can say which catalog the rule comes from.
    for fallback in meta.get("fallback_files") or []:
        fpath = root / str(fallback.get("jsonl_file") or "")
        if not fpath.is_file():
            continue
        for line in fpath.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            key = _key(row["course_id"])
            current = out.get(key)
            if current is None or (current.get("status_reason") == "course_not_in_catalog_for_term"
                                   and row.get("status") == "verified"):
                out[key] = row
    return out


def verified_record(code: str, data_dir: str | None = None) -> dict | None:
    record = load_prerequisites(data_dir).get(_key(code))
    return record if record and record.get("status") == "verified" else None


def record_for(code: str, data_dir: str | None = None) -> dict | None:
    return load_prerequisites(data_dir).get(_key(code))
