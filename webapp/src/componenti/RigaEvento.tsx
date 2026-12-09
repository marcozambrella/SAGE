// Un evento nella linea del tempo: ora, icona, cosa è successo e, se c'è, la foto di prova.
import { useEffect, useRef } from "react";
import type { Evento, Personalizzazione } from "../contratti";
import { descriviEvento, testoConfidenza } from "../descrizioni";
import { oraDaMostrare } from "../formato";
import { useUnita } from "../unita";
import EtichettaPasto from "./EtichettaPasto";
import EtichettaSimulato from "./EtichettaSimulato";
import FotoEvento from "./FotoEvento";
import Icona from "./Icona";

type Proprieta = {
  demo: boolean;
  evento: Evento;
  personalizzazione: Personalizzazione;
  // L'evento aperto da un avviso: bordo colorato e portato in vista.
  evidenziato?: boolean;
};

export default function RigaEvento({ demo, evento, personalizzazione, evidenziato = false }: Proprieta) {
  const riga = useRef<HTMLLIElement>(null);
  const unita = useUnita();
  useEffect(() => {
    if (evidenziato && riga.current !== null) {
      riga.current.scrollIntoView({ block: "center" });
    }
  }, [evidenziato]);
  const descrizione = descriviEvento(evento, personalizzazione, unita);
  let classe = "evento evento-" + descrizione.gravita;
  if (evidenziato) {
    classe = classe + " evento-evidenziato";
  }

  return (
    <li ref={riga} className={classe}>
      <span className="evento-bolla" aria-hidden="true">
        <Icona nome={descrizione.icona} dimensione={22} />
      </span>
      <div className="evento-testi">
        <div className="riga" style={{ gap: 8 }}>
          <span className="evento-ora">{oraDaMostrare(evento.inizio, personalizzazione.fuso_orario, unita)}</span>
          {evento.simulato && <EtichettaSimulato />}
        </div>
        <strong>{descrizione.titolo}</strong>
        {evento.tipo === "pasto" && <EtichettaPasto quanto={evento.valori.quanto_mangiato} />}
        {evento.tipo !== "pasto" && <p className="testo-secondario testo-piccolo">{descrizione.dettaglio}</p>}
        <p className="testo-secondario testo-piccolo">
          {evento.stanza} · {testoConfidenza(evento.confidenza)}
        </p>
        <FotoEvento demo={demo} evento={evento} descrizione={descrizione.titolo} />
      </div>
    </li>
  );
}
