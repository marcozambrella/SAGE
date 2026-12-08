// Allarme uscita (D16): acceso o spento, e la pausa per N ore. Si decide solo nella web app (Marco, 02/12):
// la casa propria lo salva nella personalizzazione, la casa demo in una chiave sua del browser.
import { useState, type ReactNode } from "react";
import { inPausa, type AllarmeUscita } from "../avvisi";
import { oraDaMostrare } from "../formato";
import { useUnita } from "../unita";
import Campo from "./Campo";
import Icona from "./Icona";
import Interruttore from "./Interruttore";
import Pulsante from "./Pulsante";
import Scheda from "./Scheda";

type Proprieta = {
  allarme: AllarmeUscita;
  fusoOrario: string;
  nomeAnziano: string;
  onCambia: (nuovo: AllarmeUscita) => void;
  // Sotto: gli orari vietati e, nella casa propria, il collegamento per cambiarli.
  children: ReactNode;
};

export default function SchedaAllarmeUscita({ allarme, fusoOrario, nomeAnziano, onCambia, children }: Proprieta) {
  const [orePausa, setOrePausa] = useState("1");
  const unita = useUnita();

  function mettiInPausa() {
    const ore = Number(orePausa);
    if (!(ore > 0)) {
      return;
    }
    // Ora con fuso orario (ISO in UTC, "Z"): è una data "aware" come vuole il contratto.
    const fine = new Date(Date.now() + ore * 3600 * 1000).toISOString();
    onCambia({ attivo: allarme.attivo, pausa_fino_a: fine });
  }

  let statoPausa = (
    <div className="pausa-riga">
      <Campo etichetta="Pause for" tipo="number" unita="hours" valore={orePausa} onCambia={setOrePausa} />
      <Pulsante variante="secondario" disattivato={!allarme.attivo} onClick={mettiInPausa}>
        <Icona nome="pausa" /> Pause
      </Pulsante>
    </div>
  );
  if (inPausa(allarme.pausa_fino_a) && allarme.pausa_fino_a !== null) {
    statoPausa = (
      <div className="riquadro riga-spaziata">
        <span className="stato stato-attenzione">
          <Icona nome="pausa" dimensione={18} /> Paused until {oraDaMostrare(allarme.pausa_fino_a, fusoOrario, unita)}
        </span>
        <Pulsante variante="secondario" onClick={() => onCambia({ attivo: allarme.attivo, pausa_fino_a: null })}>
          Resume now
        </Pulsante>
      </div>
    );
  }

  return (
    <Scheda titolo="Exit alarm" icona="porta">
      <div className="pila">
        <Interruttore
          etichetta={allarme.attivo ? "On" : "Off"}
          descrizione={"Alert the family if " + nomeAnziano + " goes out during no-exit hours."}
          acceso={allarme.attivo}
          onCambia={(acceso) => onCambia({ attivo: acceso, pausa_fino_a: allarme.pausa_fino_a })}
        />
        {statoPausa}
        <p className="testo-secondario testo-piccolo">
          While the alarm is paused or off, exits don't raise alerts in the app. They still appear in History.
        </p>
        {children}
      </div>
    </Scheda>
  );
}
