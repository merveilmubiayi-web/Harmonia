"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Mission, MissionDetail, MissionStatus } from "@/lib/types";
import { BackIcon } from "./icons/Icons";

export function MissionsPanel({ orgId, onMissionArchived }: { orgId: string; onMissionArchived?: () => void }) {
  const [missions, setMissions] = useState<Mission[] | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<MissionDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [archiving, setArchiving] = useState(false);

  useEffect(() => {
    api
      .listMissions(orgId)
      .then(setMissions)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Chargement impossible."));
  }, [orgId]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    let active = true;
    setDetail(null);
    api
      .getMission(orgId, selectedId)
      .then((d) => active && setDetail(d))
      .catch((err) => active && setError(err instanceof ApiError ? err.message : "Chargement impossible."));
    return () => {
      active = false;
    };
  }, [orgId, selectedId]);

  async function archiveSelected() {
    if (!selectedId || archiving) return;
    setArchiving(true);
    setError(null);
    try {
      await api.archiveMission(orgId, selectedId);
      setSelectedId(null);
      setMissions(await api.listMissions(orgId));
      onMissionArchived?.();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Archivage impossible.");
    } finally {
      setArchiving(false);
    }
  }

  if (selectedId) {
    return (
      <div className="scrollbar-thin" style={{ overflowY: "auto", height: "100%", padding: 20 }}>
        <button
          onClick={() => setSelectedId(null)}
          className="btn-ghost"
          style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13, color: "var(--text-muted)", marginBottom: 16, padding: "4px 0" }}
        >
          <BackIcon size={15} /> Toutes les missions
        </button>
        {error && <div className="error-banner">{error}</div>}
        {detail === null ? (
          <p style={{ color: "var(--text-muted)" }}>Chargement…</p>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 20, maxWidth: 640 }}>
            <div>
              <h2 style={{ fontSize: 19 }}>{detail.mission.title}</h2>
              <div style={{ marginTop: 8, display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
                <StatusBadge status={detail.mission.status} />
                {TERMINAL_OR_PAUSED.has(detail.mission.status) && (
                  <button type="button" className="btn btn-ghost" disabled={archiving} onClick={archiveSelected} style={{ fontSize: 12, padding: "5px 9px" }}>
                    {archiving ? "Archivage…" : "Archiver cette mission"}
                  </button>
                )}
              </div>
              {detail.mission.objective && (
                <p style={{ color: "var(--text-muted)", marginTop: 10, fontSize: 14 }}>{detail.mission.objective}</p>
              )}
            </div>

            <div>
              <h3 style={{ fontSize: 14, color: "var(--text-muted)", marginBottom: 10 }}>
                Tâches ({detail.tasks.length})
              </h3>
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                {detail.tasks.map((t) => (
                  <div key={t.id} className="card">
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                      <strong style={{ fontSize: 13.5 }}>
                        {t.title} <span style={{ color: "var(--text-faint)", fontWeight: 400 }}>· {t.agent_key}</span>
                      </strong>
                      <StatusBadge status={t.status} />
                    </div>
                    {t.input?.instruction && (
                      <p style={{ fontSize: 13, color: "var(--text-muted)", margin: "0 0 6px" }}>{t.input.instruction}</p>
                    )}
                    {t.output && (
                      <pre
                        className="scrollbar-thin"
                        style={{
                          fontSize: 12,
                          background: "var(--bg-sunken)",
                          padding: 10,
                          borderRadius: 6,
                          overflowX: "auto",
                          margin: 0,
                          color: "var(--text-muted)",
                        }}
                      >
                        {JSON.stringify(t.output, null, 2)}
                      </pre>
                    )}
                  </div>
                ))}
              </div>
            </div>

            {detail.pending_approvals.length > 0 && (
              <div>
                <h3 style={{ fontSize: 14, color: "var(--text-muted)", marginBottom: 10 }}>
                  Validations en attente liées à cette mission
                </h3>
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {detail.pending_approvals.map((a) => (
                    <div key={a.id} className="card" style={{ fontSize: 13.5 }}>
                      {a.action_summary}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="scrollbar-thin" style={{ overflowY: "auto", height: "100%", padding: 16 }}>
      {error && <div className="error-banner">{error}</div>}
      {missions === null ? (
        <p style={{ color: "var(--text-muted)", fontSize: 13.5 }}>Chargement…</p>
      ) : missions.length === 0 ? (
        <p style={{ color: "var(--text-muted)", fontSize: 13.5 }}>
          Aucune mission pour l&rsquo;instant : elles apparaissent dès qu&rsquo;une conversation en déclenche une.
        </p>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          {missions.map((m) => (
            <button key={m.id} onClick={() => setSelectedId(m.id)} className="card" style={{ textAlign: "left" }}>
              <div style={{ fontSize: 13.5, fontWeight: 500, marginBottom: 4 }}>{m.title}</div>
              <StatusBadge status={m.status} />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

const TERMINAL_OR_PAUSED = new Set<MissionStatus>(["completed", "failed", "cancelled", "paused"]);

const STATUS_LABELS: Record<MissionStatus, { label: string; color: string }> = {
  queued: { label: "En file", color: "var(--text-muted)" },
  running: { label: "En cours", color: "var(--accent-strong)" },
  waiting_approval: { label: "Attend une validation", color: "var(--accent-strong)" },
  completed: { label: "Terminée", color: "var(--success)" },
  failed: { label: "Échouée", color: "var(--danger)" },
  cancelled: { label: "Annulée", color: "var(--text-faint)" },
  paused: { label: "Interrompue — reprise possible", color: "var(--accent-strong)" },
};

function StatusBadge({ status }: { status: MissionStatus }) {
  const info = STATUS_LABELS[status] || { label: status, color: "var(--text-muted)" };
  return <span style={{ fontSize: 12, color: info.color, fontWeight: 500 }}>{info.label}</span>;
}
