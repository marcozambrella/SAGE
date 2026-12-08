// "Log a dose" (Marco, 03/12): la famiglia sceglie la dose prevista (farmaco e orario) e scrive l'ora in cui l'ha
// presa. Si possono segnare solo le dosi non ancora prese, e l'ora deve stare nella finestra della dose, come nel
// backend: da 1 ora prima a 2 ore dopo l'orario previsto.
import { useId, useState } from "react";
import { dentroLaFinestra, dosiDaSegnare, MINUTI_DOPO, MINUTI_PRIMA, oraSpostata, type DoseDelGiorno } from "../dosi";
import { orario } from "../formato";
import type { DoseAMano } from "../inserimenti";
import { nuovoId } from "../salvataggio";
import { useUnita } from "../unita";
import Campo from "./Campo";
import Icona from "./Icona";
import Pulsante from "./Pulsante";

type Proprieta = {
  dosi: DoseDelGiorno[];
  giorno: string;
  onAggiungi: (dose: DoseAMano) => void;
  // "Log a dose", oppure "Log this dose" nel dettaglio di una casella del portapillole.
  testo: string;
};

export default function SegnaDose({ dosi, giorno, onAggiungi, testo }: Proprieta) {
  const [aperto, setAperto] = useState(false);
  const libere = dosiDaSegnare(dosi);
  if (dosi.length === 0) {
    return null;
  }
  if (libere.length === 0) {
    return <p className="testo-secondario">Every dose of this day is already taken.</p>;
  }
  if (!aperto) {
    return (
      <Pulsante variante="secondario" largo onClick={() => setAperto(true)}>
        <Icona nome="piu" /> {testo}
      </Pulsante>
    );
  }
  return (
    <ModuloDose
      dosi={libere}
      giorno={giorno}
      onSalva={(dose) => {
        onAggiungi(dose);
        setAperto(false);
      }}
      onAnnulla={() => setAperto(false)}
    />
  );
}

type ProprietaModulo = {
  dosi: DoseDelGiorno[];
  giorno: string;
  onSalva: (dose: DoseAMano) => void;
  onAnnulla: () => void;
};

// La chiave di una dose nella scelta: farmaco e orario previsto.
function chiaveDose(dose: DoseDelGiorno): string {
  return dose.farmaco_id + "|" + dose.orario_previsto;
}

function ModuloDose({ dosi, giorno, onSalva, onAnnulla }: ProprietaModulo) {
  const idScelta = useId();
  const unita = useUnita();
  const [chiave, setChiave] = useState(chiaveDose(dosi[0]));
  // L'ora proposta è quella prevista: chi segna dopo di solito sa solo "verso le otto".
  const [ora, setOra] = useState(dosi[0].orario_previsto);

  let scelta = dosi[0];
  for (const dose of dosi) {
    if (chiaveDose(dose) === chiave) {
      scelta = dose;
    }
  }
  const dalle = orario(oraSpostata(scelta.orario_previsto, -MINUTI_PRIMA), unita);
  const alle = orario(oraSpostata(scelta.orario_previsto, MINUTI_DOPO), unita);
  const valida = ora !== "" && dentroLaFinestra(scelta.orario_previsto, ora);

  function scegli(nuovaChiave: string) {
    setChiave(nuovaChiave);
    for (const dose of dosi) {
      if (chiaveDose(dose) === nuovaChiave) {
        setOra(dose.orario_previsto);
      }
    }
  }

  function salva() {
    onSalva({
      id: nuovoId("dose"),
      tipo: "dose",
      giorno: giorno,
      ora: ora,
      farmaco_id: scelta.farmaco_id,
      nome: scelta.nome,
      orario_previsto: scelta.orario_previsto,
    });
  }

  return (
    <section className="scheda pila-larga entrata-singola" aria-labelledby={idScelta + "-titolo"}>
      <h2 id={idScelta + "-titolo"}>Log a dose</h2>
      <div className="campo">
        <label className="campo-etichetta" htmlFor={idScelta}>
          Which dose
        </label>
        <div className="campo-pozzetto">
          <select id={idScelta} value={chiave} onChange={(evento) => scegli(evento.target.value)}>
            {dosi.map((dose) => (
              <option key={chiaveDose(dose)} value={chiaveDose(dose)}>
                {dose.nome} · {orario(dose.orario_previsto, unita)}
              </option>
            ))}
          </select>
        </div>
      </div>
      <Campo
        etichetta="Taken at"
        tipo="time"
        valore={ora}
        onCambia={setOra}
        aiuto={"It counts for this dose if taken between " + dalle + " and " + alle + "."}
      />
      <div className="due-colonne">
        <Pulsante variante="secondario" onClick={onAnnulla}>
          Cancel
        </Pulsante>
        <Pulsante disattivato={!valida} onClick={salva}>
          <Icona nome="spunta" /> Save dose
        </Pulsante>
      </div>
    </section>
  );
}
