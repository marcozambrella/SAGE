// Stato di una dose: icona + parola + colore (mai il colore da solo).
import type { StatoDoseDelGiorno } from "../dosi";
import Icona from "./Icona";

type Proprieta = {
  dose: { stato: StatoDoseDelGiorno; minuti_ritardo: number | null };
};

export default function EtichettaDose({ dose }: Proprieta) {
  if (dose.stato === "in_orario") {
    return (
      <span className="stato stato-buono">
        <Icona nome="spunta" dimensione={18} /> On time
      </span>
    );
  }
  if (dose.stato === "in_ritardo") {
    return (
      <span className="stato stato-attenzione">
        <Icona nome="orologio" dimensione={18} /> {dose.minuti_ritardo} min late
      </span>
    );
  }
  if (dose.stato === "saltata") {
    return (
      <span className="stato stato-critico">
        <Icona nome="chiudi" dimensione={18} /> Missed
      </span>
    );
  }
  // Marco, 13/12: una pillola possibile che la famiglia non ha ancora confermato
  if (dose.stato === "forse") {
    return (
      <span className="stato stato-forse">
        <Icona nome="pillola" dimensione={18} /> Maybe taken
      </span>
    );
  }
  // Casa propria senza telecamere: nessuno sa se l'ha presa finché la famiglia non la segna.
  if (dose.stato === "non_segnata") {
    return (
      <span className="stato stato-neutro">
        <Icona nome="orologio" dimensione={18} /> Not logged
      </span>
    );
  }
  return (
    <span className="stato stato-neutro">
      <Icona nome="orologio" dimensione={18} /> Not yet
    </span>
  );
}
