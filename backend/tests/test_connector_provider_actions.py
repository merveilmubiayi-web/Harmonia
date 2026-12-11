"""Tests des appels Gmail, Drive et Calendar sans accès réseau réel."""
import json
from uuid import uuid4

import pytest

from app.services import connectors


class ProviderResponse:
    def __init__(self, payload=None, status_code=200):
        self.status_code = status_code
        self._payload = payload or {}
        self.content = json.dumps(self._payload).encode()

    def json(self):
        return self._payload


def test_gmail_send_email_uses_send_endpoint_and_encoded_message(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(url=url, **kwargs)
        return ProviderResponse({"id": "gmail-message-1", "threadId": "thread-1"})

    monkeypatch.setattr(connectors.httpx, "post", fake_post)
    result = connectors._execute_gmail_action(
        "access-token",
        uuid4(),
        {
            "operation": "send_email",
            "to": ["client@example.com"],
            "cc": ["copy@example.com"],
            "bcc": [],
            "subject": "Proposition",
            "body": "Bonjour, voici notre proposition.",
        },
    )

    assert captured["url"].endswith("/users/me/messages/send")
    assert captured["headers"]["Authorization"] == "Bearer access-token"
    assert captured["json"]["raw"]
    assert result["executed"] is True
    assert result["provider_id"] == "gmail-message-1"


def test_gmail_draft_uses_drafts_endpoint(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(url=url, **kwargs)
        return ProviderResponse({"id": "draft-1", "message": {"id": "message-1"}})

    monkeypatch.setattr(connectors.httpx, "post", fake_post)
    result = connectors._execute_gmail_action(
        "access-token",
        uuid4(),
        {
            "operation": "create_draft",
            "to": ["client@example.com"],
            "cc": [],
            "bcc": [],
            "subject": "Brouillon",
            "body": "Texte du brouillon.",
        },
    )

    assert captured["url"].endswith("/users/me/drafts")
    assert captured["json"]["message"]["raw"]
    assert result["operation"] == "create_draft"
    assert result["provider_id"] == "draft-1"


def test_drive_create_file_sends_multipart_content(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(url=url, **kwargs)
        return ProviderResponse({
            "id": "drive-file-1",
            "name": "Compte rendu",
            "mimeType": "text/markdown",
            "webViewLink": "https://drive.google.com/file/d/drive-file-1",
        })

    monkeypatch.setattr(connectors.httpx, "post", fake_post)
    connection_id = uuid4()
    result = connectors._execute_drive_action(
        None,
        "access-token",
        connection_id,
        {
            "operation": "create_file",
            "name": "Compte rendu",
            "mime_type": "text/markdown",
            "content": "# Réunion\nDécisions prises.",
        },
    )

    assert "uploadType=multipart" in captured["url"]
    assert "multipart/related" in captured["headers"]["Content-Type"]
    assert b"Compte rendu" in captured["content"]
    assert "Décisions prises.".encode() in captured["content"]
    assert result["provider_id"] == "drive-file-1"
    assert result["connection_id"] == str(connection_id)


@pytest.mark.parametrize("operation,method_name", [
    ("update_file", "patch"),
    ("delete_file", "delete"),
])
def test_drive_mutations_are_limited_to_harmonia_created_files(monkeypatch, operation, method_name):
    monkeypatch.setattr(connectors, "_drive_file_created_by_harmonia", lambda *args: False)
    def unexpected_call(*args, **kwargs):
        raise AssertionError("Un fichier externe ne doit jamais être modifié ou supprimé.")
    monkeypatch.setattr(connectors.httpx, method_name, unexpected_call)

    action = {"operation": operation, "file_id": "external-file"}
    if operation == "update_file":
        action["content"] = "nouveau contenu"

    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        connectors._execute_drive_action(None, "token", uuid4(), action)
    assert error.value.status_code == 403


def test_drive_update_file_calls_patch_for_owned_file(monkeypatch):
    captured = {}
    monkeypatch.setattr(connectors, "_drive_file_created_by_harmonia", lambda *args: True)

    def fake_patch(url, **kwargs):
        captured.update(url=url, **kwargs)
        return ProviderResponse({"id": "owned-file", "name": "Modifié"})

    monkeypatch.setattr(connectors.httpx, "patch", fake_patch)
    result = connectors._execute_drive_action(
        None, "token", uuid4(),
        {"operation": "update_file", "file_id": "owned-file", "content": "contenu modifié"},
    )
    assert captured["url"].endswith("/files/owned-file?uploadType=multipart&fields=id,name,mimeType,webViewLink")
    assert result["provider_id"] == "owned-file"


def test_calendar_create_event_sends_timezone_and_attendees(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(url=url, **kwargs)
        return ProviderResponse({"id": "event-1", "htmlLink": "https://calendar.google.com/event-1"})

    monkeypatch.setattr(connectors.httpx, "post", fake_post)
    result = connectors._execute_calendar_action(
        "token", uuid4(),
        {
            "operation": "create_event",
            "summary": "Réunion client",
            "start": "2026-12-15T10:00:00+01:00",
            "end": "2026-12-15T11:00:00+01:00",
            "time_zone": "Africa/Kinshasa",
            "attendees": ["client@example.com"],
        },
    )

    assert captured["json"]["start"]["timeZone"] == "Africa/Kinshasa"
    assert captured["json"]["attendees"] == [{"email": "client@example.com"}]
    assert result["provider_id"] == "event-1"


def test_calendar_delete_event_calls_delete(monkeypatch):
    captured = {}

    def fake_delete(url, **kwargs):
        captured.update(url=url, **kwargs)
        return ProviderResponse({}, status_code=204)

    monkeypatch.setattr(connectors.httpx, "delete", fake_delete)
    result = connectors._execute_calendar_action(
        "token", uuid4(), {"operation": "delete_event", "event_id": "event-42"}
    )
    assert captured["url"].endswith("/events/event-42")
    assert result["provider_id"] == "event-42"
    assert result["executed"] is True
