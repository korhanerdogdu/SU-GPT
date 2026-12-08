"""Which generator answers a question: an explicit, per-request, allowlisted choice.

The interface offers a small fixed set of models. The default is the local model on this machine;
a hosted model (Groq) is used only when the student picks it, and only when it is configured.
There is no automatic switch between them: if the chosen model cannot answer, the student gets a
clear error and a retry, never a silent answer from a different (possibly paid) model.

The choice travels with the request in a ContextVar. FastAPI runs each request in its own task
context and ``asyncio.to_thread`` copies the context into worker threads, so the provider adapter
built deep inside the pipeline sees the request's choice without threading a parameter through
every call.
"""
from __future__ import annotations

import contextvars
from dataclasses import dataclass

import httpx

from modules import config


@dataclass(frozen=True)
class ModelChoice:
    id: str
    provider: str
    model: str
    label: str
    location: str  # "local" | "hosted"


_current: contextvars.ContextVar[str | None] = contextvars.ContextVar("advisu_model_choice", default=None)


def _registry() -> dict[str, ModelChoice]:
    choices = {
        "local": ModelChoice(
            id="local",
            provider="local",
            model=config.LOCAL_LLM_MODEL,
            label=config.LOCAL_LLM_LABEL,
            location="local",
        )
    }
    if config.GROQ_API_KEY:
        choices["groq"] = ModelChoice(
            id="groq",
            provider="groq",
            model=config.GROQ_MODEL_NAME,
            label=f"{config.GROQ_MODEL_NAME} (Groq)",
            location="hosted",
        )
    return choices


def default_choice() -> str:
    registry = _registry()
    return config.DEFAULT_MODEL_CHOICE if config.DEFAULT_MODEL_CHOICE in registry else "local"


def resolve(choice: str | None) -> ModelChoice:
    """Return the allowlisted choice; ``None``/empty means the default. Unknown ids raise."""
    registry = _registry()
    if not isinstance(choice, str):  # a route called directly passes FastAPI's Form(None) default
        choice = None
    key = (choice or "").strip().lower() or default_choice()
    if key not in registry:
        raise ValueError(f"unknown model choice {key!r}")
    return registry[key]


def set_current(choice: ModelChoice) -> contextvars.Token:
    return _current.set(choice.id)


def current() -> ModelChoice | None:
    """The request's explicit choice, or None outside a request (scripts use LLM_PROVIDER)."""
    key = _current.get()
    return _registry().get(key) if key else None


def local_health(timeout: float = 1.5) -> dict:
    """Safe status of the local model server (never raises)."""
    base = config.LOCAL_LLM_BASE_URL.rstrip("/")
    root = base[: -len("/v1")] if base.endswith("/v1") else base
    try:
        response = httpx.get(f"{root}/health", timeout=timeout)
        data = response.json() if response.status_code == 200 else {}
    except Exception:
        return {"reachable": False}
    return {
        "reachable": bool(data),
        "loaded": bool(data.get("loaded")),
        "busy": bool(data.get("busy")),
    }


def public_choices() -> dict:
    """Payload for GET /models: what the picker may show, and which one is the default."""
    health = local_health()
    items = []
    for choice in _registry().values():
        item = {
            "id": choice.id,
            "label": choice.label,
            "model": choice.model,
            "location": choice.location,
            "available": True,
        }
        if choice.location == "local":
            item["available"] = health["reachable"]
            item["loaded"] = health.get("loaded", False)
            item["busy"] = health.get("busy", False)
        items.append(item)
    return {"default": default_choice(), "choices": items}
