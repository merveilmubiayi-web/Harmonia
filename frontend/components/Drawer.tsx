"use client";

import type { Mission, Organization } from "@/lib/types";
import { useAuth } from "@/app/providers";
import {
  CheckCircleIcon,
  ChatIcon,
  BriefcaseIcon,
  PlusIcon,
  SettingsIcon,
  TargetIcon,
  UsersIcon,
  CodeIcon,
} from "./icons/Icons";

export type DrawerView = "home" | "conversations" | "approvals" | "members" | "missions" | "opportunities" | "studio" | "settings";

interface DrawerProps {
  org: Organization;
  me: { email: string | null } | null;
  open: boolean;
  onClose: () => void;
  onNavigate: (view: DrawerView) => void;
  onNewConversation: () => void;
  conversationCount: number;
  pendingApprovalsCount: number;
  activeMembersCount: number;
  memberInitials: string[];
  missionsInProgress: number;
  missionsProgressFraction: number;
  latestMission: Mission | null;
  canManageOrg: boolean;
}

const STATUS_LABEL: Record<string, string> = {
  queued: "En file",
  running: "En cours",
  waiting_approval: "Attend une validation",
  completed: "Terminée",
  failed: "Échouée",
  cancelled: "Annulée",
};

export function Drawer({
  org,
  me,
  open,
  onClose,
  onNavigate,
  onNewConversation,
  conversationCount,
  pendingApprovalsCount,
  activeMembersCount,
  memberInitials,
  missionsInProgress,
  missionsProgressFraction,
  latestMission,
  canManageOrg,
}: DrawerProps) {
  const { signOut } = useAuth();

  if (!open) return null;

  function go(view: DrawerView) {
    onNavigate(view);
    onClose();
  }

  const initial = (me?.email || "?").trim()[0]?.toUpperCase() || "?";

  return (
    <div style={{ position: "fixed", inset: 0, zIndex: 40, display: "flex" }}>
      <div
        onClick={onClose}
        style={{ position: "absolute", inset: 0, background: "var(--bg-overlay)", backdropFilter: "blur(2px)" }}
      />
      <div
        className="scrollbar-thin"
        style={{
          position: "relative",
          width: "min(320px, 86vw)",
          height: "100%",
          background: "var(--bg)",
          borderRight: "1px solid var(--border-soft)",
          overflowY: "auto",
          display: "flex",
          flexDirection: "column",
          padding: 20,
          gap: 20,
        }}
      >
        <div className="brand-wordmark" style={{ fontSize: 14, display: "flex", alignItems: "center", gap: 9 }}>
          <img src="/brand/harmonia-mark.webp" alt="" aria-hidden="true" style={{ width: 30, height: 30, objectFit: "contain" }} />
          HARMONIA
        </div>

        <div className="card" style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <div style={{ position: "relative" }}>
            <div className="avatar" style={{ width: 38, height: 38, fontSize: 14, marginLeft: 0 }}>
              {initial}
            </div>
            <span
              style={{
                position: "absolute",
                bottom: -1,
                right: -1,
                width: 9,
                height: 9,
                borderRadius: "50%",
                background: "var(--success)",
                border: "2px solid var(--bg-raised)",
              }}
            />
          </div>
          <div style={{ minWidth: 0, flex: 1 }}>
            <div style={{ fontSize: 13.5, fontWeight: 600, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
              {me?.email || "…"}
            </div>
            <div style={{ display: "flex", gap: 10, marginTop: 2 }}>
              <button className="btn-ghost" onClick={() => signOut()} style={{ fontSize: 12, padding: 0, color: "var(--text-faint)" }}>
                Déconnexion
              </button>
            </div>
          </div>
        </div>

        <nav style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <NavRow icon={ChatIcon} label="Conversations" onClick={() => go("conversations")}>
            {conversationCount > 0 && <span className="pill">{conversationCount}</span>}
          </NavRow>
          <NavRow icon={CheckCircleIcon} label="Validations" onClick={() => go("approvals")}>
            {pendingApprovalsCount > 0 && <span className="pill pill-accent">{pendingApprovalsCount} en attente</span>}
          </NavRow>
          <NavRow icon={UsersIcon} label="Membres" onClick={() => go("members")}>
            <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
              {memberInitials.length > 0 && (
                <div className="avatar-stack">
                  {memberInitials.slice(0, 4).map((letter, i) => (
                    <div key={i} className="avatar">
                      {letter}
                    </div>
                  ))}
                </div>
              )}
              <span className="pill">{activeMembersCount} actifs</span>
            </div>
          </NavRow>
          <NavRow icon={BriefcaseIcon} label="Opportunités" onClick={() => go("opportunities")} />
          <NavRow icon={TargetIcon} label="Missions" onClick={() => go("missions")}>
            <span className="pill">{missionsInProgress} en cours</span>
          </NavRow>
          {missionsInProgress > 0 && (
            <div style={{ padding: "0 14px" }}>
              <div className="progress-track">
                <div className="progress-fill" style={{ width: `${Math.round(missionsProgressFraction * 100)}%` }} />
              </div>
            </div>
          )}
          <NavRow icon={CodeIcon} label="Codeur · Atelier" onClick={() => go("studio")} />
          {canManageOrg && <NavRow icon={SettingsIcon} label="Paramètres" onClick={() => go("settings")} />}
        </nav>

        <button
          onClick={() => {
            onNewConversation();
            onClose();
          }}
          className="btn btn-primary"
          style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 8 }}
        >
          <PlusIcon size={16} />
          Créer une mission
        </button>

        {latestMission && (
          <div>
            <div style={{ fontSize: 12, color: "var(--text-faint)", marginBottom: 8, fontWeight: 500 }}>
              Dernières missions
            </div>
            <button onClick={() => go("missions")} className="card" style={{ textAlign: "left", width: "100%" }}>
              <div style={{ fontSize: 13, fontWeight: 500, marginBottom: 4 }}>{latestMission.title}</div>
              <div style={{ fontSize: 11.5, color: "var(--accent-strong)" }}>
                {STATUS_LABEL[latestMission.status] || latestMission.status}
              </div>
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

function NavRow({
  icon: Icon,
  label,
  onClick,
  children,
}: {
  icon: typeof ChatIcon;
  label: string;
  onClick: () => void;
  children?: React.ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        gap: 10,
        border: 0,
        background: "transparent",
        color: "var(--text)",
        borderRadius: 10,
        padding: "11px 14px",
        fontSize: 14,
      }}
    >
      <span style={{ display: "flex", alignItems: "center", gap: 10 }}>
        <Icon size={17} style={{ color: "var(--text-muted)" }} />
        {label}
      </span>
      {children}
    </button>
  );
}
