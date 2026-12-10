"""Contrats de statut pour les fins de mission ATLAS."""

from app.orchestrator.graph import _final_status


def test_empty_mission_is_failed_instead_of_successful():
    # Une mission sans tâche indique un plan manquant ou une incohérence persistée.
    assert _final_status([]) == "failed"


def test_mission_with_only_cancelled_tasks_is_cancelled():
    assert _final_status([{"status": "cancelled"}, {"status": "cancelled"}]) == "cancelled"


def test_any_failed_task_keeps_mission_failed_even_if_other_work_completed():
    assert _final_status([{"status": "completed"}, {"status": "failed"}]) == "failed"


def test_completed_and_cancelled_tasks_can_finish_successfully():
    assert _final_status([{"status": "completed"}, {"status": "cancelled"}]) == "completed"
