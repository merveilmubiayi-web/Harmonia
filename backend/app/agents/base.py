"""Contrats communs aux agents : sortie structurée et client LLM abstrait."""

from typing import Any, Protocol

from pydantic import BaseModel, Field


class LLMNotConfiguredError(RuntimeError):
    """Aucun modèle IA n'est configuré côté serveur (OPENAI_API_KEY absente)."""


class LLMClient(Protocol):
    def complete_json(self, *, system: str, user: str) -> dict[str, Any]: ...


class AgentOutput(BaseModel):
    summary: str = ""
    findings: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    missing_data: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    opportunities: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    visuals: list[dict[str, Any]] = Field(default_factory=list, max_length=6)

    def clipped(self) -> "AgentOutput":
        return AgentOutput(
            summary=self.summary[:4000],
            findings=self.findings[:20],
            sources=self.sources[:20],
            missing_data=self.missing_data[:20],
            risks=self.risks[:20],
            opportunities=self.opportunities[:20],
            visuals=self.visuals[:6],
        )
