"""Catalogue des 52 skills, routage et mode « ATLAS généraliste »."""
import collections
import json

import pytest

from app.agents import specialists
from app.orchestrator import planner
from app.skills import (
    SKILLS, get_skill, select_skills, skill_prompt, skills_from_instruction, strip_skill_tag,
)


def test_catalog_has_52_unique_complete_skills_in_7_domains():
    assert len(SKILLS) == 52
    assert len({skill.id for skill in SKILLS}) == 52
    assert collections.Counter(skill.domain for skill in SKILLS).keys() == {
        "core", "education", "medical", "fintech", "commerce", "agri", "public"
    }
    for skill in SKILLS:
        assert skill.instructions and skill.guardrails and skill.keywords and skill.trigger, skill.id


@pytest.mark.parametrize("skill_id", [s.id for s in SKILLS if s.id.startswith("med-")])
def test_medical_skills_never_prescribe(skill_id):
    guardrails = " ".join(get_skill(skill_id).guardrails).lower()
    assert "prescri" in guardrails or "certifier" in guardrails or "secours" in guardrails or "dossier" in guardrails or "vendre" in guardrails


def test_money_skills_require_explicit_validation():
    for skill_id in ("fin-tontine", "fin-momo"):
        assert "otp" in " ".join(get_skill(skill_id).guardrails).lower()


@pytest.mark.parametrize("message,expected", [
    ("J'ai de la fièvre et mal à la tête depuis deux jours", "med-triage"),
    ("Aide-moi pour ma tontine, il manque deux cotisations", "fin-tontine"),
    ("Rédige un contrat de bail commercial", "leg-ohada"),
    ("Corrige ce bug dans mon code React", "core-code"),
    ("Reçu un sms bizarre, c'est une arnaque ?", "fin-fraud"),
    ("Mes poules ont une maladie, quel vaccin ?", "agri-vet"),
])
def test_router_picks_the_right_casquette(message, expected):
    assert select_skills(message)[0].id == expected


@pytest.mark.parametrize("message", ["Salut, ça va ?", "Raconte-moi une blague", "Merci beaucoup"])
def test_small_talk_activates_no_casquette(message):
    assert select_skills(message) == []


def test_skill_prompt_only_contains_active_skills():
    prompt = skill_prompt([get_skill("med-triage")])
    assert "med-triage" in prompt and "GARDE-FOUS" in prompt
    assert "core-code" not in prompt


def test_skill_tag_roundtrip_even_after_a_language_preamble():
    instruction = "[RÈGLE DE LANGUE]\nx\n\n[CASQUETTES: core-data, core-sales] Analyse les ventes"
    assert [s.id for s in skills_from_instruction(instruction)] == ["core-data", "core-sales"]
    assert "CASQUETTES" not in strip_skill_tag(instruction)
    assert skills_from_instruction("[CASQUETTES: inconnu] x") == []


def test_consolidation_merges_generalist_tasks_into_one_atlas_task():
    plan = [
        planner.PlannedTask(agent_key="research", title="r", instruction="cherche", action="read"),
        planner.PlannedTask(agent_key="analyst", title="a", instruction="analyse", action="read"),
        planner.PlannedTask(agent_key="writer", title="w", instruction="rédige", action="read"),
    ]
    merged = planner.consolidate_generalist(plan, "Analyse les ventes puis rédige un rapport")
    assert [t.agent_key for t in merged] == ["research", "atlas"]
    assert merged[1].instruction.startswith("[CASQUETTES: core-data, core-marketing")


def test_consolidation_keeps_the_sensitive_action_for_approval():
    plan = [
        planner.PlannedTask(agent_key="analyst", title="a", instruction="analyse", action="read"),
        planner.PlannedTask(agent_key="writer", title="w", instruction="envoie le mail", action="send_email"),
    ]
    merged = planner.consolidate_generalist(plan, "Analyse puis envoie un mail")
    assert len(merged) == 1 and merged[0].action == "send_email"


def test_specialists_and_tool_agents_are_never_absorbed():
    plan = [
        planner.PlannedTask(agent_key="legal_advisor", title="j", instruction="x", action="read"),
        planner.PlannedTask(agent_key="coder", title="c", instruction="x", action="read"),
        planner.PlannedTask(agent_key="claude_codeur", title="cc", instruction="x", action="read"),
    ]
    assert [t.agent_key for t in planner.consolidate_generalist(plan, "x")] == ["legal_advisor", "coder", "claude_codeur"]


def test_single_agent_mode_flag(monkeypatch):
    monkeypatch.setenv("ATLAS_SINGLE_AGENT_MODE", "true")
    assert planner.single_agent_mode_enabled() is True
    monkeypatch.setenv("ATLAS_SINGLE_AGENT_MODE", "false")
    assert planner.single_agent_mode_enabled() is False


def test_atlas_agent_injects_only_the_active_casquette():
    seen = {}

    class FakeLLM:
        def complete_json(self, *, system, user):
            seen["system"], seen["user"] = system, user
            return {"summary": "ok", "findings": [], "sources": [], "missing_data": [], "risks": [], "opportunities": [], "visuals": [], "actions": []}

    specialists.run_agent("atlas", "[CASQUETTES: med-triage] Mon enfant a de la fièvre", [], FakeLLM(), "Mon enfant a de la fièvre")
    assert "[AGENT:atlas]" in seen["system"]
    assert "med-triage" in seen["system"] and "core-code" not in seen["system"]
    assert "CASQUETTES" not in json.loads(seen["user"])["instruction"]


def test_router_is_accent_insensitive_and_avoids_mid_word_matches():
    assert select_skills("J’ai une FIEVRE depuis hier")[0].id == "med-triage"
    assert select_skills("La connexion est rapide")[0].id != "core-code"
    assert select_skills("Merci, c'est très rapide")[0].id not in {"core-code", "med-triage"}
