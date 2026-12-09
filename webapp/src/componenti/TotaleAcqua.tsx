// Il totale dell'acqua di un giorno: ml grandi, barra verso l'obiettivo e quante bevute. Nella pagina Water la barra
// non c'è: al suo posto c'è il bicchiere, con questo testo accanto.
import { millilitri, quanti } from "../formato";
import { useUnita } from "../unita";
import Misuratore from "./Misuratore";

type Proprieta = {
  ml: number;
  obiettivoMl: number;
  bevute: number;
  conBarra: boolean;
};

export default function TotaleAcqua({ ml, obiettivoMl, bevute, conBarra }: Proprieta) {
  const unita = useUnita();
  const percentuale = (ml / obiettivoMl) * 100;
  return (
    <div className="pila">
      <p>
        <span className="numero-grande">{millilitri(ml, unita)}</span>
      </p>
      {conBarra && <Misuratore percentuale={percentuale} etichetta="Water goal reached" />}
      <p className="testo-secondario">
        {Math.round(percentuale)}% of the {millilitri(obiettivoMl, unita)} goal · {quanti(bevute, "drink", "drinks")}
      </p>
    </div>
  );
}
