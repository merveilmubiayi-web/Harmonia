import json
import sys
from types import SimpleNamespace

import httpx
import pytest

from app.agents import mcp_connectors
from app.agents.llm import get_deepseek_llm
from app.config import Settings
from app.orchestrator.planner import build_plan
from app.permissions import Role, can_use_agent


class FakeFastMCP:
    def __init__(self, name):
        self.name = name
        self.tools = {}

    def tool(self, *, name, description, annotations):
        def register(fn):
            self.tools[name] = {
                "fn": fn,
                "description": description,
                "annotations": annotations,
            }
            return fn
        return register


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def test_exa_server_exposes_only_three_read_only_tools(monkeypatch):
    fake = FakeFastMCP("unused")
    monkeypatch.setitem(sys.modules, "fastmcp", SimpleNamespace(FastMCP=lambda name: fake))
    monkeypatch.setattr(
        mcp_connectors,
        "get_settings",
        lambda: SimpleNamespace(exa_api_key="test-exa-key"),
    )

    server = mcp_connectors.build_exa_mcp_server()

    assert server is fake
    assert set(server.tools) == {"exa_search", "fetch_url", "exa_find_similar"}
    assert all(item["annotations"] == {"readOnlyHint": True, "destructiveHint": False} for item in server.tools.values())


def test_exa_search_sends_filters_and_returns_normalized_sources(monkeypatch):
    fake = FakeFastMCP("unused")
    monkeypatch.setitem(sys.modules, "fastmcp", SimpleNamespace(FastMCP=lambda name: fake))
    monkeypatch.setattr(
        mcp_connectors,
        "get_settings",
        lambda: SimpleNamespace(exa_api_key="test-exa-key"),
    )
    calls = {}

    def fake_post(url, *, headers, json, timeout):
        calls.update(url=url, headers=headers, body=json)
        return FakeResponse({
            "results": [{
                "title": "Official report",
                "url": "https://example.org/report",
                "highlights": ["Primary source excerpt"],
                "publishedDate": "2026-12-01",
                "score": 0.91,
            }]
        })

    monkeypatch.setattr(httpx, "post", fake_post)
    server = mcp_connectors.build_exa_mcp_server()
    raw = server.tools["exa_search"]["fn"](
        query="official company results",
        num_results=25,
        category="news",
        include_domains=["example.org"],
        start_published_date="2026-01-01",
    )
    data = json.loads(raw)

    assert calls["url"] == "https://api.exa.ai/search"
    assert calls["headers"]["x-api-key"] == "test-exa-key"
    assert calls["body"]["numResults"] == 10
    assert calls["body"]["includeDomains"] == ["example.org"]
    assert calls["body"]["startPublishedDate"] == "2026-01-01"
    assert data["results"][0]["url"] == "https://example.org/report"
    assert data["results"][0]["snippet"] == "Primary source excerpt"


def test_exa_fetch_rejects_private_and_non_http_urls_before_request(monkeypatch):
    fake = FakeFastMCP("unused")
    monkeypatch.setitem(sys.modules, "fastmcp", SimpleNamespace(FastMCP=lambda name: fake))
    monkeypatch.setattr(
        mcp_connectors,
        "get_settings",
        lambda: SimpleNamespace(exa_api_key="test-exa-key"),
    )
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *args, **kwargs: pytest.fail("No request should be sent for an unsafe URL."),
    )
    server = mcp_connectors.build_exa_mcp_server()

    with pytest.raises(ValueError):
        server.tools["fetch_url"]["fn"]("http://127.0.0.1/admin")
    with pytest.raises(ValueError):
        server.tools["fetch_url"]["fn"]("file:///etc/passwd")
    with pytest.raises(ValueError):
        server.tools["fetch_url"]["fn"]("https://user:password@example.org/private")


def test_exa_fetch_uses_contents_endpoint_and_bounds_page_text(monkeypatch):
    fake = FakeFastMCP("unused")
    monkeypatch.setitem(sys.modules, "fastmcp", SimpleNamespace(FastMCP=lambda name: fake))
    monkeypatch.setattr(
        mcp_connectors,
        "get_settings",
        lambda: SimpleNamespace(exa_api_key="test-exa-key"),
    )
    calls = {}

    def fake_post(url, *, headers, json, timeout):
        calls.update(url=url, body=json)
        return FakeResponse({"results": [{
            "title": "Page",
            "text": "Verified page text",
            "publishedDate": "2026-12-02",
        }]})

    monkeypatch.setattr(httpx, "post", fake_post)
    server = mcp_connectors.build_exa_mcp_server()
    raw = server.tools["fetch_url"]["fn"]("https://example.org/page", max_chars=90000)
    data = json.loads(raw)

    assert calls["url"] == "https://api.exa.ai/contents"
    assert calls["body"]["urls"] == ["https://example.org/page"]
    assert calls["body"]["text"]["maxCharacters"] == 8000
    assert data["readable"] is True
    assert data["text"] == "Verified page text"


def test_deepseek_model_uses_its_own_key_endpoint_and_reasoning_effort(monkeypatch):
    captured = {}

    class FakeOpenAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr("app.agents.llm.OpenAI", FakeOpenAI)
    client = get_deepseek_llm(Settings(deepseek_api_key="test-key"))

    assert client._model == "deepseek-flash"
    assert captured["api_key"] == "test-key"
    assert captured["base_url"] == "https://api.deepseek.com"
    assert captured["timeout"] == 60.0
    assert client._extra_body == {"reasoning_effort": "high"}


def test_deepseek_reasoner_is_available_and_routed_for_deep_research():
    tasks, mode = build_plan(
        "Je veux une recherche approfondie avec plusieurs angles et un recoupement des sources.",
        llm=None,
    )

    assert [task.agent_key for task in tasks] == ["deepseek_reasoner"]
    assert mode == "mots-cles"
    assert can_use_agent(Role.MEMBER, "deepseek_reasoner")


def test_deepseek_tool_loop_requires_two_distinct_successful_searches(monkeypatch):
    import asyncio
    from pydantic import BaseModel
    from app.agents import llm as llm_module

    class SearchArgs(BaseModel):
        query: str

    class FakeTool:
        name = "exa_search"
        description = "Read-only Exa search"
        args_schema = SearchArgs

        async def ainvoke(self, arguments):
            return json.dumps({
                "results": [{
                    "title": "Source",
                    "url": "https://example.org/" + arguments["query"].replace(" ", "-"),
                }]
            })

    class FakeMessage:
        def __init__(self, *, tool_calls=None, content=None, reasoning_content=None):
            self.tool_calls = tool_calls
            self.content = content
            self.reasoning_content = reasoning_content

        def model_dump(self, exclude_none=True):
            if self.tool_calls:
                return {
                    "role": "assistant",
                    "tool_calls": [{
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.function.name,
                            "arguments": call.function.arguments,
                        },
                    } for call in self.tool_calls],
                }
            return {"role": "assistant", "content": self.content}

    def tool_call(query, call_id):
        return SimpleNamespace(
            id=call_id,
            function=SimpleNamespace(
                name="exa_search",
                arguments=json.dumps({"query": query}),
            ),
        )

    messages = [
        FakeMessage(tool_calls=[tool_call("official filings", "call-1")], reasoning_content="reasoning-1"),
        FakeMessage(tool_calls=[tool_call("independent market analysis", "call-2")], reasoning_content="reasoning-2"),
        FakeMessage(content='{"summary":"verified"}', reasoning_content="reasoning-final"),
    ]

    request_history = []

    class FakeCompletions:
        def create(self, **kwargs):
            request_history.append(kwargs["messages"])
            return SimpleNamespace(choices=[SimpleNamespace(message=messages.pop(0))])

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=FakeCompletions())
    )
    monkeypatch.setattr(llm_module, "call_with_breaker", lambda name, fn: fn())
    monkeypatch.setattr(llm_module, "retry_transient", lambda fn, **kwargs: fn())

    client = llm_module.OpenAIJSONClient.__new__(llm_module.OpenAIJSONClient)
    client._client = fake_client
    client._model = "deepseek-flash"
    client._extra_body = {"reasoning_effort": "high"}
    client._reasoning_effort = None

    result = asyncio.run(client.acomplete_json_with_tools(
        system="Research only",
        user="Compare sources",
        tools=[FakeTool()],
        min_distinct_search_queries=2,
        include_tool_evidence=True,
    ))

    assert result["summary"] == "verified"
    assert len(result["_tool_evidence"]) == 2
    assert all(isinstance(item["result"], dict) for item in result["_tool_evidence"])
    assert any(
        item.get("reasoning_content") == "reasoning-1"
        for item in request_history[1]
        if item.get("role") == "assistant"
    )


def test_deepseek_client_fails_closed_when_key_is_missing():
    from app.agents.base import LLMNotConfiguredError

    with pytest.raises(LLMNotConfiguredError):
        get_deepseek_llm(SimpleNamespace(deepseek_api_key=None))
