"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { ChatMessage, Conversation } from "@/lib/types";

interface ChatPanelProps {
  orgId: string;
  conversation: Conversation;
  onApprovalsPending: (count: number) => void;
}

// Message affiché à l'écran : soit une ligne persistée en base, soit la réponse
// d'ATLAS après une reprise de mission (le backend ne la stocke pas encore en base,
// voir README « Limites connues »).
type DisplayMessage = ChatMessage | { id: string; role: "assistant"; agent_key: string; content: string; created_at: string; local: true };

export function ChatPanel({ orgId, conversation, onApprovalsPending }: ChatPanelProps) {
  const [messages, setMessages] = useState<DisplayMessage[] | null>(null);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    setMessages(null);
    setError(null);
    api
      .listMessages(orgId, conversation.id)
      .then((list) => {
        if (active) setMessages(list);
      })
      .catch((err) => {
        if (active) setError(err instanceof ApiError ? err.message : "Chargement impossible.");
      });
    return () => {
      active = false;
    };
  }, [orgId, conversation.id]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  async function handleSend(event: FormEvent) {
    event.preventDefault();
    const content = input.trim();
    if (!content || sending) return;

    const optimisticUser: DisplayMessage = {
      id: `local-${Date.now()}`,
      role: "user",
      agent_key: null,
      content,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...(prev || []), optimisticUser]);
    setInput("");
    setSending(true);
    setError(null);

    try {
      const result = await api.postMessage(orgId, conversation.id, content);
      setMessages((prev) => [
        ...(prev || []),
        {
          id: `local-${Date.now()}-assistant`,
          role: "assistant",
          agent_key: "atlas",
          content: result.message,
          created_at: new Date().toISOString(),
          local: true,
        },
      ]);
      onApprovalsPending(result.pending_approvals.length);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Envoi impossible.");
    } finally {
      setSending(false);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%" }}>
      <header style={{ padding: "16px 24px", borderBottom: "1px solid var(--border-soft)" }}>
        <h2 style={{ fontSize: 17 }}>{conversation.title}</h2>
      </header>

      <div
        className="scrollbar-thin"
        style={{ flex: 1, overflowY: "auto", padding: "24px", display: "flex", flexDirection: "column", gap: 14 }}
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
        {sending && <p style={{ color: "var(--text-muted)", fontSize: 13.5 }}>ATLAS coordonne les agents…</p>}
        <div ref={bottomRef} />
      </div>

      {error && (
        <div style={{ padding: "0 24px 12px" }}>
          <div className="error-banner">{error}</div>
        </div>
      )}

      <form
        onSubmit={handleSend}
        style={{
          display: "flex",
          gap: 10,
          border: "1px solid var(--border)",
          borderRadius: 10,
          padding: 10,
          margin: "0 24px 24px",
          background: "var(--bg-raised)",
        }}
      >
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              handleSend(e as unknown as FormEvent);
            }
          }}
          placeholder="Donnez une mission à ATLAS…"
          rows={2}
          style={{ flex: 1, resize: "vertical", background: "transparent", border: 0, outline: 0, padding: 10 }}
        />
        <button type="submit" className="btn btn-primary" disabled={sending || !input.trim()} style={{ alignSelf: "flex-end" }}>
          Envoyer
        </button>
      </form>
    </div>
  );
}

function MessageBubble({ message }: { message: DisplayMessage }) {
  const isUser = message.role === "user";
  return (
    <div
      style={{
        alignSelf: isUser ? "flex-end" : "flex-start",
        maxWidth: "80%",
        background: isUser ? "var(--bg-raised)" : "var(--bg-sunken)",
        border: `1px solid ${isUser ? "var(--border)" : "var(--border-soft)"}`,
        borderRadius: 12,
        padding: "12px 16px",
      }}
    >
      <div style={{ fontSize: 11, color: "var(--accent-strong)", marginBottom: 6, letterSpacing: 0.3 }}>
        {isUser ? "VOUS" : "ATLAS"}
      </div>
      <div style={{ whiteSpace: "pre-wrap" }}>{message.content}</div>
    </div>
  );
}
