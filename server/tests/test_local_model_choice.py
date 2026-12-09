"""Local provider, explicit model choice (no automatic hosted fallback) and grounded pruning."""
import httpx
import pytest

from modules import claim_coverage, config, llm, model_choice
from modules.llm_providers import (
    ProviderConfigurationError,
    ProviderSettings,
    build_chat_model,
    settings_from_config,
)


def test_local_provider_needs_no_key_and_must_stay_on_loopback():
    settings = ProviderSettings(provider="local", fallback_provider="groq", groq_api_key="x").validated()
    assert settings.provider_order == ("local",)  # never falls back to a hosted model
    with pytest.raises(ProviderConfigurationError):
        ProviderSettings(provider="local", local_base_url="https://example.com/v1").validated()


def test_explicit_choice_carries_no_fallback(monkeypatch):
    monkeypatch.setattr(config, "LLM_FALLBACK_PROVIDER", "groq")
    monkeypatch.setattr(config, "GROQ_API_KEY", "test-key")
    local = settings_from_config("local", config.LOCAL_LLM_MODEL)
    assert local.provider == "local" and local.fallback_provider is None
    assert local.timeout_seconds == config.LOCAL_LLM_TIMEOUT_SECONDS
    assert local.max_tokens == config.LOCAL_LLM_MAX_TOKENS
    hosted = settings_from_config("groq", "openai/gpt-oss-20b")
    assert hosted.provider == "groq" and hosted.fallback_provider is None


def test_model_choice_allowlist_and_default(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", None)
    assert [c["id"] for c in model_choice.public_choices()["choices"]] == ["local"]
    assert model_choice.resolve(None).id == "local"
    with pytest.raises(ValueError):
        model_choice.resolve("groq")  # not configured, so not offered
    monkeypatch.setattr(config, "GROQ_API_KEY", "test-key")
    assert model_choice.resolve("groq").provider == "groq"
    with pytest.raises(ValueError):
        model_choice.resolve("gpt-4")


def test_local_requests_reach_the_local_server_without_credentials():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Merhaba"}, "finish_reason": "stop"}],
                  "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4}},
        )

    model = build_chat_model(ProviderSettings(provider="local"), transport=httpx.MockTransport(handler))
    assert model.invoke("selam").content == "Merhaba"
    assert seen["url"] == "http://127.0.0.1:8081/v1/chat/completions"
    assert seen["auth"] is None


def test_local_choice_uses_the_compact_prompt_and_hosted_keeps_the_frozen_one():
    token = model_choice._current.set("local")
    try:
        assert llm.uses_local_prompt()
        prompt = llm.build_local_prompt_template("tr")
        messages = prompt.format_messages(context="Term: 202502. CS 412", question="CS 412 nedir?")
        assert [m.type for m in messages] == ["system", "human"]
        assert "CS 412 nedir?" in messages[1].content
    finally:
        model_choice._current.reset(token)


def test_pruning_keeps_supported_sentences_and_drops_invented_numbers():
    evidence = [
        "Official syllabus. Term: 202502. Course: CS 412 - Machine Learning. Learning outcomes: "
        "supervised learning, decision trees, neural networks. Assessment: homework, midterm and a final project."
    ]
    answer = (
        "CS 412 dersinde denetimli öğrenme, karar ağaçları ve sinir ağları işleniyor. "
        "Dersin %40 ödev ve %60 sınavdan oluştuğu belirtiliyor. "
        "Değerlendirme ödevler, ara sınav ve dönem projesiyle yapılıyor."
    )
    pruned = claim_coverage.prune_unsupported(answer, evidence)
    assert pruned is not None and pruned.removed == 1
    assert "%40" not in pruned.text and "karar ağaçları" in pruned.text
    # Nothing verifiable left -> no pruned answer (the caller abstains).
    assert claim_coverage.prune_unsupported("Dersin %40 ödevden oluştuğu belirtiliyor.", evidence) is None


def test_referral_sentences_are_not_treated_as_claims():
    report = claim_coverage.assess_grounding(
        "Bu bilgiyi kaynaklarda bulamadım. Dersin syllabus sayfasından ya da öğretim üyesiyle görüşerek doğrulayabilirsin.",
        ["Official syllabus. Course: CS 412 - Machine Learning."],
    )
    assert report.supported


def test_degenerate_generation_is_detected_and_not_pruned():
    from modules.claim_coverage import is_degenerate

    loop = "\n".join(["1. Verilen sorumlulukları açıklamalı ve ayrıntılı olarak anlatın."] * 4)
    assert is_degenerate(loop)
    words = " ".join(["ders notu sınav ödev"] * 30)
    assert is_degenerate(words)
    assert is_degenerate("Kısa ama kesilmiş", truncated=True)
    normal = (
        "CS 300 Data Structures dersi 3 SU kredidir. Önkoşulu CS 204'tür.\n"
        "Değerlendirme ayrıntıları syllabus'ta yer almıyor; öğretim üyesine danışabilirsin."
    )
    assert not is_degenerate(normal)


def test_local_prompt_stays_v1_after_the_v2_dev_rejection():
    import pytest
    from modules import llm

    assert llm.LOCAL_PROMPT_VERSION == "local_compact_v1"
    v1 = llm.build_local_prompt_template("en").messages[0].prompt.template
    v2 = llm.build_local_prompt_template("en", "local_compact_v2").messages[0].prompt.template
    assert v2.startswith(v1) and len(v2) > len(v1)
    with pytest.raises(ValueError):
        llm.build_local_prompt_template("en", "local_compact_v9")


def test_repeated_prose_sentences_are_degenerate_but_table_cells_are_not():
    from modules.claim_coverage import is_degenerate

    a = "Değerlendirme öğrencilerin dersteki başarılarına göre yapılır."
    b = "Bu öğrencilerin hedeflere göre ne kadar başarılı olduğunu gösterir."
    assert is_degenerate(f"{a}\n\n{b}\n\n{a}\n\n{b}")
    table = "\n".join(
        f"| {name} | Kategorisi required courses, minimum 29 SU required. |" for name in ("CS 300", "CS 301", "CS 303")
    )
    assert not is_degenerate("CS 300 is required.\n\n" + table)
