"""Validation des propositions d'actions externes avant approbation humaine."""

import pytest
from pydantic import ValidationError

from app.agents.base import AgentActionProposal


def test_gmail_proposal_requires_explicit_recipient_subject_and_body():
    valid = AgentActionProposal(
        provider="gmail",
        operation="send_email",
        to=["client@example.com"],
        subject="Proposition",
        body="Bonjour.",
    )
    assert valid.provider == "gmail"

    with pytest.raises(ValidationError):
        AgentActionProposal(provider="gmail", operation="send_email", to=[], subject="Bonjour", body="Texte")


def test_drive_write_proposal_requires_file_content_and_safe_mime_type():
    valid = AgentActionProposal(
        provider="google_drive",
        operation="create_file",
        name="Compte rendu.md",
        mime_type="text/markdown",
        content="# Réunion",
    )
    assert valid.operation == "create_file"

    with pytest.raises(ValidationError):
        AgentActionProposal(
            provider="google_drive",
            operation="create_file",
            name="script.sh",
            mime_type="application/x-sh",
            content="rm -rf /",
        )


def test_calendar_proposal_requires_timezone_aware_ordered_dates():
    valid = AgentActionProposal(
        provider="google_calendar",
        operation="create_event",
        summary="Réunion PME",
        start="2026-12-12T09:00:00+01:00",
        end="2026-12-12T10:00:00+01:00",
        time_zone="Africa/Kinshasa",
    )
    assert valid.time_zone == "Africa/Kinshasa"

    with pytest.raises(ValidationError):
        AgentActionProposal(
            provider="google_calendar",
            operation="create_event",
            summary="Réunion",
            start="2026-12-12T10:00:00",
            end="2026-12-12T09:00:00",
            time_zone="Africa/Kinshasa",
        )


def test_provider_cannot_receive_an_operation_from_another_connector():
    with pytest.raises(ValidationError):
        AgentActionProposal(
            provider="gmail",
            operation="delete_file",
            file_id="drive-file-id",
        )
