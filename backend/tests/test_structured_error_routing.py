"""Tests de classification des erreurs et de décision Atlas."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.agents.base import LLMNotConfiguredError
from app.orchestrator import graph
from app.reliability.errors import classify_agent_error


@pytest.mark.parametrize(
    "error,category,retryable",
    [
        (TimeoutError("private detail"), "timeout", True),
        (LLMNotConfiguredError("missing key"), "tool_unavailable", False),
        (__import__("json").JSONDecodeError("invalid json", "{}", 1), "invalid_schema", False),
        (RuntimeError("private detail"), "internal", False),
    ],
)
def test_classifies_agent_errors_without_leaking_exception_details(error, category, retryable):
    result = classify_agent_error(error)
    assert result["category"] == category
    assert result["retryable"] is retryable
    assert "private detail" not in result["message"]
    assert "missing key" not in result["message"]


def test_classifies_open_circuit_breaker():
    class CircuitBreakerError(Exception):
        pass

    result = classify_agent_error(CircuitBreakerError("open"))
    assert result["category"] == "breaker_open"
    assert result["retryable"] is False


def test_classifies_provider_rate_limit_as_unavailable():
    class RateLimitError(Exception):
        status_code = 429

    result = classify_agent_error(RateLimitError("quota"))
    assert result["category"] == "tool_unavailable"
    assert result["retryable"] is True


def test_atlas_decision_routes_to_finish_when_tasks_are_failed(monkeypatch):
    mission_id = "8b9f4c84-b70d-4a4c-86d8-1c7a6f3a8a11"
    ctx = SimpleNamespace(
        conn=SimpleNamespace(commit=lambda: None),
        organization_id="org",
        actor=SimpleNamespace(id="actor"),
    )
    monkeypatch.setattr(graph.mission_db, "get_mission_status", lambda *args, **kwargs: "running")
    monkeypatch.setattr(
        graph.mission_db,
        "list_tasks",
        lambda *_: [
            {"status": "failed", "output": {"category": "timeout", "retryable": True}},
            {"status": "completed", "output": {}},
        ],
    )
    with patch.object(graph, "record_event") as audit:
        command = graph._atlas_decision_node(ctx, {"mission_id": mission_id, "paused": False})

    assert command.goto == "finish"
    audit.assert_called_once()
    assert audit.call_args.args[3] == "mission.atlas_decision"
    assert audit.call_args.args[4]["failed_categories"] == ["timeout"]


def test_atlas_decision_routes_back_to_execute_when_queued_tasks_remain(monkeypatch):
    ctx = SimpleNamespace(
        conn=SimpleNamespace(commit=lambda: None),
        organization_id="org",
        actor=SimpleNamespace(id="actor"),
    )
    monkeypatch.setattr(graph.mission_db, "get_mission_status", lambda *args, **kwargs: "running")
    monkeypatch.setattr(
        graph.mission_db,
        "list_tasks",
        lambda *_: [{"status": "queued", "output": {}}],
    )
    with patch.object(graph, "record_event"):
        command = graph._atlas_decision_node(
            ctx, {"mission_id": "8b9f4c84-b70d-4a4c-86d8-1c7a6f3a8a11", "paused": False}
        )
    assert command.goto == "execute"


def test_atlas_decision_does_not_restart_a_paused_mission(monkeypatch):
    ctx = SimpleNamespace(
        conn=SimpleNamespace(commit=lambda: None),
        organization_id="org",
        actor=SimpleNamespace(id="actor"),
    )
    monkeypatch.setattr(graph.mission_db, "list_tasks", lambda *_: [{"status": "queued", "output": {}}])
    with patch.object(graph, "record_event"):
        command = graph._atlas_decision_node(
            ctx, {"mission_id": "8b9f4c84-b70d-4a4c-86d8-1c7a6f3a8a11", "paused": True}
        )
    assert command.goto == "finish"
