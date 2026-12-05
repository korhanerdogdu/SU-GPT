from __future__ import annotations

"""Budgeted, cached, rate-limit-aware evaluation client over the repository provider adapter.

Every generation and judge call in the 2026-12 generation benchmark goes through
``modules.llm_providers.build_chat_model`` (CLAUDE.md section 3: never a vendor SDK). This wrapper
adds only evaluation concerns:

* a local response cache keyed by the exact model, decoding settings and messages, so a re-run
  never spends provider budget twice (the cache lives outside the repository by default because
  it holds raw model text, CLAUDE.md sections 1.7 and 9);
* a persistent call ledger with a hard budget;
* rate-limit handling driven by the provider's own ``x-ratelimit-*`` / ``retry-after`` headers,
  with a daily-cap detector that stops the run instead of fabricating results.

Only header *names* from an allow-list and numeric values are inspected; authorization headers and
response bodies are never recorded. A 429 body is scanned in memory for the words "per day" to
distinguish a daily cap from a per-minute window and is then discarded.
"""

import hashlib
import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import httpx

DEFAULT_CACHE_DIR = Path(
    os.getenv("ADVISU_EVAL_CACHE_DIR", str(Path.home() / ".cache" / "advisu" / "generation_eval"))
)
_RATE_HEADERS = (
    "x-ratelimit-limit-requests",
    "x-ratelimit-limit-tokens",
    "x-ratelimit-remaining-requests",
    "x-ratelimit-remaining-tokens",
    "x-ratelimit-reset-requests",
    "x-ratelimit-reset-tokens",
    "retry-after",
)
_DURATION_RE = re.compile(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m(?!s))?(?:(\d+(?:\.\d+)?)s)?(?:(\d+(?:\.\d+)?)ms)?")


class BudgetExhausted(RuntimeError):
    """The evaluation call budget is spent; callers must stop, not substitute results."""


class DailyCapReached(RuntimeError):
    """The provider reported a per-day limit; the run must stop and be reported as partial."""


def parse_reset_seconds(value: str | None) -> float | None:
    """Parse Groq-style reset durations such as ``2m59.56s``, ``7.66s`` or ``120ms``."""

    if not value:
        return None
    text = value.strip()
    try:
        return float(text)
    except ValueError:
        pass
    match = _DURATION_RE.fullmatch(text)
    if not match or not any(match.groups()):
        return None
    hours, minutes, seconds, millis = (float(group) if group else 0.0 for group in match.groups())
    return hours * 3600 + minutes * 60 + seconds + millis / 1000.0


class _HeaderRecordingTransport(httpx.BaseTransport):
    """Wrap the real transport; remember allow-listed rate headers and 429 cap scope."""

    def __init__(self, inner: httpx.BaseTransport | None = None) -> None:
        self._inner = inner or httpx.HTTPTransport()
        self._lock = threading.Lock()
        self.last_headers: dict[str, str] = {}
        self.last_status: int | None = None
        self.last_429_daily = False

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = self._inner.handle_request(request)
        with self._lock:
            self.last_status = response.status_code
            self.last_headers = {
                name: response.headers[name] for name in _RATE_HEADERS if name in response.headers
            }
            self.last_429_daily = False
            if response.status_code == 429:
                body = response.read()
                lowered = body.decode("utf-8", "ignore").lower()
                self.last_429_daily = "per day" in lowered or "(tpd)" in lowered or "(rpd)" in lowered
                # Rebuild the response because the body stream was consumed above.
                response = httpx.Response(
                    status_code=response.status_code,
                    headers=response.headers,
                    content=body,
                    request=request,
                )
        return response

    def close(self) -> None:
        self._inner.close()


@dataclass
class CallResult:
    content: str
    cached: bool
    latency_ms: float | None
    prompt_tokens: int | None
    completion_tokens: int | None
    reasoning_tokens: int | None
    total_tokens: int | None
    finish_reason: str | None
    error: str | None = None

    def as_safe_dict(self) -> dict[str, Any]:
        return {
            "cached": self.cached,
            "latency_ms": self.latency_ms,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "total_tokens": self.total_tokens,
            "finish_reason": self.finish_reason,
            "error": self.error,
            "response_sha256": hashlib.sha256(self.content.encode()).hexdigest() if self.content else None,
        }


@dataclass
class EvalLLM:
    """One model + decoding configuration with shared cache and ledger."""

    model: str
    max_tokens: int = 1024
    temperature: float = 0.0
    reasoning_effort: str | None = None
    seed: int | None = None
    timeout_seconds: float = 120.0
    cache_dir: Path = DEFAULT_CACHE_DIR
    budget: int = 2500
    min_interval_seconds: float = 0.0
    max_wait_seconds: float = 300.0
    _model: Any = field(default=None, init=False, repr=False)
    _transport: _HeaderRecordingTransport | None = field(default=None, init=False, repr=False)

    # ------------------------------------------------------------------ configuration
    def config(self) -> dict[str, Any]:
        return {
            "provider": "groq",
            "model": self.model,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "reasoning_effort": self.reasoning_effort,
            "seed": self.seed,
        }

    def _build(self) -> Any:
        if self._model is None:
            # Loading .env here keeps secrets inside the process; nothing is printed.
            from dotenv import load_dotenv

            load_dotenv(Path(__file__).resolve().parents[2] / ".env")
            from modules.llm_providers import ProviderSettings, build_chat_model

            self._transport = _HeaderRecordingTransport()
            settings = ProviderSettings(
                provider="groq",
                groq_api_key=os.getenv("GROQ_API_KEY"),
                groq_model=self.model,
                groq_base_url=os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1"),
                timeout_seconds=self.timeout_seconds,
                # Retries are owned here so waits can follow the provider's reset headers.
                max_retries=0,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                reasoning_effort=self.reasoning_effort,
                seed=self.seed,
                circuit_failure_threshold=50,
                circuit_recovery_seconds=0.0,
            )
            self._model = build_chat_model(settings, transport=self._transport)
        return self._model

    # ------------------------------------------------------------------ cache + ledger
    def _key(self, messages: Sequence[Mapping[str, str]], response_format: Mapping | None) -> str:
        blob = json.dumps(
            {"config": self.config(), "messages": list(messages), "response_format": response_format},
            sort_keys=True,
            ensure_ascii=False,
        )
        return hashlib.sha256(blob.encode()).hexdigest()

    def _cache_path(self, key: str) -> Path:
        return self.cache_dir / "responses" / key[:2] / f"{key}.json"

    def _ledger_path(self) -> Path:
        return self.cache_dir / "ledger.json"

    def _ledger(self) -> dict[str, Any]:
        path = self._ledger_path()
        if path.exists():
            return json.loads(path.read_text())
        return {"calls": 0, "by_model": {}, "errors": 0, "rate_limited": 0, "last_headers": {}}

    def _save_ledger(self, ledger: Mapping[str, Any]) -> None:
        path = self._ledger_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(ledger, indent=2, sort_keys=True))

    def calls_used(self) -> int:
        return int(self._ledger().get("calls", 0))

    def cached(self, messages: Sequence[Mapping[str, str]], response_format: Mapping | None = None) -> CallResult | None:
        path = self._cache_path(self._key(messages, response_format))
        if not path.exists():
            return None
        data = json.loads(path.read_text())
        return CallResult(cached=True, **data)

    # ------------------------------------------------------------------ calls
    def complete(
        self,
        messages: Sequence[Mapping[str, str]] | str,
        *,
        response_format: Mapping | None = None,
        max_attempts: int = 6,
    ) -> CallResult:
        if isinstance(messages, str):
            messages = [{"role": "user", "content": messages}]
        hit = self.cached(messages, response_format)
        if hit is not None:
            return hit
        model = self._build()
        from langchain_core.messages import HumanMessage, SystemMessage
        from modules.llm_providers import LLMProviderError

        lc_messages = [
            SystemMessage(content=m["content"]) if m["role"] == "system" else HumanMessage(content=m["content"])
            for m in messages
        ]
        kwargs = {"response_format": dict(response_format)} if response_format else {}
        last_error = None
        for attempt in range(1, max_attempts + 1):
            ledger = self._ledger()
            if ledger["calls"] >= self.budget:
                raise BudgetExhausted(f"evaluation budget of {self.budget} calls is spent")
            ledger["calls"] += 1
            ledger["by_model"][self.model] = ledger["by_model"].get(self.model, 0) + 1
            self._save_ledger(ledger)
            started = time.perf_counter()
            try:
                message = model.invoke(lc_messages, **kwargs)
            except LLMProviderError as exc:
                last_error = exc.code
                ledger = self._ledger()
                ledger["errors"] += 1
                headers = dict(self._transport.last_headers) if self._transport else {}
                ledger["last_headers"][self.model] = headers
                if exc.code == "rate_limited":
                    ledger["rate_limited"] += 1
                    self._save_ledger(ledger)
                    wait = self._wait_from_headers(headers, attempt)
                    if (self._transport and self._transport.last_429_daily) or wait > self.max_wait_seconds:
                        raise DailyCapReached(
                            f"{self.model}: provider daily cap reached (reset in ~{wait:.0f}s)"
                        ) from None
                    time.sleep(wait)
                    continue
                self._save_ledger(ledger)
                if exc.code in {"empty_response"}:
                    # Usually the reasoning budget consumed max_tokens; record, do not retry blindly.
                    return self._store(messages, response_format, CallResult(
                        content="", cached=False, latency_ms=(time.perf_counter() - started) * 1000,
                        prompt_tokens=None, completion_tokens=None, reasoning_tokens=None,
                        total_tokens=None, finish_reason=None, error="empty_response",
                    ), persist=False)
                if exc.retryable and attempt < max_attempts:
                    time.sleep(min(60.0, 2.0 ** attempt))
                    continue
                return CallResult(
                    content="", cached=False, latency_ms=None, prompt_tokens=None,
                    completion_tokens=None, reasoning_tokens=None, total_tokens=None,
                    finish_reason=None, error=str(exc.code),
                )
            latency_ms = (time.perf_counter() - started) * 1000
            telemetry = model.get_last_telemetry() or {}
            headers = dict(self._transport.last_headers) if self._transport else {}
            ledger = self._ledger()
            ledger["last_headers"][self.model] = headers
            self._save_ledger(ledger)
            result = CallResult(
                content=str(getattr(message, "content", "") or ""),
                cached=False,
                latency_ms=round(latency_ms, 1),
                prompt_tokens=telemetry.get("prompt_tokens"),
                completion_tokens=telemetry.get("completion_tokens"),
                reasoning_tokens=telemetry.get("reasoning_tokens"),
                total_tokens=telemetry.get("total_tokens"),
                finish_reason=telemetry.get("finish_reason"),
            )
            self._pace(headers)
            return self._store(messages, response_format, result)
        return CallResult(
            content="", cached=False, latency_ms=None, prompt_tokens=None, completion_tokens=None,
            reasoning_tokens=None, total_tokens=None, finish_reason=None,
            error=str(last_error or "exhausted"),
        )

    def _store(self, messages, response_format, result: CallResult, *, persist: bool = True) -> CallResult:
        if persist:
            path = self._cache_path(self._key(messages, response_format))
            path.parent.mkdir(parents=True, exist_ok=True)
            data = {k: v for k, v in result.__dict__.items() if k != "cached"}
            path.write_text(json.dumps(data, ensure_ascii=False))
        return result

    def _wait_from_headers(self, headers: Mapping[str, str], attempt: int) -> float:
        candidates = [
            parse_reset_seconds(headers.get("retry-after")),
            parse_reset_seconds(headers.get("x-ratelimit-reset-tokens")),
        ]
        waits = [value for value in candidates if value is not None]
        if waits:
            return max(waits) + 0.5
        return min(60.0, 5.0 * attempt)

    def _pace(self, headers: Mapping[str, str]) -> None:
        """Proactive pacing: if the token or request window is nearly empty, wait for its reset."""

        delay = self.min_interval_seconds
        try:
            remaining_tokens = int(headers.get("x-ratelimit-remaining-tokens", "1000000"))
            limit_tokens = int(headers.get("x-ratelimit-limit-tokens", "1000000"))
        except ValueError:
            remaining_tokens, limit_tokens = 1_000_000, 1_000_000
        if limit_tokens and remaining_tokens < 0.15 * limit_tokens:
            reset = parse_reset_seconds(headers.get("x-ratelimit-reset-tokens")) or 5.0
            delay = max(delay, min(reset, 65.0))
        if delay > 0:
            time.sleep(delay)


def rate_limit_snapshot(cache_dir: Path = DEFAULT_CACHE_DIR) -> dict[str, Any]:
    path = cache_dir / "ledger.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    return {
        "calls": data.get("calls"),
        "by_model": data.get("by_model"),
        "errors": data.get("errors"),
        "rate_limited": data.get("rate_limited"),
        "last_headers": data.get("last_headers"),
    }
