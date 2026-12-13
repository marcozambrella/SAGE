// Il portapillole di Medications (Marco, 03/12 sera): una casella per ogni dose prevista nel giorno, in ordine di
// orario, con sopra l'orario e il nome del farmaco. La casella è piena, con la pillola dentro, finché la dose non è
// presa; quando risulta presa (dalle telecamere o con "Log a dose") il coperchio si alza e la pillola sparisce.
// Il colore del coperchio dice lo stato (verde in orario, giallo in ritardo, rosso saltata con la pillola ancora
// dentro, neutro in attesa), sempre insieme all'icona e alla parola. Toccata, una casella apre il dettaglio della
// dose, da cui si può anche segnarla. L'animazione è una transizione CSS: con "riduci movimento" non c'è.
import { useId, useState } from "react";
import type { Unita } from "../contratti";
import { MINUTI_DOPO, MINUTI_PRIMA, oraSpostata, testoOrariDose, type DoseDelGiorno } from "../dosi";
import { orario } from "../formato";
import type { DoseAMano } from "../inserimenti";
import { useUnita } from "../unita";
import EtichettaAMano from "./EtichettaAMano";
import EtichettaDose from "./EtichettaDose";
import Icona from "./Icona";
import ConfermaPillola from "./ConfermaPillola";
import SegnaDose from "./SegnaDose";

// Il colore del coperchio per ogni stato (traslucido: la pillola si vede attraverso).
const COPERCHI: Record<string, string> = {
  in_orario: "#3f9a5a",
  in_ritardo: "#e0a419",
  saltata: "#c4252d",
  // Marco, 13/12: la pillola possibile senza risposta, un colore tutto suo
  forse: "#6a5acd",
  in_attesa: "#93a0ad",
  non_segnata: "#93a0ad",
};

// I colori delle pillole, uno per farmaco nell'ordine in cui compaiono.
const PILLOLE = ["#8e6cc6", "#e07a5f", "#3aa6a0", "#e3b23c", "#5b8fd6"];

function chiaveDose(dose: DoseDelGiorno): string {
  return dose.farmaco_id + "|" + dose.orario_previsto;
}

function presa(dose: DoseDelGiorno): boolean {
  return dose.stato === "in_orario" || dose.stato === "in_ritardo";
}

// Quello che legge un lettore di schermo sulla casella: "08:00, Donepezil: on time, taken at 08:30".
function etichettaCasella(dose: DoseDelGiorno, unita: Unita): string {
  let stato = "not yet";
  if (dose.stato === "in_orario") {
    stato = "on time";
  }
  if (dose.stato === "in_ritardo") {
    stato = dose.minuti_ritardo + " min late";
  }
  if (dose.stato === "saltata") {
    stato = "missed";
  }
  if (dose.stato === "non_segnata") {
    stato = "not logged";
  }
  if (dose.stato === "forse") {
    stato = "maybe taken, check the clip";
  }
  let testo = orario(dose.orario_previsto, unita) + ", " + dose.nome + ": " + stato;
  if (dose.ora_presa !== null) {
    testo = testo + ", taken at " + orario(dose.ora_presa, unita);
  }
  if (dose.id_a_mano !== "") {
    testo = testo + ", logged by family";
  }
  return testo;
}

type ProprietaCasella = {
  dose: DoseDelGiorno;
  colorePillola: string;
  aperta: boolean;
  idDettaglio: string;
  onTocca: () => void;
};

// Una casella: la scatoletta d'argilla con il pozzetto, la pillola e il coperchio traslucido.
function Casella({ dose, colorePillola, aperta, idDettaglio, onTocca }: ProprietaCasella) {
  const unita = useUnita();
  let classe = "casella";
  if (presa(dose)) {
    classe = classe + " vuota";
  }
  const coperchio = COPERCHI[dose.stato];
  return (
    <button
      type="button"
      className={classe}
      aria-label={etichettaCasella(dose, unita)}
      aria-expanded={aperta}
      aria-controls={idDettaglio}
      onClick={onTocca}
    >
      <svg className="casella-disegno" viewBox="0 0 100 100" aria-hidden="true">
        <rect x="6" y="40" width="88" height="56" rx="16" fill="url(#portapillole-scatola)" />
        <rect x="14" y="47" width="72" height="40" rx="11" fill="url(#portapillole-pozzetto)" />
        <g className="casella-pillola">
          <g transform="rotate(-14 50 67)">
            <rect x="28" y="58" width="44" height="18" rx="9" fill="#fbfaf8" />
            <path d="M 37 58 H 50 V 76 H 37 A 9 9 0 0 1 37 58 Z" fill={colorePillola} />
            <rect x="32" y="61" width="30" height="4" rx="2" fill="#ffffff" opacity="0.7" />
          </g>
        </g>
        <g className="casella-coperchio">
          <rect x="40" y="37" width="20" height="9" rx="4.5" fill={coperchio} />
          <rect
            x="10"
            y="43"
            width="80"
            height="48"
            rx="13"
            fill={coperchio}
            fillOpacity="0.38"
            stroke={coperchio}
            strokeOpacity="0.75"
            strokeWidth="2"
          />
          <rect x="18" y="48" width="38" height="6" rx="3" fill="#ffffff" opacity="0.65" />
        </g>
      </svg>
      {/* Sotto il disegno: il coperchio alzato non copre le scritte */}
      <span className="casella-ora">{orario(dose.orario_previsto, unita)}</span>
      <span className="casella-nome">{dose.nome}</span>
      <EtichettaDose dose={dose} />
    </button>
  );
}

type Proprieta = {
  dosi: DoseDelGiorno[];
  giorno: string;
  onAggiungi: (dose: DoseAMano) => void;
  onCancella: (id: string) => void;
  onRisposta: () => void;
};

export default function Portapillole({ dosi, giorno, onAggiungi, onCancella, onRisposta }: Proprieta) {
  const idDettaglio = useId();
  const [scelta, setScelta] = useState("");
  if (dosi.length === 0) {
    return <p className="testo-secondario">No doses planned on this day.</p>;
  }

  // In ordine di orario; a parità di orario resta l'ordine del piano.
  const ordinate: DoseDelGiorno[] = [];
  for (const dose of dosi) {
    ordinate.push(dose);
  }
  ordinate.sort(confrontaOrario);

  // Un colore di pillola per farmaco.
  const farmaci: string[] = [];
  for (const dose of ordinate) {
    if (!farmaci.includes(dose.farmaco_id)) {
      farmaci.push(dose.farmaco_id);
    }
  }

  let aperta: DoseDelGiorno | null = null;
  const caselle = [];
  for (const dose of ordinate) {
    const chiave = chiaveDose(dose);
    if (chiave === scelta) {
      aperta = dose;
    }
    const colore = PILLOLE[farmaci.indexOf(dose.farmaco_id) % PILLOLE.length];
    caselle.push(
      <Casella
        key={chiave}
        dose={dose}
        colorePillola={colore}
        aperta={chiave === scelta}
        idDettaglio={idDettaglio}
        onTocca={() => {
          if (chiave === scelta) {
            setScelta("");
          } else {
            setScelta(chiave);
          }
        }}
      />,
    );
  }

  return (
    <div className="pila-larga">
      {/* I gradienti delle caselle (vinile bianco, pozzetto freddo), una volta sola per tutte */}
      <svg width="0" height="0" className="portapillole-definizioni" aria-hidden="true">
        <defs>
          <linearGradient id="portapillole-scatola" x1="0" y1="0" x2="0.4" y2="1">
            <stop offset="0%" stopColor="#ffffff" />
            <stop offset="55%" stopColor="#f2f5f8" />
            <stop offset="100%" stopColor="#d5dde5" />
          </linearGradient>
          <linearGradient id="portapillole-pozzetto" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#cfd8e1" />
            <stop offset="100%" stopColor="#f1f5f8" />
          </linearGradient>
        </defs>
      </svg>
      <div className="portapillole" role="group" aria-label="Pill box, one box for each dose of the day">
        {caselle}
      </div>
      {aperta !== null && (
        <DettaglioDose
          key={chiaveDose(aperta)}
          id={idDettaglio}
          dose={aperta}
          giorno={giorno}
          onAggiungi={onAggiungi}
          onCancella={onCancella}
          onRisposta={onRisposta}
          onChiudi={() => setScelta("")}
        />
      )}
    </div>
  );
}

function confrontaOrario(a: DoseDelGiorno, b: DoseDelGiorno): number {
  if (a.orario_previsto < b.orario_previsto) {
    return -1;
  }
  if (a.orario_previsto > b.orario_previsto) {
    return 1;
  }
  return 0;
}

type ProprietaDettaglio = {
  id: string;
  dose: DoseDelGiorno;
  giorno: string;
  onAggiungi: (dose: DoseAMano) => void;
  onCancella: (id: string) => void;
  onRisposta: () => void;
  onChiudi: () => void;
};

// Il dettaglio di una dose: stato, orari, la finestra in cui conta e, se non è ancora presa, "Log this dose".
function DettaglioDose({ id, dose, giorno, onAggiungi, onCancella, onRisposta, onChiudi }: ProprietaDettaglio) {
  const unita = useUnita();
  const dalle = orario(oraSpostata(dose.orario_previsto, -MINUTI_PRIMA), unita);
  const alle = orario(oraSpostata(dose.orario_previsto, MINUTI_DOPO), unita);
  const previsto = orario(dose.orario_previsto, unita);
  return (
    <section id={id} className="riquadro pila entrata-singola" aria-label={dose.nome + " at " + previsto}>
      <div className="riga-spaziata">
        <h3>
          {dose.nome} · {previsto}
        </h3>
        <button type="button" className="pulsante pulsante-secondario" onClick={onChiudi}>
          <Icona nome="chiudi" /> Close
        </button>
      </div>
      <div>
        <EtichettaDose dose={dose} />
      </div>
      <p className="testo-secondario">{testoOrariDose(dose, unita)}</p>
      <p className="testo-secondario testo-piccolo">
        It counts for this dose if taken between {dalle} and {alle}.
      </p>
      {dose.id_a_mano !== "" && (
        <div className="riga">
          <EtichettaAMano />
          <button
            type="button"
            className="pulsante pulsante-pericolo"
            aria-label={"Delete the dose of " + dose.nome + " logged at " + dose.ora_presa}
            onClick={() => onCancella(dose.id_a_mano)}
          >
            <Icona nome="cestino" /> Delete
          </button>
        </div>
      )}
      {dose.stato === "forse" && dose.id_evento !== "" && (
        <ConfermaPillola idEvento={dose.id_evento} onRisposta={onRisposta} />
      )}
      {!presa(dose) && <SegnaDose dosi={[dose]} giorno={giorno} onAggiungi={onAggiungi} testo="Log this dose" />}
    </section>
  );
}
