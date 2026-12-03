// Le dosi di un giorno (Medications e la bolla delle medicine di Today): orario, nome, stato e, se l'ha segnata la
// famiglia, "Logged by family" con il pulsante per toglierla.
import type { DoseDelGiorno } from "../dosi";
import EtichettaDose from "./EtichettaDose";
import RigaSemplice from "./RigaSemplice";

// "Planned 08:00 · taken 08:30 · pill not recognised"
function testoOrari(dose: DoseDelGiorno): string {
  let testo = "Planned " + dose.orario_previsto;
  if (dose.ora_presa !== null) {
    testo = testo + " · taken " + dose.ora_presa;
  }
  if (dose.farmaco_riconosciuto === false) {
    testo = testo + " · pill not recognised";
  }
  return testo;
}

type ProprietaDosi = {
  dosi: DoseDelGiorno[];
  onCancella: (id: string) => void;
};

export default function ListaDosi({ dosi, onCancella }: ProprietaDosi) {
  if (dosi.length === 0) {
    return <p className="testo-secondario">No doses planned on this day.</p>;
  }
  return (
    <ul className="lista-semplice">
      {dosi.map((dose) => (
        <RigaSemplice
          key={dose.farmaco_id + dose.orario_previsto}
          ora={dose.orario_previsto}
          icona="pillola"
          titolo={dose.nome}
          dettaglio={testoOrari(dose)}
          sotto={<EtichettaDose dose={dose} />}
          aMano={dose.id_a_mano !== ""}
          nomeCosa={"dose of " + dose.nome}
          onCancella={() => onCancella(dose.id_a_mano)}
        />
      ))}
    </ul>
  );
}
