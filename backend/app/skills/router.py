"""Routage des casquettes : choisit les skills utiles pour un message, sans appel IA."""

from __future__ import annotations

import re
import unicodedata

from app.skills.catalog import SKILLS, Skill

_BY_ID: dict[str, Skill] = {skill.id: skill for skill in SKILLS}
# Priorité en cas d'égalité : les domaines à garde-fous sensibles passent d'abord.
_SAFETY_RANK = {"medical": 0, "fintech": 1, "public": 2}
# Non ancré : la consigne est précédée de la règle de langue et de la demande originale.
SKILL_TAG = re.compile(r"\[CASQUETTES:\s*([a-z0-9,\-\s]+)\]\s*", re.IGNORECASE)


def get_skill(skill_id: str) -> Skill | None:
    return _BY_ID.get(skill_id)


def _normalize(value: str) -> str:
    """Normalise casse/accents pour un routage cohérent en français et langues mixtes."""
    folded = unicodedata.normalize("NFKD", value.casefold())
    return "".join(char for char in folded if not unicodedata.combining(char))


def _hit(keyword: str, text: str) -> bool:
    keyword = _normalize(keyword.strip())
    if not keyword:
        return False
    # Les mots courts doivent être entiers ; les radicaux longs peuvent préfixer un mot
    # (ex. "recherch" dans "rechercher"), mais jamais apparaître au milieu d'un mot.
    if len(keyword) <= 4:
        return re.search(rf"(?<!\w){re.escape(keyword)}s?(?!\w)", text) is not None
    return re.search(rf"(?<!\w){re.escape(keyword)}", text) is not None


def select_skills(text: str, limit: int = 2) -> list[Skill]:
    """Skills les plus pertinents (0 à `limit`), par nombre de mots-clés trouvés."""
    lowered = " ".join(_normalize(text).split())[:2000]
    scored: list[tuple[int, int, int, Skill]] = []
    for index, skill in enumerate(SKILLS):
        score = sum(1 for keyword in skill.keywords if _hit(keyword, lowered))
        if score:
            scored.append((-score, _SAFETY_RANK.get(skill.domain, 3), index, skill))
    scored.sort(key=lambda item: item[:3])
    return [item[3] for item in scored[:limit]]


def skills_from_instruction(instruction: str) -> list[Skill]:
    """Relit les casquettes d'une consigne de tâche : « [CASQUETTES: core-code, core-ux] ... »."""
    match = SKILL_TAG.search(instruction or "")
    if not match:
        return []
    ids = [part.strip().lower() for part in match.group(1).split(",") if part.strip()]
    return [skill for skill in (get_skill(skill_id) for skill_id in ids) if skill is not None][:3]


def strip_skill_tag(instruction: str) -> str:
    return SKILL_TAG.sub("", instruction or "", count=1)


def skill_prompt(skills: list[Skill]) -> str:
    """Bloc injecté dans le prompt : seulement les casquettes actives, jamais le catalogue entier."""
    blocks = []
    for skill in skills:
        lines = [f"[CASQUETTE ACTIVE : {skill.name} ({skill.id})]", *[f"- {item}" for item in skill.instructions]]
        lines.append("GARDE-FOUS (priorité absolue, jamais contournables) :")
        lines.extend(f"- {item}" for item in skill.guardrails)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)
