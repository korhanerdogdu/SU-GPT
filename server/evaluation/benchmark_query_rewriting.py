"""Follow-up (standalone query) rewriting benchmark.

Compares, on the same frozen two-turn conversations, what reaches retrieval and routing:

* ``raw`` -- the follow-up exactly as typed;
* ``resolve_reference`` -- the shipped behaviour (an English "(the course being referred to is
  X)" / "(conversation context: the previous intent was X)" suffix);
* ``deterministic`` -- ``conversation_memory.rewrite_standalone``;
* ``deterministic+reference`` -- the rewrite, falling back to the shipped suffix when no rule
  fired (tests whether the old annotation still adds anything);
* ``llm`` -- the configured provider rewriting the follow-up (cached, budgeted), used only as an
  upper-bound reference: adopting it would add a second provider call per follow-up;
* ``gold`` -- the hand-written standalone question (oracle ceiling).

Metrics per arm (all deterministic, no provider in the scorer):

* ``course_id_exact`` -- the course ids the catalog retriever would extract
  (``catalog_retriever._extract_course_ids``) equal the gold ids. This is what drives the
  structured course lookup and the profile-scoped course filter.
* ``stale_injection`` -- on control rows (topic shift / standalone / no context), a course id
  that is not in the gold set was introduced. A stale id silently answers the wrong course.
* ``bm25_hit@1`` -- BM25 over the committed course catalogue ranks a gold course first.
* ``route_accuracy`` -- the routing replica (``intent_routing_stack.route``, with the session's
  working context) lands on the gold label, for the shipped and the intent-v2 classifier.
* ``deterministic_answer`` -- the row is answered by a deterministic course lookup (official
  course card or requirement lookup) instead of retrieval + generation.
* ``language_kept`` -- the rewritten text is detected as the same language as the follow-up
  (answer language is decided from the original question either way; this guards the query).

Two sets: ``followups_v1`` (written together with the rules -- a development set) and
``followups_holdout_v1`` (drafted by the provider, which never saw the rules, then reviewed).

    .venv/bin/python server/evaluation/benchmark_query_rewriting.py [--no-llm]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))

DATA_DIR = ROOT / "data" / "benchmark" / "intent_v2"
SETS = {
    "development": DATA_DIR / "followups_v1.jsonl",
    "holdout": DATA_DIR / "followups_holdout_v1.jsonl",
}
OUT_DIR = ROOT / "outputs" / "intent_v2"
CONTROL_KINDS = {"control_topic_shift", "control_standalone", "no_context"}
ARMS = ("raw", "resolve_reference", "deterministic", "deterministic+reference", "llm", "gold")
BOOTSTRAP = 2000
SEED = 2026

LLM_SYSTEM = (
    "You rewrite a university student's follow-up messages into standalone questions for a "
    "course-catalogue search engine. Keep each student's language: Turkish stays Turkish, English "
    "stays English, mixed stays mixed. Use the previous question only to fill in what the "
    "follow-up leaves implicit, such as which course it is about. If a follow-up changes the "
    "subject, is small talk, or is already standalone, return it unchanged. Never answer the "
    'questions. Output only JSON: [{"n": 1, "standalone": "..."}, ...]'
)
# Several conversations per call: the provider key is shared and rate-limited, and the arm is a
# reference, not a deployable path (it would add a provider call to every follow-up).
LLM_BATCH = 8


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def llm_rewrites(rows: list[dict]) -> tuple[dict[str, str], str]:
    """Rewrites by id plus a status: ``complete``, ``partial`` or ``blocked:<reason>``."""
    from evaluation.eval_llm_client import DailyCapReached
    from evaluation.intent_v2_llm import BudgetExceeded, cached_completion, extract_json
    from modules.llm_providers import LLMProviderError

    out: dict[str, str] = {}
    status = "complete"
    for start in range(0, len(rows), LLM_BATCH):
        batch = rows[start : start + LLM_BATCH]
        user = "\n\n".join(
            f"{n}. Previous question: {row['prior_user'] or '(none)'}\n   Follow-up: {row['followup']}"
            for n, row in enumerate(batch, 1)
        )
        try:
            parsed = extract_json(cached_completion("followup_rewrite", LLM_SYSTEM, user))
        except (DailyCapReached, BudgetExceeded) as exc:
            # Stop rule: never retry into a daily cap; unrun rows are reported, not imputed.
            status = f"blocked:{type(exc).__name__}"
            break
        except (LLMProviderError, ValueError):
            status = "partial"
            continue
        for item in parsed if isinstance(parsed, list) else []:
            try:
                n = int(item.get("n"))
                text = str(item.get("standalone") or "").strip()
            except (AttributeError, TypeError, ValueError):
                continue
            if 1 <= n <= len(batch) and text:
                out[batch[n - 1]["id"]] = text
    return out, status


def arm_texts(row: dict, llm_text: str | None) -> dict[str, str | None]:
    from modules.conversation_memory import resolve_reference, rewrite_standalone

    context = row["working_context"]
    rewrite = rewrite_standalone(row["followup"], context, row["prior_user"] or None)
    return {
        "raw": row["followup"],
        "resolve_reference": resolve_reference(row["followup"], context),
        "deterministic": rewrite.text,
        "deterministic+reference": rewrite.text if rewrite.changed else resolve_reference(row["followup"], context),
        "llm": llm_text,
        "gold": row["gold_standalone"],
    }


def catalog_index():
    from modules.bm25_retriever import _BM25, _tokenize

    rows = load(ROOT / "data" / "course_catalog" / "current.jsonl")
    ids = [r["course_id"] for r in rows]
    bm25 = _BM25([_tokenize(f"{r['course_id']} {r.get('title', '')}") for r in rows])
    return ids, bm25, _tokenize


def classifiers() -> dict:
    from modules import intent_detector

    out = {"shipped": intent_detector._legacy_decision}
    if intent_detector.intent_v2.enabled:
        out["intent_v2"] = intent_detector.intent_v2.decide
    return out


def score_row(row: dict, text: str | None, index, classify_by_name: dict) -> dict | None:
    if text is None:
        return None
    from evaluation.intent_routing_stack import route
    from modules.catalog_retriever import _extract_course_ids
    from modules.language import detect_language

    ids, bm25, tokenize = index
    gold = set(row["gold_course_ids"])
    found = set(_extract_course_ids(text))
    result = {
        "course_id_exact": found == gold,
        "stale_injection": bool(found - gold) if row["kind"] in CONTROL_KINDS else None,
        "language_kept": detect_language(text) == detect_language(row["followup"]),
    }
    if gold:
        scores = bm25.scores(tokenize(text))
        best = max(range(len(ids)), key=scores.__getitem__)
        result["bm25_hit@1"] = scores[best] > 0 and ids[best] in gold
    for name, classify in classify_by_name.items():
        routed = route(text, classify, row["working_context"])
        result[f"route_accuracy[{name}]"] = routed["label"] == row["gold_label"]
        result[f"deterministic_answer[{name}]"] = routed["stage"] in {"official_lookup", "requirement_lookup"}
    return result


def summarise(per_row: list[dict | None]) -> dict:
    present = [r for r in per_row if r is not None]
    metrics = sorted({k for r in present for k in r})
    out = {"rows": len(present)}
    for metric in metrics:
        values = [r[metric] for r in present if r.get(metric) is not None]
        out[metric] = {"value": round(sum(values) / len(values), 4) if values else None, "n": len(values)}
    return out


def paired_bootstrap(a: list[dict | None], b: list[dict | None], metric: str) -> dict | None:
    pairs = [
        (x[metric], y[metric])
        for x, y in zip(a, b)
        if x is not None and y is not None and x.get(metric) is not None and y.get(metric) is not None
    ]
    if not pairs:
        return None
    rng = random.Random(SEED)
    diffs = []
    for _ in range(BOOTSTRAP):
        sample = [pairs[rng.randrange(len(pairs))] for _ in pairs]
        diffs.append(sum(x - y for x, y in sample) / len(sample))
    diffs.sort()
    point = sum(x - y for x, y in pairs) / len(pairs)
    return {
        "diff": round(point, 4),
        "ci95": [round(diffs[int(0.025 * BOOTSTRAP)], 4), round(diffs[int(0.975 * BOOTSTRAP) - 1], 4)],
        "n": len(pairs),
    }


def run(use_llm: bool) -> dict:
    from evaluation.intent_v2_llm import calls_used

    index = catalog_index()
    classify_by_name = classifiers()
    report: dict = {
        "classifiers": sorted(classify_by_name),
        "arms": list(ARMS),
        "llm_calls_used_total": None,
        "sets": {},
    }
    for set_name, path in SETS.items():
        if not path.exists():
            continue
        rows = load(path)
        scored = {arm: [] for arm in ARMS}
        rules = {}
        llm, llm_status = llm_rewrites(rows) if use_llm else ({}, "not_run")
        for row in rows:
            from modules.conversation_memory import rewrite_standalone

            rule = rewrite_standalone(row["followup"], row["working_context"], row["prior_user"] or None).rule
            rules[rule] = rules.get(rule, 0) + 1
            texts = arm_texts(row, llm.get(row["id"]))
            for arm in ARMS:
                scored[arm].append(score_row(row, texts[arm], index, classify_by_name))
        metrics = sorted({k for arm in ARMS for r in scored[arm] if r for k in r})
        report["sets"][set_name] = {
            "path": str(path.relative_to(ROOT)),
            "sha256": digest(path),
            "rows": len(rows),
            "kinds": {k: sum(1 for r in rows if r["kind"] == k) for k in sorted({r["kind"] for r in rows})},
            "deterministic_rules_fired": rules,
            "llm_arm_status": llm_status,
            "llm_arm_rows": len(llm),
            "arms": {arm: summarise(scored[arm]) for arm in ARMS},
            "paired_deterministic_minus": {
                other: {m: paired_bootstrap(scored["deterministic"], scored[other], m) for m in metrics}
                for other in ("raw", "resolve_reference", "deterministic+reference", "llm")
            },
            # Row-level decisions only (ids + booleans): no rewritten text in the artifact.
            "row_decisions": {
                arm: {
                    row["id"]: scored[arm][i] for i, row in enumerate(rows)
                }
                for arm in ("resolve_reference", "deterministic", "llm")
            },
        }
    report["llm_calls_used_total"] = calls_used()
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-llm", action="store_true", help="skip the provider rewrite arm")
    args = parser.parse_args()
    report = run(use_llm=not args.no_llm)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "query_rewriting_results.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for set_name, body in report["sets"].items():
        print(f"== {set_name} ({body['rows']} rows) rules={body['deterministic_rules_fired']}")
        for arm, summary in body["arms"].items():
            cells = {k: v["value"] for k, v in summary.items() if isinstance(v, dict)}
            print(f"  {arm:18s}", json.dumps(cells))
    print("written", out.relative_to(ROOT))


if __name__ == "__main__":
    main()
