"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "@/app/providers";
import { api, ApiError } from "@/lib/api";
import type { Conversation, Member, Mission, MissionStatus, Organization } from "@/lib/types";
import { Drawer, DrawerView } from "./Drawer";
import { TopBar } from "./TopBar";
import { HomeScreen } from "./HomeScreen";
import { ConversationsList } from "./ConversationsList";
import { ChatPanel } from "./ChatPanel";
import { ApprovalsPanel } from "./ApprovalsPanel";
import { MembersPanel } from "./MembersPanel";
import { MissionsPanel } from "./MissionsPanel";
import { OpportunitiesPanel } from "./OpportunitiesPanel";
import { SettingsPanel } from "./SettingsPanel";
import { DevelopmentStudio } from "./DevelopmentStudio";
import { SpeakerIcon } from "./icons/Icons";
import { displayConversationTitle } from "@/lib/conversation-title";

type View = DrawerView | "chat";

const TERMINAL: MissionStatus[] = ["completed", "failed", "cancelled"];
const MISSION_LABEL: Record<MissionStatus, string> = {
  queued: "En file",
  running: "En cours",
  waiting_approval: "Attend une validation",
  completed: "Terminée",
  failed: "Échouée",
  cancelled: "Annulée",
  paused: "Interrompue — reprise possible",
};

export function AppShell({ org: initialOrg }: { org: Organization }) {
  const { session } = useAuth();
  const [org, setOrg] = useState(initialOrg);
  const [initialMessage, setInitialMessage] = useState<{ conversationId: string; content: string; files: File[] } | null>(null);
  const canManageOrg = org.role === "owner" || org.role === "admin";

  const [view, setView] = useState<View>("chat");
  const [navigationReady, setNavigationReady] = useState(false);
  const touchStart = useRef<{ x: number; y: number } | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [selectedConversation, setSelectedConversation] = useState<Conversation | null>(null);
  const [chatMissionStatus, setChatMissionStatus] = useState<MissionStatus | null>(null);

  const [me, setMe] = useState<{ email: string | null } | null>(null);
  const displayName = String(session?.user.user_metadata?.full_name || me?.email?.split("@")[0] || "là").trim();
  const [conversations, setConversations] = useState<Conversation[] | null>(null);
  const [missions, setMissions] = useState<Mission[] | null>(null);
  const [members, setMembers] = useState<Member[] | null>(null);
  const [pendingCount, setPendingCount] = useState(0);
  const [actionError, setActionError] = useState<string | null>(null);
  const [deletingConversation, setDeletingConversation] = useState(false);

  const refreshMissions = useCallback(async () => {
    try {
      setMissions(await api.listMissions(org.id));
    } catch {
      /* silencieux : la pastille retombe à 0, l'onglet Missions affichera l'erreur */
    }
  }, [org.id]);

  const refreshMembers = useCallback(async () => {
    try {
      setMembers(await api.listMembers(org.id));
    } catch {
      /* idem */
    }
  }, [org.id]);

  useEffect(() => {
    api.me().then(setMe).catch(() => setMe(null));
    api
      .listApprovals(org.id, "pending")
      .then((list) => setPendingCount(list.length))
      .catch(() => {});
    refreshMissions();
    refreshMembers();
  }, [org.id, refreshMissions, refreshMembers]);

  // À l'entrée dans une organisation, on ouvre directement le dernier fil.
  // Une première conversation est créée automatiquement pour les nouveaux espaces.
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const list = await api.listConversations(org.id);
        if (!active) return;
        setConversations(list);
        const savedNavigation = window.sessionStorage.getItem(`harmonia.navigation.${org.id}`);
        let savedState: { view?: View; conversationId?: string } = {};
        try { savedState = savedNavigation ? JSON.parse(savedNavigation) : {}; } catch { /* état local invalide : retour au fil récent */ }
        const conversation = list.find((item) => item.id === savedState.conversationId) || list[0] || await api.createConversation(org.id);
        if (!active) return;
        if (list.length === 0) setConversations([conversation]);
        setSelectedConversation(conversation);
        const validViews: View[] = ["home", "conversations", "chat", "approvals", "members", "missions", "opportunities", "studio", "settings"];
        setView(validViews.includes(savedState.view as View) ? savedState.view as View : "chat");
        setNavigationReady(true);
      } catch (err) {
        if (active) setActionError(err instanceof ApiError ? err.message : "Impossible d'ouvrir votre conversation.");
      }
    })();
    return () => { active = false; };
  }, [org.id]);

  useEffect(() => {
    if (!navigationReady) return;
    window.sessionStorage.setItem(`harmonia.navigation.${org.id}`, JSON.stringify({
      view,
      conversationId: selectedConversation?.id || null,
    }));
  }, [navigationReady, org.id, view, selectedConversation?.id]);

  function handleTouchStart(event: React.TouchEvent<HTMLDivElement>) {
    const touch = event.touches[0];
    if (!touch) return;
    touchStart.current = { x: touch.clientX, y: touch.clientY };
  }

  function handleTouchEnd(event: React.TouchEvent<HTMLDivElement>) {
    const start = touchStart.current;
    touchStart.current = null;
    const touch = event.changedTouches[0];
    if (!start || !touch) return;
    const deltaX = touch.clientX - start.x;
    const deltaY = Math.abs(touch.clientY - start.y);
    // Geste de retour depuis le bord gauche, sans interférer avec le défilement vertical.
    if (start.x > 34 || deltaX < 90 || deltaY > 70) return;
    if (view === "chat") goBack();
    else if (view !== "home") setView("home");
  }

  function openConversation(conversation: Conversation, firstMessage?: { content: string; files: File[] }) {
    setInitialMessage(firstMessage ? { conversationId: conversation.id, ...firstMessage } : null);
    setSelectedConversation(conversation);
    setChatMissionStatus(null);
    setView("chat");
  }

  async function startConversation(firstMessage?: string, files: File[] = []): Promise<boolean> {
    setActionError(null);
    const content = firstMessage?.trim() || (files.length ? "Analyse les documents joints et présente les éléments importants." : "");
    const title = content || undefined;
    let conv: Conversation;
    try {
      conv = await api.createConversation(org.id, title ? title.slice(0, 48) : undefined);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "La conversation n'a pas pu être créée.");
      return false;
    }
    setConversations((prev) => [conv, ...(prev || [])]);
    if (content || files.length) {
      try {
        await api.postMessage(org.id, conv.id, content, files);
        refreshMissions();
      } catch (err) {
        // Une réponse réseau peut être perdue après le commit : vérifier avant de demander un nouvel envoi.
        try {
          const saved = await api.listMessages(org.id, conv.id);
          if (saved.some((message) => message.role === "user" && message.content === content)) {
            openConversation(conv);
            return true;
          }
        } catch {
          // Le message n'est pas vérifiable ; garder le brouillon dans l'écran d'accueil.
        }
        setActionError(err instanceof ApiError ? err.message : "Le premier message n'a pas pu être envoyé. Vos fichiers sont conservés.");
        return false;
      }
    }
    openConversation(conv);
    return true;
  }

  async function deleteConversation(conversation: Conversation) {
    if (deletingConversation) return;
    const confirmed = window.confirm(`Supprimer définitivement « ${conversation.title} » et son historique ?`);
    if (!confirmed) return;
    setDeletingConversation(true);
    setActionError(null);
    try {
      await api.deleteConversation(org.id, conversation.id);
      const remaining = (conversations || []).filter((item) => item.id !== conversation.id);
      setConversations(remaining);
      if (selectedConversation?.id === conversation.id) {
        const next = remaining[0] || await api.createConversation(org.id);
        if (!remaining.length) setConversations([next]);
        setSelectedConversation(next);
        setView("chat");
      }
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Suppression impossible.");
    } finally {
      setDeletingConversation(false);
    }
  }

  function goBack() {
    if (view === "chat") {
      setView("conversations");
      refreshMissions();
    } else {
      setView("home");
    }
  }

  const activeMembers = (members || []).filter((m) => m.status === "active");
  const memberInitials = activeMembers.map((m) => m.email.trim()[0]?.toUpperCase() || "?");
  const inProgressMissions = (missions || []).filter((m) => !TERMINAL.includes(m.status));
  const missionsProgressFraction =
    (missions || []).length === 0 ? 0 : (missions || []).filter((m) => m.status === "completed").length / missions!.length;
  const latestMission = (missions || [])[0] || null;

  const topBarProps = (() => {
    switch (view) {
      case "home":
        return {
          mode: "menu" as const,
          onAction: () => setDrawerOpen(true),
          title: "HARMONIA",
          subtitle: "ATLAS • Assistant IA",
          rightSlot: (
            <button className="btn-ghost" disabled title="Bientôt disponible" style={{ padding: 8, borderRadius: "50%", color: "var(--text-faint)" }}>
              <SpeakerIcon size={17} />
            </button>
          ),
        };
      case "conversations":
        return { mode: "back" as const, onAction: goBack, title: "Conversations" };
      case "chat":
        return {
          mode: "back" as const,
          onAction: goBack,
          title: displayConversationTitle(selectedConversation?.title),
          subtitle: "ATLAS • Assistant IA",
          statusLabel: chatMissionStatus ? MISSION_LABEL[chatMissionStatus] : undefined,
        };
      case "approvals":
        return { mode: "back" as const, onAction: goBack, title: "Validations" };
      case "members":
        return { mode: "back" as const, onAction: goBack, title: "Membres" };
      case "missions":
        return { mode: "back" as const, onAction: goBack, title: "Missions" };
      case "opportunities":
        return { mode: "back" as const, onAction: goBack, title: "Opportunités" };
      case "studio":
        return { mode: "back" as const, onAction: goBack, title: "Codeur", subtitle: "Atelier de développement" };
      case "settings":
        return { mode: "back" as const, onAction: goBack, title: "Paramètres" };
    }
  })();

  return (
    <div onTouchStart={handleTouchStart} onTouchEnd={handleTouchEnd} className="harmonia-app-layout" style={{ position: "fixed", inset: 0, width: "100%", height: "100dvh", display: "flex", flexDirection: "row", minHeight: 0, overflow: "hidden", overscrollBehavior: "none", touchAction: "pan-y" }}>
      <aside className="desktop-nav" aria-label="Navigation principale">
        <div className="desktop-nav-brand"><img src="/brand/harmonia-mark.webp" alt="" /><span>HARMONIA<small>ATLAS • Intelligence in Harmony</small></span></div>
        <div className="desktop-nav-user">{displayName}<small>{org.name}</small></div>
        {[{id:"home",label:"Tableau de bord"},{id:"conversations",label:"Conversations"},{id:"approvals",label:"Validations"},{id:"members",label:"Membres"},{id:"missions",label:"Missions"},{id:"opportunities",label:"Opportunités"},{id:"studio",label:"Atelier de code"},{id:"settings",label:"Paramètres"}].map((item) => <button key={item.id} type="button" className={view === item.id ? "active" : ""} onClick={() => setView(item.id as View)}>{item.label}</button>)}
        <button type="button" className="desktop-nav-new" onClick={() => startConversation()}>＋ Nouvelle conversation</button>
      </aside>
      <div className="workspace-center">
      <TopBar {...topBarProps} />

      <main style={{ flex: 1, minHeight: 0, overflow: "hidden", position: "relative" }}>
        {actionError && <div style={{ padding: "12px 16px 0" }}><div className="error-banner" role="alert">{actionError}</div></div>}
        {view === "home" && (
          <HomeScreen
            displayName={displayName}
            onStartConversation={startConversation}
            onNavigate={(v) => setView(v)}
          />
        )}
        {view === "conversations" && (
          <ConversationsList conversations={conversations} onSelect={openConversation} onDelete={deleteConversation} />
        )}
        {view === "chat" && (selectedConversation ? (
          <ChatPanel
            orgId={org.id}
            conversation={selectedConversation}
            displayName={displayName}
            initialMessage={initialMessage?.conversationId === selectedConversation.id ? initialMessage : null}
            onInitialMessageConsumed={() => setInitialMessage(null)}
            onApprovalsPending={setPendingCount}
            onMissionChange={(m) => setChatMissionStatus(m?.status ?? null)}
          />
        ) : (
          <div style={{ height: "100%", display: "grid", placeItems: "center", color: "var(--text-muted)" }}>
            Préparation de votre espace de conversation…
          </div>
        ))}
        {view === "approvals" && <ApprovalsPanel orgId={org.id} onCountChange={setPendingCount} />}
        {view === "members" && <MembersPanel orgId={org.id} />}
        {view === "missions" && <MissionsPanel orgId={org.id} onMissionArchived={refreshMissions} />}
        {view === "opportunities" && <OpportunitiesPanel />}
        {view === "studio" && <DevelopmentStudio orgId={org.id} canCommit={org.role === "owner" || org.role === "admin" || org.role === "approver"} />}
        {view === "settings" && canManageOrg && (
          <SettingsPanel org={org} onOrgRenamed={(name) => setOrg((prev) => ({ ...prev, name }))} />
        )}
      </main>
      </div>
      <aside className="desktop-work-preview" aria-label="Aperçu du travail">
        <div className="desktop-preview-heading">Aperçu du travail</div>
        <div className="desktop-preview-card"><span className="desktop-preview-kicker">ATLAS • EN DIRECT</span><strong>{selectedConversation?.title || "Espace de travail"}</strong><p>{chatMissionStatus ? MISSION_LABEL[chatMissionStatus] : latestMission ? latestMission.title : "Les missions, résultats et fichiers traités apparaîtront ici."}</p>{latestMission && <div className="desktop-preview-status"><span style={{ width: `${latestMission.status === "completed" ? 100 : latestMission.status === "running" ? 58 : 18}%` }} /></div>}</div>
        <div className="desktop-preview-card"><strong>Activité récente</strong><p>{inProgressMissions.length ? `${inProgressMissions.length} mission(s) en cours` : "Aucune tâche en cours"}</p></div>
        <div className="desktop-preview-card"><strong>Validations</strong><p>{pendingCount} en attente</p></div>
      </aside>
      <Drawer
        org={org}
        me={me}
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        onNavigate={(v) => setView(v)}
        onNewConversation={() => startConversation()}
        conversationCount={(conversations || []).length}
        pendingApprovalsCount={pendingCount}
        activeMembersCount={activeMembers.length}
        memberInitials={memberInitials}
        missionsInProgress={inProgressMissions.length}
        missionsProgressFraction={missionsProgressFraction}
        latestMission={latestMission}
        canManageOrg={canManageOrg}
      />
    </div>
  );
}
