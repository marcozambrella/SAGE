// Medications: le dosi del giorno scelto e il piano dei farmaci, più "Log a dose" (Marco, 03/12): la famiglia segna
// una dose presa e la web app la mostra presa, con lo stato calcolato come nel backend (dosi.ts). Le dosi del giorno
// sono le caselle di un portapillole (03/12 sera).
import { useEffect, useState } from "react";
import { Link } from "react-router";
import type { Farmaco, Personalizzazione, ReportPeriodo } from "../contratti";
import { leggiReportSettimanale } from "../api";
import { dosiDelGiornoCasa, dosiDelGiornoDemo } from "../dosi";
import { giornoLungo, oggiNellaCasa, percentuale, spostaGiorno } from "../formato";
import { giorniDellaStriscia, useCasaDemo, useReportDelGiorno } from "../giorni";
import { aggiungiAlPeriodo, useInserimenti } from "../inserimenti";
import Caricamento from "../componenti/Caricamento";
import Icona from "../componenti/Icona";
import InAttesaTelecamere from "../componenti/InAttesaTelecamere";
import Portapillole from "../componenti/Portapillole";
import Scheda from "../componenti/Scheda";
import SegnaDose from "../componenti/SegnaDose";
import StrisciaGiorni from "../componenti/StrisciaGiorni";
import TitoloPagina from "../componenti/TitoloPagina";
import { leggiFoto } from "../salvataggio";

type Proprieta = {
  demo: boolean;
  personalizzazione: Personalizzazione | null;
};

export default function Farmaci({ demo, personalizzazione }: Proprieta) {
  if (demo || personalizzazione === null) {
    return <FarmaciCasaDemo />;
  }
  return <FarmaciCasaUtente personalizzazione={personalizzazione} />;
}

function FarmaciCasaUtente({ personalizzazione }: { personalizzazione: Personalizzazione }) {
  const oggi = oggiNellaCasa(personalizzazione.fuso_orario);
  const [giorno, setGiorno] = useState(oggi);
  const { inserimenti, aggiungi, cancella } = useInserimenti(false);
  const dosi = dosiDelGiornoCasa(personalizzazione.farmaci, inserimenti, giorno);

  return (
    <div className="pila-larga entrata">
      <TitoloPagina titolo="Medications" sotto={giornoLungo(giorno)} />
      <StrisciaGiorni giorni={giorniDellaStriscia(oggi, "")} giorno={giorno} onScegli={setGiorno} />
      <div className="griglia">
        <Scheda titolo="Doses" icona="orologio" classe="area-farmaci scheda-doppia">
          <div className="pila-larga">
            <Portapillole dosi={dosi} giorno={giorno} onAggiungi={aggiungi} onCancella={cancella} />
            <SegnaDose dosi={dosi} giorno={giorno} onAggiungi={aggiungi} testo="Log a dose" />
          </div>
        </Scheda>
        <Scheda titolo="Plan" icona="pillola" classe="area-farmaci">
          <PianoFarmaci farmaci={personalizzazione.farmaci} />
          <div className="riga" style={{ marginTop: 20 }}>
            <Link to="/settings" className="pulsante pulsante-secondario">
              <Icona nome="cursori" /> Edit medications
            </Link>
          </div>
        </Scheda>
      </div>
      <InAttesaTelecamere
        testo="Each dose will be checked here, on time, late or missed, once the cameras are connected."
        paginaDemo="/demo/medications"
        piccola
      />
    </div>
  );
}

function PianoFarmaci({ farmaci }: { farmaci: Farmaco[] }) {
  if (farmaci.length === 0) {
    return <p className="testo-secondario">No medications in the plan.</p>;
  }
  return (
    <ul className="lista-semplice">
      {farmaci.map((farmaco) => (
        <li key={farmaco.id} className="riga-spaziata riga-lista">
          <div>
            <strong>{farmaco.nome}</strong>
            <p className="testo-secondario testo-piccolo">
              {farmaco.dose} · on time within {farmaco.tolleranza_minuti} min
            </p>
          </div>
          <div className="riga" style={{ gap: 6 }}>
            {farmaco.orari.map((orario) => (
              <span key={orario} className="stato stato-neutro">
                <Icona nome="orologio" dimensione={18} /> {orario}
              </span>
            ))}
          </div>
          <MiniatureFoto fotoIds={farmaco.foto_ids} nomeFarmaco={farmaco.nome} />
        </li>
      ))}
    </ul>
  );
}

// Le foto di scatola e blister salvate nel browser (la casa demo non ne ha: lì non si vede niente).
function MiniatureFoto({ fotoIds, nomeFarmaco }: { fotoIds: string[]; nomeFarmaco: string }) {
  const immagini: string[] = [];
  for (const id of fotoIds) {
    const immagine = leggiFoto(id);
    if (immagine !== null) {
      immagini.push(immagine);
    }
  }
  if (immagini.length === 0) {
    return null;
  }
  return (
    <div className="riga miniature" style={{ gap: 8, flexBasis: "100%" }}>
      {immagini.map((immagine, indice) => (
        <img key={indice} src={immagine} alt={nomeFarmaco + ", photo " + (indice + 1)} />
      ))}
    </div>
  );
}

function FarmaciCasaDemo() {
  const { periodo, personalizzazione, giorno, setGiorno, errore } = useCasaDemo();
  const { report, errore: erroreReport } = useReportDelGiorno(giorno);
  const [settimana, setSettimana] = useState<ReportPeriodo | null>(null);
  const { inserimenti, aggiungi, cancella } = useInserimenti(true);
  let ultimo = "";
  if (periodo !== null) {
    ultimo = periodo.al;
  }

  // Gli ultimi 7 giorni con dati, con le dosi segnate a mano.
  useEffect(() => {
    async function carica() {
      if (ultimo === "") {
        return;
      }
      try {
        setSettimana(await leggiReportSettimanale(spostaGiorno(ultimo, -6)));
      } catch {
        // Senza la settimana manca solo la scheda "Last 7 days": le dosi del giorno restano.
        setSettimana(null);
      }
    }
    carica();
  }, [ultimo]);

  if (periodo === null || personalizzazione === null) {
    return <Caricamento errore={errore} />;
  }
  const farmaci = personalizzazione.farmaci;

  let contenuto = <Caricamento errore={erroreReport} />;
  if (report !== null) {
    const dosi = dosiDelGiornoDemo(report.dosi, farmaci, inserimenti, giorno, personalizzazione.fuso_orario);
    contenuto = (
      <div className="griglia">
        <Scheda titolo="Doses" icona="orologio" classe="area-farmaci scheda-doppia">
          <div className="pila-larga">
            <Portapillole dosi={dosi} giorno={giorno} onAggiungi={aggiungi} onCancella={cancella} />
            <SegnaDose dosi={dosi} giorno={giorno} onAggiungi={aggiungi} testo="Log a dose" />
          </div>
        </Scheda>
        {settimana !== null && (
          <Scheda titolo="Last 7 days" icona="andamento" classe="area-farmaci">
            <p>
              <span className="numero-grande">
                {percentuale(aggiungiAlPeriodo(settimana, inserimenti, ultimo, farmaci).aderenza_farmaci_percentuale)}
              </span>
            </p>
            <p className="testo-secondario">of planned doses were taken (on time or late).</p>
          </Scheda>
        )}
        <Scheda titolo="Plan" icona="pillola" classe="area-farmaci">
          <PianoFarmaci farmaci={farmaci} />
        </Scheda>
      </div>
    );
  }

  return (
    <div className="pila-larga entrata">
      <TitoloPagina titolo="Medications" sotto={giornoLungo(giorno)} />
      <StrisciaGiorni giorni={giorniDellaStriscia(periodo.al, periodo.dal)} giorno={giorno} onScegli={setGiorno} />
      {contenuto}
    </div>
  );
}
