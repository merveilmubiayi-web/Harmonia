import sys
from types import SimpleNamespace
from uuid import uuid4

from app.agents import mcp_api_connectors


class FakeFastMCP:
    def __init__(self, name):
        self.name = name
        self.tools = {}

    def tool(self, *, name, description, annotations):
        def register(fn):
            self.tools[name] = {"fn": fn, "description": description, "annotations": annotations}
            return fn
        return register


def test_tenant_api_mcp_server_exposes_exact_read_tools(monkeypatch):
    fake = FakeFastMCP("unused")
    monkeypatch.setitem(sys.modules, "fastmcp", SimpleNamespace(FastMCP=lambda name: fake))
    server = mcp_api_connectors.build_tenant_api_mcp_server(
        ["tavily", "firecrawl", "apollo", "hunter", "serper", "stripe"],
        actor=SimpleNamespace(id=uuid4()),
        organization_id=uuid4(),
    )
    assert server is fake
    assert set(server.tools) == {
        "tavily_search",
        "firecrawl_scrape",
        "apollo_search",
        "hunter_domain_search",
        "serper_search",
    }
    for tool in server.tools.values():
        assert tool["annotations"] == {"readOnlyHint": True, "destructiveHint": False}


def test_api_mcp_search_does_not_return_provider_secrets(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            pass
        def json(self):
            return {"organic": [{"title": "Example", "link": "https://example.com", "snippet": "Public result"}]}

    class FakeClient:
        def __init__(self, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def post(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(mcp_api_connectors.httpx, "Client", FakeClient)
    result = mcp_api_connectors._search_provider("serper", {"api_key": "never-expose"}, "test")
    assert result["results"][0]["title"] == "Example"
    assert "never-expose" not in str(result)
