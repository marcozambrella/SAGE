// Struttura comune delle pagine: testata, contenuto e barra gonfia in basso. La stessa struttura serve la casa
// dell'utente (percorsi "/today", "/history"...) e la casa demo (percorsi "/demo/today", "/demo/history"..., D22).
// Niente menu laterale (Marco, 03/12): su tutte le misure la barra in basso, come sul telefono.
import { Suspense, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router";
import Icona, { type NomeIcona } from "./Icona";
import Caricamento from "./Caricamento";
import Logo from "./Logo";
import MascotteCheSpunta from "./MascotteCheSpunta";
import { USA_DATI_SVILUPPO } from "../api";
import { useAvvisi } from "../avvisi";
import type { Unita } from "../contratti";
import { ContestoUnita } from "../unita";

type Voce = {
  percorso: string;
  titolo: string;
  icona: NomeIcona;
};

// Le pagine nella barra in basso. Sul telefono Medications non ci sta: va nel foglio "More" (classe solo-stretto),
// e dalla bolla delle medicine di Today ci si arriva con un tocco.
const VOCI_PRINCIPALI: Voce[] = [
  { percorso: "today", titolo: "Today", icona: "sole" },
  { percorso: "history", titolo: "History", icona: "calendario" },
  { percorso: "trends", titolo: "Trends", icona: "andamento" },
  { percorso: "water", titolo: "Water", icona: "goccia" },
  { percorso: "food", titolo: "Food", icona: "pasto" },
  { percorso: "medications", titolo: "Medications", icona: "pillola" },
];

const ALTRE_VOCI: Voce[] = [
  { percorso: "alerts", titolo: "Alerts", icona: "campanella" },
  { percorso: "cameras", titolo: "Cameras", icona: "telecamera" },
  { percorso: "settings", titolo: "Settings", icona: "cursori" },
];

// Le classi che nascondono una voce sul telefono (barra) o su schermi larghi (foglio "More").
function classeBarra(voce: Voce): string {
  if (voce.percorso === "medications") {
    return "voce-barra solo-largo";
  }
  return "voce-barra";
}

type Proprieta = {
  demo: boolean;
  // Nome dell'anziano della casa dell'utente (nella casa demo non serve).
  nomeAnziano: string;
  // L'unità della casa, per tutte le pagine (unita.ts): quella salvata, o quella scelta nel browser per la demo.
  unita: Unita;
};

export default function Struttura({ demo, nomeAnziano, unita }: Proprieta) {
  // Gli avvisi della casa si leggono ogni 10 secondi su tutte le pagine; le pagine li prendono dall'Outlet.
  const avvisi = useAvvisi(demo);
  const posizione = useLocation();
  // Il foglio "More" resta aperto solo sulla pagina dove è stato aperto: se si cambia pagina (anche con il tasto
  // "indietro" del telefono) si chiude da solo.
  const [foglioApertoSu, setFoglioApertoSu] = useState("");
  const foglioAperto = foglioApertoSu === posizione.pathname;

  let prefisso = "";
  let titoloCasa = nomeAnziano + "'s home";
  if (demo) {
    prefisso = "/demo";
    titoloCasa = "Demo home";
  }

  // La stessa pagina nell'altra casa: serve per passare dalla casa demo alla propria e viceversa.
  let paginaMia = posizione.pathname;
  if (demo) {
    paginaMia = posizione.pathname.replace("/demo", "");
  }

  // "More" resta evidenziato quando si è su una delle pagine che contiene.
  let paginaInAltre = false;
  for (const voce of ALTRE_VOCI) {
    if (posizione.pathname === prefisso + "/" + voce.percorso) {
      paginaInAltre = true;
    }
  }

  // La mascotte che spunta dai bordi su tutte le pagine tranne Today, che ha la sua in mezzo (Marco, 08/12)
  const suToday = posizione.pathname === prefisso + "/today";

  return (
    <ContestoUnita value={unita}>
      <div className="struttura">
        <div className="struttura-centro">
          <header className="testata">
            <Logo verso={prefisso + "/today"} />
            <div className="testata-casa">
              <span className="testo-secondario testo-piccolo">{demo ? "Exploring" : "Looking after"}</span>
              <strong>{titoloCasa}</strong>
            </div>
          </header>

          <main className="contenuto">
            {demo && (
              <div className="striscia-demo" role="note">
                <span className="bolla-icona">
                  <Icona nome="casa" />
                </span>
                <p>
                  <strong>Demo home.</strong> Real model results on videos we recorded, plus a simulated history marked
                  “Simulated”.
                  {USA_DATI_SVILUPPO && <strong> Showing development sample data (no backend connected).</strong>}
                </p>
                <Link to={paginaMia} className="pulsante pulsante-secondario">
                  Back to my home
                </Link>
              </div>
            )}
            <Suspense fallback={<Caricamento errore="" />}>
              <Outlet context={avvisi} />
            </Suspense>
          </main>
        </div>

        {/* key: cambiando pagina riparte da capo, così non resta sopra il contenuto nuovo */}
        {!suToday && <MascotteCheSpunta key={posizione.pathname} />}

        <nav className="barra-basso" aria-label="Main pages">
          {VOCI_PRINCIPALI.map((voce) => (
            <NavLink key={voce.percorso} to={prefisso + "/" + voce.percorso} className={classeBarra(voce)}>
              <Icona nome={voce.icona} />
              {voce.titolo}
            </NavLink>
          ))}
          <button
            type="button"
            className={paginaInAltre ? "voce-barra active" : "voce-barra"}
            aria-expanded={foglioAperto}
            onClick={() => setFoglioApertoSu(posizione.pathname)}
          >
            <Icona nome="altro" />
            More
          </button>
        </nav>

        {foglioAperto && (
          <>
            <div className="foglio-sfondo" onClick={() => setFoglioApertoSu("")} />
            <div className="foglio" role="dialog" aria-label="More pages">
              <div className="riga-spaziata">
                <h2>More</h2>
                <button
                  type="button"
                  className="pulsante pulsante-secondario pulsante-icona"
                  aria-label="Close"
                  onClick={() => setFoglioApertoSu("")}
                >
                  <Icona nome="chiudi" />
                </button>
              </div>
              <div className="foglio-voci">
                <NavLink
                  to={prefisso + "/medications"}
                  className="pulsante pulsante-secondario solo-stretto"
                  onClick={() => setFoglioApertoSu("")}
                >
                  <Icona nome="pillola" />
                  Medications
                </NavLink>
                {ALTRE_VOCI.map((voce) => (
                  <NavLink
                    key={voce.percorso}
                    to={prefisso + "/" + voce.percorso}
                    className="pulsante pulsante-secondario"
                    onClick={() => setFoglioApertoSu("")}
                  >
                    <Icona nome={voce.icona} />
                    {voce.titolo}
                  </NavLink>
                ))}
                <NavLink
                  to="/coming-soon"
                  className="pulsante pulsante-secondario"
                  onClick={() => setFoglioApertoSu("")}
                >
                  <Icona nome="scintilla" />
                  What's coming
                </NavLink>
              </div>
            </div>
          </>
        )}
      </div>
    </ContestoUnita>
  );
}
