"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { ManagementReport } from "@/lib/types";

interface ReportsPanelProps {
  orgId: string;
}

function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date indisponible"
    : new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium" }).format(date);
}

function csvCell(value: unknown) {
  let text = String(value ?? "");
  if (/^[=+\-@]/.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
}

function exportReport(report: ManagementReport) {
  const rows: unknown[][] = [
    ["Harmonia — Rapport de management", report.period.label],
    ["Généré le", report.period.generated_at],
    [],
    ["Indicateur", "Valeur"],
    ["Missions créées", report.metrics.missions_created],
    ["Missions terminées", report.metrics.missions_completed],
    ["Missions en échec", report.metrics.missions_failed],
    ["Tâches créées", report.metrics.tasks_created],
    ["Tâches terminées", report.metrics.tasks_completed],
    ["Tâches en échec", report.metrics.tasks_failed],
    ["Tâches ouvertes", report.metrics.open_tasks],
    ["Tâches en retard", report.metrics.overdue_tasks],
    ["Tâches bloquées", report.metrics.blocked_tasks],
    ["Validations en attente", report.metrics.pending_approvals],
    ["Taux de résolution (%)", report.metrics.task_resolution_rate_pct ?? "Non calculable"],
    [],
    ["Équipe", "Rôle", "Tâches actives", "Terminées", "En retard", "Bloquées"],
    ...report.by_member.map(member => [
      member.display_name, member.role, member.active_tasks, member.completed_tasks,
      member.overdue_tasks, member.blocked_tasks,
    ]),
    [],
    ["Agent", "Créées", "Terminées", "En échec", "Actives", "En retard", "Bloquées"],
    ...report.by_agent.map(agent => [
      agent.agent_key, agent.created, agent.completed, agent.failed,
      agent.active, agent.overdue, agent.blocked,
    ]),
    [],
    ["Recommandation", "Priorité", "Détail"],
    ...report.recommendations.map(item => [item.title, item.priority, item.description]),
  ];
  const csv = rows.map(row => row.map(csvCell).join(";")).join("\r\n");
  const blob = new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `harmonia-rapport-${report.period.type}-${new Date(report.period.generated_at).toISOString().slice(0, 10)}.csv`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

const metricCards = (report: ManagementReport) => [
  { label: "Missions créées", value: report.metrics.missions_created, note: "Sur la période" },
  { label: "Missions terminées", value: report.metrics.missions_completed, note: "Clôturées sur la période" },
  { label: "Missions en échec", value: report.metrics.missions_failed, note: "Sur la période" },
  { label: "Tâches créées", value: report.metrics.tasks_created, note: "Sur la période" },
  { label: "Tâches terminées", value: report.metrics.tasks_completed, note: "Sur la période" },
  { label: "Tâches en échec", value: report.metrics.tasks_failed, note: "Sur la période" },
  { label: "Tâches ouvertes", value: report.metrics.open_tasks, note: "Actuellement" },
  { label: "En retard", value: report.metrics.overdue_tasks, note: "Échéance dépassée" },
  { label: "Bloquées", value: report.metrics.blocked_tasks, note: "Blocage signalé" },
  { label: "Validations", value: report.metrics.pending_approvals, note: "En attente" },
  {
    label: "Taux de résolution",
    value: report.metrics.task_resolution_rate_pct === null ? "—" : `${report.metrics.task_resolution_rate_pct}%`,
    note: "Terminées / (terminées + échecs)",
  },
];

export function ReportsPanel({ orgId }: ReportsPanelProps) {
  const [period, setPeriod] = useState<"week" | "month">("week");
  const [report, setReport] = useState<ManagementReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setReport(await api.getManagementReport(orgId, period));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible de générer le rapport.");
    } finally {
      setLoading(false);
    }
  }, [orgId, period]);

  useEffect(() => { void refresh(); }, [refresh]);

  return (
    <div className="scrollbar-thin" style={{ height: "100%", overflowY: "auto", padding: "clamp(16px, 3vw, 28px)", display: "flex", flexDirection: "column", gap: 22 }}>
      <header style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 14, flexWrap: "wrap" }}>
        <div>
          <p style={{ color: "var(--text-muted)", fontSize: 12, margin: "0 0 5px" }}>PERFORMANCE ET RÉSULTATS</p>
          <h1 style={{ fontSize: 23, margin: 0 }}>Rapports et indicateurs</h1>
          <p style={{ color: "var(--text-muted)", fontSize: 13.5, margin: "7px 0 0" }}>Une lecture factuelle de l’activité, des résultats et des points à améliorer.</p>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <div style={{ display: "flex", padding: 3, border: "1px solid var(--border)", borderRadius: 9, gap: 3 }}>
            <button type="button" className={period === "week" ? "btn" : "btn-ghost"} onClick={() => setPeriod("week")} style={{ fontSize: 12 }}>7 jours</button>
            <button type="button" className={period === "month" ? "btn" : "btn-ghost"} onClick={() => setPeriod("month")} style={{ fontSize: 12 }}>30 jours</button>
          </div>
          <button type="button" className="btn btn-ghost" onClick={() => void refresh()} style={{ fontSize: 12 }}>Actualiser</button>
          <button type="button" className="btn" disabled={!report} onClick={() => report && exportReport(report)} style={{ fontSize: 12 }}>Exporter CSV</button>
        </div>
      </header>

      {error && <div className="error-banner">{error}</div>}
      {loading && <p style={{ color: "var(--text-muted)", fontSize: 13 }}>Calcul du rapport…</p>}

      {report && (
        <>
          <div style={{ color: "var(--text-faint)", fontSize: 11.5 }}>
            Période : {formatDate(report.period.from)} – {formatDate(report.period.to)} · Généré le {formatDate(report.period.generated_at)}
          </div>

          <section aria-label="Indicateurs de performance">
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(145px, 1fr))", gap: 10 }}>
              {metricCards(report).map(card => (
                <div key={card.label} className="card" style={{ padding: 14, minHeight: 98 }}>
                  <div style={{ color: "var(--text-muted)", fontSize: 11.5 }}>{card.label}</div>
                  <div style={{ fontSize: 25, fontWeight: 650, marginTop: 7, color: (card.label === "En retard" || card.label === "Bloquées") && Number(card.value) > 0 ? "var(--danger)" : "var(--text)" }}>{card.value}</div>
                  <div style={{ color: "var(--text-faint)", fontSize: 10.5, marginTop: 2 }}>{card.note}</div>
                </div>
              ))}
            </div>
          </section>

          <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 320px), 1fr))", gap: 14 }}>
            <div className="card" style={{ padding: 16 }}>
              <h2 style={{ fontSize: 15, margin: "0 0 12px" }}>Synthèse par équipe</h2>
              {report.by_member.length === 0 ? <Empty /> : (
                <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  {report.by_member.map((member, index) => (
                    <div key={`${member.display_name}-${index}`} style={{ borderBottom: "1px solid var(--border-soft)", paddingBottom: 9 }}>
                      <div style={{ display: "flex", justifyContent: "space-between", gap: 10 }}>
                        <strong style={{ fontSize: 12.5 }}>{member.display_name}</strong>
                        <span style={{ color: "var(--text-faint)", fontSize: 11 }}>{member.role}</span>
                      </div>
                      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", marginTop: 6, color: "var(--text-muted)", fontSize: 11.5 }}>
                        <span>{member.active_tasks} actives</span>
                        <span>{member.completed_tasks} terminées</span>
                        <span style={{ color: member.overdue_tasks ? "var(--danger)" : "inherit" }}>{member.overdue_tasks} en retard</span>
                        <span style={{ color: member.blocked_tasks ? "var(--danger)" : "inherit" }}>{member.blocked_tasks} bloquées</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="card" style={{ padding: 16 }}>
              <h2 style={{ fontSize: 15, margin: "0 0 12px" }}>Résultats par agent</h2>
              {report.by_agent.length === 0 ? <Empty /> : (
                <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  {report.by_agent.map(agent => (
                    <div key={agent.agent_key} style={{ borderBottom: "1px solid var(--border-soft)", paddingBottom: 9 }}>
                      <strong style={{ fontSize: 12.5 }}>{agent.agent_key}</strong>
                      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", marginTop: 6, color: "var(--text-muted)", fontSize: 11.5 }}>
                        <span>{agent.created} créées</span>
                        <span>{agent.completed} terminées</span>
                        <span>{agent.failed} échecs</span>
                        <span>{agent.active} actives</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>

          <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 320px), 1fr))", gap: 14 }}>
            <div className="card" style={{ padding: 16 }}>
              <h2 style={{ fontSize: 15, margin: "0 0 12px" }}>Recommandations</h2>
              <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                {report.recommendations.map((item, index) => (
                  <div key={index} style={{ borderBottom: "1px solid var(--border-soft)", paddingBottom: 10 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <span style={{ color: item.priority === "high" ? "var(--danger)" : "var(--text-muted)", fontSize: 10.5, textTransform: "uppercase" }}>{item.priority}</span>
                      <strong style={{ fontSize: 12.5 }}>{item.title}</strong>
                    </div>
                    <p style={{ color: "var(--text-muted)", fontSize: 12, lineHeight: 1.5, margin: "6px 0 0" }}>{item.description}</p>
                    {item.evidence.length > 0 && <p style={{ color: "var(--text-faint)", fontSize: 11, margin: "5px 0 0" }}>Éléments : {item.evidence.join(" · ")}</p>}
                  </div>
                ))}
              </div>
            </div>

            <div className="card" style={{ padding: 16 }}>
              <h2 style={{ fontSize: 15, margin: "0 0 12px" }}>Missions récentes</h2>
              {report.recent_missions.length === 0 ? <Empty /> : (
                <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  {report.recent_missions.map(mission => {
                    const progress = mission.task_count ? Math.round(mission.completed_task_count * 100 / mission.task_count) : 0;
                    return (
                      <div key={mission.id} style={{ borderBottom: "1px solid var(--border-soft)", paddingBottom: 9 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", gap: 10 }}>
                          <strong style={{ fontSize: 12.5 }}>{mission.title}</strong>
                          <span style={{ color: "var(--text-faint)", fontSize: 11 }}>{mission.status}</span>
                        </div>
                        <div style={{ height: 5, borderRadius: 5, background: "var(--border-soft)", marginTop: 8, overflow: "hidden" }}>
                          <div style={{ height: "100%", width: `${progress}%`, background: "var(--accent-strong)" }} />
                        </div>
                        <span style={{ color: "var(--text-faint)", fontSize: 10.5 }}>{mission.completed_task_count}/{mission.task_count} tâches terminées</span>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </section>

          <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 320px), 1fr))", gap: 14 }}>
            <div className="card" style={{ padding: 16 }}>
              <h2 style={{ fontSize: 15, margin: "0 0 12px" }}>Tâches en retard</h2>
              {report.overdue_tasks.length === 0 ? <Empty /> : report.overdue_tasks.map((task, index) => (
                <div key={index} style={{ padding: "7px 0", borderBottom: "1px solid var(--border-soft)" }}>
                  <strong style={{ fontSize: 12.5 }}>{task.title}</strong>
                  <div style={{ color: "var(--text-faint)", fontSize: 11.5 }}>{task.mission_title} · {task.priority} · échéance {formatDate(task.due_at)}</div>
                </div>
              ))}
            </div>
            <div className="card" style={{ padding: 16 }}>
              <h2 style={{ fontSize: 15, margin: "0 0 12px" }}>Blocages signalés</h2>
              {report.blocked_tasks.length === 0 ? <Empty /> : report.blocked_tasks.map((task, index) => (
                <div key={index} style={{ padding: "7px 0", borderBottom: "1px solid var(--border-soft)" }}>
                  <strong style={{ fontSize: 12.5 }}>{task.title}</strong>
                  <div style={{ color: "var(--text-faint)", fontSize: 11.5 }}>{task.mission_title}</div>
                  {task.blocked_reason && <p style={{ color: "var(--text-muted)", fontSize: 11.5, margin: "4px 0 0" }}>{task.blocked_reason}</p>}
                </div>
              ))}
            </div>
          </section>

          <section className="card" style={{ padding: 16 }}>
            <h2 style={{ fontSize: 15, margin: "0 0 12px" }}>Activité de la période</h2>
            {report.activity.length === 0 ? <Empty /> : report.activity.map((item, index) => (
              <div key={index} style={{ display: "flex", justifyContent: "space-between", gap: 12, padding: "7px 0", borderBottom: "1px solid var(--border-soft)" }}>
                <span style={{ fontSize: 12.5 }}>{item.type}</span>
                <time style={{ color: "var(--text-faint)", fontSize: 11, whiteSpace: "nowrap" }}>{formatDate(item.created_at)}</time>
              </div>
            ))}
          </section>
        </>
      )}
    </div>
  );
}

function Empty() {
  return <p style={{ color: "var(--text-muted)", fontSize: 12.5, margin: 0 }}>Aucune donnée disponible sur cette période.</p>;
}
