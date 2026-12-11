"""Unit tests for provider-backed AI model selection."""
from types import SimpleNamespace

import pytest

from app.agents import llm


class FakeOpenRouterClient:
    def __init__(self, api_key, model, *, base_url=None, timeout=20.0, reasoning_effort=None):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url
        self.reasoning_effort = reasoning_effort


@pytest.fixture
def settings():
    return SimpleNamespace(
        openrouter_api_key="test-openrouter-key",
        openrouter_base_url="https://openrouter.ai/api/v1",
    )


def test_price_per_million_converts_provider_unit_prices():
    assert llm._price_per_million("0.000002") == 2.0
    assert llm._price_per_million(None) is None
    assert llm._price_per_million("not-a-price") is None


def test_selected_model_uses_catalog_id_and_supported_reasoning(monkeypatch, settings):
    monkeypatch.setattr(
        llm,
        "list_available_models",
        lambda _settings: [
            {
                "id": "anthropic/claude-sonnet-test",
                "supports_reasoning": True,
            }
        ],
    )
    monkeypatch.setattr(llm, "OpenAIJSONClient", FakeOpenRouterClient)

    client = llm.get_selected_llm(
        "anthropic/claude-sonnet-test", "high", settings
    )

    assert isinstance(client, FakeOpenRouterClient)
    assert client.api_key == "test-openrouter-key"
    assert client.model == "anthropic/claude-sonnet-test"
    assert client.base_url == settings.openrouter_base_url
    assert client.reasoning_effort == "high"


def test_selected_model_omits_reasoning_for_unsupported_model(monkeypatch, settings):
    monkeypatch.setattr(
        llm,
        "list_available_models",
        lambda _settings: [
            {"id": "provider/basic-model", "supports_reasoning": False}
        ],
    )
    monkeypatch.setattr(llm, "OpenAIJSONClient", FakeOpenRouterClient)

    client = llm.get_selected_llm("provider/basic-model", "medium", settings)

    assert client.model == "provider/basic-model"
    assert client.reasoning_effort is None


def test_selected_model_rejects_ids_outside_live_catalog(monkeypatch, settings):
    monkeypatch.setattr(llm, "list_available_models", lambda _settings: [])

    with pytest.raises(ValueError, match="pas disponible"):
        llm.get_selected_llm("provider/not-in-catalog", "medium", settings)


def test_selected_model_rejects_invalid_reasoning_effort(monkeypatch, settings):
    monkeypatch.setattr(
        llm,
        "list_available_models",
        lambda _settings: [{"id": "provider/model", "supports_reasoning": True}],
    )

    with pytest.raises(ValueError, match="raisonnement invalide"):
        llm.get_selected_llm("provider/model", "extreme", settings)


def test_selected_model_requires_server_openrouter_key():
    settings = SimpleNamespace(openrouter_api_key="", openrouter_base_url=None)

    with pytest.raises(ValueError, match="clé OpenRouter"):
        llm.get_selected_llm("provider/model", "medium", settings)
