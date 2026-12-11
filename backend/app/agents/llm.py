"""Client LLM compatible OpenAI côté serveur (OpenAI ou OpenRouter)."""

import json
from typing import Any

from fastapi import Depends
from openai import APIConnectionError, OpenAI

from app.agents.base import LLMClient
from app.reliability.retry import retry_transient
from app.reliability.breakers import call_with_breaker
from app.config import Settings, get_settings
from app.reliability.telemetry import traced_span


class OpenAIJSONClient:
    def __init__(self, api_key: str, model: str, *, base_url: str | None = None, timeout: float = 20.0) -> None:
        options: dict[str, Any] = {"api_key": api_key, "timeout": timeout, "max_retries": 0}
        if base_url:
            options["base_url"] = base_url
        self._client = OpenAI(**options)
        self._model = model

    def complete_json(self, *, system: str, user: str) -> dict[str, Any]:
        def request():
            return retry_transient(
                lambda: self._client.chat.completions.create(
                    model=self._model,
                    messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                    response_format={"type": "json_object"},
                    temperature=0.2,
                ),
                retry_exceptions=(APIConnectionError, ConnectionError, TimeoutError),
                max_attempts=3,
                initial_interval=0.5,
                backoff=2.0,
            )

        with traced_span("llm.complete_json", **{"operation": "llm", "model": self._model}):
            response = call_with_breaker(f"llm:{self._model}", request)
            content = response.choices[0].message.content or "{}"
            data = json.loads(content)
        if not isinstance(data, dict):
            raise ValueError("Réponse JSON inattendue du modèle")
        return data


def get_llm(settings: Settings = Depends(get_settings)) -> LLMClient | None:
    provider = settings.llm_provider.strip().lower()
    if provider == "openrouter":
        if not settings.openrouter_api_key:
            return None
        return OpenAIJSONClient(settings.openrouter_api_key, settings.openrouter_model, base_url=settings.openrouter_base_url)
    if provider == "openai":
        if not settings.openai_api_key:
            return None
        return OpenAIJSONClient(settings.openai_api_key, settings.openai_model)
    raise ValueError("LLM_PROVIDER doit être 'openai' ou 'openrouter'.")
