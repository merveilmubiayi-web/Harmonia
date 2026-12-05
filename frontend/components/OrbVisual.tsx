"use client";

/**
 * Approximation CSS de l'orbe en dégradé du concept visuel : plusieurs taches
 * radiales violet/magenta/or superposées, floutées, avec une légère dérive et
 * rotation. Ce n'est pas un rendu 3D identique à l'image de référence — pas de
 * dépendance WebGL ajoutée pour un seul visuel — mais la palette, la forme et le
 * mouvement visent le même esprit.
 */
export function OrbVisual({ size = 220 }: { size?: number }) {
  return (
    <div
      aria-hidden
      style={{
        width: size,
        height: size,
        position: "relative",
        margin: "0 auto",
      }}
    >
      <div
        style={{
          position: "absolute",
          inset: "8%",
          borderRadius: "50%",
          background:
            "radial-gradient(circle at 30% 30%, #f5a623 0%, transparent 55%), " +
            "radial-gradient(circle at 70% 35%, #e94fa1 0%, transparent 55%), " +
            "radial-gradient(circle at 50% 70%, #8b5cf6 0%, transparent 60%)",
          filter: "blur(18px) saturate(1.3)",
          animation: "orb-drift 9s ease-in-out infinite",
        }}
      />
      <div
        style={{
          position: "absolute",
          inset: "22%",
          borderRadius: "50%",
          background: "conic-gradient(from 0deg, #8b5cf6, #e94fa1, #f5a623, #8b5cf6)",
          filter: "blur(2px)",
          opacity: 0.85,
          animation: "orb-spin 14s linear infinite",
          maskImage: "radial-gradient(circle, black 55%, transparent 78%)",
          WebkitMaskImage: "radial-gradient(circle, black 55%, transparent 78%)",
        }}
      />
      <div
        style={{
          position: "absolute",
          inset: 0,
          borderRadius: "50%",
          boxShadow: "0 0 70px 10px rgba(233, 79, 161, 0.25), 0 0 120px 30px rgba(139, 92, 246, 0.15)",
        }}
      />
      <style>{`
        @media (prefers-reduced-motion: reduce) {
          div[aria-hidden] * { animation: none !important; }
        }
      `}</style>
    </div>
  );
}
