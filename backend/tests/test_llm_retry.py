"""Tests du client LLM et de ses limites de retry réseau."""

import asyncio
from types import SimpleNamespace

import pytest

from app.agents import llm as llm_module
from app.reliability.retry import retry_transient as real_retry_transient


def test_llm_client_uses_a_bounded_wall_clock_deadline_and_two_network_attempts(monkeypatch):
    client_options = {}
    calls = {"count": 0}

    class FakeCompletions:
        async def create(self, **kwargs):
            calls["count"] += 1
            if calls["count"] == 1:
                raise TimeoutError("temporary")
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))]
            )

    class FakeAsyncOpenAI:
        def __init__(self, **kwargs):
            client_options.update(kwargs)
            self.chat = SimpleNamespace(completions=FakeCompletions())

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.options = kwargs

    monkeypatch.setattr(llm_module, "OpenAI", FakeOpenAI)
    monkeypatch.setattr(llm_module, "AsyncOpenAI", FakeAsyncOpenAI)

    def no_wait_retry(operation, **kwargs):
        return real_retry_transient(
            operation,
            sleep=lambda _: None,
            random_value=lambda: 0.0,
            **kwargs,
        )

    monkeypatch.setattr(llm_module, "retry_transient", no_wait_retry)

    client = llm_module.OpenAIJSONClient("test-key", "test-model")
    result = client.complete_json(system="system", user="user")

    assert client_options["timeout"] == 20.0
    assert client_options["max_retries"] == 0
    assert calls["count"] == 2
    assert result == {"ok": True}


def test_llm_client_cancels_a_stalled_completion_at_the_total_deadline(monkeypatch):
    calls = {"count": 0}

    class FakeCompletions:
        async def create(self, **kwargs):
            calls["count"] += 1
            await asyncio.sleep(1)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))]
            )

    class FakeAsyncOpenAI:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=FakeCompletions())

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.options = kwargs

    monkeypatch.setattr(llm_module, "OpenAI", FakeOpenAI)
    monkeypatch.setattr(llm_module, "AsyncOpenAI", FakeAsyncOpenAI)

    def no_wait_retry(operation, **kwargs):
        return real_retry_transient(
            operation,
            sleep=lambda _: None,
            random_value=lambda: 0.0,
            **kwargs,
        )

    monkeypatch.setattr(llm_module, "retry_transient", no_wait_retry)

    client = llm_module.OpenAIJSONClient("test-key", "test-model", timeout=0.01)
    with pytest.raises(TimeoutError):
        client.complete_json(system="system", user="user")

    assert calls["count"] == 2
