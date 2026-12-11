"""Planification d'ATLAS : le plan final est toujours corrigé côté serveur."""

from app.orchestrator.planner import build_plan, keyword_plan


class _BrokenLLM:
    def complete_json(self, *, system, user):
        raise RuntimeError("service indisponible")


class _ScriptedLLM:
    def __init__(self, payload):
        self.payload = payload

    def complete_json(self, *, system, user):
        return self.payload


def _keys(tasks):
    return [t.agent_key for t in tasks]


def test_keyword_plan_detects_sensitive_send_and_adds_approval_task():
    plan = keyword_plan("Recherche les concurrents et envoie un email à nos prospects")
    by_agent = {t.agent_key: t for t in plan}
    assert {"research", "business"} <= set(by_agent)
    assert by_agent["business"].action == "send_outreach"


def test_simple_mission_skips_redundant_general_auditor():
    plan, mode = build_plan("Analyse les données du trimestre", None)
    assert mode == "mots-cles"
    assert _keys(plan) == ["analyst"]


def test_multi_agent_mission_keeps_general_auditor():
    plan, _ = build_plan("Recherche et analyse le marché concurrentiel", None)
    assert _keys(plan)[-1] == "auditor"


def test_llm_plan_cannot_hide_a_sensitive_action():
    llm = _ScriptedLLM({"tasks": [{"agent_key": "research", "title": "R", "instruction": "x", "action": "read"}]})
    plan, mode = build_plan("Recherche des leads puis envoie-leur un message", llm)
    assert mode == "llm"
    sensitive = [t for t in plan if t.action == "send_outreach"]
    assert len(sensitive) == 1 and sensitive[0].agent_key == "business"


def test_llm_plan_cannot_inject_auditor_or_unknown_agents():
    llm = _ScriptedLLM({"tasks": [
        {"agent_key": "auditor", "title": "faux", "instruction": "x", "action": "read"},
        {"agent_key": "shell-root", "title": "pirate", "instruction": "x", "action": "read"},
        {"agent_key": "analyst", "title": "A", "instruction": "x", "action": "read"},
    ]})
    plan, _ = build_plan("Analyse les chiffres", llm)
    assert _keys(plan) == ["analyst"]


def test_failing_llm_falls_back_to_keyword_plan():
    plan, mode = build_plan("Recherche la concurrence", _BrokenLLM())
    assert mode == "mots-cles"
    assert _keys(plan) == ["research"]


def test_empty_llm_plan_falls_back_to_keyword_plan():
    plan, mode = build_plan("Bonjour", _ScriptedLLM({"tasks": []}))
    assert mode == "mots-cles"
    assert _keys(plan) == ["research"]


def test_job_search_is_always_routed_to_recruiter_even_if_llm_suggests_coder():
    llm = _ScriptedLLM({"tasks": [
        {"agent_key": "coder", "title": "Développement", "instruction": "x", "action": "read"}
    ]})
    plan, mode = build_plan(
        "Trouve-moi des offres de travail qui correspondent à mon profil de développeur",
        llm,
    )
    assert mode == "regle:recrutement"
    assert _keys(plan) == ["recruiter"]


def test_developer_job_title_does_not_trigger_coder_keyword():
    assert "coder" not in _keys(keyword_plan("Je suis développeur full-stack à Kinshasa"))


def test_recruitment_requests_use_dedicated_specialist():
    plan, mode = build_plan("Trouve des offres d’emploi de développeur à Kinshasa", None)
    assert mode == "regle:recrutement"
    assert _keys(plan) == ["recruiter"]


def test_recruitment_keywords_do_not_route_to_coder_or_duplicate_research():
    plan = keyword_plan("Je cherche un emploi comme développeur full-stack")
    assert _keys(plan) == ["recruiter"]
    assert "coder" not in _keys(plan)
