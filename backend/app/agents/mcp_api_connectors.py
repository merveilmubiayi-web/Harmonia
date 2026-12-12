"""Tenant-scoped API-key MCP tools.

Credentials are decrypted only inside the backend for the authenticated
organization/user. This initial batch exposes read/search operations only.
"""
from __future__ import annotations

import json
import ipaddress
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from app.auth import AuthUser
from app.config import get_settings

MCP_API_KEY_PROVIDERS = frozenset({"tavily", "firecrawl", "apollo", "hunter", "serper"})


def _search_provider(provider: str, credentials: dict[str, str], query: str) -> dict[str, Any]:
    q = query.strip()[:300]
    if not q:
        return {"results": []}
    key = credentials["api_key"]
    try:
        with httpx.Client(timeout=25) as client:
            if provider == "tavily":
                response = client.post(
                    "https://api.tavily.com/search",
                    json={"api_key": key, "query": q, "max_results": 5, "search_depth": "basic"},
                )
                response.raise_for_status()
                data = response.json()
                return {"results": [
                    {"title": x.get("title"), "url": x.get("url"), "excerpt": (x.get("content") or "")[:1200]}
                    for x in data.get("results", [])[:5]
                ]}
            if provider == "firecrawl":
                parsed = urlsplit(q)
                if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
                    raise ValueError("Firecrawl requires a public HTTPS URL.")
                host = parsed.hostname.lower()
                if host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".internal")):
                    raise ValueError("Private and local URLs are not allowed.")
                try:
                    address = ipaddress.ip_address(host)
                except ValueError:
                    address = None
                if address is not None and not address.is_global:
                    raise ValueError("Private and local URLs are not allowed.")
                response = client.post(
                    "https://api.firecrawl.dev/v2/scrape",
                    headers={"Authorization": f"Bearer {key}"},
                    json={"url": q, "formats": ["markdown"]},
                )
                response.raise_for_status()
                data = response.json().get("data") or {}
                metadata = data.get("metadata") or {}
                return {"results": [{
                    "title": metadata.get("title") or q,
                    "url": metadata.get("sourceURL") or q,
                    "excerpt": (data.get("markdown") or "")[:2000],
                }]}
            if provider == "apollo":
                response = client.post(
                    "https://api.apollo.io/api/v1/mixed_people/api_search",
                    headers={"x-api-key": key, "Content-Type": "application/json"},
                    json={"q_keywords": q, "page": 1, "per_page": 5},
                )
                response.raise_for_status()
                data = response.json()
                people = data.get("people") or []
                return {"results": [
                    {
                        "title": " ".join(filter(None, [p.get("name"), p.get("title")])),
                        "url": p.get("linkedin_url"),
                        "excerpt": " · ".join(filter(None, [(p.get("organization") or {}).get("name"), p.get("city"), p.get("country")])),
                    }
                    for p in people[:5]
                ]}
            if provider == "hunter":
                domain = q.removeprefix("https://").removeprefix("http://").split("/")[0].split(":")[0]
                if not domain or " " in domain or "." not in domain:
                    raise ValueError("Hunter domain search requires a domain name.")
                response = client.get(
                    "https://api.hunter.io/v2/domain-search",
                    params={"domain": domain, "api_key": key, "limit": 5},
                )
                response.raise_for_status()
                data = response.json().get("data") or {}
                return {"results": [
                    {
                        "title": item.get("value"),
                        "url": item.get("sources", [{}])[0].get("uri") if item.get("sources") else None,
                        "excerpt": f"{item.get('first_name') or ''} {item.get('last_name') or ''} · {item.get('position') or ''}"[:500],
                    }
                    for item in (data.get("emails") or [])[:5]
                ]}
            if provider == "serper":
                response = client.post(
                    "https://google.serper.dev/search",
                    headers={"X-API-KEY": key, "Content-Type": "application/json"},
                    json={"q": q, "num": 5},
                )
                response.raise_for_status()
                data = response.json()
                return {"results": [
                    {"title": x.get("title"), "url": x.get("link"), "excerpt": (x.get("snippet") or "")[:1200]}
                    for x in data.get("organic", [])[:5]
                ]}
    except ValueError:
        raise
    except Exception:
        # Provider response bodies may contain sensitive data; never forward them.
        raise RuntimeError(f"Le connecteur {provider} n'a pas pu terminer la recherche.") from None
    raise RuntimeError("Connecteur API non pris en charge.")


def build_tenant_api_mcp_server(
    server_keys: list[str],
    *,
    actor: AuthUser,
    organization_id: UUID,
) -> Any:
    """Build read-only MCP tools backed by this tenant's encrypted API keys."""
    from fastmcp import FastMCP

    supported = sorted(set(server_keys) & MCP_API_KEY_PROVIDERS)
    if not supported:
        return None

    server = FastMCP("harmonia-tenant-api-connectors")

    def make_tool(provider: str):
        def search(query: str) -> str:
            import psycopg
            from psycopg.rows import dict_row
            from app.services.connectors import load_api_key_credentials

            database_url = get_settings().database_url
            if not database_url:
                raise RuntimeError("DATABASE_URL is required for tenant MCP connectors.")
            with psycopg.connect(database_url, row_factory=dict_row, connect_timeout=10) as conn:
                credentials = load_api_key_credentials(conn, actor, organization_id, provider)
            return json.dumps(_search_provider(provider, credentials, query), ensure_ascii=False)

        return search

    descriptions = {
        "tavily": "Recherche web via Tavily. Cette opération peut consommer les crédits API du compte.",
        "firecrawl": "Extrait le contenu Markdown d'une URL HTTPS publique via Firecrawl. Cette opération peut consommer des crédits API.",
        "apollo": "Recherche des profils professionnels via Apollo. Cette opération peut consommer des crédits API.",
        "hunter": "Recherche les adresses e-mail publiques associées à un domaine via Hunter. Cette opération peut consommer des crédits API.",
        "serper": "Recherche web via Google/Serper. Cette opération peut consommer des crédits API.",
    }
    for provider in supported:
        server.tool(
            name=f"{provider}_{'scrape' if provider == 'firecrawl' else 'search' if provider in {'tavily', 'apollo', 'serper'} else 'domain_search'}",
            description=descriptions[provider],
            annotations={"readOnlyHint": True, "destructiveHint": False},
        )(make_tool(provider))
    return server
