"use client";

import { FormEvent, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Integration, IntegrationStatus, Organization } from "@/lib/types";

interface SettingsPanelProps {
  org: Organization;
  onOrgRenamed: (name: string) => void;
}

export function SettingsPanel({ org, onOrgRenamed }: SettingsPanelProps) {
  return (
    <div className="scrollbar-thin" style={{ padding: 24, overflowY: "auto", height: "100%" }}>
      <div style={{ display: "flex", flexDirection: "column", gap: 28, maxWidth: 640 }}>
        <OrganizationSection org={org} onRenamed={onOrgRenamed} />
        <OAuthConnectorsSection org={org} />
        <IntegrationsSection orgId={org.id} />
      </div>
    </div>
  );
}

function OAuthConnectorsSection({ org }: { org: Organization }) {
  const [catalog, setCatalog] = useState<import("@/lib/types").ConnectorCatalogItem[]>([]);
  const [connections, setConnections] = useState<import("@/lib/types").ConnectorConnection[]>([]);
  const [scope, setScope] = useState<"personal" | "organization">("personal");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const canShare = org.role === "owner" || org.role === "admin";

  async function refresh() {
    try {
      const [items, active] = await Promise.all([
        api.listConnectorCatalog(),
        api.listConnectorConnections(org.id),
      ]);
      setCatalog(items);
      setConnections(active);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible de charger les connecteurs.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void refresh(); }, [org.id]);

  async function connect(provider: string) {
    setBusy(provider);
    setError(null);
    try {
      const result = await api.startConnectorOAuth(org.id, provider, scope);
      window.location.assign(result.authorization_url);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible de démarrer la connexion OAuth.");
      setBusy(null);
    }
  }

  async function revoke(connectionId: string) {
    setBusy(connectionId);
    setError(null);
    try {
      await api.revokeConnector(org.id, connectionId);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Révocation impossible.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <section>
      <h2 style={{ fontSize: 18, marginBottom: 6 }}>Connecteurs externes</h2>
      <p style={{ color: "var(--text-faint)", fontSize: 12.5, marginBottom: 14 }}>
        Connectez les outils de votre organisation ou vos comptes personnels. Les agents ne voient que les connexions autorisées.
      </p>
      {error && <div className="error-banner" style={{ marginBottom: 12 }}>{error}</div>}
      <div className="card" style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginBottom: 14 }}>
        <span style={{ fontSize: 13, color: "var(--text-muted)" }}>Portée de la connexion :</span>
        <button type="button" className={scope === "personal" ? "btn btn-primary" : "btn btn-ghost"} onClick={() => setScope("personal")}>Mon compte</button>
        {canShare && <button type="button" className={scope === "organization" ? "btn btn-primary" : "btn btn-ghost"} onClick={() => setScope("organization")}>Toute l’organisation</button>}
      </div>
      {loading ? <p style={{ color: "var(--text-muted)", fontSize: 13 }}>Chargement…</p> : (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))", gap: 10 }}>
          {catalog.map((item) => {
            const linked = connections.filter((c) => c.provider === item.provider && c.status === "connected");
            const linkedForScope = linked.filter((c) => c.scope === scope);
            return (
              <div key={item.provider} className="card" style={{ display: "flex", flexDirection: "column", gap: 9 }}>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                  <strong style={{ fontSize: 14 }}>{item.name}</strong>
                  <span style={{ fontSize: 11, color: linked.length ? "var(--success, #16a34a)" : "var(--text-faint)" }}>
                    {linked.length ? "Connecté" : "Non connecté"}
                  </span>
                </div>
                <div style={{ color: "var(--text-faint)", fontSize: 11.5 }}>{item.category} · {item.actions.join(", ")}</div>
                {linked.map((connection) => (
                  <div key={connection.id} style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    {connection.scope === "organization" ? "Organisation" : "Personnel"} · {connection.account_label || "Compte autorisé"}
                    <button type="button" className="btn btn-ghost" style={{ marginLeft: 8, fontSize: 11 }} disabled={busy === connection.id || (connection.scope === "organization" && !canShare)} onClick={() => revoke(connection.id)}>Déconnecter</button>
                  </div>
                ))}
                <button type="button" className="btn btn-primary" style={{ marginTop: "auto" }} disabled={!!busy || (scope === "organization" && !canShare) || linkedForScope.length > 0} onClick={() => connect(item.provider)}>
                  {busy === item.provider ? "Redirection…" : linkedForScope.length ? "Déjà connecté" : "Connecter"}
                </button>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}

function OrganizationSection({ org, onRenamed }: { org: Organization; onRenamed: (name: string) => void }) {
  const [name, setName] = useState(org.name);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canRename = org.role === "owner" || org.role === "admin";

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed || trimmed === org.name || saving) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await api.updateOrganization(org.id, trimmed);
      onRenamed(updated.name);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Renommage impossible.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section>
      <h2 style={{ fontSize: 18, marginBottom: 14 }}>Organisation</h2>
      <form onSubmit={handleSubmit} className="card" style={{ display: "flex", gap: 10 }}>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          disabled={!canRename}
          style={{
            flex: 1,
            background: "var(--bg-sunken)",
            border: "1px solid var(--border)",
            borderRadius: 6,
            padding: "10px 12px",
          }}
        />
        {canRename && (
          <button type="submit" className="btn btn-primary" disabled={saving || !name.trim() || name.trim() === org.name}>
            Renommer
          </button>
        )}
      </form>
      {!canRename && (
        <p style={{ color: "var(--text-faint)", fontSize: 12.5, marginTop: 6 }}>
          Seuls le propriétaire et les administrateurs peuvent renommer l&rsquo;organisation.
        </p>
      )}
      {error && (
        <div className="error-banner" style={{ marginTop: 10 }}>
          {error}
        </div>
      )}
    </section>
  );
}

const STATUS_OPTIONS: { value: IntegrationStatus; label: string }[] = [
  { value: "not_configured", label: "Non configuré" },
  { value: "connected", label: "Connecté" },
  { value: "error", label: "En erreur" },
  { value: "disconnected", label: "Déconnecté" },
];

function IntegrationsSection({ orgId }: { orgId: string }) {
  const [integrations, setIntegrations] = useState<Integration[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [provider, setProvider] = useState("");
  const [secretReference, setSecretReference] = useState("");
  const [creating, setCreating] = useState(false);

  async function refresh() {
    try {
      setIntegrations(await api.listIntegrations(orgId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Chargement impossible.");
    }
  }

  useEffect(() => {
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId]);

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    if (!provider.trim() || creating) return;
    setCreating(true);
    setError(null);
    try {
      await api.createIntegration(orgId, provider.trim().toLowerCase(), secretReference.trim() || undefined);
      setProvider("");
      setSecretReference("");
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Création impossible.");
    } finally {
      setCreating(false);
    }
  }

  async function changeStatus(integration: Integration, status: IntegrationStatus) {
    setError(null);
    try {
      await api.updateIntegration(orgId, integration.id, { status });
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Modification impossible.");
    }
  }

  async function remove(integration: Integration) {
    setError(null);
    try {
      await api.deleteIntegration(orgId, integration.id);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Suppression impossible.");
    }
  }

  return (
    <section>
      <h2 style={{ fontSize: 18, marginBottom: 6 }}>Ancien registre technique</h2>
      <p style={{ color: "var(--text-faint)", fontSize: 12.5, marginBottom: 14 }}>
        Cette liste enregistre quels connecteurs existent et leur état — aucun n&rsquo;exécute encore d&rsquo;action
        réelle. La référence de secret est un nom (variable d&rsquo;environnement, chemin de coffre…), jamais le
        secret lui-même.
      </p>

      {error && (
        <div className="error-banner" style={{ marginBottom: 12 }}>
          {error}
        </div>
      )}

      <form onSubmit={handleCreate} className="card" style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 14 }}>
        <input
          placeholder="Nom du connecteur (ex. gmail)"
          value={provider}
          onChange={(e) => setProvider(e.target.value)}
          style={{
            flex: "1 1 160px",
            background: "var(--bg-sunken)",
            border: "1px solid var(--border)",
            borderRadius: 6,
            padding: "9px 11px",
            fontSize: 13.5,
          }}
        />
        <input
          placeholder="Référence de secret (facultatif)"
          value={secretReference}
          onChange={(e) => setSecretReference(e.target.value)}
          style={{
            flex: "1 1 200px",
            background: "var(--bg-sunken)",
            border: "1px solid var(--border)",
            borderRadius: 6,
            padding: "9px 11px",
            fontSize: 13.5,
          }}
        />
        <button type="submit" className="btn btn-primary" disabled={creating || !provider.trim()}>
          Ajouter
        </button>
      </form>

      {integrations === null ? (
        <p style={{ color: "var(--text-muted)", fontSize: 13.5 }}>Chargement…</p>
      ) : integrations.length === 0 ? (
        <p style={{ color: "var(--text-muted)", fontSize: 13.5 }}>Aucun connecteur enregistré.</p>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          {integrations.map((i) => (
            <div key={i.id} className="card" style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
              <div style={{ flex: 1, minWidth: 120 }}>
                <div style={{ fontWeight: 500, fontSize: 13.5 }}>{i.provider}</div>
                {i.secret_reference && (
                  <div style={{ fontSize: 12, color: "var(--text-faint)" }}>{i.secret_reference}</div>
                )}
              </div>
              <select
                value={i.status}
                onChange={(e) => changeStatus(i, e.target.value as IntegrationStatus)}
                style={{ background: "var(--bg-sunken)", border: "1px solid var(--border)", borderRadius: 6, padding: "6px 10px", fontSize: 13 }}
              >
                {STATUS_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
              <button className="btn btn-ghost" style={{ fontSize: 13 }} onClick={() => remove(i)}>
                Retirer
              </button>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
