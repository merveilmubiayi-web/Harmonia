"use client";

import { supabase } from "./supabase";
import type {
  AuditEvent,
  ChatMessage,
  Conversation,
  ConnectorCatalogItem,
  ConnectorConnection,
  ConnectorAgentAccess,
  Integration,
  IntegrationStatus,
  Member,
  MessageAttachment,
  Mission,
  MissionDetail,
  MissionResult,
  ConversationMessageResult,
  MissionStatus,
  Organization,
  OrganizationDashboard,
  OrganizationOperations,
  ManagementReport,
  PendingApproval,
  Role,
  UserProfile,
  CVPreview,
  JobOpportunity,
  GitHubRepository,
  GitHubWorkspaceEntry,
  GitHubWorkspaceFile,
  GitHubWorkspaceCommit,
  GitHubCommitCheck,
  GitHubCodeProposal,
  ClaudeCodeurRun,
  GitHubBatchProposal,
  WorkspaceCodeDraft,
  WorkspaceCodeValidation,
  OpportunityStatus,
  RecruitmentWatchSettings,
  UserNotification,
} from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

// Chaque appel relit la session en cours : après un rafraîchissement de jeton par
// Supabase, on ne veut jamais envoyer un Authorization périmé.
async function authedFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const { data, error } = await supabase.auth.getSession();
  if (error || !data.session) {
    throw new ApiError(401, "Session expirée. Reconnectez-vous.");
  }

  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/v1${path}`, {
      ...init,
      headers: {
        ...(init.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
        Authorization: `Bearer ${data.session.access_token}`,
        ...(init.headers || {}),
      },
    });
  } catch {
    throw new ApiError(0, "Impossible de joindre l'API. Le backend FastAPI est-il démarré ?");
  }

  if (!response.ok) {
    let detail = response.statusText || `Erreur ${response.status}`;
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") detail = body.detail;
    } catch {
      // Le corps n'était pas du JSON : on garde le statusText.
    }
    throw new ApiError(response.status, detail);
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export interface BillingPlan { id: string; name: string; description: string; billing_period: "month" | "year"; price_usd: number; price_cdf: number; limits: Record<string, unknown>; }
export interface BillingSubscription { id: string; plan_id: string; plan_name: string; status: string; currency: "USD" | "CDF"; started_at: string; expires_at: string; }

export interface AIModelOption { id: string; name: string; provider: string; input_price_per_million: number | null; output_price_per_million: number | null; supports_reasoning: boolean; }

export const api = {
  listBillingPlans: () => authedFetch<BillingPlan[]>("/billing/plans"),
  getBillingSubscription: (orgId: string) => authedFetch<BillingSubscription | null>(`/organizations/${orgId}/billing/subscription`),
  createBillingCheckout: (orgId: string, planId: string, currency: "USD" | "CDF") =>
    authedFetch<{ payment_id: string; merchant_transaction_id: string; checkout_url: string; amount: number; currency: "USD" | "CDF" }>(
      `/organizations/${orgId}/billing/checkout`, { method: "POST", body: JSON.stringify({ plan_id: planId, currency }) }
    ),
  listAIModels: () => authedFetch<AIModelOption[]>("/ai/models"),
  transcribeAudio: async (audio: Blob) => {
    const form = new FormData();
    const extension = audio.type.includes("mp4") ? "m4a" : audio.type.includes("ogg") ? "ogg" : "webm";
    form.append("audio", audio, `harmonia-voice.${extension}`);
    return authedFetch<{ text: string }>("/speech/transcriptions", { method: "POST", body: form });
  },
  me: () => authedFetch<{ id: string; email: string | null }>("/me"),

  myProfile: () => authedFetch<UserProfile>("/me/profile"),
  updateMyProfile: (payload: {
    personal?: Record<string, unknown>;
    professional?: Record<string, unknown>;
  }) => authedFetch<UserProfile>("/me/profile", {
    method: "PATCH",
    body: JSON.stringify(payload),
  }),

  previewCV: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return authedFetch<CVPreview>("/me/profile/cv/preview", {
      method: "POST",
      body: form,
    });
  },
  listOpportunities: (status?: OpportunityStatus) => authedFetch<JobOpportunity[]>(`/me/opportunities${status ? `?status=${status}` : ""}`),
  updateOpportunityStatus: (id: string, status: OpportunityStatus) => authedFetch<JobOpportunity>(`/me/opportunities/${id}`, { method: "PATCH", body: JSON.stringify({ status }) }),
  getRecruitmentWatch: () => authedFetch<RecruitmentWatchSettings>("/me/recruitment-watch"),
  updateRecruitmentWatch: (payload: { enabled: boolean; min_fit_score: number }) =>
    authedFetch<RecruitmentWatchSettings>("/me/recruitment-watch", { method: "PUT", body: JSON.stringify(payload) }),
  listNotifications: () => authedFetch<UserNotification[]>("/me/notifications?limit=30"),
  getPushPublicKey: () => authedFetch<{ public_key: string }>("/me/push/public-key"),
  savePushSubscription: (subscription: Record<string, unknown>) =>
    authedFetch<{ id: string; saved: boolean }>("/me/push/subscription", {
      method: "POST", body: JSON.stringify(subscription),
    }),
  deletePushSubscription: (endpoint: string) =>
    authedFetch<{ deleted: boolean }>("/me/push/subscription", {
      method: "DELETE", body: JSON.stringify({ endpoint }),
    }),
  markNotificationRead: (id: string) =>
    authedFetch<{ id: string; read_at: string }>(`/me/notifications/${id}/read`, { method: "POST" }),

  listOrganizations: () => authedFetch<Organization[]>("/organizations"),
  createOrganization: (name: string) =>
    authedFetch<Organization>("/organizations", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),
  updateOrganization: (orgId: string, name: string) =>
    authedFetch<Organization>(`/organizations/${orgId}`, {
      method: "PATCH",
      body: JSON.stringify({ name }),
    }),

  listMembers: (orgId: string) => authedFetch<Member[]>(`/organizations/${orgId}/members`),
  addMember: (orgId: string, email: string, role: Role) =>
    authedFetch<Member>(`/organizations/${orgId}/members`, {
      method: "POST",
      body: JSON.stringify({ email, role }),
    }),
  updateMember: (orgId: string, userId: string, patch: { role?: Role; status?: "active" | "suspended" }) =>
    authedFetch<Member>(`/organizations/${orgId}/members/${userId}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  listConversations: (orgId: string, archived = false) => authedFetch<Conversation[]>(`/organizations/${orgId}/conversations?archived=${archived}`),
  restoreConversation: (orgId: string, conversationId: string) => authedFetch<{ conversation_id: string; archived: boolean }>(`/organizations/${orgId}/conversations/${conversationId}/restore`, { method: "POST" }),
  archiveConversation: (orgId: string, conversationId: string) => authedFetch<{ conversation_id: string; archived: boolean }>(`/organizations/${orgId}/conversations/${conversationId}/archive`, { method: "POST" }),
  deleteConversation: (orgId: string, conversationId: string) => authedFetch<{ conversation_id: string; deleted: boolean }>(`/organizations/${orgId}/conversations/${conversationId}`, { method: "DELETE" }),
  deleteMessage: (orgId: string, conversationId: string, messageId: string) => authedFetch<{ message_id: string; deleted: boolean; attachment_paths: string[] }>(`/organizations/${orgId}/conversations/${conversationId}/messages/${messageId}`, { method: "DELETE" }),
  rateMessage: (orgId: string, conversationId: string, messageId: string, rating: 1 | -1) => authedFetch<{ message_id: string; rating: number }>(`/organizations/${orgId}/conversations/${conversationId}/messages/${messageId}/feedback`, { method: "PUT", body: JSON.stringify({ rating }) }),
  createConversation: (orgId: string, title?: string) =>
    authedFetch<Conversation>(`/organizations/${orgId}/conversations`, {
      method: "POST",
      body: JSON.stringify({ title: title && title.trim() ? title.trim() : "Nouvelle conversation" }),
    }),

  listMessages: (orgId: string, conversationId: string) =>
    authedFetch<ChatMessage[]>(`/organizations/${orgId}/conversations/${conversationId}/messages`),
  postMessage: async (orgId: string, conversationId: string, content: string, files: File[] = [], model?: { modelId: string; reasoningEffort: string }) => {
    const attachments: Omit<MessageAttachment, "id">[] = [];
    const uploadedPaths: string[] = [];
    if (files.length > 5) throw new ApiError(400, "Vous pouvez joindre jusqu'à 5 fichiers par message.");
    const { data: authData, error: authError } = await supabase.auth.getUser();
    if (authError || !authData.user) throw new ApiError(401, "Session expirée. Reconnectez-vous.");

    const allowed = new Set(["pdf", "docx", "xlsx", "pptx", "csv", "txt", "md", "json", "jpg", "jpeg", "png", "webp"]);
    const mimeByExtension: Record<string, string> = {
      pdf: "application/pdf", docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation", csv: "text/csv",
      txt: "text/plain", md: "text/markdown", json: "application/json",
      jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", webp: "image/webp",
    };

    try {
      for (const file of files) {
        const extension = file.name.split(".").pop()?.toLowerCase() || "";
        if (!allowed.has(extension)) {
          throw new ApiError(415, `Format non pris en charge : ${file.name}. Formats acceptés : PDF, DOCX, XLSX, PPTX, CSV, TXT, MD, JSON, JPG, PNG et WEBP.`);
        }
        if (file.size <= 0 || file.size > 20 * 1024 * 1024) {
          throw new ApiError(413, `Le fichier ${file.name} doit peser entre 1 octet et 20 Mo.`);
        }
        const safeName = file.name.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-zA-Z0-9._-]/g, "_").slice(-100);
        const objectPath = `${orgId}/${conversationId}/${authData.user.id}/${crypto.randomUUID()}-${safeName}`;
        const mimeType = mimeByExtension[extension];
        const { error: uploadError } = await supabase.storage.from("harmonia-attachments").upload(objectPath, file, {
          contentType: mimeType,
          upsert: false,
        });
        if (uploadError) throw new ApiError(400, `Envoi de « ${file.name} » impossible : ${uploadError.message}`);
        uploadedPaths.push(objectPath);
        attachments.push({
          object_path: objectPath,
          file_name: file.name,
          mime_type: mimeType,
          size_bytes: file.size,
        });
      }

      return await authedFetch<ConversationMessageResult>(`/organizations/${orgId}/conversations/${conversationId}/messages`, {
        method: "POST",
        body: JSON.stringify({ content, attachments, model_id: model?.modelId || null, reasoning_effort: model?.reasoningEffort || null }),
      });
    } catch (error) {
      // Clean up only definite client/configuration failures. A network/5xx failure may
      // happen after the backend has committed the message and its attachment rows.
      if (uploadedPaths.length && error instanceof ApiError && [400, 401, 403, 413, 415, 422, 503].includes(error.status)) {
        await supabase.storage.from("harmonia-attachments").remove(uploadedPaths);
      }
      throw error;
    }
  },

  listApprovals: (orgId: string, status: PendingApproval["status"] = "pending") =>
    authedFetch<PendingApproval[]>(`/organizations/${orgId}/approvals?status=${status}`),
  decideApproval: (orgId: string, approvalId: string, decision: "approve" | "reject", note?: string) =>
    authedFetch<MissionResult>(`/organizations/${orgId}/approvals/${approvalId}/decision`, {
      method: "POST",
      body: JSON.stringify({ decision, note: note || null }),
    }),

  auditLogs: (orgId: string, limit = 50) =>
    authedFetch<AuditEvent[]>(`/organizations/${orgId}/audit-logs?limit=${limit}`),

  getDashboard: (orgId: string) => authedFetch<OrganizationDashboard>(`/organizations/${orgId}/dashboard`),
  getOperations: (orgId: string) => authedFetch<OrganizationOperations>(`/organizations/${orgId}/operations`),
  getManagementReport: (orgId: string, period: "week" | "month") =>
    authedFetch<ManagementReport>(`/organizations/${orgId}/reports?period=${period}`),
  updateMissionResponsible: (orgId: string, missionId: string, responsible_user_id: string) =>
    authedFetch(`/organizations/${orgId}/missions/${missionId}/management`, {
      method: "PATCH", body: JSON.stringify({ responsible_user_id }),
    }),
  updateTaskManagement: (orgId: string, taskId: string, payload: {
    assigned_to?: string | null;
    priority?: "low" | "normal" | "high" | "urgent";
    due_at?: string | null;
    blocked_reason?: string | null;
  }) => authedFetch(`/organizations/${orgId}/tasks/${taskId}/management`, {
    method: "PATCH", body: JSON.stringify(payload),
  }),

  listMissions: (orgId: string) => authedFetch<Mission[]>(`/organizations/${orgId}/missions`),
  getMission: (orgId: string, missionId: string) =>
    authedFetch<MissionDetail>(`/organizations/${orgId}/missions/${missionId}`),
  cancelMission: (orgId: string, missionId: string) =>
    authedFetch<{ mission_id: string; status: MissionStatus }>(
      `/organizations/${orgId}/missions/${missionId}/cancel`,
      { method: "POST" }
    ),
  archiveMission: (orgId: string, missionId: string) =>
    authedFetch<{ mission_id: string; archived: boolean }>(
      `/organizations/${orgId}/missions/${missionId}/archive`,
      { method: "POST" }
    ),
  resumeMission: (orgId: string, missionId: string) =>
    authedFetch<MissionResult>(
      `/organizations/${orgId}/missions/${missionId}/resume`,
      { method: "POST" }
    ),

  listConnectorCatalog: () => authedFetch<ConnectorCatalogItem[]>("/connectors/catalog"),
  listConnectorConnections: (orgId: string) => authedFetch<ConnectorConnection[]>(`/organizations/${orgId}/connectors`),
  listConnectorAgentAccess: (orgId: string) =>
    authedFetch<ConnectorAgentAccess[]>(`/organizations/${orgId}/connectors/agent-access`),
  listGitHubRepositories: (orgId: string) =>
    authedFetch<GitHubRepository[]>(`/organizations/${orgId}/workspace/github/repositories`),
  listGitHubFiles: (orgId: string, owner: string, repo: string, path = "", ref?: string) => {
    const params = new URLSearchParams({ path });
    if (ref) params.set("ref", ref);
    return authedFetch<GitHubWorkspaceEntry[]>(
      `/organizations/${orgId}/workspace/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/files?${params.toString()}`
    );
  },
  readGitHubFile: (orgId: string, owner: string, repo: string, path: string, ref?: string) => {
    const params = new URLSearchParams({ path });
    if (ref) params.set("ref", ref);
    return authedFetch<GitHubWorkspaceFile>(
      `/organizations/${orgId}/workspace/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/file?${params.toString()}`
    );
  },
  commitGitHubFile: (orgId: string, owner: string, repo: string, payload: {
    confirm: true; path: string; expected_sha: string; content: string; commit_message: string;
  }) => authedFetch<GitHubWorkspaceCommit>(
    `/organizations/${orgId}/workspace/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/file`,
    { method: "PUT", body: JSON.stringify(payload) }
  ),
  listGitHubCommitChecks: (orgId: string, owner: string, repo: string, commitSha: string) =>
    authedFetch<GitHubCommitCheck[]>(
      `/organizations/${orgId}/workspace/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/commits/${encodeURIComponent(commitSha)}/checks`
    ),
  getGitHubBranchHead: (orgId: string, owner: string, repo: string, branch: string) =>
    authedFetch<{ branch: string; sha: string }>(
      `/organizations/${orgId}/workspace/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/branches/${encodeURIComponent(branch)}/head`
    ),
  proposeGitHubBatch: (orgId: string, owner: string, repo: string, payload: {
    objective: string; files: Array<{ path: string; sha: string; content: string }>;
  }) => authedFetch<GitHubBatchProposal>(
    `/organizations/${orgId}/workspace/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/propose-batch`,
    { method: "POST", body: JSON.stringify(payload) }
  ),
  createWorkspaceDraft: (orgId: string, owner: string, repo: string, payload: {
    branch: string; base_sha: string; objective: string; files: GitHubBatchProposal["files"];
    changes: string[]; tests: string[]; risks: string[];
  }) => authedFetch<WorkspaceCodeDraft>(
    `/organizations/${orgId}/workspace/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/drafts`,
    { method: "POST", body: JSON.stringify(payload) }
  ),
  listWorkspaceDrafts: (orgId: string) =>
    authedFetch<WorkspaceCodeDraft[]>(`/organizations/${orgId}/workspace/drafts`),
  getWorkspaceDraft: (orgId: string, draftId: string) =>
    authedFetch<WorkspaceCodeDraft>(`/organizations/${orgId}/workspace/drafts/${encodeURIComponent(draftId)}`),
  deleteWorkspaceDraft: (orgId: string, draftId: string) =>
    authedFetch<void>(`/organizations/${orgId}/workspace/drafts/${encodeURIComponent(draftId)}`, { method: "DELETE" }),
  validateWorkspaceDraft: (orgId: string, draftId: string) =>
    authedFetch<{ draft_id: string; status: string; message: string }>(
      `/organizations/${orgId}/workspace/drafts/${encodeURIComponent(draftId)}/validate`,
      { method: "POST" }
    ),
  getWorkspaceValidation: (orgId: string, draftId: string) =>
    authedFetch<WorkspaceCodeValidation>(
      `/organizations/${orgId}/workspace/drafts/${encodeURIComponent(draftId)}/validation`
    ),
  startClaudeCodeur: (orgId: string, owner: string, repo: string, baseBranch: string, objective: string) =>
    authedFetch<{ run_id: string; status: "queued"; repository: string; base_branch: string; work_branch: string; base_sha: string; message: string }>(
      `/organizations/${orgId}/workspace/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/claude-codeur`,
      { method: "POST", body: JSON.stringify({ base_branch: baseBranch, objective }) }
    ),
  getClaudeCodeurRun: (orgId: string, runId: string) =>
    authedFetch<ClaudeCodeurRun>(
      `/organizations/${orgId}/workspace/claude-codeur/${encodeURIComponent(runId)}`
    ),
  commitWorkspaceDraft: (orgId: string, draftId: string, payload: { confirm: true; commit_message: string }) =>
    authedFetch<{ draft_id: string; repository: string; branch: string; base_branch: string; commit_sha: string; commit_url: string | null; pull_request_url: string; file_count: number }>(
      `/organizations/${orgId}/workspace/drafts/${encodeURIComponent(draftId)}/commit`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  suggestGitHubFile: (orgId: string, owner: string, repo: string, payload: {
    path: string; objective: string; current_content: string;
  }) => authedFetch<GitHubCodeProposal>(
    `/organizations/${orgId}/workspace/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/suggest`,
    { method: "POST", body: JSON.stringify(payload) }
  ),
  startConnectorOAuth: (orgId: string, provider: string, scope: "organization" | "personal") =>
    authedFetch<{ authorization_url: string; provider: string; scope: string }>(
      `/organizations/${orgId}/connectors/${provider}/oauth/start?scope=${scope}`,
      { method: "POST" }
    ),
  connectConnectorApiKey: (orgId: string, provider: string, apiKey: string, scope: "organization" | "personal", accountLabel?: string) =>
    authedFetch<{ id: string; provider: string; scope: string; status: string; account_label: string | null }>(`/organizations/${orgId}/connectors/${provider}/api-key`, {
      method: "POST",
      body: JSON.stringify({ api_key: apiKey, scope, account_label: accountLabel || null }),
    }),
  listRegisteredAgents: (orgId: string) =>
    authedFetch<Array<{ agent_key: string; name: string; allowed_mcp_servers: string[]; config: Record<string, unknown>; requires_human_approval: boolean }>>(`/organizations/${orgId}/agents`),
  listMcpCatalog: (orgId: string) =>
    authedFetch<{ servers: Array<{ key: string; category: string; risk: string; configured: boolean; runtime_available: boolean; available_tools: string[]; readiness: string; write_actions_enabled: boolean }>; execution_policy: Record<string, unknown> }>(`/organizations/${orgId}/agents/mcp/catalog`),
  updateRegisteredAgent: (orgId: string, agentKey: string, patch: { allowed_mcp_servers?: string[]; config?: Record<string, unknown> }) =>
    authedFetch<Record<string, unknown>>(`/organizations/${orgId}/agents/${encodeURIComponent(agentKey)}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  revokeConnector: (orgId: string, connectionId: string) =>
    authedFetch<void>(`/organizations/${orgId}/connectors/${connectionId}`, { method: "DELETE" }),

  listIntegrations: (orgId: string) => authedFetch<Integration[]>(`/organizations/${orgId}/integrations`),
  createIntegration: (orgId: string, provider: string, secretReference?: string) =>
    authedFetch<Integration>(`/organizations/${orgId}/integrations`, {
      method: "POST",
      body: JSON.stringify({ provider, secret_reference: secretReference || null }),
    }),
  updateIntegration: (
    orgId: string,
    integrationId: string,
    patch: { status?: IntegrationStatus; secret_reference?: string }
  ) =>
    authedFetch<Integration>(`/organizations/${orgId}/integrations/${integrationId}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  deleteIntegration: (orgId: string, integrationId: string) =>
    authedFetch<void>(`/organizations/${orgId}/integrations/${integrationId}`, { method: "DELETE" }),
};
