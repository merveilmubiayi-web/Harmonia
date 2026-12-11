"""Tests unitaires des circuit breakers par dépendance."""

import pytest
import pybreaker

from app.reliability.breakers import call_with_breaker, get_breaker, reset_breakers


def setup_function():
    reset_breakers()


def test_breaker_opens_after_three_consecutive_failures():
    def unavailable():
        raise ConnectionError("offline")

    for _ in range(2):
        with pytest.raises(ConnectionError):
            call_with_breaker("provider-a", unavailable)

    # PyBreaker remplace l'exception du seuil par CircuitBreakerError.
    with pytest.raises(pybreaker.CircuitBreakerError):
        call_with_breaker("provider-a", unavailable)

    with pytest.raises(pybreaker.CircuitBreakerError):
        call_with_breaker("provider-a", lambda: "must not run")


def test_breakers_are_isolated_per_dependency():
    breaker_a = get_breaker("provider-a")
    breaker_b = get_breaker("provider-b")
    assert breaker_a is get_breaker("provider-a")
    assert breaker_a is not breaker_b
    assert breaker_b.call(lambda: "healthy") == "healthy"


def test_breaker_recovers_after_reset_timeout():
    breaker = get_breaker("provider-a")
    breaker.reset_timeout = 0

    def unavailable():
        raise TimeoutError("offline")

    for _ in range(2):
        with pytest.raises(TimeoutError):
            breaker.call(unavailable)

    with pytest.raises(pybreaker.CircuitBreakerError):
        breaker.call(unavailable)

    # Après le délai (0 dans ce test), l'appel suivant passe en half-open.
    assert breaker.call(lambda: "recovered") == "recovered"
