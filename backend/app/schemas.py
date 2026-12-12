"""Schémas des requêtes entrantes. Toute donnée du navigateur est validée ici."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.permissions import Role

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class BillingCheckoutRequest(BaseModel):
    plan_id: str = Field(min_length=2, max_length=40, pattern=r"^[a-z0-9_-]+$")
    currency: Literal["USD", "CDF"]


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)


class OrganizationUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=160)


class MemberAdd(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)
    role: Role = Role.MEMBER


class MemberUpdate(BaseModel):
    role: Role | None = None
    status: Literal["active", "suspended"] | None = None


class ConversationCreate(BaseModel):
    title: str = Field(default="Nouvelle conversation", min_length=1, max_length=160)


class MessageFeedback(BaseModel):
    rating: Literal[-1, 1]


ATTACHMENT_MIME_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".json": "application/json",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


class MessageAttachment(BaseModel):
    object_path: str = Field(min_length=1, max_length=1024)
    file_name: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(min_length=1, max_length=160)
    size_bytes: int = Field(gt=0, le=20 * 1024 * 1024)

    @model_validator(mode="after")
    def validate_file_metadata(self):
        if "/" in self.file_name or "\\" in self.file_name:
            raise ValueError("Le nom du fichier ne doit pas contenir de chemin.")
        extension = "." + self.file_name.rsplit(".", 1)[-1].lower() if "." in self.file_name else ""
        expected_mime = ATTACHMENT_MIME_TYPES.get(extension)
        if expected_mime is None or self.mime_type != expected_mime:
            raise ValueError("Le type MIME ne correspond pas à un format de pièce jointe autorisé.")
        return self


class MessageCreate(BaseModel):
    content: str = Field(default="", max_length=8000)
    attachments: list[MessageAttachment] = Field(default_factory=list, max_length=5)
    model_id: str | None = Field(default=None, min_length=3, max_length=160)
    reasoning_effort: Literal["low", "medium", "high", "xhigh"] | None = None

    @model_validator(mode="after")
    def require_content_or_attachments(self):
        if not self.content.strip() and not self.attachments:
            raise ValueError("Ajoutez un message ou au moins une pièce jointe.")
        return self


class MissionManagementUpdate(BaseModel):
    responsible_user_id: UUID


class TaskManagementUpdate(BaseModel):
    assigned_to: UUID | None = None
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    due_at: datetime | None = None
    blocked_reason: str | None = Field(default=None, max_length=1000)


class ApprovalDecision(BaseModel):
    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=1000)


IntegrationStatus = Literal["not_configured", "connected", "error", "disconnected"]


class IntegrationCreate(BaseModel):
    provider: str = Field(min_length=1, max_length=60)
    status: IntegrationStatus = "not_configured"
    # Référence vers un secret stocké ailleurs (nom de variable d'environnement, chemin
    # dans un coffre...) — jamais la valeur du secret elle-même. Voir README.
    secret_reference: str | None = Field(default=None, max_length=200)


class IntegrationUpdate(BaseModel):
    status: IntegrationStatus | None = None
    # None = inchangé ; chaîne vide = effacer la référence actuelle.
    secret_reference: str | None = Field(default=None, max_length=200)


class ApiKeyConnectorRequest(BaseModel):
    scope: Literal["organization", "personal"] = "personal"
    credentials: dict[str, str] = Field(min_length=1, max_length=4)
    account_label: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validate_credentials(self):
        for key, value in self.credentials.items():
            if not key or len(key) > 40 or not isinstance(value, str):
                raise ValueError("Identifiants de connecteur invalides.")
            normalized = value.strip()
            if not normalized or len(normalized) > 4096 or any(ord(ch) < 32 for ch in normalized):
                raise ValueError("Identifiants de connecteur invalides.")
        return self


class PersonalProfileUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    location: str | None = Field(default=None, max_length=160)
    timezone: str | None = Field(default=None, max_length=80)
    preferred_language: str | None = Field(default=None, min_length=2, max_length=12)


class ProfessionalProfileUpdate(BaseModel):
    headline: str | None = Field(default=None, max_length=180)
    summary: str | None = Field(default=None, max_length=5000)
    current_role: str | None = Field(default=None, max_length=160)
    company_name: str | None = Field(default=None, max_length=160)
    industry: str | None = Field(default=None, max_length=120)
    skills: list[str] | None = Field(default=None, max_length=80)
    experience: list[dict] | None = Field(default=None, max_length=30)
    education: list[dict] | None = Field(default=None, max_length=30)
    job_preferences: dict | None = None
    availability: dict | None = None


class OpportunityStatusUpdate(BaseModel):
    status: Literal["saved", "shortlisted", "applied", "rejected", "archived"]


class ProfileUpdate(BaseModel):
    personal: PersonalProfileUpdate | None = None
    professional: ProfessionalProfileUpdate | None = None

    @model_validator(mode="after")
    def require_profile_section(self):
        if self.personal is None and self.professional is None:
            raise ValueError("Renseignez au moins une section du profil.")
        return self


class WorkspaceFileUpdate(BaseModel):
    confirm: Literal[True]
    path: str = Field(min_length=1, max_length=1000)
    expected_sha: str = Field(min_length=1, max_length=100)
    content: str = Field(max_length=200_000)
    commit_message: str = Field(min_length=1, max_length=120)


class WorkspaceSuggestionRequest(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
    objective: str = Field(min_length=5, max_length=4000)
    current_content: str = Field(max_length=100_000)
