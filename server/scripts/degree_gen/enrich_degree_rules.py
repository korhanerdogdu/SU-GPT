#!/usr/bin/env python3
"""Verify committed degree-requirement files against the official pages and apply fixes.

Inputs are official Sabanci pages already downloaded (untrusted HTML, parsed as text only):
  <pages_dir>/<PROGRAM>_<TERM>.html        degree-detail page
  <pages_dir>/<PROGRAM>_<TERM>_fass.html   FASS faculty-course pool page (has the Area column)

Every change is derived from a sentence or table row on those pages and is listed in the
report (``--report``). Nothing is inferred: an unparsed faculty sentence or a missing page
leaves the file untouched and is reported as ``unverified``.

Changes applied (idempotent; re-running on the patched files is a no-op):
  1. Faculty Courses rule: structured minima (min_courses, min_math_courses, min_fens_courses,
     min_fass_courses, min_sbs_courses, min_per_faculty, min_distinct_areas) on the rule row
     whose requirement_category is ``faculty_courses``.
  2. FASS faculty pool rows: ``faculty_area`` from the official Area column (needed for the
     "distributed over at least three out of eight areas" constraint).
  3. Required-course alternative rules: ``extra_courses_excluded_from_electives`` when the page
     says extra alternatives "will not be included in core, area and free elective course
     pools"; ``extra_course_category`` when it says the extra counts toward Core Electives.
  4. "CS 303 or EE 321" choice: the EE 321 required row and its choice rule when the page lists
     them and the file does not.
  5. Required-course SU minimum and required-pool membership when the page's summary table or
     required list differs from the file (the page is the binding source). A required row the
     page no longer lists becomes a ``degree_requirement_note`` (kept for its chunk id).

Usage:
  python server/scripts/degree_gen/enrich_degree_rules.py --pages ~/advisu-runtime/raw/degree \
      [--data-dir data] [--write] [--report data/degree_requirements/verification_202612.json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import official_page_parser as opp  # noqa: E402

VERIFIED_AT = "2026-12-08"
BASE_URL = "https://www.sabanciuniv.edu/en/prospective-students/degree-detail"
EXCLUDED_SENTENCE = "will not be included in core, area and free elective course pools"
FACULTY_KEYS = ("min_courses", "min_math_courses", "min_fens_courses", "min_fass_courses",
                "min_sbs_courses", "min_per_faculty", "min_distinct_areas")


def _cid(program: str, degree: str, term: str, dtype: str, cat: str, key: str) -> str:
    raw = "|".join([program, degree, term, dtype, cat, key])
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]
    return f"curriculum_requirement:{program}:{term}:{dtype}/{cat}/{key}:{digest}"


def _num(value: float) -> int | float:
    return int(value) if float(value).is_integer() else value


def _summary_required(page_text: str) -> tuple[int | None, int | None]:
    match = re.search(r"Required Courses - (\d+) (\d+|-)", page_text)
    if not match:
        return None, None
    return int(match.group(1)), (int(match.group(2)) if match.group(2).isdigit() else None)


def patch_file(path: Path, pages: Path, report: list[dict], write: bool) -> bool:
    program, term = path.parent.name, path.stem
    page_path = pages / f"{program}_{term}.html"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    profile = next((r for r in rows if r.get("document_type") == "degree_requirement_profile"), None)
    if profile is None:
        return False
    if not page_path.exists():
        report.append({"file": str(path), "status": "unverified", "reason": "official page not downloaded"})
        return False
    page_html = page_path.read_text(encoding="utf-8", errors="replace")
    page_text = opp.strip_html(page_html)
    degree = profile.get("degree_code") or ""
    page_url = (f"{BASE_URL}?SU_DEGREE.p_degree_detail?P_TERM={term}&P_PROGRAM={degree}"
                "&P_SUBMIT=&P_LANG=EN&P_LEVEL=UG")
    base = {k: profile[k] for k in (
        "data_role", "authority_level", "program", "degree_code", "program_name", "curriculum_term",
        "admit_term", "admit_term_label", "source_authority", "source_url", "source_document",
        "extracted_at", "data_version") if k in profile}
    tag = f"{profile.get('program_name')} ({degree}), admit/curriculum term {profile.get('admit_term_label')} ({term})"
    changed = False

    def log(kind: str, detail: dict) -> None:
        report.append({"file": f"{program}/{term}", "change": kind, **detail,
                       "source_url": page_url, "verified_at": VERIFIED_AT})

    # 1. Faculty Courses rule -------------------------------------------------------------
    sentence = opp.faculty_rule_sentence(page_html)
    parsed = opp.parse_faculty_rule(sentence)
    fac_rows = [r for r in rows if r.get("document_type") == "degree_requirement_rule"
                and r.get("requirement_category") == "faculty_courses"]
    if not parsed.get("min_courses"):
        log("faculty_rule_unverified", {"official_sentence": sentence[:400]})
    elif fac_rows:
        row = fac_rows[0]
        before = {k: row.get(k) for k in FACULTY_KEYS if row.get(k) is not None}
        after = {k: parsed[k] for k in FACULTY_KEYS if k in parsed}
        if before != after or row.get("rule_source_url") != page_url:
            for k in FACULTY_KEYS:
                row.pop(k, None)
            row.update(after)
            row["rule_source_url"] = page_url
            row["official_sentence"] = sentence
            row["verified_at"] = VERIFIED_AT
            changed = True
            if before != after:
                log("faculty_rule_fields", {"before": before, "after": after})
    else:
        new = dict(base, document_type="degree_requirement_rule", rule_id="faculty_courses_rule",
                   requirement_category="faculty_courses",
                   text=f"Faculty Courses requirement for {tag}: {sentence}",
                   **{k: parsed[k] for k in FACULTY_KEYS if k in parsed},
                   rule_source_url=page_url, official_sentence=sentence, verified_at=VERIFIED_AT)
        new["chunk_id"] = _cid(program, degree, term, "degree_requirement_rule", "faculty_courses",
                               "faculty_courses_rule")
        rows.append(new)
        changed = True
        log("faculty_rule_added", {"after": {k: parsed[k] for k in FACULTY_KEYS if k in parsed}})

    # 2. FASS faculty areas -----------------------------------------------------------------
    fass_page = pages / f"{program}_{term}_fass.html"
    if fass_page.exists():
        area_of = {r["course_id"]: r["area"] for r in opp.course_rows(fass_page.read_text(encoding="utf-8", errors="replace"))
                   if r.get("area")}
        missing_area = []
        for row in rows:
            if row.get("document_type") == "degree_requirement_pool_course" and \
                    row.get("requirement_category") == "faculty_courses_fass":
                area = area_of.get(opp.norm_code(row.get("course_id", "")))
                if area is None:
                    missing_area.append(row.get("course_id"))
                elif row.get("faculty_area") != area:
                    row["faculty_area"] = area
                    changed = True
        if missing_area:
            log("faculty_area_unverified", {"courses": missing_area})
    else:
        log("faculty_area_unverified", {"reason": "FASS pool page not downloaded"})

    # 3-5. Required courses -----------------------------------------------------------------
    req = opp.section_by_title(page_html, "Required Courses")
    if req is None:
        log("required_unverified", {"reason": "no Required Courses section"})
    else:
        notes = req["notes"]
        official_rows = {r["course_id"]: r for r in req["rows"]}
        pool_rows = [r for r in rows if r.get("document_type") == "degree_requirement_pool_course"
                     and r.get("requirement_category") == "required_courses"]
        file_codes = {opp.norm_code(r["course_id"]) for r in pool_rows}
        rules = [r for r in rows if r.get("document_type") == "degree_requirement_rule"
                 and r.get("requirement_category") == "required_courses"]

        for rule in rules:
            courses = rule.get("choice_courses") or (rule.get("option_a", []) + rule.get("option_b", []))
            if not courses:
                continue
            mentioned = all(re.sub(r"\s+", " ", c) in notes for c in courses)
            excluded = mentioned and EXCLUDED_SENTENCE in notes and all(c.startswith("MATH") for c in courses)
            if excluded and not rule.get("extra_courses_excluded_from_electives"):
                rule["extra_courses_excluded_from_electives"] = True
                rule["rule_source_url"] = page_url
                rule["verified_at"] = VERIFIED_AT
                changed = True
                log("choice_extras_excluded", {"rule_id": rule.get("rule_id"), "courses": courses})
            if mentioned and re.search(r"For students who take both courses.*?Core Elective", notes) and \
                    rule.get("extra_course_category") != "core_electives" and not excluded:
                rule["extra_course_category"] = "core_electives"
                rule["rule_source_url"] = page_url
                rule["verified_at"] = VERIFIED_AT
                changed = True
                log("choice_extra_to_core", {"rule_id": rule.get("rule_id"), "courses": courses})

        # "CS 303 or EE 321" is required. At most one of these courses can be taken.
        if '"CS 303 or EE 321" is required' in notes and "EE 321" in official_rows:
            if "EE 321" not in file_codes:
                off = official_rows["EE 321"]
                rows.append(dict(
                    base, document_type="degree_requirement_pool_course",
                    text=(f"For {tag}, the course EE 321 - {off['course_title']} ({_num(off['su_credits'])} SU "
                          f"credits, {_num(off['ects'])} ECTS, {off['faculty']}) belongs to the required courses "
                          "pool as the official alternative to CS 303 (\"CS 303 or EE 321\" is required)."),
                    requirement_category="required_courses", course_id="EE 321",
                    course_title=off["course_title"], su_credits=_num(off["su_credits"]),
                    ects=_num(off["ects"]), faculty=off["faculty"], rule_source_url=page_url,
                    verified_at=VERIFIED_AT,
                    chunk_id=_cid(program, degree, term, "degree_requirement_pool_course",
                                  "required_courses", "EE 321"),
                ))
                changed = True
                log("required_course_added", {"course_id": "EE 321"})
            if not any(r.get("rule_id") == "cs303_or_ee321_choice" for r in rules):
                rows.append(dict(
                    base, document_type="degree_requirement_rule", rule_id="cs303_or_ee321_choice",
                    requirement_category="required_courses", choice_courses=["CS 303", "EE 321"], max_count=1,
                    text=(f"Choice rule for {tag}: \"CS 303 or EE 321\" is required; at most one of these "
                          "courses can be taken, and either one satisfies the Required Courses entry."),
                    rule_source_url=page_url, verified_at=VERIFIED_AT,
                    chunk_id=_cid(program, degree, term, "degree_requirement_rule", "required_courses",
                                  "cs303_or_ee321_choice"),
                ))
                changed = True
                log("choice_rule_added", {"rule_id": "cs303_or_ee321_choice"})

        # Required courses present in the file but absent from the official list: the page is
        # binding. The rows are not deleted (their chunk ids are referenced by frozen benchmark
        # labels); they become explanatory notes that the audit ignores and retrieval can still
        # surface ("CS 210 is no longer an alternative to DSA 210 for this cohort").
        stale = sorted(c for c in file_codes - set(official_rows) if c not in notes)
        for code in stale:
            for row in rows:
                if row.get("document_type") == "degree_requirement_pool_course" and \
                        row.get("requirement_category") == "required_courses" and \
                        opp.norm_code(row.get("course_id", "")) == code:
                    row["document_type"] = "degree_requirement_note"
                    row["superseded_category"] = row.pop("requirement_category")
                    row["text"] = (f"For {tag}, {code} is not listed among the Required Courses on the official "
                                   f"degree page (verified {VERIFIED_AT}); it does not satisfy a required-course "
                                   "entry for this admit term.")
                    row["rule_source_url"] = page_url
                    row["verified_at"] = VERIFIED_AT
            for rule in rows:
                if rule.get("document_type") == "degree_requirement_rule" and \
                        rule.get("requirement_category") == "required_courses" and rule.get("choice_courses") and \
                        code in {opp.norm_code(c) for c in rule["choice_courses"]}:
                    others = [c for c in rule["choice_courses"] if opp.norm_code(c) != code]
                    rule["document_type"] = "degree_requirement_note"
                    rule["superseded_choice_courses"] = rule.pop("choice_courses")
                    rule.pop("max_count", None)
                    rule["text"] = (f"For {tag}, the official degree page (verified {VERIFIED_AT}) lists "
                                    f"{', '.join(others)} as required and no longer offers {code} as an alternative; "
                                    f"{code} does not replace {', '.join(others)} for this admit term.")
                    rule["rule_source_url"] = page_url
                    rule["verified_at"] = VERIFIED_AT
                    log("choice_rule_superseded", {"rule_id": rule.get("rule_id")})
            changed = True
            log("required_course_superseded", {"course_id": code})

        official_su, _official_n = _summary_required(page_text)
        cat = next((c for c in profile.get("categories", []) if c.get("category") == "required_courses"), None)
        if official_su is not None and cat is not None and cat.get("min_su_credits") != official_su:
            old = cat["min_su_credits"]
            cat["min_su_credits"] = official_su
            profile["text"] = profile["text"].replace(f"Required Courses {old} SU", f"Required Courses {official_su} SU")
            for row in rows:
                if row.get("document_type") == "degree_requirement_category_pool" and \
                        row.get("requirement_category") == "required_courses":
                    row["text"] = row["text"].replace(f"minimum {old} SU credits", f"minimum {official_su} SU credits")
                    if row.get("min_su_credits") == old:
                        row["min_su_credits"] = official_su
            changed = True
            log("required_min_su", {"before": old, "after": official_su})

        # Keep the category-pool summary row's course list in step with the pool rows.
        pool_codes = [r["course_id"] for r in rows if r.get("document_type") == "degree_requirement_pool_course"
                      and r.get("requirement_category") == "required_courses"]
        for row in rows:
            if row.get("document_type") == "degree_requirement_category_pool" and \
                    row.get("requirement_category") == "required_courses" and \
                    isinstance(row.get("course_ids"), list) and sorted(row["course_ids"]) != sorted(pool_codes):
                removed = [c for c in row["course_ids"] if c not in pool_codes]
                added = [c for c in pool_codes if c not in row["course_ids"]]
                row["course_ids"] = pool_codes
                for code in removed:
                    row["text"] = re.sub(rf",? ?{re.escape(code)} [^,.]*", "", row["text"], count=1)
                if added:
                    row["text"] = row["text"].rstrip() + " Official alternative also listed: " + ", ".join(added) + "."
                row["text"] = re.sub(r"contains \d+ courses", f"contains {len(pool_codes)} courses", row["text"])
                changed = True

    if changed and write:
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return changed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pages", required=True, type=Path)
    parser.add_argument("--data-dir", default=Path(__file__).resolve().parents[3] / "data", type=Path)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    report: list[dict] = []
    files = sorted((args.data_dir / "degree_requirements").glob("*/*.jsonl"))
    changed = [str(p) for p in files if patch_file(p, args.pages.expanduser(), report, args.write)]
    summary = {"verified_at": VERIFIED_AT, "files_checked": len(files), "files_changed": len(changed),
               "changes": report}
    if args.report:
        args.report.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"files_checked": len(files), "files_changed": len(changed),
                      "by_change": _count(report)}, indent=2))
    return 0


def _count(report: list[dict]) -> dict:
    out: dict[str, int] = {}
    for item in report:
        key = item.get("change") or item.get("status") or "?"
        out[key] = out.get(key, 0) + 1
    return out


if __name__ == "__main__":
    raise SystemExit(main())
