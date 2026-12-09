// L'unità della casa (Marco, 08/12): metrica (ml, 24 ore) o americana (fl oz, 12 ore, mese/giorno). Sta nel primo
// passo della procedura guidata, nella pagina Cameras e in Settings.
import type { Unita } from "../contratti";

type Proprieta = {
  valore: Unita;
  onCambia: (nuova: Unita) => void;
};

export default function ModuloUnita({ valore, onCambia }: Proprieta) {
  return (
    <div className="pila" style={{ gap: 8 }}>
      <span className="campo-etichetta">Show amounts in</span>
      {/* due scelte sole: non serve che il binario sia largo quanto la scheda */}
      <div className="segmenti" role="group" aria-label="Units" style={{ maxWidth: 480 }}>
        <button
          type="button"
          className="segmento"
          aria-pressed={valore === "metrico"}
          onClick={() => onCambia("metrico")}
        >
          Metric · ml
        </button>
        <button type="button" className="segmento" aria-pressed={valore === "usa"} onClick={() => onCambia("usa")}>
          US · fl oz
        </button>
      </div>
      <p className="campo-aiuto">US also shows times as 3:15 PM and dates as month/day.</p>
    </div>
  );
}
