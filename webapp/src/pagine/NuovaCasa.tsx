// Dopo il primo accesso (Marco, 06/12): si crea la casa della persona da seguire, oppure si entra in quella della
// famiglia con il codice di invito che un familiare trova in Settings. Familiari tutti uguali.
import { useState } from "react";
import type { Casa } from "../contratti";
import { creaCasa, messaggioErrore, uniscitiAllaCasa } from "../api";
import Campo from "../componenti/Campo";
import Icona from "../componenti/Icona";
import Pulsante from "../componenti/Pulsante";
import Scheda from "../componenti/Scheda";

type Proprieta = {
  nomeUtente: string;
  onCasa: (casa: Casa) => void;
};

export default function NuovaCasa({ nomeUtente, onCasa }: Proprieta) {
  const [codice, setCodice] = useState("");
  const [problema, setProblema] = useState("");
  const [inCorso, setInCorso] = useState(false);

  async function crea() {
    setProblema("");
    setInCorso(true);
    try {
      onCasa(await creaCasa());
    } catch (errore) {
      setProblema(messaggioErrore(errore));
    }
    setInCorso(false);
  }

  async function unisciti() {
    setProblema("");
    setInCorso(true);
    try {
      onCasa(await uniscitiAllaCasa(codice));
    } catch (errore) {
      setProblema(messaggioErrore(errore));
    }
    setInCorso(false);
  }

  return (
    <div className="pagina-sola pila-larga entrata pagina-stretta">
      <div className="titolo-pagina">
        <span className="bolla-icona" style={{ width: 64, height: 64 }}>
          <Icona nome="casa" dimensione={32} />
        </span>
        <h1>Welcome, {nomeUtente}</h1>
        <p className="testo-secondario">Set up the home of the person you look after, or join your family's.</p>
      </div>

      <Scheda titolo="Start a new home" icona="piu">
        <div className="pila">
          <p className="testo-secondario">
            You'll add who you look after, their medications and the cameras. Then you can invite the rest of the
            family.
          </p>
          <Pulsante disattivato={inCorso} onClick={crea}>
            Start a new home <Icona nome="freccia" />
          </Pulsante>
        </div>
      </Scheda>

      <Scheda titolo="Join your family's home" icona="famiglia">
        <div className="pila">
          <Campo
            etichetta="Invite code"
            valore={codice}
            onCambia={setCodice}
            segnaposto="e.g. K7QX-M3PA"
            aiuto="A family member finds it in Settings."
          />
          <Pulsante variante="secondario" disattivato={inCorso || codice.trim() === ""} onClick={unisciti}>
            Join this home <Icona nome="freccia" />
          </Pulsante>
        </div>
      </Scheda>

      {problema !== "" && (
        <p className="scheda campo-aiuto" role="alert" style={{ color: "var(--critico-testo)" }}>
          {problema}
        </p>
      )}
    </div>
  );
}
