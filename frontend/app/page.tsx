"use client";

import { useEffect, useState } from "react";
import { useAuth } from "./providers";
import { AuthScreen } from "@/components/AuthScreen";
import { OrgScreen } from "@/components/OrgScreen";
import { AppShell } from "@/components/AppShell";
import { api } from "@/lib/api";
import type { Organization } from "@/lib/types";

const ACTIVE_ORG_KEY = "harmonia.activeOrganizationId";

export default function Home() {
  const { session, loading } = useAuth();
  const [org, setOrg] = useState<Organization | null>(null);
  const [restoringOrg, setRestoringOrg] = useState(true);

  useEffect(() => {
    let active = true;
    if (loading) return;
    if (!session) {
      setOrg(null);
      setRestoringOrg(false);
      return;
    }

    setRestoringOrg(true);
    const savedOrgId = window.sessionStorage.getItem(ACTIVE_ORG_KEY);
    if (!savedOrgId) {
      setRestoringOrg(false);
      return;
    }

    api.listOrganizations()
      .then((organizations) => {
        if (!active) return;
        const savedOrg = organizations.find((item) => item.id === savedOrgId);
        if (savedOrg) setOrg(savedOrg);
        else window.sessionStorage.removeItem(ACTIVE_ORG_KEY);
      })
      .catch(() => {
        if (active) window.sessionStorage.removeItem(ACTIVE_ORG_KEY);
      })
      .finally(() => {
        if (active) setRestoringOrg(false);
      });

    return () => { active = false; };
  }, [session, loading]);

  function selectOrganization(nextOrg: Organization) {
    window.sessionStorage.setItem(ACTIVE_ORG_KEY, nextOrg.id);
    setOrg(nextOrg);
  }

  function leaveOrganization() {
    window.sessionStorage.removeItem(ACTIVE_ORG_KEY);
    window.sessionStorage.removeItem(`harmonia.navigation.${org?.id || ""}`);
    setOrg(null);
  }

  if (loading || restoringOrg) {
    return (
      <main style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center" }}>
        <p style={{ color: "var(--text-muted)" }}>Chargement de votre espace…</p>
      </main>
    );
  }

  if (!session) return <AuthScreen />;
  if (!org) return <OrgScreen onSelect={selectOrganization} />;

  return <AppShell org={org} onLeaveOrg={leaveOrganization} />;
}
