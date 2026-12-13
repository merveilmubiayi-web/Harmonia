"use client";

import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { api, ApiError } from "@/lib/api";
import type {
  GitHubBatchProposal, GitHubRepository, GitHubWorkspaceEntry, GitHubWorkspaceFile,
  WorkspaceCodeDraft, WorkspaceCodeValidation, ClaudeCodeurRun,
} from "@/lib/types";

type SelectedFile = { path: string; sha: string; content: string };
const control: CSSProperties = {
  width: "100%", minWidth: 0, border: "1px solid var(--border)", borderRadius: 8,
  padding: "9px 10px", background: "var(--bg-raised)", color: "var(--text)", fontSize: 12,
};

export function DevelopmentStudioBatch({ orgId, canCommit }: { orgId: string; canCommit: boolean }) {
  const [repositories, setRepositories] = useState<GitHubRepository[]>([]);
  const [repositoryName, setRepositoryName] = useState("");
  const [path, setPath] = useState("");
  const [entries, setEntries] = useState<GitHubWorkspaceEntry[]>([]);
  const [selectedFiles, setSelectedFiles] = useState<SelectedFile[]>([]);
  const [objective, setObjective] = useState("");
  const [proposal, setProposal] = useState<GitHubBatchProposal | null>(null);
  const [drafts, setDrafts] = useState<WorkspaceCodeDraft[]>([]);
  const [draft, setDraft] = useState<WorkspaceCodeDraft | null>(null);
  const [baseSha, setBaseSha] = useState("");
  const [validation, setValidation] = useState<WorkspaceCodeValidation | null>(null);
  const [commitMessage, setCommitMessage] = useState("Livraison groupée préparée par Codeur");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [claudeRun, setClaudeRun] = useState<ClaudeCodeurRun | null>(null);
  const [claudeBusy, setClaudeBusy] = useState(false);

  const repository = useMemo(
    () => repositories.find((item) => item.full_name === repositoryName) || null,
    [repositories, repositoryName],
  );

  useEffect(() => {
    let active = true;
    Promise.all([api.listGitHubRepositories(orgId), api.listWorkspaceDrafts(orgId)])
      .then(([repos, saved]) => {
        if (!active) return;
        setRepositories(repos);
        setDrafts(saved);
        if (repos.length) setRepositoryName(repos[0].full_name);
      })
      .catch((err) => active && setError(err instanceof ApiError ? err.message : "Impossible de charger l'atelier Codeur."));
    return () => { active = false; };
  }, [orgId]);

  useEffect(() => {
    if (!repository) return;
    let active = true;
    setEntries([]);
    api.listGitHubFiles(orgId, repository.owner, repository.name, path, repository.default_branch)
      .then((items) => active && setEntries(items))
      .catch((err) => active && setError(err instanceof ApiError ? err.message : "Impossible de lire le dépôt."));
    return () => { active = false; };
  }, [orgId, repository, path]);

  useEffect(() => {
    if (!claudeRun || !["queued", "running"].includes(claudeRun.status)) return;
    let active = true;
    let refreshing = false;
    const refresh = async () => {
      if (refreshing) return;
      refreshing = true;
      try {
        const latest = await api.getClaudeCodeurRun(orgId, claudeRun.id);
        if (active) setClaudeRun(latest);
      } catch (err) {
        if (active) setError(err instanceof ApiError ? err.message : "Impossible de récupérer le résultat de Claude Codeur.");
      } finally {
        refreshing = false;
      }
    };
    const interval = window.setInterval(() => void refresh(), 6000);
    void refresh();
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, [orgId, claudeRun?.id, claudeRun?.status]);

  async function toggleFile(entry: GitHubWorkspaceEntry) {
    if (!repository || entry.type !== "file") {
      if (entry.type === "dir") setPath(entry.path);
      return;
    }
    if (selectedFiles.some((f) => f.path === entry.path)) {
      setSelectedFiles((prev) => prev.filter((f) => f.path !== entry.path));
      return;
    }
    if (selectedFiles.length >= 20) {
      setError("Un lot peut contenir au maximum 20 fichiers.");
      return;
    }
    setBusy("file");
    setError(null);
    try {
      const file = await api.readGitHubFile(orgId, repository.owner, repository.name, entry.path, repository.default_branch);
      setSelectedFiles((prev) => [...prev, { path: file.path, sha: file.sha, content: file.content }]);
      setProposal(null);
      setDraft(null);
      setValidation(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible de charger le fichier sélectionné.");
    } finally {
      setBusy("");
    }
  }

  async function startClaudeRun() {
    if (!repository || objective.trim().length < 10 || claudeBusy) return;
    setClaudeBusy(true);
    setError(null);
    setNotice(null);
    try {
      const started = await api.startClaudeCodeur(
        orgId, repository.owner, repository.name, repository.default_branch, objective.trim(),
      );
      const run = await api.getClaudeCodeurRun(orgId, started.run_id);
      setClaudeRun(run);
      setNotice(started.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible de lancer Claude Codeur.");
    } finally {
      setClaudeBusy(false);
    }
  }

  async function propose() {
    if (!repository || !objective.trim() || !selectedFiles.length || busy) return;
    setBusy("proposal");
    setError(null);
    setNotice(null);
    try {
      const head = await api.getGitHubBranchHead(orgId, repository.owner, repository.name, repository.default_branch);
      const result = await api.proposeGitHubBatch(orgId, repository.owner, repository.name, {
        objective, files: selectedFiles,
      });
      setBaseSha(head.sha);
      setProposal(result);
      setSelectedFiles(result.files.map((f) => ({
        path: f.path, sha: f.expected_sha, content: f.content,
      })));
      setDraft(null);
      setValidation(null);
      setNotice(`Proposition multi-fichiers prête sur ${repository.default_branch}. Aucun fichier GitHub n'a été modifié.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Codeur n'a pas pu préparer le lot.");
    } finally {
      setBusy("");
    }
  }

  function editProposedFile(filePath: string, content: string) {
    setProposal((prev) => prev ? ({
      ...prev,
      files: prev.files.map((f) => f.path === filePath ? { ...f, content } : f),
    }) : prev);
    setSelectedFiles((prev) => prev.map((f) => f.path === filePath ? { ...f, content } : f));
    setDraft(null);
    setValidation(null);
  }

  async function saveDraft() {
    if (!repository || !proposal || !baseSha || busy) return;
    setBusy("save");
    setError(null);
    try {
      const saved = await api.createWorkspaceDraft(orgId, repository.owner, repository.name, {
        branch: repository.default_branch,
        base_sha: baseSha,
        objective,
        files: proposal.files,
        changes: proposal.changes,
        tests: proposal.tests,
        risks: proposal.risks,
      });
      setDraft(saved);
      setValidation(null);
      setDrafts((prev) => [saved, ...prev.filter((item) => item.id !== saved.id)]);
      setNotice("Brouillon enregistré dans Harmonia. Tu peux fermer la page et le reprendre plus tard.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "La sauvegarde du brouillon a échoué.");
    } finally {
      setBusy("");
    }
  }

  async function restoreDraft(item: WorkspaceCodeDraft) {
    setBusy("restore");
    setError(null);
    try {
      const saved = await api.getWorkspaceDraft(orgId, item.id);
      setDraft(saved);
      setDrafts((prev) => [saved, ...prev.filter((x) => x.id !== saved.id)]);
      setRepositoryName(`${saved.repository_owner}/${saved.repository_name}`);
      setObjective(saved.objective);
      setBaseSha(saved.base_sha);
      setProposal({
        summary: "Brouillon restauré depuis le stockage Harmonia.",
        files: saved.files,
        changes: saved.changes,
        tests: saved.tests,
        risks: saved.risks,
      });
      setSelectedFiles(saved.files.map((f) => ({ path: f.path, sha: f.expected_sha, content: f.content })));
      setValidation(null);
      setNotice("Brouillon restauré. Les fichiers et l'objectif ont été récupérés.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible de restaurer ce brouillon.");
    } finally {
      setBusy("");
    }
  }

  async function validateDraft() {
    if (!draft || busy) return;
    setBusy("validate");
    setError(null);
    try {
      const result = await api.validateWorkspaceDraft(orgId, draft.id);
      setNotice(result.message);
      const status = await api.getWorkspaceValidation(orgId, draft.id);
      setValidation(status);
      setDrafts((prev) => prev.map((item) => item.id === draft.id ? { ...item, validation_status: status.status } : item));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible de lancer la validation isolée. Vérifiez l'autorisation Actions du connecteur GitHub.");
    } finally {
      setBusy("");
    }
  }

  async function refreshValidation() {
    if (!draft || busy) return;
    setBusy("logs");
    setError(null);
    try {
      const status = await api.getWorkspaceValidation(orgId, draft.id);
      setValidation(status);
      setDrafts((prev) => prev.map((item) => item.id === draft.id ? { ...item, validation_status: status.status } : item));
      setNotice(status.status === "success" ? "Tous les contrôles isolés sont réussis." :
        status.status === "failure" ? "La validation a échoué. Les journaux détaillés sont disponibles ci-dessous pour corriger et relancer." :
        `Validation : ${status.status}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible de récupérer les journaux.");
    } finally {
      setBusy("");
    }
  }

  async function askCodeurToFix() {
    if (!draft || !validation || validation.status !== "failure" || !repository || busy) return;
    const diagnosticTail = validation.logs.slice(-3000);
    const correctionObjective = `Analyse les journaux de validation isolée ci-dessous. Identifie la cause réelle, corrige les fichiers concernés en conservant l'architecture et indique les tests à relancer. Ne prétends pas que les tests sont réussis.\\n\\nÉchec CI :\\n${diagnosticTail}`;
    setBusy("repair");
    setError(null);
    try {
      const result = await api.proposeGitHubBatch(orgId, repository.owner, repository.name, {
        objective: correctionObjective.slice(0, 3900),
        files: selectedFiles,
      });
      setProposal(result);
      setSelectedFiles(result.files.map((file) => ({
        path: file.path, sha: file.expected_sha, content: file.content,
      })));
      setObjective(correctionObjective.slice(0, 3900));
      setDraft(null);
      setValidation(null);
      setBaseSha((await api.getGitHubBranchHead(orgId, repository.owner, repository.name, repository.default_branch)).sha);
      setNotice("Codeur a préparé un correctif à partir des journaux. Enregistre ce nouveau brouillon puis relance les tests isolés.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Codeur n'a pas pu analyser les journaux et préparer un correctif.");
    } finally {
      setBusy("");
    }
  }

  async function commitDraft() {
    if (!draft || !validation || validation.status !== "success" || !canCommit || busy) return;
    if (!window.confirm(
      `Confirmer la livraison atomique de ${draft.files.length} fichiers sur ${draft.repository_owner}/${draft.repository_name} · ${draft.base_branch} ? Cette action écrit réellement sur GitHub.`
    )) return;
    setBusy("commit");
    setError(null);
    try {
      const result = await api.commitWorkspaceDraft(orgId, draft.id, { confirm: true, commit_message: commitMessage });
      setNotice(`Pull request créée : ${result.pull_request_url}`);
      setDraft({ ...draft, committed_sha: result.commit_sha, work_branch: result.branch, pull_request_url: result.pull_request_url });
      setDrafts((prev) => prev.map((item) => item.id === draft.id ? { ...item, committed_sha: result.commit_sha, work_branch: result.branch, pull_request_url: result.pull_request_url } : item));
      if (result.pull_request_url) window.open(result.pull_request_url, "_blank", "noopener,noreferrer");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "La livraison groupée a échoué.");
    } finally {
      setBusy("");
    }
  }

  async function removeDraft(item: WorkspaceCodeDraft) {
    if (!window.confirm("Supprimer définitivement ce brouillon sauvegardé ?")) return;
    try {
      await api.deleteWorkspaceDraft(orgId, item.id);
      setDrafts((prev) => prev.filter((x) => x.id !== item.id));
      if (draft?.id === item.id) setDraft(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Suppression du brouillon impossible.");
    }
  }

  const parentPath = path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "";
  return (
    <section style={{ height: "100%", minHeight: 0, overflowY: "auto", padding: 18, display: "flex", flexDirection: "column", gap: 14 }}>
      <header>
        <div style={{ fontSize: 11, letterSpacing: 1.2, color: "var(--accent-strong)", fontWeight: 700 }}>ATELIER DU CODEUR</div>
        <h2 style={{ fontSize: 20, margin: "5px 0" }}>Développement multi-fichiers</h2>
        <p style={{ fontSize: 13, color: "var(--text-muted)", margin: 0 }}>
          Codeur peut préparer un lot de fichiers ou lancer Claude Code sur le dépôt complet dans un runner temporaire. Les modifications validées sont livrées dans une pull request sur une branche dédiée ; aucune écriture directe sur main, aucune fusion ni aucun déploiement automatique.
        </p>
      </header>
      {error && <div className="error-banner">{error}</div>}
      {notice && <div className="card" style={{ fontSize: 12, borderColor: "var(--success)" }}>{notice}</div>}

      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 9 }}>
        <strong style={{ fontSize: 13 }}>1. Préparer une proposition</strong>
        <label style={{ fontSize: 11, color: "var(--text-muted)" }}>Dépôt GitHub
          <select value={repositoryName} onChange={(e) => { setRepositoryName(e.target.value); setPath(""); setSelectedFiles([]); setProposal(null); setDraft(null); setValidation(null); }} style={control}>
            {repositories.map((item) => <option key={item.id} value={item.full_name}>{item.full_name}</option>)}
          </select>
        </label>
        {repository && <div style={{ fontSize: 11, color: "var(--text-muted)" }}>Branche cible : {repository.default_branch} · maximum 20 fichiers par lot.</div>}
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <button className="btn btn-ghost" type="button" disabled={!path} onClick={() => setPath(parentPath)}>↑ Dossier parent</button>
          <span style={{ fontSize: 11, color: "var(--text-muted)" }}>{path || "/"}</span>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(210px,1fr))", gap: 12 }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            {entries.map((entry) => (
              <button key={entry.path} type="button" className="btn-ghost" disabled={busy === "file"}
                onClick={() => void toggleFile(entry)} style={{ textAlign: "left", padding: "6px 8px", fontSize: 11 }}>
                {entry.type === "dir" ? "📁" : selectedFiles.some((f) => f.path === entry.path) ? "☑" : "□"} {entry.name}
              </button>
            ))}
            {!entries.length && <span style={{ fontSize: 11, color: "var(--text-muted)" }}>Dossier vide ou chargement…</span>}
          </div>
          <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
            <strong>Fichiers dans le lot ({selectedFiles.length}/20)</strong>
            {selectedFiles.map((file) => <div key={file.path} style={{ display: "flex", justifyContent: "space-between", gap: 8, padding: "4px 0" }}>
              <span style={{ overflowWrap: "anywhere" }}>{file.path}</span>
              <button type="button" className="btn-ghost" onClick={() => setSelectedFiles((prev) => prev.filter((f) => f.path !== file.path))}>Retirer</button>
            </div>)}
          </div>
        </div>
        <label style={{ fontSize: 11, color: "var(--text-muted)" }}>Objectif confié à Codeur
          <textarea value={objective} onChange={(e) => { setObjective(e.target.value); setDraft(null); setValidation(null); }} rows={3} maxLength={4000} style={{ ...control, resize: "vertical" }} placeholder="Décris le résultat attendu, les contraintes et les comportements à préserver…" />
        </label>
        <button type="button" className="btn" disabled={!selectedFiles.length || objective.trim().length < 5 || !!busy}
          onClick={() => void propose()}>{busy === "proposal" ? "Codeur analyse les fichiers…" : "Générer la proposition multi-fichiers"}</button>
        <button type="button" className="btn btn-primary" disabled={!repository || objective.trim().length < 10 || claudeBusy || !!busy}
          onClick={() => void startClaudeRun()}>{claudeBusy ? "Lancement de Claude Codeur…" : "Lancer Claude Codeur sur le dépôt complet"}</button>
        <span style={{ fontSize: 10.5, color: "var(--text-muted)" }}>Runner GitHub éphémère · branche dédiée · plafond de 5 USD par exécution · PR obligatoire pour livrer.</span>
      </div>

      {claudeRun && (
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 9 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <strong style={{ fontSize: 13 }}>Claude Codeur · {claudeRun.repository_owner}/{claudeRun.repository_name}</strong>
            <span style={{ fontSize: 11, fontWeight: 650, color: claudeRun.status === "success" ? "var(--success)" : claudeRun.status === "failure" ? "var(--danger)" : "var(--accent-strong)" }}>
              {claudeRun.status === "queued" ? "En attente du runner" : claudeRun.status === "running" ? "Exécution en cours" : claudeRun.status === "success" ? "Tests réussis · PR créée" : "Échec"}
            </span>
          </div>
          <div style={{ fontSize: 10.5, color: "var(--text-muted)" }}>Branche : {claudeRun.work_branch} · source {claudeRun.base_sha.slice(0, 10)}</div>
          {claudeRun.summary && <p style={{ fontSize: 12, margin: 0, whiteSpace: "pre-wrap" }}>{claudeRun.summary}</p>}
          {claudeRun.pull_request_url && <a href={claudeRun.pull_request_url} target="_blank" rel="noreferrer" style={{ fontSize: 12 }}>Ouvrir la pull request GitHub ↗</a>}
          {!!claudeRun.tests_run.length && <div><strong style={{ fontSize: 11 }}>Validations</strong>{claudeRun.tests_run.map((item, index) => <div key={index} style={{ fontSize: 11, color: "var(--text-muted)" }}>{item}</div>)}</div>}
          {!!claudeRun.blockers.length && <div style={{ color: "var(--danger)", fontSize: 11 }}>{claudeRun.blockers.map((item, index) => <div key={index}>{item}</div>)}</div>}
          {!!claudeRun.report?.files?.length && <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            <strong style={{ fontSize: 11 }}>Fichiers générés ({claudeRun.report.files.length})</strong>
            {claudeRun.report.files.map((file) => <details key={file.path}>
              <summary style={{ cursor: "pointer", fontSize: 11 }}>{file.path}</summary>
              <pre className="scrollbar-thin" style={{ maxHeight: 320, overflow: "auto", whiteSpace: "pre-wrap", overflowWrap: "anywhere", fontSize: 10, padding: 10, background: "var(--bg-sunken)", borderRadius: 8 }}>{file.content}</pre>
            </details>)}
          </div>}
        </div>
      )}
      {proposal && (
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <strong style={{ fontSize: 13 }}>2. Examiner le lot proposé</strong>
          <p style={{ margin: 0, fontSize: 12, color: "var(--text-muted)" }}>{proposal.summary}</p>
          {proposal.files.map((file) => <div key={file.path} style={{ display: "flex", flexDirection: "column", gap: 5 }}>
            <strong style={{ fontSize: 12 }}>{file.path}</strong>
            {file.summary && <span style={{ fontSize: 11, color: "var(--text-muted)" }}>{file.summary}</span>}
            <textarea spellCheck={false} value={file.content} onChange={(e) => editProposedFile(file.path, e.target.value)}
              style={{ ...control, minHeight: 180, resize: "vertical", fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace", fontSize: 11, lineHeight: 1.5 }} />
          </div>)}
          {!!proposal.changes.length && <div><strong style={{ fontSize: 12 }}>Changements</strong><ul style={{ fontSize: 12 }}>{proposal.changes.map((x,i)=><li key={i}>{x}</li>)}</ul></div>}
          {!!proposal.tests.length && <div><strong style={{ fontSize: 12 }}>Tests prévus</strong><ul style={{ fontSize: 12 }}>{proposal.tests.map((x,i)=><li key={i}><code>{x}</code></li>)}</ul></div>}
          {!!proposal.risks.length && <div style={{ color: "var(--danger)" }}><strong style={{ fontSize: 12 }}>Risques</strong><ul style={{ fontSize: 12 }}>{proposal.risks.map((x,i)=><li key={i}>{x}</li>)}</ul></div>}
          <button type="button" className="btn" disabled={!!busy || !!draft} onClick={() => void saveDraft()}>
            {busy === "save" ? "Sauvegarde…" : draft ? "Brouillon sauvegardé" : "Sauvegarder le travail en cours"}
          </button>
        </div>
      )}

      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 9 }}>
        <strong style={{ fontSize: 13 }}>3. Brouillons sauvegardés</strong>
        {!drafts.length ? <span style={{ fontSize: 12, color: "var(--text-muted)" }}>Aucun brouillon pour le moment.</span> :
          drafts.map((item) => <div key={item.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap", borderBottom: "1px solid var(--border-soft)", padding: "6px 0" }}>
            <div style={{ minWidth: 0 }}>
              <strong style={{ fontSize: 12 }}>{item.repository_owner}/{item.repository_name}</strong>
              <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{item.files.length} fichiers · {new Date(item.updated_at).toLocaleString()} · {item.validation_status}</div>
            </div>
            <div style={{ display: "flex", gap: 5 }}>
              <button type="button" className="btn btn-ghost" onClick={() => void restoreDraft(item)} disabled={!!busy}>Reprendre</button>
              <button type="button" className="btn btn-ghost" onClick={() => void removeDraft(item)}>Supprimer</button>
            </div>
          </div>)}
      </div>

      {draft && (
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <strong style={{ fontSize: 13 }}>4. Tester et livrer le lot sauvegardé</strong>
          <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{draft.repository_owner}/{draft.repository_name} · {draft.base_branch} · {draft.files.length} fichiers · source {draft.base_sha.slice(0,12)}</div>
          {draft.committed_sha && <div style={{ color: "var(--success)", fontSize: 12 }}>Pull request créée · commit {draft.committed_sha.slice(0,12)} {draft.work_branch ? `· ${draft.work_branch}` : ""} {draft.pull_request_url && <>· <a href={draft.pull_request_url} target="_blank" rel="noreferrer">Ouvrir la PR ↗</a></>}</div>}
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="btn" disabled={!!busy || !!draft.committed_sha} onClick={() => void validateDraft()}>{busy === "validate" ? "Lancement…" : "Exécuter les tests isolés"}</button>
            <button type="button" className="btn btn-ghost" disabled={!!busy} onClick={() => void refreshValidation()}>{busy === "logs" ? "Récupération…" : "Récupérer le statut et les journaux"}</button>
          </div>
          {validation && <>
            <div style={{ fontSize: 12 }}>État : <strong>{validation.status}</strong> {validation.run?.url && <>· <a href={validation.run.url} target="_blank" rel="noreferrer">Ouvrir le run GitHub ↗</a></>}</div>
            {validation.jobs.map((job,i)=><div key={i} style={{ fontSize: 11, display: "flex", justifyContent: "space-between", gap: 8 }}><span>{job.name}</span><span>{job.conclusion || job.status}</span></div>)}
            {!!validation.logs && <details><summary style={{ cursor: "pointer", fontSize: 12 }}>Journaux détaillés de Codeur</summary><pre style={{ maxHeight: 360, overflow: "auto", whiteSpace: "pre-wrap", overflowWrap: "anywhere", fontSize: 10, padding: 10, background: "var(--bg-sunken)", borderRadius: 8 }}>{validation.logs}</pre></details>}
            {validation.status === "failure" && proposal && (
              <button type="button" className="btn btn-ghost" disabled={!!busy} onClick={() => void askCodeurToFix()}>
                {busy === "repair" ? "Codeur analyse les journaux…" : "Analyser les erreurs et proposer un correctif"}
              </button>
            )}
          </>}
          <label style={{ fontSize: 11, color: "var(--text-muted)" }}>Titre de la pull request
            <input value={commitMessage} onChange={(e) => setCommitMessage(e.target.value)} maxLength={120} style={control} />
          </label>
          <button type="button" className="btn" disabled={!canCommit || !!busy || validation?.status !== "success" || !!draft.committed_sha}
            onClick={() => void commitDraft()}>{busy === "commit" ? "Création de la PR…" : "Créer la pull request sur GitHub"}</button>
          {!canCommit && <span style={{ fontSize: 11, color: "var(--text-muted)" }}>Un rôle OWNER, ADMIN ou APPROVER est requis pour livrer.</span>}
          <span style={{ fontSize: 10, color: "var(--text-muted)" }}>La validation s'exécute sur un runner temporaire sans permission d'écriture. Après réussite des tests et confirmation explicite, Harmonia crée une branche et une pull request ; la branche principale n'est jamais modifiée directement.</span>
        </div>
      )}
    </section>
  );
}
