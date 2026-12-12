"use client";

import { useState } from "react";
import { OrbVisual } from "./OrbVisual";
import { MessageInputBar } from "./MessageInputBar";
import { CheckCircleIcon, ChatIcon, DocumentIcon, ReportIcon, TargetIcon, UsersIcon } from "./icons/Icons";

interface HomeScreenProps {
  displayName: string;
  onStartConversation: (firstMessage?: string, files?: File[]) => Promise<boolean>;
  onNavigate: (view: "approvals" | "members" | "missions") => void;
}

const QUICK_ACTIONS = (onNavigate: HomeScreenProps["onNavigate"], onStart: (m?: string) => Promise<boolean>) => [
  { icon: TargetIcon, label: "Créer une mission", onClick: () => { void onStart(); } },
  { icon: CheckCircleIcon, label: "Valider des tâches", onClick: () => onNavigate("approvals") },
  { icon: UsersIcon, label: "Suivi Membres", onClick: () => onNavigate("members") },
  { icon: ReportIcon, label: "Rapport d'activité", onClick: () => onNavigate("missions") },
  { icon: ChatIcon, label: "Nouvelle conversation", onClick: () => onStart() },
  { icon: DocumentIcon, label: "Analyser un document", onClick: () => { void onStart("Analyse le document que je vais partager"); } },
];

export function HomeScreen({ displayName, onStartConversation, onNavigate }: HomeScreenProps) {
  const [draft, setDraft] = useState("");

  async function send(files: File[] = []): Promise<void> {
    const text = draft.trim();
    const created = await onStartConversation(
      text || (files.length ? "Analyse les documents joints et présente les éléments importants." : undefined),
      files
    );
    if (!created) throw new Error("La conversation ou le premier message n'a pas pu être créé.");
    setDraft("");
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%" }}>
      <div
        className="scrollbar-thin"
        style={{ flex: 1, overflowY: "auto", display: "flex", flexDirection: "column", alignItems: "center", padding: "40px 24px 20px" }}
      >
        <OrbVisual size={200} />

        <h1 style={{ fontSize: 24, textAlign: "center", marginTop: 28, lineHeight: 1.3 }}>
          Bonjour {displayName},
        </h1>
        <p style={{ color: "var(--text-muted)", textAlign: "center", marginTop: 10, maxWidth: 280, fontSize: 14.5 }}>
          Qu’est-ce qu’on peut créer aujourd’hui ?
        </p>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "1fr 1fr",
            gap: 10,
            marginTop: 28,
            width: "100%",
            maxWidth: 420,
          }}
        >
          {QUICK_ACTIONS(onNavigate, onStartConversation).map((action) => (
            <button
              key={action.label}
              onClick={action.onClick}
              className="card"
              style={{
                display: "flex",
                alignItems: "center",
                gap: 8,
                padding: "11px 14px",
                textAlign: "left",
                fontSize: 13,
                fontWeight: 500,
              }}
            >
              <action.icon size={16} style={{ color: "var(--accent-strong)", flexShrink: 0 }} />
              <span>{action.label}</span>
            </button>
          ))}
        </div>
      </div>

      <div style={{ padding: "0 20px 20px" }}>
        <MessageInputBar value={draft} onChange={setDraft} onSubmit={send} />
      </div>
    </div>
  );
}
