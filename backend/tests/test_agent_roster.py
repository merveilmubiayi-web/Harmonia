"""Vérifie le registre des spécialistes et leur sélection par ATLAS."""

from app.agents.specialists import AGENT_SPECS
from app.orchestrator.planner import build_plan, keyword_plan
from app.permissions import Role, can_use_agent


def test_requested_specialists_are_registered_and_authorized():
    expected = {"writer", "coder", "code_auditor", "legal_advisor", "security_auditor"}
    assert expected <= set(AGENT_SPECS)
    for agent_key in expected:
        assert all(can_use_agent(role, agent_key) for role in Role)


def test_keyword_planner_selects_writer_for_content_and_formatting_requests():
    plan = keyword_plan("Rédige une proposition commerciale professionnelle et soigne sa mise en page")
    keys = {task.agent_key for task in plan}
    assert "writer" in keys
    assert any(task.action == "draft" for task in plan)


def test_keyword_planner_selects_coder_for_development_requests():
    plan = keyword_plan("Développe une nouvelle API pour cette application")
    keys = {task.agent_key for task in plan}
    assert "coder" in keys
    assert "code_auditor" in keys


def test_keyword_planner_selects_code_and_security_auditors():
    plan = keyword_plan("Fais un audit de code et un audit de sécurité informatique")
    keys = {task.agent_key for task in plan}
    assert "code_auditor" in keys
    assert "security_auditor" in keys


def test_keyword_planner_selects_legal_advisor_for_contracts():
    plan = keyword_plan("Analyse juridiquement ce contrat et ses clauses")
    assert any(task.agent_key == "legal_advisor" for task in plan)


def test_llm_planner_can_assign_new_specialists():
    class ScriptedLLM:
        def complete_json(self, *, system, user):
            return {"tasks": [
                {"agent_key": "coder", "title": "Développement", "instruction": "Écrire le code", "action": "draft"},
                {"agent_key": "code_auditor", "title": "Revue", "instruction": "Vérifier le code", "action": "read"},
                {"agent_key": "security_auditor", "title": "Sécurité", "instruction": "Vérifier les risques", "action": "read"},
                {"agent_key": "legal_advisor", "title": "Juridique", "instruction": "Analyser le contrat", "action": "read"},
            ]}

    plan, mode = build_plan("Développe et audite ce projet et son contrat", ScriptedLLM())
    assert mode == "llm"
    keys = {task.agent_key for task in plan}
    assert {"coder", "code_auditor", "security_auditor", "legal_advisor", "auditor"} <= keys
