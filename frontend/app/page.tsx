"use client";

import { useCallback, useEffect, useState } from "react";
import { useAuth } from "./providers";
import { AuthScreen } from "@/components/AuthScreen";
import { SplashScreen } from "@/components/SplashScreen";
import { AppShell } from "@/components/AppShell";
import { PublicWorkspace } from "@/components/PublicWorkspace";
import { api, ApiError } from "@/lib/api";
import type { Organization } from "@/lib/types";

const ACTIVE_ORG_KEY = "harmonia.activeOrganizationId";

export default function Home() {
  const { session, loading } = useAuth();
  const [org, setOrg] = useState<Organization | null>(null);
  const [resolvingOrg, setResolvingOrg] = useState(true);
  const [orgError, setOrgError] = useState<string | null>(null);
  const [connectorNotice, setConnectorNotice] = useState<string | null>(null);
  const [captchaToken, setCaptchaToken] = useState("");
  const [showAuth, setShowAuth] = useState(false);
  const handleCaptchaVerified = useCallback((token: string) => setCaptchaToken(token), []);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const status = params.get("connector_status");
    const provider = params.get("provider");
    if (status === "connected") {
      const names: Record<string, string> = { github: "GitHub", google_drive: "Google Drive", google: "Google", linkedin: "LinkedIn" };
      setConnectorNotice(`${names[provider || ""] || "Votre service"} est maintenant relié à Harmonia. Atlas pourra utiliser les accès que vous avez autorisés.`);
      window.history.replaceState({}, "", window.location.pathname);
    } else if (status === "error") {
      setConnectorNotice("La connexion n’a pas pu être finalisée. Réessayez depuis Paramètres → Connecteurs.");
      window.history.replaceState({}, "", window.location.pathname);
    }
  }, []);

  useEffect(() => {
    if (session) setShowAuth(false);
  }, [session]);

  useEffect(() => {
    let active = true;
    if (loading) return;
    if (!session) { setOrg(null); setOrgError(null); setResolvingOrg(false); return; }
    setResolvingOrg(true);
    setOrgError(null);
    async function resolveOrganization() {
      try {
        const organizations = await api.listOrganizations();
        if (!active) return;
        const savedOrgId = window.sessionStorage.getItem(ACTIVE_ORG_KEY);
        const selected = organizations.find((item) => item.id === savedOrgId) || organizations[0];
        if (selected) {
          window.sessionStorage.setItem(ACTIVE_ORG_KEY, selected.id);
          setOrg(selected);
          return;
        }
        const created = await api.createOrganization("Mon espace");
        if (!active) return;
        const personalWorkspace = { ...created, role: created.role || "owner" } as Organization;
        window.sessionStorage.setItem(ACTIVE_ORG_KEY, personalWorkspace.id);
        setOrg(personalWorkspace);
      } catch (error) {
        if (!active) return;
        setOrgError(error instanceof ApiError ? error.message : "Impossible d’ouvrir votre espace Harmonia.");
      } finally {
        if (active) setResolvingOrg(false);
      }
    }
    void resolveOrganization();
    return () => { active = false; };
  }, [session, loading]);

  if (loading) return <SplashScreen onVerified={handleCaptchaVerified} />;
  if (showAuth && !session) return <AuthScreen />;
  // Les visiteurs ouvrent directement l’interface de travail Harmonia.
  // Turnstile reste intégré au composeur public, sans écran d’accueil séparé.
  if (!session) return <PublicWorkspace initialToken={captchaToken} onSignIn={() => setShowAuth(true)} />;
  if (!captchaToken) return <SplashScreen onVerified={handleCaptchaVerified} />;

  if (resolvingOrg) return <main className="harmonia-splash" role="status"><div className="harmonia-splash-content"><img src="/brand/harmonia-logo.webp" alt="Harmonia" className="harmonia-splash-logo" /><p className="harmonia-splash-caption">Ouverture de votre espace de travail…</p><div className="harmonia-loading-track"><span /></div></div></main>;
  if (orgError || !org) {
    return <main style={{ minHeight: "100vh", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 14, padding: 24 }}>
      <img src="/brand/harmonia-mark.webp" alt="Harmonia" width="76" height="66" />
      <p role="alert" style={{ color: "var(--text-muted)", textAlign: "center" }}>{orgError || "Votre espace n’a pas pu être chargé."}</p>
      <button className="btn btn-primary" onClick={() => window.location.reload()}>Réessayer</button>
    </main>;
  }
  return <>{connectorNotice && <div className="connector-toast" role="status"><span className="connector-toast-mark">✓</span><span>{connectorNotice}</span><button type="button" onClick={() => setConnectorNotice(null)} aria-label="Fermer">×</button></div>}<AppShell org={org} /></>;
}
