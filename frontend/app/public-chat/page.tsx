"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import Link from "next/link";

declare global {
  interface Window {
    turnstile?: {
      render: (container: HTMLElement, options: Record<string, unknown>) => string;
      reset: (widgetId?: string) => void;
      remove: (widgetId: string) => void;
    };
  }
}

type Message = { role: "user" | "assistant"; content: string };
const API_URL = process.env.NEXT_PUBLIC_API_URL || "https://harmonia-api-r502.onrender.com";
const SITE_KEY = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY || "";

export default function PublicChatPage() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [token, setToken] = useState("");
  const [remaining, setRemaining] = useState(5);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const widgetRef = useRef<HTMLDivElement>(null);
  const widgetId = useRef<string | null>(null);

  useEffect(() => {
    if (!SITE_KEY || !widgetRef.current) return;
    const render = () => {
      if (!window.turnstile || !widgetRef.current || widgetId.current) return;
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
    if (existing) { render(); return; }
    const script = document.createElement("script");
    script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
    script.async = true;
    script.defer = true;
    script.dataset.harmoniaTurnstile = "true";
    script.onload = render;
    document.head.appendChild(script);
    return () => { if (widgetId.current && window.turnstile) window.turnstile.remove(widgetId.current); widgetId.current = null; };
  }, []);

  async function send(event: FormEvent) {
    event.preventDefault();
    const message = input.trim();
    if (!message || busy || !token || remaining <= 0) return;
    setBusy(true); setError(""); setInput("");
    const next = [...messages, { role: "user" as const, content: message }];
    try {
      const response = await fetch(`${API_URL}/api/public/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message, history: messages.slice(-8), turnstile_token: token }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Une erreur est survenue.");
      setMessages([...next, { role: "assistant", content: data.answer }]);
      setRemaining(Number(data.remaining_today ?? Math.max(0, remaining - 1)));
    } catch (err) {
      setInput(message);
      setError(err instanceof Error ? err.message : "Impossible de joindre Harmonia.");
    } finally {
      setBusy(false); setToken("");
      if (widgetId.current && window.turnstile) window.turnstile.reset(widgetId.current);
    }
  }

  return (
    <main style={{ minHeight: "100svh", background: "#0b0d13", color: "#f4f0e9", display: "flex", flexDirection: "column" }}>
      <header style={{ maxWidth: 900, width: "100%", margin: "0 auto", padding: "22px 20px", display: "flex", justifyContent: "space-between", alignItems: "center", borderBottom: "1px solid #292630" }}>
        <Link href="/" style={{ color: "#f4f0e9", textDecoration: "none", fontWeight: 700, letterSpacing: ".12em" }}>HARMONIA</Link>
        <Link href="/" style={{ color: "#e6c47c", fontSize: 13 }}>Connexion / Créer un compte</Link>
      </header>
      <section style={{ width: "min(760px, 100%)", margin: "0 auto", padding: "42px 18px 24px", flex: 1, display: "flex", flexDirection: "column" }}>
        <p style={{ color: "#d9b66e", fontSize: 11, letterSpacing: ".2em" }}>DÉCOUVRIR HARMONIA</p>
        <h1 style={{ fontSize: "clamp(28px, 5vw, 42px)", lineHeight: 1.15, margin: "8px 0 12px" }}>Discutez avec Harmonia</h1>
        <p style={{ color: "#aaa5b0", lineHeight: 1.7, margin: "0 0 22px" }}>Posez vos questions sur la plateforme et la gestion intelligente de votre PME. Sans créer de compte.</p>
        <div aria-live="polite" style={{ display: "grid", gap: 12, flex: 1, alignContent: "start", paddingBottom: 24 }}>
          {messages.length === 0 && <p style={{ color: "#85808b", fontSize: 14 }}>Exemple : « Comment Harmonia aide-t-il une PME à suivre ses missions et ses équipes ? »</p>}
          {messages.map((item, index) => <div key={index} style={{ justifySelf: item.role === "user" ? "end" : "start", maxWidth: "92%", padding: "13px 15px", borderRadius: 14, background: item.role === "user" ? "#282334" : "#151720", border: "1px solid #302c38", lineHeight: 1.7, whiteSpace: "pre-wrap" }}>{item.content}</div>)}
          {busy && <p style={{ color: "#c4b7d5" }}>Harmonia prépare une réponse…</p>}
        </div>
        <form onSubmit={send} style={{ display: "grid", gap: 12, border: "1px solid #302c38", borderRadius: 16, padding: 14, background: "#11131b" }}>
          <textarea value={input} onChange={e => setInput(e.target.value)} maxLength={2000} rows={3} placeholder="Écrivez votre question…" disabled={busy || remaining <= 0} style={{ resize: "vertical", width: "100%", color: "#f4f0e9", background: "transparent", border: 0, outline: "none", font: "inherit" }} />
          <div ref={widgetRef} />
          {!SITE_KEY && <p style={{ color: "#f0b7a8", fontSize: 12 }}>La vérification anti-robot n'est pas configurée.</p>}
          {error && <p role="alert" style={{ color: "#ff9c91", fontSize: 13 }}>{error}</p>}
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12 }}>
            <small style={{ color: "#8e8995" }}>{remaining} message(s) restant(s) aujourd'hui · 5 maximum</small>
            <button disabled={busy || !input.trim() || !token || remaining <= 0} style={{ border: 0, borderRadius: 10, padding: "11px 18px", background: "#d7b66f", color: "#17131b", fontWeight: 700, opacity: busy || !input.trim() || !token || remaining <= 0 ? .45 : 1 }}>Envoyer</button>
          </div>
        </form>
        <p style={{ color: "#77727e", fontSize: 11, lineHeight: 1.6, marginTop: 14 }}>Chat public temporaire : les échanges ne sont pas enregistrés dans votre compte. Aucune donnée d'entreprise ou action privée n'est accessible. <Link href="/confidentialite" style={{ color: "#d9b66e" }}>Confidentialité</Link></p>
      </section>
    </main>
  );
}
