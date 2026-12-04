// La History come linea del tempo (Marco, 03/12 sera: "una linea del tempo del giorno che fitti in larghezza, tutta in
// una singola schermata, e se ci vai sopra ti dà più descrizione. Una linea del tempo, non una lista di cose").
// - Dalle 0 alle 24, tutta nella larghezza dello schermo, divisa in corsie per categoria.
// - Gli eventi di un istante sono segni con un'icona; quelli che durano (a letto, agitazione, inattività) sono barre
//   lunghe quanto la loro durata. Due segni troppo vicini per toccarli uno per uno diventano un segno solo con il
//   numero (così ogni bersaglio resta largo almeno 44 px). Una barra troppo corta per toccarla accanto a un segno
//   (sotto i 2 x 44 px, succede sul telefono) si disegna come un segno, e l'etichetta dice comunque quanto è durata.
// - Al passaggio del mouse, o arrivandoci con la tastiera, un riquadro dice cosa è successo. Cliccando (sul telefono
//   toccando) sotto si apre il dettaglio: la foto e la confidenza, oppure "Logged by family" e Delete.
// - Ogni segno è un pulsante con un'etichetta che dice ora, tipo e cosa: per i lettori di schermo non serve un elenco.
import { useEffect, useId, useRef, useState, type CSSProperties, type ReactNode, type RefObject } from "react";
import type { Evento, Personalizzazione } from "../contratti";
import { indirizzoFotoEvento } from "../api";
import {
  CATEGORIE,
  descriviEvento,
  etichettaDelTipo,
  testoQuantoMangiato,
  type Categoria,
  type TipoVoce,
} from "../descrizioni";
import { giornoDellaCasa, maiuscola, millilitri, oraDellaCasa } from "../formato";
import { testoBicchieri, type InserimentoAMano } from "../inserimenti";
import EtichettaAMano from "./EtichettaAMano";
import EtichettaPasto from "./EtichettaPasto";
import EtichettaSimulato from "./EtichettaSimulato";
import Icona from "./Icona";

const MINUTI_GIORNO = 1440;
// Distanza minima tra due segni (px): più vicini si uniscono in un segno solo.
const DISTANZA_SEGNI = 44;
// Lo spazio ai due capi della linea (px, uguale a --margine in pagine.css): i segni delle 0 e delle 24 restano dentro.
const MARGINE = 22;
// I tipi che durano: si disegnano come barre.
const TIPI_CHE_DURANO: TipoVoce[] = ["sonno", "agitazione", "inattivita"];

// Una voce del giorno: un evento delle telecamere o un inserimento a mano, con quello che serve per disegnarla.
type Voce = {
  id: string;
  categoria: Categoria;
  tipo: TipoVoce;
  ora: string;
  oraFine: string;
  // Minuti dalla mezzanotte del giorno; la fine solo per le barre (null per i segni)
  inizio: number;
  fine: number | null;
  titolo: string;
  dettaglio: string;
  critica: boolean;
  evento: Evento | null;
  inserimento: InserimentoAMano | null;
};

// Un segno sulla linea: una voce o più voci vicine, al minuto del loro centro.
type Segno = {
  voci: Voce[];
  minuto: number;
};

// Il riquadro che compare al passaggio del mouse: le voci, dove sta il segno e quanto è larga la linea (px).
type Riquadro = {
  voci: Voce[];
  x: number;
  y: number;
  larghezzaLinea: number;
};

// "08:07" → 487
function minutiDallOra(ora: string): number {
  return Number(ora.slice(0, 2)) * 60 + Number(ora.slice(3, 5));
}

// I minuti di un istante dentro il giorno: prima del giorno è la mezzanotte, dopo è la mezzanotte dopo.
function minutiNelGiorno(iso: string, fusoOrario: string, giorno: string): number {
  const giornoIstante = giornoDellaCasa(iso, fusoOrario);
  if (giornoIstante < giorno) {
    return 0;
  }
  if (giornoIstante > giorno) {
    return MINUTI_GIORNO;
  }
  return minutiDallOra(oraDellaCasa(iso, fusoOrario));
}

// Titolo e dettaglio di un inserimento a mano, come per gli eventi.
function testiInserimento(inserimento: InserimentoAMano): { titolo: string; dettaglio: string } {
  if (inserimento.tipo === "bevuta") {
    return { titolo: "Drank " + millilitri(inserimento.ml), dettaglio: testoBicchieri(inserimento) };
  }
  if (inserimento.tipo === "dose") {
    return { titolo: "Took " + inserimento.nome, dettaglio: "Planned " + inserimento.orario_previsto };
  }
  let titolo = "Meal";
  if (inserimento.cibi !== "") {
    titolo = maiuscola(inserimento.cibi);
  }
  return { titolo: titolo, dettaglio: testoQuantoMangiato(inserimento.quanto) };
}

function confrontaInizio(a: Voce, b: Voce): number {
  return a.inizio - b.inizio;
}

// Tutte le voci del giorno, in ordine di ora.
function vociDelGiorno(
  eventi: Evento[],
  inserimenti: InserimentoAMano[],
  personalizzazione: Personalizzazione,
  giorno: string,
): Voce[] {
  const fuso = personalizzazione.fuso_orario;
  const voci: Voce[] = [];
  for (const evento of eventi) {
    // Le visite al bagno si vedono solo se la famiglia le ha accese.
    if (evento.tipo === "visita_bagno" && !personalizzazione.regole.visite_bagno_attive) {
      continue;
    }
    const descrizione = descriviEvento(evento, personalizzazione);
    let fine: number | null = null;
    let oraFine = "";
    if (TIPI_CHE_DURANO.includes(evento.tipo) && evento.fine !== null) {
      fine = minutiNelGiorno(evento.fine, fuso, giorno);
      oraFine = oraDellaCasa(evento.fine, fuso);
    }
    voci.push({
      id: evento.id,
      categoria: etichettaDelTipo(evento.tipo).categoria,
      tipo: evento.tipo,
      ora: oraDellaCasa(evento.inizio, fuso),
      oraFine: oraFine,
      inizio: minutiNelGiorno(evento.inizio, fuso, giorno),
      fine: fine,
      titolo: descrizione.titolo,
      dettaglio: descrizione.dettaglio,
      critica: descrizione.gravita === "critico",
      evento: evento,
      inserimento: null,
    });
  }
  for (const inserimento of inserimenti) {
    const testi = testiInserimento(inserimento);
    voci.push({
      id: inserimento.id,
      categoria: etichettaDelTipo(inserimento.tipo).categoria,
      tipo: inserimento.tipo,
      ora: inserimento.ora,
      oraFine: "",
      inizio: minutiDallOra(inserimento.ora),
      fine: null,
      titolo: testi.titolo,
      dettaglio: testi.dettaglio,
      // Un pasto saltato si vede in rosso, come gli avvisi
      critica: inserimento.tipo === "pasto" && inserimento.quanto === "niente",
      evento: null,
      inserimento: inserimento,
    });
  }
  voci.sort(confrontaInizio);
  return voci;
}

// I segni di una corsia: le voci di un istante, unite quando sono più vicine di DISTANZA_SEGNI px. Il segno sta nel
// mezzo delle sue voci; un segno nuovo comincia solo lontano dal precedente, che poi non si sposta più.
function raggruppa(voci: Voce[], pxPerMinuto: number): Segno[] {
  const segni: Segno[] = [];
  for (const voce of voci) {
    const ultimo = segni[segni.length - 1];
    if (ultimo !== undefined && (voce.inizio - ultimo.minuto) * pxPerMinuto < DISTANZA_SEGNI) {
      ultimo.voci.push(voce);
      let somma = 0;
      for (const unita of ultimo.voci) {
        somma = somma + unita.inizio;
      }
      ultimo.minuto = somma / ultimo.voci.length;
    } else {
      segni.push({ voci: [voce], minuto: voce.inizio });
    }
  }
  return segni;
}

// Dove sta un minuto sulla linea, per il CSS: tra i due margini.
function posizione(minuto: number): string {
  const frazione = minuto / MINUTI_GIORNO;
  return "calc(" + MARGINE + "px + (100% - " + 2 * MARGINE + "px) * " + frazione + ")";
}

function larghezzaBarra(inizio: number, fine: number): string {
  const frazione = (fine - inizio) / MINUTI_GIORNO;
  return "calc((100% - " + 2 * MARGINE + "px) * " + frazione + ")";
}

function nomeCategoria(categoria: Categoria): { nome: string; area: string } {
  for (const voce of CATEGORIE) {
    if (voce.categoria === categoria) {
      return voce;
    }
  }
  return CATEGORIE[0];
}

// Quello che legge un lettore di schermo sul pulsante: "08:52, Fall: Fall in the living room".
function etichettaSegno(voci: Voce[]): string {
  const prima = voci[0];
  if (voci.length === 1) {
    let testo = prima.ora;
    if (prima.fine !== null) {
      testo = testo + " to " + prima.oraFine;
    }
    testo = testo + ", " + etichettaDelTipo(prima.tipo).parola + ": " + prima.titolo;
    if (prima.inserimento !== null) {
      testo = testo + ", logged by family";
    }
    return testo;
  }
  const ultima = voci[voci.length - 1];
  const nome = nomeCategoria(prima.categoria).nome;
  return voci.length + " " + nome + " events from " + prima.ora + " to " + ultima.ora;
}

type ProprietaDettagli = {
  evento: Evento;
  personalizzazione: Personalizzazione;
};

// I dettagli di un evento delle telecamere: cosa, dove, quanto è sicuro il modello e la foto di prova.
function DettagliEvento({ evento, personalizzazione }: ProprietaDettagli) {
  const [fotoMancante, setFotoMancante] = useState(false);
  const descrizione = descriviEvento(evento, personalizzazione);
  const indirizzoFoto = indirizzoFotoEvento(evento);
  return (
    <>
      {evento.tipo === "pasto" && <EtichettaPasto quanto={evento.valori.quanto_mangiato} />}
      {evento.tipo !== "pasto" && <p className="testo-secondario">{descrizione.dettaglio}</p>}
      <p className="testo-secondario testo-piccolo">
        {evento.stanza} · {Math.round(evento.confidenza * 100)}% confidence {evento.simulato && <EtichettaSimulato />}
      </p>
      {indirizzoFoto !== null && !fotoMancante && (
        <img
          className="evento-foto"
          src={indirizzoFoto}
          alt={"Evidence photo: " + descrizione.titolo}
          loading="lazy"
          onError={() => setFotoMancante(true)}
        />
      )}
      {evento.ha_foto && indirizzoFoto === null && (
        <div className="evento-foto evento-foto-segnaposto">
          <Icona nome="foto" dimensione={28} />
          <span>Evidence photo</span>
        </div>
      )}
    </>
  );
}

// L'etichetta del tipo: icona, parola e colore della corsia, mai il colore da solo.
function EtichettaTipo({ voce }: { voce: Voce }) {
  const etichetta = etichettaDelTipo(voce.tipo);
  return (
    <span className={"tipo " + nomeCategoria(voce.categoria).area}>
      <Icona nome={etichetta.icona} dimensione={16} /> {etichetta.parola}
    </span>
  );
}

type ProprietaPulsante = {
  classe: string;
  stile: CSSProperties;
  voci: Voce[];
  aperto: boolean;
  idPannello: string;
  onScegli: (voci: Voce[]) => void;
  onMostra: (elemento: HTMLElement, voci: Voce[]) => void;
  onNascondi: () => void;
  children: ReactNode;
};

// Il pulsante di un segno o di una barra. Il riquadro compare con il mouse e con la tastiera, non con il dito: sul
// telefono toccare apre subito il dettaglio.
function PulsanteLinea(proprieta: ProprietaPulsante) {
  const { classe, stile, voci, aperto, idPannello, onScegli, onMostra, onNascondi, children } = proprieta;
  return (
    <button
      type="button"
      className={classe}
      style={stile}
      aria-label={etichettaSegno(voci)}
      aria-expanded={aperto}
      aria-controls={idPannello}
      onClick={() => onScegli(voci)}
      onPointerEnter={(evento) => {
        if (evento.pointerType === "mouse") {
          onMostra(evento.currentTarget, voci);
        }
      }}
      onPointerLeave={onNascondi}
      onFocus={(evento) => {
        if (evento.currentTarget.matches(":focus-visible")) {
          onMostra(evento.currentTarget, voci);
        }
      }}
      onBlur={onNascondi}
    >
      {children}
    </button>
  );
}

type ProprietaLinea = {
  eventi: Evento[];
  inserimenti: InserimentoAMano[];
  personalizzazione: Personalizzazione;
  giorno: string;
  // Le corsie da mostrare (nella casa dell'utente, senza telecamere, solo acqua, cibo e farmaci).
  categorie: Categoria[];
  onCancella: (id: string) => void;
  // L'evento aperto da un avviso ("See it in History"): già aperto ed evidenziato. "" se nessuno.
  eventoScelto: string;
};

export default function LineaDelTempo(proprieta: ProprietaLinea) {
  const { eventi, inserimenti, personalizzazione, giorno, categorie, onCancella, eventoScelto } = proprieta;
  const idPannello = useId();
  const contenitore = useRef<HTMLDivElement>(null);
  const binario = useRef<HTMLDivElement>(null);
  const pannello = useRef<HTMLElement>(null);
  // Larghezza del binario (px): serve per sapere quali segni sono troppo vicini. 0 finché non è misurata.
  const [larghezza, setLarghezza] = useState(0);
  // La voce aperta nel dettaglio (il suo id: il segno aperto è quello che la contiene), "" se nessuna.
  const [scelta, setScelta] = useState(eventoScelto);
  const [riquadro, setRiquadro] = useState<Riquadro | null>(null);
  // Arrivando da un avviso la pagina scorre fino al dettaglio una volta sola, non a ogni cambio di misura.
  const giaScorsa = useRef(false);

  useEffect(() => {
    const elemento = binario.current;
    if (elemento === null) {
      return;
    }
    const osservatore = new ResizeObserver((voci) => {
      setLarghezza(voci[0].contentRect.width);
    });
    osservatore.observe(elemento);
    return () => osservatore.disconnect();
  }, []);

  // Arrivando da un avviso il dettaglio dell'evento è già aperto: la pagina scorre fin lì (il dettaglio compare
  // quando la linea è misurata).
  useEffect(() => {
    if (!giaScorsa.current && eventoScelto !== "" && pannello.current !== null) {
      pannello.current.scrollIntoView({ block: "center" });
      giaScorsa.current = true;
    }
  }, [eventoScelto, larghezza]);

  const voci = vociDelGiorno(eventi, inserimenti, personalizzazione, giorno);
  const pxPerMinuto = Math.max(larghezza - 2 * MARGINE, 1) / MINUTI_GIORNO;
  // Sul telefono le ore ogni 6, sullo schermo largo ogni 3.
  let passoOre = 3;
  if (larghezza < 480) {
    passoOre = 6;
  }

  // Il segno (o la barra) che contiene la voce scelta: le sue voci vanno nel dettaglio.
  let vociAperte: Voce[] = [];

  function mostra(elemento: HTMLElement, vociSegno: Voce[]) {
    if (contenitore.current === null) {
      return;
    }
    const rettangolo = elemento.getBoundingClientRect();
    const linea = contenitore.current.getBoundingClientRect();
    setRiquadro({
      voci: vociSegno,
      x: rettangolo.left + rettangolo.width / 2 - linea.left,
      y: rettangolo.top - linea.top,
      larghezzaLinea: linea.width,
    });
  }

  function nascondi() {
    setRiquadro(null);
  }

  function scegli(vociSegno: Voce[]) {
    if (vociSegno.length > 0 && vociSegno[0].id === scelta) {
      setScelta("");
    } else {
      setScelta(vociSegno[0].id);
    }
  }

  const corsie = [];
  for (let indice = 0; indice < categorie.length; indice++) {
    const categoria = categorie[indice];
    const info = nomeCategoria(categoria);
    const barre: Voce[] = [];
    const istanti: Voce[] = [];
    for (const voce of voci) {
      if (voce.categoria !== categoria) {
        continue;
      }
      if (voce.fine !== null && (voce.fine - voce.inizio) * pxPerMinuto >= 2 * DISTANZA_SEGNI) {
        barre.push(voce);
      } else {
        istanti.push(voce);
      }
    }
    const disegni = [];
    if (larghezza > 0) {
      for (const barra of barre) {
        const fine = barra.fine;
        if (fine === null) {
          continue;
        }
        const aperta = barra.id === scelta;
        if (aperta) {
          vociAperte = [barra];
        }
        let classe = "barra-durata";
        if (barra.critica) {
          classe = classe + " critica";
        }
        if (barra.id === eventoScelto) {
          classe = classe + " evidenziata";
        }
        const stile: CSSProperties = { left: posizione(barra.inizio), width: larghezzaBarra(barra.inizio, fine) };
        disegni.push(
          <PulsanteLinea
            key={barra.id}
            classe={classe}
            stile={stile}
            voci={[barra]}
            aperto={aperta}
            idPannello={idPannello}
            onScegli={scegli}
            onMostra={mostra}
            onNascondi={nascondi}
          >
            <span className="barra-durata-corpo">
              <Icona nome={etichettaDelTipo(barra.tipo).icona} dimensione={14} />
            </span>
          </PulsanteLinea>,
        );
      }
      for (const segno of raggruppa(istanti, pxPerMinuto)) {
        let aperto = false;
        let evidenziato = false;
        let critico = false;
        for (const voce of segno.voci) {
          if (voce.id === scelta) {
            aperto = true;
          }
          if (voce.id === eventoScelto) {
            evidenziato = true;
          }
          if (voce.critica) {
            critico = true;
          }
        }
        if (aperto) {
          vociAperte = segno.voci;
        }
        let classe = "segno";
        if (critico) {
          classe = classe + " critico";
        }
        if (evidenziato) {
          classe = classe + " evidenziato";
        }
        const prima = segno.voci[0];
        disegni.push(
          <PulsanteLinea
            key={prima.id}
            classe={classe}
            stile={{ left: posizione(segno.minuto) }}
            voci={segno.voci}
            aperto={aperto}
            idPannello={idPannello}
            onScegli={scegli}
            onMostra={mostra}
            onNascondi={nascondi}
          >
            <span className="segno-pallina">
              <Icona nome={etichettaDelTipo(prima.tipo).icona} dimensione={17} />
            </span>
            {segno.voci.length > 1 && <span className="segno-numero">{segno.voci.length}</span>}
          </PulsanteLinea>,
        );
      }
    }
    let rifBinario: RefObject<HTMLDivElement | null> | undefined = undefined;
    if (indice === 0) {
      rifBinario = binario;
    }
    corsie.push(
      <div key={categoria} className={"corsia " + info.area} role="group" aria-label={info.nome}>
        <div className="corsia-nome" aria-hidden="true">
          <span className="corsia-pallina">
            <Icona nome={etichettaDelTipo(primoTipo(categoria)).icona} dimensione={16} />
          </span>
          <span className="corsia-parola">{info.nome}</span>
        </div>
        <div className="corsia-binario" ref={rifBinario}>
          {disegni}
        </div>
      </div>,
    );
  }

  // Le ore sopra la linea e le righe verticali delle ore, dietro le corsie
  const ore = [];
  const righe = [];
  for (let ora = 0; ora <= 24; ora++) {
    const minuto = ora * 60;
    if (ora % passoOre === 0) {
      ore.push(
        <span key={ora} className="linea-ora" style={{ left: posizione(minuto) }}>
          {String(ora).padStart(2, "0")}:00
        </span>,
      );
    }
    let classe = "linea-riga";
    if (ora % passoOre === 0) {
      classe = classe + " forte";
    }
    righe.push(<span key={ora} className={classe} style={{ left: posizione(minuto) }} />);
  }

  return (
    <div className="pila-larga">
      <div
        ref={contenitore}
        className="scheda linea"
        onKeyDown={(evento) => {
          if (evento.key === "Escape") {
            nascondi();
          }
        }}
      >
        <div className="linea-ore" aria-hidden="true">
          <div className="linea-ore-binario">{ore}</div>
        </div>
        <div className="linea-corsie">
          <div className="linea-sfondo" aria-hidden="true">
            {/* La notte, dalle 22 alle 6, appena più scura */}
            <span className="linea-notte" style={{ left: posizione(0), width: larghezzaBarra(0, 360) }} />
            <span className="linea-notte" style={{ left: posizione(1320), width: larghezzaBarra(1320, 1440) }} />
            {righe}
          </div>
          {corsie}
        </div>
        {riquadro !== null && <RiquadroVoci riquadro={riquadro} />}
      </div>
      {vociAperte.length > 0 && (
        <section ref={pannello} id={idPannello} className="scheda pannello-linea entrata-singola" aria-label="Details">
          <div className="pannello-linea-testa">
            <h2>{titoloPannello(vociAperte)}</h2>
            <button type="button" className="pulsante pulsante-secondario" onClick={() => setScelta("")}>
              <Icona nome="chiudi" /> Close
            </button>
          </div>
          <div className="pila-larga">
            {vociAperte.map((voce) => (
              <article key={voce.id} className={classeDettaglio(voce, eventoScelto)}>
                <div className="riga" style={{ gap: 8 }}>
                  <span className="dettaglio-ora">
                    {voce.ora}
                    {voce.fine !== null && " – " + voce.oraFine}
                  </span>
                  <EtichettaTipo voce={voce} />
                </div>
                <h3>{voce.titolo}</h3>
                {voce.evento !== null && <DettagliEvento evento={voce.evento} personalizzazione={personalizzazione} />}
                {voce.inserimento !== null && (
                  <InserimentoAperto voce={voce} inserimento={voce.inserimento} onCancella={onCancella} />
                )}
              </article>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

// L'icona della corsia: quella del primo tipo della categoria.
function primoTipo(categoria: Categoria): TipoVoce {
  if (categoria === "allarmi") {
    return "caduta";
  }
  if (categoria === "acqua") {
    return "bevuta";
  }
  if (categoria === "cibo") {
    return "pasto";
  }
  if (categoria === "farmaci") {
    return "farmaco";
  }
  if (categoria === "notte") {
    return "sonno";
  }
  return "agitazione";
}

// Il titolo del dettaglio: il titolo della voce lo ripete già la voce stessa, qui basta dire cosa si sta guardando.
function titoloPannello(voci: Voce[]): string {
  if (voci.length === 1) {
    return "Details";
  }
  return voci.length + " " + nomeCategoria(voci[0].categoria).nome + " events";
}

// Ogni evento del pannello ha il velo del colore della sua corsia (gonfiabile.css)
function classeDettaglio(voce: Voce, eventoScelto: string): string {
  let classe = "riquadro dettaglio-voce " + nomeCategoria(voce.categoria).area;
  if (voce.id === eventoScelto) {
    classe = classe + " evidenziata";
  }
  return classe;
}

type ProprietaInserimento = {
  voce: Voce;
  inserimento: InserimentoAMano;
  onCancella: (id: string) => void;
};

// Un inserimento a mano aperto: il dettaglio, "Logged by family" e il pulsante per toglierlo.
function InserimentoAperto({ voce, inserimento, onCancella }: ProprietaInserimento) {
  return (
    <>
      {voce.dettaglio !== "" && <p className="testo-secondario">{voce.dettaglio}</p>}
      <div>
        <EtichettaAMano />
      </div>
      <div>
        <button
          type="button"
          className="pulsante pulsante-pericolo"
          aria-label={"Delete " + voce.titolo + " logged at " + voce.ora}
          onClick={() => onCancella(inserimento.id)}
        >
          <Icona nome="cestino" /> Delete
        </button>
      </div>
    </>
  );
}

// Il riquadro del passaggio del mouse: sopra il segno, senza uscire dai lati della linea. Ripete quello che dice
// l'etichetta del pulsante, per questo è nascosto ai lettori di schermo.
function RiquadroVoci({ riquadro }: { riquadro: Riquadro }) {
  const larghezza = Math.min(300, riquadro.larghezzaLinea - 16);
  const sinistra = Math.max(8, Math.min(riquadro.x - larghezza / 2, riquadro.larghezzaLinea - larghezza - 8));
  const stile: CSSProperties = { left: sinistra, top: riquadro.y - 6, width: larghezza };
  const prima = riquadro.voci[0];
  if (riquadro.voci.length === 1) {
    return (
      <div className="riquadro-linea" style={stile} aria-hidden="true">
        <div className="riga" style={{ gap: 8 }}>
          <strong>
            {prima.ora}
            {prima.fine !== null && " – " + prima.oraFine}
          </strong>
          <EtichettaTipo voce={prima} />
        </div>
        <p>
          <strong>{prima.titolo}</strong>
        </p>
        {prima.dettaglio !== "" && <p className="testo-secondario testo-piccolo">{prima.dettaglio}</p>}
        {prima.inserimento !== null && <EtichettaAMano />}
      </div>
    );
  }
  // Più voci vicine: le prime quattro, con l'ora
  const righe = [];
  for (let i = 0; i < riquadro.voci.length && i < 4; i++) {
    const voce = riquadro.voci[i];
    righe.push(
      <li key={voce.id}>
        <strong>{voce.ora}</strong> {voce.titolo}
      </li>,
    );
  }
  return (
    <div className="riquadro-linea" style={stile} aria-hidden="true">
      <div className="riga" style={{ gap: 8 }}>
        <EtichettaTipo voce={prima} />
        <strong>{riquadro.voci.length} events</strong>
      </div>
      <ul className="riquadro-linea-elenco">{righe}</ul>
      {riquadro.voci.length > 4 && (
        <p className="testo-secondario testo-piccolo">and {riquadro.voci.length - 4} more · click to see all</p>
      )}
    </div>
  );
}
