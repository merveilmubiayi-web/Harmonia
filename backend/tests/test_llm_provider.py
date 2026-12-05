from app.agents.llm import OpenAIJSONClient, get_llm
from app.config import Settings


def test_openrouter_provider_uses_openrouter_endpoint():
    settings = Settings(
        _env_file=None,
        llm_provider="openrouter",
        openrouter_api_key="test-openrouter-key",
        openrouter_model="openrouter/free",
    )

    client = get_llm(settings)

    assert isinstance(client, OpenAIJSONClient)
    assert client._model == "openrouter/free"
    assert str(client._client.base_url).rstrip("/") == "https://openrouter.ai/api/v1"


def test_openrouter_provider_without_key_is_not_configured():
    settings = Settings(_env_file=None, llm_provider="openrouter")

    assert get_llm(settings) is None


def test_openai_remains_the_default_provider():
    settings = Settings(
        _env_file=None,
        openai_api_key="test-openai-key",
        openai_model="gpt-4.1-mini",
    )

    client = get_llm(settings)

    assert isinstance(client, OpenAIJSONClient)
    assert client._model == "gpt-4.1-mini"
    assert str(client._client.base_url).rstrip("/") == "https://api.openai.com/v1"
