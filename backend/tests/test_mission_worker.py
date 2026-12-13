import pytest

from app.mission_worker import _ensure_mission_execution_finished


@pytest.mark.parametrize("status", ["queued", "running", None, "unknown"])
def test_worker_refuses_to_acknowledge_a_nonfinal_mission(status):
    with pytest.raises(RuntimeError, match="sans statut final"):
        _ensure_mission_execution_finished({"mission": {"status": status}})


@pytest.mark.parametrize("status", ["completed", "failed", "cancelled", "paused", "waiting_approval"])
def test_worker_accepts_only_persisted_mission_end_states(status):
    _ensure_mission_execution_finished({"mission": {"status": status}})
