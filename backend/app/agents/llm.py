"""Client OpenAI côté serveur. La clé n'est jamais transmise au navigateur ni journalisée."""

import json
from typing import Any

from fastapi import Depends
from openai import OpenAI

from app.agents.base import LLMClient
from app.config import Settings, get_settings


class OpenAIJSONClient:
    def __init__(self, api_key: str, model: str, timeout: float = 60.0) -> None:
        self._client = OpenAI(api_key=api_key, timeout=timeout, max_retries=2)
        self._model = model

    def complete_json(self, *, system: str, user: str) -> dict[str, Any]:
        response = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            response_format={"type": "json_object"},
            temperature=0.2,
        )
        content = response.choices[0].message.content or "{}"
        data = json.loads(content)
        if not isinstance(data, dict):
            raise ValueError("Réponse JSON inattendue du modèle")
        return data


def get_llm(settings: Settings = Depends(get_settings)) -> LLMClient | None:
    if not settings.openai_api_key:
        return None
    return OpenAIJSONClient(settings.openai_api_key, settings.openai_model)
