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
            {section === "connectors" && <><OAuthConnectorsSection org={org} />{(org.role === "owner" || org.role === "admin") && <McpAgentAccessSection org={org} />}</>}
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
  tavily: "tavily",
  firecrawl: "firecrawl",
  serper: "google",
  apollo: "apollo",
  linear: "linear",
  stripe: "stripe",
  flutterwave: "flutterwave",
  paystack: "paystack",
  hunter: "hunter",
  resend: "resend",
  jira: "jira",
  ayrshare: "ayrshare",
};

function OAuthConnectorsSection({ org }: { org: Organization }) {
  const [catalog, setCatalog] = useState<import("@/lib/types").ConnectorCatalogItem[]>([]);
  const [connections, setConnections] = useState<import("@/lib/types").ConnectorConnection[]>([]);
  const [agentAccess, setAgentAccess] = useState<import("@/lib/types").ConnectorAgentAccess[]>([]);
  const [scope, setScope] = useState<"personal" | "organization">("personal");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [apiKeys, setApiKeys] = useState<Record<string, string>>({});
  const [apiKeyMetadata, setApiKeyMetadata] = useState<Record<string, Record<string, string>>>({});
  const [error, setError] = useState<string | null>(null);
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
    const apiKey = (apiKeys[provider] || "").trim();
    if (!apiKey) { setError("Saisissez une clé API pour continuer."); return; }
    const metadata = apiKeyMetadata[provider] || {};
    let credential = apiKey;
    let accountLabel: string | undefined;
    if (provider === "jira") {
      const siteUrl = (metadata.site_url || "").trim();
      const email = (metadata.email || "").trim();
      if (!siteUrl || !email) { setError("Pour Jira, indiquez l’URL du site Atlassian et l’e-mail du compte."); return; }
      credential = JSON.stringify({ site_url: siteUrl, email, api_token: apiKey });
      accountLabel = siteUrl;
    } else if (provider === "ayrshare") {
      credential = JSON.stringify({ api_key: apiKey, profile_key: (metadata.profile_key || "").trim() || null });
    }
    setBusy(provider);
    setError(null);
    try {
      await api.connectConnectorApiKey(org.id, provider, credential, scope, accountLabel);
      setApiKeys((current) => ({ ...current, [provider]: "" }));
      setApiKeyMetadata((current) => ({ ...current, [provider]: {} }));
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible d’enregistrer cette clé API.");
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
                {authorizedConnection ? (
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span style={{ fontSize: 11, color: "var(--success, #16a34a)" }}>Connecté</span>
                    {linkedForScope.map((c) => (
                      <button key={c.id} type="button" className="btn btn-ghost" style={{ fontSize: 11 }} disabled={!!busy} onClick={() => revoke(c.id)}>Déconnecter</button>
                    ))}
                  </div>
                ) : item.auth_type === "api_key" ? (
                  <div style={{ display: "flex", alignItems: "center", gap: 6, minWidth: 0, flexWrap: "wrap", justifyContent: "flex-end" }}>
                    {item.provider === "jira" && (
                      <>
                        <input aria-label="URL du site Jira" type="url" value={apiKeyMetadata.jira?.site_url || ""} onChange={(event) => setApiKeyMetadata((current) => ({ ...current, jira: { ...(current.jira || {}), site_url: event.target.value } }))} placeholder="https://espace.atlassian.net" style={{ width: 170, minWidth: 0, padding: "7px 8px", borderRadius: 7, border: "1px solid var(--border)", background: "var(--bg)", color: "var(--text)", fontSize: 11.5 }} />
                        <input aria-label="E-mail Jira" type="email" autoComplete="email" value={apiKeyMetadata.jira?.email || ""} onChange={(event) => setApiKeyMetadata((current) => ({ ...current, jira: { ...(current.jira || {}), email: event.target.value } }))} placeholder="E-mail Atlassian" style={{ width: 145, minWidth: 0, padding: "7px 8px", borderRadius: 7, border: "1px solid var(--border)", background: "var(--bg)", color: "var(--text)", fontSize: 11.5 }} />
                      </>
                    )}
                    <input
                      aria-label={item.provider === "jira" ? "Jeton API Jira" : `Clé API ${item.name}`}
                      type="password"
                      autoComplete="off"
                      value={apiKeys[item.provider] || ""}
                      onChange={(event) => setApiKeys((current) => ({ ...current, [item.provider]: event.target.value }))}
                      placeholder={item.provider === "jira" ? "Jeton API Jira" : "Clé API"}
                      style={{ width: 132, minWidth: 0, padding: "7px 8px", borderRadius: 7, border: "1px solid var(--border)", background: "var(--bg)", color: "var(--text)", fontSize: 11.5 }}
                    />
                    {item.provider === "ayrshare" && (
                      <input aria-label="Profile Key Ayrshare (facultative)" type="password" autoComplete="off" value={apiKeyMetadata.ayrshare?.profile_key || ""} onChange={(event) => setApiKeyMetadata((current) => ({ ...current, ayrshare: { ...(current.ayrshare || {}), profile_key: event.target.value } }))} placeholder="Profile Key (facultative)" style={{ width: 145, minWidth: 0, padding: "7px 8px", borderRadius: 7, border: "1px solid var(--border)", background: "var(--bg)", color: "var(--text)", fontSize: 11.5 }} />
                    )}
                    <button type="button" className="btn btn-primary" style={{ minWidth: 84 }} disabled={!!busy || !apiKeys[item.provider]?.trim() || (scope === "organization" && !canShare)} onClick={() => connectApiKey(item.provider)}>
                      {busy === item.provider ? "Enregistrement…" : "Connecter"}
                    </button>
                  </div>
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


type McpAgentDraft = { servers: string[]; tools: string[]; allowDataEgress: boolean };

function McpAgentAccessSection({ org }: { org: Organization }) {
  const [agents, setAgents] = useState<Array<{ agent_key: string; name: string; allowed_mcp_servers: string[]; config: Record<string, unknown>; requires_human_approval: boolean }>>([]);
  const [servers, setServers] = useState<Array<{ key: string; category: string; runtime_available: boolean; available_tools: string[]; readiness: string }>>([]);
  const [drafts, setDrafts] = useState<Record<string, McpAgentDraft>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function refresh() {
    try {
      const [agentRows, catalog] = await Promise.all([
        api.listRegisteredAgents(org.id),
        api.listMcpCatalog(org.id),
      ]);
      setAgents(agentRows);
      setServers(catalog.servers);
      setDrafts(Object.fromEntries(agentRows.map((agent) => [
        agent.agent_key,
        {
          servers: agent.allowed_mcp_servers || [],
          tools: Array.isArray(agent.config?.allowed_mcp_tools) ? agent.config.allowed_mcp_tools.filter((x): x is string => typeof x === "string") : [],
          allowDataEgress: agent.config?.allow_mcp_data_egress === true,
        },
      ])));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible de charger les autorisations MCP.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void refresh(); }, [org.id]);

  function toggleTool(agentKey: string, serverKey: string, toolName: string, checked: boolean) {
    setDrafts((current) => {
      const draft = current[agentKey];
      const tools = checked
        ? Array.from(new Set([...draft.tools, toolName]))
        : draft.tools.filter((name) => name !== toolName);
      const servers = checked
        ? Array.from(new Set([...draft.servers, serverKey]))
        : (tools.some((name) => name.startsWith(serverKey + "_"))
            ? draft.servers
            : draft.servers.filter((name) => name !== serverKey));
      return { ...current, [agentKey]: { ...draft, servers, tools } };
    });
  }

  async function save(agent: typeof agents[number]) {
    const draft = drafts[agent.agent_key];
    if (draft.tools.length && !draft.allowDataEgress) {
      setError("Activez le consentement d'envoi de données avant d'autoriser des outils MCP.");
      return;
    }
    setSaving(agent.agent_key);
    setError(null);
    setNotice(null);
    try {
      await api.updateRegisteredAgent(org.id, agent.agent_key, {
        allowed_mcp_servers: draft.servers,
        config: {
          ...agent.config,
          allowed_mcp_tools: draft.tools,
          allow_mcp_data_egress: draft.allowDataEgress,
        },
      });
      await refresh();
      setNotice("Autorisations MCP enregistrées pour " + agent.name + ".");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible d'enregistrer les autorisations MCP.");
    } finally {
      setSaving(null);
    }
  }

  return (
    <section style={{ marginTop: 18 }}>
      <h2 style={{ fontSize: 18, marginBottom: 6 }}>Autorisations MCP des agents</h2>
      <p style={{ color: "var(--text-faint)", fontSize: 12.5, marginBottom: 12 }}>
        Choisissez les outils de lecture accessibles à chaque agent. L'envoi de données vers un fournisseur externe exige votre consentement explicite. Les actions d'écriture restent désactivées.
      </p>
      {error && <div className="error-banner" style={{ marginBottom: 10 }}>{error}</div>}
      {notice && <div className="card" style={{ marginBottom: 10, padding: 10, color: "var(--success, #16a34a)", fontSize: 12 }}>{notice}</div>}
      {loading ? <p style={{ color: "var(--text-muted)", fontSize: 13 }}>Chargement des autorisations…</p> : (
        <div style={{ display: "grid", gap: 10 }}>
          {agents.map((agent) => {
            const draft = drafts[agent.agent_key];
            if (!draft) return null;
            const dirty = draft.tools.join("|") !== (Array.isArray(agent.config?.allowed_mcp_tools) ? agent.config.allowed_mcp_tools.join("|") : "")
              || draft.servers.join("|") !== (agent.allowed_mcp_servers || []).join("|")
              || draft.allowDataEgress !== (agent.config?.allow_mcp_data_egress === true);
            return (
              <div key={agent.agent_key} className="card" style={{ padding: 13 }}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8, alignItems: "center", marginBottom: 8 }}>
                  <strong style={{ fontSize: 13 }}>{agent.name || agent.agent_key}</strong>
                  <span style={{ color: "var(--text-faint)", fontSize: 10.5 }}>{agent.agent_key}</span>
                </div>
                <div style={{ display: "grid", gap: 7 }}>
                  {servers.filter((server) => server.runtime_available && server.available_tools.length > 0).map((server) => (
                    <div key={server.key} style={{ display: "flex", justifyContent: "space-between", gap: 8, alignItems: "center" }}>
                      <span style={{ fontSize: 12 }}>{server.key}</span>
                      {server.available_tools.map((tool) => (
                        <label key={tool} style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 11, color: "var(--text-muted)" }}>
                          <input
                            type="checkbox"
                            checked={draft.tools.includes(tool)}
                            onChange={(event) => toggleTool(agent.agent_key, server.key, tool, event.target.checked)}
                          />
                          {tool}
                        </label>
                      ))}
                    </div>
                  ))}
                </div>
                <label style={{ display: "flex", gap: 8, alignItems: "flex-start", marginTop: 12, fontSize: 11.5, color: "var(--text-muted)" }}>
                  <input
                    type="checkbox"
                    checked={draft.allowDataEgress}
                    onChange={(event) => setDrafts((current) => ({ ...current, [agent.agent_key]: { ...current[agent.agent_key], allowDataEgress: event.target.checked } }))}
                  />
                  <span>J'autorise cet agent à transmettre les extraits nécessaires de la mission aux outils externes que j'ai sélectionnés.</span>
                </label>
                <div style={{ display: "flex", justifyContent: "flex-end", marginTop: 10 }}>
                  <button type="button" className="btn btn-primary" disabled={!dirty || !!saving || (draft.tools.length > 0 && !draft.allowDataEgress)} onClick={() => save(agent)}>
                    {saving === agent.agent_key ? "Enregistrement…" : "Enregistrer"}
                  </button>
                </div>
              </div>
            );
          })}
          {agents.length === 0 && <p style={{ color: "var(--text-faint)", fontSize: 12 }}>Aucun agent dynamique disponible.</p>}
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
