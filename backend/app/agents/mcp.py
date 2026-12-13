"""MCP catalog, deployment-owned transports and fail-closed tool discovery.

Only explicitly allowlisted, read-only tools are exposed in this phase. MCP
servers and credentials are never configurable by tenant members.
"""
from __future__ import annotations

import ipaddress
import json
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any, AsyncIterator
from uuid import UUID

from app.auth import AuthUser
from urllib.parse import urlsplit

from app.config import get_settings
from app.services.agent_registry import MCP_SERVER_KEYS


class MCPConfigurationError(RuntimeError):
    """MCP catalog is invalid or a requested server/tool is not configured."""


MCP_SERVER_CATALOG: dict[str, dict[str, str]] = {
    "stripe": {"category": "payments", "risk": "critical", "access": "public_remote_endpoint_only"},
    "flutterwave": {"category": "payments", "risk": "critical", "access": "organization"},
    "paystack": {"category": "payments", "risk": "critical", "access": "organization"},
    "llamaparse": {"category": "documents", "risk": "medium", "access": "organization"},
    "tavily": {"category": "research", "risk": "low", "access": "organization"},
    "firecrawl": {"category": "research", "risk": "medium", "access": "organization"},
    "exa": {"category": "research", "risk": "low", "access": "deployment"},
    "apollo": {"category": "sales", "risk": "high", "access": "organization"},
    "hunter": {"category": "sales", "risk": "medium", "access": "organization"},
    "hubspot": {"category": "crm", "risk": "high", "access": "organization"},
    "resend": {"category": "communication", "risk": "high", "access": "organization"},
    "serper": {"category": "research", "risk": "low", "access": "organization"},
    "fal": {"category": "media", "risk": "medium", "access": "organization"},
    "linkedin": {"category": "professional_network", "risk": "high", "access": "organization"},
    "ayrshare": {"category": "social", "risk": "high", "access": "organization"},
    "linear": {"category": "project_management", "risk": "medium", "access": "organization"},
    "jira": {"category": "project_management", "risk": "medium", "access": "organization"},
    "slack": {"category": "communication", "risk": "high", "access": "organization"},
    "postgres_readonly": {"category": "database", "risk": "high", "access": "organization"},
    "e2b": {"category": "sandbox", "risk": "high", "access": "organization"},
    "google_drive": {"category": "documents", "risk": "high", "access": "organization"},
    "gmail": {"category": "communication", "risk": "high", "access": "organization"},
    "google_calendar": {"category": "planning", "risk": "high", "access": "organization"},
    "github": {"category": "development", "risk": "high", "access": "organization"},
}


MCP_OAUTH_CLIENT_FIELDS: dict[str, tuple[str, str]] = {
    "google_drive": ("google_client_id", "google_client_secret"),
    "gmail": ("google_client_id", "google_client_secret"),
    "google_calendar": ("google_client_id", "google_client_secret"),
    "github": ("github_client_id", "github_client_secret"),
    "slack": ("slack_client_id", "slack_client_secret"),
    "hubspot": ("hubspot_client_id", "hubspot_client_secret"),
    "linkedin": ("linkedin_client_id", "linkedin_client_secret"),
}


def catalog_snapshot() -> list[dict[str, Any]]:
    """Return non-secret deployment readiness; tenant OAuth tokens are never exposed."""
    from app.agents.mcp_connectors import MCP_API_KEY_PROVIDERS

    settings = get_settings()
    remote_configured = set(configured_mcp_servers())
    items = []
    for key in sorted(MCP_SERVER_KEYS):
        oauth_fields = MCP_OAUTH_CLIENT_FIELDS.get(key)
        oauth_configured = bool(
            oauth_fields
            and getattr(settings, oauth_fields[0], None)
            and getattr(settings, oauth_fields[1], None)
        )
        tenant_oauth_bridge = key in MCP_OAUTH_CLIENT_FIELDS
        tenant_api_key_bridge = key in MCP_API_KEY_PROVIDERS
        tenant_bridge = tenant_oauth_bridge or tenant_api_key_bridge
        deployment_ready = key == "exa" and bool(getattr(settings, "exa_api_key", None))
        remote_ready = key in remote_configured
        if remote_ready:
            readiness = "remote_endpoint_configured"
        elif tenant_oauth_bridge and oauth_configured:
            readiness = "tenant_oauth_ready"
        elif tenant_oauth_bridge:
            readiness = "oauth_application_setup_required"
        elif tenant_api_key_bridge:
            readiness = "tenant_api_key_ready"
        elif deployment_ready:
            readiness = "deployment_api_key_ready"
        else:
            readiness = "adapter_pending"
        available_tools = (
            ["exa_search", "fetch_url", "exa_find_similar"] if key == "exa"
            else ["linkedin_profile"] if key == "linkedin"
            else ["ayrshare_profile"] if key == "ayrshare"
            else [f"{key}_search"] if tenant_bridge else []
        )
        items.append({
            "key": key,
            **MCP_SERVER_CATALOG[key],
            "configured": remote_ready or oauth_configured or tenant_api_key_bridge or deployment_ready,
            "runtime_available": remote_ready or oauth_configured or tenant_api_key_bridge or deployment_ready,
            "tenant_oauth_bridge": tenant_oauth_bridge,
            "tenant_api_key_bridge": tenant_api_key_bridge,
            "tenant_connection_required": tenant_bridge,
            "available_tools": available_tools,
            "readiness": readiness,
            "tool_execution": "explicit_allowlist_read_only",
            "write_actions_enabled": False,
        })
    return items


def configured_mcp_servers() -> dict[str, dict[str, Any]]:
    raw = get_settings().mcp_servers_json
    if not raw:
        return {}
    try:
        payload = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        raise MCPConfigurationError("MCP_SERVERS_JSON n'est pas un JSON valide.") from None
    servers = payload.get("mcpServers") if isinstance(payload, dict) else None
    if not isinstance(servers, dict):
        raise MCPConfigurationError("MCP_SERVERS_JSON doit contenir un objet mcpServers.")
    unknown = set(servers) - MCP_SERVER_KEYS
    if unknown:
        raise MCPConfigurationError("Le catalogue MCP contient des clés non autorisées.")
    for key, spec in servers.items():
        if not isinstance(spec, dict) or not isinstance(spec.get("url"), str):
            raise MCPConfigurationError(f"Le serveur MCP {key} doit utiliser un endpoint HTTPS distant.")
        parsed_url = urlsplit(spec["url"])
        if parsed_url.scheme != "https" or not parsed_url.hostname:
            raise MCPConfigurationError(f"Le serveur MCP distant {key} doit utiliser HTTPS.")
        if parsed_url.username or parsed_url.password or parsed_url.query or parsed_url.fragment:
            raise MCPConfigurationError(f"URL MCP invalide pour {key}; aucun secret, paramètre ou fragment ne doit figurer dans l'URL.")
        hostname = parsed_url.hostname.lower()
        if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith((".local", ".internal")):
            raise MCPConfigurationError(f"Le serveur MCP {key} doit utiliser un hôte public.")
        try:
            address = ipaddress.ip_address(hostname)
        except ValueError:
            address = None
        if address is not None and (not address.is_global):
            raise MCPConfigurationError(f"Le serveur MCP {key} ne peut pas cibler une adresse IP privée ou réservée.")
        if set(spec) - {"url", "transport"}:
            raise MCPConfigurationError(f"Options non prises en charge pour le serveur MCP distant {key}.")
    return servers


def _tool_is_read_only(tool: Any) -> bool:
    metadata = getattr(tool, "metadata", None) or {}
    mcp_metadata = metadata.get("mcp", {}) if isinstance(metadata, dict) else {}
    tool_metadata = mcp_metadata.get("tool", {}) if isinstance(mcp_metadata, dict) else {}
    annotations = tool_metadata.get("annotations", {}) if isinstance(tool_metadata, dict) else {}
    return isinstance(annotations, dict) and annotations.get("read_only_hint") is True and annotations.get("destructive_hint") is not True


@asynccontextmanager
async def open_mcp_tools(
    allowed_server_keys: list[str],
    allowed_tool_names: list[str],
    *,
    connector_actor: AuthUser | None = None,
    organization_id: UUID | None = None,
) -> AsyncIterator[list[Any]]:
    """Connect only requested servers and expose exact, explicitly allowed read tools."""
    declared_servers = set(allowed_server_keys)
    tool_allowlist = set(allowed_tool_names)
    if not declared_servers:
        if tool_allowlist:
            raise MCPConfigurationError("Une liste d'outils MCP exige au moins un serveur autorisé.")
        yield []
        return
    if declared_servers - MCP_SERVER_KEYS:
        raise MCPConfigurationError("L'agent demande un serveur MCP absent de la politique.")
    if not tool_allowlist:
        yield []
        return
    if any(
        not any(name.startswith(f"{server}_") for server in declared_servers)
        and not ("exa" in declared_servers and name == "fetch_url")
        for name in tool_allowlist
    ):
        raise MCPConfigurationError("La liste d'outils contient un outil qui ne correspond pas aux serveurs autorisés.")
    requested = {
        server for server in declared_servers
        if any(name.startswith(f"{server}_") for name in tool_allowlist)
        or (server == "exa" and "fetch_url" in tool_allowlist)
    }
    from app.agents.mcp_connectors import MCP_TENANT_PROVIDERS
    deployment_requested = requested & {"exa"}
    local_requested = requested & set(MCP_TENANT_PROVIDERS) if connector_actor and organization_id else set()
    remote_requested = requested - local_requested - deployment_requested
    catalog = configured_mcp_servers()
    missing = remote_requested - set(catalog)
    if missing:
        raise MCPConfigurationError(f"Serveurs MCP non configurés : {', '.join(sorted(missing))}.")
    try:
        from langchain.mcp import MCPAdapter
    except ImportError:
        raise MCPConfigurationError('Dépendance MCP absente : installez langchain[mcp]>=1.4.0.') from None

    async with AsyncExitStack() as stack:
        discovered: list[Any] = []
        if local_requested:
            from app.agents.mcp_connectors import build_tenant_mcp_server
            server = build_tenant_mcp_server(
                sorted(local_requested),
                actor=connector_actor,
                organization_id=organization_id,
            )
            if server is not None:
                adapter = await stack.enter_async_context(MCPAdapter(server))
                discovered.extend(await adapter.list_tools())
        if deployment_requested:
            from app.agents.mcp_connectors import build_exa_mcp_server
            exa_server = build_exa_mcp_server()
            exa_adapter = await stack.enter_async_context(MCPAdapter(exa_server))
            discovered.extend(await exa_adapter.list_tools())
        if remote_requested:
            config = {"mcpServers": {key: catalog[key] for key in sorted(remote_requested)}}
            adapter = await stack.enter_async_context(MCPAdapter(config))
            discovered.extend(await adapter.list_tools())

        discovered_by_name = {tool.name: tool for tool in discovered}
        unknown = tool_allowlist - set(discovered_by_name)
        if unknown:
            raise MCPConfigurationError("Un ou plusieurs outils autorisés ne sont pas exposés par les serveurs configurés.")
        selected = [discovered_by_name[name] for name in sorted(tool_allowlist)]
        unsafe = [tool.name for tool in selected if not _tool_is_read_only(tool)]
        if unsafe:
            raise MCPConfigurationError("Un outil demandé n'est pas explicitement déclaré en lecture seule.")
        yield selected
