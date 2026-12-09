// "Needs your attention": gli avvisi urgenti (caduta, uscita, inattività) in rosso, in Alerts (D60). In Today sono
// righe sottili sopra l'anello (StrisciaUrgenti).
// Il pulsante apre l'evento in History, dove c'è la foto di prova.
import { Link } from "react-router";
import type { Avviso } from "../contratti";
import { iconaAvviso, indirizzoInHistory } from "../avvisi";
import { oraDaMostrare } from "../formato";
import { useUnita } from "../unita";
import Icona from "./Icona";

type Proprieta = {
  demo: boolean;
  avvisi: Avviso[];
  fusoOrario: string;
};

export default function RiquadroUrgenti({ demo, avvisi, fusoOrario }: Proprieta) {
  const unita = useUnita();
  if (avvisi.length === 0) {
    return null;
  }
  return (
    <section className="scheda scheda-attenzione" aria-live="polite">
      <div className="scheda-intestazione">
        <span className="bolla-icona bolla-critica">
          <Icona nome="avviso" />
        </span>
        <h2>Needs your attention</h2>
      </div>
      <ul className="lista-semplice">
        {avvisi.map((avviso) => (
          <li key={avviso.id} className="riga-attenzione">
            <span className="stato stato-critico">
              <Icona nome={iconaAvviso(avviso.tipo)} dimensione={18} /> {oraDaMostrare(avviso.ora, fusoOrario, unita)}
            </span>
            <div className="pila" style={{ gap: 8 }}>
              <strong>{avviso.testo}</strong>
              {avviso.evento_id !== null && (
                <Link to={indirizzoInHistory(demo, avviso, fusoOrario)} className="pulsante pulsante-secondario">
                  <Icona nome="foto" /> See it in History
                </Link>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
