// Pagine della web app e flusso (Marco, 06/12): apertura → accesso (email e password o Google) → crea la casa o entra
// in quella della famiglia → personalizzazione salvata sul server → Cameras (collegare SAGE Home) → dashboard.
// Ogni pagina dati esiste due volte: nella casa del cliente ("/today", con i suoi dati, solo dopo il login) e nella
// casa demo ("/demo/today", pubblica, D22).
import { lazy, useEffect, useState, type ReactNode } from "react";
import { Navigate, Route, Routes, useNavigate } from "react-router";
import type { Casa, Personalizzazione, Sessione, Unita, Utente } from "./contratti";
import {
  cancellaAccount,
  cercaPersonalizzazione,
  esci,
  leggiUtente,
  messaggioErrore,
  salvaPersonalizzazioneSulServer,
} from "./api";
import { dimenticaSessione, salvaTokenSessione, tokenSessione } from "./sessione";
import { salvaUnitaDemo, unitaDemo } from "./unita";
import Caricamento from "./componenti/Caricamento";
import Struttura from "./componenti/Struttura";
import Accedi from "./pagine/Accedi";
import Benvenuto from "./pagine/Benvenuto";
import NuovaCasa from "./pagine/NuovaCasa";
import Personalizza from "./pagine/Personalizza";
import ProssimeFunzioni from "./pagine/ProssimeFunzioni";
import Oggi from "./pagine/Oggi";
import Storico from "./pagine/Storico";
import Farmaci from "./pagine/Farmaci";
import Acqua from "./pagine/Acqua";
import Cibo from "./pagine/Cibo";
import Telecamere from "./pagine/Telecamere";
import Allarmi from "./pagine/Allarmi";
import Impostazioni from "./pagine/Impostazioni";

// La pagina con i grafici si scarica solo quando serve: la libreria dei grafici pesa più di tutto il resto,
// e così la prima apertura dal telefono resta veloce. Mentre arriva, Struttura mostra la scheda di caricamento.
// Niente pagina Reports (Marco, 03/12): il giorno lo racconta Today, i cambi di routine stanno in Trends.
const Andamenti = lazy(() => import("./pagine/Andamenti"));

// Dove portare l'utente: crea o unisciti a una casa, poi la personalizzazione, poi la dashboard.
function paginaGiusta(utente: Utente, personalizzazione: Personalizzazione | null): string {
  if (utente.casa_id === null) {
    return "/home";
  }
  if (personalizzazione === null) {
    return "/setup";
  }
  return "/today";
}

export default function App() {
  // null se nessuno ha fatto il login (o la sessione è scaduta).
  const [utente, setUtente] = useState<Utente | null>(null);
  // La personalizzazione della casa dell'utente, dal server (null se non è ancora stata fatta).
  const [personalizzazione, setPersonalizzazione] = useState<Personalizzazione | null>(null);
  // All'apertura si controlla la sessione salvata: fino ad allora non si sa quali pagine esistono.
  const [controllo, setControllo] = useState(tokenSessione() !== null);
  const [errore, setErrore] = useState("");
  // L'unità scelta per la casa demo, che non si può salvare sul server: resta nel browser (unita.ts).
  const [unitaDellaDemo, setUnitaDellaDemo] = useState<Unita>(unitaDemo());
  const vai = useNavigate();

  useEffect(() => {
    async function carica() {
      if (tokenSessione() === null) {
        return;
      }
      try {
        const io = await leggiUtente();
        let trovata: Personalizzazione | null = null;
        if (io.casa_id !== null) {
          trovata = await cercaPersonalizzazione();
        }
        setUtente(io);
        setPersonalizzazione(trovata);
        setControllo(false);
      } catch (problema) {
        setErrore(messaggioErrore(problema));
      }
    }
    carica();
  }, []);

  async function entrato(sessione: Sessione) {
    salvaTokenSessione(sessione.token);
    let trovata: Personalizzazione | null = null;
    try {
      if (sessione.utente.casa_id !== null) {
        trovata = await cercaPersonalizzazione();
      }
    } catch (problema) {
      window.alert(messaggioErrore(problema));
    }
    setUtente(sessione.utente);
    setPersonalizzazione(trovata);
    vai(paginaGiusta(sessione.utente, trovata));
  }

  // Casa appena creata o trovata con il codice: se la famiglia l'ha già personalizzata si va dritti alla dashboard.
  async function casaPronta(casa: Casa) {
    if (utente === null) {
      return;
    }
    const conCasa: Utente = { ...utente, casa_id: casa.id };
    let trovata: Personalizzazione | null = null;
    try {
      trovata = await cercaPersonalizzazione();
    } catch (problema) {
      window.alert(messaggioErrore(problema));
    }
    setUtente(conCasa);
    setPersonalizzazione(trovata);
    vai(paginaGiusta(conCasa, trovata));
  }

  // Salva sul server; false (con un messaggio) se non ci riesce.
  async function salva(nuova: Personalizzazione): Promise<boolean> {
    try {
      setPersonalizzazione(await salvaPersonalizzazioneSulServer(nuova));
      return true;
    } catch (problema) {
      window.alert("Couldn't save: " + messaggioErrore(problema));
      return false;
    }
  }

  // L'unità cambiata dalla pagina Cameras: nella casa del cliente si salva subito con la personalizzazione.
  async function cambiaUnitaCasa(unita: Unita) {
    if (personalizzazione !== null) {
      await salva({ ...personalizzazione, unita: unita });
    }
  }

  function cambiaUnitaDemo(unita: Unita) {
    salvaUnitaDemo(unita);
    setUnitaDellaDemo(unita);
  }

  function esciDallaCasa() {
    setUtente(null);
    setPersonalizzazione(null);
    dimenticaSessione();
    vai("/");
  }

  async function esciDallAccount() {
    try {
      await esci();
    } catch {
      // Anche senza rete la sessione si dimentica in questo browser.
    }
    esciDallaCasa();
  }

  async function cancellaIlMioAccount() {
    try {
      await cancellaAccount();
    } catch (problema) {
      window.alert("Couldn't delete the account: " + messaggioErrore(problema));
      return;
    }
    esciDallaCasa();
  }

  if (controllo) {
    return (
      <div className="pagina-sola">
        <Caricamento errore={errore} />
      </div>
    );
  }

  // Le pagine della casa del cliente esistono solo con il login, la casa e la personalizzazione; altrimenti si torna
  // all'apertura (ultima Route), che porta al passo che manca.
  let casaCliente: ReactNode = null;
  if (utente !== null && utente.casa_id !== null && personalizzazione !== null) {
    const p = personalizzazione;
    casaCliente = (
      <Route element={<Struttura demo={false} nomeAnziano={p.anziano.nome} unita={p.unita} />}>
        <Route path="/today" element={<Oggi demo={false} />} />
        <Route path="/history" element={<Storico demo={false} />} />
        <Route path="/trends" element={<Andamenti demo={false} />} />
        <Route path="/water" element={<Acqua demo={false} />} />
        <Route path="/food" element={<Cibo demo={false} />} />
        <Route path="/medications" element={<Farmaci demo={false} />} />
        <Route path="/cameras" element={<Telecamere demo={false} onCambiaUnita={cambiaUnitaCasa} />} />
        <Route path="/alerts" element={<Allarmi demo={false} onSalva={salva} />} />
        <Route
          path="/settings"
          element={
            <Impostazioni
              demo={false}
              personalizzazione={p}
              onCambiaUnitaDemo={cambiaUnitaDemo}
              onSalva={salva}
              onEsci={esciDallAccount}
              onCancellaAccount={cancellaIlMioAccount}
            />
          }
        />
      </Route>
    );
  }

  let apertura = <Benvenuto />;
  if (utente !== null) {
    apertura = <Navigate to={paginaGiusta(utente, personalizzazione)} replace />;
  }
  let nuovaCasa = <Navigate to="/sign-in" replace />;
  if (utente !== null) {
    nuovaCasa = <NuovaCasa nomeUtente={utente.nome} onCasa={casaPronta} />;
  }
  let procedura = <Navigate to="/" replace />;
  if (utente !== null && utente.casa_id !== null) {
    procedura = <Personalizza onSalva={salva} />;
  }

  return (
    <Routes>
      <Route path="/" element={apertura} />
      <Route path="/sign-in" element={<Accedi onEntrato={entrato} />} />
      <Route path="/home" element={nuovaCasa} />
      <Route path="/setup" element={procedura} />
      <Route path="/coming-soon" element={<ProssimeFunzioni />} />

      {/* Casa demo: sempre visibile, anche senza account */}
      <Route path="/demo" element={<Struttura demo={true} nomeAnziano="" unita={unitaDellaDemo} />}>
        <Route index element={<Navigate to="/demo/today" replace />} />
        <Route path="today" element={<Oggi demo={true} />} />
        <Route path="history" element={<Storico demo={true} />} />
        <Route path="trends" element={<Andamenti demo={true} />} />
        <Route path="water" element={<Acqua demo={true} />} />
        <Route path="food" element={<Cibo demo={true} />} />
        <Route path="medications" element={<Farmaci demo={true} />} />
        <Route path="cameras" element={<Telecamere demo={true} onCambiaUnita={cambiaUnitaDemo} />} />
        <Route path="alerts" element={<Allarmi demo={true} onSalva={salva} />} />
        <Route
          path="settings"
          element={
            <Impostazioni
              demo={true}
              personalizzazione={null}
              onCambiaUnitaDemo={cambiaUnitaDemo}
              onSalva={salva}
              onEsci={esciDallAccount}
              onCancellaAccount={cancellaIlMioAccount}
            />
          }
        />
      </Route>

      {casaCliente}

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
