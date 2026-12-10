"use client";

import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { api, ApiError } from "@/lib/api";
import type { GitHubCodeProposal, GitHubCommitCheck, GitHubRepository, GitHubWorkspaceEntry, GitHubWorkspaceFile } from "@/lib/types";

export function DevelopmentStudio({ orgId, canCommit }: { orgId: string; canCommit: boolean }) {
  const [repositories, setRepositories] = useState<GitHubRepository[] | null>(null);
  const [repositoryId, setRepositoryId] = useState("");
  const [path, setPath] = useState("");
  const [entries, setEntries] = useState<GitHubWorkspaceEntry[] | null>(null);
  const [file, setFile] = useState<GitHubWorkspaceFile | null>(null);
  const [editedContent, setEditedContent] = useState("");
  const [commitMessage, setCommitMessage] = useState("Mise à jour depuis l’atelier Harmonia");
  const [objective, setObjective] = useState("");
  const [proposal, setProposal] = useState<GitHubCodeProposal | null>(null);
  const [suggesting, setSuggesting] = useState(false);
  const [loadingFile, setLoadingFile] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [commitUrl, setCommitUrl] = useState<string | null>(null);
  const [lastCommitSha, setLastCommitSha] = useState<string | null>(null);
  const [checks, setChecks] = useState<GitHubCommitCheck[] | null>(null);
  const [checksLoading, setChecksLoading] = useState(false);

  const selectedRepository = useMemo(
    () => repositories?.find((item) => item.full_name === repositoryId) || null,
    [repositories, repositoryId],
  );
  const dirty = !!file && editedContent !== file.content;

  useEffect(() => {
    let active = true;
    api.listGitHubRepositories(orgId)
      .then((items) => {
        if (!active) return;
        setRepositories(items);
        if (items.length) setRepositoryId(items[0].full_name);
      })
      .catch((err) => active && setError(err instanceof ApiError ? err.message : "Impossible de charger les dépôts GitHub."));
    return () => { active = false; };
  }, [orgId]);

  useEffect(() => {
    if (!selectedRepository) return;
    let active = true;
    setEntries(null);
    setFile(null);
    setEditedContent("");
    setError(null);
    setNotice(null);
    setCommitUrl(null);
    setLastCommitSha(null);
    setChecks(null);
    api.listGitHubFiles(orgId, selectedRepository.owner, selectedRepository.name, path, selectedRepository.default_branch)
      .then((items) => active && setEntries(items))
      .catch((err) => active && setError(err instanceof ApiError ? err.message : "Impossible de lire ce dossier."));
    return () => { active = false; };
  }, [orgId, selectedRepository, path]);

  async function openFile(entry: GitHubWorkspaceEntry) {
    if (entry.type !== "file" || !selectedRepository) return;
    setLoadingFile(true);
    setError(null);
    setNotice(null);
    setCommitUrl(null);
    try {
      const result = await api.readGitHubFile(
        orgId, selectedRepository.owner, selectedRepository.name, entry.path, selectedRepository.default_branch,
      );
      setFile(result);
      setEditedContent(result.content);
      setProposal(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible d'ouvrir ce fichier.");
    } finally {
      setLoadingFile(false);
    }
  }

  function openDirectory(entry: GitHubWorkspaceEntry) {
    if (entry.type === "dir") {
      setPath(entry.path);
      setFile(null);
    }
  }

  async function askAtlasForChange(objectiveOverride?: string) {
    const requestedObjective = (objectiveOverride ?? objective).trim();
    if (!file || !selectedRepository || !requestedObjective || suggesting) return;
    if (editedContent.length > 100_000) {
      setError("Le contexte envoyé à ATLAS est limité à 100 Ko. Réduisez le fichier avant de demander une proposition.");
      return;
    }
    setSuggesting(true);
    setError(null);
    setNotice(null);
    try {
      const result = await api.suggestGitHubFile(orgId, selectedRepository.owner, selectedRepository.name, {
        path: file.path,
        objective: requestedObjective,
        current_content: editedContent,
      });
      setProposal(result);
      setEditedContent(result.updated_content);
      setNotice("Codeur a préparé une proposition. Rien n'a été écrit sur GitHub.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Codeur n'a pas pu préparer ce correctif.");
    } finally {
      setSuggesting(false);
    }
  }

  async function saveFile() {
    if (!file || !selectedRepository || !dirty || !canCommit || saving) return;
    if (!window.confirm(
      `Confirmer le commit de « ${file.path} » sur la branche par défaut « ${selectedRepository.default_branch} » de ${selectedRepository.full_name} ? Cette action écrira réellement dans GitHub.`
    )) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const result = await api.commitGitHubFile(orgId, selectedRepository.owner, selectedRepository.name, {
        confirm: true,
        path: file.path,
        expected_sha: file.sha,
        content: editedContent,
        commit_message: commitMessage,
      });
      const refreshed = await api.readGitHubFile(
        orgId, selectedRepository.owner, selectedRepository.name, file.path, selectedRepository.default_branch,
      );
      setFile(refreshed);
      setEditedContent(refreshed.content);
      setCommitUrl(result.commit_url);
      setLastCommitSha(result.commit_sha);
      setNotice(`Commit confirmé : ${result.commit_sha.slice(0, 12)} sur ${result.branch}.`);
      try {
        setChecks(await api.listGitHubCommitChecks(orgId, selectedRepository.owner, selectedRepository.name, result.commit_sha));
      } catch {
        setChecks([]);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Le commit n'a pas pu être confirmé.");
    } finally {
      setSaving(false);
    }
  }

  const parentPath = path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "";

  async function refreshChecks() {
    if (!selectedRepository || !lastCommitSha || checksLoading) return;
    setChecksLoading(true);
    try {
      setChecks(await api.listGitHubCommitChecks(orgId, selectedRepository.owner, selectedRepository.name, lastCommitSha));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible de lire le résultat des tests.");
    } finally {
      setChecksLoading(false);
    }
  }

  return (
    <section style={{ height: "100%", minHeight: 0, overflowY: "auto", padding: 18, display: "flex", flexDirection: "column", gap: 14 }}>
      <header>
        <div style={{ fontSize: 11, letterSpacing: 1.2, color: "var(--accent-strong)", fontWeight: 700 }}>ATELIER DU CODEUR</div>
        <h2 style={{ fontSize: 20, margin: "5px 0" }}>Travailler dans un dépôt existant</h2>
        <p style={{ fontSize: 13, color: "var(--text-muted)", margin: 0 }}>
          Parcourez les fichiers, modifiez leur contenu et examinez votre changement avant de le confirmer.
        </p>
      </header>

      {error && <div className="error-banner">{error}</div>}
      {notice && <div className="card" style={{ borderColor: "var(--success)", fontSize: 13 }}>{notice}{commitUrl && <> · <a href={commitUrl} target="_blank" rel="noreferrer">Voir le commit GitHub</a></>}</div>}
      {lastCommitSha && (
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <strong style={{ fontSize: 12 }}>Vérifications GitHub Actions</strong>
            <button type="button" className="btn btn-ghost" onClick={refreshChecks} disabled={checksLoading} style={{ fontSize: 11 }}>{checksLoading ? "Actualisation…" : "Actualiser les tests"}</button>
          </div>
          {checks === null ? <span style={{ fontSize: 12, color: "var(--text-muted)" }}>Chargement des vérifications…</span> : checks.length === 0 ? <span style={{ fontSize: 12, color: "var(--text-muted)" }}>Aucun résultat disponible pour le moment. Le workflow peut encore démarrer.</span> : checks.map((check) => (
            <div key={check.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 8, fontSize: 12 }}>
              <div style={{ minWidth: 0, display: "flex", flexDirection: "column", gap: 3 }}>
                <span>{check.name}</span>
                {check.conclusion === "failure" && (check.output_title || check.output_summary || check.output_text) && (
                  <span style={{ color: "var(--danger)", whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{[check.output_title, check.output_summary, check.output_text].filter(Boolean).join("\\n").slice(0, 1800)}</span>
                )}
              </div>
              <span style={{ color: check.conclusion === "success" ? "var(--success)" : check.conclusion === "failure" ? "var(--danger)" : "var(--text-muted)" }}>{check.status === "completed" ? check.conclusion || "terminé" : check.status}</span>
              {check.html_url && <a href={check.html_url} target="_blank" rel="noreferrer">Logs ↗</a>}
            </div>
          ))}
          {!!checks?.some((check) => check.conclusion === "failure") && file && (
            <button type="button" className="btn btn-ghost" disabled={suggesting} onClick={() => {
              const diagnostics = checks.filter((check) => check.conclusion === "failure").map((check) =>
                [check.name, check.output_title, check.output_summary, check.output_text].filter(Boolean).join("\\n")
              ).join("\\n\\n").slice(0, 12000);
              void askAtlasForChange(`Analyse les échecs CI ci-dessous. Identifie la cause probable, corrige le fichier ouvert sans prétendre avoir exécuté les tests, et indique les vérifications à relancer.\\n\\n${diagnostics}`);
            }} style={{ alignSelf: "flex-start", fontSize: 11 }}>Analyser les échecs avec Codeur</button>
          )}
        </div>
      )}

      {repositories === null ? (
        <p style={{ color: "var(--text-muted)", fontSize: 13 }}>Connexion à GitHub…</p>
      ) : repositories.length === 0 ? (
        <div className="card" style={{ fontSize: 13, color: "var(--text-muted)" }}>Aucun dépôt accessible. Vérifiez la connexion GitHub et ses autorisations.</div>
      ) : (
        <>
          <label style={{ display: "flex", flexDirection: "column", gap: 6, maxWidth: 520, fontSize: 12, color: "var(--text-muted)" }}>
            Dépôt GitHub
            <select value={repositoryId} onChange={(event) => { setRepositoryId(event.target.value); setPath(""); setFile(null); }} style={controlStyle}>
              {repositories.map((item) => <option key={item.id} value={item.full_name}>{item.full_name}{item.private ? " · privé" : ""}</option>)}
            </select>
          </label>

          {selectedRepository && (
            <div className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
              <div>
                <strong style={{ fontSize: 13 }}>{selectedRepository.full_name}</strong>
                <div style={{ color: "var(--text-muted)", fontSize: 11, marginTop: 3 }}>Branche de travail : {selectedRepository.default_branch} · dépôt {selectedRepository.private ? "privé" : "public"}</div>
              </div>
              <a href={selectedRepository.html_url} target="_blank" rel="noreferrer" style={{ fontSize: 12 }}>Ouvrir sur GitHub ↗</a>
            </div>
          )}

          <div className="studio-layout">
            <div className="card" style={{ padding: 10, minWidth: 0 }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6, marginBottom: 8 }}>
                <strong style={{ fontSize: 12 }}>Fichiers</strong>
                <button type="button" className="btn-ghost" disabled={!path} onClick={() => setPath(parentPath)} style={{ fontSize: 11 }}>↑ Parent</button>
              </div>
              <div style={{ fontSize: 10, color: "var(--text-muted)", overflowWrap: "anywhere", marginBottom: 8 }}>{path || "/"}</div>
              {entries === null ? <p style={{ fontSize: 12, color: "var(--text-muted)" }}>Chargement…</p> : entries.length === 0 ? <p style={{ fontSize: 12, color: "var(--text-muted)" }}>Dossier vide.</p> : (
                <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                  {entries.map((entry) => (
                    <button key={entry.path} type="button" className="btn-ghost" onClick={() => entry.type === "dir" ? openDirectory(entry) : openFile(entry)} style={{ textAlign: "left", padding: "7px 6px", fontSize: 12, overflowWrap: "anywhere", background: file?.path === entry.path ? "var(--bg-sunken)" : "transparent" }}>
                      <span style={{ marginRight: 6 }}>{entry.type === "dir" ? "▸" : "·"}</span>{entry.name}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="card" style={{ padding: 12, minWidth: 0 }}>
              {!file ? (
                <div style={{ minHeight: 220, display: "grid", placeItems: "center", color: "var(--text-muted)", fontSize: 13, textAlign: "center" }}>
                  {loadingFile ? "Ouverture du fichier…" : "Sélectionnez un fichier texte pour commencer."}
                </div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 9 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                    <strong style={{ fontSize: 12, overflowWrap: "anywhere" }}>{file.path}</strong>
                    <span style={{ fontSize: 10, color: dirty ? "var(--accent-strong)" : "var(--text-muted)" }}>{dirty ? "Modifications non enregistrées" : "Synchronisé"}</span>
                  </div>
                  <textarea value={editedContent} onChange={(event) => setEditedContent(event.target.value)} spellCheck={false} style={{ ...controlStyle, minHeight: 320, resize: "vertical", fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace", fontSize: 12, lineHeight: 1.55, whiteSpace: "pre", tabSize: 2 }} />
                  <label style={{ display: "flex", flexDirection: "column", gap: 5, fontSize: 11, color: "var(--text-muted)" }}>
                    Demander à Codeur une modification
                    <textarea value={objective} onChange={(event) => setObjective(event.target.value)} rows={3} maxLength={4000} placeholder="Ex. Corrige la validation, conserve l'architecture existante et ajoute les tests nécessaires…" style={{ ...controlStyle, resize: "vertical" }} />
                  </label>
                  <button type="button" className="btn btn-ghost" disabled={!objective.trim() || suggesting} onClick={() => { void askAtlasForChange(); }} style={{ alignSelf: "flex-start", fontSize: 12 }}>
                    {suggesting ? "Codeur prépare le correctif…" : "Demander une proposition à Codeur"}
                  </button>
                  {proposal && (
                    <div className="card" style={{ display: "flex", flexDirection: "column", gap: 7, fontSize: 12 }}>
                      <strong>Proposition de Codeur</strong>
                      <p style={{ margin: 0, color: "var(--text-muted)" }}>{proposal.summary}</p>
                      {!!proposal.changes.length && <div><strong>Changements</strong><ul>{proposal.changes.map((item, index) => <li key={index}>{item}</li>)}</ul></div>}
                      {!!proposal.tests.length && <div><strong>Tests à exécuter</strong><ul>{proposal.tests.map((item, index) => <li key={index}><code>{item}</code></li>)}</ul></div>}
                      {!!proposal.risks.length && <div style={{ color: "var(--danger)" }}><strong>Risques et limites</strong><ul>{proposal.risks.map((item, index) => <li key={index}>{item}</li>)}</ul></div>}
                    </div>
                  )}
                  {dirty && (
                    <div className="studio-diff">
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontSize: 10, color: "var(--text-muted)", marginBottom: 5 }}>VERSION GITHUB</div>
                        <pre style={diffStyle}>{file.content}</pre>
                      </div>
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontSize: 10, color: "var(--accent-strong)", marginBottom: 5 }}>VOTRE MODIFICATION</div>
                        <pre style={diffStyle}>{editedContent}</pre>
                      </div>
                    </div>
                  )}
                  <label style={{ display: "flex", flexDirection: "column", gap: 5, fontSize: 11, color: "var(--text-muted)" }}>
                    Message du commit
                    <input value={commitMessage} onChange={(event) => setCommitMessage(event.target.value)} maxLength={120} style={controlStyle} />
                  </label>
                  <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                    Version ouverte : <code>{file.sha.slice(0, 12)}</code>. Le serveur vérifie cette version avant toute écriture.
                  </div>
                  {canCommit ? (
                    <button type="button" className="btn" disabled={!dirty || saving || !commitMessage.trim()} onClick={saveFile} style={{ alignSelf: "flex-start" }}>
                      {saving ? "Commit en cours…" : "Vérifier et appliquer sur GitHub"}
                    </button>
                  ) : (
                    <p style={{ fontSize: 12, color: "var(--text-muted)", margin: 0 }}>Lecture et édition locale disponibles. Un rôle autorisé à valider les actions sensibles est requis pour écrire dans GitHub.</p>
                  )}
                </div>
              )}
            </div>
          </div>
        </>
      )}
      <p style={{ fontSize: 11, color: "var(--text-faint)", margin: 0 }}>
        Protection : fichiers secrets et workflows GitHub exclus ; aucun push n'est fait sans confirmation explicite. Les changements sont commités sur la branche par défaut existante, sans créer de branche secondaire.
      </p>
    </section>
  );
}

const controlStyle: CSSProperties = {
  width: "100%",
  minWidth: 0,
  border: "1px solid var(--border)",
  borderRadius: 8,
  padding: "9px 10px",
  background: "var(--bg-raised)",
  color: "var(--text)",
  fontSize: 12,
};

const diffStyle: CSSProperties = {
  margin: 0,
  padding: 9,
  maxHeight: 220,
  overflow: "auto",
  whiteSpace: "pre-wrap",
  overflowWrap: "anywhere",
  border: "1px solid var(--border-soft)",
  borderRadius: 7,
  background: "var(--bg-sunken)",
  color: "var(--text-muted)",
  fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
  fontSize: 10,
  lineHeight: 1.5,
};
