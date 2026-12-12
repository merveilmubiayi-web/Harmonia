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
    "linkedin": "linkedin",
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
    "jira": "jira",
    "ayrshare": "ayrshare",
}

MCP_TENANT_PROVIDERS = {**MCP_OAUTH_PROVIDERS, **MCP_API_KEY_PROVIDERS}

MCP_QUERY_HINTS = {
    "stripe": "La requête doit être une expression de recherche client Stripe, par exemple email:'personne@domaine.com'.",
    "flutterwave": "Fournissez un identifiant de transaction Flutterwave exact.",
    "paystack": "Fournissez un identifiant numérique de transaction Paystack exact.",
    "hunter": "Fournissez uniquement un nom de domaine, par exemple exemple.com.",
    "resend": "Fournissez un identifiant d’email Resend exact.",
    "jira": "Recherchez des tickets Jira Cloud dans le site Atlassian connecté.",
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
            return json.dumps(results[:5], ensure_ascii=False, default=str)

        return search

    def make_linkedin_profile():
        def profile() -> str:
            """Return the signed-in LinkedIn member's OpenID Connect profile only."""
            import httpx
            import psycopg
            from psycopg.rows import dict_row
            from app.access import get_active_membership
            from app.services.connectors import decrypt_token

            settings = get_settings()
            if not settings.database_url:
                raise RuntimeError("DATABASE_URL is required for tenant MCP connectors.")
            with psycopg.connect(
                settings.database_url,
                row_factory=dict_row,
                connect_timeout=10,
            ) as conn:
                if get_active_membership(conn, actor.id, organization_id) is None:
                    return json.dumps({"connected": False, "message": "Accès à cette organisation refusé."})
                row = conn.execute(
                    """select c.id, c.granted_scopes, cr.access_token_ciphertext
                       from public.connector_connections c
                       join public.connector_credentials cr on cr.connection_id=c.id
                       where c.organization_id=%s and c.provider='linkedin'
                         and c.status='connected'
                         and (c.scope='personal' and c.owner_user_id=%s or c.scope='organization')
                       order by case when c.scope='personal' then 0 else 1 end, c.updated_at desc
                       limit 1""",
                    (organization_id, actor.id),
                ).fetchone()
                if row is None:
                    return json.dumps({"connected": False, "message": "Connectez LinkedIn dans les paramètres Harmonia."})
                granted = set(row["granted_scopes"] or [])
                if not {"openid", "profile"}.issubset(granted):
                    return json.dumps({"connected": False, "message": "La connexion LinkedIn ne possède pas les autorisations OpenID profile requises."})
                token = decrypt_token(
                    bytes(row["access_token_ciphertext"]),
                    associated_data=str(row["id"]).encode(),
                )

            try:
                with httpx.Client(timeout=12) as client:
                    response = client.get(
                        "https://api.linkedin.com/v2/userinfo",
                        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                    )
                response.raise_for_status()
                data = response.json()
            except httpx.HTTPError:
                return json.dumps({"connected": False, "message": "LinkedIn est momentanément inaccessible ou la connexion doit être renouvelée."})
            # Strict response allowlist: never pass tokens or arbitrary provider payloads to the model.
            safe_profile = {
                key: data[key]
                for key in ("sub", "name", "given_name", "family_name", "email", "email_verified", "picture", "locale")
                if key in data and isinstance(data[key], (str, bool))
            }
            return json.dumps({"connected": True, "profile": safe_profile}, ensure_ascii=False)

        return profile

    for server_key, provider in supported.items():
        if provider == "ayrshare":
            def profile() -> str:
                """Read linked social network status for this tenant's Ayrshare profile."""
                return make_search("ayrshare")("profile")
            server.tool(
                name="ayrshare_profile",
                description="Consulte en lecture seule le profil Ayrshare connecté et les réseaux sociaux associés. Ne publie, ne programme et ne modifie aucun contenu.",
                annotations={"readOnlyHint": True, "destructiveHint": False},
            )(profile)
            continue
        if provider == "linkedin":
            server.tool(
                name="linkedin_profile",
                description=(
                    "Lit uniquement le profil LinkedIn du compte actuellement connecté via OpenID Connect. "
                    "Ne recherche pas les offres d'emploi et ne lit pas les messages."
                ),
                annotations={"readOnlyHint": True, "destructiveHint": False},
            )(make_linkedin_profile())
            continue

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
