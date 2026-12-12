import pytest
from fastapi import HTTPException

from app.services.agent_registry import _validate


def valid_payload():
    return {
        "agent_key": "custom_finance",
        "name": "Finance personnalisé",
        "supervisor_description": "Analyse financière et suivi des factures de l'organisation.",
        "system_prompt": "Tu es un analyste financier prudent. Ne réalise aucun paiement.",
        "allowed_mcp_servers": ["postgres_readonly"],
    }


def test_registry_accepts_custom_agent_configuration():
    result = _validate(valid_payload(), creating=True)
    assert result["agent_key"] == "custom_finance"
    assert result["allowed_mcp_servers"] == ["postgres_readonly"]
    assert result["system_prompt"].startswith("Tu es")


def test_registry_rejects_unknown_mcp_server():
    payload = valid_payload()
    payload["allowed_mcp_servers"] = ["arbitrary_internal_admin"]
    with pytest.raises(HTTPException) as error:
        _validate(payload, creating=True)
    assert error.value.status_code == 422


def test_registry_rejects_side_effect_tools_without_human_approval():
    payload = valid_payload()
    payload["allowed_mcp_servers"] = ["stripe"]
    payload["requires_human_approval"] = False
    with pytest.raises(HTTPException) as error:
        _validate(payload, creating=True)
    assert error.value.status_code == 422


def test_registry_rejects_unregistered_workflow_key():
    payload = valid_payload()
    payload["execution_mode"] = "workflow"
    payload["workflow_key"] = "execute_arbitrary_python"
    with pytest.raises(HTTPException) as error:
        _validate(payload, creating=True)
    assert error.value.status_code == 422

def test_registry_cannot_shadow_historical_recruiter_or_other_static_agents():
    payload = valid_payload()
    payload["agent_key"] = "recruiter"
    with pytest.raises(HTTPException) as error:
        _validate(payload, creating=True)
    assert error.value.status_code == 409

def test_registry_rejects_workflow_mode_until_complex_subgraphs_are_implemented():
    payload = valid_payload()
    payload["execution_mode"] = "workflow"
    payload["workflow_key"] = "tech_team"
    with pytest.raises(HTTPException) as error:
        _validate(payload, creating=True)
    assert error.value.status_code == 422


def test_registry_rejects_workflow_and_legacy_modes_until_their_subgraphs_exist():
    for mode in ("workflow", "legacy"):
        payload = valid_payload()
        payload["execution_mode"] = mode
        with pytest.raises(HTTPException) as error:
            _validate(payload, creating=True)
        assert error.value.status_code == 422


def test_registry_rejects_workflow_key_until_subgraph_phase():
    payload = valid_payload()
    payload["workflow_key"] = "tech_team"
    with pytest.raises(HTTPException) as error:
        _validate(payload, creating=True)
    assert error.value.status_code == 422

def test_registry_accepts_explicit_tool_allowlist_only_for_allowed_servers():
    payload = valid_payload()
    payload["allowed_mcp_servers"] = ["github"]
    payload["config"] = {"allowed_mcp_tools": ["github_search_code", "github_get_file"], "allow_mcp_data_egress": True}
    result = _validate(payload, creating=True)
    assert result["config"]["allowed_mcp_tools"] == ["github_get_file", "github_search_code"]


def test_registry_rejects_tool_allowlist_without_matching_server():
    payload = valid_payload()
    payload["allowed_mcp_servers"] = ["github"]
    payload["config"] = {"allowed_mcp_tools": ["slack_search_messages"]}
    with pytest.raises(HTTPException) as error:
        _validate(payload, creating=True)
    assert error.value.status_code == 422


def test_registry_rejects_invalid_or_oversized_tool_allowlist():
    for tools in (["../github_search"], ["github_search\nsecret"], [f"github_tool_{i}" for i in range(101)]):
        payload = valid_payload()
        payload["allowed_mcp_servers"] = ["github"]
        payload["config"] = {"allowed_mcp_tools": tools, "allow_mcp_data_egress": True}
        with pytest.raises(HTTPException) as error:
            _validate(payload, creating=True)
        assert error.value.status_code == 422

def test_registry_rejects_mcp_tool_access_without_data_egress_opt_in():
    payload = valid_payload()
    payload["allowed_mcp_servers"] = ["github"]
    payload["config"] = {"allowed_mcp_tools": ["github_search_code"]}
    with pytest.raises(HTTPException) as error:
        _validate(payload, creating=True)
    assert error.value.status_code == 422


def test_registry_requires_boolean_data_egress_policy():
    payload = valid_payload()
    payload["config"] = {"allow_mcp_data_egress": "yes"}
    with pytest.raises(HTTPException) as error:
        _validate(payload, creating=True)
    assert error.value.status_code == 422
