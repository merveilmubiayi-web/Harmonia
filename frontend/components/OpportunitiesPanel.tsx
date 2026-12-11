"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { JobOpportunity, OpportunityStatus, RecruitmentWatchSettings, UserNotification } from "@/lib/types";

const STATUS_LABELS: Record<OpportunityStatus, string> = {
  saved: "À examiner",
  shortlisted: "Présélectionnée",
  applied: "Candidature envoyée",
  rejected: "Écartée",
  archived: "Archivée",
};

export function OpportunitiesPanel() {
  const [items, setItems] = useState<JobOpportunity[]>([]);
  const [watch, setWatch] = useState<RecruitmentWatchSettings | null>(null);
  const [notifications, setNotifications] = useState<UserNotification[]>([]);
  const [loading, setLoading] = useState(true);
  const [savingWatch, setSavingWatch] = useState(false);
  const [pushEnabled, setPushEnabled] = useState<boolean | null>(null);
  const [pushBusy, setPushBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [updating, setUpdating] = useState<string | null>(null);
  const [filter, setFilter] = useState<OpportunityStatus | "all">("all");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [opportunities, settings, inbox] = await Promise.all([
        api.listOpportunities(filter === "all" ? undefined : filter),
        api.getRecruitmentWatch(),
        api.listNotifications(),
      ]);
      setItems(opportunities);
      setWatch(settings);
      setNotifications(inbox);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible de charger les opportunités.");
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    const timer = window.setInterval(() => {
      void api.listNotifications().then(setNotifications).catch(() => undefined);
    }, 60000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;
    navigator.serviceWorker.getRegistration("/").then((registration) =>
      registration?.pushManager.getSubscription().then((subscription) => setPushEnabled(Boolean(subscription)))
    ).catch(() => undefined);
  }, []);

  function decodeVapidKey(value: string): Uint8Array {
    const padding = "=".repeat((4 - value.length % 4) % 4);
    const base64 = (value + padding).replace(/-/g, "+").replace(/_/g, "/");
    const raw = window.atob(base64);
    return Uint8Array.from(raw, (character) => character.charCodeAt(0));
  }

  async function togglePush() {
    setPushBusy(true);
    setError(null);
    try {
      if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
        throw new Error("Ce navigateur ne prend pas en charge les notifications push.");
      }
      const isStandalone = window.matchMedia("(display-mode: standalone)").matches
        || Boolean((navigator as Navigator & { standalone?: boolean }).standalone);
      const isAppleMobile = /iPhone|iPad|iPod/i.test(navigator.userAgent);
      if (isAppleMobile && !isStandalone) {
        throw new Error("Sur iPhone, ajoutez d’abord Harmonia à l’écran d’accueil, puis ouvrez l’application depuis son icône pour activer les notifications.");
      }
      if (pushEnabled) {
        const currentRegistration = await navigator.serviceWorker.getRegistration("/");
        const currentSubscription = await currentRegistration?.pushManager.getSubscription();
        if (currentSubscription) {
          await api.deletePushSubscription(currentSubscription.endpoint);
          await currentSubscription.unsubscribe();
          setPushEnabled(false);
          return;
        }
      }
      // Safari iOS exige que la demande de permission parte directement du geste utilisateur.
      const permissionRequest = Notification.requestPermission();
      const permission = await permissionRequest;
      if (permission !== "granted") {
        throw new Error("Autorisez les notifications dans les réglages du navigateur pour continuer.");
      }
      const registration = await navigator.serviceWorker.getRegistration("/")
        || await navigator.serviceWorker.register("/sw.js", { scope: "/" });
      await navigator.serviceWorker.ready;
      const existing = await registration.pushManager.getSubscription();
      let subscription = existing;
      if (!subscription) {
        const { public_key } = await api.getPushPublicKey();
        const applicationServerKey = decodeVapidKey(public_key);
        subscription = await registration.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: applicationServerKey.buffer as ArrayBuffer,
        });
      }
      await api.savePushSubscription(subscription.toJSON() as Record<string, unknown>);
      setPushEnabled(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Impossible de configurer les notifications push.");
    } finally {
      setPushBusy(false);
    }
  }

  async function toggleWatch() {
    if (!watch) return;
    setSavingWatch(true);
    setError(null);
    try {
      setWatch(await api.updateRecruitmentWatch({ enabled: !watch.enabled, min_fit_score: watch.min_fit_score }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible de modifier la veille.");
    } finally {
      setSavingWatch(false);
    }
  }

  async function changeThreshold(value: number) {
    if (!watch) return;
    setSavingWatch(true);
    try {
      setWatch(await api.updateRecruitmentWatch({ enabled: watch.enabled, min_fit_score: value }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible de modifier le seuil.");
    } finally {
      setSavingWatch(false);
    }
  }

  async function markRead(id: string) {
    try {
      await api.markNotificationRead(id);
      setNotifications((previous) => previous.map((item) => item.id === id ? { ...item, read_at: new Date().toISOString() } : item));
    } catch {
      setError("Impossible de marquer cette notification comme lue.");
    }
  }

  async function changeStatus(id: string, status: OpportunityStatus) {
    setUpdating(id);
    setError(null);
    try {
      const updated = await api.updateOpportunityStatus(id, status);
      setItems((previous) => filter === "all" ? previous.map((item) => item.id === id ? updated : item) : previous.filter((item) => item.id !== id));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Mise à jour impossible.");
    } finally {
      setUpdating(null);
    }
  }

  const unread = notifications.filter((item) => !item.read_at).length;

  return (
    <section className="scrollbar-thin" style={{ height: "100%", overflowY: "auto", padding: 20, maxWidth: 1000, margin: "0 auto" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap", marginBottom: 18 }}>
        <div>
          <h2 style={{ fontSize: 20, marginBottom: 5 }}>Opportunités professionnelles</h2>
          <p style={{ color: "var(--text-muted)", fontSize: 13 }}>Les offres vérifiables repérées pendant vos recherches sont conservées ici, dans votre espace privé.</p>
        </div>
        <button className="btn btn-secondary" onClick={() => void refresh()} disabled={loading}>Actualiser</button>
      </div>

      {watch && (
        <div className="card" style={{ padding: 16, marginBottom: 18, display: "grid", gap: 12 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <div>
              <h3 style={{ fontSize: 15, marginBottom: 4 }}>Veille automatique de recrutement</h3>
              <p style={{ color: "var(--text-muted)", fontSize: 12.5 }}>Deux recherches par jour · fuseau Africa/Kinshasa</p>
            </div>
            <span className="pill">{watch.enabled ? "Veille activée" : "Veille désactivée"}</span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <label style={{ fontSize: 13, color: "var(--text-muted)" }}>
              Alerte immédiate à partir de
              <select value={watch.min_fit_score} disabled={savingWatch} onChange={(event) => void changeThreshold(Number(event.target.value))} style={{ display: "block", marginTop: 5, background: "var(--bg-sunken)", border: "1px solid var(--border)", color: "var(--text)", padding: "8px 10px", borderRadius: 8 }}>
                {[75, 80, 85, 90, 95, 100].map((value) => <option key={value} value={value}>{value}%</option>)}
              </select>
            </label>
            <button className="btn btn-primary" disabled={savingWatch} onClick={() => void toggleWatch()}>
              {savingWatch ? "Enregistrement…" : watch.enabled ? "Désactiver la veille" : "Activer la veille"}
            </button>
          </div>
          <p style={{ color: "var(--text-faint)", fontSize: 12 }}>
            {watch.last_run_at ? `Dernière recherche : ${new Date(watch.last_run_at).toLocaleString()}` : "Aucune recherche automatique effectuée pour le moment."}
            {watch.last_error ? ` · Dernière erreur : ${watch.last_error}` : ""}
          </p>
        </div>
      )}

      <div className="card" style={{ padding: 16, marginBottom: 18, display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
        <div>
          <h3 style={{ fontSize: 15, marginBottom: 4 }}>Notifications sur cet appareil</h3>
          <p style={{ color: "var(--text-muted)", fontSize: 12.5 }}>Recevez les nouvelles offres même lorsque Harmonia n’est pas ouverte.</p>
        </div>
        <button className="btn btn-secondary" disabled={pushBusy} onClick={() => void togglePush()}>
          {pushBusy ? "Configuration…" : pushEnabled ? "Désactiver les notifications" : "Activer les notifications"}
        </button>
      </div>

      <div style={{ marginBottom: 20 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 10 }}>
          <h3 style={{ fontSize: 15 }}>Notifications</h3>
          {unread > 0 && <span className="pill">{unread} non lue(s)</span>}
        </div>
        {notifications.length === 0 ? (
          <p style={{ color: "var(--text-muted)", fontSize: 13 }}>Aucune nouvelle alerte. Les offres atteignant le seuil choisi apparaîtront ici.</p>
        ) : (
          <div style={{ display: "grid", gap: 8 }}>
            {notifications.slice(0, 8).map((item) => (
              <article key={item.id} className="card" style={{ padding: 12, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, opacity: item.read_at ? 0.72 : 1 }}>
                <div style={{ minWidth: 0 }}>
                  <strong style={{ fontSize: 13 }}>{item.title}</strong>
                  <p style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 3 }}>{item.body}</p>
                  {item.data.source_url && <a href={item.data.source_url} target="_blank" rel="noopener noreferrer" style={{ color: "var(--accent-strong)", fontSize: 12 }}>Voir l’offre ↗</a>}
                </div>
                {!item.read_at && <button className="btn btn-secondary" onClick={() => void markRead(item.id)}>Lu</button>}
              </article>
            ))}
          </div>
        )}
      </div>

      <label style={{ display: "flex", alignItems: "center", gap: 10, color: "var(--text-muted)", fontSize: 13, marginBottom: 16 }}>
        Filtrer
        <select value={filter} onChange={(event) => setFilter(event.target.value as OpportunityStatus | "all")} style={{ background: "var(--bg-sunken)", border: "1px solid var(--border)", color: "var(--text)", padding: "8px 10px", borderRadius: 8 }}>
          <option value="all">Toutes</option>
          {Object.entries(STATUS_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
      {error && <div className="error-banner" role="alert" style={{ marginBottom: 14 }}>{error}</div>}
      {loading ? <p style={{ color: "var(--text-muted)" }}>Chargement des opportunités…</p> : items.length === 0 ? (
        <div className="card" style={{ padding: 28, textAlign: "center" }}>
          <h3 style={{ fontSize: 16, marginBottom: 8 }}>Aucune opportunité enregistrée</h3>
          <p style={{ color: "var(--text-muted)", fontSize: 13, lineHeight: 1.6 }}>Activez la veille ou demandez à ATLAS de rechercher des offres correspondant à votre profil.</p>
        </div>
      ) : (
        <div style={{ display: "grid", gap: 12 }}>
          {items.map((item) => (
            <article key={item.id} className="card" style={{ padding: 16, display: "grid", gap: 10 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
                <div style={{ minWidth: 0 }}>
                  <h3 style={{ fontSize: 16, marginBottom: 4 }}>{item.title}</h3>
                  <p style={{ color: "var(--text-muted)", fontSize: 13 }}>{[item.company, item.location, item.contract_type].filter(Boolean).join(" · ") || "Informations complémentaires non précisées"}</p>
                </div>
                {item.fit_score !== null && <span className="pill">{item.fit_score}% de correspondance</span>}
              </div>
              {item.fit_summary && <p style={{ fontSize: 13, lineHeight: 1.55 }}>{item.fit_summary}</p>}
              {item.description && <p style={{ color: "var(--text-muted)", fontSize: 12.5, lineHeight: 1.55 }}>{item.description}</p>}
              <div style={{ display: "flex", flexWrap: "wrap", gap: 12, fontSize: 12, color: "var(--text-faint)" }}>
                {item.salary && <span>Rémunération : {item.salary}</span>}
                {item.published_at && <span>Publication : {item.published_at}</span>}
                {item.deadline && <span>Échéance : {item.deadline}</span>}
                {item.source_name && <span>Source : {item.source_name}</span>}
              </div>
              {item.requirements.length > 0 && <div style={{ fontSize: 12.5 }}><strong>Exigences :</strong> {item.requirements.slice(0, 8).join(" · ")}</div>}
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap", borderTop: "1px solid var(--border)", paddingTop: 10 }}>
                <a href={item.source_url} target="_blank" rel="noopener noreferrer" style={{ color: "var(--accent-strong)", fontSize: 13, textDecoration: "none" }}>Consulter l’offre ↗</a>
                <select aria-label={`Statut de ${item.title}`} value={item.status} disabled={updating === item.id} onChange={(event) => void changeStatus(item.id, event.target.value as OpportunityStatus)} style={{ background: "var(--bg-sunken)", border: "1px solid var(--border)", color: "var(--text)", padding: "7px 9px", borderRadius: 8, fontSize: 12 }}>
                  {Object.entries(STATUS_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
