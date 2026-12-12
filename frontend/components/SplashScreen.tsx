"use client";

export function SplashScreen() {
  return (
    <main className="harmonia-splash" role="status" aria-label="Chargement de Harmonia">
      <div className="harmonia-splash-content">
        <img src="/brand/harmonia-logo.webp" alt="Harmonia" className="harmonia-splash-logo" />
        <p className="harmonia-splash-caption">Intelligence in Harmony</p>
        <div
          className="harmonia-splash-progress"
          role="progressbar"
          aria-label="Chargement de l’application"
          aria-valuetext="Chargement en cours"
        >
          <span />
        </div>
        <span className="harmonia-splash-loading">Préparation de votre espace…</span>
      </div>
      <style jsx>{`
        .harmonia-splash-progress {
          width: min(220px, 62vw);
          height: 3px;
          margin: 28px auto 0;
          overflow: hidden;
          border-radius: 999px;
          background: rgba(255,255,255,.12);
        }
        .harmonia-splash-progress span {
          display: block;
          width: 38%;
          height: 100%;
          border-radius: inherit;
          background: linear-gradient(90deg, #9b72f4, #e94fa1, #f5a623);
          animation: harmonia-loading 1.35s ease-in-out infinite;
          will-change: transform;
        }
        .harmonia-splash-loading {
          display: block;
          margin-top: 12px;
          color: rgba(243,241,249,.58);
          font-size: 11px;
          letter-spacing: .04em;
        }
        @keyframes harmonia-loading {
          from { transform: translateX(-110%); }
          to { transform: translateX(280%); }
        }
        @media (prefers-reduced-motion: reduce) {
          .harmonia-splash-progress span { animation: none; width: 72%; }
        }
      `}</style>
    </main>
  );
}
