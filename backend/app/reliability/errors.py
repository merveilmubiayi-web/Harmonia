"""Classification stable et sûre des erreurs rencontrées par les agents."""

from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError


def classify_agent_error(exc: BaseException) -> dict[str, Any]:
    """Convertit une exception technique en statut exploitable par Atlas.

    Aucun message d'exception brut ni secret n'est exposé à l'utilisateur.
    Les retries réseau sont déjà bornés à leur frontière par H-02.
    """
    name = type(exc).__name__
    module = type(exc).__module__.lower()
    status = getattr(exc, "status_code", None)
    response = getattr(exc, "response", None)
    if status is None and response is not None:
        status = getattr(response, "status_code", None)

    if name in {"CircuitBreakerError", "CircuitOpenError"} or "breaker_open" in name.lower():
        category = "breaker_open"
        message = "Le service externe est temporairement suspendu après plusieurs échecs."
        retryable = False
    elif name == "LLMNotConfiguredError":
        category = "tool_unavailable"
        message = "Aucun service de modèle IA n'est configuré pour cette opération."
        retryable = False
    elif isinstance(exc, TimeoutError) or "timeout" in name.lower():
        category = "timeout"
        message = "Le service n'a pas répondu dans le délai prévu."
        retryable = True
    elif isinstance(exc, (ValidationError, json.JSONDecodeError)):
        category = "invalid_schema"
        message = "La réponse reçue ne respecte pas le format de données attendu."
        retryable = False
    elif (
        module.startswith(("openai", "httpx"))
        or name in {"APIConnectionError", "APIStatusError", "RateLimitError", "ConnectError"}
        or status == 429
        or (isinstance(status, int) and status >= 500)
    ):
        category = "tool_unavailable"
        message = "Un service externe est indisponible ou a refusé temporairement la requête."
        retryable = status == 429 or (isinstance(status, int) and status >= 500) or name == "APIConnectionError"
    else:
        category = "internal"
        message = "Une erreur interne a empêché cette étape de se terminer."
        retryable = False

    return {
        "error": "erreur_agent",
        "code": category,
        "category": category,
        "source": "llm" if module.startswith("openai") or name == "LLMNotConfiguredError" else ("tool" if module.startswith("httpx") else "agent"),
        "retryable": retryable,
        "message": message,
    }
