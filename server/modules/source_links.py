"""Official document URL for a cited source (pure lookup over the committed data).

The answer contract cites evidence by ``source_chunk_ids`` and shows plain-language source
names. This module resolves a source identifier to the official page it was taken from, so
the UI can link the name to the underlying document:

    source_url("course_syllabus:202502:20022:0:0:82a8dfa9091cc563")
        -> "https://apps.sabanciuniv.edu/courses/syllabus/view.php?cn=300&sc=ENG&..."

Accepted identifiers: a retrieval chunk id, a ``source_document`` path as stored in the data
(``degree_requirements/CS/202401.jsonl``, ``raw/202502/20022/new_app.html``), a schedule chunk
id (``course_schedule:<term>:<crn>``) and ``course_prerequisite:<CODE>`` for the official
catalog prerequisite record. Unknown identifiers return None (the UI shows the name unlinked).

Only https URLs on sabanciuniv.edu hosts are ever returned: the URLs come from scraped data,
and a link the UI renders must not be able to point anywhere else.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from urllib.parse import urlparse

_LOCK = threading.Lock()
_INDEX: dict[str, dict[str, str]] = {}
_ALLOWED_SUFFIX = ".sabanciuniv.edu"
_URL_FIELDS = ("source_url", "rule_source_url", "pool_source_url")
_TITLE_PREFIX = "title::"


def _data_dir() -> Path:
    from modules.config import DEGREE_DATA_DIR

    return Path(DEGREE_DATA_DIR)


def is_official_url(url: object) -> bool:
    if not isinstance(url, str) or not url:
        return False
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (host == "sabanciuniv.edu" or host.endswith(_ALLOWED_SUFFIX))


def _first_url(row: dict) -> str | None:
    for field in _URL_FIELDS:
        if is_official_url(row.get(field)):
            return row[field]
    return None


def _iter_rows(path: Path):
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue


def _build(data_dir: Path) -> dict[str, str]:
    index: dict[str, str] = {}

    def add(key: object, url: str | None) -> None:
        if key and url and str(key) not in index:
            index[str(key)] = url

    files = []
    for sub in ("degree_requirements", "minors", "suggested_programs"):
        root = data_dir / sub
        if root.is_dir():
            files.extend(sorted(root.rglob("*.jsonl")))
    syllabi = data_dir / "syllabi"
    if syllabi.is_dir():
        files.extend(sorted(syllabi.glob("*.chunks.jsonl")))
    for path in files:
        for row in _iter_rows(path):
            url = _first_url(row)
            add(row.get("chunk_id"), url)
            add(row.get("source_document"), url)
            # Suggested plans cite the corpus file; its rows carry the plan PDF's URL.
            add(row.get("corpus_document"), url)
            if row.get("course_id") and str(row.get("chunk_id", "")).startswith("course_syllabus:"):
                for ref in (row.get("chunk_id"), row.get("source_document")):
                    if ref and f"{_TITLE_PREFIX}{ref}" not in index:
                        index[f"{_TITLE_PREFIX}{ref}"] = str(row["course_id"])
    if syllabi.is_dir():
        # Section-level syllabus records (``<TERM>.jsonl``) are cited directly by deterministic
        # syllabus answers; their official page is the crawled public view of that section.
        for path in sorted(syllabi.glob("2*.jsonl")):
            if path.name.endswith(".chunks.jsonl"):
                continue
            for row in _iter_rows(path):
                chunk_id = row.get("chunk_id")
                if not chunk_id:
                    continue
                url = _first_url(row)
                for source in row.get("sources") or []:
                    if url:
                        break
                    if isinstance(source, dict):
                        url = next(
                            (source[k] for k in ("final_url", "requested_url") if is_official_url(source.get(k))),
                            None,
                        )
                add(chunk_id, url)
                if row.get("course_id") and f"{_TITLE_PREFIX}{chunk_id}" not in index:
                    index[f"{_TITLE_PREFIX}{chunk_id}"] = str(row["course_id"])
    schedule = data_dir / "schedule"
    if schedule.is_dir():
        for path in sorted(schedule.glob("2*.jsonl")):
            for row in _iter_rows(path):
                add(row.get("chunk_id"), _first_url(row))
    prerequisites = data_dir / "prerequisites"
    if prerequisites.is_dir():
        for path in sorted(prerequisites.glob("2*.jsonl"), reverse=True):  # newest catalog first
            for row in _iter_rows(path):
                add(f"course_prerequisite:{row.get('course_id')}", _first_url(row))
    return index


def _index(data_dir: Path | None = None) -> dict[str, str]:
    root = Path(data_dir) if data_dir else _data_dir()
    key = str(root.resolve())
    cached = _INDEX.get(key)
    if cached is None:
        with _LOCK:
            cached = _INDEX.get(key)
            if cached is None:
                cached = _INDEX[key] = _build(root)
    return cached


def source_url(source_id: str | None, data_dir: Path | None = None) -> str | None:
    """Official URL for one source identifier, or None when it is unknown."""
    if not source_id:
        return None
    key = str(source_id).strip()
    index = _index(data_dir)
    url = index.get(key)
    if url is None and key.startswith("data/"):
        url = index.get(key[len("data/"):])
    if url is None and key.startswith("syllabi/"):
        url = index.get(key[len("syllabi/"):])
    return url if is_official_url(url) else None


def source_title(source_id: str | None, data_dir: Path | None = None) -> str | None:
    """Course code of a syllabus source (chunk id or raw page path), else None."""
    if not source_id:
        return None
    return _index(data_dir).get(f"{_TITLE_PREFIX}{str(source_id).strip()}")


def source_links(source_ids: list[str] | None, data_dir: Path | None = None) -> list[dict[str, str | None]]:
    """``[{"source_id", "url", "course_id"}]`` in input order, de-duplicated; None when unknown."""
    out: list[dict[str, str | None]] = []
    seen: set[str] = set()
    for source_id in source_ids or []:
        key = str(source_id).split(",")[0].strip()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append({
            "source_id": key,
            "url": source_url(key, data_dir),
            "course_id": source_title(key, data_dir),
        })
    return out


def reset_cache() -> None:
    with _LOCK:
        _INDEX.clear()
