import io
from urllib.error import HTTPError, URLError

import pytest

from app.agents.llm import ModelCatalogUnavailable, list_available_models
from app.config import Settings


def test_catalog_reports_missing_openrouter_key_without_exposing_secrets():
    settings = Settings(_env_file=None, llm_provider="openrouter")

    assert list_available_models(settings) == []
    with pytest.raises(ModelCatalogUnavailable, match="OPENROUTER_API_KEY"):
        list_available_models(settings, strict=True)


def test_catalog_reports_invalid_openrouter_key(monkeypatch):
    settings = Settings(_env_file=None, openrouter_api_key="test-secret")

    def denied(*args, **kwargs):
        raise HTTPError("https://openrouter.ai/api/v1/models", 401, "Unauthorized", {}, None)

    monkeypatch.setattr("app.agents.llm.urllib.request.urlopen", denied)

    with pytest.raises(ModelCatalogUnavailable, match="refuse la clé"):
        list_available_models(settings, strict=True)


def test_catalog_reports_provider_rate_limit(monkeypatch):
    settings = Settings(_env_file=None, openrouter_api_key="test-secret")

    def limited(*args, **kwargs):
        raise HTTPError("https://openrouter.ai/api/v1/models", 429, "Too Many Requests", {}, None)

    monkeypatch.setattr("app.agents.llm.urllib.request.urlopen", limited)

    with pytest.raises(ModelCatalogUnavailable, match="quota"):
        list_available_models(settings, strict=True)


def test_catalog_reports_outbound_network_failure(monkeypatch):
    settings = Settings(_env_file=None, openrouter_api_key="test-secret")

    def offline(*args, **kwargs):
        raise URLError("network unavailable")

    monkeypatch.setattr("app.agents.llm.urllib.request.urlopen", offline)

    with pytest.raises(ModelCatalogUnavailable, match="joindre OpenRouter"):
        list_available_models(settings, strict=True)


def test_catalog_keeps_public_model_metadata(monkeypatch):
    settings = Settings(_env_file=None, openrouter_api_key="test-secret")
    payload = b'{"data":[{"id":"vendor/model","name":"Example","pricing":{"prompt":"0.000001","completion":"0.000002"},"supported_parameters":["reasoning"]}]}'

    class FakeResponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    monkeypatch.setattr("app.agents.llm.urllib.request.urlopen", lambda *args, **kwargs: FakeResponse(payload))

    models = list_available_models(settings, strict=True)

    assert models[0]["id"] == "vendor/model"
    assert models[0]["name"] == "Example"
    assert models[0]["supports_reasoning"] is True
    assert models[0]["input_price_per_million"] == 1.0
