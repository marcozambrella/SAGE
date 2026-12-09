// Le dosi di un giorno (Medications e la bolla delle medicine di Today): orario, nome, stato e, se l'ha segnata la
// famiglia, "Logged by family" con il pulsante per toglierla.
import { testoOrariDose, type DoseDelGiorno } from "../dosi";
import { useUnita } from "../unita";
import EtichettaDose from "./EtichettaDose";
import RigaSemplice from "./RigaSemplice";

type ProprietaDosi = {
  dosi: DoseDelGiorno[];
  onCancella: (id: string) => void;
};

export default function ListaDosi({ dosi, onCancella }: ProprietaDosi) {
  const unita = useUnita();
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
          dettaglio={testoOrariDose(dose, unita)}
          sotto={<EtichettaDose dose={dose} />}
          aMano={dose.id_a_mano !== ""}
          nomeCosa={"dose of " + dose.nome}
          onCancella={() => onCancella(dose.id_a_mano)}
        />
      ))}
    </ul>
  );
}
