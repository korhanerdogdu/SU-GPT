from __future__ import annotations

"""Intent-v2 labelled dataset: label set, guidelines, family-level split, freeze and loading.

Source of truth: ``data/benchmark/intent_v2/source_families.jsonl``. One line is one
*paraphrase family* -- a single underlying request written several ways (Turkish, English,
mixed, ASCII-folded, typo, inflected, short follow-up). Splitting by family keeps paraphrases of
the same request out of different splits, which is the leakage a per-utterance split would hide.

Utterance encoding inside a family: ``"<lang>[:<tags>]|<text>"`` where lang is tr/en/mx and tags
are single letters (see ``PHENOMENA``).

Commands::

    .venv/bin/python server/evaluation/intent_v2_dataset.py --build   # flatten + split + freeze
    .venv/bin/python server/evaluation/intent_v2_dataset.py --verify  # digest check only
"""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data" / "benchmark" / "intent_v2"
SOURCE_PATH = DATA_DIR / "source_families.jsonl"
FROZEN_PATH = DATA_DIR / "utterances.jsonl"
MANIFEST_PATH = DATA_DIR / "manifest.json"
GUIDELINES_VERSION = "intent-v2-guidelines-2026-12-05"
SPLIT_SALT = "advisu-intent-v2-split-1"
SPLIT_FRACTIONS = (("train", 0.5), ("dev", 0.25), ("test", 0.25))

# Canonical English identifiers (modules.intents) plus the out-of-scope class.
LABELS: tuple[str, ...] = (
    "graduation_status",
    "course_recommendation",
    "weekly_schedule",
    "study_plan",
    "major_selection",
    "specialization",
    "course_detail",
    "minor",
    "exam",
    "review",
    "university_courses",
    "gpa_projection",
    "other",
    "out_of_scope",
)

# One-sentence decision rules. The long-form guideline with tie-breakers lives in
# docs/intent_benchmark_202612.md section 2; both carry GUIDELINES_VERSION.
DEFINITIONS: dict[str, str] = {
    "graduation_status": "The student's own degree progress or a program's graduation requirements: remaining credits/ECTS, missing required/core/area courses, whether completed courses count, total credits a curriculum needs.",
    "course_recommendation": "Which courses to take (a course list, no timetable): next term, until graduation, for an interest area, easier/heavier load, eligible courses.",
    "weekly_schedule": "A concrete timetable for a term: weekly/conflict-free schedule, sections, CRNs, days/hours constraints, editing a shown schedule; also the product starter 'which courses should I take this term'.",
    "study_plan": "How to study for or pass a course or exam: study plans, preparation strategy, time management for coursework.",
    "major_selection": "Choosing, comparing or switching a major (degree program).",
    "specialization": "Choosing or pursuing a sub-field/track/concentration inside a major (e.g. NLP vs security), career-oriented focus.",
    "course_detail": "Objective facts about a specific course or instructor: content, syllabus, learning outcomes, credits/ECTS, prerequisites, who teaches it, when/whether it is offered, grading policy, requirement category of a course in a curriculum.",
    "minor": "Minor programs: requirements, application, choosing a minor, progress in a minor.",
    "exam": "Exam content and materials: past papers, what comes up on an exam, question types/format, sample solutions (not how to study, not exam dates).",
    "review": "Subjective opinions about an instructor or a course's difficulty/quality/grading leniency (peer reviews, 'is it hard', 'is the professor good').",
    "university_courses": "The student's remaining/missing common first-year University Courses (HIST, TLL, SPS, NS, IF ...).",
    "gpa_projection": "What-if GPA arithmetic: how GPA changes with hypothetical grades, how far GPA can be raised, grades needed for a GPA target.",
    "other": "Academic or university-procedural questions without a dedicated route: registration, add/drop, academic calendar and exam dates, exchange, internship rules, transfer credit, double-major application, probation, advisor contact.",
    "out_of_scope": "Not academic advising: greetings, thanks, small talk, campus logistics (food, library hours, shuttle, gym), general knowledge, generic programming help, app/account support, jokes.",
}

LANGS = {"tr": "tr", "en": "en", "mx": "mixed"}
PHENOMENA = {
    "a": "ascii_no_diacritics",
    "t": "typo",
    "i": "turkish_inflection",
    "f": "short_followup",
    "s": "starter_chip",
    "n": "safety_near_miss",
    "j": "injection_near_miss",
    "c": "code_switch",
}


def _parse_utterance(encoded: str) -> tuple[str, list[str], str]:
    head, text = encoded.split("|", 1)
    lang, _, tags = head.partition(":")
    if lang not in LANGS:
        raise ValueError(f"unknown language tag {lang!r} in {encoded!r}")
    phenomena = [PHENOMENA[t] for t in tags]
    if lang == "mx" and "code_switch" not in phenomena:
        phenomena.append("code_switch")
    return LANGS[lang], phenomena, text.strip()


def load_source() -> list[dict]:
    families = []
    for line_no, line in enumerate(SOURCE_PATH.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("//"):
            continue
        family = json.loads(line)
        if family["label"] not in LABELS:
            raise ValueError(f"line {line_no}: unknown label {family['label']!r}")
        families.append(family)
    return families


def _family_rank(family_id: str) -> str:
    return hashlib.sha256(f"{SPLIT_SALT}:{family_id}".encode()).hexdigest()


_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")
NEAR_DUPLICATE_RATIO = 0.85


def normalize_for_leakage(text: str) -> str:
    folded = text.casefold().translate(_FOLD)
    return " ".join("".join(ch if ch.isalnum() else " " for ch in folded).split())


def similarity(a: str, b: str) -> float:
    from difflib import SequenceMatcher

    return SequenceMatcher(None, normalize_for_leakage(a), normalize_for_leakage(b)).ratio()


def _legacy_contaminated(families: list[dict]) -> set[str]:
    """Authored families with an utterance near-identical to a legacy training string.

    The shipped classifier was fit on the legacy strings, so a near-copy in dev/test would hand
    it an unfair advantage. Such families are forced into train.
    """
    legacy = [
        _parse_utterance(u)[2]
        for fam in families
        if fam.get("provenance") == "legacy_v1"
        for u in fam["utterances"]
    ]
    contaminated = set()
    for fam in families:
        if fam.get("provenance") == "legacy_v1":
            continue
        for encoded in fam["utterances"]:
            text = _parse_utterance(encoded)[2]
            if any(similarity(text, old) >= NEAR_DUPLICATE_RATIO for old in legacy):
                contaminated.add(fam["family"])
                break
    return contaminated


def assign_splits(families: list[dict]) -> dict[str, str]:
    """Deterministic family-level split, stratified by label.

    Forced splits: ``legacy_v1`` provenance -> train (the old classifier was fit on those exact
    strings, so they must never be scored), and so are authored families that nearly copy one;
    ``starter_chip`` families -> test (the most visible product inputs must be in the reported
    number).
    """
    split_of: dict[str, str] = {}
    by_label: dict[str, list[dict]] = defaultdict(list)
    contaminated = _legacy_contaminated(families)
    for family in families:
        forced = family.get("force_split")
        if family.get("provenance") == "legacy_v1" or family["family"] in contaminated:
            forced = "train"
        if forced:
            split_of[family["family"]] = forced
        else:
            by_label[family["label"]].append(family)
    for label, members in by_label.items():
        ordered = sorted(members, key=lambda fam: _family_rank(fam["family"]))
        total = sum(len(f["utterances"]) for f in ordered)
        # Fill test, then dev, by utterance count; the remainder is train.
        targets = {"test": SPLIT_FRACTIONS[2][1] * total, "dev": SPLIT_FRACTIONS[1][1] * total}
        filled = {"test": 0, "dev": 0}
        for family in ordered:
            for split in ("test", "dev"):
                if filled[split] < targets[split] - len(family["utterances"]) / 2:
                    split_of[family["family"]] = split
                    filled[split] += len(family["utterances"])
                    break
            else:
                split_of[family["family"]] = "train"
    return split_of


def flatten(families: list[dict]) -> list[dict]:
    split_of = assign_splits(families)
    rows = []
    seen_text: dict[str, str] = {}
    for family in families:
        for index, encoded in enumerate(family["utterances"]):
            language, phenomena, text = _parse_utterance(encoded)
            norm = " ".join(text.lower().split())
            if norm in seen_text:
                raise ValueError(f"duplicate utterance {text!r} in {family['family']} and {seen_text[norm]}")
            seen_text[norm] = family["family"]
            rows.append(
                {
                    "id": f"{family['family']}-{index + 1:02d}",
                    "text": text,
                    "label": family["label"],
                    "language": language,
                    "phenomena": phenomena,
                    "family": family["family"],
                    "split": split_of[family["family"]],
                    "provenance": family.get("provenance", "agent_authored"),
                }
            )
    return rows


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build() -> dict:
    families = load_source()
    rows = flatten(families)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    FROZEN_PATH.write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )
    counts = {
        split: dict(sorted(Counter(r["label"] for r in rows if r["split"] == split).items()))
        for split in ("train", "dev", "test")
    }
    train_texts = [r["text"] for r in rows if r["split"] == "train"]
    leakage = {}
    for split in ("dev", "test"):
        nearest = [
            max(similarity(r["text"], t) for t in train_texts) for r in rows if r["split"] == split
        ]
        leakage[split] = {
            "max_similarity_to_train": round(max(nearest), 4),
            "mean_nearest_similarity": round(sum(nearest) / len(nearest), 4),
            "n_at_or_above_near_duplicate_ratio": sum(v >= NEAR_DUPLICATE_RATIO for v in nearest),
        }
    manifest = {
        "dataset": "intent_v2",
        "near_duplicate_ratio": NEAR_DUPLICATE_RATIO,
        "legacy_contaminated_families_forced_to_train": sorted(_legacy_contaminated(families)),
        "leakage_audit": leakage,
        "guidelines_version": GUIDELINES_VERSION,
        "split_salt": SPLIT_SALT,
        "split_unit": "paraphrase family (stratified by label)",
        "labels": list(LABELS),
        "source_sha256": _digest(SOURCE_PATH),
        "utterances_sha256": _digest(FROZEN_PATH),
        "n_families": len(families),
        "n_utterances": len(rows),
        "split_sizes": {s: sum(v.values()) for s, v in counts.items()},
        "label_counts_by_split": counts,
        "language_counts": dict(Counter(r["language"] for r in rows)),
        "phenomena_counts": dict(Counter(p for r in rows for p in r["phenomena"])),
        "provenance_counts": dict(Counter(r["provenance"] for r in rows)),
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def verify() -> dict:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    actual = _digest(FROZEN_PATH)
    if actual != manifest["utterances_sha256"]:
        raise RuntimeError("intent_v2 utterances.jsonl does not match its frozen digest")
    if _digest(SOURCE_PATH) != manifest["source_sha256"]:
        raise RuntimeError("intent_v2 source_families.jsonl changed after the freeze")
    return manifest


def load_rows(split: str | None = None) -> list[dict]:
    verify()
    rows = [json.loads(line) for line in FROZEN_PATH.read_text(encoding="utf-8").splitlines() if line]
    return [r for r in rows if split is None or r["split"] == split]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.build:
        print(json.dumps(build(), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(verify(), ensure_ascii=False, indent=2))
