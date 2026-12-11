"use client";

import { type CSSProperties, useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { OperationsTask, OrganizationOperations } from "@/lib/types";

interface OperationsPanelProps {
  orgId: string;
  canManage: boolean;
}

const STATUS_LABELS: Record<string, string> = {
  queued: "En attente",
  running: "En cours",
  waiting_approval: "À valider",
  completed: "Terminée",
  failed: "En échec",
  cancelled: "Annulée",
};
const PRIORITIES = [
  { value: "low", label: "Faible" },
  { value: "normal", label: "Normale" },
  { value: "high", label: "Haute" },
  { value: "urgent", label: "Urgente" },
] as const;

function localDateTime(value: string | null) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function displayDate(value: string | null) {
  if (!value) return "Sans échéance";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date invalide"
    : new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium", timeStyle: "short" }).format(date);
}

export function OperationsPanel({ orgId, canManage }: OperationsPanelProps) {
  const [data, setData] = useState<OrganizationOperations | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    setError(null);
    try {
      setData(await api.getOperations(orgId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Chargement des opérations impossible.");
    } finally {
      setLoading(false);
    }
  }, [orgId]);

  useEffect(() => { void refresh(); }, [refresh]);

  async function saveTask(taskId: string, patch: Parameters<typeof api.updateTaskManagement>[2]) {
    setError(null);
    try {
      await api.updateTaskManagement(orgId, taskId, patch);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Modification de la tâche impossible.");
    }
  }

  async function changeResponsible(missionId: string, userId: string) {
    setError(null);
    try {
      await api.updateMissionResponsible(orgId, missionId, userId);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Changement de responsable impossible.");
    }
  }

  async function resumeMission(missionId: string) {
    setError(null);
    try {
      await api.resumeMission(orgId, missionId);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Reprise de la mission impossible.");
    }
  }

  if (loading && !data) {
    return <div style={{ padding: 24, color: "var(--text-muted)" }}>Chargement du suivi opérationnel…</div>;
  }

  return (
    <div className="scrollbar-thin" style={{ height: "100%", overflowY: "auto", padding: "clamp(16px, 3vw, 28px)", display: "flex", flexDirection: "column", gap: 22 }}>
      <header style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
        <div>
          <p style={{ color: "var(--text-muted)", fontSize: 12, margin: "0 0 5px" }}>EXÉCUTION ET RESPONSABILITÉS</p>
          <h1 style={{ fontSize: 23, margin: 0 }}>Gestion opérationnelle</h1>
          <p style={{ color: "var(--text-muted)", fontSize: 13.5, margin: "7px 0 0" }}>Suivez les charges, attribuez les responsabilités et rendez les blocages visibles.</p>
        </div>
        <button type="button" className="btn btn-ghost" onClick={() => void refresh()} style={{ fontSize: 12.5 }}>Actualiser</button>
      </header>

      {error && <div className="error-banner">{error}</div>}
      {!canManage && <p style={{ color: "var(--text-muted)", fontSize: 12.5, margin: 0 }}>Consultation seule : seuls les propriétaires et administrateurs peuvent modifier les affectations et les échéances.</p>}

      {data && (
        <>
          <section>
            <h2 style={{ fontSize: 15, margin: "0 0 12px" }}>Charge de l’équipe</h2>
            {data.team.length === 0 ? (
              <p style={{ color: "var(--text-muted)", fontSize: 13 }}>Aucun membre actif.</p>
            ) : (
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))", gap: 10 }}>
                {data.team.map((member) => (
                  <div key={member.user_id} className="card" style={{ padding: 14 }}>
                    <strong style={{ display: "block", fontSize: 13 }}>{member.display_name}</strong>
                    <span style={{ display: "block", color: "var(--text-faint)", fontSize: 11.5, marginTop: 2 }}>{member.role} · {member.email}</span>
                    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 12 }}>
                      <Metric label="Tâches actives" value={member.assigned_task_count} />
                      <Metric label="Missions pilotées" value={member.responsible_mission_count} />
                      <Metric label="En retard" value={member.overdue_task_count} danger={member.overdue_task_count > 0} />
                      <Metric label="Bloquées" value={member.blocked_task_count} danger={member.blocked_task_count > 0} />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="card" style={{ padding: 16 }}>
            <h2 style={{ fontSize: 15, margin: "0 0 12px" }}>Responsables des missions</h2>
            {data.missions.length === 0 ? (
              <p style={{ color: "var(--text-muted)", fontSize: 13, margin: 0 }}>Aucune mission opérationnelle.</p>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                {data.missions.map((mission) => (
                  <div key={mission.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap", borderBottom: "1px solid var(--border-soft)", paddingBottom: 9 }}>
                    <div style={{ minWidth: 0 }}>
                      <strong style={{ display: "block", fontSize: 12.5 }}>{mission.title}</strong>
                      <span style={{ color: "var(--text-faint)", fontSize: 11.5 }}>{mission.task_count} tâches · {STATUS_LABELS[mission.status] || mission.status}</span>
                    </div>
                    <select
                      aria-label={`Responsable de ${mission.title}`}
                      value={mission.responsible_user_id}
                      disabled={!canManage}
                      onChange={(event) => void changeResponsible(mission.id, event.target.value)}
                      style={controlStyle}
                    >
                      {data.team.map((member) => <option key={member.user_id} value={member.user_id}>{member.display_name}</option>)}
                    </select>
                    {mission.status === "paused" && canManage && (
                      <button type="button" className="btn btn-ghost" onClick={() => void resumeMission(mission.id)} style={{ fontSize: 11.5 }}>
                        Reprendre
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          <section>
            <h2 style={{ fontSize: 15, margin: "0 0 12px" }}>Affectations et blocages</h2>
            {data.tasks.length === 0 ? (
              <div className="card" style={{ padding: 16, color: "var(--text-muted)", fontSize: 13 }}>Aucune tâche active à gérer.</div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                {data.tasks.map((task) => (
                  <TaskManagementCard
                    key={task.id}
                    task={task}
                    members={data.team}
                    canManage={canManage}
                    onSave={(patch) => saveTask(task.id, patch)}
                  />
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}

function Metric({ label, value, danger = false }: { label: string; value: number; danger?: boolean }) {
  return (
    <div>
      <div style={{ color: "var(--text-faint)", fontSize: 10.5 }}>{label}</div>
      <div style={{ color: danger ? "var(--danger)" : "var(--text)", fontSize: 19, fontWeight: 650 }}>{value}</div>
    </div>
  );
}

function TaskManagementCard({
  task,
  members,
  canManage,
  onSave,
}: {
  task: OperationsTask;
  members: OrganizationOperations["team"];
  canManage: boolean;
  onSave: (patch: Parameters<typeof api.updateTaskManagement>[2]) => Promise<void>;
}) {
  const [dueAt, setDueAt] = useState(localDateTime(task.due_at));
  const [blockedReason, setBlockedReason] = useState(task.blocked_reason || "");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setDueAt(localDateTime(task.due_at));
    setBlockedReason(task.blocked_reason || "");
  }, [task.due_at, task.blocked_reason]);

  async function save(patch: Parameters<typeof api.updateTaskManagement>[2]) {
    setSaving(true);
    try { await onSave(patch); } finally { setSaving(false); }
  }

  return (
    <article className="card" style={{ padding: 14, display: "flex", flexDirection: "column", gap: 12 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
        <div style={{ minWidth: 0 }}>
          <strong style={{ fontSize: 13 }}>{task.title}</strong>
          <div style={{ color: "var(--text-faint)", fontSize: 11.5, marginTop: 3 }}>{task.mission_title} · {task.agent_key} · {STATUS_LABELS[task.status] || task.status}</div>
        </div>
        {task.blocked_at && <span style={{ color: "var(--danger)", fontSize: 11.5, flexShrink: 0 }}>Bloquée</span>}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 10 }}>
        <label style={fieldStyle}>
          <span>Responsable</span>
          <select
            value={task.assigned_to || ""}
            disabled={!canManage || saving}
            onChange={(event) => void save({ assigned_to: event.target.value || null })}
            style={controlStyle}
          >
            <option value="">Non affectée</option>
            {members.map((member) => <option key={member.user_id} value={member.user_id}>{member.display_name}</option>)}
          </select>
        </label>
        <label style={fieldStyle}>
          <span>Priorité</span>
          <select
            value={task.priority}
            disabled={!canManage || saving}
            onChange={(event) => void save({ priority: event.target.value as "low" | "normal" | "high" | "urgent" })}
            style={controlStyle}
          >
            {PRIORITIES.map((priority) => <option key={priority.value} value={priority.value}>{priority.label}</option>)}
          </select>
        </label>
        <label style={fieldStyle}>
          <span>Échéance</span>
          <input
            type="datetime-local"
            value={dueAt}
            disabled={!canManage || saving}
            onChange={(event) => setDueAt(event.target.value)}
            onBlur={() => {
              const next = dueAt ? new Date(dueAt).toISOString() : null;
              if (next !== task.due_at) void save({ due_at: next });
            }}
            style={controlStyle}
          />
          <small style={{ color: "var(--text-faint)" }}>{displayDate(task.due_at)}</small>
        </label>
      </div>

      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        <input
          value={blockedReason}
          disabled={!canManage || saving}
          onChange={(event) => setBlockedReason(event.target.value)}
          placeholder="Motif du blocage (facultatif)"
          maxLength={1000}
          style={{ ...controlStyle, flex: "1 1 220px" }}
        />
        {!task.blocked_at ? (
          <button
            type="button"
            className="btn"
            disabled={!canManage || saving || !blockedReason.trim()}
            onClick={() => void save({ blocked_reason: blockedReason.trim() })}
            style={{ fontSize: 11.5 }}
          >
            {saving ? "Enregistrement…" : "Signaler un blocage"}
          </button>
        ) : (
          <>
            <button
              type="button"
              className="btn btn-ghost"
              disabled={!canManage || saving || !blockedReason.trim()}
              onClick={() => void save({ blocked_reason: blockedReason.trim() })}
              style={{ fontSize: 11.5 }}
            >
              Mettre à jour le motif
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              disabled={!canManage || saving}
              onClick={() => void save({ blocked_reason: null })}
              style={{ fontSize: 11.5 }}
            >
              Lever le blocage
            </button>
          </>
        )}
      </div>
      {task.blocked_reason && <p style={{ color: "var(--danger)", fontSize: 12, margin: 0 }}>Motif : {task.blocked_reason}</p>}
    </article>
  );
}

const controlStyle: CSSProperties = {
  width: "100%",
  minWidth: 0,
  padding: "8px 9px",
  border: "1px solid var(--border)",
  borderRadius: 7,
  background: "var(--bg-raised)",
  color: "var(--text)",
  fontSize: 12,
};
const fieldStyle: CSSProperties = {
  display: "flex",
  flexDirection: "column",
  gap: 5,
  color: "var(--text-muted)",
  fontSize: 11.5,
};
