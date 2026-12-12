from types import SimpleNamespace
from uuid import uuid4

from app.orchestrator import graph as mission_graph
from app.permissions import Role


class FakeLLM:
    def complete_json(self, *, system, user):
        assert "Tu es un spécialiste finance" in system
        return {"summary": "Analyse financière terminée", "findings": ["Budget vérifié"]}


class FakeConnection:
    def commit(self):
        pass


def test_atlas_executes_registry_agent_through_factory(monkeypatch):
    config = {
        "agent_key": "finance",
        "name": "Agent Finance",
        "system_prompt": "Tu es un spécialiste finance. Vérifie les montants.",
        "execution_mode": "react",
        "is_active": True,
        "requires_human_approval": True,
    }
    monkeypatch.setattr(
        mission_graph.agent_registry_service,
        "get_agent",
        lambda *args, **kwargs: config,
    )
    context = SimpleNamespace(
        conn=FakeConnection(),
        organization_id=uuid4(),
        actor_role=Role.OWNER,
        llm=FakeLLM(),
    )
    output, error = mission_graph._call_agent(
        context,
        "finance",
        "Prépare une analyse du budget",
        [],
        "Analyse le budget de l'organisation",
    )
    assert error is None
    assert output.summary == "Analyse financière terminée"
    assert output.findings == ["Budget vérifié"]


def test_atlas_refuses_registry_agent_disabled_between_plan_and_execution(monkeypatch):
    config = {
        "agent_key": "finance",
        "name": "Agent Finance",
        "system_prompt": "Tu es un spécialiste finance. Vérifie les montants.",
        "execution_mode": "react",
        "is_active": False,
        "requires_human_approval": True,
    }
    monkeypatch.setattr(
        mission_graph.agent_registry_service,
        "get_agent",
        lambda *args, **kwargs: None,
    )
    context = SimpleNamespace(
        conn=FakeConnection(),
        organization_id=uuid4(),
        llm=FakeLLM(),
    )
    output, error = mission_graph._call_agent(
        context, "finance", "Analyse", [], "Analyse"
    )
    assert output is None
    assert error is not None

def test_atlas_rechecks_role_permissions_at_execution_time(monkeypatch):
    config = {
        "agent_key": "finance",
        "name": "Agent Finance",
        "system_prompt": "Tu es un spécialiste finance. Vérifie les montants.",
        "execution_mode": "react",
        "is_active": True,
        "requires_human_approval": True,
        "config": {"allowed_roles": ["member"]},
    }
    monkeypatch.setattr(mission_graph.agent_registry_service, "get_agent", lambda *args, **kwargs: config)
    context = SimpleNamespace(conn=FakeConnection(), organization_id=uuid4(), actor_role=Role.OWNER, llm=FakeLLM())
    output, error = mission_graph._call_agent(context, "finance", "Analyse", [], "Analyse")
    assert output is None
    assert error is not None
