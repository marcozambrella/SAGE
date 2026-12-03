// Food (Marco, 03/12): i pasti del giorno scelto, visti dalle telecamere e segnati a mano, con il pulsante per
// segnarne uno. In alto la pizza che finisce man mano che si mangia, con accanto quanto ha mangiato (03/12 sera).
import { useState } from "react";
import type { Personalizzazione, PastoDelGiorno } from "../contratti";
import { testoQuantoMangiato } from "../descrizioni";
import { giornoLungo, oggiNellaCasa, quanti } from "../formato";
import { giorniDellaStriscia, useCasaDemo, useReportDelGiorno } from "../giorni";
import {
  pastiAMano,
  useInserimenti,
  type InserimentoAMano,
  type PastoAMano,
  type QuantoMangiatoAMano,
} from "../inserimenti";
import Caricamento from "../componenti/Caricamento";
import InAttesaTelecamere from "../componenti/InAttesaTelecamere";
import InserisciAMano from "../componenti/InserisciAMano";
import ListaPasti from "../componenti/ListaPasti";
import Pizza from "../componenti/Pizza";
import Scheda from "../componenti/Scheda";
import StrisciaGiorni from "../componenti/StrisciaGiorni";
import TitoloPagina from "../componenti/TitoloPagina";

type Proprieta = {
  demo: boolean;
  personalizzazione: Personalizzazione | null;
};

export default function Cibo({ demo, personalizzazione }: Proprieta) {
  if (demo || personalizzazione === null) {
    return <CiboCasaDemo />;
  }
  return <CiboCasaUtente personalizzazione={personalizzazione} />;
}

type ProprietaPasti = {
  pasti: PastoDelGiorno[];
  aMano: PastoAMano[];
  fusoOrario: string;
  giorno: string;
  onAggiungi: (nuovo: InserimentoAMano) => void;
  onCancella: (id: string) => void;
};

// Le quantità nell'ordine in cui si dicono: da "tutto" a "non misurato".
const ORDINE_QUANTITA: (QuantoMangiatoAMano | null)[] = ["tutto", "meta", "meno_di_meta", "niente", null];

// Accanto alla pizza: quanti pasti per ogni quantità, solo quelle che ci sono ("Ate everything: 2 meals").
function QuantoHaMangiato({ quantiPasti }: { quantiPasti: (QuantoMangiatoAMano | null)[] }) {
  const righe = [];
  for (const quanto of ORDINE_QUANTITA) {
    let numero = 0;
    for (const pasto of quantiPasti) {
      if (pasto === quanto) {
        numero = numero + 1;
      }
    }
    if (numero > 0) {
      righe.push(
        <li key={String(quanto)}>
          {testoQuantoMangiato(quanto)}: <strong>{quanti(numero, "meal", "meals")}</strong>
        </li>,
      );
    }
  }
  return <ul className="pizza-quantita">{righe}</ul>;
}

// La scheda dei pasti: la pizza con quanto ha mangiato, il pulsante per segnarne uno e l'elenco.
function SchedaPasti({ pasti, aMano, fusoOrario, giorno, onAggiungi, onCancella }: ProprietaPasti) {
  const tutti = pasti.length + aMano.length;
  const quantiPasti: (QuantoMangiatoAMano | null)[] = [];
  for (const pasto of pasti) {
    quantiPasti.push(pasto.quanto_mangiato);
  }
  for (const pasto of aMano) {
    quantiPasti.push(pasto.quanto);
  }
  return (
    <Scheda titolo="Meals" icona="pasto" classe="area-cibo">
      <div className="pila-larga">
        <div className="cibo-pizza">
          {/* key: cambiando giorno la pizza si ridisegna senza animazione */}
          <Pizza key={giorno} quanti={quantiPasti} />
          <div className="pila">
            <p>
              <span className="numero-grande">{tutti}</span>{" "}
              <span className="testo-secondario">{tutti === 1 ? "meal" : "meals"} on this day</span>
            </p>
            <QuantoHaMangiato quantiPasti={quantiPasti} />
            <p className="testo-secondario testo-piccolo">Each meal is 2 of the 6 slices.</p>
          </div>
        </div>
        <InserisciAMano cosa="pasto" fusoOrario={fusoOrario} giorno={giorno} onAggiungi={onAggiungi} />
        {tutti === 0 && <p className="testo-secondario">No meals on this day yet.</p>}
        <ListaPasti pasti={pasti} pastiAMano={aMano} fusoOrario={fusoOrario} onCancella={onCancella} />
      </div>
    </Scheda>
  );
}

function CiboCasaUtente({ personalizzazione }: { personalizzazione: Personalizzazione }) {
  const fuso = personalizzazione.fuso_orario;
  const oggi = oggiNellaCasa(fuso);
  const [giorno, setGiorno] = useState(oggi);
  const { inserimenti, aggiungi, cancella } = useInserimenti(false);

  return (
    <div className="pila-larga entrata">
      <TitoloPagina titolo="Food" sotto={giornoLungo(giorno)} />
      <StrisciaGiorni giorni={giorniDellaStriscia(oggi, "")} giorno={giorno} onScegli={setGiorno} />
      <SchedaPasti
        pasti={[]}
        aMano={pastiAMano(inserimenti, giorno)}
        fusoOrario={fuso}
        giorno={giorno}
        onAggiungi={aggiungi}
        onCancella={cancella}
      />
      <InAttesaTelecamere
        testo="Meals seen by the cameras, with how much was eaten, will appear here too once the cameras are connected."
        paginaDemo="/demo/food"
        piccola
      />
    </div>
  );
}

function CiboCasaDemo() {
  const { periodo, personalizzazione, giorno, setGiorno, errore } = useCasaDemo();
  const { report, errore: erroreReport } = useReportDelGiorno(giorno);
  const { inserimenti, aggiungi, cancella } = useInserimenti(true);

  if (periodo === null || personalizzazione === null) {
    return <Caricamento errore={errore} />;
  }
  let contenuto = <Caricamento errore={erroreReport} />;
  if (report !== null) {
    contenuto = (
      <SchedaPasti
        pasti={report.pasti}
        aMano={pastiAMano(inserimenti, giorno)}
        fusoOrario={personalizzazione.fuso_orario}
        giorno={giorno}
        onAggiungi={aggiungi}
        onCancella={cancella}
      />
    );
  }

  return (
    <div className="pila-larga entrata">
      <TitoloPagina titolo="Food" sotto={giornoLungo(giorno)} />
      <StrisciaGiorni giorni={giorniDellaStriscia(periodo.al, periodo.dal)} giorno={giorno} onScegli={setGiorno} />
      {contenuto}
    </div>
  );
}
