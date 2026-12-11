import io
import zipfile

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas import MessageCreate
from app.services import attachments


def test_message_requires_text_or_attachment():
    with pytest.raises(ValidationError):
        MessageCreate(content="   ")

    payload = MessageCreate(
        content="",
        attachments=[
            {
                "object_path": "org-id/conversation-id/user-id/file.pdf",
                "file_name": "rapport.pdf",
                "mime_type": "application/pdf",
                "size_bytes": 1024,
            }
        ],
    )
    assert len(payload.attachments) == 1


def test_message_limits_attachment_count_and_size():
    one = {
        "object_path": "org-id/conversation-id/user-id/file.txt",
        "file_name": "notes.txt",
        "mime_type": "text/plain",
        "size_bytes": 1024,
    }
    with pytest.raises(ValidationError):
        MessageCreate(content="", attachments=[one] * 6)

    too_large = {**one, "size_bytes": 20 * 1024 * 1024 + 1}
    with pytest.raises(ValidationError):
        MessageCreate(content="", attachments=[too_large])



def test_rejects_mismatched_mime_and_path_filename():
    base = {
        "object_path": "org-id/conversation-id/user-id/file.pdf",
        "file_name": "rapport.pdf",
        "mime_type": "text/plain",
        "size_bytes": 1024,
    }
    with pytest.raises(ValidationError):
        MessageCreate(content="", attachments=[base])

    unsafe_name = {**base, "file_name": "../rapport.pdf", "mime_type": "application/pdf"}
    with pytest.raises(ValidationError):
        MessageCreate(content="", attachments=[unsafe_name])



def test_extracts_plain_text_attachment(monkeypatch):
    monkeypatch.setattr(attachments, "_download", lambda *args: b"Compte rendu\nBudget : 1200 EUR")
    extracted = attachments.extract_attachment_text(
        "org/conversation/user/report.txt",
        "report.txt",
        "text/plain",
        "org/conversation/user/",
    )
    assert "Budget : 1200 EUR" in extracted


def test_rejects_unsupported_attachment_type():
    with pytest.raises(HTTPException) as error:
        attachments.extract_attachment_text(
            "org/conversation/user/archive.exe",
            "archive.exe",
            "application/octet-stream",
            "org/conversation/user/",
        )
    assert error.value.status_code == 415


def test_rejects_attachment_path_outside_conversation(monkeypatch):
    monkeypatch.setattr(attachments, "get_settings", lambda: None)
    with pytest.raises(HTTPException) as error:
        attachments._download(
            "org/other-conversation/user/file.pdf",
            "org/current-conversation/user/",
        )
    assert error.value.status_code == 400



def test_extracts_powerpoint_slide_text(monkeypatch):
    buffer = io.BytesIO()
    slide = b'<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><a:t>Plan commercial</a:t><a:t>Budget 2027</a:t></p:sld>'
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("ppt/slides/slide1.xml", slide)
    monkeypatch.setattr(attachments, "_download", lambda *args: buffer.getvalue())

    extracted = attachments.extract_attachment_text(
        "org/conversation/user/presentation.pptx",
        "presentation.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "org/conversation/user/",
    )
    assert "Plan commercial" in extracted
    assert "Budget 2027" in extracted
