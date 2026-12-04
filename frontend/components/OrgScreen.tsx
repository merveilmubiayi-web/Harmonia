"use client";

import { FormEvent, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Organization } from "@/lib/types";
import { useAuth } from "@/app/providers";

export function OrgScreen({ onSelect }: { onSelect: (org: Organization) => void }) {
  const { signOut } = useAuth();
  const [orgs, setOrgs] = useState<Organization[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [newName, setNewName] = useState("");
  const [creating, setCreating] = useState(false);

  async function refresh() {
    try {
      const list = await api.listOrganizations();
      setOrgs(list);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible de charger vos organisations.");
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    const name = newName.trim();
    if (!name || creating) return;
    setCreating(true);
    setError(null);
    try {
      const org = await api.createOrganization(name);
      onSelect({ ...org, role: "owner" });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Création impossible.");
    } finally {
      setCreating(false);
    }
  }

  return (
    <main style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center", padding: 24 }}>
      <div style={{ width: "100%", maxWidth: 480, display: "flex", flexDirection: "column", gap: 20 }}>
        <div className="brand-wordmark" style={{ justifyContent: "center", marginBottom: 4 }}>
          <span className="brand-mark" />
          HARMONIA
        </div>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
          <h1 style={{ fontSize: 22 }}>Vos organisations</h1>
          <button className="btn btn-ghost" onClick={() => signOut()} style={{ fontSize: 13 }}>
            Se déconnecter
          </button>
        </div>

        {error && <div className="error-banner">{error}</div>}

        {orgs === null ? (
          <p style={{ color: "var(--text-muted)" }}>Chargement…</p>
        ) : orgs.length === 0 ? (
          <p style={{ color: "var(--text-muted)" }}>
            Aucune organisation pour l&rsquo;instant. Créez la première ci-dessous pour commencer à travailler avec ATLAS.
          </p>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {orgs.map((org) => (
              <button
                key={org.id}
                onClick={() => onSelect(org)}
                className="card"
                style={{ textAlign: "left", display: "flex", justifyContent: "space-between", alignItems: "center" }}
              >
                <span style={{ fontWeight: 600 }}>{org.name}</span>
                <span style={{ color: "var(--text-muted)", fontSize: 13 }}>{roleLabel(org.role)}</span>
              </button>
            ))}
          </div>
        )}

        <form onSubmit={handleCreate} className="card" style={{ display: "flex", gap: 10 }}>
          <input
            placeholder="Nom de la nouvelle organisation"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            style={{
              flex: 1,
              background: "var(--bg-sunken)",
              border: "1px solid var(--border)",
              borderRadius: 6,
              padding: "10px 12px",
            }}
          />
          <button type="submit" className="btn btn-primary" disabled={creating || !newName.trim()}>
            Créer
          </button>
        </form>
      </div>
    </main>
  );
}

function roleLabel(role: string): string {
  switch (role) {
    case "owner":
      return "Propriétaire";
    case "admin":
      return "Administrateur";
    case "approver":
      return "Approbateur";
    default:
      return "Membre";
  }
}
