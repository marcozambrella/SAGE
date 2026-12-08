// Una riga corta degli elenchi del giorno (Water, Food, Medications): ora, icona, cosa e, sotto, le etichette.
// Se l'ha segnata la famiglia c'è "Logged by family" e il pulsante per toglierla.
import type { ReactNode } from "react";
import { orario } from "../formato";
import { useUnita } from "../unita";
import EtichettaAMano from "./EtichettaAMano";
import Icona, { type NomeIcona } from "./Icona";

type Proprieta = {
  // "HH:MM" a 24 ore: la riga la mostra nell'unità della casa ("8:07 AM" con quella americana).
  ora: string;
  icona: NomeIcona;
  titolo: string;
  dettaglio?: string;
  // Etichette sotto il titolo (stato della dose, quanto ha mangiato...).
  sotto?: ReactNode;
  aMano: boolean;
  // Per il pulsante "Delete": cosa si toglie, detto per esteso al lettore di schermo.
  nomeCosa: string;
  onCancella: (() => void) | null;
};

export default function RigaSemplice({ ora, icona, titolo, dettaglio, sotto, aMano, nomeCosa, onCancella }: Proprieta) {
  const unita = useUnita();
  const oraMostrata = orario(ora, unita);
  return (
    <li className="riga-semplice">
      <span className="riga-semplice-ora">{oraMostrata}</span>
      <span className="bolla-icona bolla-piccola" aria-hidden="true">
        <Icona nome={icona} dimensione={18} />
      </span>
      <div className="riga-semplice-testi">
        <strong>{titolo}</strong>
        {dettaglio && <p className="testo-secondario testo-piccolo">{dettaglio}</p>}
        {(sotto || aMano) && (
          <div className="riga" style={{ gap: 6 }}>
            {sotto}
            {aMano && <EtichettaAMano />}
          </div>
        )}
      </div>
      {aMano && onCancella !== null && (
        <button
          type="button"
          className="pulsante pulsante-pericolo pulsante-icona"
          aria-label={"Delete the " + nomeCosa + " logged at " + oraMostrata}
          onClick={onCancella}
        >
          <Icona nome="cestino" />
        </button>
      )}
    </li>
  );
}
