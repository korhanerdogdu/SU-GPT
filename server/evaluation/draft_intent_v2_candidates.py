from __future__ import annotations

"""Draft *candidate* utterances per intent with the configured LLM (one call per label).

Candidates are never used directly: they are written to the git-ignored cache directory, and a
human-in-the-loop review (by the annotator, see docs/intent_benchmark_202612.md §2.4) accepts,
relabels or rejects each one before it is copied into ``source_families.jsonl`` with
``provenance: llm_drafted_reviewed``.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluation.intent_v2_dataset import DEFINITIONS, LABELS  # noqa: E402
from modules.llm_providers import LLMProviderError  # noqa: E402
from evaluation.intent_v2_llm import CACHE_DIR, cached_completion, calls_used, extract_json  # noqa: E402

SYSTEM = (
    "You write realistic test inputs for a university academic-advising chatbot used by "
    "Sabanci University students in Turkey. Students type in Turkish, English or a Turkish/English "
    "mix, often informally, sometimes without Turkish diacritics or with typos. "
    "Return only JSON."
)


def prompt_for(label: str) -> str:
    others = "; ".join(f"{name}: {text}" for name, text in DEFINITIONS.items() if name != label)
    return (
        f"Target intent: {label}\nDefinition: {DEFINITIONS[label]}\n"
        f"Other intents (do NOT write messages that fit these better): {others}\n\n"
        "Write 12 different messages a student might send that clearly belong to the target intent: "
        "5 in natural Turkish (at least 2 informal or without diacritics, use Turkish suffixes on "
        "course codes like CS 300'ü), 4 in English, 3 mixing Turkish and English. Vary length and "
        "wording; do not reuse the definition's words. Course codes may be like CS 201, MATH 101, "
        "HIST 191. No real person's name.\n"
        'Format: {"messages": [{"lang": "tr|en|mx", "text": "..."}]}'
    )


def main() -> None:
    out = {}
    for label in LABELS:
        try:
            reply = cached_completion("intent_v2_draft", SYSTEM, prompt_for(label))
        except LLMProviderError:
            # gpt-oss spends part of the fixed 1024-token budget on hidden reasoning; a long
            # 12-item request can come back empty. Retry once with a shorter 8-item request.
            try:
                reply = cached_completion(
                    "intent_v2_draft", SYSTEM, prompt_for(label).replace("Write 12", "Write 8")
                    .replace("5 in natural Turkish (at least 2", "3 in natural Turkish (at least 1")
                    .replace("4 in English, 3 mixing", "3 in English, 2 mixing")
                )
            except LLMProviderError:
                out[label] = []
                continue
        try:
            out[label] = extract_json(reply).get("messages", [])
        except (ValueError, json.JSONDecodeError, AttributeError):
            out[label] = []
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    (CACHE_DIR / "draft_candidates.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    print(json.dumps({k: len(v) for k, v in out.items()}), "calls_used", calls_used())


if __name__ == "__main__":
    main()
