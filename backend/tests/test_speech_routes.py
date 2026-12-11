import asyncio
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from starlette.datastructures import UploadFile

from app import speech_routes


def upload(data=b"audio-data", content_type="audio/webm", filename="voice.webm"):
    return UploadFile(filename=filename, file=BytesIO(data), headers={"content-type": content_type})


def settings(api_key="test-openrouter-key"):
    return SimpleNamespace(
        openrouter_api_key=api_key,
        openrouter_base_url="https://openrouter.ai/api/v1",
    )


def test_transcription_requires_server_openrouter_key(monkeypatch):
    monkeypatch.setattr(speech_routes, "get_settings", lambda: settings(None))
    with pytest.raises(HTTPException) as error:
        asyncio.run(speech_routes.transcribe_speech(upload(), user=object()))
    assert error.value.status_code == 503
    assert "OpenRouter" in error.value.detail


def test_transcription_rejects_unsupported_audio_type(monkeypatch):
    monkeypatch.setattr(speech_routes, "get_settings", settings)
    with pytest.raises(HTTPException) as error:
        asyncio.run(speech_routes.transcribe_speech(upload(content_type="text/plain"), user=object()))
    assert error.value.status_code == 415


def test_transcription_rejects_empty_recording(monkeypatch):
    monkeypatch.setattr(speech_routes, "get_settings", settings)
    with pytest.raises(HTTPException) as error:
        asyncio.run(speech_routes.transcribe_speech(upload(data=b""), user=object()))
    assert error.value.status_code == 400


def test_transcription_returns_recognized_text_via_openrouter(monkeypatch):
    monkeypatch.setattr(speech_routes, "get_settings", settings)

    class FakeTranscriptions:
        async def create(self, **kwargs):
            assert kwargs["model"] == "openai/whisper-1"
            assert kwargs["language"] == "fr"
            assert kwargs["response_format"] == "json"
            assert kwargs["file"][0] == "voice.webm"
            return SimpleNamespace(text="Bonjour Harmonia")

    class FakeOpenRouter:
        def __init__(self, **kwargs):
            assert kwargs["api_key"] == "test-openrouter-key"
            assert kwargs["base_url"] == "https://openrouter.ai/api/v1"
            self.audio = SimpleNamespace(transcriptions=FakeTranscriptions())

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr(speech_routes, "AsyncOpenAI", FakeOpenRouter)
    result = asyncio.run(speech_routes.transcribe_speech(upload(), user=object()))
    assert result == {"text": "Bonjour Harmonia"}
