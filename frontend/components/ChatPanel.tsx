"use client";

import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { ChatMessage, Conversation, Mission, MissionStatus, Task } from "@/lib/types";
import { MessageInputBar } from "./MessageInputBar";
import { supabase } from "@/lib/supabase";

interface ChatPanelProps {
  orgId: string;
  conversation: Conversation;
  onApprovalsPending: (count: number) => void;
  onMissionChange?: (mission: { status: MissionStatus } | null) => void;
}

type DisplayMessage = ChatMessage | { id: string; role: "assistant"; agent_key: string; content: string; created_at: string; local: true; attachments?: ChatMessage["attachments"] };

interface MissionView {
  mission: Mission;
  tasks: Task[];
  pendingApprovalIds: string[];
}

const STATUS_LABELS: Record<MissionStatus, string> = {
  queued: "En file",
  running: "En cours",
  waiting_approval: "Attend une validation",
  completed: "Terminée",
  failed: "Échouée",
  cancelled: "Annulée",
};

const TASK_PROGRESS: Record<Task["status"], number> = {
  queued: 6,
  running: 50,
  waiting_approval: 75,
  completed: 100,
  failed: 100,
  cancelled: 100,
};

export function ChatPanel({ orgId, conversation, onApprovalsPending, onMissionChange }: ChatPanelProps) {
  const [messages, setMessages] = useState<DisplayMessage[] | null>(null);
  const [missionView, setMissionView] = useState<MissionView | null>(null);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [decidingApprovalId, setDecidingApprovalId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    setMessages(null);
    setMissionView(null);
    setError(null);
    onMissionChange?.(null);

    api
      .listMessages(orgId, conversation.id)
      .then((list) => {
        if (active) setMessages(list);
      })
      .catch((err) => active && setError(err instanceof ApiError ? err.message : "Chargement impossible."));

    // Pas d'endpoint "mission de cette conversation" : on prend la plus récente liée à
    // cet identifiant de conversation parmi les missions de l'organisation.
    api
      .listMissions(orgId)
      .then(async (missions) => {
        const match = missions.find((m) => m.conversation_id === conversation.id);
        if (!match || !active) return;
        const detail = await api.getMission(orgId, match.id);
        if (!active) return;
        setMissionView({
          mission: detail.mission,
          tasks: detail.tasks,
          pendingApprovalIds: detail.pending_approvals.map((a) => a.id),
        });
        onMissionChange?.({ status: detail.mission.status });
      })
      .catch(() => {
        /* Pas grave si la mission ne se charge pas : le fil de discussion reste utilisable. */
      });

    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId, conversation.id]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending, missionView]);

  async function handleSend(files: File[] = []) {
    const content = input.trim() || (files.length ? "Analyse les documents joints et présente les éléments importants." : "");
    if ((!content && files.length === 0) || sending) return;

    const optimisticUser: DisplayMessage = {
      id: `local-${Date.now()}`,
      role: "user",
      agent_key: null,
      content: files.length ? `${content}\n\nPièces jointes : ${files.map((file) => file.name).join(", ")}` : content,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...(prev || []), optimisticUser]);
    setInput("");
    setSending(true);
    setError(null);

    try {
      const result = await api.postMessage(orgId, conversation.id, content, files);
      setInput("");
      try {
        const refreshedMessages = await api.listMessages(orgId, conversation.id);
        setMessages(refreshedMessages);
      } catch {
        // Le message est déjà enregistré : on conserve l'affichage optimiste sans demander un nouvel envoi.
      }
      setMissionView({
        mission: result.mission,
        tasks: result.tasks,
        pendingApprovalIds: result.pending_approvals.map((a) => a.id),
      });
      onMissionChange?.({ status: result.mission.status });
      onApprovalsPending(result.pending_approvals.length);
    } catch (err) {
      setMessages((prev) => (prev || []).filter((message) => message.id !== optimisticUser.id));
      setInput((current) => current.trim() ? current : content);
      setError(err instanceof ApiError ? err.message : "Envoi impossible. Vos fichiers sont conservés, vous pouvez réessayer.");
      throw err;
    } finally {
      setSending(false);
    }
  }

  async function decide(approvalId: string, decision: "approve" | "reject") {
    setDecidingApprovalId(approvalId);
    setError(null);
    try {
      const result = await api.decideApproval(orgId, approvalId, decision);
      setMessages((prev) => [
        ...(prev || []),
        {
          id: `local-${Date.now()}-resume`,
          role: "assistant",
          agent_key: "atlas",
          content: result.message,
          created_at: new Date().toISOString(),
          local: true,
        },
      ]);
      setMissionView({
        mission: result.mission,
        tasks: result.tasks,
        pendingApprovalIds: result.pending_approvals.map((a) => a.id),
      });
      onMissionChange?.({ status: result.mission.status });
      onApprovalsPending(result.pending_approvals.length);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Décision impossible.");
    } finally {
      setDecidingApprovalId(null);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%" }}>
      <div
        className="scrollbar-thin"
        style={{ flex: 1, overflowY: "auto", padding: "20px", display: "flex", flexDirection: "column", gap: 14 }}
      >
        {messages === null ? (
          <p style={{ color: "var(--text-muted)" }}>Chargement de la conversation…</p>
        ) : messages.length === 0 ? (
          <p style={{ color: "var(--text-muted)" }}>
            Décrivez une mission ou posez une question à ATLAS pour démarrer cette conversation.
          </p>
        ) : (
          messages.map((m) => <MessageBubble key={m.id} message={m} />)
        )}

        {missionView && (
          <MissionCard
            view={missionView}
            decidingApprovalId={decidingApprovalId}
            onDecide={decide}
          />
        )}

        {sending && <p style={{ color: "var(--text-muted)", fontSize: 13.5 }}>ATLAS coordonne les agents…</p>}
        <div ref={bottomRef} />
      </div>

      {error && (
        <div style={{ padding: "0 20px 10px" }}>
          <div className="error-banner">{error}</div>
        </div>
      )}

      <div style={{ padding: "0 20px 20px" }}>
        <MessageInputBar value={input} onChange={setInput} onSubmit={handleSend} disabled={sending} />
      </div>
    </div>
  );
}

function MessageBubble({ message }: { message: DisplayMessage }) {
  const isUser = message.role === "user";
  return (
    <div
      style={{
        alignSelf: isUser ? "flex-end" : "flex-start",
        maxWidth: "82%",
        background: isUser ? "var(--bg-raised)" : "var(--bg-sunken)",
        border: `1px solid ${isUser ? "var(--border)" : "var(--border-soft)"}`,
        borderRadius: isUser ? "16px 16px 4px 16px" : "16px 16px 16px 4px",
        padding: "11px 15px",
      }}
    >
      {!isUser && (
        <div className="brand-wordmark" style={{ fontSize: 10, color: "var(--accent-strong)", marginBottom: 6 }}>
          <span className="brand-mark" style={{ width: 12, height: 12, borderRadius: 4 }} />
          ATLAS
        </div>
      )}
      <div style={{ whiteSpace: "pre-wrap", fontSize: 14.5 }}>{message.content}</div>
      {message.attachments && message.attachments.length > 0 && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 7, marginTop: 9 }}>
          {message.attachments.map((attachment) => (
            <AttachmentChip key={attachment.id} attachment={attachment} />
          ))}
        </div>
      )}
    </div>
  );
}

function draftSummary(task: Task | undefined): string | null {
  const draft = task?.output?.draft as { summary?: string } | undefined;
  return draft?.summary || null;
}

function MissionCard({
  view,
  decidingApprovalId,
  onDecide,
}: {
  view: MissionView;
  decidingApprovalId: string | null;
  onDecide: (approvalId: string, decision: "approve" | "reject") => void;
}) {
  const pendingTask = view.tasks.find((t) => t.status === "waiting_approval");
  const approvalId = view.pendingApprovalIds[0];

  return (
    <div className="card" style={{ alignSelf: "stretch", borderColor: "var(--border)" }}>
      <div style={{ fontSize: 11, color: "var(--text-faint)", marginBottom: 2 }}>Mission générée</div>
      <div style={{ fontWeight: 600, fontSize: 14.5, marginBottom: 2 }}>{view.mission.title}</div>
      <div style={{ fontSize: 12, color: "var(--accent-strong)", marginBottom: 14 }}>
        {STATUS_LABELS[view.mission.status]}
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {view.tasks.map((t, i) => (
          <div key={t.id}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, marginBottom: 5 }}>
              <span>
                {i + 1}. {t.title}
              </span>
              <span style={{ color: "var(--text-faint)" }}>
                {t.status === "failed" ? "échec" : t.status === "cancelled" ? "annulée" : ""}
              </span>
            </div>
            <div className="progress-track">
              <div
                className="progress-fill"
                style={{
                  width: `${TASK_PROGRESS[t.status]}%`,
                  background: t.status === "failed" ? "var(--danger)" : undefined,
                  opacity: t.status === "cancelled" ? 0.4 : 1,
                }}
              />
            </div>
          </div>
        ))}
      </div>

      {approvalId && (
        <div style={{ marginTop: 16, paddingTop: 14, borderTop: "1px solid var(--border-soft)" }}>
          {draftSummary(pendingTask) && (
            <p style={{ fontSize: 13, color: "var(--text-muted)", margin: "0 0 10px" }}>{draftSummary(pendingTask)}</p>
          )}
          <div style={{ display: "flex", gap: 8 }}>
            <button
              className="btn btn-primary"
              style={{ flex: 1 }}
              disabled={decidingApprovalId === approvalId}
              onClick={() => onDecide(approvalId, "approve")}
            >
              ✓ Valider la mission
            </button>
            <button
              className="btn"
              disabled={decidingApprovalId === approvalId}
              onClick={() => onDecide(approvalId, "reject")}
              style={{ borderColor: "var(--danger)", color: "var(--danger)" }}
            >
              Rejeter
            </button>
          </div>
        </div>
      )}
    </div>
  );
}


function AttachmentChip({ attachment }: { attachment: NonNullable<ChatMessage["attachments"]>[number] }) {
  const [opening, setOpening] = useState(false);
  const [failed, setFailed] = useState(false);
  async function openFile() {
    if (opening || failed) return;
    setOpening(true);
    try {
      const { data, error } = await supabase.storage
        .from("harmonia-attachments")
        .createSignedUrl(attachment.object_path, 60);
      if (error || !data?.signedUrl) throw error || new Error("Lien indisponible");
      window.open(data.signedUrl, "_blank", "noopener,noreferrer");
    } catch {
      setFailed(true);
    } finally {
      setOpening(false);
    }
  }
  return (
    <button type="button" className="btn-ghost" onClick={openFile} disabled={opening}
      style={{ display: "inline-flex", alignItems: "center", gap: 6, padding: "6px 9px", border: "1px solid var(--border)", borderRadius: 9, fontSize: 11.5, color: "var(--accent-strong)" }}>
      <span>📎</span><span style={{ maxWidth: 170, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{attachment.file_name}</span>
      <span style={{ color: "var(--text-faint)" }}>{opening ? "…" : failed ? "!" : "↗"}</span>
    </button>
  );
}
