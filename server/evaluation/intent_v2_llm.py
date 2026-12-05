from __future__ import annotations

"""Budgeted, cached LLM access for the intent-v2 and query-rewriting benchmarks.

Every call goes through the repository's provider adapter (`modules.llm_providers`), never a
vendor SDK. Responses are cached on disk under ``outputs/intent_v2/cache/`` (git-ignored: the
cache holds raw model text, which CLAUDE.md §1.7/§9 keeps out of committed artifacts), so a
re-run of any benchmark costs zero provider calls. A hard call budget is enforced across runs
by counting attempts in ``budget.json``. Provider access goes through the shared evaluation
client (``eval_llm_client.EvalLLM``): it paces on rate-limit headers and raises
``DailyCapReached`` on a per-day cap, which callers record as BLOCKED rather than retrying.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / "outputs" / "intent_v2" / "cache"
CACHE_PATH = CACHE_DIR / "llm_cache.jsonl"
BUDGET_PATH = CACHE_DIR / "budget.json"
REASONING_EFFORT = "low"
CALL_BUDGET = 400  # Hard ceiling agreed for this work package (shared Groq key).

_cache: dict[str, str] | None = None
_model = None


class BudgetExceeded(RuntimeError):
    pass


def _key(purpose: str, system: str, user: str) -> str:
    payload = json.dumps([purpose, system, user], ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _load_cache() -> dict[str, str]:
    global _cache
    if _cache is None:
        _cache = {}
        if CACHE_PATH.exists():
            for line in CACHE_PATH.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    _cache[row["key"]] = row["content"]
    return _cache


def _budget() -> dict[str, Any]:
    if BUDGET_PATH.exists():
        return json.loads(BUDGET_PATH.read_text(encoding="utf-8"))
    return {"attempts": 0, "by_purpose": {}}


def _record_attempts(purpose: str, attempts: int) -> None:
    state = _budget()
    state["attempts"] = int(state.get("attempts", 0)) + attempts
    by_purpose = state.setdefault("by_purpose", {})
    by_purpose[purpose] = int(by_purpose.get(purpose, 0)) + attempts
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    BUDGET_PATH.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def calls_used() -> int:
    return int(_budget().get("attempts", 0))


def model_identity() -> dict[str, Any]:
    client = _get_model()
    return {
        "requested_provider": "groq",
        "requested_model": client.model,
        "temperature": client.temperature,
        "maximum_output_tokens": client.max_tokens,
        "reasoning_effort": REASONING_EFFORT,
    }


def _get_model():
    """The shared evaluation client (``evaluation.eval_llm_client.EvalLLM``).

    It owns provider access and stops with ``DailyCapReached`` on a per-day cap instead of
    retrying for minutes. Its own response cache and ledger live in ``CACHE_DIR/eval_client`` so
    intent calls never count against the generation preregistration's ledger; the cache in
    ``llm_cache.jsonl`` (keyed by purpose + messages) stays authoritative for earlier rows.
    """
    global _model
    if _model is None:
        import sys

        if str(ROOT / "server") not in sys.path:
            sys.path.insert(0, str(ROOT / "server"))
        from evaluation.eval_llm_client import EvalLLM
        from modules import config

        # Evaluation-only decoding choice: gpt-oss spends its reasoning tokens inside the fixed
        # output cap, and at the provider-default effort longer JSON answers came back empty
        # (empty_response). "low" is a documented provider parameter, not a prompt change.
        _model = EvalLLM(
            model=config.GROQ_MODEL_NAME,
            max_tokens=config.LLM_MAX_TOKENS,
            temperature=config.LLM_TEMPERATURE,
            reasoning_effort=REASONING_EFFORT,
            cache_dir=CACHE_DIR / "eval_client",
            budget=CALL_BUDGET,
            max_wait_seconds=90.0,
        )
    return _model


def cached_completion(purpose: str, system: str, user: str) -> str:
    """Return the model's text for (system, user); cached and budgeted.

    Raises ``BudgetExceeded`` when the work-package budget is spent and lets
    ``eval_llm_client.DailyCapReached`` propagate: callers record the arm as BLOCKED.
    """
    cache = _load_cache()
    key = _key(purpose, system, user)
    if key in cache:
        return cache[key]
    if calls_used() >= CALL_BUDGET:
        raise BudgetExceeded(f"LLM call budget of {CALL_BUDGET} reached")
    client = _get_model()
    before = client.calls_used()
    try:
        result = client.complete(
            [{"role": "system", "content": system}, {"role": "user", "content": user}]
        )
    finally:
        _record_attempts(purpose, max(client.calls_used() - before, 0))
    if result.error:
        from modules.llm_providers import LLMProviderError

        raise LLMProviderError("groq", str(result.error), retryable=False)
    content = result.content
    cache[key] = content
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with CACHE_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"key": key, "purpose": purpose, "content": content}, ensure_ascii=False) + "\n")
    return content


def extract_json(text: str) -> Any:
    """Parse the first JSON object/array in a model reply (tolerates code fences)."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned
    starts = [i for i in (cleaned.find("{"), cleaned.find("[")) if i >= 0]
    if not starts:
        raise ValueError("no JSON in reply")
    start = min(starts)
    opener = cleaned[start]
    closer = "}" if opener == "{" else "]"
    end = cleaned.rfind(closer)
    return json.loads(cleaned[start : end + 1])
