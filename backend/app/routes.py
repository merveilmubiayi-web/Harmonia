"""Routes HTTP de l'API v1. Toutes les routes métier sont authentifiées et scopées par organisation."""

import hmac
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile, Request
from fastapi.responses import RedirectResponse

from app.access import require_capability
from app.agents.base import LLMClient
from app.agents.mcp import catalog_snapshot as mcp_catalog_snapshot
from app.agents.llm import ModelCatalogUnavailable, get_llm, get_selected_llm, list_available_models
from app.audit import list_events
from app.auth import AuthUser, get_current_user
from app.db import get_conn
from app.config import get_settings
from app.permissions import Capability
from app.schemas import (
    ApprovalDecision,
    ApiKeyConnectorRequest,
    BillingCheckoutRequest,
    ConversationCreate,
    IntegrationCreate,
    IntegrationUpdate,
    MemberAdd,
    MemberUpdate,
    MessageCreate,
    MessageFeedback,
    MissionManagementUpdate,
    TaskManagementUpdate,
    OrganizationCreate,
    OrganizationUpdate,
    ProfileUpdate,
    OpportunityStatusUpdate,
    WorkspaceFileUpdate,
    WorkspaceSuggestionRequest,
)
from app.services import approvals as approval_service
from app.services import billing as billing_service
from app.services import dashboard as dashboard_service
from app.services import conversations as conversation_service
from app.services import connectors as connector_service
from app.services import integrations as integration_service
from app.services import missions as mission_service
from app.services import operations as operations_service
from app.services import reports as reports_service
from app.services import organizations as organization_service
from app.services import profiles as profile_service
from app.services import cv as cv_service
from app.services import opportunities as opportunity_service
from app.services import recruitment_watch as recruitment_watch_service
from app.services import web_push as web_push_service
from app.services import workspace as workspace_service
from app.services import workspace_batches as workspace_batch_service
from app.services import claude_codeur as claude_codeur_service
from app.services import agent_registry as agent_registry_service

router = APIRouter()

ApprovalStatus = Literal["pending", "approved", "rejected", "expired"]


@router.get("/billing/plans")
def read_billing_plans(user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> list[dict]:
    return billing_service.list_plans(conn)


@router.post("/organizations/{organization_id}/billing/checkout", status_code=201)
def create_billing_checkout(
    organization_id: UUID,
    payload: BillingCheckoutRequest,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    return billing_service.create_checkout(
        conn, user, organization_id, payload.plan_id, payload.currency, get_settings()
    )


@router.get("/organizations/{organization_id}/billing/subscription")
def read_billing_subscription(
    organization_id: UUID,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict | None:
    return billing_service.get_subscription(conn, user, organization_id)


@router.post("/billing/cinetpay/webhook")
def receive_cinetpay_webhook(
    payload: dict,
    conn=Depends(get_conn),
) -> dict:
    return billing_service.process_webhook(conn, payload, get_settings())


@router.get("/ai/models")
def read_ai_models(user: AuthUser = Depends(get_current_user)) -> list[dict]:
    """Expose les métadonnées publiques ou une erreur fournisseur exploitable, jamais les clés."""
    try:
        return list_available_models(get_settings(), strict=True)
    except ModelCatalogUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None


@router.get("/me")
def read_me(user: AuthUser = Depends(get_current_user)) -> dict:
    return {"id": str(user.id), "email": user.email}


@router.get("/me/profile")
def read_my_profile(
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    return profile_service.read_profile(conn, user)


@router.post("/me/profile/cv/preview")
async def preview_my_cv(
    file: UploadFile = File(...),
    user: AuthUser = Depends(get_current_user),
    llm: LLMClient | None = Depends(get_llm),
) -> dict:
    # Le fichier est traité en mémoire puis abandonné : aucun CV brut n'est conservé.
    data = await file.read(cv_service.MAX_CV_BYTES + 1)
    if len(data) > cv_service.MAX_CV_BYTES:
        raise HTTPException(status_code=413, detail="Le CV doit peser au maximum 10 Mo.")
    return cv_service.preview_cv(file.filename or "cv", file.content_type or "", data, llm)


@router.patch("/me/profile")
def update_my_profile(
    payload: ProfileUpdate,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    personal = payload.personal.model_dump(exclude_unset=True) if payload.personal else None
    professional = payload.professional.model_dump(exclude_unset=True) if payload.professional else None
    return profile_service.update_profile(conn, user, personal, professional)


# ----- opportunités professionnelles personnelles -----

@router.get("/me/opportunities")
def list_my_opportunities(
    status: Literal["saved", "shortlisted", "applied", "rejected", "archived"] | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> list[dict]:
    return opportunity_service.list_opportunities(conn, user, status=status, limit=limit)


@router.get("/me/recruitment-watch")
def read_recruitment_watch(user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> dict:
    return recruitment_watch_service.get_watch_settings(conn, user.id)


@router.put("/me/recruitment-watch")
def update_recruitment_watch(payload: dict, user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> dict:
    enabled = payload.get("enabled")
    threshold = payload.get("min_fit_score", 75)
    if not isinstance(enabled, bool) or not isinstance(threshold, int) or isinstance(threshold, bool):
        raise HTTPException(status_code=422, detail="Paramètres de veille invalides.")
    return recruitment_watch_service.update_watch_settings(conn, user.id, enabled=enabled, min_fit_score=threshold)


@router.get("/me/push/public-key")
def read_web_push_public_key(user: AuthUser = Depends(get_current_user)) -> dict:
    return {"public_key": web_push_service.public_key()}


@router.post("/me/push/subscription")
def save_web_push_subscription(
    payload: dict,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
    user_agent: str | None = Header(default=None),
) -> dict:
    return web_push_service.save_subscription(conn, user.id, payload, user_agent)


@router.delete("/me/push/subscription")
def remove_web_push_subscription(
    payload: dict,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    endpoint = payload.get("endpoint")
    if not isinstance(endpoint, str) or not endpoint.startswith("https://"):
        raise HTTPException(status_code=422, detail="Adresse de notification invalide.")
    return web_push_service.delete_subscription(conn, user.id, endpoint)


@router.get("/me/notifications")
def read_my_notifications(limit: int = Query(default=30, ge=1, le=100), user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> list[dict]:
    return recruitment_watch_service.list_notifications(conn, user.id, limit)


@router.post("/me/notifications/{notification_id}/read")
def mark_my_notification_read(notification_id: UUID, user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> dict:
    return recruitment_watch_service.mark_notification_read(conn, user.id, notification_id)


@router.post("/internal/recruitment-watch/run")
def run_recruitment_watch(
    authorization: str | None = Header(default=None),
    conn=Depends(get_conn),
    llm: LLMClient | None = Depends(get_llm),
) -> dict:
    expected = get_settings().recruitment_watch_token
    static_token_valid = bool(expected) and hmac.compare_digest(authorization or "", f"Bearer {expected}")
    bearer_token = (authorization or "").removeprefix("Bearer ").strip()
    oidc_token_valid = not static_token_valid and bool(bearer_token) and recruitment_watch_service.verify_github_actions_token(bearer_token)
    if not (static_token_valid or oidc_token_valid):
        raise HTTPException(status_code=401, detail="Non autorisé.")
    return recruitment_watch_service.run_scheduled_watch(conn, llm)


@router.patch("/me/opportunities/{opportunity_id}")
def update_my_opportunity(
    opportunity_id: UUID,
    payload: OpportunityStatusUpdate,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    return opportunity_service.update_status(conn, user, opportunity_id, payload.status)


# ----- organisations et membres -----

@router.get("/organizations")
def list_my_organizations(user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> list[dict]:
    return organization_service.list_organizations(conn, user)


@router.post("/organizations", status_code=201)
def create_organization(
    payload: OrganizationCreate,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    return organization_service.create_organization(conn, user, payload.name)


@router.patch("/organizations/{organization_id}")
def update_organization(
    organization_id: UUID,
    payload: OrganizationUpdate,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    return organization_service.update_organization(conn, user, organization_id, payload.name)


@router.get("/organizations/{organization_id}/members")
def list_members(organization_id: UUID, user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> list[dict]:
    return organization_service.list_members(conn, user, organization_id)


@router.post("/organizations/{organization_id}/members", status_code=201)
def add_member(
    organization_id: UUID,
    payload: MemberAdd,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    return organization_service.add_member(conn, user, organization_id, payload)


@router.patch("/organizations/{organization_id}/members/{target_user_id}")
def update_member(
    organization_id: UUID,
    target_user_id: UUID,
    payload: MemberUpdate,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    return organization_service.update_member(conn, user, organization_id, target_user_id, payload)


# ----- conversations et messages -----

@router.get("/organizations/{organization_id}/conversations")
def list_conversations(organization_id: UUID, archived: bool = Query(default=False), user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> list[dict]:
    return conversation_service.list_conversations(conn, user, organization_id, archived=archived)


@router.post("/organizations/{organization_id}/conversations", status_code=201)
def create_conversation(
    organization_id: UUID,
    payload: ConversationCreate,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    return conversation_service.create_conversation(conn, user, organization_id, payload.title)


@router.post("/organizations/{organization_id}/conversations/{conversation_id}/archive")
def archive_conversation(organization_id: UUID, conversation_id: UUID, user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> dict:
    return conversation_service.archive_conversation(conn, user, organization_id, conversation_id, archived=True)


@router.post("/organizations/{organization_id}/conversations/{conversation_id}/restore")
def restore_conversation(organization_id: UUID, conversation_id: UUID, user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> dict:
    return conversation_service.archive_conversation(conn, user, organization_id, conversation_id, archived=False)


@router.delete("/organizations/{organization_id}/conversations/{conversation_id}")
def delete_conversation(organization_id: UUID, conversation_id: UUID, user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> dict:
    return conversation_service.delete_conversation(conn, user, organization_id, conversation_id)


@router.get("/organizations/{organization_id}/conversations/{conversation_id}/messages")
def list_messages(
    organization_id: UUID,
    conversation_id: UUID,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> list[dict]:
    return conversation_service.list_messages(conn, user, organization_id, conversation_id)


@router.delete("/organizations/{organization_id}/conversations/{conversation_id}/messages/{message_id}")
def delete_message(organization_id: UUID, conversation_id: UUID, message_id: UUID, user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> dict:
    return conversation_service.delete_message(conn, user, organization_id, conversation_id, message_id)


@router.put("/organizations/{organization_id}/conversations/{conversation_id}/messages/{message_id}/feedback")
def rate_message(organization_id: UUID, conversation_id: UUID, message_id: UUID, payload: MessageFeedback, user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> dict:
    return conversation_service.rate_message(conn, user, organization_id, conversation_id, message_id, payload.rating)


@router.post("/organizations/{organization_id}/conversations/{conversation_id}/messages", status_code=201)
def post_message(
    organization_id: UUID,
    conversation_id: UUID,
    payload: MessageCreate,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
    llm: LLMClient | None = Depends(get_llm),
) -> dict:
    try:
        # Sans sélection explicite, conserver le client injecté (tests, configuration
        # OpenAI/OpenRouter par défaut). Ne construire un client OpenRouter que si
        # l'utilisateur a réellement choisi un modèle dans le catalogue.
        selected_llm = (
            get_selected_llm(payload.model_id, payload.reasoning_effort, get_settings())
            if payload.model_id
            else llm
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return conversation_service.post_message(
        conn, user, organization_id, conversation_id, payload.content, payload.attachments,
        selected_llm, model_id=payload.model_id, reasoning_effort=payload.reasoning_effort,
    )


# ----- tableau de bord management -----

@router.get("/organizations/{organization_id}/dashboard")
def get_dashboard(organization_id: UUID, user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> dict:
    return dashboard_service.get_dashboard(conn, user, organization_id)

@router.get("/organizations/{organization_id}/operations")
def get_operations(organization_id: UUID, user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> dict:
    return operations_service.get_operations(conn, user, organization_id)

@router.get("/organizations/{organization_id}/reports")
def get_management_report(
    organization_id: UUID,
    period: Literal["week", "month"] = Query(default="week"),
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    return reports_service.get_management_report(conn, user, organization_id, period)


@router.patch("/organizations/{organization_id}/missions/{mission_id}/management")
def update_mission_management(
    organization_id: UUID,
    mission_id: UUID,
    payload: MissionManagementUpdate,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    return operations_service.update_mission_responsible(
        conn, user, organization_id, mission_id, payload.responsible_user_id
    )


@router.patch("/organizations/{organization_id}/tasks/{task_id}/management")
def update_task_management(
    organization_id: UUID,
    task_id: UUID,
    payload: TaskManagementUpdate,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    return operations_service.update_task_management(conn, user, organization_id, task_id, payload)




# ----- missions, approbations, audit -----

@router.get("/organizations/{organization_id}/missions")
def list_missions(organization_id: UUID, user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)) -> list[dict]:
    require_capability(conn, user, organization_id, Capability.MISSION_READ)
    return mission_service.list_missions(conn, organization_id)


@router.get("/organizations/{organization_id}/missions/{mission_id}")
def get_mission(
    organization_id: UUID,
    mission_id: UUID,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    require_capability(conn, user, organization_id, Capability.MISSION_READ)
    return mission_service.get_mission_detail(conn, organization_id=organization_id, mission_id=mission_id)


@router.post("/organizations/{organization_id}/missions/{mission_id}/cancel")
def cancel_mission(
    organization_id: UUID,
    mission_id: UUID,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    return mission_service.cancel_mission(conn, organization_id=organization_id, mission_id=mission_id)


@router.post("/organizations/{organization_id}/missions/{mission_id}/archive")
def archive_mission(
    organization_id: UUID,
    mission_id: UUID,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    return mission_service.archive_mission(conn, organization_id=organization_id, mission_id=mission_id)


@router.post("/organizations/{organization_id}/missions/{mission_id}/resume")
def resume_mission(
    organization_id: UUID,
    mission_id: UUID,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
    llm: LLMClient | None = Depends(get_llm),
) -> dict:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    return conversation_service.resume_paused_mission(conn, user, organization_id, mission_id, llm)


@router.get("/organizations/{organization_id}/approvals")
def list_approvals(
    organization_id: UUID,
    status: ApprovalStatus = "pending",
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> list[dict]:
    return approval_service.list_approvals(conn, user, organization_id, status)


@router.post("/organizations/{organization_id}/approvals/{approval_id}/decision")
def decide_approval(
    organization_id: UUID,
    approval_id: UUID,
    payload: ApprovalDecision,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
    llm: LLMClient | None = Depends(get_llm),
) -> dict:
    return approval_service.decide_approval(
        conn, user, organization_id, approval_id, payload.decision, payload.note, llm
    )


@router.get("/organizations/{organization_id}/integrations")
def list_integrations(
    organization_id: UUID, user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)
) -> list[dict]:
    return integration_service.list_integrations(conn, user, organization_id)


@router.post("/organizations/{organization_id}/integrations", status_code=201)
def create_integration(
    organization_id: UUID,
    payload: IntegrationCreate,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    return integration_service.create_integration(conn, user, organization_id, payload)


@router.patch("/organizations/{organization_id}/integrations/{integration_id}")
def update_integration(
    organization_id: UUID,
    integration_id: UUID,
    payload: IntegrationUpdate,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    return integration_service.update_integration(conn, user, organization_id, integration_id, payload)


@router.delete("/organizations/{organization_id}/integrations/{integration_id}", status_code=204)
def delete_integration(
    organization_id: UUID,
    integration_id: UUID,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> None:
    integration_service.delete_integration(conn, user, organization_id, integration_id)


@router.get("/organizations/{organization_id}/audit-logs")
def get_audit_logs(
    organization_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> list[dict]:
    return list_events(conn, user, organization_id, limit)


# ----- hub de connecteurs partages et personnels -----

@router.get("/connectors/catalog")
def connector_catalog(user: AuthUser = Depends(get_current_user)) -> list[dict]:
    return connector_service.list_catalog()


@router.get("/organizations/{organization_id}/connectors")
def list_connector_connections(
    organization_id: UUID, user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)
) -> list[dict]:
    return connector_service.list_connections(conn, user, organization_id)

@router.get("/organizations/{organization_id}/connectors/agent-access")
def list_connector_agent_access(
    organization_id: UUID, user: AuthUser = Depends(get_current_user), conn=Depends(get_conn)
) -> list[dict]:
    return connector_service.list_agent_access(conn, user, organization_id)


# ----- atelier de développement GitHub (lecture seule à ce stade) -----

@router.get("/organizations/{organization_id}/workspace/github/repositories")
def workspace_github_repositories(
    organization_id: UUID,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> list[dict]:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    return connector_service.list_github_repositories(conn, user, organization_id)


@router.get("/organizations/{organization_id}/workspace/github/repositories/{owner}/{repo}/files")
def workspace_github_files(
    organization_id: UUID,
    owner: str,
    repo: str,
    path: str = Query(default="", max_length=1000),
    ref: str | None = Query(default=None, max_length=120),
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> list[dict]:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    return connector_service.list_github_repository_files(conn, user, organization_id, owner, repo, path, ref)


@router.get("/organizations/{organization_id}/workspace/github/repositories/{owner}/{repo}/file")
def workspace_github_file(
    organization_id: UUID,
    owner: str,
    repo: str,
    path: str = Query(..., min_length=1, max_length=1000),
    ref: str | None = Query(default=None, max_length=120),
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    return connector_service.read_github_repository_file(conn, user, organization_id, owner, repo, path, ref)


@router.put("/organizations/{organization_id}/workspace/github/repositories/{owner}/{repo}/file")
def workspace_commit_github_file(
    organization_id: UUID,
    owner: str,
    repo: str,
    payload: WorkspaceFileUpdate,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    # Un clic de confirmation explicite est requis côté interface ET côté serveur.
    # Seuls les rôles autorisés à décider des actions sensibles peuvent écrire sur GitHub.
    require_capability(conn, user, organization_id, Capability.APPROVAL_DECIDE)
    return connector_service.write_github_repository_file(
        conn, user, organization_id, owner, repo,
        payload.path, payload.expected_sha, payload.content, payload.commit_message,
    )


@router.get("/organizations/{organization_id}/workspace/github/repositories/{owner}/{repo}/commits/{commit_sha}/checks")
def workspace_github_commit_checks(
    organization_id: UUID,
    owner: str,
    repo: str,
    commit_sha: str,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> list[dict]:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    return connector_service.list_github_commit_checks(conn, user, organization_id, owner, repo, commit_sha)


@router.post("/organizations/{organization_id}/workspace/github/repositories/{owner}/{repo}/suggest")
def workspace_suggest_github_file(
    organization_id: UUID,
    owner: str,
    repo: str,
    payload: WorkspaceSuggestionRequest,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
    llm: LLMClient | None = Depends(get_llm),
) -> dict:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    connector_service._validate_github_repo(owner, repo)
    connector_service._validate_workspace_path(payload.path)
    return workspace_service.suggest_file_update(
        llm, path=payload.path, objective=payload.objective, current_content=payload.current_content
    )



# ----- atelier Codeur multi-fichiers et runtime Claude isolé -----

@router.get("/organizations/{organization_id}/workspace/github/repositories/{owner}/{repo}/branches/{branch}/head")
def workspace_github_branch_head(
    organization_id: UUID, owner: str, repo: str, branch: str,
    user: AuthUser = Depends(get_current_user), conn=Depends(get_conn),
) -> dict:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    return workspace_batch_service.branch_head(conn, user, organization_id, owner, repo, branch)


@router.post("/organizations/{organization_id}/workspace/github/repositories/{owner}/{repo}/propose-batch")
def workspace_propose_github_batch(
    organization_id: UUID, owner: str, repo: str, payload: dict,
    user: AuthUser = Depends(get_current_user), conn=Depends(get_conn),
    llm: LLMClient | None = Depends(get_llm),
) -> dict:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    connector_service._validate_github_repo(owner, repo)
    return workspace_batch_service.propose_batch(
        llm, objective=payload.get("objective", ""), files=payload.get("files", [])
    )


@router.post("/organizations/{organization_id}/workspace/github/repositories/{owner}/{repo}/drafts", status_code=201)
def workspace_create_code_draft(
    organization_id: UUID, owner: str, repo: str, payload: dict,
    user: AuthUser = Depends(get_current_user), conn=Depends(get_conn),
) -> dict:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    connector_service._validate_github_repo(owner, repo)
    return workspace_batch_service.save_draft(
        conn, user, organization_id,
        {**payload, "owner": owner, "repo": repo},
    )


@router.get("/organizations/{organization_id}/workspace/drafts")
def workspace_list_code_drafts(
    organization_id: UUID, user: AuthUser = Depends(get_current_user), conn=Depends(get_conn),
) -> list[dict]:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    return workspace_batch_service.list_drafts(conn, user, organization_id)


@router.get("/organizations/{organization_id}/workspace/drafts/{draft_id}")
def workspace_get_code_draft(
    organization_id: UUID, draft_id: UUID,
    user: AuthUser = Depends(get_current_user), conn=Depends(get_conn),
) -> dict:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    return workspace_batch_service.get_draft(conn, user, organization_id, draft_id)


@router.delete("/organizations/{organization_id}/workspace/drafts/{draft_id}", status_code=204)
def workspace_delete_code_draft(
    organization_id: UUID, draft_id: UUID,
    user: AuthUser = Depends(get_current_user), conn=Depends(get_conn),
) -> None:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    workspace_batch_service.delete_draft(conn, user, organization_id, draft_id)


@router.post("/organizations/{organization_id}/workspace/drafts/{draft_id}/validate")
def workspace_validate_code_draft(
    organization_id: UUID, draft_id: UUID,
    user: AuthUser = Depends(get_current_user), conn=Depends(get_conn),
) -> dict:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    return workspace_batch_service.dispatch_validation(conn, user, organization_id, draft_id)


@router.get("/organizations/{organization_id}/workspace/drafts/{draft_id}/validation")
def workspace_code_draft_validation(
    organization_id: UUID, draft_id: UUID,
    user: AuthUser = Depends(get_current_user), conn=Depends(get_conn),
) -> dict:
    require_capability(conn, user, organization_id, Capability.MISSION_READ)
    return workspace_batch_service.validation_status(conn, user, organization_id, draft_id)


@router.post("/organizations/{organization_id}/workspace/drafts/{draft_id}/commit")
def workspace_commit_code_draft(
    organization_id: UUID, draft_id: UUID, payload: dict,
    user: AuthUser = Depends(get_current_user), conn=Depends(get_conn),
) -> dict:
    require_capability(conn, user, organization_id, Capability.APPROVAL_DECIDE)
    return workspace_batch_service.commit_draft(
        conn, user, organization_id, draft_id,
        payload.get("confirm") is True, str(payload.get("commit_message") or ""),
    )


@router.post("/organizations/{organization_id}/workspace/github/repositories/{owner}/{repo}/claude-codeur", status_code=202)
def workspace_start_claude_codeur(
    organization_id: UUID, owner: str, repo: str, payload: dict,
    user: AuthUser = Depends(get_current_user), conn=Depends(get_conn),
) -> dict:
    require_capability(conn, user, organization_id, Capability.MISSION_CREATE)
    try:
        mission_id = UUID(str(payload["mission_id"])) if payload.get("mission_id") else None
        task_id = UUID(str(payload["task_id"])) if payload.get("task_id") else None
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Identifiant de mission ou de tâche invalide.") from None
    return claude_codeur_service.start_run(
        conn, user, organization_id, owner, repo,
        str(payload.get("base_branch") or ""), str(payload.get("objective") or ""),
        mission_id=mission_id, task_id=task_id,
    )


@router.get("/organizations/{organization_id}/workspace/claude-codeur/{run_id}")
def workspace_get_claude_codeur_run(
    organization_id: UUID, run_id: UUID,
    user: AuthUser = Depends(get_current_user), conn=Depends(get_conn),
) -> dict:
    require_capability(conn, user, organization_id, Capability.MISSION_READ)
    return claude_codeur_service.get_run(conn, user, organization_id, run_id)


@router.post("/internal/claude-codeur/session")
def issue_claude_codeur_runtime_session(
    payload: dict,
    authorization: str | None = Header(default=None),
    conn=Depends(get_conn),
) -> dict:
    bearer = (authorization or "").removeprefix("Bearer ").strip()
    try:
        run_id = UUID(str(payload.get("run_id")))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Identifiant de mission invalide.") from None
    return claude_codeur_service.issue_runtime_session(
        conn,
        bearer,
        run_id,
        str(payload.get("nonce") or ""),
        target_owner=str(payload.get("target_owner") or ""),
        target_repo=str(payload.get("target_repo") or ""),
        base_branch=str(payload.get("base_branch") or ""),
        base_sha=str(payload.get("base_sha") or ""),
        work_branch=str(payload.get("work_branch") or ""),
        objective=str(payload.get("objective") or ""),
    )


@router.post("/internal/claude-codeur/report")
def receive_claude_codeur_report(
    payload: dict,
    authorization: str | None = Header(default=None),
    conn=Depends(get_conn),
) -> dict:
    bearer = (authorization or "").removeprefix("Bearer ").strip()
    result = claude_codeur_service.report_run(conn, bearer, payload)
    if result.get("mission_id"):
        mission_id = UUID(result["mission_id"])
        organization_id = UUID(result["organization_id"])
        actor_id = UUID(result["actor_id"])
        mission = conn.execute(
            "select status from public.missions where id=%s and organization_id=%s",
            (mission_id, organization_id),
        ).fetchone()
        if mission and mission["status"] == "running":
            try:
                resumed = conversation_service.resume_paused_mission(
                    conn,
                    AuthUser(id=actor_id, email=None),
                    organization_id,
                    mission_id,
                    None,
                )
                result["mission_resumed"] = True
                result["atlas_message"] = resumed.get("message")
            except HTTPException as exc:
                result["mission_resumed"] = False
                result["resume_error"] = exc.detail
    return result


@router.api_route("/internal/claude-codeur/anthropic/{path:path}", methods=["GET", "POST"])
async def proxy_claude_codeur_anthropic(
    path: str, request: Request, authorization: str | None = Header(default=None),
    conn=Depends(get_conn),
):
    body = await request.body()
    return await claude_codeur_service.proxy_anthropic_request(
        conn=conn, path=path, authorization=authorization, body=body,
        headers={key.lower(): value for key, value in request.headers.items()},
    )


@router.delete("/organizations/{organization_id}/connectors/{connection_id}", status_code=204)
def revoke_connector_connection(
    organization_id: UUID,
    connection_id: UUID,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> None:
    connector_service.revoke_connection(conn, user, organization_id, connection_id)



# ----- OAuth des connecteurs externes -----

@router.post("/organizations/{organization_id}/connectors/{provider}/api-key")
def connect_api_key_provider(
    organization_id: UUID,
    provider: str,
    payload: ApiKeyConnectorRequest,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    return connector_service.connect_api_key(
        conn,
        user,
        organization_id,
        provider,
        payload.api_key,
        payload.scope,
        payload.account_label,
    )


@router.post("/organizations/{organization_id}/connectors/{provider}/oauth/start")
def start_connector_oauth(
    organization_id: UUID,
    provider: str,
    scope: Literal["organization", "personal"] = "personal",
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    return connector_service.start_oauth(conn, user, organization_id, provider, scope)


@router.get("/connectors/oauth/{provider}/callback")
async def connector_oauth_callback(
    provider: str,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    conn=Depends(get_conn),
):
    from urllib.parse import urlencode
    from app.config import get_settings

    frontend_url = get_settings().frontend_url.rstrip("/")
    if error or not code or not state:
        query = urlencode({"connector_status": "error", "provider": provider})
        return RedirectResponse(f"{frontend_url}/?{query}", status_code=303)
    try:
        await connector_service.finish_oauth(conn, provider, code, state)
    except Exception:
        # Never expose authorization codes, provider responses, tokens, or internal errors.
        query = urlencode({"connector_status": "error", "provider": provider})
        return RedirectResponse(f"{frontend_url}/?{query}", status_code=303)
    query = urlencode({"connector_status": "connected", "provider": provider})
    return RedirectResponse(f"{frontend_url}/?{query}", status_code=303)


# ---------- Registre dynamique des spécialistes (Agent Factory) ----------

@router.get("/organizations/{organization_id}/agents")
def list_registered_agents(
    organization_id: UUID,
    include_inactive: bool = Query(default=False),
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> list[dict]:
    require_capability(conn, user, organization_id, Capability.MISSION_READ)
    if include_inactive:
        require_capability(conn, user, organization_id, Capability.AGENTS_MANAGE)
    return agent_registry_service.list_agents(conn, organization_id, include_inactive=include_inactive)



@router.get("/organizations/{organization_id}/agents/mcp/catalog")
def list_mcp_catalog(
    organization_id: UUID,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    """Expose the deployment-managed MCP catalog without endpoints or credentials."""
    require_capability(conn, user, organization_id, Capability.MISSION_READ)
    servers = mcp_catalog_snapshot()
    return {
        "servers": servers,
        "execution_policy": {
            "tool_allowlist_required": True,
            "read_only_tools_only": True,
            "write_actions_enabled": False,
            "server_configuration": "deployment_managed",
            "tenant_supplied_endpoints": False,
        },
    }


@router.get("/organizations/{organization_id}/agents/{agent_key}")
def get_registered_agent(
    organization_id: UUID,
    agent_key: str,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    require_capability(conn, user, organization_id, Capability.AGENTS_MANAGE)
    agent = agent_registry_service.get_agent(conn, organization_id, agent_key, active_only=False)
    if agent is None:
        raise HTTPException(404, "Agent personnalisé introuvable.")
    return agent

@router.post("/organizations/{organization_id}/agents", status_code=201)
def create_registered_agent(
    organization_id: UUID,
    payload: dict,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    require_capability(conn, user, organization_id, Capability.AGENTS_MANAGE)
    return agent_registry_service.create_agent(
        conn, organization_id=organization_id, actor_id=user.id, payload=payload
    )


@router.patch("/organizations/{organization_id}/agents/{agent_key}")
def update_registered_agent(
    organization_id: UUID,
    agent_key: str,
    payload: dict,
    user: AuthUser = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict:
    require_capability(conn, user, organization_id, Capability.AGENTS_MANAGE)
    return agent_registry_service.update_agent(
        conn, organization_id=organization_id, actor_id=user.id,
        agent_key=agent_key, payload=payload,
    )
