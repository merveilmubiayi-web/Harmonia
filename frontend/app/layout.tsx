import type { Metadata } from "next";
import "./globals.css";
import { AuthProvider } from "./providers";

export const metadata: Metadata = {
  title: "HARMONIA — ATLAS",
  description: "Intelligence in Harmony — votre équipe d'agents IA.",
  icons: { icon: "/brand/harmonia-mark.webp", shortcut: "/brand/harmonia-mark.webp", apple: "/brand/harmonia-mark.webp" },
  applicationName: "Harmonia",
  manifest: "/manifest.webmanifest",
  appleWebApp: { capable: true, statusBarStyle: "black-translucent", title: "Harmonia" },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="fr">
      <body>
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
