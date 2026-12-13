"""Contrats communs aux agents : sortie structurée et client LLM abstrait."""

from datetime import datetime
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field, field_validator, model_validator


class LLMNotConfiguredError(RuntimeError):
    """Aucun modèle IA n'est configuré côté serveur (OPENAI_API_KEY absente)."""


class LLMClient(Protocol):
    def complete_json(self, *, system: str, user: str) -> dict[str, Any]: ...


class AgentActionProposal(BaseModel):
    """Action externe typée proposée par un agent, jamais exécutée pendant la génération."""

    provider: Literal["gmail", "google_drive", "google_calendar"]
    operation: Literal[
        "create_draft", "send_email",
        "create_file", "update_file", "delete_file",
        "create_event", "update_event", "delete_event",
    ]
    to: list[str] = Field(default_factory=list, max_length=10)
    cc: list[str] = Field(default_factory=list, max_length=10)
    bcc: list[str] = Field(default_factory=list, max_length=10)
    subject: str | None = Field(default=None, max_length=998)
    body: str | None = Field(default=None, max_length=30000)
    file_id: str | None = Field(default=None, max_length=256)
    name: str | None = Field(default=None, max_length=255)
    mime_type: str | None = Field(default="text/plain", max_length=100)
    content: str | None = Field(default=None, max_length=500000)
    event_id: str | None = Field(default=None, max_length=256)
    summary: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=8000)
    start: str | None = Field(default=None, max_length=64)
    end: str | None = Field(default=None, max_length=64)
    time_zone: str | None = Field(default=None, max_length=64)
    attendees: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("subject")
    @classmethod
    def validate_subject(cls, value: str | None) -> str | None:
        if value is not None and ("\r" in value or "\n" in value):
            raise ValueError("L'objet de l'e-mail ne peut pas contenir de saut de ligne.")
        return value.strip() if value is not None else None

    @field_validator("to", "cc", "bcc", "attendees")
    @classmethod
    def validate_addresses(cls, values: list[str]) -> list[str]:
        import re
        if any(not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", value.strip()) for value in values):
            raise ValueError("Adresse e-mail invalide dans l'action proposée.")
        return [value.strip() for value in values]

    @field_validator("mime_type")
    @classmethod
    def validate_mime_type(cls, value: str | None) -> str | None:
        allowed = {"text/plain", "text/markdown", "text/csv", "application/json"}
        if value is not None and value not in allowed:
            raise ValueError("Type de fichier non autorisé.")
        return value

    @model_validator(mode="after")
    def validate_provider_action(self) -> "AgentActionProposal":
        if self.provider == "gmail":
            if self.operation not in {"create_draft", "send_email"}:
                raise ValueError("Opération Gmail invalide.")
            if not self.to or not self.subject or not self.body or not self.body.strip():
                raise ValueError("Une action Gmail exige destinataire, objet et contenu.")
        elif self.provider == "google_drive":
            if self.operation not in {"create_file", "update_file", "delete_file"}:
                raise ValueError("Opération Google Drive invalide.")
            if self.operation == "create_file" and (not self.name or not self.name.strip() or self.content is None):
                raise ValueError("La création Drive exige un nom et un contenu.")
            if self.operation == "update_file" and (not self.file_id or self.content is None):
                raise ValueError("La modification Drive exige un identifiant et un contenu.")
            if self.operation == "delete_file" and not self.file_id:
                raise ValueError("La suppression Drive exige un identifiant.")
        elif self.provider == "google_calendar":
            if self.operation not in {"create_event", "update_event", "delete_event"}:
                raise ValueError("Opération Google Calendar invalide.")
            if self.operation == "create_event":
                if not self.summary or not self.start or not self.end or not self.time_zone:
                    raise ValueError("La création d'événement exige titre, début, fin et fuseau horaire.")
            if self.operation == "update_event":
                if not self.event_id or not any((self.summary, self.description, self.start, self.end, self.time_zone, self.attendees)):
                    raise ValueError("La modification d'événement exige un identifiant et au moins un champ.")
            if self.operation == "delete_event" and not self.event_id:
                raise ValueError("La suppression d'événement exige un identifiant.")

            if self.start and self.end:
                start = datetime.fromisoformat(self.start.replace("Z", "+00:00"))
                end = datetime.fromisoformat(self.end.replace("Z", "+00:00"))
                if start.tzinfo is None or end.tzinfo is None or start >= end:
                    raise ValueError("Les dates d'événement doivent être cohérentes et inclure un fuseau.")
            elif self.operation == "create_event":
                raise ValueError("Les dates d'événement doivent inclure un fuseau horaire.")
        return self


class AgentOutput(BaseModel):
    summary: str = ""
    findings: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    source_details: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    confidence: str | None = None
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
            source_details=self.source_details[:20],
            confidence=self.confidence[:20] if isinstance(self.confidence, str) else None,
            missing_data=self.missing_data[:20],
            risks=self.risks[:20],
            opportunities=self.opportunities[:20],
            visuals=self.visuals[:6],
            actions=self.actions[:1],
        )
