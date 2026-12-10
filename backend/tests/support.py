"""Constantes et outils partagés par les tests."""

import threading
import time
from typing import Any
from uuid import UUID

import jwt

TEST_SUPABASE_URL = "https://test-project.supabase.co"
TEST_ISSUER = f"{TEST_SUPABASE_URL}/auth/v1"
TEST_JWT_SECRET = "test-jwt-secret-" + "x" * 32


def make_token(
    user_id: UUID,
    email: str = "user@example.test",
    *,
    secret: Any = TEST_JWT_SECRET,
    algorithm: str = "HS256",
    audience: str = "authenticated",
    issuer: str = TEST_ISSUER,
    role: str = "authenticated",
    expires_in: int = 3600,
) -> str:
    issued = int(time.time())
    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "aud": audience,
        "iss": issuer,
        "iat": issued,
        "exp": issued + expires_in,
    }
    return jwt.encode(payload, secret, algorithm=algorithm)


def auth_header(user_id: UUID, email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token(user_id, email)}"}


class FakeLLM:
    """Faux client LLM : répond selon la balise [PLANIFICATION], [AGENT:xxx] ou [SYNTHESE].

    `pause_on` permet de bloquer délibérément un appel précis (ex. "auditor") pour les
    tests de concurrence : l'appel pose `entered`, puis attend `release`. Les deux
    événements ne servent qu'aux tests qui les utilisent explicitement ; par défaut
    (`pause_on=None`), le comportement est inchangé et parfaitement synchrone.
    """

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.pause_on: str | None = None
        self.entered = threading.Event()
        self.release = threading.Event()
        self.fail_on: set[str] = set()
        self.invalid_on: set[str] = set()

    def complete_json(self, *, system: str, user: str) -> dict:
        if "[CONVERSATION ATLAS]" in system:
            self.calls.append("conversation")
            return {"message": "Bonjour !"}
        if "[PLANIFICATION]" in system:
            self.calls.append("plan")
            return self._plan(user)
        if "[SYNTHESE]" in system:
            self.calls.append("synthese")
            return {"message": "Synthèse de test."}
        for key in ("research", "business", "analyst", "support", "auditor"):
            if f"[AGENT:{key}]" in system:
                self.calls.append(key)
                if key in self.fail_on:
                    raise RuntimeError(f"Panne réseau simulée pour l'agent {key}")
                if key in self.invalid_on:
                    return {
                        "summary": f"Réponse invalide {key}",
                        "findings": "ce champ doit être une liste",
                        "sources": [],
                        "missing_data": [],
                        "risks": [],
                    }
                if key == self.pause_on:
                    self.entered.set()
                    if not self.release.wait(timeout=5):
                        raise AssertionError("release() jamais appelé : le test a mal synchronisé les threads.")
                return {
                    "summary": f"Résultat {key}",
                    "findings": ["constat de test"],
                    "sources": [],
                    "missing_data": ["Aucun connecteur web configuré"],
                    "risks": [],
                }
        raise AssertionError("Prompt inattendu")

    @staticmethod
    def _plan(user: str) -> dict:
        text = user.lower()
        tasks = []
        if "recherch" in text or "concurren" in text:
            tasks.append({"agent_key": "research", "title": "Recherche", "instruction": user, "action": "read"})
        if "analys" in text:
            tasks.append({"agent_key": "analyst", "title": "Analyse", "instruction": user, "action": "read"})
        if "envoie" in text:
            tasks.append({"agent_key": "business", "title": "Envoi", "instruction": user, "action": "send_outreach"})
        if not tasks:
            tasks.append({"agent_key": "research", "title": "Recherche", "instruction": user, "action": "read"})
        return {"tasks": tasks}
