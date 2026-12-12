import asyncio
import json
from types import SimpleNamespace

import pytest

from app.agents import mcp


def run(coro):
    return asyncio.run(coro)


def test_catalog_covers_every_registered_server():
    from app.services.agent_registry import MCP_SERVER_KEYS

    assert {item["key"] for item in mcp.catalog_snapshot()} == set(MCP_SERVER_KEYS)


def test_server_configuration_is_empty_when_no_deployment_catalog(monkeypatch):
    monkeypatch.setattr(mcp, "get_settings", lambda: SimpleNamespace(mcp_servers_json=None))
    assert mcp.configured_mcp_servers() == {}


@pytest.mark.parametrize("raw", ["{", "[]", '{"servers": {}}'])
def test_invalid_server_catalog_fails_closed(monkeypatch, raw):
    monkeypatch.setattr(mcp, "get_settings", lambda: SimpleNamespace(mcp_servers_json=raw))
    with pytest.raises(mcp.MCPConfigurationError):
        mcp.configured_mcp_servers()


def test_unknown_server_is_rejected(monkeypatch):
    monkeypatch.setattr(
        mcp, "get_settings",
        lambda: SimpleNamespace(mcp_servers_json=json.dumps({"mcpServers": {"unknown": {"url": "https://example.com/mcp"}}})),
    )
    with pytest.raises(mcp.MCPConfigurationError, match="clés non autorisées"):
        mcp.configured_mcp_servers()


@pytest.mark.parametrize("url", ["http://example.com/mcp", "https://user:secret@example.com/mcp", "https://example.com/mcp?token=secret", "https://127.0.0.1/mcp"])
def test_remote_server_must_use_safe_https_url(monkeypatch, url):
    monkeypatch.setattr(
        mcp, "get_settings",
        lambda: SimpleNamespace(mcp_servers_json=json.dumps({"mcpServers": {"github": {"url": url}}})),
    )
    with pytest.raises(mcp.MCPConfigurationError):
        mcp.configured_mcp_servers()


def test_stdio_server_arguments_must_be_strings(monkeypatch):
    monkeypatch.setattr(
        mcp, "get_settings",
        lambda: SimpleNamespace(mcp_servers_json=json.dumps({"mcpServers": {"github": {"command": "python", "args": [1]}}})),
    )
    with pytest.raises(mcp.MCPConfigurationError):
        mcp.configured_mcp_servers()


def test_tool_must_have_explicit_read_only_annotation():
    read_tool = SimpleNamespace(metadata={"mcp": {"tool": {"annotations": {"read_only_hint": True}}}})
    write_tool = SimpleNamespace(metadata={"mcp": {"tool": {"annotations": {"read_only_hint": False}}}})
    unknown_tool = SimpleNamespace(metadata={})
    destructive_tool = SimpleNamespace(metadata={"mcp": {"tool": {"annotations": {"read_only_hint": True, "destructive_hint": True}}}})
    assert mcp._tool_is_read_only(read_tool)
    assert not mcp._tool_is_read_only(write_tool)
    assert not mcp._tool_is_read_only(unknown_tool)
    assert not mcp._tool_is_read_only(destructive_tool)


def test_open_mcp_tools_returns_empty_without_explicit_tool_allowlist():
    async def scenario():
        async with mcp.open_mcp_tools(["github"], []) as tools:
            assert tools == []
    run(scenario())


def test_open_mcp_tools_rejects_tool_from_unapproved_server():
    async def scenario():
        with pytest.raises(mcp.MCPConfigurationError, match="ne correspond pas"):
            async with mcp.open_mcp_tools(["github"], ["slack_search_messages"]):
                pass
    run(scenario())


def test_open_mcp_tools_discovers_and_exposes_only_exact_read_tools(monkeypatch):
    class FakeTool:
        def __init__(self, name, readonly):
            self.name = name
            self.description = "Test tool"
            self.args_schema = {"type": "object", "properties": {}}
            self.metadata = {"mcp": {"tool": {"annotations": {"read_only_hint": readonly}}}}

    class FakeAdapter:
        def __init__(self, config):
            self.config = config

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def list_tools(self):
            return [FakeTool("github_search_code", True), FakeTool("github_delete_repo", False)]

    monkeypatch.setattr(mcp, "configured_mcp_servers", lambda: {"github": {"url": "https://example.com/mcp"}})
    monkeypatch.setattr("langchain.mcp.MCPAdapter", FakeAdapter)

    async def scenario():
        async with mcp.open_mcp_tools(["github"], ["github_search_code"]) as tools:
            assert [tool.name for tool in tools] == ["github_search_code"]
    run(scenario())


def test_open_mcp_tools_rejects_unknown_or_write_tool(monkeypatch):
    class FakeTool:
        name = "github_delete_repo"
        description = "Delete repository"
        args_schema = {"type": "object", "properties": {}}
        metadata = {"mcp": {"tool": {"annotations": {"read_only_hint": False, "destructive_hint": True}}}}

    class FakeAdapter:
        def __init__(self, config):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def list_tools(self):
            return [FakeTool()]

    monkeypatch.setattr(mcp, "configured_mcp_servers", lambda: {"github": {"url": "https://example.com/mcp"}})
    monkeypatch.setattr("langchain.mcp.MCPAdapter", FakeAdapter)

    async def scenario():
        with pytest.raises(mcp.MCPConfigurationError, match="lecture seule"):
            async with mcp.open_mcp_tools(["github"], ["github_delete_repo"]):
                pass
    run(scenario())

def test_catalog_reports_tenant_oauth_readiness_without_exposing_credentials(monkeypatch):
    from app.services.agent_registry import MCP_SERVER_KEYS

    monkeypatch.setattr(
        mcp, "get_settings",
        lambda: SimpleNamespace(
            mcp_servers_json=None,
            google_client_id="google-id",
            google_client_secret="google-secret",
            github_client_id="github-id",
            github_client_secret="github-secret",
            slack_client_id=None,
            slack_client_secret=None,
            hubspot_client_id=None,
            hubspot_client_secret=None,
            linkedin_client_id="linkedin-id",
            linkedin_client_secret="linkedin-secret",
        ),
    )
    items = {item["key"]: item for item in mcp.catalog_snapshot()}
    assert set(items) == set(MCP_SERVER_KEYS)
    assert items["google_drive"]["readiness"] == "tenant_oauth_ready"
    assert items["gmail"]["runtime_available"] is True
    assert items["github"]["tenant_connection_required"] is True
    assert items["linkedin"]["readiness"] == "tenant_oauth_ready"
    assert items["linkedin"]["available_tools"] == ["linkedin_profile"]
    assert items["jira"]["readiness"] == "tenant_api_key_ready"
    assert items["jira"]["available_tools"] == ["jira_search"]
    assert items["ayrshare"]["readiness"] == "tenant_api_key_ready"
    assert items["ayrshare"]["available_tools"] == ["ayrshare_profile"]
    assert items["slack"]["readiness"] == "oauth_application_setup_required"
    assert items["stripe"]["readiness"] == "tenant_api_key_ready"
    assert items["stripe"]["available_tools"] == ["stripe_search"]
    assert items["e2b"]["readiness"] == "adapter_pending"
    assert items["tavily"]["readiness"] == "tenant_api_key_ready"
    assert items["tavily"]["tenant_api_key_bridge"] is True
    assert items["tavily"]["available_tools"] == ["tavily_search"]
    assert items["linear"]["runtime_available"] is True
    serialized = json.dumps(items)
    assert "google-secret" not in serialized
    assert "github-secret" not in serialized
    assert "linkedin-secret" not in serialized
    assert all(item["write_actions_enabled"] is False for item in items.values())

