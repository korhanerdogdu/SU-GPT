"""Draft held-out follow-up conversations with the configured provider (reviewed by hand after).

The development follow-up set (``followups_v1.jsonl``) was written by the same author who wrote
the deterministic rewriter, so it can flatter the rules. This script asks the model -- which never
sees the rules -- for fresh two-turn conversations. Every drafted row is reviewed, relabelled and
frozen into ``data/benchmark/intent_v2/followups_holdout_v1.jsonl``; the raw drafts stay in the
untracked cache directory.

    .venv/bin/python server/evaluation/draft_followup_holdout.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))

from evaluation.intent_v2_llm import CACHE_DIR, cached_completion, calls_used, extract_json  # noqa: E402

SYSTEM = (
    "You write realistic test data for a university academic-advising chatbot used by "
    "Sabanci University students. Output only JSON, no commentary."
)

BRIEFS = {
    "tr_course": (
        "Write 4 two-turn student conversations in Turkish. Turn 1 asks something about one "
        "specific course and names its code (e.g. CS 204, MATH 201, ECON 201, IE 311, EE 202). "
        "Turn 2 is a short, natural follow-up that is still about a course: sometimes the same "
        "course without naming it (pronoun, 'bu ders', or just the missing noun), sometimes "
        "'peki X?' style with a different course code. Vary phrasing, casual tone, some without "
        "Turkish characters."
    ),
    "en_course": (
        "Write 4 two-turn student conversations in English. Turn 1 asks something about one "
        "specific course and names its code (e.g. CS 204, MATH 201, ECON 201, IE 311, EE 202). "
        "Turn 2 is a short, natural follow-up that is still about a course: sometimes the same "
        "course without naming it (pronoun, 'that class', or just the missing noun), sometimes "
        "'what about X?' style with a different course code. Vary phrasing, casual tone."
    ),
    "tr_shift": (
        "Write 4 two-turn student conversations in Turkish. Turn 1 asks something about one "
        "specific course and names its code. Turn 2 changes the subject to something that is NOT "
        "about that course: graduation credits, choosing a major, GPA, exchange programs, "
        "registration deadlines, a different course named explicitly in a full question, or "
        "small talk. Some turn-2 messages should start with 'peki' or 'tamam'."
    ),
    "en_shift": (
        "Write 4 two-turn student conversations in English. Turn 1 asks something about one "
        "specific course and names its code. Turn 2 changes the subject to something that is NOT "
        "about that course: graduation credits, choosing a major, GPA, exchange programs, "
        "registration deadlines, a different course named explicitly in a full question, or "
        "small talk. Some turn-2 messages should start with 'ok' or 'and'."
    ),
}

FORMAT = (
    ' Return a JSON array of objects {"turn1": "...", "turn2": "..."}. Keep each turn under '
    "15 words."
)


def main() -> None:
    drafts = {}
    from modules.llm_providers import LLMProviderError

    # Four short rows per call: longer lists exhaust the reasoning model's fixed output budget
    # (empty_response). Two calls per brief, distinguished by a batch marker.
    for name, brief in BRIEFS.items():
        drafts[name] = []
        for batch in (1, 2):
            prompt = brief + FORMAT + f" (Batch {batch}: use different courses than other batches.)"
            try:
                text = cached_completion("followup_holdout_draft", SYSTEM, prompt)
                drafts[name].extend(extract_json(text) or [])
            except (LLMProviderError, ValueError) as exc:
                print(name, batch, "failed:", type(exc).__name__)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    out = CACHE_DIR / "followup_holdout_drafts.json"
    out.write_text(json.dumps(drafts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: len(v) for k, v in drafts.items()}), "calls_used", calls_used())


if __name__ == "__main__":
    main()
