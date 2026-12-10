// Cameras. Casa del cliente (Marco, 06/12): come collegare SAGE Home sul PC di casa. Si scarica sage.env con il token
// della casa; gli indirizzi delle telecamere e le zone si scelgono sul PC, nella pagina che apre SAGE Home (Marco,
// 07/12: così non passano mai dal browser né dal server, D21). Casa demo: le telecamere che hanno registrato i video.
// Rifatta l'08/12 (Marco: "pagina scentrata"): lo stato in evidenza, la striscia del ritardo, i tre passi a schede, le
// telecamere in griglia con la scorciatoia "Edit cameras and zones".
import { useEffect, useState } from "react";
import { Link } from "react-router";
import type { Casa, Evento, Personalizzazione, Unita } from "../contratti";
import {
  INDIRIZZO_API,
  INDIRIZZO_GUIDA,
  leggiCasa,
  leggiEventi,
  leggiPeriodo,
  leggiPersonalizzazione,
  messaggioErrore,
  nuovoTokenProgramma,
} from "../api";
import { giornoDellaCasa, giornoEMese, giornoLungo, oggiNellaCasa, oraDaMostrare, quanti } from "../formato";
import { useUnita } from "../unita";
import ModuloUnita from "../personalizzazione/ModuloUnita";
import Caricamento from "../componenti/Caricamento";
import Icona, { type NomeIcona } from "../componenti/Icona";
import Pulsante from "../componenti/Pulsante";
import Scheda from "../componenti/Scheda";
import ScorciatoiaZone from "../componenti/ScorciatoiaZone";
import TitoloPagina from "../componenti/TitoloPagina";

type Proprieta = {
  demo: boolean;
  // L'unità della casa si sceglie anche qui (Marco, 08/12): salvata sul server, o nel browser per la casa demo.
  onCambiaUnita: (unita: Unita) => void;
};

export default function Telecamere({ demo, onCambiaUnita }: Proprieta) {
  if (demo) {
    return <TelecamereCasaDemo onCambiaUnita={onCambiaUnita} />;
  }
  return <TelecamereCasaCliente onCambiaUnita={onCambiaUnita} />;
}

type ProprietaCasa = {
  onCambiaUnita: (unita: Unita) => void;
};

// Fa scaricare al browser un file di testo creato qui, senza passare dal server.
function scaricaFile(nome: string, testo: string) {
  const file = new Blob([testo], { type: "text/plain" });
  const indirizzo = URL.createObjectURL(file);
  const collegamento = document.createElement("a");
  collegamento.href = indirizzo;
  collegamento.download = nome;
  collegamento.click();
  URL.revokeObjectURL(indirizzo);
}

// L'indirizzo della web app: SAGE Home la apre quando parte (coordinatore, 09/12).
function testoSageEnv(token: string): string {
  return (
    "# SAGE Home: the address of the SAGE server and the token of your home. Keep this file private.\n" +
    "INDIRIZZO_BACKEND=" +
    INDIRIZZO_API +
    "\n" +
    "TOKEN_CASA=" +
    token +
    "\n" +
    "INDIRIZZO_WEB_APP=" +
    window.location.origin +
    "/\n"
  );
}

// Quanti minuti senza notizie sono ancora normali: SAGE Home chiede le impostazioni ogni 5 minuti (segno di vita).
const MINUTI_DA_COLLEGATO = 12;
// Lo stato si rilegge da solo: avviato SAGE Home, la pagina passa a "Connected" senza ricaricarla.
const RILETTURA_MILLISECONDI = 30000;

type StatoCollegamento = {
  titolo: string;
  dettaglio: string;
  // stato-buono, stato-attenzione, stato-neutro (componenti.css): il colore tenue della bolla
  classe: string;
  icona: NomeIcona;
};

// "today at 3:15 PM" oppure "14 Dec at 15:20", nel fuso e nell'unità della casa.
function quando(iso: string, fuso: string, unita: Unita): string {
  const ora = oraDaMostrare(iso, fuso, unita);
  const giorno = giornoDellaCasa(iso, fuso);
  if (giorno === oggiNellaCasa(fuso)) {
    return "today at " + ora;
  }
  return giornoEMese(giorno, unita) + " at " + ora;
}

// "Connected", "Not connected yet" o "Is the computer on?", dall'ultima volta che SAGE Home si è fatto sentire
// (le stesse parole della guida, sito/download.html#problem-connected).
function statoCollegamento(casa: Casa, fuso: string, unita: Unita): StatoCollegamento {
  if (casa.ultimo_contatto === null) {
    return {
      titolo: "Not connected yet",
      dettaglio: "Nothing has arrived from SAGE Home. Follow the three steps below.",
      classe: "stato-neutro",
      icona: "orologio",
    };
  }
  const ultimo = "Last contact " + quando(casa.ultimo_contatto, fuso, unita);
  const minuti = Math.round((Date.now() - new Date(casa.ultimo_contatto).getTime()) / 60000);
  if (minuti < MINUTI_DA_COLLEGATO) {
    return {
      titolo: "Connected",
      dettaglio: "SAGE Home is running. " + ultimo + ".",
      classe: "stato-buono",
      icona: "spunta",
    };
  }
  return {
    titolo: "Not heard from SAGE Home",
    dettaglio: ultimo + ". Is the computer on?",
    classe: "stato-attenzione",
    icona: "avviso",
  };
}

// Di quanti minuti è indietro SAGE Home (Marco, 08/12): solo da 2 minuti in su e se l'ha detto negli ultimi 5 minuti
// (lo manda ogni minuto); altrimenti 0 e niente striscia.
function minutiDiRitardo(casa: Casa): number {
  if (casa.ritardo_secondi === null || casa.ritardo_aggiornato === null) {
    return 0;
  }
  const minutiDaAllora = (Date.now() - new Date(casa.ritardo_aggiornato).getTime()) / 60000;
  if (casa.ritardo_secondi < 120 || minutiDaAllora > 5) {
    return 0;
  }
  return Math.round(casa.ritardo_secondi / 60);
}

// Le telecamere senza video (Marco, 10/12: avvisare se la telecamera non è collegata): solo se SAGE Home l'ha detto
// negli ultimi 5 minuti; se tace, lo stato in alto dice già che SAGE Home non si sente.
function senzaVideo(casa: Casa): string[] {
  if (casa.ritardo_aggiornato === null) {
    return [];
  }
  const minutiDaAllora = (Date.now() - new Date(casa.ritardo_aggiornato).getTime()) / 60000;
  if (minutiDaAllora > 5) {
    return [];
  }
  return casa.telecamere_senza_video;
}

function TelecamereCasaCliente({ onCambiaUnita }: ProprietaCasa) {
  const unita = useUnita();
  const [personalizzazione, setPersonalizzazione] = useState<Personalizzazione | null>(null);
  const [casa, setCasa] = useState<Casa | null>(null);
  const [errore, setErrore] = useState("");
  const [problemaToken, setProblemaToken] = useState("");

  useEffect(() => {
    // Lasciata la pagina, una lettura ancora in corso non tocca più lo stato.
    let fermato = false;
    async function carica() {
      try {
        const nuovaPersonalizzazione = await leggiPersonalizzazione(false);
        const nuovaCasa = await leggiCasa();
        if (!fermato) {
          setPersonalizzazione(nuovaPersonalizzazione);
          setCasa(nuovaCasa);
        }
      } catch (problema) {
        if (!fermato) {
          setErrore(messaggioErrore(problema));
        }
      }
    }
    carica();
    const timer = window.setInterval(carica, RILETTURA_MILLISECONDI);
    return () => {
      fermato = true;
      window.clearInterval(timer);
    };
  }, []);

  if (personalizzazione === null || casa === null) {
    return <Caricamento errore={errore} />;
  }
  const telecamere = personalizzazione.telecamere;
  const stato = statoCollegamento(casa, personalizzazione.fuso_orario, unita);
  const ritardo = minutiDiRitardo(casa);
  const idSenzaVideo = senzaVideo(casa);
  const nomiSenzaVideo: string[] = [];
  for (const telecamera of telecamere) {
    if (idSenzaVideo.includes(telecamera.id)) {
      nomiSenzaVideo.push(telecamera.nome);
    }
  }

  async function scaricaSageEnv() {
    if (casa !== null && casa.programma_collegato) {
      const conferma = window.confirm(
        "A new sage.env replaces the old one: SAGE Home stops sending data until you put the new file in its folder. " +
          "Continue?",
      );
      if (!conferma) {
        return;
      }
    }
    setProblemaToken("");
    try {
      const nuovo = await nuovoTokenProgramma();
      scaricaFile("sage.env", testoSageEnv(nuovo.token));
      setCasa(await leggiCasa());
    } catch (problema) {
      setProblemaToken(messaggioErrore(problema));
    }
  }

  return (
    <div className="pila-larga entrata pagina-stretta">
      <TitoloPagina titolo="Cameras" sotto="Connect SAGE Home on a computer at home." />

      {/* Lo stato in evidenza (Marco, 08/12), con la striscia del ritardo solo qui e non in Today */}
      <section className="scheda scheda-stato" aria-live="polite">
        <span className={"bolla-icona bolla-stato " + stato.classe} aria-hidden="true">
          <Icona nome={stato.icona} dimensione={30} />
        </span>
        <div className="pila" style={{ gap: 4 }}>
          <p className="testo-secondario testo-piccolo">SAGE Home</p>
          <h2>{stato.titolo}</h2>
          <p className="testo-secondario">{stato.dettaglio}</p>
        </div>
      </section>
      {ritardo > 0 && (
        <div className="striscia-ritardo" role="status">
          <span className="bolla-icona" aria-hidden="true">
            <Icona nome="clessidra" />
          </span>
          <p>
            <strong>SAGE Home is {quanti(ritardo, "minute", "minutes")} behind</strong> (a busy moment). Nothing is
            lost: events will appear a little late.
          </p>
        </div>
      )}
      {nomiSenzaVideo.length > 0 && (
        <div className="striscia-ritardo striscia-senza-video" role="alert">
          <span className="bolla-icona" aria-hidden="true">
            <Icona nome="avviso" />
          </span>
          <p>
            <strong>No video from {nomiSenzaVideo.join(", ")}.</strong> Check that the camera is on and connected to the
            home Wi-Fi. SAGE Home keeps trying by itself.
          </p>
        </div>
      )}

      <h2 className="titolo-passi">Set up in three steps</h2>
      <ol className="passi-collega">
        <li className="scheda passo-collega">
          <span className="bolla-icona" aria-hidden="true">
            <Icona nome="casa" />
          </span>
          <div className="passo-collega-testi">
            <h3>Download SAGE Home</h3>
            <p className="testo-secondario">
              It runs on a computer at home that stays on: Windows 10 or 11, a Mac with an Apple chip, or Linux. The
              videos never leave the house.
            </p>
            <a className="pulsante pulsante-principale" href={INDIRIZZO_GUIDA} target="_blank" rel="noreferrer">
              Open the picture guide <Icona nome="freccia" />
            </a>
          </div>
          <span className="passo-collega-numero" aria-hidden="true">
            1
          </span>
        </li>
        <li className="scheda passo-collega">
          <span className="bolla-icona" aria-hidden="true">
            <Icona nome="documento" />
          </span>
          <div className="passo-collega-testi">
            <h3>Download your home's key</h3>
            <p className="testo-secondario">
              sage.env lets SAGE Home send events here. Leave it in Downloads: SAGE Home finds it. Keep it private.
            </p>
            <Pulsante variante="secondario" onClick={scaricaSageEnv}>
              <Icona nome="documento" /> Download sage.env
            </Pulsante>
            {problemaToken !== "" && (
              <p className="campo-aiuto" role="alert" style={{ color: "var(--critico-testo)" }}>
                {problemaToken}
              </p>
            )}
          </div>
          <span className="passo-collega-numero" aria-hidden="true">
            2
          </span>
        </li>
        <li className="scheda passo-collega">
          <span className="bolla-icona" aria-hidden="true">
            <Icona nome="telecamera" />
          </span>
          <div className="passo-collega-testi">
            <h3>Start it and connect the cameras</h3>
            <p className="testo-secondario">
              In the SAGE Home folder, double-click Start SAGE Home. A page opens on that computer: pick each camera,
              check the picture, draw its zones and press Save. Addresses and passwords stay on that computer.
            </p>
          </div>
          <span className="passo-collega-numero" aria-hidden="true">
            3
          </span>
        </li>
      </ol>

      <Scheda titolo="Your cameras" icona="telecamera">
        <div className="pila-larga">
          {telecamere.length === 0 && <p className="testo-secondario">No cameras yet: add them in Settings.</p>}
          {telecamere.length > 0 && (
            <ul className="griglia-telecamere">
              {telecamere.map((telecamera) => (
                <li key={telecamera.id} className="riquadro riga" style={{ flexWrap: "nowrap" }}>
                  <span className="bolla-icona bolla-piccola" aria-hidden="true">
                    <Icona nome="telecamera" dimensione={18} />
                  </span>
                  <div style={{ minWidth: 0 }}>
                    <strong>{telecamera.nome}</strong>
                    <p className="testo-secondario testo-piccolo">{telecamera.stanza}</p>
                    {idSenzaVideo.includes(telecamera.id) && (
                      <p className="testo-piccolo" style={{ color: "var(--critico-testo)" }}>
                        No video
                      </p>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
          <ScorciatoiaZone />
          <Link to="/settings" className="pulsante pulsante-secondario">
            <Icona nome="cursori" /> Add or rename cameras
          </Link>
        </div>
      </Scheda>

      <Scheda titolo="Units" icona="goccia">
        <ModuloUnita valore={unita} onCambia={onCambiaUnita} />
      </Scheda>
    </div>
  );
}

function TelecamereCasaDemo({ onCambiaUnita }: ProprietaCasa) {
  const unita = useUnita();
  const [personalizzazione, setPersonalizzazione] = useState<Personalizzazione | null>(null);
  const [giorno, setGiorno] = useState("");
  const [eventi, setEventi] = useState<Evento[] | null>(null);
  const [errore, setErrore] = useState("");

  useEffect(() => {
    async function carica() {
      try {
        const ultimo = (await leggiPeriodo(true)).al;
        setGiorno(ultimo);
        setPersonalizzazione(await leggiPersonalizzazione(true));
        setEventi(await leggiEventi(true, ultimo, ultimo, null));
      } catch (problema) {
        setErrore(messaggioErrore(problema));
      }
    }
    carica();
  }, []);

  if (personalizzazione === null || eventi === null) {
    return <Caricamento errore={errore} />;
  }

  // Quanti eventi ha visto ogni telecamera nel giorno della casa demo (dalle "fonti" di ogni evento).
  const eventiPerTelecamera: Record<string, number> = {};
  for (const telecamera of personalizzazione.telecamere) {
    eventiPerTelecamera[telecamera.id] = 0;
  }
  for (const evento of eventi) {
    for (const fonte of evento.fonti) {
      if (fonte.telecamera_id in eventiPerTelecamera) {
        eventiPerTelecamera[fonte.telecamera_id] = eventiPerTelecamera[fonte.telecamera_id] + 1;
      }
    }
  }

  return (
    <div className="pila-larga entrata">
      <TitoloPagina
        titolo="Cameras"
        sotto="The demo home's cameras recorded real scenes; SAGE processed the videos offline."
      />
      <div className="griglia">
        {personalizzazione.telecamere.map((telecamera) => (
          <Scheda key={telecamera.id}>
            <div className="riga-spaziata">
              <div className="riga">
                <span className="bolla-icona">
                  <Icona nome="telecamera" />
                </span>
                <div>
                  <h3>{telecamera.nome}</h3>
                  <p className="testo-secondario testo-piccolo">{telecamera.stanza}</p>
                </div>
              </div>
              <span className="stato stato-buono">
                <Icona nome="spunta" dimensione={18} /> Recorded video
              </span>
            </div>
            <p className="testo-secondario" style={{ marginTop: 12 }}>
              {eventiPerTelecamera[telecamera.id]} events seen on {giornoLungo(giorno, unita)}
            </p>
          </Scheda>
        ))}
      </div>
      <Scheda titolo="Units" icona="goccia">
        <ModuloUnita valore={unita} onCambia={onCambiaUnita} />
      </Scheda>
    </div>
  );
}
