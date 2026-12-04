import CarteDecision from "./CarteDecision";
import CarteEntretien from "./CarteEntretien";
import CarteTri from "./CarteTri";
import type { CarteProps } from "./types";

/** Carte candidat par défaut du tableau : choisit la carte de la colonne. */
export default function CarteKanban(props: CarteProps) {
  if (props.colonne === "entretien") return <CarteEntretien {...props} />;
  if (props.colonne === "decision") return <CarteDecision {...props} />;
  return <CarteTri {...props} />;
}
