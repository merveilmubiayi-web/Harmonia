// Formes de données renvoyées par l'API FastAPI (backend/app/schemas.py, services/*).
// Tenues à jour à la main : elles doivent correspondre à ce que le backend retourne.

export type Role = "owner" | "admin" | "member" | "approver";
export type MemberStatus = "active" | "invited" | "suspended";

export interface Organization {
  id: string;
  name: string;
  created_at: string;
  role: Role;
}

export interface Member {
  user_id: string;
  email: string;
  role: Role;
  status: MemberStatus;
  created_at: string;
}

export interface Conversation {
  id: string;
  title: string;
  created_by: string;
  created_at: string;
  updated_at: string;
  archived_at?: string | null;
}

export type MessageRole = "user" | "assistant" | "agent" | "system";

export interface MessageAttachment {
  id: string;
  file_name: string;
  mime_type: string;
  size_bytes: number;
  object_path: string;
}

export interface ChatMessage {
  id: string;
  role: MessageRole;
  agent_key: string | null;
  content: string;
  created_at: string;
  my_rating?: 1 | -1 | null;
  attachments?: MessageAttachment[];
}

export type MissionStatus = "queued" | "running" | "waiting_approval" | "completed" | "failed" | "cancelled" | "paused";
export type TaskStatus = MissionStatus;

export interface Mission {
  id: string;
  conversation_id: string | null;
  title: string;
  objective?: string;
  status: MissionStatus;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface AgentActivity {
  kind: string;
  message: string;
  created_at: string;
}

export interface Task {
  id: string;
  agent_key: string;
  title: string;
  status: TaskStatus;
  position: number;
  created_at: string;
  input?: { instruction?: string; action?: string } | null;
  output?: (Record<string, unknown> & { activity?: AgentActivity[] }) | null;
}

export interface DashboardMetrics {
  active_missions: number;
  waiting_approval_missions: number;
  blocked_missions: number;
  blocked_tasks: number;
  completed_missions_30d: number;
  open_tasks: number;
  overdue_tasks: number;
  due_soon_tasks: number;
  pending_approvals: number;
}

export interface DashboardMission {
  id: string;
  title: string;
  status: MissionStatus;
  created_at: string;
  updated_at: string;
  task_count: number;
  completed_task_count: number;
}

export interface DashboardAttentionMission {
  id: string;
  title: string;
  status: MissionStatus;
  updated_at: string;
  pending_approval_count: number;
}

export interface DashboardUpcomingTask {
  id: string;
  mission_id: string;
  mission_title: string;
  title: string;
  agent_key: string;
  status: TaskStatus;
  priority: "low" | "normal" | "high" | "urgent";
  due_at: string;
}

export interface DashboardActivity {
  id: string;
  kind: "audit" | "task";
  event_type?: string;
  payload?: Record<string, unknown>;
  title?: string;
  agent_key?: string;
  status?: string;
  mission_id?: string;
  mission_title?: string;
  created_at: string;
}

export interface OperationsTeamMember {
  user_id: string;
  display_name: string;
  email: string;
  role: Role;
  assigned_task_count: number;
  overdue_task_count: number;
  blocked_task_count: number;
  responsible_mission_count: number;
}

export interface OperationsMission {
  id: string;
  title: string;
  status: MissionStatus;
  responsible_user_id: string;
  responsible_name: string;
  task_count: number;
}

export interface OperationsTask {
  id: string;
  mission_id: string;
  mission_title: string;
  title: string;
  agent_key: string;
  status: TaskStatus;
  priority: "low" | "normal" | "high" | "urgent";
  due_at: string | null;
  assigned_to: string | null;
  assigned_name: string | null;
  blocked_reason: string | null;
  blocked_at: string | null;
  updated_at: string;
}

export interface ManagementReportMetrics {
  missions_created: number;
  missions_completed: number;
  missions_failed: number;
  tasks_created: number;
  tasks_completed: number;
  tasks_failed: number;
  open_tasks: number;
  overdue_tasks: number;
  blocked_tasks: number;
  pending_approvals: number;
  task_resolution_rate_pct: number | null;
}

export interface ManagementReport {
  period: {
    type: "week" | "month";
    label: string;
    from: string;
    to: string;
    generated_at: string;
  };
  metrics: ManagementReportMetrics;
  by_agent: Array<{
    agent_key: string;
    created: number;
    completed: number;
    failed: number;
    active: number;
    overdue: number;
    blocked: number;
  }>;
  by_member: Array<{
    display_name: string;
    role: Role;
    active_tasks: number;
    completed_tasks: number;
    overdue_tasks: number;
    blocked_tasks: number;
  }>;
  recent_missions: Array<{
    id: string;
    title: string;
    status: MissionStatus;
    task_count: number;
    completed_task_count: number;
    updated_at: string;
  }>;
  overdue_tasks: Array<{
    title: string;
    mission_title: string;
    priority: string;
    due_at: string;
  }>;
  blocked_tasks: Array<{
    title: string;
    mission_title: string;
    blocked_reason: string | null;
  }>;
  activity: Array<{ type: string; created_at: string }>;
  recommendations: Array<{
    priority: "high" | "medium" | "low";
    title: string;
    description: string;
    evidence: string[];
  }>;
}

export interface OrganizationOperations {
  team: OperationsTeamMember[];
  missions: OperationsMission[];
  tasks: OperationsTask[];
}

export interface OrganizationDashboard {
  metrics: DashboardMetrics;
  recent_missions: DashboardMission[];
  attention_missions: DashboardAttentionMission[];
  upcoming_tasks: DashboardUpcomingTask[];
  recent_activity: DashboardActivity[];
}

export interface MissionDetail {
  mission: Mission;
  tasks: Task[];
  pending_approvals: PendingApproval[];
}

export interface PendingApproval {
  id: string;
  task_id: string;
  mission_id?: string;
  agent_key?: string;
  task_title?: string;
  action_summary: string;
  action_payload?: Array<{
    provider: string;
    operation: string;
    to?: string[];
    cc?: string[];
    bcc?: string[];
    subject?: string;
    body?: string;
    name?: string;
    mime_type?: string;
    content?: string;
    file_id?: string;
    summary?: string;
    description?: string;
    start?: string;
    end?: string;
    time_zone?: string;
    attendees?: string[];
    event_id?: string;
  }>;
  status: "pending" | "approved" | "rejected" | "expired";
  requested_by?: string;
  decided_by?: string | null;
  decision_note?: string | null;
  created_at: string;
  decided_at?: string | null;
}

export interface MissionResult {
  mission: Mission;
  message: string;
  tasks: Task[];
  pending_approvals: PendingApproval[];
  planner_mode: string | null;
}

export type IntegrationStatus = "not_configured" | "connected" | "error" | "disconnected";

export interface Integration {
  id: string;
  provider: string;
  status: IntegrationStatus;
  secret_reference: string | null;
  created_at: string;
  updated_at: string;
}

export interface AuditEvent {
  id: string;
  actor_id: string | null;
  event_type: string;
  payload: Record<string, unknown>;
  created_at: string;
}


export interface ConnectorCatalogItem {
  provider: string;
  name: string;
  category: string;
  actions: string[];
  scopes: string[];
  configured?: boolean;
  auth_type?: "oauth" | "api_key";
  setup_note?: string | null;
}

export interface ConnectorAgentAccess {
  agent_key: string;
  read_providers: string[];
  write_actions: Array<{ provider: string; operation: string; approval_required: boolean }>;
}

export interface ConnectorConnection {
  id: string;
  provider: string;
  scope: "organization" | "personal";
  owner_user_id: string | null;
  status: "pending" | "connected" | "error" | "revoked" | "expired";
  account_label: string | null;
  granted_scopes: string[];
  created_at: string;
}


export interface PersonalProfile {
  id: string;
  display_name: string | null;
  phone: string | null;
  location: string | null;
  timezone: string;
  preferred_language: string;
  created_at: string;
  updated_at: string;
}

export interface ProfessionalProfile {
  headline: string | null;
  summary: string | null;
  current_role: string | null;
  company_name: string | null;
  industry: string | null;
  skills: string[];
  experience: Array<Record<string, unknown>>;
  education: Array<Record<string, unknown>>;
  job_preferences: Record<string, unknown>;
  availability: Record<string, unknown>;
}

export interface UserProfile {
  personal: PersonalProfile;
  professional: ProfessionalProfile | null;
}


export interface CVProfileSuggestion {
  headline?: string | null;
  summary?: string | null;
  current_role?: string | null;
  company_name?: string | null;
  industry?: string | null;
  skills?: string[];
  experience?: Array<Record<string, unknown>>;
  education?: Array<Record<string, unknown>>;
}

export interface CVPreview {
  file_name: string;
  suggested_profile: CVProfileSuggestion;
  review_required: boolean;
  stored: false;
}


export type OpportunityStatus = "saved" | "shortlisted" | "applied" | "rejected" | "archived";

export interface JobOpportunity {
  id: string;
  mission_id: string | null;
  title: string;
  company: string | null;
  location: string | null;
  contract_type: string | null;
  salary: string | null;
  published_at: string | null;
  deadline: string | null;
  description: string | null;
  requirements: string[];
  source_url: string;
  source_name: string | null;
  fit_score: number | null;
  fit_summary: string | null;
  status: OpportunityStatus;
  created_at: string;
  updated_at: string;
}


export interface GitHubRepository {
  id: number;
  full_name: string;
  name: string;
  owner: string;
  private: boolean;
  default_branch: string;
  description: string;
  html_url: string;
  updated_at: string | null;
}

export interface GitHubWorkspaceEntry {
  name: string;
  path: string;
  type: "file" | "dir";
  size: number;
  sha: string;
  html_url: string | null;
}

export interface GitHubWorkspaceFile {
  name: string;
  path: string;
  sha: string;
  size: number;
  html_url: string | null;
  content: string;
  truncated: boolean;
}

export interface GitHubWorkspaceCommit {
  repository: string;
  path: string;
  branch: string;
  commit_sha: string;
  commit_url: string | null;
  content_sha: string | null;
}


export interface GitHubCommitCheck {
  id: number;
  name: string;
  status: "queued" | "in_progress" | "completed" | string;
  conclusion: string | null;
  html_url: string | null;
  started_at: string | null;
  completed_at: string | null;
  output_title: string;
  output_summary: string;
  output_text: string;
}


export interface GitHubCodeProposal {
  summary: string;
  updated_content: string;
  changes: string[];
  tests: string[];
  risks: string[];
}


export interface GitHubBatchProposalFile {
  path: string;
  content: string;
  summary: string;
  expected_sha: string;
}

export interface GitHubBatchProposal {
  summary: string;
  files: GitHubBatchProposalFile[];
  changes: string[];
  tests: string[];
  risks: string[];
}

export interface WorkspaceCodeDraft {
  id: string;
  organization_id: string;
  created_by: string;
  repository_owner: string;
  repository_name: string;
  base_branch: string;
  base_sha: string;
  objective: string;
  files: GitHubBatchProposalFile[];
  changes: string[];
  tests: string[];
  risks: string[];
  validation_status: "not_started" | "queued" | "in_progress" | "success" | "failure" | "cancelled";
  validation_run_id?: number | null;
  validation_summary?: string | null;
  committed_sha?: string | null;
  work_branch?: string | null;
  pull_request_url?: string | null;
  created_at: string;
  updated_at: string;
}

export interface WorkspaceCodeValidation {
  draft_id: string;
  status: WorkspaceCodeDraft["validation_status"];
  run: { id: number; url: string; sha: string } | null;
  jobs: Array<{ name: string; status: string; conclusion: string | null; url: string | null }>;
  logs: string;
}

export interface ClaudeCodeurRun {
  id: string;
  repository_owner: string;
  repository_name: string;
  base_branch: string;
  base_sha: string;
  work_branch: string;
  status: "queued" | "running" | "success" | "failure" | "cancelled";
  pull_request_url: string | null;
  summary: string | null;
  files_changed: Array<{ path: string; summary: string }>;
  tests_run: string[];
  blockers: string[];
  next_steps: string[];
  report: {
    summary?: string;
    files?: Array<{ path: string; content: string; summary: string }>;
    tests_run?: string[];
    blockers?: string[];
    next_steps?: string[];
  };
  created_at: string;
  updated_at: string;
}


export interface ConversationMessageResult {
  mission: Mission | null;
  message: string;
  tasks: Task[];
  pending_approvals: PendingApproval[];
  planner_mode: string | null;
}


export interface RecruitmentWatchSettings {
  enabled: boolean;
  frequency: "twice_daily";
  min_fit_score: number;
  timezone: string;
  last_run_at: string | null;
  last_error: string | null;
  updated_at: string | null;
}

export interface UserNotification {
  id: string;
  notification_type: string;
  title: string;
  body: string;
  data: { source_url?: string; fit_score?: number; opportunity_id?: string };
  read_at: string | null;
  created_at: string;
}
