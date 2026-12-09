// Alerts: allarme uscita (acceso, spento, in pausa per N ore, D16), allarme di inattività e promemoria dell'acqua
// (Marco, 25/11), e gli allarmi urgenti (cadute, uscite vietate, inattività) degli ultimi 30 giorni.
// Casa del cliente: acceso/spento/pausa e promemoria si salvano sul server (Marco, 06/12), che li usa per gli avvisi.
// Casa demo: si possono provare, ma restano nel browser.
import { useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router";
import type { Avviso, Evento, Personalizzazione, RegoleAllarmi, Unita } from "../contratti";
import {
  allarmeUscita,
  leggiAllarmeUscitaDemo,
  salvaAllarmeUscitaDemo,
  senzaUsciteMute,
  urgenti as soloUrgenti,
  type AllarmeUscita,
} from "../avvisi";
import AttivaNotifiche from "../componenti/AttivaNotifiche";
import RiquadroUrgenti from "../componenti/RiquadroUrgenti";
import SchedaAllarmeUscita from "../componenti/SchedaAllarmeUscita";
import { leggiEventi, leggiPeriodo, leggiPersonalizzazione, messaggioErrore } from "../api";
import { giornoDellaCasa, giornoLungo, orario, quanti, spostaGiorno } from "../formato";
import { useUnita } from "../unita";
import Caricamento from "../componenti/Caricamento";
import Icona from "../componenti/Icona";
import Interruttore from "../componenti/Interruttore";
import RigaEvento from "../componenti/RigaEvento";
import Scheda from "../componenti/Scheda";
import TitoloPagina from "../componenti/TitoloPagina";

type Proprieta = {
  demo: boolean;
  // Casa del cliente: salva la personalizzazione sul server.
  onSalva: (personalizzazione: Personalizzazione) => void;
};

// Quanti giorni indietro si cercano gli allarmi.
const GIORNI_DI_ALLARMI = 30;

// "After 3 hours without seeing anyone, outside night hours 22:00 – 07:00."
function testoInattivita(personalizzazione: Personalizzazione, unita: Unita): string {
  const regole = personalizzazione.regole;
  const notte = orario(regole.orari_notte.dalle, unita) + " – " + orario(regole.orari_notte.alle, unita);
  return (
    "After " + quanti(regole.ore_inattivita, "hour", "hours") + " with no one seen, outside night hours " + notte + "."
  );
}

function FasceVietate({ personalizzazione }: { personalizzazione: Personalizzazione }) {
  const unita = useUnita();
  const fasce = personalizzazione.regole.orari_uscita_vietati;
  if (fasce.length === 0) {
    return <p className="testo-secondario">No no-exit hours set.</p>;
  }
  return (
    <div className="riga">
      {fasce.map((fascia, indice) => (
        <span key={indice} className="stato stato-neutro">
          <Icona nome="porta" dimensione={18} /> {orario(fascia.dalle, unita)} – {orario(fascia.alle, unita)}
        </span>
      ))}
    </div>
  );
}

export default function Allarmi({ demo, onSalva }: Proprieta) {
  const [personalizzazione, setPersonalizzazione] = useState<Personalizzazione | null>(null);
  const [urgenti, setUrgenti] = useState<Evento[] | null>(null);
  const [errore, setErrore] = useState("");
  // Gli avvisi di oggi, letti ogni 10 secondi dalla Struttura (D60).
  const avvisi = useOutletContext<Avviso[] | null>();
  // Casa demo: la pausa o lo spegnimento decisi in questo browser; null se la famiglia non l'ha mai toccato.
  const [allarmeSalvato, setAllarmeSalvato] = useState<AllarmeUscita | null>(leggiAllarmeUscitaDemo());
  const unita = useUnita();

  useEffect(() => {
    async function carica() {
      try {
        const ultimo = (await leggiPeriodo(demo)).al;
        const dal = spostaGiorno(ultimo, -(GIORNI_DI_ALLARMI - 1));
        setPersonalizzazione(await leggiPersonalizzazione(demo));
        const cadute = await leggiEventi(demo, dal, ultimo, "caduta");
        const uscite = await leggiEventi(demo, dal, ultimo, "uscita");
        const inattivita = await leggiEventi(demo, dal, ultimo, "inattivita");
        setUrgenti(cadute.concat(uscite, inattivita));
      } catch (problema) {
        setErrore(messaggioErrore(problema));
      }
    }
    carica();
  }, [demo]);

  if (personalizzazione === null || urgenti === null) {
    return <Caricamento errore={errore} />;
  }
  const regole = personalizzazione.regole;

  let allarme = allarmeUscita(demo, personalizzazione);
  if (demo && allarmeSalvato !== null) {
    allarme = allarmeSalvato;
  }

  // Nella casa del cliente le regole cambiate si salvano sul server e si vedono subito.
  function salvaRegole(nuoveRegole: RegoleAllarmi) {
    if (personalizzazione === null) {
      return;
    }
    const nuova = { ...personalizzazione, regole: nuoveRegole };
    onSalva(nuova);
    setPersonalizzazione(nuova);
  }

  function cambiaAllarme(nuovo: AllarmeUscita) {
    if (demo) {
      salvaAllarmeUscitaDemo(nuovo);
      setAllarmeSalvato(nuovo);
      return;
    }
    salvaRegole({ ...regole, allarme_uscita_attivo: nuovo.attivo, pausa_fino_a: nuovo.pausa_fino_a });
  }

  function cambiaPromemoria(acceso: boolean) {
    salvaRegole({ ...regole, promemoria_acqua_attivo: acceso });
  }

  // Allarmi dal più recente, divisi per giorno.
  const ordinati = urgenti.slice();
  ordinati.sort(confrontaDalPiuRecente);
  const giorni: { giorno: string; eventi: Evento[] }[] = [];
  for (const evento of ordinati) {
    const giorno = giornoDellaCasa(evento.inizio, personalizzazione.fuso_orario);
    const ultimo = giorni[giorni.length - 1];
    if (ultimo !== undefined && ultimo.giorno === giorno) {
      ultimo.eventi.push(evento);
    } else {
      giorni.push({ giorno: giorno, eventi: [evento] });
    }
  }

  return (
    <div className="pila-larga entrata">
      <TitoloPagina titolo="Alerts" sotto={"Falls, exits and inactivity in the last " + GIORNI_DI_ALLARMI + " days."} />
      <RiquadroUrgenti
        demo={demo}
        avvisi={senzaUsciteMute(soloUrgenti(avvisi), allarme)}
        fusoOrario={personalizzazione.fuso_orario}
      />
      <Scheda titolo="Alerts on this device" icona="campanella">
        <AttivaNotifiche />
      </Scheda>
      <SchedaAllarmeUscita
        allarme={allarme}
        fusoOrario={personalizzazione.fuso_orario}
        nomeAnziano={personalizzazione.anziano.nome}
        onCambia={cambiaAllarme}
      >
        <h3>No-exit hours</h3>
        <FasceVietate personalizzazione={personalizzazione} />
        {!demo && (
          <Link to="/settings" className="pulsante pulsante-secondario">
            <Icona nome="cursori" /> Change hours
          </Link>
        )}
      </SchedaAllarmeUscita>
      <Scheda titolo="Inactivity alarm" icona="clessidra">
        <div className="pila">
          <p className="testo-secondario">{testoInattivita(personalizzazione, unita)}</p>
          {!demo && (
            <Link to="/settings" className="pulsante pulsante-secondario">
              <Icona nome="cursori" /> Change hours
            </Link>
          )}
        </div>
      </Scheda>
      {!demo && (
        <Scheda titolo="Water reminder" icona="goccia">
          <Interruttore
            etichetta={regole.promemoria_acqua_attivo ? "On" : "Off"}
            descrizione="A reminder in the app between 4 and 5 pm if less than half of the goal has been drunk."
            acceso={regole.promemoria_acqua_attivo}
            onCambia={cambiaPromemoria}
          />
        </Scheda>
      )}
      {giorni.length === 0 && (
        <Scheda>
          <p className="testo-secondario">No alerts in this period.</p>
        </Scheda>
      )}
      {giorni.map((voce) => (
        <Scheda key={voce.giorno} titolo={giornoLungo(voce.giorno, unita)} icona="campanella">
          <ol className="linea-tempo">
            {voce.eventi.map((evento) => (
              <RigaEvento key={evento.id} demo={demo} evento={evento} personalizzazione={personalizzazione} />
            ))}
          </ol>
        </Scheda>
      ))}
    </div>
  );
}

function confrontaDalPiuRecente(a: Evento, b: Evento): number {
  return new Date(b.inizio).getTime() - new Date(a.inizio).getTime();
}
