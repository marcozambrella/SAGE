// History (Marco, 03/12 sera): giorno per giorno, la linea del tempo dalle 0 alle 24 con gli eventi delle telecamere
// e gli inserimenti a mano, divisa in corsie per categoria (componenti/LineaDelTempo.tsx). Il giorno si sceglie dalla
// striscia in alto; da un avviso si arriva con il giorno e l'evento già aperto.
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import type { Evento, Personalizzazione } from "../contratti";
import { leggiEventi, leggiPeriodo, leggiPersonalizzazione, messaggioErrore, type GiorniCasa } from "../api";
import type { Categoria } from "../descrizioni";
import { giornoLungo } from "../formato";
import { giorniDellaStriscia } from "../giorni";
import { useUnita } from "../unita";
import { delGiorno, useInserimenti } from "../inserimenti";
import Caricamento from "../componenti/Caricamento";
import LineaDelTempo from "../componenti/LineaDelTempo";
import StrisciaGiorni from "../componenti/StrisciaGiorni";
import TitoloPagina from "../componenti/TitoloPagina";

// Tutte le corsie, nella casa demo e in quella del cliente (le telecamere vere arrivano dal programma di casa).
const CORSIE: Categoria[] = ["allarmi", "acqua", "cibo", "farmaci", "notte", "attivita"];

type Proprieta = {
  demo: boolean;
};

export default function Storico({ demo }: Proprieta) {
  const unita = useUnita();
  const [periodo, setPeriodo] = useState<GiorniCasa | null>(null);
  const [personalizzazione, setPersonalizzazione] = useState<Personalizzazione | null>(null);
  const [giorno, setGiorno] = useState("");
  const [eventi, setEventi] = useState<Evento[] | null>(null);
  const [errore, setErrore] = useState("");
  const { inserimenti, cancella } = useInserimenti(demo);
  // Da un avviso si arriva qui con il giorno e l'evento da aprire: "?giorno=AAAA-MM-GG&evento=id".
  const [parametri] = useSearchParams();
  const giornoChiesto = parametri.get("giorno");
  let eventoChiesto = parametri.get("evento");
  if (eventoChiesto === null) {
    eventoChiesto = "";
  }

  // Prima si chiede quali giorni ha la casa: si parte dall'ultimo, o dal giorno chiesto se è tra quelli.
  useEffect(() => {
    async function carica() {
      try {
        const giorni = await leggiPeriodo(demo);
        setPersonalizzazione(await leggiPersonalizzazione(demo));
        setPeriodo(giorni);
        if (giornoChiesto !== null && giornoChiesto >= giorni.dal && giornoChiesto <= giorni.al) {
          setGiorno(giornoChiesto);
        } else {
          setGiorno(giorni.al);
        }
      } catch (problema) {
        setErrore(messaggioErrore(problema));
      }
    }
    carica();
    // Si rilegge anche quando cambia il giorno chiesto (un altro avviso aperto mentre si è già qui).
  }, [demo, giornoChiesto]);

  // Poi gli eventi del giorno scelto.
  useEffect(() => {
    async function carica() {
      if (giorno === "") {
        return;
      }
      setEventi(null);
      setErrore("");
      try {
        setEventi(await leggiEventi(demo, giorno, giorno, null));
      } catch (problema) {
        setErrore(messaggioErrore(problema));
      }
    }
    carica();
  }, [demo, giorno]);

  if (periodo === null) {
    return <Caricamento errore={errore} />;
  }

  // Gli ultimi giorni della casa, dal più recente, senza andare prima del primo giorno.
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
          demo={demo}
          eventi={eventi}
          inserimenti={delGiornoScelto}
          personalizzazione={personalizzazione}
          giorno={giorno}
          categorie={CORSIE}
          onCancella={cancella}
          eventoScelto={eventoChiesto}
        />
      );
    }
  }

  return (
    <div className="pila-larga entrata">
      <TitoloPagina titolo="History" sotto={giornoLungo(giorno, unita)} />
      <StrisciaGiorni giorni={giorni} giorno={giorno} onScegli={setGiorno} />
      {contenuto}
    </div>
  );
}
