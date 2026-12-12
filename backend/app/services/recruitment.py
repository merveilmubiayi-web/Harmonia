"""Recrutement : grille explicable d'adéquation profil/offre.

Le score est une aide à la décision calculée uniquement à partir des données
disponibles. Il n'est jamais présenté comme une probabilité d'embauche.
"""
from __future__ import annotations

import re
from collections.abc import Mapping

WEIGHTS = {
    "skills": 30,
    "experience": 20,
    "education": 15,
    "location": 15,
    "languages": 10,
    "other_requirements": 10,
}


def _tokens(value: object) -> set[str]:
    if isinstance(value, str):
        text = value
    elif isinstance(value, Mapping):
        text = " ".join(str(item) for item in value.values() if item is not None)
    elif isinstance(value, (list, tuple, set)):
        text = " ".join(str(item) for item in value if item is not None)
    else:
        return set()
    return set(re.findall(r"[a-zA-ZÀ-ÿ0-9+#.]{2,}", text.casefold()))


def _overlap(profile: set[str], requirements: set[str]) -> float | None:
    if not profile or not requirements:
        return None
    return len(profile & requirements) / len(requirements)


def score_opportunity(profile: Mapping, offer: Mapping) -> dict:
    """Retourne un score pondéré sur les seuls critères renseignés."""
    profile = profile if isinstance(profile, Mapping) else {}
    offer = offer if isinstance(offer, Mapping) else {}
    evidence = {
        "skills": _overlap(
            _tokens(profile.get("skills") or profile.get("competences")),
            _tokens(offer.get("requirements") or []) | _tokens(offer.get("description") or ""),
        ),
        "experience": None,
        "education": _overlap(
            _tokens(profile.get("education")),
            _tokens(offer.get("education_required")),
        ),
        "location": None,
        "languages": _overlap(
            _tokens(profile.get("languages")),
            _tokens(offer.get("languages_required")),
        ),
        "other_requirements": _overlap(
            _tokens(profile.get("certifications")),
            _tokens(offer.get("certifications_required")),
        ),
    }

    years = profile.get("experience_years")
    required = offer.get("experience_years_required")
    if (
        isinstance(years, (int, float)) and not isinstance(years, bool)
        and isinstance(required, (int, float)) and not isinstance(required, bool)
    ):
        evidence["experience"] = 1.0 if years >= required else max(0.0, years / max(required, 1))
    else:
        profile_experience = _tokens(profile.get("experience"))
        required_experience = _tokens(offer.get("experience_required"))
        if profile_experience and required_experience:
            evidence["experience"] = len(profile_experience & required_experience) / len(required_experience)

    profile_location = _tokens(profile.get("location"))
    offer_location = _tokens(offer.get("location"))
    work_mode = _tokens(offer.get("work_mode") or offer.get("workplace_type"))
    is_remote = offer.get("remote") is True or bool(work_mode & {"remote", "télétravail", "teletravail"})
    if profile_location:
        if is_remote:
            evidence["location"] = 1.0
        elif offer_location:
            evidence["location"] = 1.0 if profile_location & offer_location else 0.0

    available = [
        (key, value, WEIGHTS[key])
        for key, value in evidence.items()
        if value is not None
    ]
    missing = [key for key, value in evidence.items() if value is None]
    if not available:
        return {
            "fit_score": None,
            "fit_summary": "Données insuffisantes pour calculer une adéquation fiable.",
            "fit_criteria": {},
            "missing_data": missing,
        }

    total_weight = sum(weight for _, _, weight in available)
    score = round(sum(value * weight for _, value, weight in available) / total_weight * 100)
    criteria = {key: round(value * 100) for key, value, _ in available}
    summary = (
        f"Adéquation indicative : {score}/100. "
        f"Critères évalués : {', '.join(criteria)}."
    )
    if missing:
        summary += f" Critères non évalués faute de données : {', '.join(missing)}."
    return {
        "fit_score": score,
        "fit_summary": summary,
        "fit_criteria": criteria,
        "missing_data": missing,
    }
