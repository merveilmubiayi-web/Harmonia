"""Client LLM compatible OpenAI côté serveur (OpenAI ou OpenRouter)."""

import json
import urllib.request
from typing import Any

from fastapi import Depends
from openai import APIConnectionError, OpenAI

from app.agents.base import LLMClient
from app.reliability.retry import retry_transient
from app.reliability.breakers import call_with_breaker
from app.config import Settings, get_settings
from app.reliability.telemetry import traced_span


class OpenAIJSONClient:
    def __init__(self, api_key: str, model: str, *, base_url: str | None = None, timeout: float = 20.0, reasoning_effort: str | None = None) -> None:
        options: dict[str, Any] = {"api_key": api_key, "timeout": timeout, "max_retries": 0}
        if base_url:
            options["base_url"] = base_url
        self._client = OpenAI(**options)
        self._model = model
        self._base_url = base_url
        self._reasoning_effort = reasoning_effort

    def complete_json(self, *, system: str, user: str) -> dict[str, Any]:
        def request():
            return retry_transient(
                lambda: self._client.chat.completions.create(
                    model=self._model,
                    messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                    response_format={"type": "json_object"},
                    temperature=0.2,
                    **({"extra_body": {"reasoning": {"effort": self._reasoning_effort}}} if self._reasoning_effort else {}),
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


def list_available_models(settings: Settings) -> list[dict[str, Any]]:
    """Catalogue OpenRouter: identifiants officiels, capacités et tarifs fournisseur."""
    if not settings.openrouter_api_key:
        return []
    request = urllib.request.Request(
        "https://openrouter.ai/api/v1/models",
        headers={"Authorization": f"Bearer {settings.openrouter_api_key}", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception:
        return []
    models = []
    for item in payload.get("data", []):
        pricing = item.get("pricing") or {}
        params = item.get("supported_parameters") or []
        models.append({
            "id": item.get("id"),
            "name": item.get("name") or item.get("id"),
            "provider": (item.get("id") or "").split("/", 1)[0],
            "context_length": item.get("context_length"),
            "input_price_per_million": _price_per_million(pricing.get("prompt")),
            "output_price_per_million": _price_per_million(pricing.get("completion")),
            "supports_reasoning": bool({"reasoning", "reasoning_effort"} & set(params)),
            "supports_reasoning_effort": "reasoning_effort" in params,
        })
    return sorted(models, key=lambda model: (model["provider"], model["name"]))


def _price_per_million(value: Any) -> float | None:
    try:
        return round(float(value) * 1_000_000, 6) if value is not None else None
    except (TypeError, ValueError):
        return None


def get_selected_llm(model_id: str | None, effort: str | None, settings: Settings) -> LLMClient | None:
    """Construit un client pour un modèle du catalogue fournisseur, sans accepter d'URL client."""
    if not model_id:
        return get_llm(settings)
    if not settings.openrouter_api_key:
        raise ValueError("La sélection de modèles nécessite une clé OpenRouter configurée.")
    allowed_efforts = {"low", "medium", "high", "xhigh"}
    if effort is not None and effort not in allowed_efforts:
        raise ValueError("Niveau de raisonnement invalide.")
    models = list_available_models(settings)
    selected = next((item for item in models if item["id"] == model_id), None)
    if selected is None:
        raise ValueError("Ce modèle n'est pas disponible dans le catalogue actuel.")
    reasoning = effort if selected["supports_reasoning"] else None
    return OpenAIJSONClient(
        settings.openrouter_api_key, model_id,
        base_url=settings.openrouter_base_url, reasoning_effort=reasoning,
    )
