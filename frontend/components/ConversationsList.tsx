"use client";

import { ChatIcon } from "./icons/Icons";
import type { Conversation } from "@/lib/types";

interface ConversationsListProps {
  conversations: Conversation[] | null;
  onSelect: (conversation: Conversation) => void;
}

export function ConversationsList({ conversations, onSelect }: ConversationsListProps) {
  return (
    <div className="scrollbar-thin" style={{ overflowY: "auto", height: "100%", padding: 16 }}>
      {conversations === null ? (
        <p style={{ color: "var(--text-muted)", fontSize: 13.5 }}>Chargement…</p>
      ) : conversations.length === 0 ? (
        <p style={{ color: "var(--text-muted)", fontSize: 13.5 }}>
          Aucune conversation pour l&rsquo;instant — démarrez-en une depuis l&rsquo;accueil.
        </p>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          {conversations.map((c) => (
            <button
              key={c.id}
              onClick={() => onSelect(c)}
              className="card"
              style={{ display: "flex", alignItems: "center", gap: 12, textAlign: "left" }}
            >
              <div
                style={{
                  width: 34,
                  height: 34,
                  borderRadius: "50%",
                  background: "var(--bg-sunken)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  flexShrink: 0,
                  color: "var(--accent-strong)",
                }}
              >
                <ChatIcon size={16} />
              </div>
              <div style={{ minWidth: 0 }}>
                <div style={{ fontSize: 13.5, fontWeight: 500, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                  {c.title}
                </div>
                <div style={{ fontSize: 12, color: "var(--text-faint)" }}>
                  {new Date(c.updated_at).toLocaleDateString("fr-FR", { day: "numeric", month: "short" })}
                </div>
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
