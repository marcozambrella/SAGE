// Modulo veloce "Log a drink": ora (adesso, si può cambiare) e quanto, a bicchieri oppure in ml (o fl oz).
// A bicchieri: ml = bicchieri × 200 ml (8 fl oz con le unità americane), senza scegliere il contenitore (Marco,
// 03/12: niente contenitori). Si salva sempre in ml.
import { useId, useState } from "react";
import { millilitri, mlDalCampo, nomeUnita } from "../formato";
import { mlDelBicchiere, type BevutaAMano } from "../inserimenti";
import { nuovoId } from "../salvataggio";
import { useUnita } from "../unita";
import Campo from "./Campo";
import Icona from "./Icona";
import Pulsante from "./Pulsante";

type Proprieta = {
  giorno: string;
  oraIniziale: string;
  onSalva: (bevuta: BevutaAMano) => void;
  onAnnulla: () => void;
};

export default function ModuloBevuta({ giorno, oraIniziale, onSalva, onAnnulla }: Proprieta) {
  const idScelta = useId();
  const unita = useUnita();
  const [ora, setOra] = useState(oraIniziale);
  const [aBicchieri, setABicchieri] = useState(true);
  const [bicchieri, setBicchieri] = useState(1);
  // Il numero scritto, nell'unità della casa (in once anche con i decimali)
  const [testoMl, setTestoMl] = useState("");

  const bicchiere = mlDelBicchiere(unita);
  let ml = mlDalCampo(testoMl, unita);
  if (aBicchieri) {
    ml = bicchieri * bicchiere;
  }
  let nomeScelta = "Millilitres";
  let segnaposto = "250";
  if (unita === "usa") {
    nomeScelta = "Fluid ounces";
    segnaposto = "8";
  }
  const valido = ora !== "" && ml > 0 && ml <= 5000;

  function salva() {
    let numeroBicchieri: number | null = null;
    if (aBicchieri) {
      numeroBicchieri = bicchieri;
    }
    onSalva({
      id: nuovoId("bevuta"),
      tipo: "bevuta",
      giorno: giorno,
      ora: ora,
      ml: ml,
      bicchieri: numeroBicchieri,
    });
  }

  return (
    <section className="scheda pila-larga entrata-singola" aria-labelledby={idScelta + "-titolo"}>
      <h2 id={idScelta + "-titolo"}>Log a drink</h2>
      <Campo etichetta="Time" tipo="time" valore={ora} onCambia={setOra} />

      <div className="segmenti" role="group" aria-label="Amount in">
        <button type="button" className="segmento" aria-pressed={aBicchieri} onClick={() => setABicchieri(true)}>
          Glasses
        </button>
        <button type="button" className="segmento" aria-pressed={!aBicchieri} onClick={() => setABicchieri(false)}>
          {nomeScelta}
        </button>
      </div>

      {aBicchieri && (
        <div className="pila">
          <div className="contatore">
            <button
              type="button"
              className="pulsante pulsante-secondario pulsante-icona"
              aria-label="One glass less"
              disabled={bicchieri <= 1}
              onClick={() => setBicchieri(bicchieri - 1)}
            >
              <Icona nome="meno" />
            </button>
            <p className="contatore-valore" aria-live="polite">
              <span className="numero-medio">{bicchieri}</span> <span>{bicchieri === 1 ? "glass" : "glasses"}</span>
            </p>
            <button
              type="button"
              className="pulsante pulsante-secondario pulsante-icona"
              aria-label="One glass more"
              disabled={bicchieri >= 20}
              onClick={() => setBicchieri(bicchieri + 1)}
            >
              <Icona nome="piu" />
            </button>
          </div>
          <p className="testo-secondario">
            A glass counts as {millilitri(bicchiere, unita)}: that is {millilitri(ml, unita)}.
          </p>
        </div>
      )}

      {!aBicchieri && (
        <Campo
          etichetta="How much"
          tipo="number"
          valore={testoMl}
          onCambia={setTestoMl}
          unita={nomeUnita(unita)}
          segnaposto={segnaposto}
        />
      )}

      <div className="due-colonne">
        <Pulsante variante="secondario" onClick={onAnnulla}>
          Cancel
        </Pulsante>
        <Pulsante disattivato={!valido} onClick={salva}>
          <Icona nome="spunta" /> Save drink
        </Pulsante>
      </div>
    </section>
  );
}
