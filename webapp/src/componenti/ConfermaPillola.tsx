// La clip di conferma della pillola possibile (Marco, 13/12): 25 foto che scorrono in loop, 5 al secondo, e la
// risposta della famiglia. "Yes, a pill": la dose conta. "No": l'evento si toglie. Il server tiene la clip 24 ore.
import { useEffect, useState } from "react";
import { confermaPillola, leggiClip, messaggioErrore } from "../api";
import Icona from "./Icona";

const MILLISECONDI_TRA_FOTO = 200;

type Proprieta = {
  idEvento: string;
  onRisposta: () => void;
};

export default function ConfermaPillola({ idEvento, onRisposta }: Proprieta) {
  const [foto, setFoto] = useState<string[]>([]);
  const [numero, setNumero] = useState(0);
  const [problema, setProblema] = useState("");
  const [inCorso, setInCorso] = useState(false);

  useEffect(() => {
    async function carica() {
      try {
        setFoto(await leggiClip(idEvento));
      } catch {
        setProblema("The clip is no longer available: clips are deleted after 24 hours.");
      }
    }
    carica();
  }, [idEvento]);

  useEffect(() => {
    if (foto.length === 0) {
      return;
    }
    const orologio = window.setInterval(() => setNumero((prima) => (prima + 1) % foto.length), MILLISECONDI_TRA_FOTO);
    return () => window.clearInterval(orologio);
  }, [foto]);

  async function rispondi(pillola: boolean) {
    setInCorso(true);
    setProblema("");
    try {
      await confermaPillola(idEvento, pillola);
      onRisposta();
    } catch (errore) {
      setProblema(messaggioErrore(errore));
    }
    setInCorso(false);
  }

  return (
    <div className="pila conferma-pillola">
      <p>
        <strong>Was it a pill?</strong> SAGE saw a hand go to the mouth. Watch the clip and tell us.
      </p>
      {foto.length > 0 && (
        <img
          className="clip-conferma"
          src={"data:image/jpeg;base64," + foto[numero]}
          alt="Five-second clip of the possible pill, playing in a loop"
        />
      )}
      {problema !== "" && (
        <p className="campo-aiuto" role="alert">
          {problema}
        </p>
      )}
      <div className="riga">
        <button
          type="button"
          className="pulsante pulsante-principale"
          disabled={inCorso}
          onClick={() => rispondi(true)}
        >
          <Icona nome="spunta" /> Yes, a pill
        </button>
        <button
          type="button"
          className="pulsante pulsante-secondario"
          disabled={inCorso}
          onClick={() => rispondi(false)}
        >
          <Icona nome="chiudi" /> No
        </button>
      </div>
    </div>
  );
}
