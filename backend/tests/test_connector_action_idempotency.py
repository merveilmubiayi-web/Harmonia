"""Tests d'intégration des actions externes approuvées sans rejeu."""
import json

from app.services import connector_action_ledger, connectors
from tests.test_concurrency import _start_mission_with_one_pending_approval


def test_crash_after_provider_success_never_replays_external_action(api, people, monkeypatch):
    organization_id, approval_id = _start_mission_with_one_pending_approval(api, people)
    approver_id, approver_email = people["approver"]
    action = {
        "provider": "gmail",
        "operation": "send_email",
        "to": ["client@example.com"],
        "cc": [],
        "bcc": [],
        "subject": "Proposition Harmonia",
        "body": "Bonjour, voici notre proposition.",
    }
    task_id = api.db.execute(
        "select task_id from public.approvals where id=%s",
        (approval_id,),
    ).fetchone()["task_id"]
    api.db.execute(
        """
        update public.tasks
        set output = jsonb_set(coalesce(output, '{}'::jsonb), '{draft,actions}', %s::jsonb, true)
        where id=%s
        """,
        (json.dumps([action]), task_id),
    )

    provider_calls = []

    def provider_success(*args, **kwargs):
        provider_calls.append("sent")
        return {
            "executed": True,
            "provider": "gmail",
            "operation": "send_email",
            "provider_id": "gmail-message-123",
        }

    def simulate_lost_acknowledgement(*args, **kwargs):
        # L’appel externe a réussi, mais sa confirmation n’est pas persistée.
        return False

    monkeypatch.setattr(connectors, "execute_agent_action", provider_success)
    monkeypatch.setattr(connector_action_ledger, "finish_action", simulate_lost_acknowledgement)
    decision_url = f"/api/v1/organizations/{organization_id}/approvals/{approval_id}/decision"

    # Le fournisseur confirme l’envoi, mais la confirmation n’est pas persistée.
    # Cela reproduit l’état durable laissé par un arrêt entre ces deux opérations.
    first_decision = api.as_user(approver_id, approver_email).post(
        decision_url, json={"decision": "approve"}
    )
    assert first_decision.status_code == 200, first_decision.text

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
