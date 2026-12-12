# Agent Factory — architecture and rollout

## Existing foundation

Harmonia already has a mission-level LangGraph graph, PostgreSQL-backed mission checkpoints,
static specialist definitions in `app.agents.specialists.AGENT_SPECS`, connector allowlists,
and a database-backed approval workflow. These paths remain the compatibility baseline.

The additive `agents_registry` migration introduces global specialist templates and
organization-scoped overrides. FastAPI owns registry reads and writes; the browser has no
direct table privileges.

## Completed in this increment — Supervisor and execution

1. **Tenant-effective registry resolution.** The Supervisor reads active global templates
   and organization overrides. An inactive organization override masks the global template
   instead of accidentally re-enabling it.
2. **Dynamic routing.** The Supervisor receives only each agent's name and
   `supervisor_description`, never its private system prompt. It can select active
   `react` specialists by exact `agent_key`; explicit configured routing keywords provide
   a deterministic fallback when the model planner is unavailable. Clear specialist matches
   take precedence over generic management routing. Recruitment routing remains unchanged.
3. **Authorization.** Registry candidates are filtered by organization and configured
   `allowed_roles`; the role and active state are checked again immediately before
   execution. Unknown or disabled agents fail closed.
4. **Dynamic execution.** `SpecialistAgentFactory` compiles a one-specialist LangGraph
   subgraph from the persisted system prompt and invokes Harmonia's existing `LLMClient`.
   This preserves the selected OpenAI/OpenRouter model and the existing structured
   `AgentOutput` contract. The subgraph is created at runtime; no Python class is required
   for each new specialist.
5. **Compatibility.** Existing hard-coded specialists continue through their current
   executors. If the registry migration is not yet present, ATLAS falls back to its static
   roster rather than breaking existing missions.

The dynamic factory currently accepts only ReAct configurations; workflow and legacy modes are rejected until their dedicated subgraphs are implemented. It is intentionally tool-free in this increment. It cannot send e-mails,
create invoices, charge payments, modify CRMs, or push code. MCP tools and durable action
approval are a separate next phase.

## Security boundaries

- A tenant can configure only its own agent rows. Global templates are read-only defaults.
- MCP server endpoints and credentials come from deployment-managed `MCP_SERVERS_JSON`,
  never from organization-controlled configuration.
- Agent rows may select only known MCP server keys. The server catalog remains authoritative.
- Historical specialist keys (including Recruteur) cannot be shadowed by tenant registry rows.
- Unknown servers, missing server configuration, unknown workflow keys, and invalid
  configurations fail closed.
- Agents with side-effect-capable MCP servers cannot disable human approval.
- `workflow_key` is an identifier resolved against a finite backend allowlist; it is never
  imported or executed as Python code.
- The registry migration grants no direct access to `anon` or `authenticated`; FastAPI
  checks active organization membership and `agents:manage` for mutations.

## Next implementation phases

1. **MCP execution and HITL.** Connect allowlisted MCP tools to the dynamic factory, enforce
   server-side least privilege, and wrap every irreversible tool in Harmonia's durable
   approval workflow. MCP elicitation alone is not sufficient.
2. **Complex specialist subgraphs.** Register the existing Codeur/Vérificateur pair as
   `tech_team` only after preserving its current behavior; add Legal/Conformity as a
   separate allowlisted subgraph.
3. **RAG.** Add organization-scoped retrieval, collection ownership checks, and isolation
   before honoring `rag_collection_id`.
4. **Streaming and UI.** Add granular LangGraph event streaming to FastAPI and Next.js,
   then the admin CRUD screen and manual `@agent` routing. Supabase Realtime remains the
   fallback until SSE reconnect/resume is verified.

## Priority specialists

The migration seeds Finance, SDR, Marketing, Support & Operations, and Data Analyst as
global templates. Their MCP keys are placeholders: a key being listed does not mean the
provider is connected or operational. SQL tools must use a dedicated read-only database
role; payment, email, CRM and social tools must require durable human approval.

## Deployment

- Do not apply the migration to the live Supabase project as part of this code review.
- Do not activate `MISSION_QUEUE_ENABLED` or provision a paid Render worker as part of
  this change.
- Keep Vercel and Render deployments manual.
- Do not merge until the full CI suite and the end-to-end registry-agent test pass.
