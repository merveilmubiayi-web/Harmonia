"""Circuit breakers isolés par dépendance externe."""

from __future__ import annotations

from threading import RLock
from typing import Callable, TypeVar

import pybreaker

T = TypeVar("T")

FAIL_MAX = 3
RESET_TIMEOUT = 30

_registry: dict[str, pybreaker.CircuitBreaker] = {}
_registry_lock = RLock()


def _is_client_http_error(exc: BaseException) -> bool:
    """Les réponses HTTP 4xx signalent une requête invalide, pas une panne fournisseur."""
    response = getattr(exc, "response", None)
    status = getattr(response, "status_code", None)
    return isinstance(status, int) and 400 <= status < 500


def get_breaker(dependency: str) -> pybreaker.CircuitBreaker:
    """Retourne un breaker partagé par dépendance, sûr en environnement multi-threads."""
    key = dependency.strip().lower()
    if not key:
        raise ValueError("Le nom de dépendance est obligatoire.")
    with _registry_lock:
        breaker = _registry.get(key)
        if breaker is None:
            breaker = pybreaker.CircuitBreaker(
                fail_max=FAIL_MAX,
                reset_timeout=RESET_TIMEOUT,
                name=f"harmonia:{key}",
                exclude=[_is_client_http_error],
            )
            _registry[key] = breaker
        return breaker


def call_with_breaker(dependency: str, operation: Callable[[], T]) -> T:
    """Exécute une opération protégée ; l'ouverture est propagée au classifieur H-03."""
    return get_breaker(dependency).call(operation)


def reset_breakers() -> None:
    """Réinitialise le registre, réservé aux tests et aux outils d'administration."""
    with _registry_lock:
        _registry.clear()
