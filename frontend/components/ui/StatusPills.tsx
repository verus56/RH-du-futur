import type { EtatPreEntretien, VerdictCode } from "@/lib/types";
import {
  PRE_ENTRETIEN_LABEL,
  PRE_ENTRETIEN_TONE,
  VERDICT_ICON,
  VERDICT_LABEL,
  VERDICT_TONE,
} from "../ficheUtils";
import { Badge } from "./Badge";

export function VerdictPill({ verdict }: { verdict: VerdictCode }) {
  return (
    <Badge tone={VERDICT_TONE[verdict]} icon={VERDICT_ICON[verdict]}>
      {VERDICT_LABEL[verdict]}
    </Badge>
  );
}

export function PreEntretienPill({ etat }: { etat: EtatPreEntretien }) {
  return (
    <Badge tone={PRE_ENTRETIEN_TONE[etat]} icon={etat === "termine" ? "check" : etat === "en_cours" ? "mic" : "link"}>
      {PRE_ENTRETIEN_LABEL[etat]}
    </Badge>
  );
}
