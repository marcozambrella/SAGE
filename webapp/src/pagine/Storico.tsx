// History (Marco, 03/12 sera): giorno per giorno, la linea del tempo dalle 0 alle 24 con gli eventi delle telecamere
// e gli inserimenti a mano, divisa in corsie per categoria (componenti/LineaDelTempo.tsx). Il giorno si sceglie dalla
// striscia in alto; da un avviso si arriva con il giorno e l'evento già aperto.
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import type { Evento, Personalizzazione } from "../contratti";
import {
  leggiEventiDemo,
  leggiPeriodoDemo,
  leggiPersonalizzazioneDemo,
  messaggioErrore,
  type GiorniDemo,
} from "../api";
import type { Categoria } from "../descrizioni";
import { giornoLungo, oggiNellaCasa } from "../formato";
import { giorniDellaStriscia } from "../giorni";
import { delGiorno, useInserimenti } from "../inserimenti";
import Caricamento from "../componenti/Caricamento";
import InAttesaTelecamere from "../componenti/InAttesaTelecamere";
import LineaDelTempo from "../componenti/LineaDelTempo";
import StrisciaGiorni from "../componenti/StrisciaGiorni";
import TitoloPagina from "../componenti/TitoloPagina";

// Le corsie: nella casa demo tutte; nella casa dell'utente, senza telecamere, solo quelle che si segnano a mano.
const CORSIE_DEMO: Categoria[] = ["allarmi", "acqua", "cibo", "farmaci", "notte", "attivita"];
const CORSIE_A_MANO: Categoria[] = ["acqua", "cibo", "farmaci"];

type Proprieta = {
  demo: boolean;
  personalizzazione: Personalizzazione | null;
};

export default function Storico({ demo, personalizzazione }: Proprieta) {
  if (demo || personalizzazione === null) {
    return <StoricoCasaDemo />;
  }
  return <StoricoCasaUtente personalizzazione={personalizzazione} />;
}

// Casa dell'utente: senza telecamere la linea ha solo quello che ha segnato la famiglia.
function StoricoCasaUtente({ personalizzazione }: { personalizzazione: Personalizzazione }) {
  const oggi = oggiNellaCasa(personalizzazione.fuso_orario);
  const [giorno, setGiorno] = useState(oggi);
  const { inserimenti, cancella } = useInserimenti(false);

  const giorni = giorniDellaStriscia(oggi, "");
  const delGiornoScelto = delGiorno(inserimenti, giorno);

  return (
    <div className="pila-larga entrata">
      <TitoloPagina titolo="History" sotto={giornoLungo(giorno)} />
      <StrisciaGiorni giorni={giorni} giorno={giorno} onScegli={setGiorno} />
      {delGiornoScelto.length === 0 && (
        <p className="scheda testo-secondario">
          Nothing was logged on this day. You can log drinks, meals and doses on Water, Food and Medications.
        </p>
      )}
      {delGiornoScelto.length > 0 && (
        <LineaDelTempo
          key={giorno}
          eventi={[]}
          inserimenti={delGiornoScelto}
          personalizzazione={personalizzazione}
          giorno={giorno}
          categorie={CORSIE_A_MANO}
          onCancella={cancella}
          eventoScelto=""
        />
      )}
      <InAttesaTelecamere
        testo={
          "A timeline of " +
          personalizzazione.anziano.nome +
          "'s days, with a photo for each important moment, will appear here once the cameras are connected."
        }
        paginaDemo="/demo/history"
      />
    </div>
  );
}

function StoricoCasaDemo() {
  const [periodo, setPeriodo] = useState<GiorniDemo | null>(null);
  const [personalizzazione, setPersonalizzazione] = useState<Personalizzazione | null>(null);
  const [giorno, setGiorno] = useState("");
  const [eventi, setEventi] = useState<Evento[] | null>(null);
  const [errore, setErrore] = useState("");
  const { inserimenti, cancella } = useInserimenti(true);
  // Da un avviso si arriva qui con il giorno e l'evento da aprire: "?giorno=AAAA-MM-GG&evento=id".
  const [parametri] = useSearchParams();
  const giornoChiesto = parametri.get("giorno");
  let eventoChiesto = parametri.get("evento");
  if (eventoChiesto === null) {
    eventoChiesto = "";
  }

  // Prima si chiede quali giorni ha la casa demo: si parte dall'ultimo, o dal giorno chiesto se è tra quelli.
  useEffect(() => {
    async function carica() {
      try {
        const giorniDemo = await leggiPeriodoDemo();
        setPersonalizzazione(await leggiPersonalizzazioneDemo());
        setPeriodo(giorniDemo);
        if (giornoChiesto !== null && giornoChiesto >= giorniDemo.dal && giornoChiesto <= giorniDemo.al) {
          setGiorno(giornoChiesto);
        } else {
          setGiorno(giorniDemo.al);
        }
      } catch (problema) {
        setErrore(messaggioErrore(problema));
      }
    }
    carica();
    // Si rilegge anche quando cambia il giorno chiesto (un altro avviso aperto mentre si è già qui).
  }, [giornoChiesto]);

  // Poi gli eventi del giorno scelto.
  useEffect(() => {
    async function carica() {
      if (giorno === "") {
        return;
      }
      setEventi(null);
      setErrore("");
      try {
        setEventi(await leggiEventiDemo(giorno, giorno, null));
      } catch (problema) {
        setErrore(messaggioErrore(problema));
      }
    }
    carica();
  }, [giorno]);

  if (periodo === null) {
    return <Caricamento errore={errore} />;
  }

  // Gli ultimi giorni della casa demo, dal più recente, senza andare prima del primo giorno.
  const giorni = giorniDellaStriscia(periodo.al, periodo.dal);

  let contenuto = <Caricamento errore={errore} />;
  if (personalizzazione !== null && eventi !== null) {
    const delGiornoScelto = delGiorno(inserimenti, giorno);
    if (eventi.length === 0 && delGiornoScelto.length === 0) {
      contenuto = <p className="scheda testo-secondario">Nothing was recorded on this day.</p>;
    } else {
      contenuto = (
        // key: un altro giorno o un altro avviso ridisegnano la linea da capo, con il dettaglio giusto aperto
        <LineaDelTempo
          key={giorno + eventoChiesto}
          eventi={eventi}
          inserimenti={delGiornoScelto}
          personalizzazione={personalizzazione}
          giorno={giorno}
          categorie={CORSIE_DEMO}
          onCancella={cancella}
          eventoScelto={eventoChiesto}
        />
      );
    }
  }

  return (
    <div className="pila-larga entrata">
      <TitoloPagina titolo="History" sotto={giornoLungo(giorno)} />
      <StrisciaGiorni giorni={giorni} giorno={giorno} onScegli={setGiorno} />
      {contenuto}
    </div>
  );
}
