"use client";

import { useRef, useState } from "react";
import { ChatIcon } from "./icons/Icons";
import type { Conversation } from "@/lib/types";
import { displayConversationTitle } from "@/lib/conversation-title";

interface ConversationsListProps {
  conversations: Conversation[] | null;
  onSelect: (conversation: Conversation) => void;
  onDelete?: (conversation: Conversation) => void;
}

export function ConversationsList({ conversations, onSelect, onDelete }: ConversationsListProps) {
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const longPressed = useRef(false);
  const [menuFor, setMenuFor] = useState<string | null>(null);
  function startPress(id: string) {
    longPressed.current = false;
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => { longPressed.current = true; setMenuFor(id); }, 550);
  }
  function endPress() {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
  }
  return (
    <div className="scrollbar-thin" style={{ overflowY: "auto", height: "100%", padding: 16 }}>
      {conversations === null ? <p style={{ color: "var(--text-muted)", fontSize: 13.5 }}>Chargement…</p>
      : conversations.length === 0 ? <p style={{ color: "var(--text-muted)", fontSize: 13.5 }}>Aucune conversation pour l’instant — démarrez-en une depuis l’accueil.</p>
      : <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {conversations.map((c) => <div key={c.id} className="conversation-list-item" onContextMenu={(event) => { event.preventDefault(); setMenuFor(c.id); }}>
          <button type="button" onPointerDown={() => startPress(c.id)} onPointerUp={endPress} onPointerLeave={endPress} onPointerCancel={endPress}
            onClick={() => { if (longPressed.current) { longPressed.current = false; return; } setMenuFor(null); onSelect(c); }}
            className="card" style={{ width: "100%", display: "flex", alignItems: "center", gap: 12, textAlign: "left" }}>
            <div style={{ width: 34, height: 34, borderRadius: "50%", background: "var(--bg-sunken)", display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0, color: "var(--accent-strong)" }}><ChatIcon size={16} /></div>
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ fontSize: 13.5, fontWeight: 500, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{displayConversationTitle(c.title)}</div>
              <div style={{ fontSize: 12, color: "var(--text-faint)" }}>{new Date(c.updated_at).toLocaleDateString("fr-FR", { day: "numeric", month: "short" })}</div>
            </div>
            <span aria-hidden="true" style={{ color: "var(--text-faint)", fontSize: 18 }}>⋯</span>
          </button>
          {menuFor === c.id && <div className="conversation-context-menu" role="menu">
            <button type="button" role="menuitem" onClick={() => { setMenuFor(null); onSelect(c); }}>Ouvrir</button>
            <button type="button" role="menuitem" className="danger" disabled={!onDelete} onClick={() => { setMenuFor(null); onDelete?.(c); }}>Supprimer la conversation</button>
            <button type="button" role="menuitem" onClick={() => setMenuFor(null)}>Annuler</button>
          </div>}
        </div>)}
      </div>}
    </div>
  );
}
