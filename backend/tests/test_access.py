from uuid import uuid4

import pytest

from app.access import get_active_membership
from app.permissions import Role


class Cursor:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, status):
        self.status = status

    def execute(self, query, params):
        return Cursor({
            "organization_id": params[0],
            "user_id": params[1],
            "role": "member",
            "status": self.status,
        })


@pytest.mark.parametrize("status", ["suspended", "removed", "inactive", "unknown", None])
def test_non_active_membership_states_are_rejected(status):
    assert get_active_membership(FakeConnection(status), uuid4(), uuid4()) is None


def test_active_membership_is_returned():
    organization_id, user_id = uuid4(), uuid4()

    membership = get_active_membership(FakeConnection("active"), user_id, organization_id)

    assert membership is not None
    assert membership.organization_id == organization_id
    assert membership.user_id == user_id
    assert membership.role is Role.MEMBER
