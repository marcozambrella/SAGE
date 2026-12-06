// "Coming soon" (D28): le prossime funzioni. Login, familiari e telecamere vere ci sono già (Marco, 06/12).
import { Link } from "react-router";
import Icona, { type NomeIcona } from "../componenti/Icona";

const FUNZIONI: { icona: NomeIcona; titolo: string; testo: string }[] = [
  {
    icona: "telecamera",
    titolo: "Camera setup in the app",
    testo: "Draw the door, bed and table zones on a camera snapshot right here, instead of on the home computer.",
  },
  {
    icona: "documento",
    titolo: "Reports for the doctor",
    testo: "Download a monthly PDF with medication, hydration and night activity to bring to appointments.",
  },
  {
    icona: "campanella",
    titolo: "Alerts with the app closed",
    testo: "Notifications that reach the phone even when SAGE isn't open in a browser tab.",
  },
];

export default function ProssimeFunzioni() {
  return (
    <div className="pagina-sola entrata pila-larga">
      <div className="titolo-pagina">
        <span className="bolla-icona" style={{ width: 64, height: 64 }}>
          <Icona nome="scintilla" dimensione={32} />
        </span>
        <h1>Coming soon</h1>
        <p className="testo-secondario">Here is what we are building next.</p>
      </div>

      {FUNZIONI.map((funzione) => (
        <div key={funzione.titolo} className="scheda benvenuto-punto">
          <span className="bolla-icona">
            <Icona nome={funzione.icona} />
          </span>
          <div className="pila" style={{ gap: 4 }}>
            <h3>{funzione.titolo}</h3>
            <p className="testo-secondario">{funzione.testo}</p>
          </div>
        </div>
      ))}

      <div className="barra-azioni">
        <div className="barra-azioni-interno">
          <Link to="/today" className="pulsante pulsante-principale">
            Go to my dashboard <Icona nome="freccia" />
          </Link>
        </div>
      </div>
    </div>
  );
}
