"""Validation des propositions d'actions Gmail et du routage avec approbation."""

import pytest
from pydantic import ValidationError

from app.agents.base import AgentActionProposal, AgentOutput
from app.orchestrator.planner import build_plan
from app.permissions import requires_approval
from app.services.connectors import agent_can_access_connector, agent_can_execute_connector_action


def test_valid_gmail_send_proposal_is_structured():
    proposal = AgentActionProposal(
        provider="gmail",
        operation="send_email",
        to=["client@example.com"],
        subject="Proposition",
        body="Bonjour, voici notre proposition.",
    )
    assert proposal.provider == "gmail"
    assert proposal.operation == "send_email"
    assert proposal.cc == []
    assert proposal.bcc == []


def test_invalid_recipient_is_rejected():
    with pytest.raises(ValidationError):
        AgentActionProposal(
            provider="gmail",
            operation="send_email",
            to=["not-an-email"],
            subject="Test",
            body="Contenu",
        )


def test_email_subject_rejects_header_injection():
    with pytest.raises(ValidationError):
        AgentActionProposal(
            provider="gmail",
            operation="send_email",
            to=["client@example.com"],
            subject="Bonjour\r\nBcc: attacker@example.com",
            body="Contenu",
        )


def test_unregistered_provider_is_rejected():
    with pytest.raises(ValidationError):
        AgentActionProposal(
            provider="github",
            operation="send_email",
            to=["client@example.com"],
            subject="Test",
            body="Contenu",
        )


def test_agent_output_keeps_only_one_action_proposal():
    output = AgentOutput(
        summary="Préparer un e-mail.",
        actions=[
            {
                "provider": "gmail",
                "operation": "create_draft",
                "to": ["client@example.com"],
                "subject": "Un sujet",
                "body": "Un message",
            }
        ],
    ).clipped()
    assert len(output.actions) == 1
    assert output.actions[0].operation == "create_draft"


def test_send_email_is_routed_to_business_with_human_approval():
    tasks, _ = build_plan("Envoie un e-mail à client@example.com pour présenter notre offre.", None)
    business = next(task for task in tasks if task.agent_key == "business")
    assert business.action == "send_outreach"
    assert requires_approval(business.action)


def test_explicit_gmail_draft_is_routed_to_human_approval():
    tasks, _ = build_plan("Crée un brouillon Gmail à client@example.com.", None)
    business = next(task for task in tasks if task.agent_key == "business")
    assert business.action == "external_write"
    assert requires_approval(business.action)


@pytest.mark.parametrize("agent_key", ["research", "business", "support", "writer", "auditor"])
def test_communication_specialists_can_use_gmail(agent_key):
    assert agent_can_access_connector(agent_key, "gmail")


@pytest.mark.parametrize("agent_key", ["coder", "code_auditor", "security_auditor", "legal_advisor"])
def test_unrelated_specialists_do_not_receive_gmail_access(agent_key):
    assert not agent_can_access_connector(agent_key, "gmail")



@pytest.mark.parametrize("agent_key", ["business", "support", "writer"])
def test_communication_agents_can_propose_gmail_writes(agent_key):
    assert agent_can_execute_connector_action(agent_key, "gmail", "send_email")
    assert agent_can_execute_connector_action(agent_key, "gmail", "create_draft")


@pytest.mark.parametrize("agent_key", ["research", "analyst", "auditor", "coder", "legal_advisor"])
def test_read_only_or_unrelated_agents_cannot_execute_gmail_writes(agent_key):
    assert not agent_can_execute_connector_action(agent_key, "gmail", "send_email")
    assert not agent_can_execute_connector_action(agent_key, "gmail", "create_draft")
