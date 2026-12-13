"""Tenant-aware persistence and validation for configurable specialist agents."""
from __future__ import annotations

import re
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from psycopg import Connection

from app.audit import record_event

AGENT_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
RESERVED_AGENT_KEYS = frozenset({"recruiter", "research", "deepseek_reasoner", "business", "analyst", "support", "writer", "coder", "claude_codeur", "code_auditor", "legal_advisor", "security_auditor", "auditor"})
MCP_SERVER_KEYS = frozenset({
    "stripe", "flutterwave", "paystack", "llamaparse",
    "tavily", "firecrawl", "apollo", "hunter", "hubspot", "resend",
    "serper", "fal", "linkedin", "ayrshare",
    "linear", "jira", "slack", "postgres_readonly", "e2b",
    "google_drive", "gmail", "google_calendar", "github", "exa",
})
SENSITIVE_MCP_SERVERS = frozenset({"stripe", "flutterwave", "paystack", "resend", "gmail", "google_calendar", "hubspot", "linkedin", "ayrshare"})


def _validate(payload: dict[str, Any], *, creating: bool) -> dict[str, Any]:
    data = dict(payload)
    if "agent_key" in data:
        key = str(data["agent_key"]).strip()
        if not AGENT_KEY_RE.fullmatch(key):
            raise HTTPException(422, "Identifiant d'agent invalide.")
        if key in RESERVED_AGENT_KEYS:
            raise HTTPException(409, "Cet identifiant est réservé à un spécialiste historique de Harmonia.")
        data["agent_key"] = key
    elif creating:
        raise HTTPException(422, "agent_key est obligatoire.")

    for field, minimum, maximum in (
        ("name", 2, 120),
        ("supervisor_description", 10, 4000),
        ("system_prompt", 20, 30000),
    ):
        if field in data:
            value = data[field]
            if not isinstance(value, str) or not minimum <= len(value.strip()) <= maximum:
                raise HTTPException(422, f"Champ {field} invalide.")
            data[field] = value.strip()
        elif creating:
            raise HTTPException(422, f"Champ {field} obligatoire.")

    if "allowed_mcp_servers" in data:
        servers = data["allowed_mcp_servers"]
        if not isinstance(servers, list) or any(not isinstance(x, str) for x in servers):
            raise HTTPException(422, "allowed_mcp_servers doit être une liste de clés.")
        unknown = sorted(set(servers) - MCP_SERVER_KEYS)
        if unknown:
            raise HTTPException(422, f"Serveur MCP non autorisé dans le catalogue : {', '.join(unknown)}.")
        data["allowed_mcp_servers"] = sorted(set(servers))
        if set(data["allowed_mcp_servers"]) & SENSITIVE_MCP_SERVERS and data.get("requires_human_approval", True) is False:
            raise HTTPException(422, "Les agents disposant d’outils à effets externes doivent conserver la validation humaine.")

    if "rag_collection_id" in data and data["rag_collection_id"] is not None:
        value = str(data["rag_collection_id"]).strip()
        if not value or len(value) > 200:
            raise HTTPException(422, "rag_collection_id invalide.")
        data["rag_collection_id"] = value

    if "requires_human_approval" in data and not isinstance(data["requires_human_approval"], bool):
        raise HTTPException(422, "requires_human_approval doit être booléen.")
    if "is_active" in data and not isinstance(data["is_active"], bool):
        raise HTTPException(422, "is_active doit être booléen.")

    if "execution_mode" in data:
        if data["execution_mode"] != "react":
            raise HTTPException(422, "Seuls les agents ReAct configurables sont activés dans cette phase.")
    if "workflow_key" in data and data["workflow_key"] is not None:
        raise HTTPException(422, "Les sous-graphes ne sont pas activés dans cette phase ; workflow_key doit rester nul.")
    if data.get("execution_mode", "react") != "react":
        raise HTTPException(422, "Seuls les agents ReAct configurables sont activés dans cette phase.")
    if "config" in data and not isinstance(data["config"], dict):
        raise HTTPException(422, "config doit être un objet JSON.")
    if "config" in data:
        config = data["config"]
        allowed_roles = config.get("allowed_roles")
        valid_roles = {"owner", "admin", "member", "approver"}
        if allowed_roles is not None and (
            not isinstance(allowed_roles, list)
            or not allowed_roles
            or any(role not in valid_roles for role in allowed_roles)
        ):
            raise HTTPException(422, "config.allowed_roles doit contenir des rôles Harmonia autorisés.")
        routing_keywords = config.get("routing_keywords")
        if routing_keywords is not None and (
            not isinstance(routing_keywords, list)
            or len(routing_keywords) > 40
            or any(not isinstance(word, str) or not 2 <= len(word.strip()) <= 60 for word in routing_keywords)
        ):
            raise HTTPException(422, "config.routing_keywords doit être une liste de mots-clés courts.")
        allowed_mcp_tools = config.get("allowed_mcp_tools")
        if allowed_mcp_tools is not None:
            if (
                not isinstance(allowed_mcp_tools, list)
                or len(allowed_mcp_tools) > 100
                or any(
                    not isinstance(name, str)
                    or not re.fullmatch(r"[a-z][a-z0-9_]{1,127}", name)
                    for name in allowed_mcp_tools
                )
            ):
                raise HTTPException(422, "config.allowed_mcp_tools doit être une liste de noms d'outils MCP valides.")
            configured_servers = set(data.get("allowed_mcp_servers", []))
            if (creating and allowed_mcp_tools and not configured_servers) or (
                configured_servers
                and any(not any(name.startswith(f"{server}_") for server in configured_servers) for name in allowed_mcp_tools)
            ):
                raise HTTPException(422, "Chaque outil MCP autorisé doit appartenir à un serveur présent dans allowed_mcp_servers.")
            if allowed_mcp_tools and config.get("allow_mcp_data_egress") is not True:
                raise HTTPException(422, "L'utilisation MCP exige l'activation explicite de config.allow_mcp_data_egress.")
            config["allowed_mcp_tools"] = sorted(set(allowed_mcp_tools))
        if "allow_mcp_data_egress" in config and not isinstance(config["allow_mcp_data_egress"], bool):
            raise HTTPException(422, "config.allow_mcp_data_egress doit être booléen.")
    allowed = {
        "agent_key", "name", "supervisor_description", "system_prompt",
        "rag_collection_id", "allowed_mcp_servers", "requires_human_approval",
        "is_active", "execution_mode", "workflow_key", "config",
    }
    extra = set(data) - allowed
    if extra:
        raise HTTPException(422, f"Champs non modifiables : {', '.join(sorted(extra))}.")
    return data


def list_agents(conn: Connection, organization_id: UUID, *, include_inactive: bool = False) -> list[dict]:
    rows = conn.execute(
        """
        select distinct on (r.agent_key)
          r.id, r.agent_key, r.organization_id, r.name, r.supervisor_description,
          r.rag_collection_id, r.allowed_mcp_servers,
          r.requires_human_approval, r.is_active, r.execution_mode, r.workflow_key,
          r.config, r.created_at, r.updated_at
        from public.agents_registry r
        where r.organization_id is null or r.organization_id = %s
        order by r.agent_key, (r.organization_id = %s) desc nulls last, r.updated_at desc
        """,
        (organization_id, organization_id),
    ).fetchall()
    return [dict(row) for row in rows if include_inactive or row["is_active"]]


def get_agent(conn: Connection, organization_id: UUID, agent_key: str, *, active_only: bool = True) -> dict | None:
    row = conn.execute(
        """
        select id, agent_key, organization_id, name, supervisor_description, system_prompt,
               rag_collection_id, allowed_mcp_servers, requires_human_approval, is_active,
               execution_mode, workflow_key, config, created_at, updated_at
        from public.agents_registry
        where agent_key = %s and (organization_id = %s or organization_id is null)
        order by (organization_id = %s) desc nulls last
        limit 1
        """,
        (agent_key, organization_id, organization_id),
    ).fetchone()
    if row is None or (active_only and not row["is_active"]):
        return None
    return dict(row)


def create_agent(conn: Connection, *, organization_id: UUID, actor_id: UUID, payload: dict) -> dict:
    data = _validate(payload, creating=True)
    try:
        row = conn.execute(
            """
            insert into public.agents_registry
              (organization_id, agent_key, name, supervisor_description, system_prompt,
               rag_collection_id, allowed_mcp_servers, requires_human_approval, is_active,
               execution_mode, workflow_key, config, created_by)
            values (%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s::jsonb,%s)
            returning id, agent_key, organization_id, name, supervisor_description,
              system_prompt, rag_collection_id, allowed_mcp_servers, requires_human_approval,
              is_active, execution_mode, workflow_key, config, created_at, updated_at
            """,
            (
                organization_id, data["agent_key"], data["name"], data["supervisor_description"],
                data["system_prompt"], data.get("rag_collection_id"),
                __import__("json").dumps(data.get("allowed_mcp_servers", [])),
                data.get("requires_human_approval", True), data.get("is_active", True),
                data.get("execution_mode", "react"), data.get("workflow_key"),
                __import__("json").dumps(data.get("config", {})), actor_id,
            ),
        ).fetchone()
    except Exception as exc:
        if getattr(exc, "sqlstate", None) == "23505":
            raise HTTPException(409, "Un agent avec cet identifiant existe déjà dans cette organisation.") from None
        raise
    record_event(conn, organization_id, actor_id, "agent_registry.created", {"agent_key": data["agent_key"]})
    return dict(row)


def update_agent(conn: Connection, *, organization_id: UUID, actor_id: UUID, agent_key: str, payload: dict) -> dict:
    current = conn.execute(
        """
        select allowed_mcp_servers, requires_human_approval, execution_mode, workflow_key
        from public.agents_registry
        where organization_id = %s and agent_key = %s
        """,
        (organization_id, agent_key),
    ).fetchone()
    if current is None:
        raise HTTPException(404, "Agent personnalisé introuvable.")

    # Validate cross-field security invariants against the complete persisted configuration,
    # not only the fields present in a partial PATCH request.
    merged = dict(current)
    merged.update(payload)
    merged["agent_key"] = agent_key
    _validate(merged, creating=False)

    data = _validate(payload, creating=False)
    if "agent_key" in data and data["agent_key"] != agent_key:
        raise HTTPException(422, "L'identifiant d'un agent existant ne peut pas être modifié.")
    data.pop("agent_key", None)
    if not data:
        raise HTTPException(422, "Aucun champ à modifier.")
    columns = {
        "name": "name",
        "supervisor_description": "supervisor_description",
        "system_prompt": "system_prompt",
        "rag_collection_id": "rag_collection_id",
        "allowed_mcp_servers": "allowed_mcp_servers",
        "requires_human_approval": "requires_human_approval",
        "is_active": "is_active",
        "execution_mode": "execution_mode",
        "workflow_key": "workflow_key",
        "config": "config",
    }
    assignments, values = [], []
    import json
    for key, value in data.items():
        column = columns[key]
        assignments.append(f"{column} = %s::jsonb" if key in {"allowed_mcp_servers", "config"} else f"{column} = %s")
        values.append(json.dumps(value) if key in {"allowed_mcp_servers", "config"} else value)
    values.extend([organization_id, agent_key])
    row = conn.execute(
        f"""
        update public.agents_registry set {", ".join(assignments)}
        where organization_id = %s and agent_key = %s
        returning id, agent_key, organization_id, name, supervisor_description,
          system_prompt, rag_collection_id, allowed_mcp_servers, requires_human_approval,
          is_active, execution_mode, workflow_key, config, created_at, updated_at
        """,
        values,
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Agent personnalisé introuvable.")
    record_event(conn, organization_id, actor_id, "agent_registry.updated", {"agent_key": agent_key, "fields": sorted(data)})
    return dict(row)
