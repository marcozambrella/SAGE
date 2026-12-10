// "Edit cameras and zones" (Marco, 08/12: ridisegnare le zone ogni volta era scomodo): apre la pagina di collegamento
// che SAGE Home tiene sempre accesa sul suo computer, a una porta fissa (casa/collega.py). Funziona solo lì.
// Con SAGE Home spento il browser dava "impossibile connettersi" (prova di Marco, 10/12): prima si chiede al server
// quando SAGE Home ha mandato l'ultimo stato (ogni minuto) e, se tace, si mostra un errore nostro.
import { useState } from "react";
import { leggiCasa } from "../api";
import Icona from "./Icona";

const PAGINA_COLLEGA = "http://127.0.0.1:48731/";
// SAGE Home manda lo stato ogni minuto: 3 minuti di silenzio vogliono dire che è spento
const MINUTI_DI_SILENZIO = 3;

async function sageHomeAcceso(): Promise<boolean> {
  try {
    const casa = await leggiCasa();
    if (casa.ritardo_aggiornato === null) {
      return false;
    }
    const minuti = (Date.now() - new Date(casa.ritardo_aggiornato).getTime()) / 60000;
    return minuti <= MINUTI_DI_SILENZIO;
  } catch {
    // il server non risponde (o la casa demo): non si sa, si prova ad aprire come prima
    return true;
  }
}

export default function ScorciatoiaZone() {
  const [spento, setSpento] = useState(false);

  async function apri() {
    // la finestra si apre subito, al clic: aperta dopo l'attesa il browser la bloccherebbe
    const finestra = window.open("", "_blank");
    const acceso = await sageHomeAcceso();
    setSpento(!acceso);
    if (finestra === null) {
      return;
    }
    if (acceso) {
      finestra.opener = null;
      finestra.location.href = PAGINA_COLLEGA;
    } else {
      finestra.close();
    }
  }

  return (
    <div className="pila" style={{ gap: 8 }}>
      <button type="button" className="pulsante pulsante-secondario" onClick={apri}>
        <Icona nome="telecamera" /> Edit cameras and zones
      </button>
      {spento && (
        <p className="campo-aiuto" role="alert" style={{ color: "var(--critico-testo)" }}>
          SAGE Home is off. Open Connect cameras on your PC.
        </p>
      )}
      <p className="campo-aiuto">Works on the computer where SAGE Home is running.</p>
    </div>
  );
}
