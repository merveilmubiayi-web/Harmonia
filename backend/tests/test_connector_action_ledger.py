"""Tests du registre anti-doublon des actions externes."""
from uuid import uuid4

from app.services.connector_action_ledger import reserve_action, finish_action


class FakeConnection:
    def __init__(self):
        self.rows = {}
        self.commits = 0

    def execute(self, query, params):
        normalized = " ".join(query.split())
        if normalized.startswith("insert into public.connector_action_executions"):
            approval_id, fingerprint = params
            if approval_id in self.rows:
                return FakeCursor(None)
            self.rows[approval_id] = {
                "action_fingerprint": fingerprint,
                "status": "executing",
                "result": None,
                "error": None,
            }
            return FakeCursor({"approval_id": approval_id})
        if normalized.startswith("select action_fingerprint"):
            return FakeCursor(self.rows.get(params[0]))
        if normalized.startswith("update public.connector_action_executions"):
            status, result, error, approval_id = params
            row = self.rows.get(approval_id)
            if row is None or row["status"] != "executing":
                return FakeCursor(None)
            import json
            row.update({"status": status, "result": json.loads(result) if result else None, "error": error})
            return FakeCursor({"approval_id": approval_id})
        raise AssertionError(f"SQL inattendu: {normalized}")

    def commit(self):
        self.commits += 1


class FakeCursor:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


def test_action_reservation_is_unique_and_crash_does_not_replay_side_effect():
    conn = FakeConnection()
    approval_id = uuid4()
    action = {"provider": "gmail", "operation": "send_email", "to": ["a@example.com"], "subject": "Test"}

    first = reserve_action(conn, approval_id=approval_id, action=action)
    assert first == {"claimed": True, "status": "executing"}

    # Simule un crash après le succès éventuel du fournisseur, avant l'écriture du résultat.
    retry = reserve_action(conn, approval_id=approval_id, action=action)
    assert retry["claimed"] is False
    assert retry["status"] == "executing"
    assert conn.commits == 2


def test_successful_action_returns_persisted_result_without_reexecution():
    conn = FakeConnection()
    approval_id = uuid4()
    action = {"provider": "gmail", "operation": "create_draft", "subject": "Offre"}
    assert reserve_action(conn, approval_id=approval_id, action=action)["claimed"] is True

    result = {"executed": True, "provider_id": "gmail-message-123"}
    assert finish_action(conn, approval_id=approval_id, status="succeeded", result=result) is True

    replay = reserve_action(conn, approval_id=approval_id, action=action)
    assert replay["claimed"] is False
    assert replay["status"] == "succeeded"
    assert replay["result"] == result


def test_uncertain_action_is_marked_unknown_and_never_retried():
    conn = FakeConnection()
    approval_id = uuid4()
    action = {"provider": "gmail", "operation": "send_email", "subject": "Incertain"}
    reserve_action(conn, approval_id=approval_id, action=action)
    assert finish_action(conn, approval_id=approval_id, status="unknown", error="Résultat fournisseur incertain")
    retry = reserve_action(conn, approval_id=approval_id, action=action)
    assert retry["status"] == "unknown"
    assert retry["claimed"] is False


def test_approval_cannot_be_reused_with_modified_action_payload():
    conn = FakeConnection()
    approval_id = uuid4()
    reserve_action(conn, approval_id=approval_id, action={"provider": "gmail", "subject": "Initial"})
    changed = reserve_action(conn, approval_id=approval_id, action={"provider": "gmail", "subject": "Modifié"})
    assert changed["claimed"] is False
    assert changed["status"] == "conflict"
