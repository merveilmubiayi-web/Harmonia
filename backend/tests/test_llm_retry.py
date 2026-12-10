"""Tests du client LLM et de ses limites de retry réseau."""

from types import SimpleNamespace

from app.agents import llm as llm_module
from app.reliability.retry import retry_transient as real_retry_transient


def test_llm_client_uses_twenty_second_timeout_and_three_network_attempts(monkeypatch):
    client_options = {}
    calls = {"count": 0}

    class FakeCompletions:
        def create(self, **kwargs):
            calls["count"] += 1
            if calls["count"] < 3:
                raise TimeoutError("temporary")
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))]
            )

    class FakeOpenAI:
        def __init__(self, **kwargs):
            client_options.update(kwargs)
            self.chat = SimpleNamespace(completions=FakeCompletions())

    monkeypatch.setattr(llm_module, "OpenAI", FakeOpenAI)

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
    assert calls["count"] == 3
    assert result == {"ok": True}
