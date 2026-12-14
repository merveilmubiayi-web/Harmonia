"use client";

import { useEffect, useRef, useState } from "react";

declare global {
  interface Window {
    turnstile?: {
      render: (container: HTMLElement, options: Record<string, unknown>) => string;
      reset: (widgetId?: string) => void;
      remove: (widgetId: string) => void;
    };
  }
}

const SITE_KEY = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY || "";

export function SplashScreen({ onVerified }: { onVerified: (token: string) => void }) {
  const widgetRef = useRef<HTMLDivElement>(null);
  const widgetId = useRef<string | null>(null);
  const [captchaError, setCaptchaError] = useState("");

  useEffect(() => {
    if (!SITE_KEY || !widgetRef.current) {
      setCaptchaError("Vérification anti-robot non configurée.");
      return;
    }
    let cancelled = false;
    const render = () => {
      if (cancelled || !window.turnstile || !widgetRef.current || widgetId.current) return;
      widgetId.current = window.turnstile.render(widgetRef.current, {
        sitekey: SITE_KEY,
        action: "public_guest_chat",
        callback: (token: string) => onVerified(token),
        "error-callback": () => setCaptchaError("La vérification a échoué. Réessayez."),
        "expired-callback": () => setCaptchaError("La vérification a expiré. Recommencez."),
        theme: "dark",
      });
    };
    const existing = document.querySelector<HTMLScriptElement>('script[data-harmonia-turnstile="true"]');
    if (window.turnstile) render();
    else if (existing) existing.addEventListener("load", render, { once: true });
    else {
      const script = document.createElement("script");
      script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
      script.async = true;
      script.defer = true;
      script.dataset.harmoniaTurnstile = "true";
      script.onload = render;
      script.onerror = () => setCaptchaError("Impossible de charger la vérification anti-robot.");
      document.head.appendChild(script);
    }
    return () => {
      cancelled = true;
      if (widgetId.current && window.turnstile) window.turnstile.remove(widgetId.current);
      widgetId.current = null;
    };
  }, [onVerified]);

  return (
    <main className="harmonia-splash" aria-label="Démarrage de Harmonia">
      <div className="harmonia-splash-content">
        <img src="/brand/harmonia-logo.webp" alt="Harmonia" className="harmonia-splash-logo" />
        <p className="harmonia-splash-caption">Intelligence in Harmony</p>
        <div className="harmonia-splash-progress" role="progressbar" aria-label="Chargement de l’application">
          <span />
        </div>
        <span className="harmonia-splash-loading">Vérification et préparation de votre espace…</span>
        <div ref={widgetRef} style={{ marginTop: 22, minHeight: 65 }} />
        {captchaError && <p role="alert" style={{ color: "#ff9c91", fontSize: 12, marginTop: 8 }}>{captchaError}</p>}
      </div>
      <style jsx>{`
        .harmonia-splash-progress { width:min(220px,62vw);height:3px;margin:28px auto 0;overflow:hidden;border-radius:999px;background:rgba(255,255,255,.12); }
        .harmonia-splash-progress span { display:block;width:38%;height:100%;border-radius:inherit;background:linear-gradient(90deg,#9b72f4,#e94fa1,#f5a623);animation:harmonia-loading 1.35s ease-in-out infinite; }
        .harmonia-splash-loading { display:block;margin-top:12px;color:rgba(243,241,249,.58);font-size:11px;letter-spacing:.04em; }
        @keyframes harmonia-loading { from{transform:translateX(-110%)}to{transform:translateX(280%)} }
        @media(prefers-reduced-motion:reduce){.harmonia-splash-progress span{animation:none;width:72%}}
      `}</style>
    </main>
  );
}
