"""Make the repository's ``server`` package root explicit for every pytest invocation shape."""

from __future__ import annotations

import sys
from pathlib import Path


SERVER_ROOT = Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))


import pytest


@pytest.fixture(autouse=True)
def _hosted_provider_by_default(monkeypatch):
    """Tests describe the hosted (frozen-prompt) pipeline unless they select a model explicitly.

    A developer's .env may default to the local model; tests must not depend on that. Tests of the
    local model set ``modules.model_choice`` (or LLM_PROVIDER) themselves.
    """
    from modules import config

    monkeypatch.setattr(config, "LLM_PROVIDER", "groq")
