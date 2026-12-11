"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Conversation, Organization } from "@/lib/types";
import { useAuth } from "@/app/providers";
import { ChatPanel } from "./ChatPanel";
import { ApprovalsPanel } from "./ApprovalsPanel";
import { MembersPanel } from "./MembersPanel";
import { MissionsPanel } from "./MissionsPanel";
import { SettingsPanel } from "./SettingsPanel";
import { DevelopmentStudioBatch } from "./DevelopmentStudioBatch";
import { DashboardPanel } from "./DashboardPanel";
import { OperationsPanel } from "./OperationsPanel";
import { ReportsPanel } from "./ReportsPanel";

type Tab = "dashboard" | "reports" | "chat" | "approvals" | "members" | "missions" | "operations" | "studio" | "settings";

export function Workspace({ org: initialOrg, onLeaveOrg }: { org: Organization; onLeaveOrg: () => void }) {
  const { signOut, session } = useAuth();
  const displayName = String(session?.user.user_metadata?.full_name || session?.user.email?.split("@")[0] || "là").trim();
  const [org, setOrg] = useState(initialOrg);
  const canManageOrg = org.role === "owner" || org.role === "admin";
  const canManageOperations = org.role === "owner" || org.role === "admin";
  const [tab, setTab] = useState<Tab>("chat");
  const [conversations, setConversations] = useState<Conversation[] | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [newTitle, setNewTitle] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pendingCount, setPendingCount] = useState(0);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [conversationMenu, setConversationMenu] = useState<string | null>(null);
  const [showArchived, setShowArchived] = useState(false);
  const longPressTriggered = useRef(false);
  const longPressTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  async function refreshConversations(selectAfter?: string, archived = showArchived) {
    try {
      const list = await api.listConversations(org.id, archived);
      setConversations(list);
      if (selectAfter) {
        setSelectedId(selectAfter);
      } else if (!selectedId && list.length > 0) {
        setSelectedId(list[0].id);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Chargement des conversations impossible.");
    }
  }

  useEffect(() => {
    refreshConversations();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [org.id]);

  async function handleNewConversation(event: FormEvent) {
    event.preventDefault();
    try {
      const conv = await api.createConversation(org.id, newTitle);
      setNewTitle("");
      setConversations((prev) => [conv, ...(prev || [])]);
      setSelectedId(conv.id);
      setTab("chat");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Création impossible.");
    }
  }

  const selectedConversation = conversations?.find((c) => c.id === selectedId) || null;

  return (
    <div className="workspace-shell">
      <div className="workspace-mobilebar"><img src="/brand/harmonia-logo.webp" alt="Harmonia" className="workspace-menu-logo" /><button type="button" className="btn btn-ghost" onClick={() => setMobileOpen(v => !v)} aria-label="Ouvrir le menu">☰</button></div>
      <aside
        className={`workspace-sidebar scrollbar-thin ${mobileOpen ? "mobile-open" : ""}`}
        style={{
          width: 280,
          borderRight: "1px solid var(--border-soft)",
          display: "flex",
          flexDirection: "column",
          background: "var(--bg-sunken)",
        }}
      >
        <div style={{ padding: "18px 20px 16px", borderBottom: "1px solid var(--border-soft)" }}>
          <img src="/brand/harmonia-logo.webp" alt="Harmonia" className="workspace-menu-logo" />
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginTop: 4 }}>
            <strong style={{ fontSize: 16 }}>{org.name}</strong>
          </div>
          <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
            <button className="btn btn-ghost" style={{ fontSize: 12, padding: "5px 10px" }} onClick={onLeaveOrg}>
              Changer
            </button>
            <button className="btn btn-ghost" style={{ fontSize: 12, padding: "5px 10px" }} onClick={() => signOut()}>
              Déconnexion
            </button>
          </div>
        </div>

        <nav style={{ display: "flex", flexDirection: "column", padding: 12, gap: 4 }}>
          <TabButton active={tab === "dashboard"} onClick={() => { setTab("dashboard"); setMobileOpen(false); }} label="Tableau de bord" />
          <TabButton active={tab === "reports"} onClick={() => { setTab("reports"); setMobileOpen(false); }} label="Rapports" />
          <TabButton active={tab === "chat"} onClick={() => { setTab("chat"); setMobileOpen(false); }} label="Conversations" />
          <TabButton
            active={tab === "approvals"}
            onClick={() => { setTab("approvals"); setMobileOpen(false); }}
            label="Validations"
            badge={pendingCount}
          />
          <TabButton active={tab === "members"} onClick={() => { setTab("members"); setMobileOpen(false); }} label="Membres" />
          <TabButton active={tab === "missions"} onClick={() => { setTab("missions"); setMobileOpen(false); }} label="Missions" />
          <TabButton active={tab === "operations"} onClick={() => { setTab("operations"); setMobileOpen(false); }} label="Opérations" />
          <TabButton active={tab === "studio"} onClick={() => { setTab("studio"); setMobileOpen(false); }} label="Atelier de développement" />
          {canManageOrg && (
            <TabButton active={tab === "settings"} onClick={() => { setTab("settings"); setMobileOpen(false); }} label="Paramètres" />
          )}
        </nav>

        {tab === "chat" && (
          <div style={{ flex: 1, overflowY: "auto", padding: "0 12px 12px", display: "flex", flexDirection: "column", gap: 4 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "4px 0 8px" }}><button type="button" className="btn-ghost" style={{ fontSize: 11.5 }} onClick={async () => { const next = !showArchived; setShowArchived(next); setConversationMenu(null); await refreshConversations(undefined, next); }}>{showArchived ? "← Conversations actives" : "Conversations archivées"}</button></div>
            {!showArchived && <form onSubmit={handleNewConversation} style={{ display: "flex", gap: 6, padding: "4px 0 10px" }}>
              <input
                placeholder="Nouvelle conversation…"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                style={{
                  flex: 1,
                  background: "var(--bg-raised)",
                  border: "1px solid var(--border)",
                  borderRadius: 6,
                  padding: "8px 10px",
                  fontSize: 13.5,
                }}
              />
              <button type="submit" className="btn" style={{ fontSize: 13, padding: "8px 10px" }}>
                +
              </button>
            </form>}
            {conversations === null ? (
              <p style={{ color: "var(--text-muted)", fontSize: 13 }}>Chargement…</p>
            ) : (
              conversations.map((c) => (
                <div key={c.id} style={{ position: "relative" }} onContextMenu={(event) => { event.preventDefault(); setConversationMenu(c.id); }} onTouchStart={() => { longPressTriggered.current = false; longPressTimer.current = setTimeout(() => { longPressTriggered.current = true; setConversationMenu(c.id); }, 550); }} onTouchEnd={() => { if (longPressTimer.current) clearTimeout(longPressTimer.current); }} onTouchMove={() => { if (longPressTimer.current) clearTimeout(longPressTimer.current); }}>
                <button
                  onClick={() => { if (longPressTriggered.current) { longPressTriggered.current = false; return; } setSelectedId(c.id); setConversationMenu(null); }}
                  className="btn-ghost"
                  style={{
                    textAlign: "left",
                    border: 0,
                    borderRadius: 6,
                    padding: "9px 10px",
                    background: c.id === selectedId ? "var(--bg-raised)" : "transparent",
                    color: "var(--text)",
                    fontSize: 13.5,
                  }}
                >
                  {c.title}
                </button>
                {conversationMenu === c.id && <div style={{ display: "flex", gap: 5, padding: "4px 6px" }}>
                  <button type="button" className="btn-ghost" style={{ fontSize: 11, padding: "5px 7px" }} onClick={async () => { try { if (showArchived) await api.restoreConversation(org.id, c.id); else await api.archiveConversation(org.id, c.id); setConversations((prev) => (prev || []).filter((item) => item.id !== c.id)); if (selectedId === c.id) setSelectedId(null); setConversationMenu(null); } catch (err) { setError(err instanceof ApiError ? err.message : "Archivage impossible."); } }}>{showArchived ? "Restaurer" : "Archiver"}</button>
                  <button type="button" className="btn-ghost" style={{ fontSize: 11, padding: "5px 7px", color: "var(--danger)" }} onClick={async () => { if (!confirm("Supprimer définitivement cette conversation et ses messages ?")) return; try { await api.deleteConversation(org.id, c.id); setConversations((prev) => (prev || []).filter((item) => item.id !== c.id)); if (selectedId === c.id) setSelectedId(null); setConversationMenu(null); } catch (err) { setError(err instanceof ApiError ? err.message : "Suppression impossible."); } }}>Supprimer</button>
                </div>}
                </div>
              ))
            )}
          </div>
        )}
      </aside>

      <main className="workspace-main" style={{ flex: 1, minWidth: 0 }}>
        {error && (
          <div style={{ padding: "16px 24px 0" }}>
            <div className="error-banner">{error}</div>
          </div>
        )}

        {tab === "reports" && <ReportsPanel orgId={org.id} />}
        {tab === "dashboard" && (
          <DashboardPanel
            orgId={org.id}
            displayName={displayName}
            onOpenChat={() => setTab("chat")}
            onOpenMissions={() => setTab("missions")}
            onOpenApprovals={() => setTab("approvals")}
          />
        )}
        {tab === "chat" &&
          (selectedConversation ? (
            <ChatPanel orgId={org.id} conversation={selectedConversation} displayName={displayName} onApprovalsPending={setPendingCount} />
          ) : (
            <div style={{ padding: 24, color: "var(--text-muted)" }}>
              Créez une conversation pour commencer à donner des missions à ATLAS.
            </div>
          ))}
        {tab === "approvals" && <ApprovalsPanel orgId={org.id} onCountChange={setPendingCount} />}
        {tab === "members" && <MembersPanel orgId={org.id} />}
        {tab === "missions" && <MissionsPanel orgId={org.id} />}
        {tab === "operations" && <OperationsPanel orgId={org.id} canManage={canManageOperations} />}
        {tab === "studio" && <DevelopmentStudioBatch orgId={org.id} canCommit={org.role === "owner" || org.role === "admin" || org.role === "approver"} />}
        {tab === "settings" && canManageOrg && (
          <SettingsPanel org={org} onOrgRenamed={(name) => setOrg((prev) => ({ ...prev, name }))} />
        )}
      </main>
    </div>
  );
}

function TabButton({
  active,
  onClick,
  label,
  badge,
}: {
  active: boolean;
  onClick: () => void;
  label: string;
  badge?: number;
}) {
  return (
    <button
      onClick={onClick}
      style={{
        display: "flex",
        justifyContent: "space-between",
        alignItems: "center",
        textAlign: "left",
        border: 0,
        borderRadius: 6,
        padding: "9px 10px",
        background: active ? "var(--bg-raised)" : "transparent",
        color: active ? "var(--text)" : "var(--text-muted)",
        fontSize: 13.5,
        fontWeight: active ? 600 : 400,
      }}
    >
      <span>{label}</span>
      {!!badge && (
        <span
          style={{
            background: "var(--accent)",
            color: "var(--accent-ink)",
            borderRadius: 999,
            fontSize: 11,
            padding: "1px 7px",
            fontWeight: 600,
          }}
        >
          {badge}
        </span>
      )}
    </button>
  );
}
