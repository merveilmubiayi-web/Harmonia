# Agent Factory — architecture and rollout

## Current state

Harmonia already has a mission-level LangGraph graph, PostgreSQL-backed mission checkpoints,
static specialist definitions in `app.agents.specialists.AGENT_SPECS`, connector allowlists,
and a database-backed approval workflow. Those existing paths remain the compatibility
baseline during the Agent Factory rollout.

The additive `agents_registry` migration introduces global specialist templates and
organization-scoped configurations. FastAPI owns all registry reads and writes; the browser
does not receive direct table privileges.

## Security boundaries

- A tenant can configure only its own agent rows. Global templates are read-only defaults.
- MCP server endpoints and credentials come from deployment-managed `MCP_SERVERS_JSON`,
  never from organization-controlled configuration.
- Agent rows may select only known MCP server keys. The server catalog remains authoritative.
- Unknown servers, missing server configuration, unknown workflow keys, and invalid
  configurations fail closed.
- Agents with side-effect-capable MCP servers cannot disable human approval.
- `workflow_key` is an identifier resolved against a finite backend allowlist; it is never
  imported or executed as Python code.
- The registry migration grants no direct access to `anon` or `authenticated`; FastAPI
  checks active organization membership and `agents:manage` for mutations.

## Compatibility and rollout gates

This first increment provides the persistence/API foundation, MCP configuration boundary,
and a factory primitive. It does **not** yet replace the production mission executor.

Before activating registry-backed agents in ATLAS, complete and validate these gates:

1. Add the LangChain chat-model bridge for both OpenAI and OpenRouter while preserving
   the user's selected model and reasoning settings.
2. Route supervisor planning against active tenant-effective registry entries, with
   deterministic fallback to the current static roster when no registry entry exists.
3. Execute registry-backed ReAct agents through the factory and map their structured
   output back into the existing `AgentOutput` contract.
4. Wrap every side-effecting MCP tool with the existing durable approval model. MCP
   elicitation alone is not a substitute for approval of irreversible operations.
5. Register the existing Codeur/Vérificateur pair as the `tech_team` workflow only after
   its current execution and test behavior is preserved; add the Legal/Conformity workflow
   as a separate allowlisted subgraph.
6. Add organization-scoped RAG retrieval, collection ownership checks, and retrieval
   isolation before honoring `rag_collection_id`.
7. Add event streaming from LangGraph to FastAPI and the chat UI. Supabase Realtime mission
   updates remain the fallback until SSE reconnect/resume behavior is tested.
8. Add an admin CRUD screen and manual `@agent` routing only after the server-side
   registry and permissions are covered by integration tests.

## Priority specialists

The migration seeds Finance, SDR, Marketing, Support & Operations, and Data Analyst as
global templates. Their MCP keys are placeholders in the catalog: a key being listed does
not mean the provider is connected or operational. In particular, SQL tools must be backed
by a dedicated read-only database role, and payment/email/social tools must require durable
human approval.

## Deployment

- Do not apply the migration to the live Supabase project as part of a code review.
- Do not activate `MISSION_QUEUE_ENABLED` or provision a paid Render worker as part of this
  change.
- Keep Vercel and Render deployments manual.
- Merge only after migration review, CI, model-provider integration tests, tenant-isolation
  tests, HITL tests, and an end-to-end mission test pass.
