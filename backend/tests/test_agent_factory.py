import pytest

from app.agents.factory import SpecialistAgentFactory


class FakeLLM:
    def __init__(self, payload):
        self.payload = payload
        self.system = None
        self.user = None

    def complete_json(self, *, system, user):
        self.system = system
        self.user = user
        return self.payload


def configured_agent(**overrides):
    value = {
        "agent_key": "finance",
        "name": "Agent Finance",
        "system_prompt": "Tu es un spécialiste finance. Vérifie les montants.",
        "execution_mode": "react",
        "is_active": True,
        "requires_human_approval": True,
    }
    value.update(overrides)
    return value


def test_factory_executes_registry_prompt_and_returns_standard_agent_output():
    llm = FakeLLM({"summary": "Devis préparé", "findings": ["Total : 100 USD"]})
    result = SpecialistAgentFactory(llm).run(
        configured_agent(),
        instruction="Prépare un devis",
        previous_results=[{"agent": "research", "resultat": "Tarif confirmé"}],
        original_request="Prépare un devis pour le client",
    )
    assert result.summary == "Devis préparé"
    assert result.findings == ["Total : 100 USD"]
    assert "[AGENT CONFIGURÉ : finance]" in llm.system
    assert "Tu es un spécialiste finance" in llm.system
    assert "validation humaine durable" in llm.system
    assert "Prépare un devis pour le client" in llm.user


def test_factory_rejects_inactive_agent():
    with pytest.raises(LookupError):
        SpecialistAgentFactory(FakeLLM({})).run(
            configured_agent(is_active=False),
            instruction="x",
            previous_results=[],
            original_request="x",
        )


def test_factory_rejects_workflow_until_subgraph_phase():
    with pytest.raises(ValueError):
        SpecialistAgentFactory(FakeLLM({})).run(
            configured_agent(execution_mode="workflow"),
            instruction="x",
            previous_results=[],
            original_request="x",
        )


def test_factory_rejects_missing_system_prompt():
    with pytest.raises(ValueError):
        SpecialistAgentFactory(FakeLLM({})).run(
            configured_agent(system_prompt=""),
            instruction="x",
            previous_results=[],
            original_request="x",
        )


def test_factory_requires_configured_llm():
    from app.agents.base import LLMNotConfiguredError

    with pytest.raises(LLMNotConfiguredError):
        SpecialistAgentFactory(None).run(
            configured_agent(),
            instruction="x",
            previous_results=[],
            original_request="x",
        )

def test_factory_runs_explicit_mcp_tools_for_dynamic_specialist(monkeypatch):
    from contextlib import asynccontextmanager
    from app.agents import factory

    tool = object()
    calls = {}

    @asynccontextmanager
    async def fake_open_mcp_tools(servers, names, **kwargs):
        calls["connector_context"] = kwargs
        calls["servers"] = servers
        calls["names"] = names
        yield [tool]

    class ToolLLM(FakeLLM):
        async def acomplete_json_with_tools(self, *, system, user, tools):
            calls["tools"] = tools
            return {"summary": "Résultat MCP", "findings": ["Donnée vérifiée"]}

    monkeypatch.setattr(factory, "open_mcp_tools", fake_open_mcp_tools)
    config = configured_agent(
        allowed_mcp_servers=["github"],
        config={"allowed_mcp_tools": ["github_search_code"], "allow_mcp_data_egress": True},
    )
    result = SpecialistAgentFactory(ToolLLM({})).run(
        config,
        instruction="Recherche dans le dépôt",
        previous_results=[],
        original_request="Recherche le code",
    )
    assert result.summary == "Résultat MCP"
    assert calls["servers"] == ["github"]
    assert calls["names"] == ["github_search_code"]
    assert calls["tools"] == [tool]
    assert calls["connector_context"] == {"connector_actor": None, "organization_id": None}


def test_factory_preserves_existing_execution_when_only_server_metadata_is_present():
    result = SpecialistAgentFactory(FakeLLM({"summary": "Mode actuel préservé"})).run(
        configured_agent(allowed_mcp_servers=["github"]),
        instruction="x",
        previous_results=[],
        original_request="x",
    )
    assert result.summary == "Mode actuel préservé"
