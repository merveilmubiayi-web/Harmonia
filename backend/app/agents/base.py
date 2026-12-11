"""Contrats communs aux agents : sortie structurée et client LLM abstrait."""

from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field, field_validator


class LLMNotConfiguredError(RuntimeError):
    """Aucun modèle IA n'est configuré côté serveur (OPENAI_API_KEY absente)."""


class LLMClient(Protocol):
    def complete_json(self, *, system: str, user: str) -> dict[str, Any]: ...


class AgentActionProposal(BaseModel):
    """Action externe typée proposée par un agent, jamais exécutée pendant la génération."""

    provider: Literal["gmail"]
    operation: Literal["create_draft", "send_email"]
    to: list[str] = Field(min_length=1, max_length=10)
    cc: list[str] = Field(default_factory=list, max_length=10)
    bcc: list[str] = Field(default_factory=list, max_length=10)
    subject: str = Field(min_length=1, max_length=998)
    body: str = Field(min_length=1, max_length=30000)

    @field_validator("subject")
    @classmethod
    def validate_subject(cls, value: str) -> str:
        if "\\r" in value or "\\n" in value:
            raise ValueError("L'objet de l'e-mail ne peut pas contenir de saut de ligne.")
        return value.strip()

    @field_validator("to", "cc", "bcc")
    @classmethod
    def validate_addresses(cls, values: list[str]) -> list[str]:
        import re
        if any(not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", value.strip()) for value in values):
            raise ValueError("Adresse e-mail invalide dans l'action proposée.")
        return [value.strip() for value in values]


class AgentOutput(BaseModel):
    summary: str = ""
    findings: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    missing_data: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    opportunities: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    visuals: list[dict[str, Any]] = Field(default_factory=list, max_length=6)
    actions: list[AgentActionProposal] = Field(default_factory=list, max_length=1)

    def clipped(self) -> "AgentOutput":
        return AgentOutput(
            summary=self.summary[:4000],
            findings=self.findings[:20],
            sources=self.sources[:20],
            missing_data=self.missing_data[:20],
            risks=self.risks[:20],
            opportunities=self.opportunities[:20],
            visuals=self.visuals[:6],
            actions=self.actions[:1],
        )
