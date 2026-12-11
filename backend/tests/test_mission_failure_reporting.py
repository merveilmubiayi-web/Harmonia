"""Tests for durable, user-visible mission failure handling."""

from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import patch

from app.services import conversations


class _Result:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class _Connection:
    def __init__(self, status):
        self.status = status
        self.statements = []
        self.commits = 0
        self.rollbacks = 0

    def rollback(self):
        self.rollbacks += 1

    def commit(self):
        self.commits += 1

    def execute(self, sql, params=None):
        self.statements.append((sql, params))
        if "select id, status from public.missions" in sql:
            return _Result({"id": mission_id, "status": self.status})
        if "select count(*) as total from public.tasks" in sql:
            # Ce test représente une mission dont le plan a déjà créé des tâches.
            return _Result({"total": 1})
        return _Result()


mission_id = uuid4()


@patch("app.services.conversations.record_event")
@patch("app.services.conversations.mission_db.get_mission_detail")
def test_running_mission_failure_is_saved_and_reported(mock_detail, mock_event):
    mock_detail.return_value = {
        "mission": {"id": mission_id, "status": "failed"},
        "tasks": [{"status": "failed"}],
        "pending_approvals": [],
    }
    conn = _Connection("running")
    actor = SimpleNamespace(id=uuid4())

    result = conversations._persist_execution_failure(
        conn, actor, uuid4(), uuid4(), "mission objective",
        RuntimeError("internal detail must not leak"), mission_id=mission_id,
    )

    sql = "\n".join(statement for statement, _ in conn.statements)
    assert "update public.tasks" in sql and "status='failed'" in sql
    assert "update public.missions set status='failed'" in sql
    assert "insert into public.messages" in sql
    assert result["mission"]["status"] == "failed"
    assert "RuntimeError" in result["message"]
    assert "internal detail must not leak" not in result["message"]
    assert conn.commits == 1
    mock_event.assert_called_once()


@patch("app.services.conversations.record_event")
@patch("app.services.conversations.mission_db.get_mission_detail")
def test_paused_mission_is_not_overwritten_by_failure_handler(mock_detail, mock_event):
    mock_detail.return_value = {
        "mission": {"id": mission_id, "status": "paused"},
        "tasks": [{"status": "queued"}],
        "pending_approvals": [],
    }
    conn = _Connection("paused")
    actor = SimpleNamespace(id=uuid4())

    result = conversations._persist_execution_failure(
        conn, actor, uuid4(), uuid4(), "mission objective",
        RuntimeError("temporary"), mission_id=mission_id,
    )

    sql = "\n".join(statement for statement, _ in conn.statements)
    assert "update public.tasks" not in sql
    assert "update public.missions set status='failed'" not in sql
    assert "reprise reste possible" in result["message"]
    assert conn.commits == 1
