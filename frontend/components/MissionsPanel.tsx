"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Mission, MissionDetail, MissionStatus } from "@/lib/types";

export function MissionsPanel({ orgId }: { orgId: string }) {
  const [missions, setMissions] = useState<Mission[] | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<MissionDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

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
      .then((d) => {
        if (active) setDetail(d);
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Chargement impossible."));
    return () => {
      active = false;
    };
  }, [orgId, selectedId]);

  return (
    <div style={{ display: "flex", height: "100%" }}>
      <div
        className="scrollbar-thin"
        style={{ width: 300, borderRight: "1px solid var(--border-soft)", overflowY: "auto", padding: 16 }}
      >
        <h2 style={{ fontSize: 17, marginBottom: 14 }}>Missions</h2>
        {error && <div className="error-banner">{error}</div>}
        {missions === null ? (
          <p style={{ color: "var(--text-muted)", fontSize: 13.5 }}>Chargement…</p>
        ) : missions.length === 0 ? (
          <p style={{ color: "var(--text-muted)", fontSize: 13.5 }}>
            Aucune mission pour l&rsquo;instant : elles apparaissent dès qu&rsquo;une conversation en déclenche une.
          </p>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            {missions.map((m) => (
              <button
                key={m.id}
                onClick={() => setSelectedId(m.id)}
                className="card"
                style={{
                  textAlign: "left",
                  padding: "10px 12px",
                  borderColor: m.id === selectedId ? "var(--accent)" : "var(--border-soft)",
                }}
              >
                <div style={{ fontSize: 13.5, fontWeight: 500, marginBottom: 4 }}>{m.title}</div>
                <StatusBadge status={m.status} />
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="scrollbar-thin" style={{ flex: 1, overflowY: "auto", padding: 24 }}>
        {!selectedId ? (
          <p style={{ color: "var(--text-muted)" }}>Sélectionnez une mission pour voir son détail.</p>
        ) : detail === null ? (
          <p style={{ color: "var(--text-muted)" }}>Chargement…</p>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 20, maxWidth: 720 }}>
            <div>
              <h2 style={{ fontSize: 19 }}>{detail.mission.title}</h2>
              <div style={{ marginTop: 8 }}>
                <StatusBadge status={detail.mission.status} />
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
                      <p style={{ fontSize: 13, color: "var(--text-muted)", margin: "0 0 6px" }}>
                        {t.input.instruction}
                      </p>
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
    </div>
  );
}

const STATUS_LABELS: Record<MissionStatus, { label: string; color: string }> = {
  queued: { label: "En file", color: "var(--text-muted)" },
  running: { label: "En cours", color: "var(--accent-strong)" },
  waiting_approval: { label: "Attend une validation", color: "var(--accent-strong)" },
  completed: { label: "Terminée", color: "var(--success)" },
  failed: { label: "Échouée", color: "var(--danger)" },
  cancelled: { label: "Annulée", color: "var(--text-faint)" },
};

function StatusBadge({ status }: { status: MissionStatus }) {
  const info = STATUS_LABELS[status] || { label: status, color: "var(--text-muted)" };
  return (
    <span style={{ fontSize: 12, color: info.color, fontWeight: 500 }}>
      {info.label}
    </span>
  );
}
