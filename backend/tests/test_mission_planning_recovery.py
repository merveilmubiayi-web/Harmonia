"""Reprise des missions dont le processus meurt pendant la planification."""

from tests.test_api import _org_setup


class RecoveryLLM:
    """Réponses déterministes couvrant planification, agent et synthèse."""

    def complete_json(self, *, system, user):
        if "[PLANIFICATION ATLAS]" in system:
            return {
                "tasks": [{
                    "agent_key": "analyst",
                    "title": "Analyse des ventes",
                    "instruction": user,
                    "action": "read",
                }]
            }
        if "[AGENT:analyst]" in system:
            return {
                "summary": "Analyse terminée.",
                "findings": ["Les données fournies ont été analysées."],
                "sources": [],
                "missing_data": [],
                "risks": [],
                "opportunities": [],
                "visuals": [],
            }
        if "[SYNTHÈSE FINALE — ATLAS]" in system:
            return {"message": "# Synthèse\n\nAnalyse terminée."}
        raise AssertionError(f"Prompt inattendu dans le test de reprise : {system[:80]}")


def test_interrupted_planning_can_resume_same_mission_without_duplicate(api, people, monkeypatch):
    """Un crash avant le premier commit des tâches doit rester reprenable.

    Le premier appel simule une interruption de build_plan. Le message utilisateur
    et la mission ont déjà été validés en base. « continue » doit reprendre cette
    mission, réexécuter la planification, puis exécuter les tâches sans créer une
    seconde mission ni perdre l'objectif original.
    """
    from app.orchestrator import graph

    organization_id, conversation_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    original_build_plan = graph.build_plan
    calls = {"count": 0}
    api.llm_holder["llm"] = RecoveryLLM()

    def interrupted_once(objective, llm, registry_agents=None):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("simulated interruption during planning")
        return original_build_plan(objective, llm, registry_agents=registry_agents)

    monkeypatch.setattr(graph, "build_plan", interrupted_once)
    member = api.as_user(member_id, member_email)

    first = member.post(
        f"/api/v1/organizations/{organization_id}/conversations/{conversation_id}/messages",
        json={"content": "Analyse les ventes du trimestre"},
    )
    assert first.status_code == 201, first.text
    first_body = first.json()
    assert first_body["mission"]["status"] == "paused"
    mission_id = first_body["mission"]["id"]
    assert first_body["tasks"] == []
    assert "continue" in first_body["message"].lower()

    persisted = api.db.execute(
        "select id, objective, status from public.missions where organization_id=%s and conversation_id=%s",
        (organization_id, conversation_id),
    ).fetchall()
    assert len(persisted) == 1
    assert str(persisted[0]["id"]) == mission_id
    assert persisted[0]["objective"] == "Analyse les ventes du trimestre"
    assert persisted[0]["status"] == "paused"

    resumed = member.post(
        f"/api/v1/organizations/{organization_id}/conversations/{conversation_id}/messages",
        json={"content": "continue"},
    )
    assert resumed.status_code == 201, resumed.text
    body = resumed.json()

    assert str(body["mission"]["id"]) == mission_id
    assert body["mission"]["status"] == "completed"
    assert body["tasks"]
    assert all(task["status"] == "completed" for task in body["tasks"])
    assert calls["count"] == 2
    assert api.db.execute(
        "select count(*) as total from public.missions where organization_id=%s and conversation_id=%s",
        (organization_id, conversation_id),
    ).fetchone()["total"] == 1
    assert api.db.execute(
        "select count(*) as total from public.tasks where mission_id=%s",
        (mission_id,),
    ).fetchone()["total"] == len(body["tasks"])


class DynamicFinanceLLM:
    def __init__(self):
        self.prompts = []

    def complete_json(self, *, system, user):
        self.prompts.append(system)
        if "[PLANIFICATION ATLAS]" in system:
            return {"tasks": [{
                "agent_key": "finance",
                "title": "Préparation de devis et factures",
                "instruction": "Prépare un devis et vérifie les montants.",
                "action": "read",
            }]}
        if "[AGENT CONFIGURÉ : finance]" in system:
            return {"summary": "Devis préparé par le spécialiste configuré.", "findings": ["Total vérifié : 100 USD"]}
        if "[SYNTHÈSE FINALE — ATLAS]" in system:
            return {"message": "# Devis\n\nLe devis a été préparé et vérifié."}
        raise AssertionError(f"Prompt inattendu : {system[:100]}")


def test_registry_specialist_is_routed_and_executed_end_to_end(api, people):
    organization_id, conversation_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    llm = DynamicFinanceLLM()
    api.llm_holder["llm"] = llm
    api.db.execute(
        """
        insert into public.agents_registry
          (agent_key, organization_id, name, supervisor_description, system_prompt,
           allowed_mcp_servers, requires_human_approval, is_active, execution_mode, config)
        values (
          'finance', null, 'Agent Finance & Facturation',
          'Préparation de devis, factures et suivi de paiements.',
          'Tu es un spécialiste finance. Vérifie les montants et explique les hypothèses.',
          '[]'::jsonb, true, true, 'react',
          '{"routing_keywords":["finance","facture","devis"]}'::jsonb
        )
        on conflict (agent_key) where organization_id is null do nothing
        """
    )
    seeded = api.db.execute(
        "select agent_key, is_active, execution_mode, config from public.agents_registry where organization_id is null"
    ).fetchall()
    assert any(row["agent_key"] == "finance" and row["is_active"] for row in seeded)
    response = api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{organization_id}/conversations/{conversation_id}/messages",
        json={"content": "Prépare une facture avec un devis"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    planning_prompts = [prompt for prompt in llm.prompts if "[PLANIFICATION ATLAS]" in prompt]
    assert planning_prompts
    assert "finance" in planning_prompts[0]
    assert body["mission"]["status"] == "completed"
    assert len(body["tasks"]) == 1
    task = body["tasks"][0]
    assert task["agent_key"] == "finance"
    assert task["status"] == "completed"
    assert task["output"]["summary"] == "Devis préparé par le spécialiste configuré."
    assert "devis a été préparé" in body["message"].lower()
