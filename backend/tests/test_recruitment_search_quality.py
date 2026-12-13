from app.agents.base import AgentOutput
from app.orchestrator.graph import _restrict_agent_sources
from app.services.recruitment_search import build_recruitment_search_query


def test_recruitment_query_uses_relevant_profile_fields_without_contact_details():
    query = build_recruitment_search_query(
        "Je m'appelle Merveil Tshibasu, je cherche un emploi qui correspond à mon profil",
        {
            "display_name": "Merveil Tshibasu",
            "phone": "+243 812 345 678",
            "email": "merveil@example.com",
            "headline": "Développeur Full-Stack",
            "current_role": "Développeur web",
            "industry": "Technologie",
            "skills": ["React", "TypeScript", "Python"],
            "location": "Kinshasa",
            "job_preferences": {"remote": "Télétravail", "contract": "Stage"},
            "summary": "Je m'appelle Merveil et voici mes coordonnées privées.",
        },
        "Analyse du profil et recherche d’offres compatibles",
    )

    lowered = query.casefold()
    assert "développeur full-stack" in lowered
    assert "react" in lowered and "typescript" in lowered
    assert "kinshasa" in lowered
    assert "télétravail" in lowered and "stage" in lowered
    assert "merveil tshibasu" not in lowered
    assert "merveil@example.com" not in lowered
    assert "+243" not in query
    assert "812 345 678" not in query


def test_recruitment_query_sanitizes_contacts_and_self_identification_from_request():
    query = build_recruitment_search_query(
        "Je m'appelle Jean Dupont, mon téléphone est +243 812 345 678. "
        "Je cherche un poste de développeur Python à Kinshasa.",
        {},
        "Recherche d’offres",
    )

    assert "jean dupont" not in query.casefold()
    assert "+243" not in query
    assert "développeur python" in query.casefold()
    assert "kinshasa" in query.casefold()


def test_unverified_job_links_are_removed_before_persistence():
    trusted = "https://jobs.example.org/opening/123"
    output = AgentOutput(
        summary="Deux offres trouvées.",
        sources=[trusted, "https://fake.example.org/source"],
        opportunities=[
            {"title": "Offre vérifiée", "url": trusted},
            {"title": "Lien inventé", "url": "https://fake.example.org/job"},
        ],
    )

    filtered, rejected = _restrict_agent_sources(output, {trusted})

    assert filtered.sources == [trusted]
    assert [item["title"] for item in filtered.opportunities] == ["Offre vérifiée"]
    assert rejected == 2


def test_recruitment_without_search_evidence_cannot_persist_opportunities():
    output = AgentOutput(
        opportunities=[{"title": "Offre supposée", "url": "https://example.org/job"}],
    )

    filtered, rejected = _restrict_agent_sources(output, set())

    assert filtered.opportunities == []
    assert rejected == 1
