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


def test_http_5xx_counts_as_failure_but_4xx_does_not():
    class Response:
        def __init__(self, status_code):
            self.status_code = status_code

    class HTTPStatusError(Exception):
        def __init__(self, status_code):
            self.response = Response(status_code)

    breaker = get_breaker("http-provider")
    for _ in range(2):
        with pytest.raises(HTTPStatusError):
            breaker.call(lambda: (_ for _ in ()).throw(HTTPStatusError(503)))
    with pytest.raises(pybreaker.CircuitBreakerError):
        breaker.call(lambda: (_ for _ in ()).throw(HTTPStatusError(503)))

    reset_breakers()
    breaker = get_breaker("http-client-error")
    for _ in range(5):
        with pytest.raises(HTTPStatusError):
            breaker.call(lambda: (_ for _ in ()).throw(HTTPStatusError(401)))
    assert breaker.current_state == pybreaker.STATE_CLOSED
