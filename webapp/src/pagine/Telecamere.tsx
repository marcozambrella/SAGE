// Cameras. Casa del cliente (Marco, 06/12): come collegare SAGE Home sul PC di casa. Si scarica sage.env con il token
// della casa; gli indirizzi delle telecamere e le zone si scelgono sul PC, nella pagina che apre SAGE Home (Marco,
// 07/12: così non passano mai dal browser né dal server, D21). Casa demo: le telecamere che hanno registrato i video.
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
import { giornoLungo } from "../formato";
import { useUnita } from "../unita";
import ModuloUnita from "../personalizzazione/ModuloUnita";
import Caricamento from "../componenti/Caricamento";
import Icona from "../componenti/Icona";
import Pulsante from "../componenti/Pulsante";
import Scheda from "../componenti/Scheda";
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

function testoSageEnv(token: string): string {
  return (
    "# SAGE Home: the address of the SAGE server and the token of your home. Keep this file private.\n" +
    "INDIRIZZO_BACKEND=" +
    INDIRIZZO_API +
    "\n" +
    "TOKEN_CASA=" +
    token +
    "\n"
  );
}

// Quanti minuti senza notizie sono ancora normali: SAGE Home chiede le impostazioni ogni 5 minuti (segno di vita).
const MINUTI_DA_COLLEGATO = 12;

// "Connected" o "Not connected yet", dall'ultima volta che SAGE Home si è fatto sentire.
function statoCollegamento(casa: Casa): string {
  if (casa.ultimo_contatto === null) {
    return "Not connected yet: nothing has arrived from SAGE Home.";
  }
  const minuti = Math.round((Date.now() - new Date(casa.ultimo_contatto).getTime()) / 60000);
  if (minuti < MINUTI_DA_COLLEGATO) {
    return "Connected: SAGE Home is running.";
  }
  return "SAGE Home last checked in on " + new Date(casa.ultimo_contatto).toLocaleString() + ". Is the computer on?";
}

function TelecamereCasaCliente({ onCambiaUnita }: ProprietaCasa) {
  const unita = useUnita();
  const [personalizzazione, setPersonalizzazione] = useState<Personalizzazione | null>(null);
  const [casa, setCasa] = useState<Casa | null>(null);
  const [errore, setErrore] = useState("");
  const [problemaToken, setProblemaToken] = useState("");

  useEffect(() => {
    async function carica() {
      try {
        setPersonalizzazione(await leggiPersonalizzazione(false));
        setCasa(await leggiCasa());
      } catch (problema) {
        setErrore(messaggioErrore(problema));
      }
    }
    carica();
  }, []);

  if (personalizzazione === null || casa === null) {
    return <Caricamento errore={errore} />;
  }
  const telecamere = personalizzazione.telecamere;
  const nomiTelecamere: string[] = [];
  for (const telecamera of telecamere) {
    nomiTelecamere.push(telecamera.nome + " (" + telecamera.stanza + ")");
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

      <Scheda titolo="Status" icona="telecamera">
        <p className="testo-secondario">{statoCollegamento(casa)}</p>
      </Scheda>

      <Scheda titolo="1. Download SAGE Home" icona="freccia">
        <div className="pila">
          <p className="testo-secondario">
            SAGE Home runs the recognition models on a computer at home, which stays on: Windows 10 or 11, a Mac with an
            Apple chip, or Linux. The videos never leave the house: only the events reach this app. The guide walks you
            through it step by step.
          </p>
          <a className="pulsante pulsante-principale" href={INDIRIZZO_GUIDA} target="_blank" rel="noreferrer">
            Open the download guide <Icona nome="freccia" />
          </a>
        </div>
      </Scheda>

      <Scheda titolo="2. Your home's key" icona="documento">
        <div className="pila">
          <p className="testo-secondario">
            sage.env lets SAGE Home send events to this app. You can leave it in the Downloads folder: SAGE Home finds
            it there. It holds your home's private key: keep it safe.
          </p>
          <Pulsante onClick={scaricaSageEnv}>
            <Icona nome="documento" /> Download sage.env
          </Pulsante>
          {problemaToken !== "" && (
            <p className="campo-aiuto" role="alert" style={{ color: "var(--critico-testo)" }}>
              {problemaToken}
            </p>
          )}
        </div>
      </Scheda>

      <Scheda titolo="3. Connect the cameras" icona="telecamera">
        <div className="pila-larga">
          <p className="testo-secondario">
            In the SAGE Home folder, double-click Start SAGE Home. The first time, a page opens on the computer: it
            finds the cameras on the home network, shows each one live and lets you draw its zones; then SAGE Home
            starts by itself. To change the cameras later, double-click Connect cameras. Camera addresses and passwords
            stay on that computer.
          </p>
          {telecamere.length === 0 && <p className="testo-secondario">No cameras yet: add them in Settings.</p>}
          {telecamere.length > 0 && <p>Cameras to connect: {nomiTelecamere.join(", ")}.</p>}
          <Link to="/settings" className="pulsante pulsante-secondario">
            <Icona nome="cursori" /> Add or edit cameras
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
