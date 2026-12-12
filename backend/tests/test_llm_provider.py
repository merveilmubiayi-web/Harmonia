import pytest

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

def test_async_json_client_executes_only_named_mcp_tools():
    from types import SimpleNamespace
    from app.agents.llm import OpenAIJSONClient

    calls = []

    class FakeTool:
        name = "github_search_code"
        description = "Search repository code"
        args_schema = SimpleNamespace(model_json_schema=lambda: {
            "type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]
        })

        async def ainvoke(self, arguments):
            calls.append(arguments)
            return {"matches": ["src/main.py"]}

    tool_call = SimpleNamespace(
        id="call-1",
        function=SimpleNamespace(name="github_search_code", arguments='{"query":"agent"}'),
    )
    tool_message = SimpleNamespace(
        tool_calls=[tool_call],
        content=None,
        model_dump=lambda exclude_none=True: {
            "role": "assistant",
            "tool_calls": [{
                "id": "call-1", "type": "function",
                "function": {"name": "github_search_code", "arguments": '{"query":"agent"}'},
            }],
        },
    )
    final_message = SimpleNamespace(tool_calls=None, content='{"summary":"Code trouvé"}')
    responses = iter([
        SimpleNamespace(choices=[SimpleNamespace(message=tool_message)]),
        SimpleNamespace(choices=[SimpleNamespace(message=final_message)]),
    ])

    class FakeCompletions:
        def create(self, **kwargs):
            return next(responses)

    client = OpenAIJSONClient.__new__(OpenAIJSONClient)
    client._client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    client._model = "test-model"
    client._reasoning_effort = None

    async def scenario():
        return await client.acomplete_json_with_tools(
            system="System", user="User", tools=[FakeTool()]
        )

    import asyncio
    result = asyncio.run(scenario())
    assert result == {"summary": "Code trouvé"}
    assert calls == [{"query": "agent"}]
