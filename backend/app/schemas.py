"""Schémas des requêtes entrantes. Toute donnée du navigateur est validée ici."""

from typing import Literal

from pydantic import BaseModel, Field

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


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=8000)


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
