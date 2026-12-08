from __future__ import annotations

"""
Deterministic degree-audit engine (roadmap section 14).

The audit arithmetic is computed HERE, in normal code, from the exact official
requirement file (data/degree_requirements/<PROGRAM>/<CURRICULUM_TERM>.jsonl) plus the
student's completed courses. The LLM only *explains* the returned object; it never
invents the numbers.

This is an SU-credit category audit (university / required / single-choice categories / core /
area / free) with greedy overflow (extra core -> area -> free), official alternative-course
rules resolved once (an unmet "MATH 201 or MATH 212" is one missing requirement), the Faculty
Courses count rule (min courses, MATH-coded, per-faculty and distinct-area minima), and the
Engineering / Basic-Science ECTS minima from the course catalog.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

from modules import pipeline_progress
from modules.config import DEGREE_DATA_DIR


@lru_cache(maxsize=4)
def _course_credit_catalog(data_dir: str) -> dict:
    """course_id -> {engineering_ects, basic_science_ects, su_credits} from course_catalog/current.jsonl."""
    path = Path(data_dir) / "course_catalog" / "current.jsonl"
    catalog: dict[str, dict] = {}
    if path.exists():
        for line in path.open(encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            catalog[_norm(row.get("course_id", ""))] = {
                "engineering_ects": row.get("engineering_ects"),
                "basic_science_ects": row.get("basic_science_ects"),
                "su_credits": row.get("su_credits"),
            }
    return catalog

# Highest-priority first. A completed course is allocated to the most specific category
# whose pool contains it and still needs credits; leftovers overflow down the elective chain.
_UNIVERSITY_CATS = ("university_courses_mandatory", "university_courses_hum_pool")
_BASE_ELECTIVE_CHAIN = ("core_electives", "area_electives", "free_electives")


def _elective_chain(model: dict) -> tuple[str, ...]:
    """Return every independently enforced core pool before area/free overflow.

    Most programs publish a single ``core_electives`` minimum. PSIR publishes two
    independent minima (Political Science and International Relations); collapsing them
    into one 24-SU bucket would incorrectly let one subject area satisfy the other. Keep
    every ``core_electives_*`` category separate, then apply the documented overflow into
    area and free electives.
    """
    categories = set(model.get("category_min", {})) | set(model.get("pools", {}))
    split_core = sorted(
        category for category in categories if category.startswith("core_electives_")
    )
    core = ["core_electives"] if "core_electives" in categories else []
    return tuple([*core, *split_core, "area_electives", "free_electives"])


def _norm(code: str) -> str:
    """Normalize 'cs455' / 'CS  455' -> 'CS 455'."""
    cleaned = re.sub(r"\s+", "", (code or "")).upper()
    m = re.match(r"^([A-Z]+)(\d.+)$", cleaned)
    return f"{m.group(1)} {m.group(2)}" if m else cleaned


def requirement_path(program: str, curriculum_term: str, data_dir: str | Path | None = None) -> Path:
    root = Path(data_dir or DEGREE_DATA_DIR)
    return root / "degree_requirements" / str(program).strip().upper() / f"{str(curriculum_term).strip()}.jsonl"


def _choice_from_rule(row: dict) -> dict | None:
    """One official alternative-course rule as ``{options: [[codes]], ...}``, or None.

    Two shapes exist in the official data: ``choice_courses`` (pick ``max_count`` of the listed
    single courses, e.g. MATH 201 or MATH 212) and ``option_a``/``option_b`` (a single course OR a
    pair, e.g. MATH 212 or both MATH 201 and MATH 202). Both become a list of options; the
    requirement is met when ``max_count`` options are fully completed.
    """
    if row.get("choice_courses"):
        options = [[_norm(c)] for c in row["choice_courses"]]
    elif row.get("option_a") and row.get("option_b"):
        options = [[_norm(c) for c in row["option_a"]], [_norm(c) for c in row["option_b"]]]
    else:
        return None
    return {
        "rule_id": row.get("rule_id"),
        "courses": list(dict.fromkeys(c for option in options for c in option)),
        "options": options,
        "max_count": int(row.get("max_count", 1)),
        # Official wording: "If more courses are completed than needed, the additional courses
        # will not be included in core, area and free elective course pools."
        "extras_excluded": bool(row.get("extra_courses_excluded_from_electives")),
        # IE 2022/2023: "For students who take both courses, CS 201 is counted towards Core
        # Elective course requirements" -- the extra is then an ordinary elective candidate.
        "extra_course_category": row.get("extra_course_category"),
    }


def load_requirements(program: str, curriculum_term: str, data_dir: str | Path | None = None) -> dict | None:
    """Parse one official requirement file into a compact model, or None if missing."""
    path = requirement_path(program, curriculum_term, data_dir)
    if not path.exists():
        return None

    profile: dict = {}
    pools: dict[str, list[str]] = {}       # requirement_category -> [course_id]
    su_of: dict[str, int] = {}             # course_id -> su_credits
    title_of: dict[str, str] = {}
    category_min: dict[str, dict] = {}     # category -> {min_su, min_courses}
    choices: list[dict] = []               # see _choice_from_rule
    excluded: set[str] = set()             # courses the curriculum places in no pool at all
    faculty_rule: dict = {}
    faculty_area: dict[str, str] = {}      # FASS faculty course -> official area label

    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            dtype = row.get("document_type", "")
            if dtype == "degree_requirement_profile":
                profile = row
                for c in row.get("categories", []):
                    category_min[c["category"]] = {
                        "min_su": c.get("min_su_credits"),
                        "min_courses": c.get("min_courses"),
                        "min_ects": c.get("min_ects"),
                    }
            elif dtype == "degree_requirement_pool_course":
                cat = row.get("requirement_category", "")
                code = _norm(row.get("course_id", ""))
                pools.setdefault(cat, []).append(code)
                if row.get("su_credits") is not None:
                    su_of[code] = int(row["su_credits"])
                if row.get("course_title"):
                    title_of[code] = row["course_title"]
                if cat == "faculty_courses_fass" and row.get("faculty_area"):
                    faculty_area[code] = str(row["faculty_area"])
            elif dtype == "degree_requirement_rule":
                choice = _choice_from_rule(row)
                if choice is not None:
                    choices.append(choice)
                if row.get("excluded_courses"):
                    excluded.update(_norm(c) for c in row["excluded_courses"])
                if row.get("requirement_category") == "faculty_courses":
                    faculty_rule = {
                        key: row[key] for key in row
                        if key.startswith("min_") and isinstance(row[key], int)
                    }
                    faculty_rule["source_url"] = row.get("rule_source_url") or row.get("source_url")

    if excluded:
        pools = {cat: [c for c in codes if c not in excluded] for cat, codes in pools.items()}

    return {
        "program": profile.get("program", str(program).upper()),
        "degree_code": profile.get("degree_code"),
        "program_name": profile.get("program_name"),
        "curriculum_term": profile.get("curriculum_term", str(curriculum_term)),
        "total_min_su_credits": profile.get("total_min_su_credits"),
        "total_min_ects": profile.get("total_min_ects"),
        "category_min": category_min,
        "pools": {cat: list(dict.fromkeys(codes)) for cat, codes in pools.items()},
        "su_of": su_of,
        "title_of": title_of,
        "choices": choices,
        "excluded": sorted(excluded),
        "faculty_rule": faculty_rule,
        "faculty_area": faculty_area,
    }


FACULTY_POOLS = {
    "FENS": "faculty_courses_fens",
    "FASS": "faculty_courses_fass",
    "SBS": "faculty_courses_sbs",
}


def faculty_courses_requirement(model: dict, completed: list[str]) -> dict | None:
    """Evaluate the official Faculty Courses rule (a course-count rule, not an SU category).

    Faculty courses "may be taken while fulfilling the other degree requirements", so a course
    counts here *and* in its SU category. All published constraints are lower bounds on subsets
    of the completed faculty-pool courses, so they are checked on the full completed set:
    if every count reaches its minimum, a qualifying selection exists. Returns None when the
    curriculum file carries no faculty rule; a constraint whose data is missing (e.g. a FASS
    course without its official area) makes the result ``partial`` instead of guessing.
    """
    rule = model.get("faculty_rule") or {}
    min_courses = rule.get("min_courses") or (model["category_min"].get("faculty_courses") or {}).get("min_courses")
    if not min_courses:
        return None
    pools = model.get("pools", {})
    by_faculty = {
        faculty: [c for c in completed if c in set(pools.get(cat, []))]
        for faculty, cat in FACULTY_POOLS.items()
    }
    counted = list(dict.fromkeys(c for codes in by_faculty.values() for c in codes))
    constraints: list[dict] = []

    def add(name: str, required: int, done: int | None, courses: list[str] | None = None) -> None:
        constraints.append({
            "constraint": name,
            "required": required,
            "completed": done,
            "met": None if done is None else done >= required,
            "courses": courses or [],
        })

    add("min_courses", int(min_courses), len(counted), counted)
    if rule.get("min_math_courses"):
        math = [c for c in counted if c.startswith("MATH ")]
        add("min_math_courses", rule["min_math_courses"], len(math), math)
    for faculty, key in (("FENS", "min_fens_courses"), ("FASS", "min_fass_courses"), ("SBS", "min_sbs_courses")):
        if rule.get(key):
            add(key, rule[key], len(by_faculty[faculty]), by_faculty[faculty])
    if rule.get("min_per_faculty"):
        for faculty in ("FASS", "FENS", "SBS"):
            add(f"min_{faculty.lower()}_courses", rule["min_per_faculty"], len(by_faculty[faculty]),
                by_faculty[faculty])
    if rule.get("min_distinct_areas"):
        areas: set[str] = set()
        unknown = [c for c in by_faculty["FASS"] if c not in model.get("faculty_area", {})]
        areas.update(model["faculty_area"][c] for c in by_faculty["FASS"] if c in model.get("faculty_area", {}))
        if by_faculty["FENS"]:
            areas.add("FENS")
        if by_faculty["SBS"]:
            areas.add("SBS")
        add("min_distinct_areas", rule["min_distinct_areas"], None if unknown else len(areas), sorted(areas))

    met_flags = [c["met"] for c in constraints]
    if any(flag is False for flag in met_flags):
        status = "incomplete"
    elif any(flag is None for flag in met_flags):
        status = "partial"
    else:
        status = "complete"
    return {
        "category": "faculty_courses",
        "required_courses": int(min_courses),
        "completed_courses": counted,
        "completed_count": len(counted),
        "remaining_courses": max(int(min_courses) - len(counted), 0),
        "constraints": constraints,
        "status": status,
        "source_url": rule.get("source_url"),
        "note": "Faculty courses also count toward their own SU category.",
    }


_NON_POOL_CATEGORIES = {"engineering", "basic_science", "faculty_courses", "university_courses"}


def _choice_categories(model: dict, elective_chain: tuple[str, ...]) -> list[str]:
    """Official categories with their own pool beyond university/required/electives/faculty."""
    known = set(_UNIVERSITY_CATS) | set(elective_chain) | {"required_courses"} | _NON_POOL_CATEGORIES
    return [
        cat for cat in model.get("category_min", {})
        if cat not in known and not cat.startswith("faculty_courses") and model["pools"].get(cat)
    ]


def _choice_label(choice: dict) -> str:
    return " / ".join(" + ".join(option) for option in choice["options"])


def _allocate_choices(model: dict, completed: list[str], required_pool: set[str]) -> dict:
    """Resolve every required-course alternative rule once (single source of truth).

    Returns the courses that count toward Required Courses, the extra alternatives that count
    nowhere (official "not included in core, area and free elective pools"), the extras that
    stay ordinary elective candidates, and one missing entry per unmet rule -- so an unmet
    "MATH 201 or MATH 212" rule is ONE missing requirement, never two.
    """
    position = {code: index for index, code in enumerate(completed)}
    completed_set = set(completed)
    counted: list[str] = []
    not_counted: list[str] = []
    released: list[str] = []
    missing: list[dict] = []
    grouped: set[str] = set()
    for choice in model.get("choices", []):
        if not (set(choice["courses"]) & required_pool):
            continue
        grouped.update(choice["courses"])
        done_options = [opt for opt in choice["options"] if all(c in completed_set for c in opt)]
        # Deterministic: the option completed first (by course-history order) is the one counted.
        done_options.sort(key=lambda opt: max(position[c] for c in opt))
        chosen = done_options[: choice["max_count"]]
        chosen_codes = {c for opt in chosen for c in opt}
        if len(chosen) < choice["max_count"]:
            # Unmet: keep partial progress toward the closest option in Required Courses.
            partial = sorted(
                (opt for opt in choice["options"] if opt not in chosen),
                key=lambda opt: (-sum(c in completed_set for c in opt), choice["options"].index(opt)),
            )
            closest = partial[0] if partial else []
            progress = [c for c in closest if c in completed_set]
            chosen_codes |= set(progress)
            missing.append({
                "rule_id": choice.get("rule_id"),
                "label": _choice_label(choice),
                "options": choice["options"],
                # Only a started option narrows what is still needed (EE: MATH 201 done ->
                # MATH 202). With no progress every option is open; see ``options``.
                "still_needed": [c for c in closest if c not in completed_set] if progress else [],
            })
        counted.extend(c for c in completed if c in chosen_codes)
        for code in completed:
            if code in choice["courses"] and code not in chosen_codes:
                (not_counted if choice["extras_excluded"] else released).append(code)
    return {
        "counted": list(dict.fromkeys(counted)),
        "not_counted": list(dict.fromkeys(not_counted)),
        "released": list(dict.fromkeys(released)),
        "missing": missing,
        "grouped": grouped,
    }


def audit(program: str, curriculum_term: str, completed_codes: list[str],
          data_dir: str | Path | None = None) -> dict:
    """Return a structured degree-audit object (authoritative arithmetic in code)."""
    pipeline_progress.stage(pipeline_progress.CREDITS)
    model = load_requirements(program, curriculum_term, data_dir)
    if model is None:
        return {
            "status": "unavailable",
            "reliability": "unavailable",
            "program": str(program).upper(),
            "curriculum_term": str(curriculum_term),
            "message": (
                f"Official degree requirement data for {str(program).upper()} curriculum "
                f"{curriculum_term} is not available; a reliable audit cannot be produced."
            ),
        }

    su_of = model["su_of"]
    pools = model["pools"]
    completed = list(dict.fromkeys(_norm(c) for c in completed_codes if c))
    completed_set = set(completed)

    def pool_set(cat: str) -> set[str]:
        return set(pools.get(cat, []))

    university_pool = set().union(*(pool_set(c) for c in _UNIVERSITY_CATS)) if any(
        c in pools for c in _UNIVERSITY_CATS) else set()
    required_pool = pool_set("required_courses")
    elective_chain = _elective_chain(model)

    catalog = _course_credit_catalog(str(data_dir or DEGREE_DATA_DIR))

    def su(code: str) -> int:
        if code in su_of:
            return int(su_of[code])
        # Not in this curriculum term's pool file (e.g. an elective offered outside the scraped
        # pools). Fall back to the general course catalog before guessing, so a course with a
        # real (possibly zero) credit value — like a 0-SU civic-involvement course — never gets
        # counted as a generic 3 SU by default.
        catalog_credits = catalog.get(code, {}).get("su_credits")
        if catalog_credits is not None:
            return int(catalog_credits)
        return 3

    warnings: list[str] = []
    used: set[str] = set()

    # Courses the curriculum counts nowhere: extra alternatives of an official choice rule and
    # courses an official rule removes from every pool (e.g. MATH 201/202 for 2025+ admits).
    choice_alloc = _allocate_choices(model, completed, required_pool)
    not_counted = list(dict.fromkeys(
        choice_alloc["not_counted"] + [c for c in completed if c in set(model.get("excluded", []))]
    ))
    used.update(not_counted)

    # ---- University + Required (specific, must-have categories) --------------------
    def fixed_category(cat: str, pool: set[str]) -> dict:
        min_su = (model["category_min"].get(cat) or {}).get("min_su")
        done = [c for c in completed if c in pool and c not in used]
        for c in done:
            used.add(c)
        completed_su = sum(su(c) for c in done)
        return {
            "category": cat,
            "required_su_credits": min_su,
            "completed_su_credits": completed_su,
            "remaining_su_credits": max((min_su or 0) - completed_su, 0) if min_su is not None else None,
            "completed_courses": done,
        }

    uni = fixed_category("university_courses", university_pool)
    req_min = (model["category_min"].get("required_courses") or {}).get("min_su")
    grouped = choice_alloc["grouped"]
    counted_choice = set(choice_alloc["counted"])
    req_done = [
        c for c in completed
        if c in required_pool and c not in used and (c not in grouped or c in counted_choice)
    ]
    for c in req_done:
        used.add(c)
    req_completed_su = sum(su(c) for c in req_done)
    missing_required: list[str] = []      # one entry per unmet requirement (display labels)
    missing_codes: list[str] = []         # every course code still needed
    for code in sorted(required_pool - grouped):
        if code not in completed_set:
            missing_required.append(code)
            missing_codes.append(code)
    for entry in choice_alloc["missing"]:
        missing_required.append(entry["label"])
        missing_codes.extend(entry["still_needed"])
    required = {
        "category": "required_courses",
        "required_su_credits": req_min,
        "completed_su_credits": req_completed_su,
        "remaining_su_credits": max((req_min or 0) - req_completed_su, 0) if req_min is not None else None,
        "completed_courses": req_done,
        "missing_required_courses": missing_required,
    }

    # ---- Single-choice categories (ECON Mathematics Requirement, PSY Philosophy) ---
    # Separate official categories with their own pool and minimum ("1 course from the pool
    # below"). Courses beyond the minimum are not claimed here and stay elective candidates.
    choice_categories: list[dict] = []
    for cat in _choice_categories(model, elective_chain):
        limits = model["category_min"].get(cat) or {}
        pool = pool_set(cat)
        done: list[str] = []
        for c in completed:
            if c in pool and c not in used:
                if limits.get("min_courses") and len(done) >= int(limits["min_courses"]):
                    break
                if not limits.get("min_courses") and limits.get("min_su") is not None and \
                        sum(su(x) for x in done) >= int(limits["min_su"]):
                    break
                done.append(c)
                used.add(c)
        min_su = limits.get("min_su")
        completed_su = sum(su(c) for c in done)
        entry = {
            "category": cat,
            "required_su_credits": min_su,
            "completed_su_credits": completed_su,
            "remaining_su_credits": max((min_su or 0) - completed_su, 0) if min_su is not None else None,
            "completed_courses": done,
        }
        if limits.get("min_courses"):
            entry["required_courses"] = int(limits["min_courses"])
            entry["remaining_courses"] = max(int(limits["min_courses"]) - len(done), 0)
            if entry["remaining_courses"]:
                entry["choose_from"] = sorted(pool - completed_set)
        choice_categories.append(entry)

    # ---- Electives with greedy overflow (core -> area -> free) ---------------------
    elective_result = {}
    for cat in elective_chain:
        elective_result[cat] = {
            "category": cat,
            "required_su_credits": (model["category_min"].get(cat) or {}).get("min_su"),
            "completed_su_credits": 0,
            "completed_courses": [],
        }
    chain_pools = {cat: pool_set(cat) for cat in elective_chain}
    for c in completed:
        if c in used:
            continue
        for cat in elective_chain:
            need = elective_result[cat]["required_su_credits"]
            # Free electives are the true catch-all: any completed course not claimed by a more
            # specific category counts here, not just ones the scraped free-electives pool happens
            # to enumerate. A closed list under-counts real courses (e.g. an overflow course that
            # only appears in the area-electives pool once that pool is already full) and produces
            # exactly the "extra credits with no home" mismatch this fixes.
            eligible = c in chain_pools[cat] or cat == "free_electives"
            if eligible and (need is None or elective_result[cat]["completed_su_credits"] < need):
                elective_result[cat]["completed_su_credits"] += su(c)
                elective_result[cat]["completed_courses"].append(c)
                used.add(c)
                break
    for cat in elective_chain:
        need = elective_result[cat]["required_su_credits"]
        elective_result[cat]["remaining_su_credits"] = (
            max((need or 0) - elective_result[cat]["completed_su_credits"], 0) if need is not None else None
        )

    categories = [uni, required, *choice_categories, *(elective_result[c] for c in elective_chain)]
    total_completed = sum(su(c) for c in completed if c not in set(not_counted))
    total_min = model["total_min_su_credits"]
    unused = [c for c in completed if c not in used]
    if unused:
        warnings.append("Some completed courses did not map to a requirement category: " + ", ".join(unused))
    if not_counted:
        warnings.append(
            "Not counted toward any requirement under the official curriculum rules: " + ", ".join(not_counted)
        )

    faculty = faculty_courses_requirement(model, completed)

    # Engineering / Basic-Science ECTS requirements, from the course catalog (roadmap section 14).
    catalog_has_credits = any(v.get("engineering_ects") is not None for v in catalog.values())
    ects_requirements = []
    if catalog_has_credits:
        for cat_key, field in (("engineering", "engineering_ects"), ("basic_science", "basic_science_ects")):
            min_ects = (model["category_min"].get(cat_key) or {}).get("min_ects")
            if min_ects is None:
                continue
            done = sum(catalog.get(c, {}).get(field) or 0 for c in completed)
            ects_requirements.append({
                "category": cat_key,
                "required_ects": min_ects,
                "completed_ects": round(done, 1),
                "remaining_ects": round(max(min_ects - done, 0), 1),
            })

    incomplete = bool(missing_required) or any(
        (cat.get("remaining_su_credits") or 0) > 0 or (cat.get("remaining_courses") or 0) > 0
        for cat in categories
    ) or any((e.get("remaining_ects") or 0) > 0 for e in ects_requirements) or (
        faculty is not None and faculty["status"] == "incomplete"
    )
    return {
        "status": "incomplete" if incomplete else "complete",
        "reliability": "authoritative",
        "program": model["program"],
        "degree_code": model["degree_code"],
        "program_name": model["program_name"],
        "curriculum_term": model["curriculum_term"],
        "total_min_su_credits": total_min,
        "completed_su_credits": total_completed,
        "remaining_su_credits": max((total_min or 0) - total_completed, 0) if total_min is not None else None,
        "categories": categories,
        "ects_requirements": ects_requirements,
        "faculty_courses": faculty,
        "missing_required_courses": missing_required,
        "missing_required_count": len(missing_required),
        "missing_required_groups": choice_alloc["missing"],
        # Codes that are individually still needed (non-choice required courses and the rest of a
        # started choice option). Unstarted choice rules are listed only in the groups above.
        "missing_required_course_codes": list(dict.fromkeys(missing_codes)),
        "not_counted_courses": not_counted,
        "engineering_basic_science": "computed" if catalog_has_credits else "not_computed (per-course ECTS not yet scraped)",
        "warnings": warnings,
    }
