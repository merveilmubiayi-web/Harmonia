"use client";

import { useState } from "react";
import type { AIModelOption } from "@/lib/api";

type Props = {
  models: AIModelOption[];
  loading: boolean;
  error?: string | null;
  selectedModel: string;
  effort: string;
  onSelectModel: (id: string) => void;
  onSelectEffort: (effort: string) => void;
  onClose: () => void;
};

export function ModelPicker({ models, loading, error, selectedModel, effort, onSelectModel, onSelectEffort, onClose }: Props) {
  const [showAll, setShowAll] = useState(false);
  const recommended = models.filter((model) => /claude.*(sonnet|opus)|gpt-4|gpt-5|gemini.*(pro|flash)|deepseek.*(chat|reasoner)|grok/i.test(model.id + " " + model.name));
  const visible = showAll ? models : recommended.slice(0, 8);
  const selected = models.find((model) => model.id === selectedModel);
  const prices = (model: AIModelOption) => "Entrée " + (model.input_price_per_million == null ? "n/d" : "$" + model.input_price_per_million + "/M") + " · Sortie " + (model.output_price_per_million == null ? "n/d" : "$" + model.output_price_per_million + "/M");
  return (
    <div role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }} style={{ position: "fixed", inset: 0, zIndex: 1200, display: "flex", alignItems: "flex-end", justifyContent: "center", padding: 12, background: "rgba(0,0,0,.58)", backdropFilter: "blur(8px)" }}>
      <section role="dialog" aria-modal="true" aria-labelledby="model-picker-title" style={{ width: "min(100%, 620px)", maxHeight: "min(82svh, 720px)", overflowY: "auto", borderRadius: "24px 24px 18px 18px", padding: 20, background: "var(--bg-raised)", border: "1px solid var(--border)", boxShadow: "0 24px 80px rgba(0,0,0,.45)" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
          <h2 id="model-picker-title" style={{ fontSize: 20 }}>Choisir un modèle</h2>
          <button type="button" className="btn-ghost" onClick={onClose} aria-label="Fermer" style={{ fontSize: 24 }}>×</button>
        </div>
        <button type="button" onClick={() => onSelectModel("")} style={{ width: "100%", textAlign: "left", padding: 14, border: "1px solid var(--border)", borderRadius: 14, background: !selectedModel ? "var(--bg-sunken)" : "transparent", color: "var(--text)" }}>
          <strong>Automatique — Harmonia</strong><div style={{ color: "var(--text-muted)", fontSize: 12, marginTop: 3 }}>Utilise le modèle configuré par Harmonia si tu ne fais pas de sélection.</div>
        </button>
        <div style={{ marginTop: 16, borderRadius: 16, background: "var(--bg-sunken)", padding: "4px 14px" }}>
          <div style={{ padding: "12px 0", fontWeight: 700, fontSize: 13 }}>Modèles recommandés</div>
          {visible.map((model) => (
            <button key={model.id} type="button" onClick={() => onSelectModel(model.id)} style={{ width: "100%", textAlign: "left", display: "flex", justifyContent: "space-between", gap: 12, padding: "13px 0", border: 0, borderTop: "1px solid var(--border)", background: "transparent", color: "var(--text)" }}>
              <span style={{ minWidth: 0 }}><strong style={{ display: "block", fontSize: 15 }}>{model.name}</strong><span style={{ color: "var(--text-muted)", fontSize: 11.5 }}>{model.provider}</span></span>
              <span style={{ textAlign: "right", color: "var(--text-muted)", fontSize: 10.5 }}>{prices(model)}</span>
            </button>
          ))}
          <button type="button" onClick={() => setShowAll((value) => !value)} style={{ width: "100%", padding: "13px 0", border: 0, borderTop: "1px solid var(--border)", background: "transparent", textAlign: "left", color: "var(--accent-strong)", fontWeight: 650 }}>{showAll ? "Réduire la liste" : "Plus de modèles"} <span style={{ float: "right", color: "var(--text-muted)" }}>{models.length} disponibles　›</span></button>
          {loading && <p style={{ color: "var(--text-muted)", fontSize: 12 }}>Chargement du catalogue…</p>}
          {!loading && models.length === 0 && <p role="status" style={{ color: "var(--text-muted)", fontSize: 12, lineHeight: 1.5 }}>{error || "Catalogue indisponible. Vérifiez la configuration du fournisseur IA côté serveur."}</p>}
        </div>
        <div style={{ marginTop: 14, padding: "13px 12px", borderRadius: 14, background: "var(--bg-sunken)", fontWeight: 700 }}>Effort <span style={{ float: "right", color: "var(--text-muted)" }}>{effort === "low" ? "Faible" : effort === "medium" ? "Moyen" : effort === "high" ? "Élevé" : "Max"}</span></div>
        <div style={{ display: "flex", gap: 7, flexWrap: "wrap", marginTop: 9 }}>
          {(["low", "medium", "high", "xhigh"] as const).map((value) => <button key={value} type="button" disabled={!!selectedModel && !selected?.supports_reasoning} onClick={() => onSelectEffort(value)} style={{ flex: 1, minWidth: 66, padding: "9px 6px", borderRadius: 10, border: "1px solid var(--border)", background: effort === value ? "var(--accent)" : "transparent", color: effort === value ? "var(--accent-ink)" : "var(--text)", fontSize: 12 }}>{value === "low" ? "Faible" : value === "medium" ? "Moyen" : value === "high" ? "Élevé" : "Extrême"}</button>)}
        </div>
        {selectedModel && selected && !selected.supports_reasoning && <p style={{ color: "var(--text-muted)", fontSize: 11, marginTop: 9 }}>Ce modèle ne propose pas de réglage d’effort.</p>}
        <button type="button" onClick={onClose} style={{ width: "100%", marginTop: 16, padding: 13, border: 0, borderRadius: 13, background: "var(--bg-sunken)", color: "var(--text)", fontWeight: 650 }}>Terminé</button>
      </section>
    </div>
  );
}
