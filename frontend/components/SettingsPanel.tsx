"use client";

import { FormEvent, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Integration, IntegrationStatus, Organization } from "@/lib/types";
import { PersonalProfileSection } from "./PersonalProfileSection";

interface SettingsPanelProps {
  org: Organization;
  onOrgRenamed: (name: string) => void;
}

type SettingsSection = "overview" | "profile" | "connectors" | "organization" | "billing";

export function SettingsPanel({ org, onOrgRenamed }: SettingsPanelProps) {
  const [section, setSection] = useState<SettingsSection>("overview");

  return (
    <div className="scrollbar-thin" style={{ padding: 20, overflowY: "auto", height: "100%" }}>
      <div style={{ display: "flex", flexDirection: "column", gap: 16, maxWidth: 680, margin: "0 auto" }}>
        {section === "overview" ? (
          <>
            <div>
              <h2 style={{ fontSize: 20, marginBottom: 5 }}>Paramètres</h2>
              <p style={{ color: "var(--text-faint)", fontSize: 13, margin: 0 }}>Gérez votre profil et les services reliés à Harmonia.</p>
            </div>
            <SettingsOption title="Profil professionnel" description="Ajouter ou modifier votre parcours, vos compétences et vos préférences." onClick={() => setSection("profile")} />
            <SettingsOption title="Connecteurs" description="Relier GitHub, Google Drive, Gmail et vos autres outils." onClick={() => setSection("connectors")} />
            <SettingsOption title="Organisation" description="Gérer le nom et les informations de votre espace de travail." onClick={() => setSection("organization")} />
            {org.role === "owner" && <SettingsOption title="Abonnement et paiements" description="Consulter les offres Harmonia et payer en USD ou CDF." onClick={() => setSection("billing")} />}
          </>
        ) : (
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setSection("overview")} style={{ alignSelf: "flex-start", padding: "6px 0", color: "var(--text-muted)" }}>← Retour aux paramètres</button>
            {section === "profile" && <PersonalProfileSection />}
            {section === "connectors" && <OAuthConnectorsSection org={org} />}
            {section === "organization" && <OrganizationSection org={org} onRenamed={onOrgRenamed} />}
            {section === "billing" && <BillingSection org={org} />}
          </>
        )}
      </div>
    </div>
  );
}

function SettingsOption({ title, description, onClick }: { title: string; description: string; onClick: () => void }) {
  return (
    <button type="button" className="card" onClick={onClick} style={{ display: "flex", alignItems: "center", gap: 14, width: "100%", textAlign: "left", cursor: "pointer", padding: 17 }}>
      <span style={{ flex: 1, minWidth: 0 }}>
        <span style={{ display: "block", fontSize: 14, fontWeight: 600 }}>{title}</span>
        <span style={{ display: "block", color: "var(--text-faint)", fontSize: 12.5, marginTop: 3 }}>{description}</span>
      </span>
      <span aria-hidden="true" style={{ color: "var(--text-faint)", fontSize: 20 }}>›</span>
    </button>
  );
}

const CONNECTOR_LOGOS: Record<string, string> = {
  google_drive: "google-drive",
  gmail: "gmail",
  google_calendar: "googlecalendar",
  microsoft_365: "microsoft",
  slack: "slack",
  notion: "notion",
  hubspot: "hubspot",
  github: "github",
  linkedin: "linkedin",
};

function OAuthConnectorsSection({ org }: { org: Organization }) {
  const [catalog, setCatalog] = useState<import("@/lib/types").ConnectorCatalogItem[]>([]);
  const [connections, setConnections] = useState<import("@/lib/types").ConnectorConnection[]>([]);
  const [agentAccess, setAgentAccess] = useState<import("@/lib/types").ConnectorAgentAccess[]>([]);
  const [scope, setScope] = useState<"personal" | "organization">("personal");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [apiKeyProvider, setApiKeyProvider] = useState<string | null>(null);
  const [apiKeyValues, setApiKeyValues] = useState<Record<string, string>>({});
  const canShare = org.role === "owner" || org.role === "admin";

  async function refresh() {
    try {
      const [items, active, access] = await Promise.all([
        api.listConnectorCatalog(),
        api.listConnectorConnections(org.id),
        api.listConnectorAgentAccess(org.id),
      ]);
      setCatalog(items);
      setConnections(active);
      setAgentAccess(access);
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

  async function connectApiKey(provider: string) {
    setBusy(provider);
    setError(null);
    try {
      await api.connectApiKeyConnector(org.id, provider, scope, apiKeyValues);
      setApiKeyValues({});
      setApiKeyProvider(null);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible d'enregistrer la clé API.");
    } finally {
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
        Reliez vos outils à Harmonia. Les agents accèdent uniquement aux comptes autorisés.
      </p>
      {error && <div className="error-banner" style={{ marginBottom: 12 }}>{error}</div>}
      <div className="card" style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginBottom: 14 }}>
        <span style={{ fontSize: 13, color: "var(--text-muted)" }}>Connexion :</span>
        <button type="button" className={scope === "personal" ? "btn btn-primary" : "btn btn-ghost"} onClick={() => setScope("personal")}>Mon compte</button>
        {canShare && <button type="button" className={scope === "organization" ? "btn btn-primary" : "btn btn-ghost"} onClick={() => setScope("organization")}>Toute l’organisation</button>}
      </div>
      {loading ? <p style={{ color: "var(--text-muted)", fontSize: 13 }}>Chargement…</p> : (
        <div className="card" style={{ padding: 0, overflow: "hidden" }}>
          {[...catalog].sort((a, b) => {
            const aReady = a.configured !== false || connections.some((c) => c.provider === a.provider && c.status === "connected");
            const bReady = b.configured !== false || connections.some((c) => c.provider === b.provider && c.status === "connected");
            return Number(bReady) - Number(aReady);
          }).map((item, index, ordered) => {
            const linked = connections.filter((c) => c.provider === item.provider && c.status === "connected");
            const linkedForScope = linked.filter((c) => c.scope === scope);
            const authorizedConnection = linkedForScope.find((connection) =>
              item.scopes.every((requiredScope) => connection.granted_scopes.includes(requiredScope))
            );
            const needsScopeUpgrade = linkedForScope.length > 0 && !authorizedConnection;
            const logo = CONNECTOR_LOGOS[item.provider];
            return (
              <div key={item.provider} style={{
                display: "flex", alignItems: "center", gap: 12, padding: "13px 14px",
                borderBottom: index === ordered.length - 1 ? "none" : "1px solid var(--border)",
              }}>
                <div style={{ width: 38, height: 38, flex: "0 0 38px", borderRadius: 10, background: "var(--bg-sunken)", border: "1px solid var(--border)", display: "grid", placeItems: "center" }}>
                  {logo ? <img src={`https://cdn.simpleicons.org/${logo}`} alt="" width="21" height="21" loading="lazy" /> : <span aria-hidden="true">{item.name.slice(0, 1)}</span>}
                </div>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontSize: 13.5, fontWeight: 600 }}>{item.name}</div>
                  <div style={{ fontSize: 11.5, color: "var(--text-faint)", marginTop: 2 }}>
                    {linked.length ? linked.map((c) => c.account_label || (c.scope === "organization" ? "Organisation" : "Compte personnel")).join(" · ") : item.category}
                  </div>
                </div>
                {authorizedConnection && !(item.auth_type === "api_key" && apiKeyProvider === item.provider) ? (
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span style={{ fontSize: 11, color: "var(--success, #16a34a)" }}>Connecté</span>
                    {item.auth_type === "api_key" && (
                      <button type="button" className="btn btn-ghost" style={{ fontSize: 11 }} disabled={!!busy} onClick={() => { setApiKeyProvider(item.provider); setApiKeyValues({}); }}>Remplacer la clé</button>
                    )}
                    {linkedForScope.map((c) => (
                      <button key={c.id} type="button" className="btn btn-ghost" style={{ fontSize: 11 }} disabled={!!busy} onClick={() => revoke(c.id)}>Déconnecter</button>
                    ))}
                  </div>
                ) : item.auth_type === "api_key" && apiKeyProvider === item.provider ? (
                  <form onSubmit={(event) => { event.preventDefault(); void connectApiKey(item.provider); }} style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", justifyContent: "flex-end", maxWidth: 300 }}>
                    {item.credential_fields?.map((field) => (
                      <input
                        key={field.name}
                        type={field.input_type}
                        autoComplete="off"
                        aria-label={field.label}
                        placeholder={field.label}
                        value={apiKeyValues[field.name] || ""}
                        onChange={(event) => setApiKeyValues((current) => ({ ...current, [field.name]: event.target.value }))}
                        style={{ width: 150, minWidth: 0, padding: "7px 9px", borderRadius: 7, border: "1px solid var(--border)", background: "var(--bg-sunken)", color: "var(--text)" }}
                      />
                    ))}
                    <button type="submit" className="btn btn-primary" style={{ minWidth: 92 }} disabled={!!busy || (scope === "organization" && !canShare) || (item.credential_fields || []).some((field) => !(apiKeyValues[field.name] || "").trim())}>
                      {busy === item.provider ? "Enregistrement…" : "Enregistrer"}
                    </button>
                    <button type="button" className="btn btn-ghost" onClick={() => { setApiKeyProvider(null); setApiKeyValues({}); }}>Annuler</button>
                  </form>
                ) : item.auth_type === "api_key" ? (
                  <button type="button" className="btn btn-primary" style={{ minWidth: 100 }} disabled={!!busy || (scope === "organization" && !canShare)} onClick={() => { setApiKeyProvider(item.provider); setApiKeyValues({}); }}>
                    {linkedForScope.length ? "Remplacer la clé" : "Configurer"}
                  </button>
                ) : item.configured === false ? (
                  <span title={item.setup_note || "Identifiants OAuth à configurer côté serveur"} style={{ fontSize: 11, color: "var(--text-faint)", whiteSpace: "nowrap" }}>À configurer</span>
                ) : needsScopeUpgrade ? (
                  <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
                    <span style={{ fontSize: 10.5, color: "var(--warning, #b7791f)" }}>Autorisation à actualiser</span>
                    <button type="button" className="btn btn-primary" style={{ minWidth: 92 }} disabled={!!busy} onClick={() => connect(item.provider)}>
                      {busy === item.provider ? "Connexion…" : "Reconnecter"}
                    </button>
                  </div>
                ) : (
                  <button type="button" className="btn btn-primary" style={{ minWidth: 100 }} disabled={!!busy || (scope === "organization" && !canShare)} onClick={() => connect(item.provider)}>
                    {busy === item.provider ? "Connexion…" : "Connecter"}
                  </button>
                )}
              </div>
            );
          })}
          {catalog.length === 0 && <p style={{ padding: 16, color: "var(--text-muted)", fontSize: 13 }}>Aucun connecteur disponible.</p>}
        </div>
      )}
      {agentAccess.length > 0 && (
        <div className="card" style={{ marginTop: 16, padding: 16 }}>
          <h3 style={{ fontSize: 15, margin: "0 0 5px" }}>Accès des agents</h3>
          <p style={{ color: "var(--text-faint)", fontSize: 11.5, margin: "0 0 12px" }}>
            Politique de moindre privilège définie côté serveur. Les écritures externes affichées ici passent toujours par une approbation humaine.
          </p>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 9 }}>
            {agentAccess.map((agent) => (
              <div key={agent.agent_key} style={{ border: "1px solid var(--border)", borderRadius: 9, padding: 11 }}>
                <strong style={{ fontSize: 12.5 }}>{agent.agent_key}</strong>
                <div style={{ color: "var(--text-faint)", fontSize: 10.5, marginTop: 7 }}>Lecture</div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 5, marginTop: 4 }}>
                  {agent.read_providers.map((provider) => (
                    <span key={provider} style={{ background: "var(--bg-sunken)", borderRadius: 5, padding: "3px 6px", fontSize: 10.5 }}>
                      {catalog.find((item) => item.provider === provider)?.name || provider}
                    </span>
                  ))}
                </div>
                <div style={{ color: "var(--text-faint)", fontSize: 10.5, marginTop: 8 }}>Écritures autorisées</div>
                {agent.write_actions.length ? (
                  <div style={{ display: "flex", flexDirection: "column", gap: 4, marginTop: 4 }}>
                    {agent.write_actions.map((action) => (
                      <div key={`${action.provider}.${action.operation}`} style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
                        <span style={{ fontSize: 10.5 }}>{catalog.find((item) => item.provider === action.provider)?.name || action.provider} · {action.operation}</span>
                        {action.approval_required && <span style={{ color: "var(--warning, #b7791f)", fontSize: 9.5, whiteSpace: "nowrap" }}>Validation</span>}
                      </div>
                    ))}
                  </div>
                ) : <span style={{ color: "var(--text-faint)", fontSize: 10.5 }}>Aucune écriture autorisée</span>}
              </div>
            ))}
          </div>
        </div>
      )}

    </section>
  );
}


function BillingSection({ org }: { org: Organization }) {
  const [plans, setPlans] = useState<import("@/lib/api").BillingPlan[]>([]);
  const [subscription, setSubscription] = useState<import("@/lib/api").BillingSubscription | null>(null);
  const [currency, setCurrency] = useState<"USD" | "CDF">("USD");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([api.listBillingPlans(), api.getBillingSubscription(org.id)])
      .then(([items, current]) => {
        if (!active) return;
        setPlans(items);
        setSubscription(current);
      })
      .catch((err) => {
        if (active) setError(err instanceof ApiError ? err.message : "Impossible de charger la facturation.");
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [org.id]);

  async function subscribe(planId: string) {
    if (busy) return;
    setBusy(planId);
    setError(null);
    try {
      const checkout = await api.createBillingCheckout(org.id, planId, currency);
      const url = new URL(checkout.checkout_url);
      if (url.protocol !== "https:") throw new Error("Adresse de paiement non sécurisée.");
      window.location.assign(url.toString());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : "Impossible de démarrer le paiement.");
      setBusy(null);
    }
  }

  const formatPrice = (amount: number) => new Intl.NumberFormat("fr-CD", {
    style: "currency", currency, maximumFractionDigits: 0,
  }).format(amount);

  return (
    <section>
      <h2 style={{ fontSize: 18, marginBottom: 6 }}>Abonnement Harmonia</h2>
      <p style={{ color: "var(--text-faint)", fontSize: 12.5, marginBottom: 14 }}>
        Les tarifs sont proposés dans les deux devises. Le paiement est confirmé par CinetPay avant l'activation.
      </p>
      {error && <div className="error-banner" role="alert" style={{ marginBottom: 12 }}>{error}</div>}
      {subscription && (
        <div className="card" style={{ marginBottom: 14 }}>
          <strong>Abonnement actif : {subscription.plan_name}</strong>
          <div style={{ color: "var(--text-faint)", fontSize: 12, marginTop: 5 }}>
            Payé en {subscription.currency} · échéance {new Date(subscription.expires_at).toLocaleDateString("fr-CD")}
          </div>
        </div>
      )}
      <div className="card" style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 14 }}>
        <span style={{ fontSize: 12, color: "var(--text-muted)" }}>Devise :</span>
        <button type="button" className={currency === "USD" ? "btn btn-primary" : "btn btn-ghost"} onClick={() => setCurrency("USD")}>USD ($)</button>
        <button type="button" className={currency === "CDF" ? "btn btn-primary" : "btn btn-ghost"} onClick={() => setCurrency("CDF")}>CDF (FC)</button>
      </div>
      {loading ? <p style={{ color: "var(--text-muted)", fontSize: 13 }}>Chargement des offres…</p> : plans.length === 0 ? (
        <div className="card" style={{ color: "var(--text-muted)", fontSize: 13 }}>
          Les offres sont en préparation. Les paiements réels ne seront activés qu'après configuration des tarifs et des clés CinetPay.
        </div>
      ) : (
        <div style={{ display: "grid", gap: 10 }}>
          {plans.map((plan) => (
            <div className="card" key={plan.id} style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
              <div style={{ flex: 1, minWidth: 180 }}>
                <strong style={{ fontSize: 14 }}>{plan.name}</strong>
                <p style={{ color: "var(--text-faint)", fontSize: 12, margin: "4px 0 0" }}>{plan.description}</p>
                <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 6 }}>{plan.billing_period === "year" ? "Facturation annuelle" : "Facturation mensuelle"}</div>
              </div>
              <strong style={{ fontSize: 17, whiteSpace: "nowrap" }}>{formatPrice(currency === "USD" ? plan.price_usd : plan.price_cdf)}</strong>
              <button type="button" className="btn btn-primary" disabled={!!busy} onClick={() => subscribe(plan.id)}>
                {busy === plan.id ? "Préparation…" : "S'abonner"}
              </button>
            </div>
          ))}
        </div>
      )}
      <p style={{ color: "var(--text-faint)", fontSize: 11, marginTop: 12 }}>
        Le retour depuis la page de paiement ne suffit pas à activer l'abonnement : Harmonia attend la confirmation sécurisée du serveur CinetPay.
      </p>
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
