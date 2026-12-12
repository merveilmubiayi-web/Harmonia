"""MCP server catalog and least-privilege adapter lifecycle.

Server endpoints and credentials are deployment configuration, never tenant-editable URLs.
"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from app.agents.specialists import AgentSpec
from app.config import get_settings
from app.services.agent_registry import MCP_SERVER_KEYS


class MCPConfigurationError(RuntimeError):
    """MCP catalog is invalid or a requested server is not configured."""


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
        if not isinstance(spec, dict) or not (spec.get("url") or spec.get("command")):
            raise MCPConfigurationError(f"Configuration MCP invalide pour {key}.")
        if spec.get("url") and not str(spec["url"]).startswith("https://"):
            raise MCPConfigurationError(f"Le serveur MCP distant {key} doit utiliser HTTPS.")
        if spec.get("command") and not isinstance(spec.get("args", []), list):
            raise MCPConfigurationError(f"Arguments stdio invalides pour {key}.")
    return servers


@asynccontextmanager
async def open_mcp_tools(allowed_server_keys: list[str]) -> AsyncIterator[list[Any]]:
    """Expose uniquement les outils des serveurs autorisés et effectivement configurés."""
    requested = set(allowed_server_keys)
    if not requested:
        yield []
        return
    if requested - MCP_SERVER_KEYS:
        raise MCPConfigurationError("L'agent demande un serveur MCP absent de la politique.")
    catalog = configured_mcp_servers()
    missing = requested - set(catalog)
    if missing:
        # Fail closed: never silently provide a partially privileged agent.
        raise MCPConfigurationError(f"Serveurs MCP non configurés : {', '.join(sorted(missing))}.")
    try:
        from langchain.mcp import MCPAdapter
    except ImportError:
        raise MCPConfigurationError('Dépendance MCP absente : installez langchain[mcp]>=1.4.0.') from None

    config = {"mcpServers": {key: catalog[key] for key in sorted(requested)}}
    async with MCPAdapter(config) as adapter:
        yield await adapter.list_tools()
