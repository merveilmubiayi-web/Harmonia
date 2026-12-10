"""Tests unitaires de la politique de retry réseau."""

import pytest

from app.reliability.retry import retry_transient


def test_retries_transient_errors_with_exponential_full_jitter():
    attempts = {"count": 0}
    delays = []

    def flaky():
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise TimeoutError("temporary network timeout")
        return "ok"

    result = retry_transient(
        flaky,
        retry_exceptions=(ConnectionError, TimeoutError),
        max_attempts=3,
        initial_interval=0.5,
        backoff=2.0,
        sleep=delays.append,
        random_value=lambda: 0.5,
    )

    assert result == "ok"
    assert attempts["count"] == 3
    assert delays == [0.25, 0.5]


def test_stops_after_three_attempts_and_reraises_last_network_error():
    attempts = {"count": 0}

    def unavailable():
        attempts["count"] += 1
        raise ConnectionError("offline")

    with pytest.raises(ConnectionError, match="offline"):
        retry_transient(
            unavailable,
            retry_exceptions=(ConnectionError, TimeoutError),
            max_attempts=3,
            sleep=lambda _: None,
            random_value=lambda: 0.0,
        )

    assert attempts["count"] == 3


def test_does_not_retry_http_or_application_errors():
    attempts = {"count": 0}

    def invalid_request():
        attempts["count"] += 1
        raise ValueError("invalid payload")

    with pytest.raises(ValueError, match="invalid payload"):
        retry_transient(
            invalid_request,
            retry_exceptions=(ConnectionError, TimeoutError),
            max_attempts=3,
            sleep=lambda _: None,
        )

    assert attempts["count"] == 1


def test_rejects_invalid_retry_configuration():
    with pytest.raises(ValueError, match="max_attempts"):
        retry_transient(lambda: None, retry_exceptions=(TimeoutError,), max_attempts=0)

    with pytest.raises(ValueError, match="backoff"):
        retry_transient(lambda: None, retry_exceptions=(TimeoutError,), backoff=0.5)
