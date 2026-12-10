"use client";

export function SplashScreen() {
  return (
    <main className="harmonia-splash" role="status" aria-label="Chargement de Harmonia">
      <div className="harmonia-splash-content">
        <img src="/brand/harmonia-logo.webp" alt="Harmonia" className="harmonia-splash-logo" />
        <p className="harmonia-splash-caption">Intelligence in Harmony</p>
        <div className="harmonia-loading-track" aria-hidden="true"><span /></div>
        <span className="harmonia-loading-label">Préparation de votre espace…</span>
      </div>
    </main>
  );
}
