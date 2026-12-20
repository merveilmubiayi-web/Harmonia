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



def test_development_mission_always_runs_codeur_then_code_auditor():
    plan, mode = build_plan("Crée un site web pour mon entreprise", None)
    assert mode == "regle:developpement"
    assert _keys(plan) == ["coder", "code_auditor", "auditor"]
    assert plan[0].action == "draft"
    assert plan[1].action == "read"

def test_explicit_github_repository_changes_route_to_claude_codeur():
    plan, mode = build_plan(
        "Corrige le bug dans le dépôt merveilmubiayi-web/Harmonia et exécute les tests",
        None,
    )
    assert mode == "regle:claude_codeur"
    assert _keys(plan) == ["claude_codeur", "code_auditor", "auditor"]
    assert plan[0].action == "draft"


def test_generic_code_creation_without_github_target_stays_with_coder():
    plan, mode = build_plan("Crée un site web pour mon entreprise", None)
    assert mode == "regle:developpement"
    assert _keys(plan) == ["coder", "code_auditor", "auditor"]


def test_cv_and_cover_letter_requests_route_directly_to_writer_even_if_llm_suggests_research():
    llm = _ScriptedLLM({"tasks": [
        {"agent_key": "research", "title": "Recherche", "instruction": "x", "action": "read"}
    ]})
    plan, mode = build_plan("Ecrit moi un CV professionnel", llm)
    assert mode == "regle:redaction"
    assert _keys(plan) == ["writer"]
    assert plan[0].action == "draft"

    plan, mode = build_plan("Écris-moi une lettre de motivation", None)
    assert mode == "regle:redaction"
    assert _keys(plan) == ["writer"]


def test_existing_cv_analysis_does_not_get_misrouted_to_writer():
    plan, _ = build_plan("Analyse mon CV et dis-moi ce qui manque", None)
    assert "writer" not in _keys(plan)


def test_github_read_only_review_does_not_launch_claude_codeur():
    plan, mode = build_plan("Analyse le dépôt merveilmubiayi-web/Harmonia sans rien modifier", None)
    assert mode == "regle:developpement"
    assert _keys(plan) == ["coder", "code_auditor", "auditor"]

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


def _finance_registry_agent():
    return {
        "agent_key": "finance",
        "name": "Agent Finance & Facturation",
        "supervisor_description": "Préparation de devis, factures, paiements et analyse de budget.",
        "execution_mode": "react",
        "is_active": True,
        "config": {"routing_keywords": ["finance", "facture", "devis", "budget", "couts", "cout"]},
    }


def test_supervisor_prompt_includes_only_active_registry_specialists():
    llm = _ScriptedLLM({"tasks": [
        {"agent_key": "finance", "title": "Facturation", "instruction": "Prépare un devis", "action": "read"}
    ]})
    plan, mode = build_plan("Prépare un devis", llm, registry_agents=[
        _finance_registry_agent(),
        {**_finance_registry_agent(), "agent_key": "inactive", "is_active": False},
    ])
    assert mode == "llm"
    assert _keys(plan) == ["finance"]


def test_supervisor_rejects_registry_agent_not_in_tenant_catalog():
    llm = _ScriptedLLM({"tasks": [
        {"agent_key": "finance_hidden", "title": "Finance", "instruction": "x", "action": "read"}
    ]})
    plan, mode = build_plan("Bonjour", llm, registry_agents=[_finance_registry_agent()])
    assert "finance_hidden" not in _keys(plan)
    assert mode == "mots-cles"


def test_registry_keyword_fallback_routes_to_configured_specialist():
    plan, mode = build_plan("Prépare une facture avec un devis", None, registry_agents=[_finance_registry_agent()])
    assert mode == "mots-cles"
    assert _keys(plan) == ["finance"]


def test_registry_inactive_and_workflow_agents_are_not_routable():
    inactive = {**_finance_registry_agent(), "is_active": False}
    workflow = {**_finance_registry_agent(), "agent_key": "tech_team", "execution_mode": "workflow"}
    plan, _ = build_plan("Prépare une facture avec un devis", None, registry_agents=[inactive, workflow])
    assert "finance" not in _keys(plan)
    assert "tech_team" not in _keys(plan)

def test_supervisor_receives_registry_descriptions_not_private_system_prompts():
    class CaptureLLM:
        system = ""

        def complete_json(self, *, system, user):
            self.system = system
            return {"tasks": [
                {"agent_key": "finance", "title": "Finance", "instruction": "Prépare le devis", "action": "read"}
            ]}

    llm = CaptureLLM()
    registry = _finance_registry_agent()
    registry["system_prompt"] = "SECRET_PROMPT_SHOULD_NOT_REACH_PLANNER"
    plan, _ = build_plan("Prépare un devis", llm, registry_agents=[registry])
    assert _keys(plan) == ["finance"]
    assert "Préparation de devis" in llm.system or registry["supervisor_description"] in llm.system
    assert "SECRET_PROMPT_SHOULD_NOT_REACH_PLANNER" not in llm.system

def test_domain_specialist_can_override_generic_management_rule_when_signal_is_clear():
    plan, mode = build_plan(
        "Analyse le budget finance et prépare les prévisions",
        None,
        registry_agents=[{
            **_finance_registry_agent(),
            "config": {"routing_keywords": ["finance", "budget", "prévisions"]},
        }],
    )
    assert mode == "mots-cles:registre"
    assert _keys(plan) == ["finance"]

def test_single_explicit_registry_keyword_routes_to_its_specialist():
    plan, mode = build_plan("facture", None, [_finance_registry_agent()])
    assert mode == "mots-cles"
    assert _keys(plan) == ["finance"]


def test_supervisor_can_decompose_one_request_across_multiple_configured_specialists():
    class CaptureLLM:
        def __init__(self):
            self.system = ""

        def complete_json(self, *, system, user):
            self.system = system
            return {"tasks": [
                {"agent_key": "finance", "title": "Analyse financière", "instruction": "Vérifier les coûts", "action": "read"},
                {"agent_key": "marketing", "title": "Analyse marketing", "instruction": "Étudier le marché", "action": "read"},
            ]}

    llm = CaptureLLM()
    registry = [
        _finance_registry_agent(),
        {
            "agent_key": "marketing",
            "name": "Agent Marketing",
            "supervisor_description": "Étude de marché, stratégie éditoriale et marketing digital.",
            "execution_mode": "react",
            "is_active": True,
            "config": {"routing_keywords": ["marketing", "marché", "campagne"]},
        },
    ]
    plan, mode = build_plan("Prépare un devis et une campagne de communication", llm, registry_agents=registry)
    assert mode == "llm"
    assert {"finance", "marketing"} <= set(_keys(plan))
    assert _keys(plan)[-1] == "auditor"
    assert "Agent Marketing" in llm.system


def test_registry_fallback_does_not_route_ambiguous_equal_specialist_matches():
    finance = _finance_registry_agent()
    marketing = {
        "agent_key": "marketing",
        "name": "Agent Marketing",
        "supervisor_description": "Prépare les campagnes et contenus marketing.",
        "execution_mode": "react",
        "is_active": True,
        "config": {"routing_keywords": ["campagne", "contenu"]},
    }
    plan, mode = build_plan("budget contenu", None, registry_agents=[finance, marketing])
    assert mode == "mots-cles"
    assert "finance" not in _keys(plan)
    assert "marketing" not in _keys(plan)


def _marketing_registry_agent():
    return {
        "agent_key": "marketing",
        "name": "Agent Marketing & Contenu",
        "supervisor_description": "SEO, stratégie de marque, campagnes et communication.",
        "execution_mode": "react",
        "is_active": True,
        "config": {"routing_keywords": ["marketing", "seo", "campagne"]},
    }


def test_website_creation_is_deterministically_routed_to_coder_even_if_llm_suggests_marketing():
    llm = _ScriptedLLM({"tasks": [
        {"agent_key": "marketing", "title": "Marketing", "instruction": "x", "action": "read"}
    ]})
    plan, mode = build_plan("Peux-tu me créer un site web vitrine ?", llm, registry_agents=[_marketing_registry_agent()])
    assert mode == "regle:developpement"
    assert "coder" in _keys(plan)
    assert "code_auditor" in _keys(plan)
    assert "marketing" not in _keys(plan)


def test_repository_analysis_is_routed_to_codeur_and_reviewer():
    plan, mode = build_plan("Analyse le dépôt merveilmubiayi-web/Harmonia", None)
    assert mode == "regle:developpement"
    assert _keys(plan)[:2] == ["coder", "code_auditor"]


def test_named_company_analysis_does_not_default_to_marketing_agent():
    llm = _ScriptedLLM({"tasks": [
        {"agent_key": "marketing", "title": "Marketing", "instruction": "x", "action": "read"}
    ]})
    plan, mode = build_plan("Analyse Congo Zando", llm, registry_agents=[_marketing_registry_agent()])
    assert mode == "regle:analyse_entreprise"
    assert _keys(plan)[:2] == ["research", "analyst"]
    assert "marketing" not in _keys(plan)


def test_explicit_marketing_analysis_uses_research_before_marketing():
    plan, mode = build_plan(
        "Analyse la stratégie SEO et marketing de Congo Zando",
        None,
        registry_agents=[_marketing_registry_agent()],
    )
    assert mode == "regle:marketing"
    assert _keys(plan)[:2] == ["research", "marketing"]


def test_development_routing_does_not_capture_job_search():
    plan, mode = build_plan("Trouve-moi des offres d'emploi de développeur web", None)
    assert mode == "regle:recrutement"
    assert _keys(plan) == ["recruiter"]


def test_company_analysis_routing_is_not_case_sensitive():
    plan, mode = build_plan("analyse congo zando", None)
    assert mode == "regle:analyse_entreprise"
    assert _keys(plan)[:2] == ["research", "analyst"]


def test_code_review_without_explicit_repository_slug_still_uses_coder():
    plan, mode = build_plan("Analyse le code de mon application", None)
    assert mode == "regle:developpement"
    assert _keys(plan)[:2] == ["coder", "code_auditor"]


def test_ordinary_sales_analysis_does_not_trigger_company_research_pipeline():
    plan, mode = build_plan("Analyse les ventes du trimestre", None)
    assert mode != "regle:analyse_entreprise"
    assert "analyst" in _keys(plan)
    assert "research" not in _keys(plan)
