// Today come centro (Marco, 03/12): la mascotte in mezzo (la campanella, Marco 04/12), le sezioni del giorno intorno
// su un anello, come bolle che mostrano solo il numero chiave e, toccate, si aprono con i dettagli. Sul telefono la
// mascotte sta in alto e le bolle sotto, in griglia. Gli avvisi urgenti restano sopra, ben visibili.
// Casa dell'utente: acqua, pasti e dosi segnati a mano, in attesa delle telecamere. Casa demo: il report del giorno,
// più gli inserimenti a mano (solo nel browser).
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Link, useOutletContext } from "react-router";
import type { Avviso, FasciaOraria, Personalizzazione, ReportGiornaliero } from "../contratti";
import {
  leggiEventiDemo,
  leggiPeriodoDemo,
  leggiPersonalizzazioneDemo,
  leggiReportGiornaliero,
  messaggioErrore,
} from "../api";
import { allarmeUscitaDemo, avvisiDelTipo, promemoria, senzaUsciteMute, urgenti } from "../avvisi";
import { bevuteNonMisurate, testoNonMisurate } from "../descrizioni";
import { dosiDelGiornoCasa, dosiDelGiornoDemo, MINUTI_DOPO, type DoseDelGiorno } from "../dosi";
import { durata, giornoLungo, millilitri, minutiDallOrario, oggiNellaCasa, oraDellaCasa } from "../formato";
import { bevuteAMano, pastiAMano, sommaMl, useInserimenti, type InserimentoAMano } from "../inserimenti";
import AgitazioneDelGiorno from "../componenti/AgitazioneDelGiorno";
import BagnoDelGiorno from "../componenti/BagnoDelGiorno";
import BollaGiorno from "../componenti/BollaGiorno";
import Caricamento from "../componenti/Caricamento";
import EtichettaSimulato from "../componenti/EtichettaSimulato";
import Icona, { type NomeIcona } from "../componenti/Icona";
import InAttesaTelecamere from "../componenti/InAttesaTelecamere";
import InserisciAMano from "../componenti/InserisciAMano";
import ListaDosi from "../componenti/ListaDosi";
import ListaPasti from "../componenti/ListaPasti";
import ListaPromemoria from "../componenti/ListaPromemoria";
import Mascotte, { type StatoMascotte } from "../componenti/Mascotte";
import Scheda from "../componenti/Scheda";
import SegnaDose from "../componenti/SegnaDose";
import SonnoDellaNotte from "../componenti/SonnoDellaNotte";
import StrisciaUrgenti from "../componenti/StrisciaUrgenti";
import TotaleAcqua from "../componenti/TotaleAcqua";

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

// Una bolla del centro: il numero chiave e, sotto, i dettagli che si vedono aprendola.
type Bolla = {
  chiave: string;
  // Il pastello dell'area (gonfiabile.css)
  area: string;
  nome: string;
  icona: NomeIcona;
  numero: string;
  sotto: string;
  // Senza dati: "No data yet" o "Off" al posto del numero (BollaGiorno.tsx)
  vuota: boolean;
  attenzione: boolean;
  // Quanti promemoria ha la sua area (dose saltata, acqua poca): un campanello sulla sfera
  richiami: number;
  dettagli: ReactNode;
};

type ProprietaCentro = {
  titolo: string;
  sotto: ReactNode;
  bolle: Bolla[];
  mascotte: StatoMascotte;
};

// L'angolo della bolla numero "indice" sull'anello: angoli uguali, la prima in alto, poi in senso orario (Marco, 03/12:
// nessuna bolla fuori dall'anello, che siano 6 o 7). Il CSS ne ricava il posto; sul telefono lo ignora e usa la griglia.
function postoSullAnello(indice: number, quante: number): CSSProperties {
  const gradi = -90 + (360 * indice) / quante;
  const posto: Record<string, string> = { "--angolo": gradi + "deg" };
  return posto;
}

// La mascotte in mezzo e le bolle intorno (sul telefono il CSS le mette tutte sotto la mascotte, in griglia).
function Centro({ titolo, sotto, bolle, mascotte }: ProprietaCentro) {
  const [aperta, setAperta] = useState("");
  const contenitore = useRef<HTMLDivElement>(null);
  const tela = useRef<HTMLCanvasElement>(null);

  // Le sfere 3D (sfere3d.ts, con three.js): caricate a parte, solo qui, e solo se ci si può muovere. Finché non
  // arrivano, e se WebGL non c'è, restano le sfere in CSS.
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }
    let ferma: (() => void) | null = null;
    let finito = false;
    async function avvia() {
      const modulo = await import("../sfere3d");
      if (finito || contenitore.current === null || tela.current === null) {
        return;
      }
      ferma = modulo.avviaSfere(contenitore.current, tela.current);
    }
    avvia();
    return () => {
      finito = true;
      if (ferma !== null) {
        ferma();
      }
    };
  }, []);

  // Toccare la bolla aperta la richiude; toccarne un'altra chiude la prima.
  function tocca(chiave: string) {
    if (aperta === chiave) {
      setAperta("");
    } else {
      setAperta(chiave);
    }
  }

  function disegna(bolla: Bolla, indice: number) {
    return (
      <BollaGiorno
        key={bolla.chiave}
        posto={postoSullAnello(indice, bolle.length)}
        area={bolla.area}
        nome={bolla.nome}
        icona={bolla.icona}
        numero={bolla.numero}
        sotto={bolla.sotto}
        vuota={bolla.vuota}
        attenzione={bolla.attenzione}
        richiami={bolla.richiami}
        aperta={aperta === bolla.chiave}
        onTocca={() => tocca(bolla.chiave)}
      >
        {bolla.dettagli}
      </BollaGiorno>
    );
  }

  return (
    <div className="centro-oggi" ref={contenitore}>
      <canvas className="sfere-tela" ref={tela} aria-hidden="true" />
      <div className="centro-logo">
        <div className="logo-grande">
          <Mascotte stato={mascotte} />
        </div>
        <h1>{titolo}</h1>
        <p className="testo-secondario">{sotto}</p>
      </div>
      {bolle.map(disegna)}
    </div>
  );
}

// Un collegamento alla pagina intera della sezione, in fondo ai dettagli di una bolla.
function VaiAllaPagina({ verso, testo }: { verso: string; testo: string }) {
  return (
    <Link to={verso} className="pulsante pulsante-secondario">
      {testo} <Icona nome="freccia" />
    </Link>
  );
}

function quanteDosiPrese(dosi: DoseDelGiorno[]): number {
  let prese = 0;
  for (const dose of dosi) {
    if (dose.stato === "in_orario" || dose.stato === "in_ritardo") {
      prese = prese + 1;
    }
  }
  return prese;
}

function qualcheDoseSaltata(dosi: DoseDelGiorno[]): boolean {
  for (const dose of dosi) {
    if (dose.stato === "saltata") {
      return true;
    }
  }
  return false;
}

// Una dose non ancora presa nella sua ora: dall'orario previsto fino alla fine della finestra (dosi.ts).
function qualcheDoseDaPrendere(dosi: DoseDelGiorno[], adesso: string): boolean {
  for (const dose of dosi) {
    if (dose.stato !== "in_attesa" && dose.stato !== "non_segnata") {
      continue;
    }
    const minuti = minutiDallOrario(dose.orario_previsto, adesso);
    if (minuti >= 0 && minuti <= MINUTI_DOPO) {
      return true;
    }
  }
  return false;
}

// "HH:MM" dentro una fascia oraria; se alle < dalle la fascia passa la mezzanotte (es. 22:00 → 07:00).
function dentroLaFascia(fascia: FasciaOraria, ora: string): boolean {
  if (fascia.dalle <= fascia.alle) {
    return ora >= fascia.dalle && ora < fascia.alle;
  }
  return ora >= fascia.dalle || ora < fascia.alle;
}

type DatiMascotte = {
  urgenti: number;
  dosi: DoseDelGiorno[];
  promemoriaDosi: number;
  acquaMl: number;
  obiettivoMl: number;
  promemoriaAcqua: number;
  // Il giorno mostrato in Today: nella casa demo è l'ultimo giorno con dati, anche se è già passato
  giorno: string;
  fusoOrario: string;
  orariNotte: FasciaOraria;
};

// Lo stato della mascotte, in quest'ordine (Marco, 04/12): avviso urgente, dose saltata o da prendere, acqua sotto
// metà dell'obiettivo dal pomeriggio, notte negli orari di notte, altrimenti bene. Il pomeriggio comincia alle 16:00,
// come il promemoria dell'acqua del backend (API.md); un giorno già passato è finito, quindi conta tutto.
function statoDellaMascotte(dati: DatiMascotte): StatoMascotte {
  if (dati.urgenti > 0) {
    return "avviso";
  }
  const adesso = oraDellaCasa(new Date().toISOString(), dati.fusoOrario);
  const eOggi = dati.giorno === oggiNellaCasa(dati.fusoOrario);
  let daPrendere = false;
  if (eOggi) {
    daPrendere = qualcheDoseDaPrendere(dati.dosi, adesso);
  }
  if (dati.promemoriaDosi > 0 || qualcheDoseSaltata(dati.dosi) || daPrendere) {
    return "dose";
  }
  let pomeriggio = true;
  if (eOggi) {
    pomeriggio = adesso >= "16:00";
  }
  const acquaPoca = pomeriggio && dati.acquaMl < dati.obiettivoMl / 2;
  if (dati.promemoriaAcqua > 0 || acquaPoca) {
    return "acqua";
  }
  if (dentroLaFascia(dati.orariNotte, adesso)) {
    return "notte";
  }
  return "bene";
}

type ProprietaBolle = {
  prefisso: string;
  giorno: string;
  fusoOrario: string;
  acquaMl: number;
  obiettivoMl: number;
  bevute: number;
  dosi: DoseDelGiorno[];
  aggiungi: (nuovo: InserimentoAMano) => void;
  cancella: (id: string) => void;
  dettagliAcqua: ReactNode;
  dettagliPasti: ReactNode;
  pasti: number;
  // I promemoria della casa demo (Marco, 04/12): l'acqua poca nella sfera Water, la dose saltata in Medications
  promemoriaAcqua: Avviso[];
  promemoriaDosi: Avviso[];
};

// Le tre bolle che ci sono in tutte e due le case: acqua, medicine e pasti.
function bolleDiBase(dati: ProprietaBolle): Bolla[] {
  let numeroDosi = "—";
  let sottoDosi = "no doses planned";
  if (dati.dosi.length > 0) {
    numeroDosi = quanteDosiPrese(dati.dosi) + " of " + dati.dosi.length;
    sottoDosi = "doses taken";
  }
  let sottoPasti = "meals";
  if (dati.pasti === 1) {
    sottoPasti = "meal";
  }
  return [
    {
      chiave: "acqua",
      area: "area-acqua",
      nome: "Water",
      icona: "goccia",
      numero: millilitri(dati.acquaMl),
      sotto: Math.round((dati.acquaMl / dati.obiettivoMl) * 100) + "% of the goal",
      vuota: false,
      attenzione: false,
      richiami: dati.promemoriaAcqua.length,
      dettagli: (
        <div className="pila-larga">
          <ListaPromemoria avvisi={dati.promemoriaAcqua} fusoOrario={dati.fusoOrario} />
          <TotaleAcqua ml={dati.acquaMl} obiettivoMl={dati.obiettivoMl} bevute={dati.bevute} conBarra={true} />
          {dati.dettagliAcqua}
          <InserisciAMano cosa="bevuta" fusoOrario={dati.fusoOrario} giorno={dati.giorno} onAggiungi={dati.aggiungi} />
          <VaiAllaPagina verso={dati.prefisso + "/water"} testo="All drinks" />
        </div>
      ),
    },
    {
      chiave: "farmaci",
      area: "area-farmaci",
      nome: "Medications",
      icona: "pillola",
      numero: numeroDosi,
      sotto: sottoDosi,
      vuota: false,
      attenzione: qualcheDoseSaltata(dati.dosi) || dati.promemoriaDosi.length > 0,
      richiami: dati.promemoriaDosi.length,
      dettagli: (
        <div className="pila-larga">
          <ListaPromemoria avvisi={dati.promemoriaDosi} fusoOrario={dati.fusoOrario} />
          <ListaDosi dosi={dati.dosi} onCancella={dati.cancella} />
          <SegnaDose dosi={dati.dosi} giorno={dati.giorno} onAggiungi={dati.aggiungi} testo="Log a dose" />
          <VaiAllaPagina verso={dati.prefisso + "/medications"} testo="Medications" />
        </div>
      ),
    },
    {
      chiave: "pasti",
      area: "area-cibo",
      nome: "Meals",
      icona: "pasto",
      numero: String(dati.pasti),
      sotto: sottoPasti,
      vuota: false,
      attenzione: false,
      richiami: 0,
      dettagli: (
        <div className="pila-larga">
          {dati.pasti === 0 && <p className="testo-secondario">No meals on this day yet.</p>}
          {dati.dettagliPasti}
          <InserisciAMano cosa="pasto" fusoOrario={dati.fusoOrario} giorno={dati.giorno} onAggiungi={dati.aggiungi} />
          <VaiAllaPagina verso={dati.prefisso + "/food"} testo="All meals" />
        </div>
      ),
    },
  ];
}

// Una sfera della casa propria che aspetta le telecamere (Marco, 04/12: le sfere ci sono sempre): colore e icona
// della sua area, niente numeri finti. Aperta mostra lo stato vuoto delle pagine senza telecamere.
function bollaInAttesa(chiave: string, area: string, nome: string, icona: NomeIcona, testo: string): Bolla {
  return {
    chiave: chiave,
    area: area,
    nome: nome,
    icona: icona,
    numero: "No data yet",
    sotto: "waiting for cameras",
    vuota: true,
    attenzione: false,
    richiami: 0,
    dettagli: <InAttesaTelecamere testo={testo} paginaDemo="/demo/today" piccola />,
  };
}

// Bathroom con le visite al bagno spente nelle regole: la sfera c'è lo stesso e dice dove accenderle.
function bollaBagnoSpenta(prefisso: string): Bolla {
  return {
    chiave: "bagno",
    area: "area-attivita",
    nome: "Bathroom",
    icona: "bagno",
    numero: "Off",
    sotto: "turn on in Settings",
    vuota: true,
    attenzione: false,
    richiami: 0,
    dettagli: (
      <div className="pila-larga">
        <p className="testo-secondario">
          Bathroom visits are off. Turn them on in Settings to count visits by day and at night.
        </p>
        <VaiAllaPagina verso={prefisso + "/settings"} testo="Settings" />
      </div>
    ),
  };
}

function OggiCasaUtente({ personalizzazione }: { personalizzazione: Personalizzazione }) {
  const nome = personalizzazione.anziano.nome;
  const fuso = personalizzazione.fuso_orario;
  const { inserimenti, aggiungi, cancella } = useInserimenti(false);
  // Oggi nel fuso della casa: senza telecamere acqua, pasti e dosi vengono solo da quello che segna la famiglia.
  const giorno = oggiNellaCasa(fuso);
  const bevute = bevuteAMano(inserimenti, giorno);
  const pasti = pastiAMano(inserimenti, giorno);
  const dosi = dosiDelGiornoCasa(personalizzazione.farmaci, inserimenti, giorno);
  const bolle = bolleDiBase({
    prefisso: "",
    giorno: giorno,
    fusoOrario: fuso,
    acquaMl: sommaMl(bevute),
    obiettivoMl: personalizzazione.anziano.obiettivo_acqua_ml,
    bevute: bevute.length,
    dosi: dosi,
    aggiungi: aggiungi,
    cancella: cancella,
    dettagliAcqua: null,
    dettagliPasti: <ListaPasti pasti={[]} pastiAMano={pasti} fusoOrario={fuso} onCancella={cancella} />,
    pasti: pasti.length,
    promemoriaAcqua: [],
    promemoriaDosi: [],
  });
  // Le altre sfere della casa demo, in attesa delle telecamere
  const fineTesto = " will appear here as soon as the cameras at " + nome + "'s home are connected.";
  bolle.push(
    bollaInAttesa("notte", "area-notte", "Last night", "letto", "Time in bed and night-time rises" + fineTesto),
  );
  bolle.push(
    bollaInAttesa(
      "sicurezza",
      "area-sicurezza",
      "Safety",
      "scudo",
      "Falls, exits in no-exit hours and inactivity alerts" + fineTesto,
    ),
  );
  bolle.push(bollaInAttesa("agitazione", "area-attivita", "Agitation", "passi", "Restless pacing" + fineTesto));
  if (personalizzazione.regole.visite_bagno_attive) {
    bolle.push(bollaInAttesa("bagno", "area-attivita", "Bathroom", "bagno", "Bathroom visits" + fineTesto));
  } else {
    bolle.push(bollaBagnoSpenta(""));
  }
  const mascotte = statoDellaMascotte({
    urgenti: 0,
    dosi: dosi,
    promemoriaDosi: 0,
    acquaMl: sommaMl(bevute),
    obiettivoMl: personalizzazione.anziano.obiettivo_acqua_ml,
    promemoriaAcqua: 0,
    giorno: giorno,
    fusoOrario: fuso,
    orariNotte: personalizzazione.regole.orari_notte,
  });

  return (
    <div className="pila-larga entrata">
      <Centro titolo={nome + "'s day"} sotto={giornoLungo(giorno)} bolle={bolle} mascotte={mascotte} />
      <InAttesaTelecamere
        testo={
          "Time in bed, night-time activity and safety will appear here as soon as the cameras at " +
          nome +
          "'s home are connected. Camera connection is coming in a future release. Until then, you can log " +
          "drinks, meals and doses yourself."
        }
        paginaDemo="/demo/today"
        piccola
      />
      <Scheda titolo="Your setup" icona="cursori">
        <div className="riga">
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
  // Le bevute, i pasti e le dosi segnati a mano si sommano a quelli visti dalle telecamere (API.md).
  const bevute = bevuteAMano(inserimenti, report.data);
  const pasti = pastiAMano(inserimenti, report.data);
  const dosi = dosiDelGiornoDemo(report.dosi, personalizzazione.farmaci, inserimenti, report.data, fuso);
  const urgentiDaMostrare = senzaUsciteMute(urgenti(avvisi), allarmeUscitaDemo(personalizzazione));
  const promemoriaAcqua = avvisiDelTipo(promemoria(avvisi), "acqua_poca");
  const promemoriaDosi = avvisiDelTipo(promemoria(avvisi), "farmaco_saltato");
  const acquaMl = report.acqua_ml + sommaMl(bevute);
  const bolle = bolleDiBase({
    prefisso: "/demo",
    giorno: report.data,
    fusoOrario: fuso,
    acquaMl: acquaMl,
    obiettivoMl: report.obiettivo_acqua_ml,
    bevute: report.bevute + bevute.length,
    dosi: dosi,
    aggiungi: aggiungi,
    cancella: cancella,
    dettagliAcqua: nonMisurate > 0 && <p className="testo-secondario testo-piccolo">{testoNonMisurate(nonMisurate)}</p>,
    dettagliPasti: <ListaPasti pasti={report.pasti} pastiAMano={pasti} fusoOrario={fuso} onCancella={cancella} />,
    pasti: report.pasti.length + pasti.length,
    promemoriaAcqua: promemoriaAcqua,
    promemoriaDosi: promemoriaDosi,
  });
  const mascotte = statoDellaMascotte({
    urgenti: urgentiDaMostrare.length,
    dosi: dosi,
    promemoriaDosi: promemoriaDosi.length,
    acquaMl: acquaMl,
    obiettivoMl: report.obiettivo_acqua_ml,
    promemoriaAcqua: promemoriaAcqua.length,
    giorno: report.data,
    fusoOrario: fuso,
    orariNotte: personalizzazione.regole.orari_notte,
  });

  let numeroNotte = "—";
  let sottoNotte = "not seen in bed";
  if (report.sonno_minuti !== null) {
    numeroNotte = durata(report.sonno_minuti);
    sottoNotte = "in bed";
  }
  bolle.push({
    chiave: "notte",
    area: "area-notte",
    nome: "Last night",
    icona: "letto",
    numero: numeroNotte,
    sotto: sottoNotte,
    vuota: false,
    attenzione: false,
    richiami: 0,
    dettagli: <SonnoDellaNotte report={report} fusoOrario={fuso} />,
  });

  const allarmi = report.cadute + report.uscite_in_orario_vietato + report.allarmi_inattivita;
  let sottoSicurezza = "alerts today";
  if (allarmi === 1) {
    sottoSicurezza = "alert today";
  }
  bolle.push({
    chiave: "sicurezza",
    area: "area-sicurezza",
    nome: "Safety",
    icona: "scudo",
    numero: String(allarmi),
    sotto: sottoSicurezza,
    vuota: false,
    attenzione: allarmi > 0,
    richiami: 0,
    dettagli: (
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
    ),
  });

  let numeroAgitazione = "None";
  if (report.agitazione_minuti > 0) {
    numeroAgitazione = durata(report.agitazione_minuti);
  }
  bolle.push({
    chiave: "agitazione",
    area: "area-attivita",
    nome: "Agitation",
    icona: "passi",
    numero: numeroAgitazione,
    sotto: "restless pacing",
    vuota: false,
    attenzione: false,
    richiami: 0,
    dettagli: <AgitazioneDelGiorno minuti={report.agitazione_minuti} />,
  });

  if (personalizzazione.regole.visite_bagno_attive) {
    bolle.push({
      chiave: "bagno",
      area: "area-attivita",
      nome: "Bathroom",
      icona: "bagno",
      numero: String(report.visite_bagno),
      sotto: report.visite_bagno_notte + " at night",
      vuota: false,
      attenzione: false,
      richiami: 0,
      dettagli: <BagnoDelGiorno visite={report.visite_bagno} notte={report.visite_bagno_notte} />,
    });
  } else {
    bolle.push(bollaBagnoSpenta("/demo"));
  }

  return (
    <div className="pila-larga entrata">
      {/* Avvisi letti ogni 10 secondi (D60): gli urgenti in righe rosse sottili sopra l'anello (Marco, 04/12), i
          promemoria dentro la sfera della loro area. */}
      <StrisciaUrgenti avvisi={urgentiDaMostrare} fusoOrario={fuso} />
      <Centro
        titolo={personalizzazione.anziano.nome + "'s day"}
        sotto={
          <>
            {giornoLungo(report.data)} · from the recorded videos {report.simulato && <EtichettaSimulato />}
          </>
        }
        bolle={bolle}
        mascotte={mascotte}
      />
    </div>
  );
}
