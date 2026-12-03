// Una voce della History schematica (Marco, 03/12): una riga sola con l'ora, l'etichetta del tipo (icona, colore e
// parola) e cosa è successo. Toccata si apre e mostra i dettagli: foto, stanza, confidenza, o per gli inserimenti a
// mano "Logged by family" e il pulsante per toglierli.
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { etichettaDelTipo, type TipoVoce } from "../descrizioni";
import EtichettaAMano from "./EtichettaAMano";
import Icona from "./Icona";

type Proprieta = {
  ora: string;
  tipo: TipoVoce;
  titolo: string;
  // Una caduta, un'uscita vietata, un'inattività, un pasto saltato: la riga ha il bordo rosso.
  critica: boolean;
  aMano: boolean;
  // L'evento aperto da un avviso ("See it in History"): già aperto e portato in vista.
  evidenziata: boolean;
  children: ReactNode;
};

export default function VoceStorico({ ora, tipo, titolo, critica, aMano, evidenziata, children }: Proprieta) {
  const id = useId();
  const [aperta, setAperta] = useState(evidenziata);
  const riga = useRef<HTMLLIElement>(null);
  const etichetta = etichettaDelTipo(tipo);

  useEffect(() => {
    if (evidenziata && riga.current !== null) {
      riga.current.scrollIntoView({ block: "center" });
    }
  }, [evidenziata]);

  let classe = "voce-storico";
  if (critica) {
    classe = classe + " voce-critica";
  }
  if (evidenziata) {
    classe = classe + " evento-evidenziato";
  }

  return (
    <li ref={riga} className={classe}>
      <button
        type="button"
        className="voce-storico-riga"
        aria-expanded={aperta}
        aria-controls={id}
        onClick={() => setAperta(!aperta)}
      >
        <span className="voce-storico-ora">{ora}</span>
        <span className={"tipo tipo-" + etichetta.categoria}>
          <Icona nome={etichetta.icona} dimensione={16} /> {etichetta.parola}
        </span>
        <span className="voce-storico-titolo">{titolo}</span>
        {aMano && (
          <span className="voce-storico-famiglia" aria-label="logged by family">
            <Icona nome="famiglia" dimensione={16} />
          </span>
        )}
        <span className="voce-storico-freccia" aria-hidden="true">
          <Icona nome="freccia" dimensione={18} />
        </span>
      </button>
      {aperta && (
        <div id={id} className="voce-storico-dettagli">
          {aMano && (
            <div>
              <EtichettaAMano />
            </div>
          )}
          {children}
        </div>
      )}
    </li>
  );
}
