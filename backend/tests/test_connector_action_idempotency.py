"""Tests d'intégration des actions externes approuvées sans rejeu."""
import pytest

from app.agents.base import AgentActionProposal
from app.orchestrator import graph
from app.services import approvals, connector_action_ledger, connectors
from tests.test_api import _org_setup


def test_crash_after_provider_success_never_replays_external_action(api, people, monkeypatch):
    organization_id, conversation_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    approver_id, approver_email = people["approver"]

    original_run_agent = graph.run_agent

    def run_agent_with_action(agent_key, instruction, previous, llm, original_request):
        output, error = original_run_agent(agent_key, instruction, previous, llm, original_request)
        if agent_key == "business" and output is not None:
            output.actions = [AgentActionProposal(
                provider="gmail",
                operation="send_email",
                to=["client@example.com"],
                subject="Proposition Harmonia",
                body="Bonjour, voici notre proposition.",
            )]
        return output, error

    provider_calls = []

    def provider_success(*args, **kwargs):
        provider_calls.append("sent")
        return {
            "executed": True,
            "provider": "gmail",
            "operation": "send_email",
            "provider_id": "gmail-message-123",
        }

    def simulate_process_crash(*args, **kwargs):
        raise RuntimeError("Crash simulé après succès du fournisseur")

    monkeypatch.setattr(graph, "run_agent", run_agent_with_action)
    monkeypatch.setattr(connectors, "execute_agent_action", provider_success)
    monkeypatch.setattr(connector_action_ledger, "finish_action", simulate_process_crash)

    started = api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{organization_id}/conversations/{conversation_id}/messages",
        json={"content": "Recherche des leads et envoie un email de prospection"},
    )
    assert started.status_code == 201, started.text
    approval_id = started.json()["pending_approvals"][0]["id"]
    decision_url = f"/api/v1/organizations/{organization_id}/approvals/{approval_id}/decision"

    # Le fournisseur a confirmé l'envoi, puis le processus s'arrête avant d'enregistrer
    # le résultat. La réservation « executing » est déjà durablement validée.
    with pytest.raises(RuntimeError, match="Crash simulé"):
        api.as_user(approver_id, approver_email).post(
            decision_url, json={"decision": "approve"}
        )

    ledger = api.db.execute(
        "select status from public.connector_action_executions where approval_id=%s",
        (approval_id,),
    ).fetchone()
    assert ledger["status"] == "executing"
    assert provider_calls == ["sent"]

    # Une seconde tentative ne peut ni revalider l'approbation ni rappeler Gmail.
    retry = api.as_user(approver_id, approver_email).post(
        decision_url, json={"decision": "approve"}
    )
    assert retry.status_code == 409
    assert provider_calls == ["sent"]
    assert api.db.execute(
        "select status from public.connector_action_executions where approval_id=%s",
        (approval_id,),
    ).fetchone()["status"] == "executing"
