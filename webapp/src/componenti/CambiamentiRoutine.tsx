// "What changed this week": le frasi del backend su cosa è cambiato rispetto alle 4 settimane prima
// (ReportPeriodo.cambiamenti). Stava nei report; ora è l'ultimo riquadro di Trends (Marco, 03/12).
// Le visite al bagno si nascondono se la famiglia le ha spente.
import type { CambiamentoRoutine, ReportPeriodo } from "../contratti";
import { iconaCambiamento } from "../descrizioni";
import Icona from "./Icona";
import Scheda from "./Scheda";

type Proprieta = {
  report: ReportPeriodo;
  bagnoAcceso: boolean;
};

export default function CambiamentiRoutine({ report, bagnoAcceso }: Proprieta) {
  const cambiamenti: CambiamentoRoutine[] = [];
  for (const cambiamento of report.cambiamenti) {
    if (cambiamento.cosa !== "bagno" || bagnoAcceso) {
      cambiamenti.push(cambiamento);
    }
  }
  let titolo = "What changed this week";
  if (report.tipo === "mensile") {
    titolo = "What changed this month";
  }
  return (
    <Scheda titolo={titolo} icona="andamento">
      <div className="pila">
        {cambiamenti.length === 0 && <p className="testo-secondario">No big changes compared with the weeks before.</p>}
        {cambiamenti.length > 0 && (
          <ul className="lista-semplice">
            {cambiamenti.map((cambiamento) => (
              <li key={cambiamento.cosa} className="riga-cambiamento">
                <span className="bolla-icona bolla-piccola" aria-hidden="true">
                  <Icona nome={iconaCambiamento(cambiamento.cosa)} dimensione={18} />
                </span>
                <span>{cambiamento.testo}</span>
              </li>
            ))}
          </ul>
        )}
        <p className="testo-secondario testo-piccolo">Compared with the 4 weeks before.</p>
      </div>
    </Scheda>
  );
}
