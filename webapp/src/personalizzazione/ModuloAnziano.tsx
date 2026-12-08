// Dati della persona seguita: nome e obiettivo d'acqua (niente note né anno di nascita, Marco 08/12: non servivano).
import type { Anziano } from "../contratti";
import Campo from "../componenti/Campo";

type Proprieta = {
  valore: Anziano;
  onCambia: (nuovo: Anziano) => void;
};

// Testo del campo numerico → numero; un campo vuoto diventa null.
function numeroODiNull(testo: string): number | null {
  if (testo.trim() === "") {
    return null;
  }
  return Number(testo);
}

export default function ModuloAnziano({ valore, onCambia }: Proprieta) {
  function cambiaObiettivo(testo: string) {
    let obiettivo = numeroODiNull(testo);
    if (obiettivo === null) {
      obiettivo = 0;
    }
    onCambia({ ...valore, obiettivo_acqua_ml: obiettivo });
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
        unita="ml"
        valore={String(valore.obiettivo_acqua_ml)}
        onCambia={cambiaObiettivo}
        aiuto="Ask their doctor. Many older adults need about 1,500 ml a day."
      />
    </div>
  );
}
