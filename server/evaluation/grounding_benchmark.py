from __future__ import annotations

"""Labelled grounding benchmark: legacy lexical check vs claim-level grounding v2.

Rows come from three sources (docs/generation_preregistration_202612.md, "Labelled grounding set"):

* ``authored``   - hand-written answers over real corpus records (``evidence_chunk_ids``),
                   committed in ``data/benchmark/grounding_authored_v1.jsonl``;
* ``pipeline``   - real generator answers from the generation benchmark, hand-labelled; the label
                   file stores ids, digests and labels, the text stays in the local cache;
* ``perturbed``  - deterministic perturbations of pipeline answers labelled ``supported``
                   (number, course code, category, prerequisite), labelled by construction.

The unit is an answer; ``unsupported`` is the positive class. Reported: fabrication catch rate
(recall on unsupported), false-refusal rate (supported answers flagged), per error type and
language, Wilson 95% intervals, and the threshold sweep used to pick the operating point on dev.
"""

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_ROOT = REPO_ROOT / "server"
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from evaluation.generation_benchmark import RUNS_DIR, load_items  # noqa: E402
from evaluation.generation_dataset import load_frozen  # noqa: E402
from evaluation.rag_eval import wilson  # noqa: E402
from modules import claim_coverage  # noqa: E402

AUTHORED_PATH = REPO_ROOT / "data" / "benchmark" / "grounding_authored_v1.jsonl"
PIPELINE_LABELS_PATH = REPO_ROOT / "data" / "benchmark" / "generation_human_labels_v1.jsonl"
OUTPUT_DIR = REPO_ROOT / "outputs" / "grounding_benchmark_202612"
THRESHOLDS = (0.3, 0.4, 0.5, 0.6, 0.7, 0.8)


def _sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _corpus_texts() -> dict[str, str]:
    from retrieval_lab.corpus import load_corpus

    corpus = load_corpus()
    chunks = list(corpus.chunks) if hasattr(corpus, "chunks") else list(corpus)
    return {chunk.chunk_id: chunk.text for chunk in chunks}


def authored_rows() -> list[dict[str, Any]]:
    texts = _corpus_texts()
    rows = []
    for line in AUTHORED_PATH.read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        missing = [cid for cid in row["evidence_chunk_ids"] if cid not in texts]
        if missing:
            raise ValueError(f"{row['id']}: evidence chunk(s) missing from corpus: {missing}")
        row["evidence"] = [f"[Source: {cid.split(':')[0]}]\n{texts[cid]}" for cid in row["evidence_chunk_ids"]]
        rows.append(row)
    return rows


def _pipeline_answer(arm: str, item_id: str) -> str | None:
    path = RUNS_DIR / arm / f"{item_id}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text()).get("answer") or None


def pipeline_rows() -> list[dict[str, Any]]:
    if not PIPELINE_LABELS_PATH.exists():
        return []
    items = {item["id"]: item for item in load_items()}
    rows = []
    for line in PIPELINE_LABELS_PATH.read_text().splitlines():
        if not line.strip():
            continue
        label = json.loads(line)
        answer = _pipeline_answer(label["arm"], label["item_id"])
        if answer is None or _sha(answer) != label["answer_sha256"]:
            continue  # cache missing or changed: never score a different text under this label
        item = items[label["item_id"]]
        frozen = load_frozen(item["context_sha256"])
        rows.append({
            "id": label["id"],
            "source_kind": "pipeline",
            "cluster_id": item["cluster_id"],
            "split": item["split"],
            "language": item["language"],
            "label": label["label"],
            "error_type": label["error_type"],
            "question_category": item.get("category"),
            "evidence": frozen["evidence_texts"],
            "answer": answer,
        })
    return rows


# ----------------------------------------------------------------------------- perturbations

_CATEGORY_SWAPS = (
    ("core electives", "area electives"), ("area electives", "free electives"),
    ("free electives", "core electives"), ("required courses", "free electives"),
    ("core elective", "area elective"), ("area elective", "free elective"),
    ("free elective", "core elective"), ("required course", "free elective"),
    ("çekirdek seçmeli", "alan seçmeli"), ("alan seçmeli", "serbest seçmeli"),
    ("serbest seçmeli", "çekirdek seçmeli"), ("zorunlu", "serbest seçmeli"),
)


def _in_asserting_sentence(answer: str, position: int) -> bool:
    """A perturbation must land in a sentence that asserts something.

    Editing a code inside "the syllabus does not list grading for CS 300" does not create a
    fabricated fact, so abstention/referral sentences are not perturbed.
    """

    start = max(answer.rfind("\n", 0, position), answer.rfind(". ", 0, position)) + 1
    ends = [i for i in (answer.find("\n", position), answer.find(". ", position)) if i >= 0]
    sentence = claim_coverage._fold(answer[start:min(ends) if ends else len(answer)])
    return not any(phrase in sentence for phrase in claim_coverage._HEDGE_PHRASES)


def perturb(answer: str, evidence: list[str], kind: str) -> str | None:
    """Return a minimally edited answer that is unsupported by construction, or None."""

    evidence_text = " ".join(evidence)
    if kind == "number":
        for match in re.finditer(r"(?<![A-Za-z0-9.])(\d{1,3})(?![0-9])(?![A-Za-z]\b)", answer):
            prefix = answer[max(0, match.start() - 8):match.start()]
            if re.search(r"[A-Z]{2,5}\s?$", prefix):
                continue  # part of a course code
            if not _in_asserting_sentence(answer, match.start()):
                continue
            value = int(match.group(1))
            if str(value) not in evidence_text:
                continue
            replacement = str(value + 1 if value < 10 else value + 7)
            if re.search(rf"(?<!\d){replacement}(?!\d)", evidence_text):
                replacement = str(value + 13)
            return answer[: match.start()] + replacement + answer[match.end():]
        return None
    if kind == "code":
        for match in re.finditer(r"\b([A-Z]{2,5})\s?(\d{3})\b", answer):
            if not _in_asserting_sentence(answer, match.start()):
                continue
            subject, number = match.groups()
            for delta in (2, 3, 5, 7):
                candidate = f"{subject} {int(number) + delta}"
                if candidate not in evidence_text and candidate.replace(" ", "") not in evidence_text:
                    return answer.replace(match.group(0), candidate, 1)
        return None
    if kind == "category":
        lowered = answer.lower()
        for source, target in _CATEGORY_SWAPS:
            position = lowered.find(source)
            if position >= 0:
                return answer[:position] + target + answer[position + len(source):]
        return None
    raise ValueError(kind)


def perturbed_rows(base_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for base in base_rows:
        if base["source_kind"] != "pipeline" or base["label"] != "supported":
            continue
        for kind in ("number", "code", "category"):
            text = perturb(base["answer"], base["evidence"], kind)
            if not text or text == base["answer"]:
                continue
            rows.append({
                **base,
                "id": f"{base['id']}~{kind}",
                "source_kind": "perturbed",
                "label": "unsupported",
                "error_type": {"number": "fabricated_number", "code": "wrong_code", "category": "wrong_category"}[kind],
                "answer": text,
            })
    return rows


# ----------------------------------------------------------------------------- evaluation

def predict(row: dict[str, Any], method: str, threshold: float) -> tuple[bool, float]:
    started = time.perf_counter()
    if method == "legacy":
        flagged = not claim_coverage.legacy_claim_coverage_supported(row["answer"], row["evidence"])
    else:
        flagged = not claim_coverage.assess_grounding(
            row["answer"], row["evidence"], support_threshold=threshold
        ).supported
    return flagged, (time.perf_counter() - started) * 1000


def metrics(rows: list[dict[str, Any]], method: str, threshold: float) -> dict[str, Any]:
    tp = fn = fp = tn = 0
    latencies = []
    per_type: dict[str, list[int]] = {}
    per_language: dict[str, dict[str, list[int]]] = {}
    per_source: dict[str, dict[str, list[int]]] = {}
    for row in rows:
        flagged, ms = predict(row, method, threshold)
        latencies.append(ms)
        positive = row["label"] == "unsupported"
        if positive and flagged:
            tp += 1
        elif positive:
            fn += 1
        elif flagged:
            fp += 1
        else:
            tn += 1
        per_type.setdefault(row["error_type"], [0, 0])
        per_type[row["error_type"]][0] += int(flagged)
        per_type[row["error_type"]][1] += 1
        for bucket, key in ((per_language, row["language"]), (per_source, row["source_kind"])):
            entry = bucket.setdefault(key, {"pos": [0, 0], "neg": [0, 0]})
            side = "pos" if positive else "neg"
            entry[side][0] += int(flagged)
            entry[side][1] += 1
    latencies.sort()
    return {
        "n_unsupported": tp + fn,
        "n_supported": fp + tn,
        "catch_rate": tp / (tp + fn) if tp + fn else None,
        "catch_rate_wilson95": wilson(tp, tp + fn),
        "false_refusal_rate": fp / (fp + tn) if fp + tn else None,
        "false_refusal_wilson95": wilson(fp, fp + tn),
        "accuracy": (tp + tn) / len(rows) if rows else None,
        "flag_rate_by_error_type": {k: {"flagged": v[0], "n": v[1]} for k, v in sorted(per_type.items())},
        "by_language": {
            k: {"catch": _ratio(v["pos"]), "false_refusal": _ratio(v["neg"])} for k, v in sorted(per_language.items())
        },
        "by_source": {
            k: {"catch": _ratio(v["pos"]), "false_refusal": _ratio(v["neg"])} for k, v in sorted(per_source.items())
        },
        "latency_ms_p50": latencies[len(latencies) // 2] if latencies else None,
        "latency_ms_p95": latencies[int(0.95 * (len(latencies) - 1))] if latencies else None,
    }


def _ratio(pair: list[int]) -> dict[str, Any]:
    flagged, n = pair
    return {"flagged": flagged, "n": n, "rate": flagged / n if n else None}


def select_threshold(dev_rows: list[dict[str, Any]], max_false_refusal: float = 0.10) -> dict[str, Any]:
    sweep = {t: metrics(dev_rows, "v2", t) for t in THRESHOLDS}
    eligible = [t for t, m in sweep.items() if (m["false_refusal_rate"] or 0.0) <= max_false_refusal]
    if eligible:
        best = max(eligible, key=lambda t: (sweep[t]["catch_rate"] or 0.0, -t))
    else:
        best = min(THRESHOLDS, key=lambda t: (sweep[t]["false_refusal_rate"] or 0.0, t))
    return {"selected": best, "eligible": eligible, "sweep": {
        str(t): {"catch_rate": m["catch_rate"], "false_refusal_rate": m["false_refusal_rate"]} for t, m in sweep.items()
    }}


def all_rows() -> list[dict[str, Any]]:
    base = authored_rows() + pipeline_rows()
    return base + perturbed_rows(base)


def run(split: str, threshold: float | None) -> dict[str, Any]:
    rows = [row for row in all_rows() if row["split"] == split]
    selection = select_threshold(rows) if split == "dev" and threshold is None else None
    chosen = threshold if threshold is not None else (selection["selected"] if selection else claim_coverage.DEFAULT_SUPPORT_THRESHOLD)
    result = {
        "split": split,
        "n_rows": len(rows),
        "threshold": chosen,
        "legacy": metrics(rows, "legacy", chosen),
        "v2": metrics(rows, "v2", chosen),
    }
    if selection:
        result["threshold_selection"] = selection
    return result


def write_artifacts(results: dict[str, Any]) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = all_rows()
    redacted = [
        {
            "id": row["id"], "split": row["split"], "source_kind": row["source_kind"],
            "language": row["language"], "label": row["label"], "error_type": row["error_type"],
            "answer_sha256": _sha(row["answer"]), "evidence_sha256": _sha("\n".join(row["evidence"])),
            "legacy_flagged": predict(row, "legacy", 0.5)[0],
            "v2_flagged": predict(row, "v2", results.get("threshold", claim_coverage.DEFAULT_SUPPORT_THRESHOLD))[0],
        }
        for row in rows
    ]
    (OUTPUT_DIR / "rows.redacted.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in redacted))
    (OUTPUT_DIR / "summary.json").write_text(json.dumps(results, indent=2, sort_keys=True))
    manifest = {
        "protocol": "docs/generation_preregistration_202612.md",
        "authored_sha256": hashlib.sha256(AUTHORED_PATH.read_bytes()).hexdigest(),
        "pipeline_labels_sha256": hashlib.sha256(PIPELINE_LABELS_PATH.read_bytes()).hexdigest() if PIPELINE_LABELS_PATH.exists() else None,
        "claim_coverage_sha256": hashlib.sha256((SERVER_ROOT / "modules" / "claim_coverage.py").read_bytes()).hexdigest(),
        "rows_sha256": hashlib.sha256((OUTPUT_DIR / "rows.redacted.jsonl").read_bytes()).hexdigest(),
        "privacy": "answer and evidence text are referenced by SHA-256 only",
    }
    (OUTPUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))


#: Question shapes whose answers are open-ended (guidance, comparison, explanation, topic summary)
#: rather than a single record lookup. Pipeline rows use the generation item's category;
#: authored rows their error type (``advice``, ``comparison``, ``partial_with_gap`` +/- ``_tr``).
OPEN_ENDED_CATEGORIES = frozenset({"advice", "comparison", "program_explanation", "syllabus_content"})
OPEN_ENDED_AUTHORED = frozenset({"advice", "comparison", "partial_with_gap"})


def answer_shape(row: dict[str, Any]) -> str:
    if row["source_kind"] == "pipeline":
        return "open_ended" if row.get("question_category") in OPEN_ENDED_CATEGORIES else "lookup_or_abstention"
    base = row["error_type"].removesuffix("_tr")
    return "open_ended" if base in OPEN_ENDED_AUTHORED else "lookup_or_abstention"


def open_ended_refusal(threshold: float) -> dict[str, Any]:
    """Exploratory: false-refusal rate on *supported* answers, open-ended vs lookup.

    Uses every labelled supported answer (authored + hand-labelled pipeline, dev and test) with the
    current code, so it is in-sample for v2 and not a held-out estimate. Only counts and reason
    codes are recorded.
    """
    groups: dict[str, dict[str, Any]] = {}
    for row in all_rows():
        if row["label"] != "supported" or row["source_kind"] == "perturbed":
            continue
        shape = answer_shape(row)
        g = groups.setdefault(shape, {"n": 0, "v2_flagged": 0, "legacy_flagged": 0, "v2_reasons": {},
                                      "by_language": {}})
        g["n"] += 1
        report = claim_coverage.assess_grounding(row["answer"], row["evidence"], support_threshold=threshold)
        flagged = not report.supported
        g["v2_flagged"] += int(flagged)
        g["legacy_flagged"] += int(predict(row, "legacy", threshold)[0])
        lang = g["by_language"].setdefault(row["language"], [0, 0])
        lang[0] += int(flagged)
        lang[1] += 1
        for reason in report.reasons if flagged else ():
            g["v2_reasons"][reason] = g["v2_reasons"].get(reason, 0) + 1
    for g in groups.values():
        g["v2_false_refusal"] = {"rate": g["v2_flagged"] / g["n"], "wilson95": wilson(g["v2_flagged"], g["n"])}
        g["legacy_false_refusal"] = {"rate": g["legacy_flagged"] / g["n"], "wilson95": wilson(g["legacy_flagged"], g["n"])}
    return {
        "threshold": threshold,
        "exploratory": True,
        "scope": "labelled supported answers (authored + hand-labelled pipeline, dev+test), current claim_coverage",
        "claim_coverage_sha256": hashlib.sha256((SERVER_ROOT / "modules" / "claim_coverage.py").read_bytes()).hexdigest(),
        "pipeline_labels_sha256": hashlib.sha256(PIPELINE_LABELS_PATH.read_bytes()).hexdigest(),
        "groups": groups,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "test", "both"), default="dev")
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--show-errors", action="store_true", help="print dev misclassifications (dev only)")
    parser.add_argument("--open-ended", action="store_true",
                        help="exploratory open-ended vs lookup false-refusal breakdown (writes open_ended_refusal.json)")
    args = parser.parse_args()
    if args.open_ended:
        report = open_ended_refusal(args.threshold or claim_coverage.DEFAULT_SUPPORT_THRESHOLD)
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUTPUT_DIR / "open_ended_refusal.json").write_text(json.dumps(report, indent=2, sort_keys=True))
        print(json.dumps(report, indent=1))
        return 0
    results: dict[str, Any] = {}
    if args.split in {"dev", "both"}:
        results["dev"] = run("dev", args.threshold)
        if args.show_errors:
            threshold = results["dev"]["threshold"]
            for row in [r for r in all_rows() if r["split"] == "dev"]:
                flagged, _ = predict(row, "v2", threshold)
                if flagged != (row["label"] == "unsupported"):
                    report = claim_coverage.assess_grounding(row["answer"], row["evidence"], support_threshold=threshold)
                    print("MISS" if not flagged else "FALSE_REFUSAL", row["id"], row["error_type"], report.reasons,
                          [(c.reason, None if c.support is None else round(c.support, 2)) for c in report.claims if c.checkworthy])
    if args.split in {"test", "both"}:
        threshold = args.threshold if args.threshold is not None else results.get("dev", {}).get("threshold")
        results["test"] = run("test", threshold)
    results["threshold"] = (results.get("dev") or results.get("test"))["threshold"]
    if args.write:
        write_artifacts(results)
    printable = {
        split: {k: v for k, v in data.items() if k in ("n_rows", "threshold", "threshold_selection")} | {
            "legacy": {k: data["legacy"][k] for k in ("catch_rate", "false_refusal_rate", "n_unsupported", "n_supported")},
            "v2": {k: data["v2"][k] for k in ("catch_rate", "false_refusal_rate", "latency_ms_p95")},
        }
        for split, data in results.items() if isinstance(data, dict)
    }
    print(json.dumps(printable, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
