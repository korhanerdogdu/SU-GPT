"""Fetch official SUIS catalog pages and build the deduplicated prerequisite dataset.

Course universe: every course in any committed curriculum pool (data/degree_requirements),
the course catalog (data/course_catalog/current.jsonl) and the undergraduate (< 500) courses of
the latest official schedule snapshot. One record per course for one catalog term.

Two steps, both idempotent:
  fetch  -- download each course-detail page once into ``--raw-dir/<TERM>/<SUBJ>_<NUM>.html``
            (raw pages are untrusted and never committed; their sha256 is recorded).
  build  -- parse the cached pages (no network) into ``data/prerequisites/<TERM>.jsonl``,
            a manifest, and ``latest.json``.

Usage:
  python server/scripts/scrape_prerequisites.py --term 202601 fetch [--workers 2]
  python server/scripts/scrape_prerequisites.py --term 202601 build

Older-catalog fallback (only for courses the primary catalog does not list; never overrides a
primary record, so an empty or unparsable primary clause stays unverified):
  python server/scripts/scrape_prerequisites.py --term 202502 --fallback-for 202601 fetch
  python server/scripts/scrape_prerequisites.py --term 202502 --fallback-for 202601 build
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules import catalog_prerequisites as cpq  # noqa: E402
from modules.config import DEGREE_DATA_DIR  # noqa: E402

USER_AGENT = "adviSU-catalog-sync/1.0"
DEFAULT_RAW = Path.home() / "advisu-runtime" / "raw" / "suis"
TERM_LABELS = {"1": "Fall", "2": "Spring", "3": "Summer"}


def term_label(term: str) -> str:
    year, part = int(term[:4]), term[4:]
    season = TERM_LABELS.get(part[-1], part)
    return f"{season} {year}-{year + 1}"


def course_universe(data_dir: Path) -> list[str]:
    codes: set[str] = set()
    for path in sorted((data_dir / "degree_requirements").glob("*/*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                if row.get("document_type") == "degree_requirement_pool_course":
                    codes.add(cpq.norm_code(row["course_id"]))
    catalog = data_dir / "course_catalog" / "current.jsonl"
    if catalog.exists():
        for line in catalog.read_text(encoding="utf-8").splitlines():
            if line.strip():
                codes.add(cpq.norm_code(json.loads(line)["course_id"]))
    latest = data_dir / "schedule" / "latest.json"
    if latest.exists():
        meta = json.loads(latest.read_text(encoding="utf-8"))
        schedule = data_dir / "schedule" / str(meta.get("jsonl_file"))
        for line in schedule.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            code = cpq.norm_code(json.loads(line).get("course_id", ""))
            number = code.split(" ", 1)[-1]
            if number[:3].isdigit() and int(number[:3]) < 500:
                codes.add(code)
    return sorted(c for c in codes if " " in c)


def raw_path(raw_dir: Path, term: str, code: str) -> Path:
    subj, num = code.split(" ", 1)
    return raw_dir / term / f"{subj}_{num}.html"


def fetch(term: str, codes: list[str], raw_dir: Path, workers: int, delay: float) -> dict:
    (raw_dir / term).mkdir(parents=True, exist_ok=True)
    todo = [c for c in codes if not raw_path(raw_dir, term, c).exists()]
    failures: dict[str, str] = {}

    def one(code: str) -> None:
        url = cpq.catalog_url(term, code)
        for attempt in range(3):
            try:
                request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(request, timeout=30) as response:
                    body = response.read(4 * 1024 * 1024)
                raw_path(raw_dir, term, code).write_bytes(body)
                failures.pop(code, None)
                break
            except Exception as exc:  # network errors stay "unverified"; never guessed
                failures[code] = type(exc).__name__
                time.sleep(2 * (attempt + 1))
        time.sleep(delay)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        list(pool.map(one, todo))
    return {"requested": len(todo), "failed": failures}


def build(term: str, codes: list[str], raw_dir: Path, out_dir: Path, fallback_for: str | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    records = []
    for code in codes:
        path = raw_path(raw_dir, term, code)
        base = {
            "course_id": code,
            "catalog_term": term,
            "catalog_term_label": term_label(term),
            "curriculum_term": None,
            "program": None,
            "data_role": cpq.DATA_ROLE,
            "document_type": cpq.DOCUMENT_TYPE,
            "source_authority": cpq.SOURCE_AUTHORITY,
            "source_url": cpq.catalog_url(term, code),
        }
        if not path.exists():
            records.append({**base, "status": "unverified", "status_reason": "page_unreachable",
                            "retrieved_at": None, "source_sha256": None, "prerequisite_expression": None,
                            "prerequisite_tree": None, "prerequisite_courses": []})
            continue
        body = path.read_bytes()
        parsed = cpq.parse_course_page(body.decode("utf-8", errors="replace"))
        tree = parsed.get("prerequisite_tree")
        records.append({
            **base,
            "course_title": parsed.get("course_title"),
            "status": parsed["status"],
            "status_reason": parsed["status_reason"],
            "prerequisite_text": parsed.get("prerequisite_text"),
            "prerequisite_expression": cpq.expression_string(tree) or None,
            "prerequisite_tree": tree,
            "prerequisite_courses": cpq.tree_courses(tree),
            "min_completed_su_credits": parsed.get("min_completed_su_credits"),
            "corequisites": parsed.get("corequisites", []),
            "restrictions": parsed.get("restrictions"),
            "retrieved_at": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source_sha256": hashlib.sha256(body).hexdigest(),
        })
    records.sort(key=lambda r: r["course_id"])
    out_file = out_dir / f"{term}.jsonl"
    payload = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)
    out_file.write_text(payload, encoding="utf-8")
    counts: dict[str, int] = {}
    for record in records:
        key = f"{record['status']}:{record['status_reason'].split(':')[0]}"
        counts[key] = counts.get(key, 0) + 1
    manifest = {
        "catalog_term": term,
        "catalog_term_label": term_label(term),
        "records": len(records),
        "verified": sum(r["status"] == "verified" for r in records),
        "unverified": sum(r["status"] != "verified" for r in records),
        "by_status_reason": dict(sorted(counts.items())),
        "jsonl_file": out_file.name,
        "jsonl_sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        "source": "https://suis.sabanciuniv.edu/prod/bwckctlg.p_disp_course_detail",
        "builder": "server/scripts/scrape_prerequisites.py",
    }
    (out_dir / f"{term}.manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    latest_path = out_dir / "latest.json"
    if fallback_for:
        # An older catalog only fills courses the primary catalog does not list; latest.json keeps
        # the primary term and records this file as a fallback (newest fallback first).
        latest = json.loads(latest_path.read_text(encoding="utf-8"))
        if latest.get("catalog_term") != fallback_for:
            raise SystemExit(f"latest.json primary term is {latest.get('catalog_term')}, not {fallback_for}")
        fallbacks = [f for f in latest.get("fallback_files", []) if f["jsonl_file"] != out_file.name]
        fallbacks.append({"catalog_term": term, "jsonl_file": out_file.name, "jsonl_sha256": manifest["jsonl_sha256"]})
        latest["fallback_files"] = sorted(fallbacks, key=lambda f: f["catalog_term"], reverse=True)
        manifest["fallback_for"] = fallback_for
        (out_dir / f"{term}.manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    else:
        previous = json.loads(latest_path.read_text(encoding="utf-8")) if latest_path.exists() else {}
        latest = {"catalog_term": term, "jsonl_file": out_file.name, "manifest_file": f"{term}.manifest.json",
                  "jsonl_sha256": manifest["jsonl_sha256"]}
        if previous.get("catalog_term") == term and previous.get("fallback_files"):
            latest["fallback_files"] = previous["fallback_files"]
    latest_path.write_text(json.dumps(latest, indent=2) + "\n", encoding="utf-8")
    return manifest


def missing_from_catalog(out_dir: Path, term: str) -> list[str]:
    """Courses the given catalog term does not list (candidates for an older-catalog fallback)."""
    path = out_dir / f"{term}.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [r["course_id"] for r in rows if r.get("status_reason") == "course_not_in_catalog_for_term"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--term", required=True)
    parser.add_argument("--data-dir", type=Path, default=Path(DEGREE_DATA_DIR))
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--delay", type=float, default=0.5)
    parser.add_argument("step", choices=("fetch", "build"))
    parser.add_argument("--fallback-for", default=None,
                        help="primary catalog term; restrict to courses it does not list and record this "
                             "term as a fallback in latest.json")
    args = parser.parse_args()
    codes = course_universe(args.data_dir)
    if args.fallback_for:
        codes = missing_from_catalog(args.data_dir / "prerequisites", args.fallback_for)
    if args.step == "fetch":
        print(json.dumps({"courses": len(codes), **fetch(args.term, codes, args.raw_dir, args.workers, args.delay)}))
    else:
        print(json.dumps(build(args.term, codes, args.raw_dir, args.data_dir / "prerequisites",
                                    fallback_for=args.fallback_for), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
