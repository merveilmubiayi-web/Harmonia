"use client";

import { useEffect, useRef, useState } from "react";
import { api, ApiError, type AIModelOption } from "@/lib/api";
import type { AgentActivity, ChatMessage, Conversation, Mission, MissionStatus, Task } from "@/lib/types";
import { MessageInputBar } from "./MessageInputBar";
import { ModelPicker } from "./ModelPicker";
import { MarkdownContent } from "./MarkdownContent";
import { supabase } from "@/lib/supabase";

interface ChatPanelProps {
  orgId: string;
  conversation: Conversation;
  displayName: string;
  initialMessage?: { content: string; files: File[] } | null;
  onInitialMessageConsumed?: () => void;
  onApprovalsPending: (count: number) => void;
  onMissionChange?: (mission: { status: MissionStatus } | null) => void;
}

export type DisplayMessage = ChatMessage | { id: string; role: "assistant"; agent_key: string; content: string; created_at: string; local: true; my_rating?: 1 | -1 | null; attachments?: ChatMessage["attachments"] };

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
  paused: "Interrompue — reprise possible",
};

const MISSION_STALE_AFTER_MS = 60 * 60 * 1000;

function isStaleRunningMission(mission: Mission): boolean {
  const updatedAt = Date.parse(mission.updated_at);
  return mission.status === "running" && Number.isFinite(updatedAt) && Date.now() - updatedAt > MISSION_STALE_AFTER_MS;
}

const TASK_PROGRESS: Record<Task["status"], number> = {
  queued: 6,
  running: 50,
  waiting_approval: 75,
  completed: 100,
  failed: 100,
  cancelled: 100,
  paused: 6,
};

export function ChatPanel({ orgId, conversation, displayName, initialMessage, onInitialMessageConsumed, onApprovalsPending, onMissionChange }: ChatPanelProps) {
  const [messages, setMessages] = useState<DisplayMessage[] | null>(null);
  const [missionView, setMissionView] = useState<MissionView | null>(null);
  const [input, setInput] = useState("");
  const [aiModels, setAiModels] = useState<AIModelOption[]>([]);
  const [selectedModel, setSelectedModel] = useState("");
  const [reasoningEffort, setReasoningEffort] = useState("medium");
  const [modelsLoading, setModelsLoading] = useState(false);
  const [modelsError, setModelsError] = useState<string | null>(null);
  const [modelPickerOpen, setModelPickerOpen] = useState(false);
  const [upgradeInfoOpen, setUpgradeInfoOpen] = useState(false);
  const [sending, setSending] = useState(false);
  const [decidingApprovalId, setDecidingApprovalId] = useState<string | null>(null);
  const [cancellingMission, setCancellingMission] = useState(false);
  const [resumingMission, setResumingMission] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [messagePendingDelete, setMessagePendingDelete] = useState<DisplayMessage | null>(null);
  const [deletingMessage, setDeletingMessage] = useState(false);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const shouldAutoScrollRef = useRef(true);
  const initialMessageHandled = useRef(false);
  const callbacksRef = useRef({ onApprovalsPending, onMissionChange });

  useEffect(() => {
    let active = true;
    setModelsLoading(true);
    api.listAIModels().then((items) => {
      if (active) {
        setAiModels(items);
        setModelsError(null);
      }
    }).catch((err) => {
      if (!active) return;
      setAiModels([]);
      setModelsError(err instanceof ApiError ? err.message : "Impossible de charger le catalogue IA. Vérifiez la connexion au backend.");
    }).finally(() => { if (active) setModelsLoading(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    callbacksRef.current = { onApprovalsPending, onMissionChange };
  }, [onApprovalsPending, onMissionChange]);

  useEffect(() => {
    let active = true;
    setMessages(null);
    setMissionView(null);
    setError(null);
    initialMessageHandled.current = false;
    onMissionChange?.(null);

    api
      .listMessages(orgId, conversation.id)
      .then((list) => {
        if (!active) return;
        setMessages(list);
        if (list.length === 0 && initialMessage?.content?.trim() && !initialMessageHandled.current) {
          initialMessageHandled.current = true;
          void handleSend(initialMessage.files || [], initialMessage.content).catch(() => {});
          onInitialMessageConsumed?.();
        }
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

  // Les changements de messages, missions et tâches sont diffusés par Supabase Realtime.
  // Les lectures REST servent à récupérer les objets complets après chaque événement.
  useEffect(() => {
    let active = true;
    const refreshLiveState = async (refreshMessages = false) => {
      try {
        if (refreshMessages) {
          const persistedMessages = await api.listMessages(orgId, conversation.id);
          if (!active) return;
          setMessages((previous) => {
            const pendingLocal = (previous || []).filter(
              (message) =>
                message.id.startsWith("local-") &&
                !persistedMessages.some((saved) => saved.role === message.role && saved.content === message.content)
            );
            return [...persistedMessages, ...pendingLocal];
          });
        }
        const missions = await api.listMissions(orgId);
        if (!active) return;
        const currentMission = missions.find((mission) => mission.conversation_id === conversation.id);
        if (!currentMission) return;
        const detail = await api.getMission(orgId, currentMission.id);
        if (!active) return;
        setMissionView({
          mission: detail.mission,
          tasks: detail.tasks,
          pendingApprovalIds: detail.pending_approvals.map((approval) => approval.id),
        });
        callbacksRef.current.onMissionChange?.({ status: detail.mission.status });
        callbacksRef.current.onApprovalsPending(detail.pending_approvals.length);
      } catch {
        // Une lecture temporairement indisponible ne doit pas interrompre la conversation.
      }
    };

    // Realtime peut être désactivé ou retardé selon la publication Supabase.
    // Le polling REST garantit que les statuts finaux restent visibles même sans événement.
    const poll = window.setInterval(() => void refreshLiveState(false), 5000);

    const channel = supabase
      .channel(`harmonia-chat-${orgId}-${conversation.id}`)
      .on("postgres_changes", {
        event: "*",
        schema: "public",
        table: "messages",
        filter: `conversation_id=eq.${conversation.id}`,
      }, (payload) => {
        // Une mise à jour de message correspond notamment à un like/dislike.
        // Ne recharge pas tout l'historique dans ce cas : cela faisait clignoter le fil.
        if (payload.eventType === "INSERT" || payload.eventType === "DELETE") void refreshLiveState(true);
      })
      .on("postgres_changes", {
        event: "*",
        schema: "public",
        table: "missions",
        filter: `organization_id=eq.${orgId}`,
      }, () => void refreshLiveState(false))
      .on("postgres_changes", {
        event: "*",
        schema: "public",
        table: "tasks",
        filter: `organization_id=eq.${orgId}`,
      }, () => void refreshLiveState(false))
      .subscribe();

    return () => {
      active = false;
      window.clearInterval(poll);
      void supabase.removeChannel(channel);
    };
  }, [orgId, conversation.id]);

  useEffect(() => {
    // Follow new content only while the reader is already at the bottom.
    // This prevents Realtime/polling updates from pulling someone away from older messages.
    const container = scrollContainerRef.current;
    if (!container || !shouldAutoScrollRef.current) return;
    container.scrollTo({ top: container.scrollHeight, behavior: "smooth" });
  }, [messages, sending, missionView]);

  async function handleSend(files: File[] = [], overrideContent?: string) {
    const content = overrideContent?.trim() || input.trim() || (files.length ? "Analyse les documents joints et présente les éléments importants." : "");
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
      const result = await api.postMessage(orgId, conversation.id, content, files, selectedModel ? { modelId: selectedModel, reasoningEffort } : undefined);
      if (result.mission) {
        setMissionView({
          mission: result.mission,
          tasks: result.tasks,
          pendingApprovalIds: result.pending_approvals.map((a) => a.id),
        });
        onMissionChange?.({ status: result.mission.status });
      } else {
        // Une conversation ordinaire n'a ni mission ni panneau de progression.
        setMissionView(null);
        onMissionChange?.(null);
      }
      onApprovalsPending(result.pending_approvals.length);

      // Affiche immédiatement la réponse d'Atlas, qu'elle vienne d'une conversation
      // simple ou de la synthèse d'une mission.
      if (result.message?.trim()) {
        setMessages((previous) => [
          ...(previous || []).filter((message) => message.agent_key !== "atlas" || !message.id.startsWith("local-atlas-")),
          {
            id: `local-atlas-${result.mission?.id || Date.now()}`,
            role: "assistant",
            agent_key: "atlas",
            content: result.message,
            created_at: new Date().toISOString(),
            local: true,
          },
        ]);
      }
      try {
        const refreshedMessages = await api.listMessages(orgId, conversation.id);
        setMessages(refreshedMessages);
      } catch {
        // La réponse d'ATLAS reste visible même si le rafraîchissement de l'historique échoue.
      }
    } catch (err) {
      setMessages((prev) => (prev || []).filter((message) => message.id !== optimisticUser.id));
      setInput((current) => current.trim() ? current : content);
      setError(err instanceof ApiError ? err.message : "Envoi impossible. Vos fichiers sont conservés, vous pouvez réessayer.");
      throw err;
    } finally {
      setSending(false);
    }
  }

  async function cancelCurrentMission() {
    if (cancellingMission) return;
    setCancellingMission(true);
    setError(null);
    try {
      // La mission peut être créée côté serveur avant que le POST du message soit terminé.
      const latest = missionView?.mission || (await api.listMissions(orgId)).find((item) => item.conversation_id === conversation.id);
      if (!latest?.id) throw new ApiError(409, "La mission est encore en cours d'initialisation. Réessayez dans un instant.");
      if (!["running", "queued", "waiting_approval"].includes(latest.status)) {
        throw new ApiError(409, "Cette mission ne peut plus être interrompue.");
      }
      await api.cancelMission(orgId, latest.id);
      const detail = await api.getMission(orgId, latest.id);
      setMissionView({
        mission: detail.mission,
        tasks: detail.tasks,
        pendingApprovalIds: detail.pending_approvals.map((approval) => approval.id),
      });
      onMissionChange?.({ status: "paused" });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible d’interrompre la mission.");
    } finally {
      setCancellingMission(false);
    }
  }

  async function resumeCurrentMission() {
    if (resumingMission || !missionView) return;
    const canResume = missionView.mission.status === "paused" || isStaleRunningMission(missionView.mission);
    if (!canResume) return;
    setResumingMission(true);
    setError(null);
    try {
      const result = await api.resumeMission(orgId, missionView.mission.id);
      setMissionView({
        mission: result.mission,
        tasks: result.tasks,
        pendingApprovalIds: result.pending_approvals.map((approval) => approval.id),
      });
      onMissionChange?.({ status: result.mission.status });
      onApprovalsPending(result.pending_approvals.length);
      if (result.message?.trim()) {
        setMessages((previous) => [
          ...(previous || []),
          {
            id: `local-${Date.now()}-resume`,
            role: "assistant",
            agent_key: "atlas",
            content: result.message,
            created_at: new Date().toISOString(),
            local: true,
          },
        ]);
      }
      const refreshed = await api.listMessages(orgId, conversation.id);
      setMessages(refreshed);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible de reprendre la mission.");
      // Après une interruption, une étape peut encore être en train de se terminer.
      try {
        const detail = await api.getMission(orgId, missionView.mission.id);
        setMissionView({
          mission: detail.mission,
          tasks: detail.tasks,
          pendingApprovalIds: detail.pending_approvals.map((approval) => approval.id),
        });
      } catch {
        // Conserver le dernier état connu.
      }
    } finally {
      setResumingMission(false);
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
        ref={scrollContainerRef}
        className="scrollbar-thin"
        onScroll={(event) => {
          const element = event.currentTarget;
          const distanceFromBottom = element.scrollHeight - element.scrollTop - element.clientHeight;
          shouldAutoScrollRef.current = distanceFromBottom <= 120;
        }}
        style={{ flex: 1, minHeight: 0, overflowY: "auto", overscrollBehaviorY: "contain", padding: "20px", display: "flex", flexDirection: "column", gap: 14 }}
      >
        {messages === null ? (
          <p style={{ color: "var(--text-muted)" }}>Chargement de la conversation…</p>
        ) : messages.length === 0 ? (
          <div style={{ maxWidth: 620, margin: "auto", textAlign: "center", padding: "48px 20px" }}>
            <h1 style={{ fontFamily: "Georgia, serif", fontSize: "clamp(30px,5vw,44px)", letterSpacing: "-.04em", fontWeight: 600, margin: "0 0 46px" }}>Allez, on repart, {displayName} !</h1>
            <div style={{ display: "inline-flex", alignItems: "center", gap: 8, borderRadius: 999, padding: "12px 20px", background: "var(--bg-raised)", color: "var(--text-muted)", fontSize: 14, fontWeight: 600 }}><span>Forfait Free</span><span style={{ opacity: .5 }}>·</span><button type="button" onClick={() => setUpgradeInfoOpen(true)} style={{ border: 0, background: "transparent", padding: 0, color: "var(--text)", fontWeight: 700 }}>Mettre à niveau</button></div>
          </div>
        ) : (
          messages.map((m) => <MessageBubble key={m.id} message={m} onDelete={() => setMessagePendingDelete(m)} onRate={async (rating) => { try { await api.rateMessage(orgId, conversation.id, m.id, rating); } catch (err) { setError(err instanceof ApiError ? err.message : "Évaluation impossible."); } }} />)
        )}

        {missionView && (
          <MissionCard
            view={missionView}
            decidingApprovalId={decidingApprovalId}
            cancellingMission={cancellingMission}
            resumingMission={resumingMission}
            onDecide={decide}
            onCancel={cancelCurrentMission}
            onResume={resumeCurrentMission}
          />
        )}

        {sending && missionView?.mission.status === "paused" && (
          <p style={{ color: "var(--text-muted)", fontSize: 13.5 }}>Interruption demandée. L’étape en cours termine proprement avant la reprise.</p>
        )}
        {sending && missionView?.mission.status !== "cancelled" && (
          <p style={{ color: "var(--text-muted)", fontSize: 13.5 }}>ATLAS coordonne les agents…</p>
        )}
      </div>

      {error && (
        <div style={{ padding: "0 20px 10px" }}>
          <div className="error-banner">{error}</div>
        </div>
      )}


      {messagePendingDelete && (
        <div role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !deletingMessage) setMessagePendingDelete(null); }}
          style={{ position: "fixed", inset: 0, zIndex: 1000, display: "grid", placeItems: "center", padding: 20, background: "rgba(0,0,0,.48)", backdropFilter: "blur(4px)" }}>
          <section role="alertdialog" aria-modal="true" aria-labelledby="delete-message-title" aria-describedby="delete-message-description"
            style={{ width: "min(100%, 390px)", padding: 22, borderRadius: 18, background: "var(--bg-raised)", border: "1px solid var(--border)", boxShadow: "0 22px 70px rgba(0,0,0,.28)" }}>
            <h3 id="delete-message-title" style={{ margin: "0 0 9px", fontSize: 17 }}>Supprimer ce message ?</h3>
            <p id="delete-message-description" style={{ margin: "0 0 20px", color: "var(--text-muted)", fontSize: 13.5, lineHeight: 1.55 }}>
              Voulez-vous vraiment supprimer ce message ? Cette action est définitive.
            </p>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 9 }}>
              <button type="button" className="btn" disabled={deletingMessage} onClick={() => setMessagePendingDelete(null)}>Annuler</button>
              <button type="button" className="btn" disabled={deletingMessage} onClick={async () => {
                if (!messagePendingDelete) return;
                setDeletingMessage(true);
                try {
                  const deleted = await api.deleteMessage(orgId, conversation.id, messagePendingDelete.id);
                  if (deleted.attachment_paths.length) await supabase.storage.from("harmonia-attachments").remove(deleted.attachment_paths);
                  setMessages((prev) => (prev || []).filter((item) => item.id !== messagePendingDelete.id));
                  setMessagePendingDelete(null);
                } catch (err) {
                  setError(err instanceof ApiError ? err.message : "Suppression impossible.");
                } finally {
                  setDeletingMessage(false);
                }
              }} style={{ borderColor: "var(--danger)", background: "var(--danger)", color: "#fff" }}>
                {deletingMessage ? "Suppression…" : "Supprimer"}
              </button>
            </div>
          </section>
        </div>
      )}
            <div style={{ padding: "0 20px 20px" }}>
        <MessageInputBar value={input} onChange={setInput} onSubmit={handleSend} disabled={sending} sending={sending} onStop={cancelCurrentMission} stopDisabled={cancellingMission} modelLabel={selectedModel ? (aiModels.find((model) => model.id === selectedModel)?.name || selectedModel) : "Automatique"} onOpenModels={() => setModelPickerOpen(true)} />
      </div>
    {modelPickerOpen && <ModelPicker models={aiModels} loading={modelsLoading} error={modelsError} selectedModel={selectedModel} effort={reasoningEffort} onSelectModel={(id) => { setSelectedModel(id); setModelPickerOpen(false); }} onSelectEffort={setReasoningEffort} onClose={() => setModelPickerOpen(false)} />}
    {upgradeInfoOpen && <div role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setUpgradeInfoOpen(false); }} style={{ position: "fixed", inset: 0, zIndex: 1201, display: "grid", placeItems: "center", padding: 20, background: "rgba(0,0,0,.58)" }}><section role="dialog" aria-modal="true" aria-labelledby="upgrade-title" style={{ width: "min(100%, 390px)", padding: 22, borderRadius: 18, background: "var(--bg-raised)", border: "1px solid var(--border)" }}><h2 id="upgrade-title" style={{ margin: "0 0 10px", fontSize: 19 }}>Offres Harmonia</h2><p style={{ color: "var(--text-muted)", fontSize: 13.5, lineHeight: 1.6 }}>La gestion des abonnements et des paiements n’est pas encore activée. Vous pouvez déjà choisir les modèles disponibles dans le catalogue, selon le crédit configuré sur le compte IA de Harmonia.</p><button type="button" onClick={() => setUpgradeInfoOpen(false)} style={{ width: "100%", marginTop: 12, padding: 12, border: 0, borderRadius: 12, background: "var(--bg-sunken)", color: "var(--text)", fontWeight: 650 }}>Compris</button></section></div>}
    </div>
  );
}

export function MessageBubble({ message, onDelete, onRate }: { message: DisplayMessage; onDelete: () => void; onRate: (rating: 1 | -1) => void }) {
  const [rating, setRating] = useState<1 | -1 | null>(message.my_rating === 1 || message.my_rating === -1 ? message.my_rating : null);
  const [shareState, setShareState] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const pressTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const longPressed = useRef(false);
  useEffect(() => () => { if (typeof window !== "undefined" && window.speechSynthesis) window.speechSynthesis.cancel(); }, []);
  function toggleSpeech() {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) { setShareState("Lecture vocale non prise en charge par ce navigateur"); return; }
    if (speaking) { window.speechSynthesis.cancel(); setSpeaking(false); return; }
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(message.content);
    utterance.lang = "fr-FR"; utterance.rate = 1;
    utterance.onend = () => setSpeaking(false); utterance.onerror = () => setSpeaking(false);
    setSpeaking(true); window.speechSynthesis.speak(utterance);
  }
  async function shareAnswer() {
    try {
      if (navigator.share) await navigator.share({ title: "Réponse de Harmonia", text: message.content });
      else if (navigator.clipboard?.writeText) { await navigator.clipboard.writeText(message.content); setShareState("Copié"); }
      else setShareState("Partage indisponible");
    } catch (error) { if (error instanceof Error && error.name !== "AbortError") setShareState("Partage impossible"); }
  }
  async function copyMessage() {
    try { await navigator.clipboard.writeText(message.content); setShareState("Copié"); }
    catch { setShareState("Copie indisponible"); }
    setMenuOpen(false);
  }
  function startLongPress() {
    longPressed.current = false;
    if (pressTimer.current) clearTimeout(pressTimer.current);
    pressTimer.current = setTimeout(() => { longPressed.current = true; setMenuOpen(true); }, 520);
  }
  function endLongPress() { if (pressTimer.current) clearTimeout(pressTimer.current); pressTimer.current = null; }
  const isUser = message.role === "user";
  return (
    <div onPointerDown={startLongPress} onPointerUp={endLongPress} onPointerLeave={endLongPress} onPointerCancel={endLongPress}
      onContextMenu={(event) => { event.preventDefault(); setMenuOpen(true); }}
      onClick={() => { if (longPressed.current) longPressed.current = false; }}
      className={isUser ? "chat-message user-message" : "chat-message assistant-message"} style={{ position: "relative", alignSelf: isUser ? "flex-end" : "stretch", width: isUser ? "fit-content" : "100%", maxWidth: isUser ? "min(82%, 680px)" : "100%", minWidth: 0, background: isUser ? "var(--bg-raised)" : "transparent", border: isUser ? "1px solid var(--border)" : "0", borderRadius: isUser ? "16px 16px 4px 16px" : 0, padding: isUser ? "11px 15px" : "13px 0 18px", boxSizing: "border-box" }}>
      {!isUser && <div className="brand-wordmark" style={{ fontSize: 10, color: "var(--accent-strong)", marginBottom: 6 }}><span className="brand-mark" style={{ width: 12, height: 12, borderRadius: 4 }} /> ATLAS</div>}
      <div className={isUser ? "message-body user-message-body" : "message-body assistant-message-body"}><MarkdownContent content={message.content} showSources={!isUser} /></div>
      <div className="message-actions" style={{ display: "flex", alignItems: "center", gap: 9, marginTop: 13, paddingTop: 8, opacity: 0.82 }}>
        {!isUser && <button type="button" onClick={(event) => { event.preventDefault(); event.stopPropagation(); toggleSpeech(); }} aria-label={speaking ? "Arrêter la lecture" : "Écouter la réponse"} title={speaking ? "Arrêter la lecture" : "Écouter la réponse"} className="btn-ghost" style={{ border: 0, padding: "3px 4px", color: speaking ? "var(--accent-strong)" : "var(--text-faint)" }}>{speaking ? "■" : "🔊"}</button>}
        {!isUser && !message.id.startsWith("local-") && <>
          <button type="button" onClick={(event) => { event.preventDefault(); event.stopPropagation(); void shareAnswer(); }} aria-label="Partager la réponse" title="Partager" className="btn-ghost" style={{ border: 0, padding: "3px 4px", display: "inline-flex", alignItems: "center" }}>↗</button>
          <button type="button" onClick={(event) => { event.preventDefault(); event.stopPropagation(); setRating(1); onRate(1); }} aria-label="Réponse utile" aria-pressed={rating === 1} title="Utile" className="btn-ghost" style={{ border: 0, padding: "2px 4px", fontSize: 11, opacity: rating === 1 ? 1 : 0.65 }}>👍</button>
          <button type="button" onClick={(event) => { event.preventDefault(); event.stopPropagation(); setRating(-1); onRate(-1); }} aria-label="Réponse à améliorer" aria-pressed={rating === -1} title="À améliorer" className="btn-ghost" style={{ border: 0, padding: "2px 4px", fontSize: 11, opacity: rating === -1 ? 1 : 0.65 }}>👎</button>
          {shareState && <span style={{ fontSize: 10, color: "var(--text-faint)" }}>{shareState}</span>}
        </>}
        {!message.id.startsWith("local-") && <button type="button" onClick={(event) => { event.stopPropagation(); setMenuOpen(true); }} className="btn-ghost" title="Actions du message" aria-label="Actions du message" style={{ border: 0, padding: "2px 4px", fontSize: 15, color: "var(--text-faint)" }}>⋯</button>}
      </div>
      {message.attachments && message.attachments.length > 0 && <div style={{ display: "flex", flexWrap: "wrap", gap: 7, marginTop: 9 }}>{message.attachments.map((attachment) => <AttachmentChip key={attachment.id} attachment={attachment} />)}</div>}
      {menuOpen && <div className="message-context-menu" role="menu">
        <button type="button" role="menuitem" onClick={() => void copyMessage()}>Copier</button>
        <button type="button" role="menuitem" onClick={() => { setMenuOpen(false); void shareAnswer(); }}>Partager / transférer</button>
        {!message.id.startsWith("local-") && <button type="button" role="menuitem" className="danger" onClick={() => { setMenuOpen(false); onDelete(); }}>Supprimer</button>}
        <button type="button" role="menuitem" onClick={() => setMenuOpen(false)}>Fermer</button>
      </div>}
    </div>
  );
}

function taskOutput(task: Task): Record<string, unknown> {
  const output = task.output || {};
  const draft = output.draft;
  return draft && typeof draft === "object" ? (draft as Record<string, unknown>) : output;
}

function draftSummary(task: Task | undefined): string | null {
  if (!task) return null;
  const output = taskOutput(task);
  return typeof output.summary === "string" && output.summary.trim() ? output.summary : null;
}

function GeneratedCodeFile({ file }: { file: { path: string; content: string } }) {
  const [copyState, setCopyState] = useState("Copier le code");
  async function copyCode() {
    try {
      await navigator.clipboard.writeText(file.content);
      setCopyState("Copié");
    } catch {
      setCopyState("Copie indisponible");
    }
  }
  function downloadCode() {
    const blob = new Blob([file.content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = file.path.replace(/\\/g, "/").split("/").join("__");
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }
  return (
    <details style={{ border: "1px solid var(--border-soft)", borderRadius: 7, padding: "7px 9px" }}>
      <summary style={{ cursor: "pointer", fontSize: 11.5, fontWeight: 600 }}>{file.path}</summary>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 7, marginTop: 8 }}>
        <button type="button" className="btn" onClick={() => void copyCode()} style={{ fontSize: 11, padding: "5px 8px" }}>{copyState}</button>
        <button type="button" className="btn" onClick={downloadCode} style={{ fontSize: 11, padding: "5px 8px" }}>Télécharger le fichier</button>
      </div>
      <pre style={{ overflowX: "auto", maxHeight: 420, whiteSpace: "pre", fontSize: 11, lineHeight: 1.5, padding: 10, borderRadius: 6, background: "var(--surface-muted)", margin: "8px 0 0" }}>
        <code>{file.content}</code>
      </pre>
    </details>
  );
}

function AgentResult({ task }: { task: Task }) {
  const activity = Array.isArray(task.output?.activity) ? (task.output.activity as AgentActivity[]) : [];
  const bundle = task.output?.code_bundle as {
    project_name?: string;
    summary?: string;
    files?: Array<{ path: string; content: string }>;
    commands?: string[];
    tests?: string[];
    risks?: string[];
  } | undefined;
  const files = Array.isArray(bundle?.files) ? bundle.files : [];
  if (activity.length === 0 && files.length === 0 && !(task.agent_key === "coder" && task.status === "completed")) return null;

  return (
    <div style={{ marginTop: 10 }}>
      {activity.length > 0 && (
        <div aria-live="polite" aria-relevant="additions" style={{ borderLeft: "2px solid var(--accent-strong)", marginLeft: 3, paddingLeft: 11, display: "grid", gap: 9 }}>
          <div style={{ fontSize: 11, fontWeight: 650, color: "var(--accent-strong)" }}>
            Journal d’activité
            {task.status === "running" && <span style={{ marginLeft: 7, color: "var(--text-muted)", fontWeight: 400 }}>• En cours</span>}
          </div>
          {activity.map((event, index) => (
            <div key={event.created_at + "-" + index} style={{ display: "grid", gridTemplateColumns: "48px 1fr", gap: 8, alignItems: "start" }}>
              <span style={{ fontSize: 10, color: "var(--text-faint)", fontVariantNumeric: "tabular-nums" }}>
                {Number.isNaN(Date.parse(event.created_at)) ? "—" : new Date(event.created_at).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
              </span>
              <span style={{ fontSize: 12, lineHeight: 1.45, color: "var(--text)" }}>{event.message}</span>
            </div>
          ))}
          {task.status === "running" && <div style={{ fontSize: 11, color: "var(--text-muted)" }}>L’agent travaille actuellement…</div>}
        </div>
      )}
      {task.agent_key === "coder" && files.length > 0 && (
        <div style={{ marginTop: 12, border: "1px solid var(--border)", borderRadius: 10, padding: 12, display: "grid", gap: 9 }}>
          <div style={{ fontSize: 12, fontWeight: 650 }}>Brouillon du projet{bundle?.project_name ? ` — ${bundle.project_name}` : ""}</div>
          {bundle?.summary && <p style={{ margin: 0, fontSize: 12, color: "var(--text-muted)" }}>{bundle.summary}</p>}
          <div style={{ display: "grid", gap: 7 }}>
            {files.map((file) => (
              <GeneratedCodeFile key={file.path} file={file} />
            ))}
          </div>
          <p style={{ margin: 0, fontSize: 10.5, color: "var(--text-faint)" }}>
            Brouillon non exécuté et non publié. Les commandes et tests proposés restent à lancer.
          </p>
        </div>
      )}
      {task.agent_key === "coder" && task.status === "completed" && files.length === 0 && (
        <div role="alert" style={{ marginTop: 10, padding: 11, borderRadius: 8, border: "1px solid var(--danger)", color: "var(--danger)", fontSize: 12 }}>
          Codeur a terminé sans fournir de fichiers exploitables. Le résultat doit être corrigé avant de considérer le projet comme livré.
        </div>
      )}
    </div>
  );
}

function MissionCard({
  view,
  decidingApprovalId,
  cancellingMission,
  resumingMission,
  onDecide,
  onCancel,
  onResume,
}: {
  view: MissionView;
  decidingApprovalId: string | null;
  cancellingMission: boolean;
  resumingMission: boolean;
  onDecide: (approvalId: string, decision: "approve" | "reject") => void;
  onCancel: () => void;
  onResume: () => void;
}) {
  const pendingTask = view.tasks.find((t) => t.status === "waiting_approval");
  const approvalId = view.pendingApprovalIds[0];
  const stopping = view.mission.status === "paused" && view.tasks.some((task) => task.status === "running");

  return (
    <div className="card" style={{ alignSelf: "stretch", borderColor: "var(--border)" }}>
      <div style={{ fontSize: 11, color: "var(--text-faint)", marginBottom: 2 }}>Mission</div>
      <div style={{ fontWeight: 600, fontSize: 14.5, marginBottom: 2 }}>{view.mission.title}</div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, marginBottom: 14 }}>
        <div style={{ fontSize: 12, color: "var(--accent-strong)" }}>
          {isStaleRunningMission(view.mission) ? "Bloquée — récupération possible" : STATUS_LABELS[view.mission.status]}
        </div>
        {["running", "queued", "waiting_approval"].includes(view.mission.status) && !isStaleRunningMission(view.mission) && (
          <button
            type="button"
            className="btn"
            onClick={onCancel}
            disabled={cancellingMission}
            style={{ borderColor: "var(--danger)", color: "var(--danger)", fontSize: 12, padding: "7px 11px" }}
          >
            {cancellingMission ? "Arrêt demandé…" : "■ Interrompre"}
          </button>
        )}
        {(view.mission.status === "paused" || isStaleRunningMission(view.mission)) && (
          <button
            type="button"
            className="btn btn-primary"
            onClick={onResume}
            disabled={resumingMission || stopping}
            style={{ fontSize: 12, padding: "7px 11px" }}
          >
            {stopping ? "Arrêt en cours…" : resumingMission ? "Récupération…" : isStaleRunningMission(view.mission) ? "↻ Récupérer" : "▶ Reprendre"}
          </button>
        )}
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        {view.tasks.length === 0 ? (
          <p style={{ color: "var(--text-muted)", fontSize: 12.5, margin: 0 }}>
            ATLAS prépare le plan de travail…
          </p>
        ) : view.tasks.map((t, i) => (
          <div key={t.id}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 12.5, marginBottom: 5, gap: 8 }}>
              <span style={{ fontWeight: 550 }}>
                {i + 1}. {t.agent_key === "auditor" ? "Contrôle qualité — " : ""}{t.title}
              </span>
              <span style={{
                color: t.status === "failed" ? "var(--danger)" : t.status === "completed" ? "var(--success)" : t.status === "running" ? "var(--accent-strong)" : "var(--text-faint)",
                whiteSpace: "nowrap",
                fontSize: 11.5,
              }}>
                {t.status === "queued" ? "À venir" :
                  t.status === "running" ? "Travaille…" :
                  t.status === "waiting_approval" ? "Validation requise" :
                  t.status === "completed" ? "Terminé" :
                  t.status === "failed" ? "Échec" :
                  t.status === "paused" ? "Interrompu" : "Annulé"}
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
            <AgentResult task={t} />
            {i < view.tasks.length - 1 && t.status === "completed" && (
              <div style={{ margin: "8px 0 0 8px", paddingLeft: 10, borderLeft: "1px solid var(--border)", color: "var(--text-faint)", fontSize: 10.5 }}>
                Résultat transmis à l’agent suivant
              </div>
            )}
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
