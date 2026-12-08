// Promemoria (dose saltata, poca acqua): avvisi più tranquilli, senza notifica del browser (D60). In Today stanno
// dentro la sfera della loro area (Marco, 04/12), in cima ai dettagli quando la sfera è aperta.
import type { ReactNode } from "react";
import type { Avviso } from "../contratti";
import { iconaAvviso } from "../avvisi";
import { oraDaMostrare } from "../formato";
import { useUnita } from "../unita";
import Icona from "./Icona";

type Proprieta = {
  avvisi: Avviso[];
  fusoOrario: string;
};

export default function ListaPromemoria({ avvisi, fusoOrario }: Proprieta) {
  const unita = useUnita();
  if (avvisi.length === 0) {
    return null;
  }
  const righe: ReactNode[] = [];
  for (const avviso of avvisi) {
    // La dose saltata è in rosso (come nel portapillole), l'acqua poca in giallo
    let classeStato = "stato stato-attenzione";
    if (avviso.tipo === "farmaco_saltato") {
      classeStato = "stato stato-critico";
    }
    righe.push(
      <li key={avviso.id} className="riga-attenzione riga-lista">
        <span className={classeStato}>
          <Icona nome={iconaAvviso(avviso.tipo)} dimensione={18} /> {oraDaMostrare(avviso.ora, fusoOrario, unita)}
        </span>
        <span>{avviso.testo}</span>
      </li>,
    );
  }
  return (
    <ul className="lista-semplice" aria-label="Reminders">
      {righe}
    </ul>
  );
}
