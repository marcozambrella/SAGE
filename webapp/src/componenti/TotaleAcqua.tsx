// Il totale dell'acqua di un giorno: ml grandi, barra verso l'obiettivo e quante bevute.
import { millilitri, quanti } from "../formato";
import Misuratore from "./Misuratore";

type Proprieta = {
  ml: number;
  obiettivoMl: number;
  bevute: number;
};

export default function TotaleAcqua({ ml, obiettivoMl, bevute }: Proprieta) {
  const percentuale = (ml / obiettivoMl) * 100;
  return (
    <div className="pila">
      <p>
        <span className="numero-grande">{millilitri(ml)}</span>
      </p>
      <Misuratore percentuale={percentuale} etichetta="Water goal reached" />
      <p className="testo-secondario">
        {Math.round(percentuale)}% of the {millilitri(obiettivoMl)} goal · {quanti(bevute, "drink", "drinks")}
      </p>
    </div>
  );
}
