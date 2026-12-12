from uuid import uuid4

from app.services.agent_registry import get_agent


class FakeResult:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, row):
        self.row = row
        self.query = None
        self.params = None

    def execute(self, query, params):
        self.query = query
        self.params = params
        return FakeResult(self.row)


def test_inactive_tenant_override_does_not_fall_back_to_global_template():
    organization_id = uuid4()
    conn = FakeConnection({
        "agent_key": "finance",
        "organization_id": organization_id,
        "is_active": False,
        "name": "Finance désactivé",
    })
    assert get_agent(conn, organization_id, "finance", active_only=True) is None
    assert "order by (organization_id = %s) desc" in conn.query
    assert "is_active = true" not in conn.query


def test_admin_can_read_inactive_effective_override():
    organization_id = uuid4()
    row = {
        "agent_key": "finance",
        "organization_id": organization_id,
        "is_active": False,
        "name": "Finance désactivé",
    }
    conn = FakeConnection(row)
    assert get_agent(conn, organization_id, "finance", active_only=False) == row
