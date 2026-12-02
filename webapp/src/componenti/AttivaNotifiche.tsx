// "Turn on alerts on this device": chiede al browser il permesso per le notifiche degli avvisi urgenti.
// Una riga onesta dice che arrivano solo con la web app aperta in una scheda.
import { useState } from "react";
import { attivaNotifiche, statoNotifiche, type StatoNotifiche } from "../notifiche";
import Icona from "./Icona";
import Pulsante from "./Pulsante";

export default function AttivaNotifiche() {
  const [stato, setStato] = useState<StatoNotifiche>(statoNotifiche());

  async function attiva() {
    setStato(await attivaNotifiche());
  }

  return (
    <div className="pila">
      {stato === "da_chiedere" && (
        <div>
          <Pulsante variante="secondario" onClick={attiva}>
            <Icona nome="campanella" /> Turn on alerts on this device
          </Pulsante>
        </div>
      )}
      {stato === "permesse" && (
        <div>
          <span className="stato stato-buono">
            <Icona nome="spunta" dimensione={18} /> Alerts are on for this device
          </span>
        </div>
      )}
      {stato === "negate" && (
        <p className="testo-secondario">
          Notifications are blocked for SAGE in this browser's settings. Urgent alerts still show up in red in the app.
        </p>
      )}
      {stato === "non_supportate" && (
        <p className="testo-secondario">
          This browser can't show notifications. Urgent alerts still show up in red in the app.
        </p>
      )}
      <p className="testo-secondario testo-piccolo">
        A notification only arrives while SAGE is open in a browser tab, even in the background, not when the browser is
        closed.
      </p>
    </div>
  );
}
