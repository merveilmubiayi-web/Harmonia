"""Client LLM compatible OpenAI côté serveur (OpenAI ou OpenRouter)."""

import asyncio
import json
import urllib.request
from urllib.error import HTTPError, URLError
from typing import Any

from fastapi import Depends
from openai import APIConnectionError, AsyncOpenAI, OpenAI

from app.agents.base import LLMClient, LLMNotConfiguredError
from app.reliability.retry import retry_transient
from app.reliability.breakers import call_with_breaker
from app.config import Settings, get_settings
from app.reliability.telemetry import traced_span


class OpenAIJSONClient:
    def __init__(self, api_key: str, model: str, *, base_url: str | None = None, timeout: float = 20.0, reasoning_effort: str | None = None, extra_body: dict[str, Any] | None = None) -> None:
        options: dict[str, Any] = {"api_key": api_key, "timeout": timeout, "max_retries": 0}
        if base_url:
            options["base_url"] = base_url
        self._client = OpenAI(**options)
        self._client_options = dict(options)
        self._timeout = timeout
        self._model = model
        self._base_url = base_url
        self._reasoning_effort = reasoning_effort
        self._extra_body = dict(extra_body or {})

    async def _create_completion_with_deadline(self, **kwargs):
        """Apply a wall-clock deadline as well as the HTTP client's inactivity timeout."""
        async with AsyncOpenAI(**self._client_options) as client:
            return await asyncio.wait_for(
                client.chat.completions.create(**kwargs),
                timeout=self._timeout,
            )

    async def acomplete_json_with_tools(
        self, *, system: str, user: str, tools: list[Any], max_tool_calls: int = 8,
        min_distinct_search_queries: int = 0, include_tool_evidence: bool = False,
    ) -> dict[str, Any]:
        """Run a bounded OpenAI-compatible tool loop with explicitly approved read tools."""
        if not tools:
            return await asyncio.to_thread(self.complete_json, system=system, user=user)

        tools_by_name = {tool.name: tool for tool in tools}
        definitions = []
        for tool in tools:
            schema_model = getattr(tool, "args_schema", None)
            schema = schema_model.model_json_schema() if hasattr(schema_model, "model_json_schema") else schema_model
            if not isinstance(schema, dict):
                raise ValueError(f"Le schéma de l'outil MCP {tool.name} est invalide.")
            definitions.append({
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": str(getattr(tool, "description", ""))[:1200],
                    "parameters": schema,
                },
            })

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        calls_used = 0
        distinct_search_queries: set[str] = set()
        tool_evidence: list[dict[str, Any]] = []

        def assistant_history_message(message: Any) -> dict[str, Any]:
            history = message.model_dump(exclude_none=True)
            # DeepSeek thinking mode requires reasoning_content on every subsequent turn.
            reasoning_content = getattr(message, "reasoning_content", None)
            if reasoning_content is not None:
                history["reasoning_content"] = reasoning_content
            return history

        for _ in range(max_tool_calls + 3):
            def request():
                return self._client.chat.completions.create(
                    model=self._model,
                    messages=messages,
                    tools=definitions,
                    tool_choice="auto",
                    response_format={"type": "json_object"},
                    temperature=0.2,
                    **({"extra_body": {**getattr(self, "_extra_body", {}), **({"reasoning": {"effort": self._reasoning_effort}} if self._reasoning_effort else {})}} if (getattr(self, "_extra_body", {}) or self._reasoning_effort) else {}),
                )

            def request_with_retry():
                return retry_transient(
                    request,
                    retry_exceptions=(APIConnectionError, ConnectionError, TimeoutError),
                    max_attempts=3,
                    initial_interval=0.5,
                    backoff=2.0,
                )

            response = await asyncio.to_thread(
                lambda: call_with_breaker(f"llm:{self._model}:mcp", request_with_retry)
            )
            message = response.choices[0].message
            pending = message.tool_calls or []
            if not pending:
                content = message.content or "{}"
                data = json.loads(content)
                if not isinstance(data, dict):
                    raise ValueError("Réponse JSON inattendue du modèle après exécution MCP.")
                if len(distinct_search_queries) < min_distinct_search_queries:
                    messages.append(assistant_history_message(message))
                    messages.append({
                        "role": "user",
                        "content": (
                            "La recherche est incomplète. Avant toute conclusion, effectue encore "
                            f"une requête exa_search distincte. Requêtes déjà utilisées : {sorted(distinct_search_queries)}. "
                            "Change réellement l’angle ou les termes de recherche."
                        ),
                    })
                    continue
                if include_tool_evidence:
                    data["_tool_evidence"] = tool_evidence[:30]
                return data

            messages.append(assistant_history_message(message))
            for call in pending:
                calls_used += 1
                if calls_used > max_tool_calls:
                    raise RuntimeError("La limite d'appels d'outils MCP a été atteinte.")
                tool = tools_by_name.get(call.function.name)
                if tool is None:
                    raise RuntimeError("Le modèle a demandé un outil MCP qui n'est pas autorisé.")
                try:
                    arguments = json.loads(call.function.arguments or "{}")
                    if not isinstance(arguments, dict):
                        raise ValueError("Les arguments d'un outil MCP doivent être un objet JSON.")
                    result = await asyncio.wait_for(tool.ainvoke(arguments), timeout=30)
                    content_limit = 24000 if call.function.name.startswith("exa_") or call.function.name == "fetch_url" else 16000
                    content = json.dumps(result, ensure_ascii=False, default=str)[:content_limit]
                    if call.function.name == "exa_search":
                        query_value = arguments.get("query")
                        if isinstance(query_value, str) and query_value.strip():
                            distinct_search_queries.add(" ".join(query_value.casefold().split()))
                    if include_tool_evidence and (call.function.name.startswith("exa_") or call.function.name == "fetch_url"):
                        try:
                            parsed_result = json.loads(content)
                            if isinstance(parsed_result, str):
                                try:
                                    parsed_result = json.loads(parsed_result)
                                except (TypeError, ValueError):
                                    pass
                        except (TypeError, ValueError):
                            parsed_result = {"raw": content[:4000]}
                        tool_evidence.append({"tool": call.function.name, "arguments": arguments, "result": parsed_result})
                except Exception as exc:
                    # Do not leak exception text, request headers, credentials or server internals.
                    content = json.dumps({
                        "error": "L'appel MCP a échoué.",
                        "error_type": type(exc).__name__,
                        "retryable": False,
                    }, ensure_ascii=False)
                messages.append({
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": content,
                })

        raise RuntimeError("Le modèle n'a pas produit de réponse finale après les appels MCP.")

    def complete_json(self, *, system: str, user: str) -> dict[str, Any]:
        def request():
            return asyncio.run(self._create_completion_with_deadline(
                model=self._model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_format={"type": "json_object"},
                temperature=0.2,
                **({"extra_body": {**getattr(self, "_extra_body", {}), **({"reasoning": {"effort": self._reasoning_effort}} if self._reasoning_effort else {})}} if (getattr(self, "_extra_body", {}) or self._reasoning_effort) else {}),
            ))

        def request_with_retry():
            return retry_transient(
                request,
                retry_exceptions=(APIConnectionError, ConnectionError, TimeoutError),
                max_attempts=2,
                initial_interval=0.5,
                backoff=2.0,
            )

        with traced_span("llm.complete_json", **{"operation": "llm", "model": self._model}):
            response = call_with_breaker(f"llm:{self._model}", request_with_retry)
            content = response.choices[0].message.content or "{}"
            data = json.loads(content)
        if not isinstance(data, dict):
            raise ValueError("Réponse JSON inattendue du modèle")
        return data


def get_deepseek_llm(settings: Settings) -> OpenAIJSONClient:
    """Client DeepSeek isolé : son modèle et ses paramètres ne modifient pas ATLAS."""
    if not settings.deepseek_api_key:
        raise LLMNotConfiguredError("DEEPSEEK_API_KEY n'est pas configurée côté serveur.")
    return OpenAIJSONClient(
        settings.deepseek_api_key,
        settings.deepseek_model,
        base_url=settings.deepseek_base_url,
        timeout=60.0,
        extra_body={"reasoning_effort": "high"},
    )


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


class ModelCatalogUnavailable(RuntimeError):
    """Erreur de catalogue sans donnée sensible ni détail de requête fournisseur."""


def list_available_models(settings: Settings, *, strict: bool = False) -> list[dict[str, Any]]:
    """Catalogue OpenRouter. strict=True permet à l'API d'expliquer une indisponibilité."""
    try:
        if not settings.openrouter_api_key:
            raise ModelCatalogUnavailable("La clé OPENROUTER_API_KEY n'est pas configurée sur le serveur.")
        request = urllib.request.Request(
            "https://openrouter.ai/api/v1/models",
            headers={"Authorization": f"Bearer {settings.openrouter_api_key}", "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=12) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            if exc.code in {401, 403}:
                raise ModelCatalogUnavailable("OpenRouter refuse la clé configurée. Vérifiez la clé et les droits du compte fournisseur.") from None
            if exc.code == 429:
                raise ModelCatalogUnavailable("Le catalogue OpenRouter est temporairement limité par le quota. Réessayez plus tard.") from None
            raise ModelCatalogUnavailable(f"OpenRouter ne fournit pas le catalogue (HTTP {exc.code}).") from None
        except (URLError, TimeoutError, OSError):
            raise ModelCatalogUnavailable("FastAPI ne parvient pas à joindre OpenRouter. Vérifiez la connectivité sortante de Render.") from None
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ModelCatalogUnavailable("OpenRouter a renvoyé une réponse de catalogue illisible.") from None
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise ModelCatalogUnavailable("La réponse du catalogue OpenRouter n'a pas le format attendu.")
        models = []
        for item in payload["data"]:
            if not isinstance(item, dict):
                continue
            pricing = item.get("pricing") or {}
            params = item.get("supported_parameters") or []
            model_id = item.get("id")
            if not isinstance(model_id, str) or not model_id:
                continue
            models.append({
                "id": model_id,
                "name": item.get("name") or model_id,
                "provider": model_id.split("/", 1)[0],
                "context_length": item.get("context_length"),
                "input_price_per_million": _price_per_million(pricing.get("prompt")),
                "output_price_per_million": _price_per_million(pricing.get("completion")),
                "supports_reasoning": bool({"reasoning", "reasoning_effort"} & set(params)),
                "supports_reasoning_effort": "reasoning_effort" in params,
            })
        if not models:
            raise ModelCatalogUnavailable("OpenRouter a répondu, mais aucun modèle n'est actuellement disponible.")
        return sorted(models, key=lambda model: (model["provider"], model["name"]))
    except ModelCatalogUnavailable:
        if strict:
            raise
        return []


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
