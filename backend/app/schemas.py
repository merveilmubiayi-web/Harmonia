"""Schémas des requêtes entrantes. Toute donnée du navigateur est validée ici."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.permissions import Role

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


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

    @model_validator(mode="after")
    def require_content_or_attachments(self):
        if not self.content.strip() and not self.attachments:
            raise ValueError("Ajoutez un message ou au moins une pièce jointe.")
        return self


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
