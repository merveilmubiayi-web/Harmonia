"""Tenant-scoped in-process MCP tools backed by Harmonia's encrypted connector vault.

Only bounded read/search operations are exposed. Every invocation
opens its own database connection and resolves credentials for the requesting
organization and user; secrets never enter the model or tool schema.
"""
from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from app.auth import AuthUser
from app.config import get_settings

# Providers already implemented in connectors.py with OAuth or API-key vault
# storage, tenant membership checks, and read-only search functions.
MCP_OAUTH_PROVIDERS: dict[str, str] = {
    "google_drive": "google_drive",
    "gmail": "gmail",
    "google_calendar": "google_calendar",
    "github": "github",
    "slack": "slack",
    "hubspot": "hubspot",
}

MCP_API_KEY_PROVIDERS: dict[str, str] = {
    "tavily": "tavily",
    "firecrawl": "firecrawl",
    "serper": "serper",
    "apollo": "apollo",
    "linear": "linear",
    "stripe": "stripe",
    "flutterwave": "flutterwave",
    "paystack": "paystack",
    "hunter": "hunter",
    "resend": "resend",
}

MCP_TENANT_PROVIDERS = {**MCP_OAUTH_PROVIDERS, **MCP_API_KEY_PROVIDERS}

MCP_QUERY_HINTS = {
    "stripe": "La requête doit être une expression de recherche client Stripe, par exemple email:'personne@domaine.com'.",
    "flutterwave": "Fournissez un identifiant de transaction Flutterwave exact.",
    "paystack": "Fournissez un identifiant numérique de transaction Paystack exact.",
    "hunter": "Fournissez uniquement un nom de domaine, par exemple exemple.com.",
    "resend": "Fournissez un identifiant d’email Resend exact.",
}


def build_tenant_mcp_server(
    server_keys: list[str],
    *,
    actor: AuthUser,
    organization_id: UUID,
) -> Any:
    """Build a FastMCP server whose tools use only this tenant's active connector grants."""
    from fastmcp import FastMCP

    supported = {
        key: MCP_TENANT_PROVIDERS[key]
        for key in sorted(set(server_keys))
        if key in MCP_TENANT_PROVIDERS
    }
    if not supported:
        return None

    server = FastMCP("harmonia-tenant-connectors")

    def make_search(provider: str):
        def search(query: str) -> str:
            # Import lazily to keep the MCP catalogue independent from DB drivers.
            import psycopg
            from psycopg.rows import dict_row
            from app.services.connectors import search_available_sources

            settings = get_settings()
            if not settings.database_url:
                raise RuntimeError("DATABASE_URL is required for tenant MCP connectors.")
            with psycopg.connect(
                settings.database_url,
                row_factory=dict_row,
                connect_timeout=10,
            ) as conn:
                results = search_available_sources(
                    conn,
                    actor,
                    organization_id,
                    query[:300],
                    agent_key=None,
                    provider_filter={provider},
                )
            selected = results[:5]
            # Return only bounded, non-secret search results.
            return json.dumps(selected, ensure_ascii=False, default=str)

        return search

    for server_key, provider in supported.items():
        server.tool(
            name=f"{server_key}_search",
            description=(
                f"Recherche en lecture seule dans le connecteur {_provider_label(provider)} "
                "de l'organisation actuellement autorisée. N'accède qu'aux identifiants "
                "chiffrés actifs de cette organisation ou de cet utilisateur. "
                + MCP_QUERY_HINTS.get(provider, "Les résultats sont limités et en lecture seule.")
            ),
            annotations={"readOnlyHint": True, "destructiveHint": False},
        )(make_search(provider))

    return server


def _provider_label(provider: str) -> str:
    return {
        "google_drive": "Google Drive",
        "gmail": "Gmail",
        "google_calendar": "Google Calendar",
        "github": "GitHub",
        "slack": "Slack",
        "hubspot": "HubSpot",
        "notion": "Notion",
        "tavily": "Tavily",
        "firecrawl": "Firecrawl",
        "serper": "Serper",
        "apollo": "Apollo",
        "linear": "Linear",
    }.get(provider, provider)
