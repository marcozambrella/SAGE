// Today: la giornata in un colpo d'occhio. Casa dell'utente: in attesa delle telecamere, con acqua e pasti segnati a
// mano dai familiari. Casa demo: report del giorno, più gli inserimenti a mano (solo nel browser).
import { useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router";
import type { Avviso, Personalizzazione, ReportGiornaliero } from "../contratti";
import {
  leggiEventiDemo,
  leggiPeriodoDemo,
  leggiPersonalizzazioneDemo,
  leggiReportGiornaliero,
  messaggioErrore,
} from "../api";
import { allarmeUscitaDemo, promemoria, senzaUsciteMute, urgenti } from "../avvisi";
import { bevuteNonMisurate, orariDose, testoNonMisurate } from "../descrizioni";
import { giornoLungo, millilitri, oggiNellaCasa } from "../formato";
import { bevuteAMano, pastiAMano, sommaMl, useInserimenti } from "../inserimenti";
import AgitazioneDelGiorno from "../componenti/AgitazioneDelGiorno";
import BagnoDelGiorno from "../componenti/BagnoDelGiorno";
import Caricamento from "../componenti/Caricamento";
import EtichettaDose from "../componenti/EtichettaDose";
import EtichettaSimulato from "../componenti/EtichettaSimulato";
import Icona from "../componenti/Icona";
import InAttesaTelecamere from "../componenti/InAttesaTelecamere";
import InserisciAMano from "../componenti/InserisciAMano";
import ListaBevuteAMano from "../componenti/ListaBevuteAMano";
import ListaPasti from "../componenti/ListaPasti";
import ListaPromemoria from "../componenti/ListaPromemoria";
import Misuratore from "../componenti/Misuratore";
import RiquadroUrgenti from "../componenti/RiquadroUrgenti";
import Scheda from "../componenti/Scheda";
import SonnoDellaNotte from "../componenti/SonnoDellaNotte";
import TitoloPagina from "../componenti/TitoloPagina";

type Proprieta = {
  demo: boolean;
  personalizzazione: Personalizzazione | null;
};

export default function Oggi({ demo, personalizzazione }: Proprieta) {
  if (demo || personalizzazione === null) {
    return <OggiCasaDemo />;
  }
  return <OggiCasaUtente personalizzazione={personalizzazione} />;
}

function OggiCasaUtente({ personalizzazione }: { personalizzazione: Personalizzazione }) {
  const nome = personalizzazione.anziano.nome;
  const fuso = personalizzazione.fuso_orario;
  const { inserimenti, aggiungi, cancella } = useInserimenti(false);
  let dosiAlGiorno = 0;
  for (const farmaco of personalizzazione.farmaci) {
    dosiAlGiorno = dosiAlGiorno + farmaco.orari.length;
  }
  // Oggi nel fuso della casa: senza telecamere acqua e pasti vengono solo da quello che segna la famiglia.
  const giorno = oggiNellaCasa(fuso);
  const bevute = bevuteAMano(inserimenti, giorno);
  const pasti = pastiAMano(inserimenti, giorno);
  const acqua = sommaMl(bevute);
  const obiettivo = personalizzazione.anziano.obiettivo_acqua_ml;

  return (
    <div className="pila-larga entrata">
      <TitoloPagina titolo={"Hello! Here's " + nome + "'s day"} sotto={giornoLungo(giorno)} />
      <InserisciAMano
        contenitori={personalizzazione.contenitori}
        fusoOrario={fuso}
        giorno={giorno}
        onAggiungi={aggiungi}
      />
      <div className="griglia">
        <Scheda titolo="Water" icona="goccia" classe="scheda-acqua">
          <div className="pila">
            <p>
              <span className="numero-grande">{millilitri(acqua)}</span>
            </p>
            <Misuratore percentuale={(acqua / obiettivo) * 100} etichetta="Water goal reached" />
            <p className="testo-secondario">
              {Math.round((acqua / obiettivo) * 100)}% of the {millilitri(obiettivo)} goal
            </p>
            {bevute.length === 0 && <p className="testo-secondario">No drinks logged yet today.</p>}
            <ListaBevuteAMano bevute={bevute} contenitori={personalizzazione.contenitori} onCancella={cancella} />
          </div>
        </Scheda>
        <Scheda titolo="Meals" icona="pasto">
          {pasti.length === 0 && <p className="testo-secondario">No meals logged yet today.</p>}
          <ListaPasti pasti={[]} pastiAMano={pasti} fusoOrario={fuso} onCancella={cancella} />
        </Scheda>
      </div>
      <InAttesaTelecamere
        testo={
          "Medication, time in bed and night-time activity will appear here as soon as the cameras at " +
          nome +
          "'s home are connected. Camera connection is coming in a future release. Until then, you can log " +
          "drinks and meals yourself."
        }
        paginaDemo="/demo/today"
      />
      <Scheda titolo="Your setup" icona="cursori">
        <div className="tessere">
          <div className="tessera">
            <span className="numero-medio">{dosiAlGiorno}</span>
            <span className="testo-secondario">doses a day</span>
          </div>
          <div className="tessera">
            <span className="numero-medio">{millilitri(personalizzazione.anziano.obiettivo_acqua_ml)}</span>
            <span className="testo-secondario">water goal</span>
          </div>
          <div className="tessera">
            <span className="numero-medio">{personalizzazione.contenitori.length}</span>
            <span className="testo-secondario">containers</span>
          </div>
          <div className="tessera">
            <span className="numero-medio">{personalizzazione.telecamere.length}</span>
            <span className="testo-secondario">cameras planned</span>
          </div>
        </div>
        <div className="riga" style={{ marginTop: 20 }}>
          <Link to="/settings" className="pulsante pulsante-secondario">
            <Icona nome="cursori" /> Change setup
          </Link>
        </div>
      </Scheda>
    </div>
  );
}

function OggiCasaDemo() {
  const [personalizzazione, setPersonalizzazione] = useState<Personalizzazione | null>(null);
  const [report, setReport] = useState<ReportGiornaliero | null>(null);
  const [nonMisurate, setNonMisurate] = useState(0);
  const [errore, setErrore] = useState("");
  const { inserimenti, aggiungi, cancella } = useInserimenti(true);
  const avvisi = useOutletContext<Avviso[] | null>();

  useEffect(() => {
    async function carica() {
      try {
        // "Oggi" nella casa demo è l'ultimo giorno con dati (quello dei video registrati).
        const giorno = (await leggiPeriodoDemo()).al;
        setPersonalizzazione(await leggiPersonalizzazioneDemo());
        setReport(await leggiReportGiornaliero(giorno));
        setNonMisurate(bevuteNonMisurate(await leggiEventiDemo(giorno, giorno, "bevuta")));
      } catch (problema) {
        setErrore(messaggioErrore(problema));
      }
    }
    carica();
  }, []);

  if (personalizzazione === null || report === null) {
    return <Caricamento errore={errore} />;
  }

  const fuso = personalizzazione.fuso_orario;
  const nome = personalizzazione.anziano.nome;
  // Le bevute e i pasti segnati a mano si sommano a quelli visti dalle telecamere (API.md).
  const bevute = bevuteAMano(inserimenti, report.data);
  const pasti = pastiAMano(inserimenti, report.data);
  const acqua = report.acqua_ml + sommaMl(bevute);
  const percentualeAcqua = (acqua / report.obiettivo_acqua_ml) * 100;

  return (
    <div className="pila-larga entrata">
      <TitoloPagina
        titolo={nome + "'s day"}
        sotto={
          <>
            {giornoLungo(report.data)} · from the recorded videos {report.simulato && <EtichettaSimulato />}
          </>
        }
      />

      {/* Avvisi letti ogni 10 secondi (D60): gli urgenti in rosso, i promemoria più tranquilli. */}
      <RiquadroUrgenti
        avvisi={senzaUsciteMute(urgenti(avvisi), allarmeUscitaDemo(personalizzazione))}
        fusoOrario={fuso}
      />
      <ListaPromemoria avvisi={promemoria(avvisi)} fusoOrario={fuso} />

      <InserisciAMano
        contenitori={personalizzazione.contenitori}
        fusoOrario={fuso}
        giorno={report.data}
        onAggiungi={aggiungi}
      />

      <div className="griglia">
        <Scheda titolo="Water" icona="goccia" classe="scheda-acqua">
          <div className="pila">
            <p>
              <span className="numero-grande">{millilitri(acqua)}</span>
            </p>
            <Misuratore percentuale={percentualeAcqua} etichetta="Water goal reached" />
            <p className="testo-secondario">
              {Math.round(percentualeAcqua)}% of the {millilitri(report.obiettivo_acqua_ml)} goal ·{" "}
              {report.bevute + bevute.length} drinks
            </p>
            {nonMisurate > 0 && <p className="testo-secondario testo-piccolo">{testoNonMisurate(nonMisurate)}</p>}
            <ListaBevuteAMano bevute={bevute} contenitori={personalizzazione.contenitori} onCancella={cancella} />
          </div>
        </Scheda>

        <Scheda titolo="Medications" icona="pillola">
          <ul className="lista-semplice">
            {report.dosi.map((dose) => (
              <li key={dose.farmaco_id + dose.orario_previsto} className="riga-con-stato riga-lista">
                <strong>{dose.nome}</strong>
                <EtichettaDose dose={dose} />
                <p className="testo-secondario testo-piccolo riga-con-stato-testo">
                  {orariDose(dose, personalizzazione.fuso_orario)}
                </p>
              </li>
            ))}
          </ul>
        </Scheda>

        <Scheda titolo="Meals" icona="pasto">
          <ListaPasti pasti={report.pasti} pastiAMano={pasti} fusoOrario={fuso} onCancella={cancella} />
        </Scheda>

        <Scheda titolo="Last night" icona="letto">
          <SonnoDellaNotte report={report} fusoOrario={fuso} />
        </Scheda>

        <Scheda titolo="Safety" icona="scudo">
          <div className="tessere">
            <div className="tessera">
              <span className="numero-medio">{report.cadute}</span>
              <span className="testo-secondario">falls</span>
            </div>
            <div className="tessera">
              <span className="numero-medio">
                {report.uscite_in_orario_vietato}
                <span className="numero-di"> / {report.uscite}</span>
              </span>
              <span className="testo-secondario">exits in no-exit hours</span>
            </div>
            <div className="tessera">
              <span className="numero-medio">{report.allarmi_inattivita}</span>
              <span className="testo-secondario">inactivity alerts</span>
            </div>
          </div>
        </Scheda>

        <Scheda titolo="Agitation" icona="passi">
          <AgitazioneDelGiorno minuti={report.agitazione_minuti} />
        </Scheda>

        {personalizzazione.regole.visite_bagno_attive && (
          <Scheda titolo="Bathroom" icona="bagno">
            <BagnoDelGiorno visite={report.visite_bagno} notte={report.visite_bagno_notte} />
          </Scheda>
        )}
      </div>
    </div>
  );
}
