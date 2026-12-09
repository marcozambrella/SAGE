// Dati della persona seguita: nome e obiettivo d'acqua (niente note né anno di nascita, Marco 08/12: non servivano).
// L'obiettivo si scrive nell'unità della casa (ml o fl oz, unita.ts) e si salva sempre in ml.
import { useState } from "react";
import type { Anziano } from "../contratti";
import { millilitri, mlDalCampo, nomeUnita, quantitaNelCampo } from "../formato";
import { useUnita } from "../unita";
import Campo from "../componenti/Campo";

type Proprieta = {
  valore: Anziano;
  onCambia: (nuovo: Anziano) => void;
};

export default function ModuloAnziano({ valore, onCambia }: Proprieta) {
  const unita = useUnita();
  // Il testo del campo resta com'è scritto (es. "50." mentre si scrive 50.5 fl oz); i ml si ricalcolano a ogni tasto.
  const [testoObiettivo, setTestoObiettivo] = useState(quantitaNelCampo(valore.obiettivo_acqua_ml, unita));
  // Se cambia l'unità (ModuloUnita accanto) il campo si riscrive nella nuova, con lo stesso obiettivo in ml.
  const [unitaDelTesto, setUnitaDelTesto] = useState(unita);
  if (unitaDelTesto !== unita) {
    setUnitaDelTesto(unita);
    setTestoObiettivo(quantitaNelCampo(valore.obiettivo_acqua_ml, unita));
  }

  function cambiaObiettivo(testo: string) {
    setTestoObiettivo(testo);
    onCambia({ ...valore, obiettivo_acqua_ml: mlDalCampo(testo, unita) });
  }

  return (
    <div className="pila-larga">
      <Campo
        etichetta="Their first name"
        valore={valore.nome}
        onCambia={(testo) => onCambia({ ...valore, nome: testo })}
        segnaposto="e.g. Rosa"
        obbligatorio
      />
      <Campo
        etichetta="Daily water goal"
        tipo="number"
        unita={nomeUnita(unita)}
        valore={testoObiettivo}
        onCambia={cambiaObiettivo}
        aiuto={"Ask their doctor. Many older adults need about " + millilitri(1500, unita) + " a day."}
      />
    </div>
  );
}
