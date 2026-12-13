"""Construction de requêtes de recrutement utiles sans divulguer les coordonnées du profil."""

from __future__ import annotations

import re
from collections.abc import Mapping


def _text_values(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        values: list[str] = []
        for key, item in value.items():
            if isinstance(key, str):
                values.append(key.replace("_", " "))
            values.extend(_text_values(item))
        return values
    if isinstance(value, (list, tuple, set)):
        return [part for item in value for part in _text_values(item)]
    return []


def _safe_search_text(value: object, limit: int = 240) -> str:
    text = " ".join(_text_values(value))
    text = re.sub(r"(?i)\b(?:je m'appelle|mon nom est|my name is)\s+[^,.;\n]+", " ", text)
    text = re.sub(r"(?i)\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b", " ", text)
    text = re.sub(r"https?://\S+|www\.\S+", " ", text)
    text = re.sub(r"(?<!\w)(?:\+?\d[\d .()/-]{7,}\d)(?!\w)", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,;|")
    return text[:limit]


def build_recruitment_search_query(objective: str, profile: Mapping | None, task_title: str) -> str:
    """N'envoie au moteur que l'intention et les critères professionnels utiles, jamais les contacts."""
    profile = profile if isinstance(profile, Mapping) else {}
    safe_profile = [
        _safe_search_text(profile.get("headline")),
        _safe_search_text(profile.get("current_role")),
        _safe_search_text(profile.get("industry")),
        _safe_search_text(profile.get("skills")),
        _safe_search_text(profile.get("location"), 100),
        _safe_search_text(profile.get("job_preferences")),
    ]
    safe_objective = _safe_search_text(objective, 360)
    display_name = _safe_search_text(profile.get("display_name"), 120)
    if display_name:
        safe_objective = re.sub(re.escape(display_name), " ", safe_objective, flags=re.IGNORECASE)
        safe_objective = re.sub(r"\\s+", " ", safe_objective).strip()
    parts = ["offres emploi stage freelance", _safe_search_text(task_title, 120), safe_objective, *safe_profile]
    query = " ".join(part for part in parts if part)
    return re.sub(r"\s+", " ", query).strip()[:900]
