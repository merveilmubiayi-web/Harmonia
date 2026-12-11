"""Routage des recherches publiques vers les plateformes professionnelles autorisées.

Ce module ne se connecte pas aux comptes des plateformes et ne contourne pas
leurs contrôles. Il prépare uniquement des filtres de domaines pour le moteur
de recherche Web configuré côté serveur.
"""

from __future__ import annotations

MARKETPLACE_DOMAINS: dict[str, tuple[str, ...]] = {
    "upwork": ("upwork.com",),
    "fiverr": ("fiverr.com",),
    "freelancer": ("freelancer.com",),
    "malt": ("malt.com",),
    "peopleperhour": ("peopleperhour.com",),
    "contra": ("contra.com",),
}

JOB_SOURCE_DOMAINS = ("emploi.cd", "cd.linkedin.com", "linkedin.com", "tocongo.com", "reliefweb.int", "unjobs.org", "careers.un.org", "jobs.un.org")

ALL_MARKETPLACE_DOMAINS = tuple(
    domain for domains in MARKETPLACE_DOMAINS.values() for domain in domains
)


def search_domains_for_query(query: str) -> list[str]:
    """Retourne des domaines ciblés pour une requête sans imposer de faux statut connecté."""
    lowered = query.casefold()
    selected: list[str] = []
    if "linkedin" in lowered:
        selected.append("linkedin.com")

    named = [
        domain
        for platform, domains in MARKETPLACE_DOMAINS.items()
        if platform in lowered
        for domain in domains
    ]
    if named:
        selected.extend(named)
    elif any(term in lowered for term in ("freelance", "mission indépendante", "plateforme freelance")):
        selected.extend(ALL_MARKETPLACE_DOMAINS)

    if any(term in lowered for term in ("emploi", "job", "recrut", "offre", "poste", "candidature", "stage", "career", "vacancy")):
        selected.extend(JOB_SOURCE_DOMAINS)
    return list(dict.fromkeys(selected))
