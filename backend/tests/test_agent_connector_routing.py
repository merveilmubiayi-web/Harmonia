from app.services import connectors


def test_specialist_connector_access_is_least_privilege():
    assert connectors.agent_can_access_connector("coder", "github")
    assert connectors.agent_can_access_connector("coder", "google_drive")
    assert not connectors.agent_can_access_connector("coder", "gmail")
    assert connectors.agent_can_access_connector("recruiter", "gmail")
    assert connectors.agent_can_access_connector("recruiter", "google_drive")
    assert connectors.agent_can_access_connector("recruiter", "google_calendar")
    assert not connectors.agent_can_access_connector("recruiter", "github")
    assert connectors.agent_can_access_connector("writer", "gmail")
    assert not connectors.agent_can_access_connector("writer", "github")
    assert connectors.agent_can_access_connector("support", "hubspot")
    assert not connectors.agent_can_access_connector("unknown_agent", "github")


def test_all_specialists_have_explicit_connector_allowlists():
    expected = {
        "research", "business", "analyst", "support", "writer", "coder",
        "code_auditor", "security_auditor", "auditor", "legal_advisor", "recruiter",
    }
    assert expected <= set(connectors.AGENT_CONNECTOR_ACCESS)


def test_external_write_actions_are_restricted_by_specialist():
    assert connectors.agent_can_execute_connector_action("business", "google_drive", "create_file")
    assert connectors.agent_can_execute_connector_action("business", "google_calendar", "delete_event")
    assert connectors.agent_can_execute_connector_action("writer", "google_drive", "update_file")
    assert connectors.agent_can_execute_connector_action("recruiter", "google_calendar", "create_event")
    assert not connectors.agent_can_execute_connector_action("recruiter", "google_drive", "delete_file")
    assert not connectors.agent_can_execute_connector_action("research", "gmail", "send_email")
    assert not connectors.agent_can_execute_connector_action("coder", "gmail", "send_email")
    assert not connectors.agent_can_execute_connector_action("unknown_agent", "google_drive", "create_file")
