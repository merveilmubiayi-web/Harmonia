import sys
from types import SimpleNamespace
from uuid import uuid4

from app.agents import mcp_connectors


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


def test_tenant_server_exposes_only_supported_oauth_read_tools(monkeypatch):
    fake = FakeFastMCP("unused")
    monkeypatch.setitem(sys.modules, "fastmcp", SimpleNamespace(FastMCP=lambda name: fake))

    server = mcp_connectors.build_tenant_mcp_server(
        ["google_drive", "gmail", "stripe", "github"],
        actor=SimpleNamespace(id=uuid4(), email="member@example.test"),
        organization_id=uuid4(),
    )

    assert server is fake
    assert set(server.tools) == {
        "google_drive_search",
        "gmail_search",
        "github_search",
    }
    for item in server.tools.values():
        assert item["annotations"] == {
            "readOnlyHint": True,
            "destructiveHint": False,
        }
        assert "lecture seule" in item["description"]


def test_tenant_server_returns_none_when_no_oauth_provider_is_supported(monkeypatch):
    fake = FakeFastMCP("unused")
    monkeypatch.setitem(sys.modules, "fastmcp", SimpleNamespace(FastMCP=lambda name: fake))
    assert mcp_connectors.build_tenant_mcp_server(
        ["stripe", "linkedin"],
        actor=SimpleNamespace(id=uuid4(), email="member@example.test"),
        organization_id=uuid4(),
    ) is None

def test_tenant_server_exposes_api_key_mcp_tools(monkeypatch):
    fake = FakeFastMCP("unused")
    monkeypatch.setitem(sys.modules, "fastmcp", SimpleNamespace(FastMCP=lambda name: fake))
    server = mcp_connectors.build_tenant_mcp_server(
        ["tavily", "firecrawl", "serper", "apollo", "linear", "stripe", "flutterwave", "paystack", "hunter", "resend"],
        actor=SimpleNamespace(id=uuid4(), email="member@example.test"),
        organization_id=uuid4(),
    )
    assert server is fake
    assert set(server.tools) == {
        "tavily_search", "firecrawl_search", "serper_search", "apollo_search", "linear_search",
        "stripe_search", "flutterwave_search", "paystack_search", "hunter_search", "resend_search"
    }
    assert all(item["annotations"]["readOnlyHint"] is True for item in server.tools.values())
    assert all(item["annotations"]["destructiveHint"] is False for item in server.tools.values())
