import type { ReactNode } from "react";

// Layout candidat minimal : aucun en-tête ni navigation recruteur (le cadre est dans CandidateShell,
// car il dépend de la langue choisie). Le lien est privé : pas d'indexation.
export const metadata = {
  title: "Pré-entretien / Pre-interview · Orvane",
  description: "Pré-entretien · Pre-interview",
  robots: { index: false, follow: false },
};

export const viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: "#f3eee4",
};

export default function EntretienLayout({ children }: { children: ReactNode }) {
  return <>{children}</>;
}
