// Gli avvisi urgenti in Today (caduta, uscita, inattività; Marco, 04/12): una riga sottile rossa per avviso, sopra
// l'anello, con l'ora, la frase e "See it in History". Così le sfere restano in vista anche quando ci sono avvisi.
// In Alerts resta il riquadro grande (RiquadroUrgenti).
import type { ReactNode } from "react";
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

export default function StrisciaUrgenti({ demo, avvisi, fusoOrario }: Proprieta) {
  const unita = useUnita();
  if (avvisi.length === 0) {
    return null;
  }
  const righe: ReactNode[] = [];
  for (const avviso of avvisi) {
    righe.push(
      <li key={avviso.id} className="striscia-urgente">
        <span className="striscia-urgente-ora">
          <Icona nome={iconaAvviso(avviso.tipo)} dimensione={18} /> {oraDaMostrare(avviso.ora, fusoOrario, unita)}
        </span>
        <span className="striscia-urgente-testo">{avviso.testo}</span>
        {avviso.evento_id !== null && (
          <Link to={indirizzoInHistory(demo, avviso, fusoOrario)} className="striscia-urgente-vai">
            See it in History <Icona nome="freccia" dimensione={18} />
          </Link>
        )}
      </li>,
    );
  }
  return (
    <section className="strisce-urgenti" aria-label="Needs your attention" aria-live="polite">
      <ul>{righe}</ul>
    </section>
  );
}
