"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { DashboardActivity, OrganizationDashboard } from "@/lib/types";

interface DashboardPanelProps {
  orgId: string;
  displayName: string;
  onOpenChat: () => void;
  onOpenMissions: () => void;
  onOpenApprovals: () => void;
}

const STATUS_LABELS: Record<string, string> = {
  queued: "En attente",
  running: "En cours",
  waiting_approval: "À valider",
  completed: "Terminée",
  failed: "En échec",
  cancelled: "Annulée",
  paused: "En pause",
};

const PRIORITY_LABELS: Record<string, string> = {
  low: "Faible",
  normal: "Normale",
  high: "Haute",
  urgent: "Urgente",
};

function formatDate(value: string, withTime = false) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Date indisponible";
  return new Intl.DateTimeFormat("fr-FR", withTime
    ? { dateStyle: "medium", timeStyle: "short" }
    : { dateStyle: "medium" }).format(date);
}

function activityLabel(item: DashboardActivity) {
  if (item.kind === "task") {
    return `${item.title || "Tâche"} · ${STATUS_LABELS[item.status || ""] || item.status || "mise à jour"}`;
  }
  const event = item.event_type || "Événement";
  const labels: Record<string, string> = {
    "mission.created": "Mission créée",
    "mission.status_changed": "Statut d’une mission modifié",
    "task.status_changed": "Statut d’une tâche modifié",
    "approval.requested": "Validation demandée",
    "approval.decided": "Décision de validation enregistrée",
    "connector.connected": "Connecteur connecté",
    "connector.revoked": "Connecteur révoqué",
  };
  return labels[event] || event.replaceAll(".", " ");
}

function statusColor(status: string) {
  if (status === "completed") return "var(--success)";
  if (status === "failed") return "var(--danger)";
  if (status === "waiting_approval" || status === "paused") return "var(--accent-strong)";
  return "var(--text-muted)";
}

export function DashboardPanel({
  orgId,
  displayName,
  onOpenChat,
  onOpenMissions,
  onOpenApprovals,
}: DashboardPanelProps) {
  const [data, setData] = useState<OrganizationDashboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const refresh = useCallback(async () => {
    setRefreshing(true);
    setError(null);
    try {
      setData(await api.getDashboard(orgId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Le tableau de bord est indisponible.");
    } finally {
      setRefreshing(false);
    }
  }, [orgId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const metrics = data?.metrics;
  const cards = metrics ? [
    { label: "Missions actives", value: metrics.active_missions, note: "En file ou en cours" },
    { label: "À valider", value: metrics.pending_approvals, note: "Décisions attendues", action: onOpenApprovals },
    { label: "Travail bloqué", value: metrics.blocked_missions, note: "En pause ou en échec" },
    { label: "Tâches bloquées", value: metrics.blocked_tasks, note: "Blocages signalés par l’équipe" },
    { label: "Terminées · 30 jours", value: metrics.completed_missions_30d, note: "Missions clôturées" },
    { label: "Tâches ouvertes", value: metrics.open_tasks, note: "À exécuter ou en cours" },
    { label: "En retard", value: metrics.overdue_tasks, note: "Échéance dépassée" },
    { label: "Échéances proches", value: metrics.due_soon_tasks, note: "Dans les 7 prochains jours" },
  ] : [];

  return (
    <div className="scrollbar-thin" style={{ height: "100%", overflowY: "auto", padding: "clamp(16px, 3vw, 28px)", display: "flex", flexDirection: "column", gap: 22 }}>
      <header style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 16, flexWrap: "wrap" }}>
        <div>
          <p style={{ color: "var(--text-muted)", fontSize: 12, margin: "0 0 5px" }}>PILOTAGE DE L’ENTREPRISE</p>
          <h1 style={{ fontSize: 23, lineHeight: 1.25, margin: 0 }}>Bonjour {displayName}</h1>
          <p style={{ color: "var(--text-muted)", fontSize: 13.5, margin: "7px 0 0" }}>Voici ce qui avance, ce qui bloque et ce qui demande votre attention.</p>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button className="btn btn-ghost" type="button" onClick={() => void refresh()} disabled={refreshing} style={{ fontSize: 12.5 }}>
            {refreshing ? "Actualisation…" : "Actualiser"}
          </button>
          <button className="btn" type="button" onClick={onOpenChat} style={{ fontSize: 12.5 }}>+ Créer une mission</button>
        </div>
      </header>

      {error && <div className="error-banner">{error}</div>}
      {!data && !error && <p style={{ color: "var(--text-muted)", fontSize: 13 }}>Chargement du pilotage…</p>}

      {metrics && (
        <>
          <section aria-label="Indicateurs de pilotage">
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(145px, 1fr))", gap: 10 }}>
              {cards.map((card) => (
                <button key={card.label} type="button" className="card" onClick={card.action} disabled={!card.action} style={{ textAlign: "left", minHeight: 100, cursor: card.action ? "pointer" : "default", border: "1px solid var(--border-soft)" }}>
                  <div style={{ color: "var(--text-muted)", fontSize: 12 }}>{card.label}</div>
                  <div style={{ fontSize: 27, fontWeight: 650, letterSpacing: "-0.04em", marginTop: 8, color: card.label === "En retard" && card.value > 0 ? "var(--danger)" : "var(--text)" }}>{card.value}</div>
                  <div style={{ color: "var(--text-faint)", fontSize: 11.5, marginTop: 2 }}>{card.note}</div>
                </button>
              ))}
            </div>
          </section>

          <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 310px), 1fr))", gap: 16 }}>
            <div className="card" style={{ padding: 16 }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, marginBottom: 12 }}>
                <h2 style={{ fontSize: 15, margin: 0 }}>À traiter en priorité</h2>
                <button className="btn-ghost" type="button" onClick={onOpenMissions} style={{ fontSize: 11.5 }}>Voir les missions</button>
              </div>
              {data.attention_missions.length === 0 ? (
                <p style={{ color: "var(--text-muted)", fontSize: 12.5, margin: 0 }}>Aucun blocage ni validation en attente.</p>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  {data.attention_missions.map((mission) => (
                    <button key={mission.id} type="button" className="btn-ghost" onClick={onOpenMissions} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", textAlign: "left", gap: 12, padding: "8px 0", borderBottom: "1px solid var(--border-soft)" }}>
                      <span style={{ minWidth: 0 }}>
                        <strong style={{ display: "block", fontSize: 12.5, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{mission.title}</strong>
                        <span style={{ color: "var(--text-faint)", fontSize: 11.5 }}>{formatDate(mission.updated_at, true)}</span>
                      </span>
                      <span style={{ color: statusColor(mission.status), fontSize: 11.5, flexShrink: 0 }}>{STATUS_LABELS[mission.status] || mission.status}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="card" style={{ padding: 16 }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, marginBottom: 12 }}>
                <h2 style={{ fontSize: 15, margin: 0 }}>Échéances</h2>
                <span style={{ color: "var(--text-faint)", fontSize: 11.5 }}>En retard et 7 jours à venir</span>
              </div>
              {data.upcoming_tasks.length === 0 ? (
                <p style={{ color: "var(--text-muted)", fontSize: 12.5, margin: 0 }}>Aucune échéance enregistrée sur cette période.</p>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  {data.upcoming_tasks.map((task) => (
                    <div key={task.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, borderBottom: "1px solid var(--border-soft)", paddingBottom: 8 }}>
                      <div style={{ minWidth: 0 }}>
                        <strong style={{ display: "block", fontSize: 12.5 }}>{task.title}</strong>
                        <span style={{ color: "var(--text-faint)", fontSize: 11.5 }}>{task.mission_title}</span>
                      </div>
                      <div style={{ textAlign: "right", flexShrink: 0 }}>
                        <div style={{ fontSize: 11.5, color: task.priority === "urgent" || task.priority === "high" ? "var(--danger)" : "var(--text-muted)" }}>{PRIORITY_LABELS[task.priority] || task.priority}</div>
                        <div style={{ color: "var(--text-faint)", fontSize: 11 }}>{formatDate(task.due_at)}</div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>

          <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 310px), 1fr))", gap: 16 }}>
            <div className="card" style={{ padding: 16 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, marginBottom: 12 }}>
                <h2 style={{ fontSize: 15, margin: 0 }}>Missions récentes</h2>
                <button className="btn-ghost" type="button" onClick={onOpenMissions} style={{ fontSize: 11.5 }}>Tout voir</button>
              </div>
              {data.recent_missions.length === 0 ? (
                <p style={{ color: "var(--text-muted)", fontSize: 12.5, margin: 0 }}>Aucune mission pour le moment. Lancez votre première mission avec ATLAS.</p>
              ) : data.recent_missions.map((mission) => (
                <button key={mission.id} type="button" className="btn-ghost" onClick={onOpenMissions} style={{ display: "flex", width: "100%", justifyContent: "space-between", alignItems: "center", gap: 12, textAlign: "left", padding: "8px 0", borderBottom: "1px solid var(--border-soft)" }}>
                  <span style={{ minWidth: 0 }}>
                    <strong style={{ display: "block", fontSize: 12.5, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{mission.title}</strong>
                    <span style={{ color: "var(--text-faint)", fontSize: 11.5 }}>{mission.completed_task_count}/{mission.task_count} tâches terminées</span>
                  </span>
                  <span style={{ color: statusColor(mission.status), fontSize: 11.5, flexShrink: 0 }}>{STATUS_LABELS[mission.status] || mission.status}</span>
                </button>
              ))}
            </div>

            <div className="card" style={{ padding: 16 }}>
              <h2 style={{ fontSize: 15, margin: "0 0 12px" }}>Activité récente</h2>
              {data.recent_activity.length === 0 ? (
                <p style={{ color: "var(--text-muted)", fontSize: 12.5, margin: 0 }}>L’activité apparaîtra ici dès les premières tâches.</p>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  {data.recent_activity.map((item) => (
                    <div key={item.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10, borderBottom: "1px solid var(--border-soft)", paddingBottom: 8 }}>
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontSize: 12.5 }}>{activityLabel(item)}</div>
                        {item.mission_title && <div style={{ color: "var(--text-faint)", fontSize: 11.5 }}>{item.mission_title}</div>}
                      </div>
                      <time dateTime={item.created_at} style={{ color: "var(--text-faint)", fontSize: 10.5, whiteSpace: "nowrap" }}>{formatDate(item.created_at)}</time>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
