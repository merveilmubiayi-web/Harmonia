"""Retry réseau borné et sélectif pour les dépendances externes."""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from typing import TypeVar

from app.reliability.telemetry import traced_span

T = TypeVar("T")


def retry_transient(
    operation: Callable[[], T],
    *,
    retry_exceptions: tuple[type[BaseException], ...],
    max_attempts: int = 3,
    initial_interval: float = 0.5,
    backoff: float = 2.0,
    sleep: Callable[[float], None] = time.sleep,
    random_value: Callable[[], float] = random.random,
) -> T:
    """Relance uniquement les erreurs réseau explicitement autorisées.

    Full jitter : délai aléatoire dans [0, initial_interval * backoff**n].
    Les erreurs HTTP, de validation et métier ne sont jamais relancées ici.
    """
    if max_attempts < 1:
        raise ValueError("max_attempts doit être supérieur ou égal à 1.")
    if initial_interval < 0 or backoff < 1:
        raise ValueError("Paramètres de backoff invalides.")

    for attempt in range(max_attempts):
        try:
            with traced_span("dependency.retry_attempt", **{"operation": "retry_attempt", "attempt": attempt + 1}):
                return operation()
        except retry_exceptions:
            if attempt + 1 >= max_attempts:
                raise
            ceiling = initial_interval * (backoff ** attempt)
            sleep(max(0.0, min(1.0, random_value())) * ceiling)

    raise RuntimeError("État de retry inaccessible.")
