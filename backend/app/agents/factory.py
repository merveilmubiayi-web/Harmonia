"""Build specialist LangGraph agents from persisted configuration."""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator
from uuid import UUID

from psycopg import Connection

from app.agents.mcp import open_mcp_tools
from app.agents.specialists import OUTPUT_RULES
from app.services.agent_registry import get_agent


class SpecialistAgentFactory:
    """Factory for configured ReAct specialists and allowlisted workflow subgraphs.

    The caller supplies a LangChain chat model; the current legacy LLMClient remains
    untouched until the model-provider bridge is validated independently.
    """

    def __init__(self, conn: Connection, organization_id: UUID):
        self._conn = conn
        self._organization_id = organization_id

    @asynccontextmanager
    async def open_agent(
        self,
        agent_key: str,
        *,
        model: Any,
    ) -> AsyncIterator[Any]:
        config = get_agent(self._conn, self._organization_id, agent_key)
        if config is None:
            raise LookupError(f"Agent inconnu ou désactivé : {agent_key}")
        if config["execution_mode"] == "legacy":
            raise ValueError("Cet agent utilise encore son exécuteur historique.")
        if config["execution_mode"] == "workflow":
            raise ValueError(
                "Le sous-graphe demandé doit être résolu par le registre de workflows autorisés."
            )
        try:
            from langgraph.prebuilt import create_react_agent
        except ImportError:
            raise RuntimeError("La dépendance langgraph-prebuilt est indisponible.") from None

        async with open_mcp_tools(config.get("allowed_mcp_servers") or []) as tools:
            prompt = (
                f"[AGENT:{config['agent_key']}]\n{config['name']}\n"
                f"{config['system_prompt']}\n\n{OUTPUT_RULES}"
            )
            graph = create_react_agent(model, tools, prompt=prompt)
            yield graph
