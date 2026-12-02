// Promemoria (dose saltata, poca acqua): avvisi più tranquilli in Today, senza notifica del browser (D60).
import type { Avviso } from "../contratti";
import { iconaAvviso } from "../avvisi";
import { oraDellaCasa } from "../formato";
import Icona from "./Icona";
import Scheda from "./Scheda";

type Proprieta = {
  avvisi: Avviso[];
  fusoOrario: string;
};

export default function ListaPromemoria({ avvisi, fusoOrario }: Proprieta) {
  if (avvisi.length === 0) {
    return null;
  }
  return (
    <Scheda titolo="Reminders" icona="campanella">
      <ul className="lista-semplice">
        {avvisi.map((avviso) => (
          <li key={avviso.id} className="riga-attenzione riga-lista">
            <span className="stato stato-attenzione">
              <Icona nome={iconaAvviso(avviso.tipo)} dimensione={18} /> {oraDellaCasa(avviso.ora, fusoOrario)}
            </span>
            <span>{avviso.testo}</span>
          </li>
        ))}
      </ul>
    </Scheda>
  );
}
