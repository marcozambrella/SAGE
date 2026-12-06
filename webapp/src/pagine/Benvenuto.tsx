// Apertura (D28): cosa fa SAGE, il pulsante per entrare (Marco, 06/12: login) e quello per la casa demo.
import { Link } from "react-router";
import Icona, { type NomeIcona } from "../componenti/Icona";
import logo from "../logo.svg";

const PUNTI: { icona: NomeIcona; titolo: string; testo: string }[] = [
  {
    icona: "pillola",
    titolo: "Medication, water, meals",
    testo: "Which pills were taken and when, how much they drank, what they ate.",
  },
  {
    icona: "scudo",
    titolo: "Falls and wandering",
    testo: "Urgent alerts in the app, and on your device, for falls and night-time exits.",
  },
  {
    icona: "andamento",
    titolo: "Calm trends",
    testo: "Water, medication, meals and nights over weeks and months, and what changed.",
  },
];

export default function Benvenuto() {
  return (
    <div className="pagina-sola benvenuto entrata">
      <div className="benvenuto-eroe">
        <div className="benvenuto-logo" aria-hidden="true">
          <img src={logo} alt="" width={176} height={176} />
        </div>
        <p className="logo-nome">SAGE</p>
        <h1>A gentle eye on the people you love</h1>
        <p className="testo-secondario benvenuto-sotto">
          SAGE watches over an older relative living with Alzheimer's through the cameras at home, and tells the family
          what matters.
        </p>
      </div>

      <div className="pila">
        {PUNTI.map((punto) => (
          <div key={punto.titolo} className="scheda benvenuto-punto">
            <span className="bolla-icona">
              <Icona nome={punto.icona} />
            </span>
            <div>
              <h3>{punto.titolo}</h3>
              <p className="testo-secondario">{punto.testo}</p>
            </div>
          </div>
        ))}
      </div>

      <div className="pila benvenuto-azioni">
        <Link to="/sign-in" className="pulsante pulsante-principale pulsante-largo">
          Sign in or create an account <Icona nome="freccia" />
        </Link>
        {/* Scorciatoia per chi vuole prima vedere i dati (per esempio i giudici), senza account */}
        <Link to="/demo/today" className="pulsante pulsante-secondario pulsante-largo">
          <Icona nome="casa" /> Explore the demo home
        </Link>
        <p className="testo-secondario testo-piccolo benvenuto-nota">
          SAGE Home runs on a computer in the house and reads your cameras or a phone: the videos never leave home, only
          the events reach this app, where only your family can see them. The demo home needs no account.
        </p>
      </div>
    </div>
  );
}
