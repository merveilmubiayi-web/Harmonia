"use client";

import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { CVProfileSuggestion } from "@/lib/types";

interface CVImportSectionProps {
  onApply: (suggestion: CVProfileSuggestion) => void;
}

export function CVImportSection({ onApply }: CVImportSectionProps) {
  const [file, setFile] = useState<File | null>(null);
  const [suggestion, setSuggestion] = useState<CVProfileSuggestion | null>(null);
  const [fileName, setFileName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [applied, setApplied] = useState(false);

  async function analyze() {
    if (!file || busy) return;
    setBusy(true);
    setError(null);
    setSuggestion(null);
    setApplied(false);
    try {
      const result = await api.previewCV(file);
      setSuggestion(result.suggested_profile);
      setFileName(result.file_name);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Impossible d'analyser ce CV.");
    } finally {
      setBusy(false);
    }
  }

  const itemCount = (suggestion?.skills?.length || 0)
    + (suggestion?.experience?.length || 0)
    + (suggestion?.education?.length || 0);

  return (
    <div className="card" style={{ display: "grid", gap: 10, marginBottom: 16 }}>
      <div>
        <h3 style={{ fontSize: 14, marginBottom: 4 }}>Importer un CV</h3>
        <p style={{ color: "var(--text-faint)", fontSize: 12 }}>
          Ajoutez un PDF ou DOCX (10 Mo maximum). Harmonia extrait les informations et vous les présente avant toute modification.
        </p>
      </div>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <input
          type="file"
          accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          onChange={(event) => {
            setFile(event.target.files?.[0] || null);
            setSuggestion(null);
            setError(null);
            setApplied(false);
          }}
          style={{ flex: "1 1 220px", minWidth: 0, fontSize: 12, color: "var(--text-muted)" }}
        />
        <button type="button" className="btn btn-primary" disabled={!file || busy} onClick={analyze}>
          {busy ? "Analyse en cours…" : "Analyser le CV"}
        </button>
      </div>
      {error && <div className="error-banner" role="alert">{error}</div>}
      {suggestion && (
        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 12, display: "grid", gap: 8 }}>
          <div style={{ fontSize: 12, color: "var(--success)" }}>Analyse terminée — {fileName}</div>
          <p style={{ fontSize: 12, color: "var(--text-muted)" }}>
            {itemCount} élément(s) détecté(s). Vérifiez les informations ci-dessous avant de les importer.
          </p>
          {suggestion.headline && <div><strong style={{ fontSize: 12 }}>Titre :</strong> <span style={{ fontSize: 12 }}>{suggestion.headline}</span></div>}
          {suggestion.current_role && <div><strong style={{ fontSize: 12 }}>Poste :</strong> <span style={{ fontSize: 12 }}>{suggestion.current_role}</span></div>}
          {suggestion.company_name && <div><strong style={{ fontSize: 12 }}>Entreprise :</strong> <span style={{ fontSize: 12 }}>{suggestion.company_name}</span></div>}
          {suggestion.summary && <p style={{ fontSize: 12, whiteSpace: "pre-wrap" }}>{suggestion.summary}</p>}
          {!!suggestion.skills?.length && <div style={{ fontSize: 12 }}><strong>Compétences :</strong> {suggestion.skills.join(", ")}</div>}
          {!!suggestion.experience?.length && (
            <div style={{ display: "grid", gap: 6 }}>
              <strong style={{ fontSize: 12 }}>Expériences détectées</strong>
              {suggestion.experience.map((item, index) => (
                <div key={index} style={{ padding: 8, borderRadius: 7, background: "var(--bg-sunken)", fontSize: 12 }}>
                  <strong>{String(item.role || "Poste non précisé")}</strong>
                  {item.company ? ` · ${String(item.company)}` : ""}
                  <div style={{ color: "var(--text-faint)", marginTop: 2 }}>
                    {[item.start_date, item.end_date].filter(Boolean).map(String).join(" – ")}
                  </div>
                  {item.description != null && String(item.description).length > 0 && (
                    <p style={{ marginTop: 4, whiteSpace: "pre-wrap" }}>{String(item.description)}</p>
                  )}
                </div>
              ))}
            </div>
          )}
          {!!suggestion.education?.length && (
            <div style={{ display: "grid", gap: 6 }}>
              <strong style={{ fontSize: 12 }}>Formations détectées</strong>
              {suggestion.education.map((item, index) => (
                <div key={index} style={{ padding: 8, borderRadius: 7, background: "var(--bg-sunken)", fontSize: 12 }}>
                  <strong>{String(item.degree || "Formation non précisée")}</strong>
                  {item.institution ? ` · ${String(item.institution)}` : ""}
                  <div style={{ color: "var(--text-faint)", marginTop: 2 }}>{[item.year, item.field].filter(Boolean).map(String).join(" · ")}</div>
                </div>
              ))}
            </div>
          )}
          <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <button type="button" className="btn btn-primary" onClick={() => { onApply(suggestion); setApplied(true); }}>
              Importer les suggestions dans le formulaire
            </button>
            {applied && <span role="status" style={{ fontSize: 12, color: "var(--success)" }}>Suggestions importées. Cliquez ensuite sur « Enregistrer le profil ».</span>}
          </div>
          <p style={{ color: "var(--text-faint)", fontSize: 11 }}>
            Le fichier original n'est pas conservé. Rien n'est enregistré tant que vous ne validez pas le formulaire du profil.
          </p>
        </div>
      )}
    </div>
  );
}
