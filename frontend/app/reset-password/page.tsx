"use client";

import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { supabase } from "@/lib/supabase";

export default function ResetPasswordPage() {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    supabase.auth.getSession().then(({ data, error: sessionError }) => {
      if (!active) return;
      if (sessionError) setError("Le lien est invalide ou a expiré. Demandez un nouveau lien depuis la connexion.");
      setReady(Boolean(data.session));
      if (!data.session && !sessionError) {
        setError("Ouvrez cette page depuis le lien reçu par e-mail. S’il a expiré, demandez-en un nouveau.");
      }
    });
    const { data: listener } = supabase.auth.onAuthStateChange((event, session) => {
      if (!active) return;
      if (event === "PASSWORD_RECOVERY" || session) {
        setReady(true);
        setError(null);
      }
    });
    return () => {
      active = false;
      listener.subscription.unsubscribe();
    };
  }, []);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (password.length < 6) {
      setError("Le mot de passe doit contenir au moins 6 caractères.");
      return;
    }
    if (password !== confirm) {
      setError("Les deux mots de passe ne correspondent pas.");
      return;
    }
    setBusy(true);
    try {
      const { error: updateError } = await supabase.auth.updateUser({ password });
      if (updateError) throw updateError;
      setNotice("Votre mot de passe a été modifié. Vous pouvez maintenant vous connecter.");
      window.setTimeout(() => router.replace("/"), 1400);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Impossible de modifier le mot de passe.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center", padding: 24 }}>
      <form onSubmit={handleSubmit} className="card" style={{ width: "100%", maxWidth: 400, display: "flex", flexDirection: "column", gap: 16 }}>
        <div>
          <div style={{ fontSize: 13, color: "var(--accent-strong)", letterSpacing: 1 }}>HARMONIA</div>
          <h1 style={{ fontSize: 26, marginTop: 8 }}>Nouveau mot de passe</h1>
          <p style={{ color: "var(--text-muted)", fontSize: 13, marginTop: 8 }}>Choisissez un nouveau mot de passe pour votre compte.</p>
        </div>
        <div className="field">
          <label htmlFor="new-password">Nouveau mot de passe</label>
          <input id="new-password" type={showPassword ? "text" : "password"} required minLength={6} autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="confirm-password">Confirmer le mot de passe</label>
          <input id="confirm-password" type={showPassword ? "text" : "password"} required minLength={6} autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
        </div>
        <button type="button" className="btn btn-ghost" onClick={() => setShowPassword((value) => !value)} style={{ alignSelf: "flex-start" }}>
          {showPassword ? "Masquer les mots de passe" : "Afficher les mots de passe"}
        </button>
        {error && <div className="error-banner" role="alert">{error}</div>}
        {notice && <div style={{ color: "var(--success)", fontSize: 13.5 }} role="status">{notice}</div>}
        <button type="submit" className="btn btn-primary" disabled={busy || !ready}>
          {busy ? "Enregistrement…" : "Enregistrer le nouveau mot de passe"}
        </button>
        <button type="button" className="btn btn-ghost" onClick={() => router.replace("/")}>Retour à la connexion</button>
      </form>
    </main>
  );
}
