"use client";

import { useSearchParams } from "next/navigation";
import Link from "next/link";

export default function BillingResultPage() {
  const params = useSearchParams();
  const status = params.get("status");
  const failed = status === "failed";

  return (
    <main style={{ minHeight: "100dvh", display: "grid", placeItems: "center", padding: 24, background: "var(--bg, #0b0b0c)", color: "var(--text, #fff)" }}>
      <section className="card" style={{ width: "min(100%, 480px)", padding: 24, textAlign: "center" }}>
        <div aria-hidden="true" style={{ fontSize: 34, marginBottom: 12 }}>{failed ? "!" : "✓"}</div>
        <h1 style={{ fontSize: 21, margin: "0 0 10px" }}>{failed ? "Paiement non confirmé" : "Retour du paiement reçu"}</h1>
        <p style={{ color: "var(--text-muted)", fontSize: 13, lineHeight: 1.65 }}>
          {failed
            ? "Le prestataire n'a pas confirmé le paiement. Votre abonnement n'a pas été activé. Vous pouvez revenir aux paramètres et réessayer."
            : "Harmonia vérifie la transaction auprès de CinetPay. Votre abonnement ne sera activé qu'après confirmation sécurisée du serveur. Consultez ensuite la rubrique Abonnement et paiements."}
        </p>
        <Link href="/" className="btn btn-primary" style={{ display: "inline-flex", marginTop: 12, textDecoration: "none" }}>
          Retourner à Harmonia
        </Link>
      </section>
    </main>
  );
}
