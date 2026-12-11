"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { MissionResult, PendingApproval } from "@/lib/types";

interface ApprovalsPanelProps {
  orgId: string;
  onCountChange: (count: number) => void;
}

export function ApprovalsPanel({ orgId, onCountChange }: ApprovalsPanelProps) {
  const [approvals, setApprovals] = useState<PendingApproval[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [resolved, setResolved] = useState<Record<string, MissionResult>>({});
  const [busyId, setBusyId] = useState<string | null>(null);

  async function refresh() {
    try {
      const list = await api.listApprovals(orgId, "pending");
      setApprovals(list);
      onCountChange(list.length);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Chargement impossible.");
    }
  }

  useEffect(() => {
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId]);

  async function decide(approval: PendingApproval, decision: "approve" | "reject") {
    setBusyId(approval.id);
    setError(null);
    try {
      const result = await api.decideApproval(orgId, approval.id, decision);
      setResolved((prev) => ({ ...prev, [approval.id]: result }));
      const remaining = (approvals || []).filter((a) => a.id !== approval.id);
      setApprovals(remaining);
      onCountChange(remaining.length);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Décision impossible. Le demandeur ne peut pas valider sa propre demande."
      );
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="scrollbar-thin" style={{ padding: 20, overflowY: "auto", height: "100%", display: "flex", flexDirection: "column", gap: 16 }}>
      {error && <div className="error-banner">{error}</div>}

      {approvals === null ? (
        <p style={{ color: "var(--text-muted)" }}>Chargement…</p>
      ) : approvals.length === 0 && Object.keys(resolved).length === 0 ? (
        <p style={{ color: "var(--text-muted)" }}>Aucune action sensible n&rsquo;attend de validation pour le moment.</p>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          {approvals.map((a) => (
            <div key={a.id} className="card">
              <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 6 }}>
                {a.task_title || a.agent_key || "Tâche"}
              </div>
              <p style={{ margin: "0 0 14px" }}>{a.action_summary}</p>
              {a.action_payload?.map((action, index) => (
                <div key={index} style={{ border: "1px solid var(--border)", borderRadius: 10, padding: 12, marginBottom: 14 }}>
                  <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 8 }}>
                    Gmail · {action.operation === "send_email" ? "Envoi d'e-mail" : "Création d'un brouillon"}
                  </div>
                  <div style={{ fontSize: 13, marginBottom: 5 }}><strong>À :</strong> {action.to.join(", ")}</div>
                  {action.cc?.length ? <div style={{ fontSize: 13, marginBottom: 5 }}><strong>Cc :</strong> {action.cc.join(", ")}</div> : null}
                  {action.bcc?.length ? <div style={{ fontSize: 13, marginBottom: 5 }}><strong>Cci :</strong> {action.bcc.join(", ")}</div> : null}
                  <div style={{ fontSize: 13, marginBottom: 8 }}><strong>Objet :</strong> {action.subject}</div>
                  <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere", font: "inherit", fontSize: 13, margin: 0 }}>{action.body}</pre>
                </div>
              ))}
              <div style={{ display: "flex", gap: 10 }}>
                <button
                  className="btn btn-primary"
                  disabled={busyId === a.id}
                  onClick={() => decide(a, "approve")}
                >
                  Valider
                </button>
                <button
                  className="btn"
                  disabled={busyId === a.id}
                  onClick={() => decide(a, "reject")}
                  style={{ borderColor: "var(--danger)", color: "var(--danger)" }}
                >
                  Rejeter
                </button>
              </div>
            </div>
          ))}

          {Object.entries(resolved).map(([id, result]) => (
            <div key={id} className="card" style={{ borderColor: "var(--border)" }}>
              <div style={{ fontSize: 12, color: "var(--success)", marginBottom: 6 }}>
                Mission {statusLabel(result.mission.status)}
              </div>
              <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{result.message}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function statusLabel(status: string): string {
  const labels: Record<string, string> = {
    completed: "terminée",
    failed: "en échec",
    waiting_approval: "en attente d'une autre validation",
    running: "relancée",
    cancelled: "annulée",
  };
  return labels[status] || status;
}
