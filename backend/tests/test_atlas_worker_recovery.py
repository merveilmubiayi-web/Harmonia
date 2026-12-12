from contextlib import contextmanager
from types import SimpleNamespace

from app import mission_worker


def test_checkpoint_message_reads_persisted_final_state(monkeypatch):
    @contextmanager
    def fake_checkpointer(_database_url):
        yield SimpleNamespace(
            get_tuple=lambda _config: SimpleNamespace(
                checkpoint={"channel_values": {"message": "Réponse finale ATLAS"}}
            )
        )

    monkeypatch.setattr(mission_worker, "get_settings", lambda: SimpleNamespace(database_url="postgres://test"))
    monkeypatch.setattr(mission_worker, "mission_checkpointer", fake_checkpointer)

    assert mission_worker._checkpoint_message("mission-1") == "Réponse finale ATLAS"


def test_checkpoint_message_returns_none_when_checkpoint_is_missing(monkeypatch):
    @contextmanager
    def fake_checkpointer(_database_url):
        yield SimpleNamespace(get_tuple=lambda _config: None)

    monkeypatch.setattr(mission_worker, "get_settings", lambda: SimpleNamespace(database_url="postgres://test"))
    monkeypatch.setattr(mission_worker, "mission_checkpointer", fake_checkpointer)

    assert mission_worker._checkpoint_message("mission-1") is None


class _Cursor:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, conversation_id, existing_message=None):
        self.conversation_id = conversation_id
        self.existing_message = existing_message
        self.statements = []

    def execute(self, query, params):
        self.statements.append((query, params))
        if "select conversation_id" in query:
            return _Cursor({"conversation_id": self.conversation_id})
        if "select 1 from public.messages" in query:
            return _Cursor({"exists": 1} if self.existing_message else None)
        return _Cursor()




def test_terminal_recovery_inserts_missing_assistant_message(monkeypatch):
    monkeypatch.setattr(mission_worker, "_checkpoint_message", lambda _mission_id: "Réponse finale")
    conn = FakeConnection("conversation-1")
    job = {"mission_id": "mission-1", "organization_id": "org-1"}

    mission_worker._recover_terminal_message(conn, job, "completed")

    assert any("insert into public.messages" in query for query, _ in conn.statements)


def test_terminal_recovery_does_not_duplicate_existing_message(monkeypatch):
    monkeypatch.setattr(mission_worker, "_checkpoint_message", lambda _mission_id: "Réponse finale")
    conn = FakeConnection("conversation-1", existing_message=True)
    job = {"mission_id": "mission-1", "organization_id": "org-1"}

    mission_worker._recover_terminal_message(conn, job, "completed")

    assert not any("insert into public.messages" in query for query, _ in conn.statements)


def test_terminal_recovery_skips_failed_mission(monkeypatch):
    conn = FakeConnection("conversation-1")
    job = {"mission_id": "mission-1", "organization_id": "org-1"}

    mission_worker._recover_terminal_message(conn, job, "failed")

    assert conn.statements == []
