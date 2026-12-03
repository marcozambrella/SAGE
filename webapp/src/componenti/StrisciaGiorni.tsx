// La striscia dei giorni in alto (History, Water, Food, Medications), dal più recente.
import { giornoSettimana } from "../formato";

type Proprieta = {
  giorni: string[];
  giorno: string;
  onScegli: (giorno: string) => void;
};

export default function StrisciaGiorni({ giorni, giorno, onScegli }: Proprieta) {
  return (
    <div className="striscia-giorni" role="group" aria-label="Choose a day">
      {giorni.map((voce) => (
        <button
          key={voce}
          type="button"
          className="giorno-pallina"
          aria-pressed={voce === giorno}
          onClick={() => onScegli(voce)}
        >
          <span className="testo-piccolo">{giornoSettimana(voce)}</span>
          <strong>{Number(voce.slice(8, 10))}</strong>
        </button>
      ))}
    </div>
  );
}
