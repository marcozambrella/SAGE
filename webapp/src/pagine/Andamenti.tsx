// Trends: idratazione, aderenza ai farmaci, pasti, notte, cadute nel tempo (da ReportPeriodo.giorni, API.md), e in
// fondo i cambi di routine rispetto alle 4 settimane prima (dai report, tolti il 03/12).
import { useEffect, useState } from "react";
import type { Evento, Personalizzazione, ReportPeriodo, RiassuntoGiorno, Unita } from "../contratti";
import {
  leggiEventi,
  leggiPeriodo,
  leggiPersonalizzazione,
  leggiReportMensile,
  leggiReportSettimanale,
  messaggioErrore,
} from "../api";
import {
  durata,
  giornoBreve,
  giornoDellaCasa,
  giornoEMese,
  millilitri,
  oraDellaCasa,
  oraTonda,
  percentuale,
  quanti,
  spostaGiorno,
} from "../formato";
import { useUnita } from "../unita";
import CambiamentiRoutine from "../componenti/CambiamentiRoutine";
import Caricamento from "../componenti/Caricamento";
import {
  GraficoAcqua,
  GraficoAgitazione,
  GraficoBagno,
  GraficoDosi,
  GraficoNotti,
  GraficoSonno,
} from "../componenti/Grafici";
import GraficoPasti, { type PastiDelGiorno } from "../componenti/GraficoPasti";
import {
  aggiungiAlPeriodo,
  pastiAMano,
  useInserimenti,
  type InserimentoAMano,
  type QuantoMangiatoAMano,
} from "../inserimenti";
import Icona from "../componenti/Icona";
import Scheda from "../componenti/Scheda";
import TabellaGiorni from "../componenti/TabellaGiorni";
import TitoloPagina from "../componenti/TitoloPagina";

// Quanti pasti in tutto e quanti con meno di metà del piatto mangiato, nel periodo.
function contaPasti(giorni: RiassuntoGiorno[]): { pasti: number; menoDiMeta: number } {
  let pasti = 0;
  let menoDiMeta = 0;
  for (const riga of giorni) {
    pasti = pasti + riga.pasti;
    menoDiMeta = menoDiMeta + riga.pasti_meno_di_meta;
  }
  return { pasti: pasti, menoDiMeta: menoDiMeta };
}

// Per il grafico dei pasti serve quanto ha mangiato a ogni pasto: il riassunto del giorno ha solo i conti,
// perciò si prendono gli eventi "pasto" del periodo e si mettono sotto il loro giorno (nel fuso della casa),
// insieme ai pasti segnati a mano, tutti in ordine di ora.
type PastoConOra = {
  ora: string;
  quanto: QuantoMangiatoAMano | null;
};

function confrontaOra(a: PastoConOra, b: PastoConOra): number {
  if (a.ora < b.ora) {
    return -1;
  }
  if (a.ora > b.ora) {
    return 1;
  }
  return 0;
}

function pastiPerGiorno(
  giorni: RiassuntoGiorno[],
  eventiPasti: Evento[],
  inserimenti: InserimentoAMano[],
  fusoOrario: string,
): PastiDelGiorno[] {
  const risultato: PastiDelGiorno[] = [];
  for (const riga of giorni) {
    const conOra: PastoConOra[] = [];
    for (const evento of eventiPasti) {
      if (evento.tipo === "pasto" && giornoDellaCasa(evento.inizio, fusoOrario) === riga.data) {
        conOra.push({ ora: oraDellaCasa(evento.inizio, fusoOrario), quanto: evento.valori.quanto_mangiato });
      }
    }
    for (const pasto of pastiAMano(inserimenti, riga.data)) {
      conOra.push({ ora: pasto.ora, quanto: pasto.quanto });
    }
    conOra.sort(confrontaOra);
    const pastiDelGiorno: PastiDelGiorno = { data: riga.data, pasti: [] };
    for (const pasto of conOra) {
      pastiDelGiorno.pasti.push(pasto.quanto);
    }
    risultato.push(pastiDelGiorno);
  }
  return risultato;
}

// Minuti di agitazione per ogni ora del giorno (0-23), sommati su tutti gli episodi del periodo. Un episodio che
// passa da un'ora all'altra si divide minuto per minuto.
function minutiPerOra(eventiAgitazione: Evento[], fusoOrario: string): number[] {
  const minuti: number[] = [];
  for (let ora = 0; ora < 24; ora++) {
    minuti.push(0);
  }
  for (const evento of eventiAgitazione) {
    if (evento.fine === null) {
      continue;
    }
    const fine = new Date(evento.fine).getTime();
    let istante = new Date(evento.inizio).getTime();
    while (istante < fine) {
      const ora = Number(oraDellaCasa(new Date(istante).toISOString(), fusoOrario).slice(0, 2));
      minuti[ora] = minuti[ora] + 1;
      istante = istante + 60000;
    }
  }
  return minuti;
}

// "Mostly between 17:00 and 19:00" (o "5 PM and 7 PM"): le due ore di fila con più agitazione.
function quandoAgitazione(minuti: number[], unita: Unita): string {
  let migliore = 0;
  for (let ora = 1; ora < 23; ora++) {
    if (minuti[ora] + minuti[ora + 1] > minuti[migliore] + minuti[migliore + 1]) {
      migliore = ora;
    }
  }
  const dalle = oraTonda(migliore, unita);
  const alle = oraTonda(migliore + 2, unita);
  return "Mostly between " + dalle + " and " + alle + ".";
}

type Proprieta = {
  demo: boolean;
};

export default function Andamenti({ demo }: Proprieta) {
  const [mensile, setMensile] = useState(false);
  const [personalizzazione, setPersonalizzazione] = useState<Personalizzazione | null>(null);
  // Il report come lo dà il backend e l'ultimo giorno da mostrare: gli inserimenti a mano si aggiungono dopo.
  const [report, setReport] = useState<ReportPeriodo | null>(null);
  const [ultimo, setUltimo] = useState("");
  const { inserimenti } = useInserimenti(demo);
  const [eventiPasti, setEventiPasti] = useState<Evento[] | null>(null);
  const [eventiAgitazione, setEventiAgitazione] = useState<Evento[] | null>(null);
  const [errore, setErrore] = useState("");

  useEffect(() => {
    async function carica() {
      setReport(null);
      setEventiPasti(null);
      setEventiAgitazione(null);
      setErrore("");
      try {
        const ultimoGiorno = (await leggiPeriodo(demo)).al;
        setPersonalizzazione(await leggiPersonalizzazione(demo));
        let nuovoReport: ReportPeriodo;
        if (mensile) {
          nuovoReport = await leggiReportMensile(demo, ultimoGiorno.slice(0, 7));
        } else {
          nuovoReport = await leggiReportSettimanale(demo, spostaGiorno(ultimoGiorno, -6));
        }
        setEventiPasti(await leggiEventi(demo, nuovoReport.dal, nuovoReport.al, "pasto"));
        setEventiAgitazione(await leggiEventi(demo, nuovoReport.dal, nuovoReport.al, "agitazione"));
        setUltimo(ultimoGiorno);
        setReport(nuovoReport);
      } catch (problema) {
        setErrore(messaggioErrore(problema));
      }
    }
    carica();
  }, [demo, mensile]);

  let corpo = <Caricamento errore={errore} />;
  if (personalizzazione !== null && report !== null && eventiPasti !== null && eventiAgitazione !== null) {
    // Il backend non conta gli inserimenti a mano: si aggiungono ai giorni qui nel browser.
    corpo = (
      <GraficiDelPeriodo
        report={aggiungiAlPeriodo(report, inserimenti, ultimo, personalizzazione.farmaci)}
        eventiPasti={eventiPasti}
        inserimenti={inserimenti}
        eventiAgitazione={eventiAgitazione}
        personalizzazione={personalizzazione}
      />
    );
  }

  return (
    <div className="pila-larga entrata">
      <TitoloPagina titolo="Trends" sotto="How things change over weeks and months." />
      <div className="segmenti" role="group" aria-label="Trend period">
        <button type="button" className="segmento" aria-pressed={!mensile} onClick={() => setMensile(false)}>
          Last 7 days
        </button>
        <button type="button" className="segmento" aria-pressed={mensile} onClick={() => setMensile(true)}>
          This month
        </button>
      </div>
      {corpo}
    </div>
  );
}

type ProprietaGrafici = {
  report: ReportPeriodo;
  eventiPasti: Evento[];
  inserimenti: InserimentoAMano[];
  eventiAgitazione: Evento[];
  personalizzazione: Personalizzazione;
};

function GraficiDelPeriodo({
  report,
  eventiPasti,
  inserimenti,
  eventiAgitazione,
  personalizzazione,
}: ProprietaGrafici) {
  const unita = useUnita();
  // Quali giorni vengono dai video registrati: tutti gli altri sono simulati (va sempre detto).
  const giorniVeri: string[] = [];
  let giorniSimulati = 0;
  for (const riga of report.giorni) {
    if (riga.simulato) {
      giorniSimulati = giorniSimulati + 1;
    } else {
      giorniVeri.push(giornoBreve(riga.data));
    }
  }

  const pastiDelPeriodo = contaPasti(report.giorni);
  const pastiDeiGiorni = pastiPerGiorno(report.giorni, eventiPasti, inserimenti, personalizzazione.fuso_orario);
  const agitazionePerOra = minutiPerOra(eventiAgitazione, personalizzazione.fuso_orario);
  const bagnoAcceso = personalizzazione.regole.visite_bagno_attive;
  let minutiAgitazione = 0;
  let visiteBagno = 0;
  for (const riga of report.giorni) {
    minutiAgitazione = minutiAgitazione + riga.agitazione_minuti;
    visiteBagno = visiteBagno + riga.visite_bagno;
  }
  const numeroGiorni = Math.max(1, report.giorni.length);

  // Cadute e uscite sono poche: invece di un grafico quasi vuoto, l'elenco dei giorni in cui sono successe.
  const giorniDaRicordare: { data: string; testo: string }[] = [];
  for (const riga of report.giorni) {
    if (riga.cadute > 0) {
      giorniDaRicordare.push({ data: riga.data, testo: quanti(riga.cadute, "fall", "falls") });
    }
    if (riga.uscite_in_orario_vietato > 0) {
      const uscite = quanti(riga.uscite_in_orario_vietato, "exit", "exits");
      giorniDaRicordare.push({ data: riga.data, testo: uscite + " in no-exit hours" });
    }
  }

  return (
    <div className="pila-larga">
      {giorniSimulati > 0 && (
        <p className="nota-simulato">
          <span className="simulato">Simulated</span>
          <span>
            {giorniSimulati} of {report.giorni.length} days are simulated.
            {giorniVeri.length > 0 && <> From the recorded videos: {giorniVeri.join(", ")}.</>}
          </span>
        </p>
      )}

      <div className="griglia">
        <Scheda titolo="Hydration" icona="goccia" classe="area-acqua">
          <p>
            <span className="numero-medio">{millilitri(report.acqua_media_ml, unita)}</span>{" "}
            <span className="testo-secondario">a day on average</span>
          </p>
          <GraficoAcqua giorni={report.giorni} obiettivoMl={personalizzazione.anziano.obiettivo_acqua_ml} />
        </Scheda>
        <Scheda titolo="Medications" icona="pillola" classe="area-farmaci">
          <p>
            <span className="numero-medio">{percentuale(report.aderenza_farmaci_percentuale)}</span>{" "}
            <span className="testo-secondario">of doses taken</span>
          </p>
          <GraficoDosi giorni={report.giorni} />
        </Scheda>
        <Scheda titolo="Meals" icona="pasto" classe="area-cibo">
          <p>
            <span className="numero-medio">{pastiDelPeriodo.menoDiMeta}</span>{" "}
            <span className="testo-secondario">
              of {quanti(pastiDelPeriodo.pasti, "meal", "meals")} with less than half eaten
            </span>
          </p>
          <GraficoPasti giorni={pastiDeiGiorni} />
        </Scheda>
        <Scheda titolo="Time in bed" icona="letto" classe="area-notte">
          {report.sonno_medio_minuti === null && (
            <p className="testo-secondario">No time in bed has been seen on these days yet.</p>
          )}
          {report.sonno_medio_minuti !== null && (
            <>
              <p>
                <span className="numero-medio">{durata(report.sonno_medio_minuti)}</span>{" "}
                <span className="testo-secondario">in bed a night on average</span>
              </p>
              <GraficoSonno giorni={report.giorni} mediaMinuti={report.sonno_medio_minuti} />
            </>
          )}
        </Scheda>
        <Scheda titolo="Night rises" icona="luna" classe="area-notte">
          <p>
            <span className="numero-medio">{report.alzate_notturne_medie.toFixed(1)}</span>{" "}
            <span className="testo-secondario">rises per night on average</span>
          </p>
          <GraficoNotti giorni={report.giorni} />
        </Scheda>
        <Scheda titolo="Agitation" icona="passi" classe="area-attivita">
          {minutiAgitazione === 0 && <p className="testo-secondario">No restless pacing on these days.</p>}
          {minutiAgitazione > 0 && (
            <>
              <p>
                <span className="numero-medio">{durata(minutiAgitazione / numeroGiorni)}</span>{" "}
                <span className="testo-secondario">of restless pacing a day on average</span>
              </p>
              <p className="testo-secondario">{quandoAgitazione(agitazionePerOra, unita)}</p>
              <GraficoAgitazione minutiPerOra={agitazionePerOra} />
            </>
          )}
        </Scheda>
        {bagnoAcceso && (
          <Scheda titolo="Bathroom" icona="bagno" classe="area-attivita">
            <p>
              <span className="numero-medio">{(visiteBagno / numeroGiorni).toFixed(1)}</span>{" "}
              <span className="testo-secondario">visits a day on average</span>
            </p>
            <GraficoBagno giorni={report.giorni} />
          </Scheda>
        )}
        <Scheda titolo="Falls and exits" icona="avviso" classe="area-sicurezza">
          <div className="pila">
            <p className="testo-secondario">
              {quanti(report.cadute, "fall", "falls")} and {quanti(report.uscite_in_orario_vietato, "exit", "exits")} in
              no-exit hours.
            </p>
            {giorniDaRicordare.length === 0 && <p className="testo-secondario">None in this period.</p>}
            <ul className="lista-semplice">
              {giorniDaRicordare.map((voce) => (
                <li key={voce.data + voce.testo} className="riga-lista riga">
                  <span className="stato stato-critico">
                    <Icona nome="avviso" dimensione={18} /> {giornoEMese(voce.data, unita)}
                  </span>
                  <span>{voce.testo}</span>
                </li>
              ))}
            </ul>
          </div>
        </Scheda>
      </div>

      <details className="scheda dettagli">
        <summary>See every day as a table</summary>
        <TabellaGiorni giorni={report.giorni} mostraBagno={bagnoAcceso} />
      </details>

      <CambiamentiRoutine report={report} bagnoAcceso={bagnoAcceso} />
    </div>
  );
}
