// History schematica (Marco, 03/12: "troppo information dump"): giorno per giorno, l'elenco degli eventi e degli
// inserimenti a mano, ciascuno su una riga con ora, etichetta del tipo e cosa è successo; filtri per tipo e gruppi per
// parte del giorno. Foto, confidenza e dettagli si vedono solo aprendo la voce.
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import type { Evento, Personalizzazione } from "../contratti";
import {
  indirizzoFotoEvento,
  leggiEventiDemo,
  leggiPeriodoDemo,
  leggiPersonalizzazioneDemo,
  messaggioErrore,
  type GiorniDemo,
} from "../api";
import {
  CATEGORIE,
  descriviEvento,
  etichettaDelTipo,
  parteDelGiorno,
  testoQuantoMangiato,
  type Categoria,
  type TipoVoce,
} from "../descrizioni";
import { giornoLungo, maiuscola, millilitri, oggiNellaCasa, oraDellaCasa } from "../formato";
import { giorniDellaStriscia } from "../giorni";
import { delGiorno, testoBicchieri, useInserimenti, type InserimentoAMano } from "../inserimenti";
import Caricamento from "../componenti/Caricamento";
import EtichettaPasto from "../componenti/EtichettaPasto";
import EtichettaSimulato from "../componenti/EtichettaSimulato";
import Icona from "../componenti/Icona";
import InAttesaTelecamere from "../componenti/InAttesaTelecamere";
import StrisciaGiorni from "../componenti/StrisciaGiorni";
import TitoloPagina from "../componenti/TitoloPagina";
import VoceStorico from "../componenti/VoceStorico";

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

// Una voce dell'elenco: un evento delle telecamere oppure un inserimento a mano.
type Voce = {
  ora: string;
  evento: Evento | null;
  inserimento: InserimentoAMano | null;
};

function confrontaOra(a: Voce, b: Voce): number {
  if (a.ora < b.ora) {
    return -1;
  }
  if (a.ora > b.ora) {
    return 1;
  }
  return 0;
}

function tipoDellaVoce(voce: Voce): TipoVoce {
  if (voce.evento !== null) {
    return voce.evento.tipo;
  }
  if (voce.inserimento !== null) {
    return voce.inserimento.tipo;
  }
  return "bevuta";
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

type ProprietaElenco = {
  eventi: Evento[];
  inserimenti: InserimentoAMano[];
  personalizzazione: Personalizzazione;
  onCancella: (id: string) => void;
  // L'evento aperto da un avviso ("See it in History"): già aperto e portato in vista. "" se nessuno.
  eventoScelto: string;
};

// L'elenco del giorno: i filtri per tipo in alto, poi le voci divise per parte del giorno (Marco, 03/12: meno
// "information dump").
function ElencoDelGiorno({ eventi, inserimenti, personalizzazione, onCancella, eventoScelto }: ProprietaElenco) {
  const [filtro, setFiltro] = useState<Categoria | "">("");
  const tutte: Voce[] = [];
  for (const evento of eventi) {
    // Le visite al bagno si vedono solo se la famiglia le ha accese.
    if (evento.tipo === "visita_bagno" && !personalizzazione.regole.visite_bagno_attive) {
      continue;
    }
    tutte.push({ ora: oraDellaCasa(evento.inizio, personalizzazione.fuso_orario), evento: evento, inserimento: null });
  }
  for (const inserimento of inserimenti) {
    tutte.push({ ora: inserimento.ora, evento: null, inserimento: inserimento });
  }
  tutte.sort(confrontaOra);

  // Quante voci per categoria: i filtri senza voci non si mostrano.
  const conteggi: Record<Categoria, number> = { allarmi: 0, acqua: 0, cibo: 0, farmaci: 0, notte: 0, attivita: 0 };
  for (const voce of tutte) {
    const categoria = etichettaDelTipo(tipoDellaVoce(voce)).categoria;
    conteggi[categoria] = conteggi[categoria] + 1;
  }
  const filtri = [];
  for (const voce of CATEGORIE) {
    if (conteggi[voce.categoria] === 0) {
      continue;
    }
    filtri.push(
      <button
        key={voce.categoria}
        type="button"
        className={"filtro tipo-" + voce.categoria}
        aria-pressed={filtro === voce.categoria}
        onClick={() => setFiltro(voce.categoria)}
      >
        {voce.nome} <span className="filtro-numero">{conteggi[voce.categoria]}</span>
      </button>,
    );
  }
  const voci: Voce[] = [];
  for (const voce of tutte) {
    if (filtro === "" || etichettaDelTipo(tipoDellaVoce(voce)).categoria === filtro) {
      voci.push(voce);
    }
  }

  // Le parti del giorno, nell'ordine in cui arrivano le voci (già in ordine di ora).
  const parti: { nome: string; voci: Voce[] }[] = [];
  for (const voce of voci) {
    const nome = parteDelGiorno(voce.ora);
    if (parti.length === 0 || parti[parti.length - 1].nome !== nome) {
      parti.push({ nome: nome, voci: [] });
    }
    parti[parti.length - 1].voci.push(voce);
  }

  function disegna(voce: Voce) {
    if (voce.evento !== null) {
      const evento = voce.evento;
      const descrizione = descriviEvento(evento, personalizzazione);
      return (
        <VoceStorico
          key={evento.id}
          ora={voce.ora}
          tipo={evento.tipo}
          titolo={descrizione.titolo}
          critica={descrizione.gravita === "critico"}
          aMano={false}
          evidenziata={evento.id === eventoScelto}
        >
          <DettagliEvento evento={evento} personalizzazione={personalizzazione} />
        </VoceStorico>
      );
    }
    if (voce.inserimento === null) {
      return null;
    }
    const inserimento = voce.inserimento;
    const testi = testiInserimento(inserimento);
    const saltato = inserimento.tipo === "pasto" && inserimento.quanto === "niente";
    return (
      <VoceStorico
        key={inserimento.id}
        ora={voce.ora}
        tipo={inserimento.tipo}
        titolo={testi.titolo}
        critica={saltato}
        aMano={true}
        evidenziata={false}
      >
        {testi.dettaglio !== "" && <p className="testo-secondario">{testi.dettaglio}</p>}
        <div>
          <button
            type="button"
            className="pulsante pulsante-pericolo"
            aria-label={"Delete " + testi.titolo + " logged at " + voce.ora}
            onClick={() => onCancella(inserimento.id)}
          >
            <Icona nome="cestino" /> Delete
          </button>
        </div>
      </VoceStorico>
    );
  }

  return (
    <div className="pila-larga">
      <div className="filtri" role="group" aria-label="Show only">
        <button type="button" className="filtro" aria-pressed={filtro === ""} onClick={() => setFiltro("")}>
          All <span className="filtro-numero">{tutte.length}</span>
        </button>
        {filtri}
      </div>
      {parti.map((parte) => (
        <section key={parte.nome} className="scheda parte-del-giorno" aria-label={parte.nome}>
          <h2 className="parte-titolo">
            {parte.nome} <span className="testo-secondario testo-piccolo">{parte.voci.length}</span>
          </h2>
          <ol className="lista-storico">{parte.voci.map(disegna)}</ol>
        </section>
      ))}
    </div>
  );
}

// Casa dell'utente: senza telecamere l'elenco ha solo quello che ha segnato la famiglia.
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
        <ElencoDelGiorno
          eventi={[]}
          inserimenti={delGiornoScelto}
          personalizzazione={personalizzazione}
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
        <ElencoDelGiorno
          eventi={eventi}
          inserimenti={delGiornoScelto}
          personalizzazione={personalizzazione}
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
