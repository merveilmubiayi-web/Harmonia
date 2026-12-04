"use client";

import { FormEvent, useState } from "react";
import { useAuth } from "@/app/providers";
import { supabase } from "@/lib/supabase";

export function AuthScreen() {
  const { signIn, signUp } = useAuth();
  const [mode, setMode] = useState<"signin" | "signup" | "reset">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError(null); setNotice(null); setBusy(true);
    try {
      if (mode === "reset") {
        const { error: resetError } = await supabase.auth.resetPasswordForEmail(email, {
          redirectTo: `${window.location.origin}/reset-password`,
        });
        if (resetError) throw resetError;
        setNotice("Si cette adresse possède un compte, un lien de réinitialisation vient de lui être envoyé. Vérifiez aussi vos courriers indésirables.");
      } else if (mode === "signin") {
        await signIn(email, password);
      } else {
        const outcome = await signUp(email, password);
        if (outcome === "check_email") {
          setNotice("Compte créé. Vérifiez votre boîte mail pour confirmer l'adresse avant de vous connecter.");
          setMode("signin");
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Une erreur est survenue.");
    } finally { setBusy(false); }
  }

  function changeMode(next: "signin" | "signup" | "reset") {
    setMode(next); setError(null); setNotice(null); setPassword(""); setShowPassword(false);
  }

  return (
    <main className="auth-shell">
      <header className="auth-topbar">
        <a className="auth-brand" href="/" aria-label="Harmonia accueil">
          <span className="brand-mark">✧</span><span><b>HARMONIA</b><small>ATLAS</small></span>
        </a>
        <div className="auth-top-actions"><span>FR</span><span aria-hidden="true">ⓘ</span></div>
      </header>
      <section className="auth-layout">
        <div className="auth-story">
          <div className="atlas-orb" aria-hidden="true"><span /><i /><b /></div>
          <p className="auth-eyebrow">HARMONIA</p>
          <h1>ATLAS</h1>
          <h2>Intelligence in Harmony</h2>
          <p className="auth-description">L'intelligence artificielle au service de vos missions<br className="desktop-only" /> et de la gestion d'équipe.</p>
        </div>

        <div className="auth-form-side">
          <form onSubmit={handleSubmit} className="auth-card">
            {mode !== "reset" ? (
              <div className="auth-tabs">
                <button type="button" onClick={() => changeMode("signin")} className={mode === "signin" ? "active" : ""}>Connexion</button>
                <button type="button" onClick={() => changeMode("signup")} className={mode === "signup" ? "active" : ""}>Créer un compte</button>
              </div>
            ) : (
              <div className="auth-reset-heading"><h2>Réinitialiser le mot de passe</h2><p>Saisissez l’adresse e-mail de votre compte. Nous vous enverrons un lien sécurisé.</p></div>
            )}

            <label className="auth-label" htmlFor="email">Adresse e-mail</label>
            <div className="auth-input-wrap"><span aria-hidden="true">✉</span><input id="email" type="email" required autoComplete="email" placeholder="Entrez votre adresse e-mail" value={email} onChange={e => setEmail(e.target.value)} /></div>

            {mode !== "reset" && <>
              <label className="auth-label" htmlFor="password">Mot de passe</label>
              <div className="auth-input-wrap"><span aria-hidden="true">♙</span><input id="password" type={showPassword ? "text" : "password"} required minLength={6} autoComplete={mode === "signin" ? "current-password" : "new-password"} placeholder="Votre mot de passe" value={password} onChange={e => setPassword(e.target.value)} /><button type="button" className="password-toggle" onClick={() => setShowPassword(v => !v)} aria-label={showPassword ? "Masquer le mot de passe" : "Afficher le mot de passe"}>{showPassword ? "◉" : "◎"}</button></div>
            </>}

            {mode === "signin" && <button type="button" className="forgot-link" onClick={() => changeMode("reset")}>Mot de passe oublié ?</button>}
            {error && <div className="error-banner">{error}</div>}
            {notice && <div className="auth-notice" role="status">{notice}</div>}
            <button type="submit" className="auth-submit" disabled={busy}>{busy ? "Un instant…" : mode === "signin" ? "Se connecter" : mode === "signup" ? "Créer mon compte" : "Envoyer le lien de réinitialisation"}</button>
            {mode === "reset" && <button type="button" className="auth-back" onClick={() => changeMode("signin")}>Retour à la connexion</button>}
            {mode !== "reset" && <><div className="auth-divider"><span>Ou continuer avec</span></div><div className="auth-social"><button type="button" disabled title="Connexion Google non configurée">Google</button><button type="button" disabled title="Connexion Apple non configurée">Apple</button></div></>}
            <p className="auth-legal">Besoin d'aide ?<br /><span>Conditions d'utilisation&nbsp; · &nbsp;Politique de confidentialité</span></p>
          </form>
        </div>
      </section>
    </main>
  );
}
