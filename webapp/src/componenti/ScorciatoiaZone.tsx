// "Edit cameras and zones" (Marco, 08/12: ridisegnare le zone ogni volta era scomodo): apre la pagina di collegamento
// che SAGE Home tiene sempre accesa sul suo computer, a una porta fissa (casa/collega.py). Funziona solo lì.
import Icona from "./Icona";

const PAGINA_COLLEGA = "http://127.0.0.1:48731/";

export default function ScorciatoiaZone() {
  return (
    <div className="pila" style={{ gap: 8 }}>
      <a className="pulsante pulsante-secondario" href={PAGINA_COLLEGA} target="_blank" rel="noreferrer">
        <Icona nome="telecamera" /> Edit cameras and zones
      </a>
      <p className="campo-aiuto">
        Works on the computer where SAGE Home is running. If it doesn't open, start SAGE Home.
      </p>
    </div>
  );
}
