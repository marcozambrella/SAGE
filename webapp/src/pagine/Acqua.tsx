// Water (Marco, 03/12: "puoi loggare e vedere"): le bevute del giorno scelto, viste dalle telecamere e segnate a mano,
// con il totale verso l'obiettivo (il bicchiere che si riempie, Marco 03/12 sera) e il pulsante per segnarne una.
import { useEffect, useState } from "react";
import type { Evento, Personalizzazione } from "../contratti";
import { leggiEventi, messaggioErrore } from "../api";
import { descriviEvento } from "../descrizioni";
import { giornoLungo, millilitri, oraDellaCasa } from "../formato";
import { giorniDellaStriscia, useCasa, useReportDelGiorno } from "../giorni";
import { bevuteAMano, sommaMl, testoBicchieri, useInserimenti, type BevutaAMano } from "../inserimenti";
import { useUnita } from "../unita";
import Caricamento from "../componenti/Caricamento";
import InserisciAMano from "../componenti/InserisciAMano";
import RigaSemplice from "../componenti/RigaSemplice";
import Scheda from "../componenti/Scheda";
import StrisciaGiorni from "../componenti/StrisciaGiorni";
import TitoloPagina from "../componenti/TitoloPagina";
import TotaleAcqua from "../componenti/TotaleAcqua";
import BicchiereAcqua from "../componenti/BicchiereAcqua";

type ProprietaLista = {
  eventi: Evento[];
  bevute: BevutaAMano[];
  personalizzazione: Personalizzazione;
  onCancella: (id: string) => void;
};

// Una voce dell'elenco: una bevuta vista dalle telecamere oppure segnata a mano, in ordine di ora.
type Voce = {
  ora: string;
  evento: Evento | null;
  bevuta: BevutaAMano | null;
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

function ListaBevute({ eventi, bevute, personalizzazione, onCancella }: ProprietaLista) {
  const unita = useUnita();
  const voci: Voce[] = [];
  for (const evento of eventi) {
    voci.push({ ora: oraDellaCasa(evento.inizio, personalizzazione.fuso_orario), evento: evento, bevuta: null });
  }
  for (const bevuta of bevute) {
    voci.push({ ora: bevuta.ora, evento: null, bevuta: bevuta });
  }
  voci.sort(confrontaOra);
  if (voci.length === 0) {
    return <p className="testo-secondario">No drinks on this day yet.</p>;
  }
  const righe = [];
  for (const voce of voci) {
    if (voce.evento !== null) {
      const descrizione = descriviEvento(voce.evento, personalizzazione, unita);
      righe.push(
        <RigaSemplice
          key={voce.evento.id}
          ora={voce.ora}
          icona="goccia"
          titolo={descrizione.titolo}
          dettaglio={descrizione.dettaglio}
          aMano={false}
          nomeCosa="drink"
          onCancella={null}
        />,
      );
    }
    if (voce.bevuta !== null) {
      const bevuta = voce.bevuta;
      righe.push(
        <RigaSemplice
          key={bevuta.id}
          ora={voce.ora}
          icona="goccia"
          titolo={"Drank " + millilitri(bevuta.ml, unita)}
          dettaglio={testoBicchieri(bevuta, unita)}
          aMano={true}
          nomeCosa="drink"
          onCancella={() => onCancella(bevuta.id)}
        />,
      );
    }
  }
  return <ul className="lista-semplice">{righe}</ul>;
}

type Proprieta = {
  demo: boolean;
};

export default function Acqua({ demo }: Proprieta) {
  const { periodo, personalizzazione, giorno, setGiorno, errore } = useCasa(demo);
  const { report, errore: erroreReport } = useReportDelGiorno(demo, giorno);
  const [eventi, setEventi] = useState<Evento[] | null>(null);
  const [erroreEventi, setErroreEventi] = useState("");
  const { inserimenti, aggiungi, cancella } = useInserimenti(demo);
  const unita = useUnita();

  useEffect(() => {
    async function carica() {
      if (giorno === "") {
        return;
      }
      setEventi(null);
      setErroreEventi("");
      try {
        setEventi(await leggiEventi(demo, giorno, giorno, "bevuta"));
      } catch (problema) {
        setErroreEventi(messaggioErrore(problema));
      }
    }
    carica();
  }, [demo, giorno]);

  if (periodo === null || personalizzazione === null) {
    return <Caricamento errore={errore} />;
  }
  const fuso = personalizzazione.fuso_orario;
  const bevute = bevuteAMano(inserimenti, giorno);

  let contenuto = <Caricamento errore={erroreReport + erroreEventi} />;
  if (report !== null && eventi !== null) {
    // Le bevute segnate a mano si sommano a quelle viste dalle telecamere (API.md).
    contenuto = (
      <div className="griglia">
        <Scheda titolo="Water" icona="goccia" classe="area-acqua scheda-doppia">
          <div className="pila-larga">
            <div className="acqua-bicchiere">
              <BicchiereAcqua
                key={giorno}
                percentuale={((report.acqua_ml + sommaMl(bevute)) / report.obiettivo_acqua_ml) * 100}
              />
              <TotaleAcqua
                ml={report.acqua_ml + sommaMl(bevute)}
                obiettivoMl={report.obiettivo_acqua_ml}
                bevute={report.bevute + bevute.length}
                conBarra={false}
              />
            </div>
            <InserisciAMano cosa="bevuta" fusoOrario={fuso} giorno={giorno} onAggiungi={aggiungi} />
          </div>
        </Scheda>
        <Scheda titolo="Drinks" icona="bicchiere" classe="area-acqua">
          <ListaBevute eventi={eventi} bevute={bevute} personalizzazione={personalizzazione} onCancella={cancella} />
        </Scheda>
      </div>
    );
  }

  return (
    <div className="pila-larga entrata">
      <TitoloPagina titolo="Water" sotto={giornoLungo(giorno, unita)} />
      <StrisciaGiorni giorni={giorniDellaStriscia(periodo.al, periodo.dal)} giorno={giorno} onScegli={setGiorno} />
      {contenuto}
    </div>
  );
}
