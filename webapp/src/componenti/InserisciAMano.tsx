// Il pulsante grande "Log a drink" oppure "Log a meal" e, al suo posto, il modulo veloce aperto (inserimenti a mano).
import { useState } from "react";
import { oraDellaCasa } from "../formato";
import type { InserimentoAMano } from "../inserimenti";
import Icona from "./Icona";
import ModuloBevuta from "./ModuloBevuta";
import ModuloPasto from "./ModuloPasto";
import Pulsante from "./Pulsante";

type Proprieta = {
  cosa: "bevuta" | "pasto";
  fusoOrario: string;
  // Il giorno a cui va l'inserimento: quello scelto nella pagina.
  giorno: string;
  onAggiungi: (nuovo: InserimentoAMano) => void;
};

export default function InserisciAMano({ cosa, fusoOrario, giorno, onAggiungi }: Proprieta) {
  const [aperto, setAperto] = useState(false);
  const [adesso, setAdesso] = useState("");

  // L'ora proposta è quella del momento in cui si apre il modulo, nel fuso della casa.
  function apri() {
    setAdesso(oraDellaCasa(new Date().toISOString(), fusoOrario));
    setAperto(true);
  }

  function salva(nuovo: InserimentoAMano) {
    onAggiungi(nuovo);
    setAperto(false);
  }

  if (!aperto) {
    let testo = "Log a meal";
    if (cosa === "bevuta") {
      testo = "Log a drink";
    }
    return (
      <Pulsante variante="secondario" largo onClick={apri}>
        <Icona nome="piu" /> {testo}
      </Pulsante>
    );
  }
  if (cosa === "bevuta") {
    return <ModuloBevuta giorno={giorno} oraIniziale={adesso} onSalva={salva} onAnnulla={() => setAperto(false)} />;
  }
  return <ModuloPasto giorno={giorno} oraIniziale={adesso} onSalva={salva} onAnnulla={() => setAperto(false)} />;
}
