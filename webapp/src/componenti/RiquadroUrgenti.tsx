// "Needs your attention": gli avvisi urgenti (caduta, uscita, inattività) in rosso, in Today e in Alerts (D60).
// Il pulsante apre l'evento in History, dove c'è la foto di prova.
import { Link } from "react-router";
import type { Avviso } from "../contratti";
import { iconaAvviso } from "../avvisi";
import { giornoDellaCasa, oraDellaCasa } from "../formato";
import Icona from "./Icona";

type Proprieta = {
  avvisi: Avviso[];
  fusoOrario: string;
};

export default function RiquadroUrgenti({ avvisi, fusoOrario }: Proprieta) {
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
              <Icona nome={iconaAvviso(avviso.tipo)} dimensione={18} /> {oraDellaCasa(avviso.ora, fusoOrario)}
            </span>
            <div className="pila" style={{ gap: 8 }}>
              <strong>{avviso.testo}</strong>
              {avviso.evento_id !== null && (
                <Link
                  to={
                    "/demo/history?giorno=" +
                    giornoDellaCasa(avviso.ora, fusoOrario) +
                    "&evento=" +
                    encodeURIComponent(avviso.evento_id)
                  }
                  className="pulsante pulsante-secondario"
                >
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
