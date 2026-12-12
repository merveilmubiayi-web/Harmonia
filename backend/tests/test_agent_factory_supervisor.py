from uuid import uuid4

from app.orchestrator import graph as mission_graph
from app.permissions import Role


class RegistryLLM:
    def __init__(self, tasks):
        self.tasks = tasks
        self.system = ""

    def complete_json(self, *, system, user):
        self.system = system
        return {"tasks": self.tasks}


class FakeConnection:
    def __init__(self):
        self.commits = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass


def _registry_agent(**overrides):
    value = {
        "agent_key": "finance",
        "name": "Finance",
        "supervisor_description": "Prépare les devis, factures et budgets.",
        "execution_mode": "react",
        "is_active": True,
        "config": {"allowed_roles": ["owner", "admin"], "routing_keywords": ["facture", "devis"]},
    }
    value.update(overrides)
    return value


def test_plan_node_reads_registry_and_routes_to_tenant_specialist(monkeypatch):
    organization_id = uuid4()
    mission_id = uuid4()
    conn = FakeConnection()
    llm = RegistryLLM([{
        "agent_key": "finance",
        "title": "Préparation du devis",
        "instruction": "Prépare le devis demandé.",
        "action": "read",
    }])
    inserted = []
    monkeypatch.setattr(mission_graph.agent_registry_service, "list_agents", lambda *a, **k: [_registry_agent()])
    monkeypatch.setattr(mission_graph.mission_db, "insert_task", lambda *a, **k: inserted.append(k))
    monkeypatch.setattr(mission_graph, "record_event", lambda *a, **k: None)
    context = type("Context", (), {
        "conn": conn,
        "organization_id": organization_id,
        "actor": type("Actor", (), {"id": uuid4()})(),
        "actor_role": Role.OWNER,
        "llm": llm,
    })()

    result = mission_graph._plan_node(context, {
        "mission_id": str(mission_id),
        "objective": "Prépare un devis pour le client",
    })

    assert result["planner_mode"] == "llm"
    assert len(inserted) == 1
    assert inserted[0]["agent_key"] == "finance"
    assert inserted[0]["status"] == "queued"
    assert '"agent_key": "finance"' in llm.system
    assert conn.commits >= 2


def test_plan_node_excludes_registry_agents_not_allowed_for_actor(monkeypatch):
    mission_id = uuid4()
    conn = FakeConnection()
    llm = RegistryLLM([{
        "agent_key": "finance",
        "title": "Finance",
        "instruction": "Prépare un devis.",
        "action": "read",
    }])
    inserted = []
    monkeypatch.setattr(mission_graph.agent_registry_service, "list_agents", lambda *a, **k: [_registry_agent()])
    monkeypatch.setattr(mission_graph.mission_db, "insert_task", lambda *a, **k: inserted.append(k))
    monkeypatch.setattr(mission_graph, "record_event", lambda *a, **k: None)
    context = type("Context", (), {
        "conn": conn,
        "organization_id": uuid4(),
        "actor": type("Actor", (), {"id": uuid4()})(),
        "actor_role": Role.MEMBER,
        "llm": llm,
    })()

    mission_graph._plan_node(context, {
        "mission_id": str(mission_id),
        "objective": "Prépare un devis pour le client",
    })

    assert '"agent_key": "finance"' not in llm.system
    assert all(item["agent_key"] != "finance" for item in inserted)


def test_plan_node_falls_back_to_legacy_roster_if_registry_table_is_missing(monkeypatch):
    from psycopg.errors import UndefinedTable

    inserted = []
    conn = FakeConnection()
    monkeypatch.setattr(
        mission_graph.agent_registry_service,
        "list_agents",
        lambda *a, **k: (_ for _ in ()).throw(UndefinedTable("agents_registry")),
    )
    monkeypatch.setattr(mission_graph.mission_db, "insert_task", lambda *a, **k: inserted.append(k))
    monkeypatch.setattr(mission_graph, "record_event", lambda *a, **k: None)
    context = type("Context", (), {
        "conn": conn,
        "organization_id": uuid4(),
        "actor": type("Actor", (), {"id": uuid4()})(),
        "actor_role": Role.OWNER,
        "llm": None,
    })()

    result = mission_graph._plan_node(context, {
        "mission_id": str(uuid4()),
        "objective": "Analyse les données du trimestre",
    })

    assert result["planner_mode"] == "mots-cles"
    assert inserted
    assert inserted[0]["agent_key"] == "analyst"
