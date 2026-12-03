// Food (Marco, 03/12): i pasti del giorno scelto, visti dalle telecamere e segnati a mano, con il pulsante per
// segnarne uno.
import { useState } from "react";
import type { Personalizzazione, PastoDelGiorno } from "../contratti";
import { giornoLungo, oggiNellaCasa } from "../formato";
import { giorniDellaStriscia, useCasaDemo, useReportDelGiorno } from "../giorni";
import { pastiAMano, useInserimenti, type InserimentoAMano, type PastoAMano } from "../inserimenti";
import Caricamento from "../componenti/Caricamento";
import InAttesaTelecamere from "../componenti/InAttesaTelecamere";
import InserisciAMano from "../componenti/InserisciAMano";
import ListaPasti from "../componenti/ListaPasti";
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

// La scheda dei pasti: quanti, il pulsante per segnarne uno e l'elenco.
function SchedaPasti({ pasti, aMano, fusoOrario, giorno, onAggiungi, onCancella }: ProprietaPasti) {
  const tutti = pasti.length + aMano.length;
  return (
    <Scheda titolo="Meals" icona="pasto" classe="area-cibo">
      <div className="pila-larga">
        <p>
          <span className="numero-grande">{tutti}</span>{" "}
          <span className="testo-secondario">{tutti === 1 ? "meal" : "meals"} on this day</span>
        </p>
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
