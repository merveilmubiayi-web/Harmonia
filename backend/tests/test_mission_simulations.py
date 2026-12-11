"""Simulation de 20 missions métier : couverture de routage et de format de sortie des spécialistes.

Ces tests utilisent un faux LLM déterministe : aucune API externe ni action réelle n'est appelée.
"""
import pytest

from app.agents.specialists import AGENT_SPECS, run_agent
from app.orchestrator.planner import build_plan


SCENARIOS = [
    ("étude de marché", "Recherche les tendances du marché et les concurrents", "research"),
    ("service client", "Traite cette réclamation et prépare une réponse au client", "support"),
    ("rédaction", "Rédige un article de présentation du nouveau service", "writer"),
    ("vente", "Construis une stratégie commerciale pour augmenter les ventes", "business"),
    ("recrutement", "Recherche des offres d'emploi et classe les candidatures", "recruiter"),
    ("droit", "Analyse ce contrat et ses clauses juridiques", "legal_advisor"),
    ("développement", "Développe une application web de gestion", "coder"),
    ("cybersécurité", "Effectue un audit de sécurité informatique de cette API", "security_auditor"),
    ("qualité logicielle", "Fais une revue de code et relève les défauts", "code_auditor"),
    ("analyse de données", "Analyse ces données et calcule les indicateurs", "analyst"),
    ("finance", "Analyse les chiffres du budget et compare les dépenses", "analyst"),
    ("marketing", "Prépare une campagne email et une stratégie de marketing", "business"),
    ("communication", "Rédige une présentation professionnelle et sa mise en page", "writer"),
    ("gestion de projet", "Fais le bilan du projet, les risques et les indicateurs", "analyst"),
    ("veille concurrentielle", "Recherche les actualités et les sources des concurrents", "research"),
    ("logistique", "Compare les données de livraison et analyse les retards", "analyst"),
    ("ressources humaines", "Recherche des offres et des postes pour un recrutement", "recruiter"),
    ("commerce en ligne", "Développe un site web e-commerce avec panier", "coder"),
    ("formation", "Rédige un cours et une présentation pédagogique", "writer"),
    ("conformité sécurité", "Évalue les vulnérabilités et la sécurité informatique", "security_auditor"),
]


class DeterministicLLM:
    def complete_json(self, *, system, user):
        return {
            "summary": "Synthèse simulée, limitée aux éléments fournis.",
            "findings": ["Constat simulé : les données doivent être vérifiées."],
            "sources": [],
            "missing_data": ["Données réelles et sources à fournir."],
            "risks": ["Ne pas exécuter d'action externe sans validation."],
            "opportunities": [],
            "visuals": [],
        }


@pytest.mark.parametrize("domain,prompt,expected_agent", SCENARIOS, ids=[item[0] for item in SCENARIOS])
def test_simulated_mission_routes_to_relevant_specialist_and_returns_structured_output(domain, prompt, expected_agent):
    plan, mode = build_plan(prompt, None)
    selected = {task.agent_key for task in plan}
    assert expected_agent in selected, f"{domain}: {selected}"
    assert selected <= set(AGENT_SPECS) | {"auditor"}

    specialist = next((key for key in selected if key != "auditor"), expected_agent)
    output = run_agent(
        specialist,
        prompt,
        previous_results=[],
        llm=DeterministicLLM(),
        original_request=prompt,
    )
    assert output.summary
    assert isinstance(output.findings, list)
    assert isinstance(output.risks, list)
    assert output.sources == []

class MissionPipelineLLM:
    """LLM déterministe pour traverser les étapes spécialiste -> audit -> synthèse."""

    def complete_json(self, *, system, user):
        if "[SYNTHÈSE FINALE — ATLAS]" in system:
            return {"message": "# Synthèse de mission\\n\\n## Résultats\\nLes constats simulés sont structurés et leurs limites sont explicites."}
        agent_key = next(
            (key for key in AGENT_SPECS if f"[AGENT:{key}]" in system),
            None,
        )
        assert agent_key is not None, "Étape IA inattendue dans la simulation"
        return {
            "summary": f"Résultat structuré pour {agent_key}.",
            "findings": [f"Constat vérifiable à confirmer dans le domaine demandé ({agent_key})."],
            "sources": [],
            "missing_data": ["Sources et données réelles non fournies dans ce test."],
            "risks": ["Aucune action externe ne doit être exécutée pendant une simulation."],
            "opportunities": [],
            "visuals": [],
        }


@pytest.mark.parametrize("domain,prompt,expected_agent", SCENARIOS, ids=[item[0] for item in SCENARIOS])
def test_full_simulated_pipeline_specialist_audit_and_atlas_synthesis(domain, prompt, expected_agent):
    """Traverse le pipeline déterministe complet sans API externe ni action réelle."""
    import json
    from app.orchestrator.graph import SYNTHESIS_PROMPT

    llm = MissionPipelineLLM()
    plan, _mode = build_plan(prompt, None)
    assert any(task.agent_key == expected_agent for task in plan), domain

    previous_results = []
    for task in plan:
        output = run_agent(
            task.agent_key,
            task.instruction,
            previous_results=previous_results,
            llm=llm,
            original_request=prompt,
        )
        assert output.summary
        assert output.findings
        assert isinstance(output.sources, list)
        assert isinstance(output.missing_data, list)
        previous_results.append({
            "agent_key": task.agent_key,
            "summary": output.summary,
            "findings": output.findings,
            "risks": output.risks,
            "sources": output.sources,
        })

    # Si le plan ne contient pas d'auditeur explicite, le contrôle qualité reste obligatoire.
    if not any(item["agent_key"] == "auditor" for item in previous_results):
        audit = run_agent(
            "auditor",
            "Vérifie les résultats, les limites, les contradictions et les risques.",
            previous_results=previous_results,
            llm=llm,
            original_request=prompt,
        )
        assert audit.summary
        previous_results.append({"agent_key": "auditor", "summary": audit.summary, "findings": audit.findings})

    synthesis = llm.complete_json(
        system=SYNTHESIS_PROMPT,
        user=json.dumps({"demande": prompt, "resultats": previous_results}, ensure_ascii=False),
    )["message"]
    assert synthesis.startswith("# Synthèse de mission")
    assert "## Résultats" in synthesis
    assert "agent Recherche" not in synthesis
    assert "agent Analyste" not in synthesis
