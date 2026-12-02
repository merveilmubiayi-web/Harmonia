"use client";

import { FormEvent, useState } from "react";
import { useAuth } from "@/app/providers";

export function AuthScreen() {
  const { signIn, signUp } = useAuth();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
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
      if (mode === "signin") {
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
          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              onClick={() => setMode("signin")}
              className={mode === "signin" ? "btn btn-primary" : "btn btn-ghost"}
              style={{ flex: 1 }}
            >
              Connexion
            </button>
            <button
              type="button"
              onClick={() => setMode("signup")}
              className={mode === "signup" ? "btn btn-primary" : "btn btn-ghost"}
              style={{ flex: 1 }}
            >
              Créer un compte
            </button>
          </div>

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

          <div className="field">
            <label htmlFor="password">Mot de passe</label>
            <input
              id="password"
              type="password"
              required
              minLength={6}
              autoComplete={mode === "signin" ? "current-password" : "new-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>

          {error && <div className="error-banner">{error}</div>}
          {notice && <div className="card" style={{ fontSize: 13.5, color: "var(--success)" }}>{notice}</div>}

          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? "Un instant…" : mode === "signin" ? "Se connecter" : "Créer mon compte"}
          </button>
        </form>
      </div>
    </main>
  );
}
