"use client";

import { useEffect, useRef, useState } from "react";
import { TopBar } from "./TopBar";
import { MessageInputBar } from "./MessageInputBar";
import { MessageBubble } from "./ChatPanel";
import { AppFrame } from "./AppFrame";
import type { ChatMessage } from "@/lib/types";

declare global {
  interface Window {
    turnstile?: {
      render: (container: HTMLElement, options: Record<string, unknown>) => string;
      reset: (widgetId?: string) => void;
      remove: (widgetId: string) => void;
    };
  }
}

type Message = ChatMessage & { local: true };
const API_URL = process.env.NEXT_PUBLIC_API_URL || "https://harmonia-api-r502.onrender.com";
const SITE_KEY = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY || "";
const SIGN_IN_REQUIRED = /(?:\b(?:créer|creer|lancer|démarrer|demarrer|exécuter|executer|planifier|confier|donner|faire|réaliser|realiser)\b.{0,45}\bmission\b|\bmission\b.{0,35}\b(?:pour moi|à atlas|a atlas|lancer|créer|creer|exécuter|executer)\b|\b(?:analyse|analyser|examiner|évaluer|evaluer|corriger|améliorer|ameliorer)\b.{0,45}\b(?:mon|moi|ce|le|un)\s+cv\b|\b(?:cv|curriculum vitae)\b.{0,45}\b(?:analyse|analyser|évaluer|evaluer|améliorer|ameliorer)\b|\b(?:recruter|recrutement|embaucher|embauche|candidature)\b)/i;

const NAV_ITEMS = [
  { id: "home", label: "Tableau de bord" },
  { id: "conversations", label: "Conversations" },
  { id: "approvals", label: "Validations" },
  { id: "members", label: "Membres" },
  { id: "missions", label: "Missions" },
  { id: "opportunities", label: "Opportunités" },
  { id: "studio", label: "Atelier de code" },
  { id: "settings", label: "Paramètres" },
];

export function PublicWorkspace({ initialToken, onSignIn }: { initialToken: string; onSignIn: () => void }) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [token, setToken] = useState(initialToken);
  const [needsChallenge, setNeedsChallenge] = useState(!initialToken);
  const [remaining, setRemaining] = useState(0);
  const [quotaLoaded, setQuotaLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  const widgetRef = useRef<HTMLDivElement>(null);
  const widgetId = useRef<string | null>(null);

  function requireSignIn(feature: string) {
    setError(`${feature} est réservé aux utilisateurs connectés. Connectez-vous pour continuer.`);
  }

  useEffect(() => {
    let cancelled = false;
    fetch(`${API_URL}/api/public/quota`, { method: "GET", cache: "no-store" })
      .then(async (response) => {
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Impossible de vérifier le quota.");
        const count = Number(data.remaining_today);
        if (!Number.isFinite(count)) throw new Error("Réponse de quota invalide.");
        if (!cancelled) setRemaining(Math.max(0, Math.min(5, count)));
      })
      .catch((err) => {
        if (!cancelled) {
          setRemaining(0);
          setError(err instanceof Error ? err.message : "Impossible de vérifier le quota.");
        }
      })
      .finally(() => { if (!cancelled) setQuotaLoaded(true); });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!needsChallenge || !SITE_KEY || !widgetRef.current) return;
    let cancelled = false;
    const render = () => {
      if (cancelled || !window.turnstile || !widgetRef.current || widgetId.current) return;
      widgetId.current = window.turnstile.render(widgetRef.current, {
        sitekey: SITE_KEY,
        action: "public_guest_chat",
        callback: (value: string) => setToken(value),
        "expired-callback": () => setToken(""),
        "error-callback": () => { setToken(""); setError("Vérification anti-robot indisponible."); },
        theme: "dark",
      });
    };
    const existing = document.querySelector<HTMLScriptElement>('script[data-harmonia-turnstile="true"]');
    if (window.turnstile) render();
    else if (existing) {
      existing.addEventListener("load", render, { once: true });
      existing.addEventListener("error", () => { if (!cancelled) setError("Impossible de charger la vérification anti-robot. Actualisez la page."); }, { once: true });
      // Le script peut déjà être chargé alors que le widget global n'était pas encore disponible.
      window.setTimeout(render, 0);
    } else {
      const script = document.createElement("script");
      script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
      script.async = true;
      script.defer = true;
      script.dataset.harmoniaTurnstile = "true";
      script.onload = render;
      script.onerror = () => { if (!cancelled) setError("Impossible de charger la vérification anti-robot. Actualisez la page."); };
      document.head.appendChild(script);
    }
    return () => {
      cancelled = true;
      if (widgetId.current && window.turnstile) window.turnstile.remove(widgetId.current);
      widgetId.current = null;
    };
  }, [needsChallenge]);

  async function send(files: File[] = []) {
    if (files.length) { setError("Les pièces jointes et l’analyse de documents nécessitent une connexion. Connectez-vous pour continuer."); return; }
    const message = input.trim();
    if (!message || busy || !token || !quotaLoaded || remaining <= 0) return;
    if (SIGN_IN_REQUIRED.test(message)) {
      setError("Cette fonctionnalité nécessite un compte Harmonia. Connectez-vous pour lancer une mission ou analyser un CV.");
      return;
    }
    setBusy(true);
    setError("");
    const next: Message[] = [...messages, { id: `local-${Date.now()}`, role: "user", agent_key: "atlas", content: message, created_at: new Date().toISOString(), local: true }];
    try {
      const response = await fetch(`${API_URL}/api/public/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message, history: messages.slice(-8), turnstile_token: token }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        if (response.status === 429) setRemaining(0);
        throw new Error(typeof data.detail === "string" ? data.detail : "Une erreur est survenue.");
      }
      setMessages([...next, { id: `local-${Date.now()}-atlas`, role: "assistant", agent_key: "atlas", content: data.answer, created_at: new Date().toISOString(), local: true }]);
      setRemaining(Number(data.remaining_today ?? Math.max(0, remaining - 1)));
      setInput("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Impossible de joindre Harmonia.");
    } finally {
      setBusy(false);
      setToken("");
      if (widgetId.current && window.turnstile) window.turnstile.reset(widgetId.current);
      setNeedsChallenge(true);
    }
  }

  return (
    <AppFrame
      userLabel="HARMONIA"
      userSubLabel="ATLAS • Assistant IA"
      activeNav="conversations"
      navItems={NAV_ITEMS}
      onNavigate={(id) => { setMenuOpen(false); requireSignIn(`L’accès à « ${NAV_ITEMS.find((item) => item.id === id)?.label || "cette rubrique"} »`); }}
      onNewAction={onSignIn}
      newActionLabel="Se connecter"
      header={<TopBar mode="back" onAction={onSignIn} title="Nouvelle conversation" subtitle="ATLAS • Assistant IA" />}
      overlay={menuOpen ? <div style={{ position: "fixed", inset: 0, zIndex: 60, display: "flex" }}>
        <button type="button" aria-label="Fermer le menu" onClick={() => setMenuOpen(false)} style={{ position: "absolute", inset: 0, border: 0, background: "var(--bg-overlay)", backdropFilter: "blur(2px)" }} />
        <nav aria-label="Navigation Harmonia" style={{ position: "relative", width: "min(320px, 86vw)", height: "100%", overflowY: "auto", display: "flex", flexDirection: "column", gap: 6, padding: 20, background: "var(--bg)", borderRight: "1px solid var(--border-soft)" }}>
          <div className="brand-wordmark" style={{ display: "flex", alignItems: "center", gap: 9, marginBottom: 18 }}><img src="/brand/harmonia-mark.webp" alt="" style={{ width: 30, height: 30, objectFit: "contain" }} /> HARMONIA</div>
          <div style={{ color: "var(--text-muted)", fontSize: 12, marginBottom: 10 }}>Connectez-vous pour accéder à votre espace complet.</div>
          {NAV_ITEMS.map((item) => <button key={item.id} type="button" className="btn-ghost" onClick={() => { setMenuOpen(false); requireSignIn(`L’accès à « ${item.label} »`); }} style={{ textAlign: "left", padding: "11px 12px", borderRadius: 9 }}>{item.label} <span aria-hidden="true" style={{ float: "right", opacity: .6 }}>⌑</span></button>)}
          <button type="button" className="btn btn-primary" onClick={onSignIn} style={{ marginTop: 12 }}>Se connecter</button>
        </nav>
      </div> : null}
      preview={<>
        <div className="desktop-preview-heading">Aperçu du travail</div>
        <div className="desktop-preview-card"><span className="desktop-preview-kicker">ATLAS • EN DIRECT</span><strong>Votre espace de travail</strong><p>Échangez avec Atlas. Les données, missions et résultats privés sont accessibles après connexion.</p></div>
        <div className="desktop-preview-card"><strong>Fonctions protégées</strong><p>Missions · Équipe · Documents · Connecteurs · Atelier de code</p><button type="button" className="btn btn-primary" onClick={onSignIn}>Se connecter</button></div>
      </>}
    >
      <div style={{ height: "100%", minHeight: 0, display: "flex", flexDirection: "column", overflow: "hidden" }}>
        <div className="scrollbar-thin" style={{ flex: 1, minHeight: 0, overflowY: "auto", overscrollBehaviorY: "contain", padding: "20px", display: "flex", flexDirection: "column", gap: 14 }}>
          {messages.length === 0 ? (
            <div style={{ maxWidth: 620, margin: "auto", textAlign: "center", padding: "48px 20px" }}>
              <h1 style={{ fontFamily: "Georgia, serif", fontSize: "clamp(30px,5vw,44px)", letterSpacing: "-.04em", fontWeight: 600, margin: "0 0 22px" }}>Allez, on repart, visiteur !</h1>
              <p style={{ color: "var(--text-muted)", lineHeight: 1.7, fontSize: 14 }}>Discutez librement avec Atlas. Pour créer une mission ou accéder à vos données et outils privés, connectez-vous.</p>
            </div>
          ) : messages.map((message) => (
            <MessageBubble key={message.id} message={message} onDelete={() => {}} onRate={() => {}} />
          ))}
          {busy && <p style={{ color: "var(--text-muted)", fontSize: 13.5 }}>ATLAS prépare une réponse…</p>}
        </div>
        <div style={{ padding: "12px 20px max(14px, env(safe-area-inset-bottom))", borderTop: "1px solid var(--border-soft)", display: "grid", gap: 9 }}>
          <div ref={widgetRef} />
          {!SITE_KEY && <p role="alert" style={{ color: "var(--danger)", fontSize: 12 }}>La vérification anti-robot n'est pas configurée.</p>}
          {error && <div role="alert" style={{ display: "grid", gap: 9, color: "var(--text)", fontSize: 13 }}>
            <span>{error}</span>
            {/(nécessite un compte|connectez-vous|réservé aux utilisateurs connectés|pièces jointes)/i.test(error) && <button type="button" className="btn btn-primary" onClick={onSignIn} style={{ justifySelf: "start" }}>Se connecter</button>}
          </div>}
          <MessageInputBar value={input} onChange={setInput} onSubmit={send} placeholder="Demander à Harmonia…" disabled={!token || !quotaLoaded || busy || remaining <= 0} sending={busy} />
          <small style={{ color: "var(--text-faint)", paddingLeft: 4 }}>{!quotaLoaded ? "Vérification du quota…" : remaining + " message(s) restant(s) aujourd'hui"} · Connectez-vous pour les missions, fichiers et fonctions de l'espace.</small>
        </div>
      </div>
    </AppFrame>
  );
}
