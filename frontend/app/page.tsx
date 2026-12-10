"use client";

import { useEffect, useState } from "react";
import { useAuth } from "./providers";
import { AuthScreen } from "@/components/AuthScreen";
import { SplashScreen } from "@/components/SplashScreen";
import { useSearchParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { api, ApiError } from "@/lib/api";
import type { Organization } from "@/lib/types";

const ACTIVE_ORG_KEY = "harmonia.activeOrganizationId";

export default function Home() {
  const { session, loading } = useAuth();
  const searchParams = useSearchParams();
  const [connectorNotice, setConnectorNotice] = useState<string | null>(null);
  const [org, setOrg] = useState<Organization | null>(null);
  const [resolvingOrg, setResolvingOrg] = useState(true);
  const [orgError, setOrgError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    if (loading) return;
    if (!session) {
      setOrg(null);
      setOrgError(null);
      setResolvingOrg(false);
      return;
    }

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

        // Create a personal workspace automatically for first-time users.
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

  if (loading || resolvingOrg) {
    return (
      <main style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center" }}>
        <p style={{ color: "var(--text-muted)" }}>Préparation de votre espace…</p>
      </main>
    );
  }

  if (!session) return <AuthScreen />;

  if (orgError || !org) {
    return (
      <main style={{ minHeight: "100vh", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 14, padding: 24 }}>
        <p role="alert" style={{ color: "var(--text-muted)", textAlign: "center" }}>
          {orgError || "Votre espace n’a pas pu être chargé."}
        </p>
        <button className="btn btn-primary" onClick={() => window.location.reload()}>Réessayer</button>
      </main>
    );
  }

  return (<>\n    {connectorNotice && <div className="connector-toast" role="status"><span className="connector-toast-mark">✓</span><span>{connectorNotice}</span><button type="button" onClick={() => setConnectorNotice(null)} aria-label="Fermer">×</button></div>}\n    <AppShell org={org} />\n  </>);
}
