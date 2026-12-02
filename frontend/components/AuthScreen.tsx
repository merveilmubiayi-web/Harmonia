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
    setError(null);
    setNotice(null);
    setBusy(true);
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
    } finally {
      setBusy(false);
    }
  }

  function changeMode(next: "signin" | "signup" | "reset") {
    setMode(next);
    setError(null);
    setNotice(null);
    setPassword("");
    setShowPassword(false);
  }

  return (
    <main
      style={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: 24,
      }}
    >
      <div style={{ width: "100%", maxWidth: 400 }}>
        <div style={{ textAlign: "center", marginBottom: 32 }}>
          <div style={{ fontSize: 13, color: "var(--accent-strong)", letterSpacing: 1 }}>HARMONIA</div>
          <h1 style={{ fontSize: 30, marginTop: 8 }}>ATLAS</h1>
          <p style={{ color: "var(--text-muted)", marginTop: 8, fontSize: 14 }}>Intelligence in Harmony</p>
        </div>

        <form onSubmit={handleSubmit} className="card" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          {mode !== "reset" ? (
            <div style={{ display: "flex", gap: 8 }}>
              <button
                type="button"
                onClick={() => changeMode("signin")}
                className={mode === "signin" ? "btn btn-primary" : "btn btn-ghost"}
                style={{ flex: 1 }}
              >
                Connexion
              </button>
              <button
                type="button"
                onClick={() => changeMode("signup")}
                className={mode === "signup" ? "btn btn-primary" : "btn btn-ghost"}
                style={{ flex: 1 }}
              >
                Créer un compte
              </button>
            </div>
          ) : (
            <div>
              <h2 style={{ fontSize: 21 }}>Réinitialiser le mot de passe</h2>
              <p style={{ color: "var(--text-muted)", fontSize: 13, marginTop: 6 }}>
                Saisissez l’adresse e-mail de votre compte. Nous vous enverrons un lien sécurisé.
              </p>
            </div>
          )}

          <div className="field">
            <label htmlFor="email">Adresse e-mail</label>
            <input
              id="email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>

          {mode !== "reset" && (
            <div className="field">
              <label htmlFor="password">Mot de passe</label>
              <div style={{ position: "relative" }}>
                <input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  required
                  minLength={6}
                  autoComplete={mode === "signin" ? "current-password" : "new-password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  style={{ width: "100%", paddingRight: 46 }}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((visible) => !visible)}
                  aria-label={showPassword ? "Masquer le mot de passe" : "Afficher le mot de passe"}
                  aria-pressed={showPassword}
                  title={showPassword ? "Masquer le mot de passe" : "Afficher le mot de passe"}
                  style={{
                    position: "absolute",
                    right: 6,
                    top: "50%",
                    transform: "translateY(-50%)",
                    width: 34,
                    height: 34,
                    display: "grid",
                    placeItems: "center",
                    border: 0,
                    borderRadius: 4,
                    background: "transparent",
                    color: "var(--text-muted)",
                    padding: 0,
                  }}
                >
                  {showPassword ? (
                    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <path d="M3 3l18 18" />
                      <path d="M10.6 10.6a2 2 0 002.8 2.8" />
                      <path d="M9.9 5.2A10.8 10.8 0 0112 5c5 0 9 5 9 7a9.7 9.7 0 01-2.1 3.1" />
                      <path d="M6.2 6.2C3.9 7.6 2 10.1 2 12c0 2 4 7 10 7a10 10 0 003.1-.5" />
                    </svg>
                  ) : (
                    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" />
                      <circle cx="12" cy="12" r="3" />
                    </svg>
                  )}
                </button>
              </div>
            </div>
          )}

          {mode === "signin" && (
            <button
              type="button"
              onClick={() => changeMode("reset")}
              className="btn btn-ghost"
              style={{ alignSelf: "flex-end", padding: "2px 0", color: "var(--accent-strong)", fontSize: 13 }}
            >
              Mot de passe oublié ?
            </button>
          )}

          {error && <div className="error-banner">{error}</div>}
          {notice && <div className="card" role="status" style={{ fontSize: 13.5, color: "var(--success)" }}>{notice}</div>}

          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy
              ? "Un instant…"
              : mode === "signin"
                ? "Se connecter"
                : mode === "signup"
                  ? "Créer mon compte"
                  : "Envoyer le lien de réinitialisation"}
          </button>

          {mode === "reset" && (
            <button type="button" onClick={() => changeMode("signin")} className="btn btn-ghost">
              Retour à la connexion
            </button>
          )}
        </form>
      </div>
    </main>
  );
}
