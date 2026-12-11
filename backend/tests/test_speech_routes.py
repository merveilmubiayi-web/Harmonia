import asyncio
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from starlette.datastructures import UploadFile

from app import speech_routes


def upload(data=b"audio-data", content_type="audio/webm", filename="voice.webm"):
    return UploadFile(filename=filename, file=BytesIO(data), headers={"content-type": content_type})


def test_transcription_requires_server_openai_key(monkeypatch):
    monkeypatch.setattr(speech_routes, "get_settings", lambda: SimpleNamespace(openai_api_key=None))
    with pytest.raises(HTTPException) as error:
        asyncio.run(speech_routes.transcribe_speech(upload(), user=object()))
    assert error.value.status_code == 503


def test_transcription_rejects_unsupported_audio_type(monkeypatch):
    monkeypatch.setattr(speech_routes, "get_settings", lambda: SimpleNamespace(openai_api_key="test-key"))
    with pytest.raises(HTTPException) as error:
        asyncio.run(speech_routes.transcribe_speech(upload(content_type="text/plain"), user=object()))
    assert error.value.status_code == 415


def test_transcription_rejects_empty_recording(monkeypatch):
    monkeypatch.setattr(speech_routes, "get_settings", lambda: SimpleNamespace(openai_api_key="test-key"))
    with pytest.raises(HTTPException) as error:
        asyncio.run(speech_routes.transcribe_speech(upload(data=b""), user=object()))
    assert error.value.status_code == 400


def test_transcription_returns_recognized_text(monkeypatch):
    monkeypatch.setattr(speech_routes, "get_settings", lambda: SimpleNamespace(openai_api_key="test-key"))

    class FakeTranscriptions:
        async def create(self, **kwargs):
            assert kwargs["model"] == "whisper-1"
            assert kwargs["language"] == "fr"
            assert kwargs["response_format"] == "json"
            return SimpleNamespace(text="Bonjour Harmonia")

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.audio = SimpleNamespace(transcriptions=FakeTranscriptions())

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr(speech_routes, "AsyncOpenAI", FakeOpenAI)
    result = asyncio.run(speech_routes.transcribe_speech(upload(), user=object()))
    assert result == {"text": "Bonjour Harmonia"}
