"use client";

import { useState } from "react";
import { useAuth } from "./providers";
import { AuthScreen } from "@/components/AuthScreen";
import { OrgScreen } from "@/components/OrgScreen";
import { Workspace } from "@/components/Workspace";
import type { Organization } from "@/lib/types";

export default function Home() {
  const { session, loading } = useAuth();
  const [org, setOrg] = useState<Organization | null>(null);

  if (loading) {
    return (
      <main style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center" }}>
        <p style={{ color: "var(--text-muted)" }}>Chargement…</p>
      </main>
    );
  }

  if (!session) {
    return <AuthScreen />;
  }

  if (!org) {
    return <OrgScreen onSelect={setOrg} />;
  }

  return <Workspace org={org} onLeaveOrg={() => setOrg(null)} />;
}
