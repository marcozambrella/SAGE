// La notte passata (Today e report del giorno): ore a letto (non "di sonno": non si può sapere se dorme, Marco
// 02/12), a che ora è andato a letto e si è alzato, e le
// interruzioni, cioè le alzate notturne (API.md: sono i buchi tra un pezzo di sonno e l'altro).
import type { ReportGiornaliero } from "../contratti";
import { durata, oraDaMostrare } from "../formato";
import { useUnita } from "../unita";

type Proprieta = {
  report: ReportGiornaliero;
  fusoOrario: string;
};

export default function SonnoDellaNotte({ report, fusoOrario }: Proprieta) {
  const unita = useUnita();
  let orari = "";
  if (report.addormentato_alle !== null && report.sveglio_alle !== null) {
    const addormentato = oraDaMostrare(report.addormentato_alle, fusoOrario, unita);
    const sveglio = oraDaMostrare(report.sveglio_alle, fusoOrario, unita);
    orari = "In bed at " + addormentato + " · got up at " + sveglio;
  }
  return (
    <div className="pila">
      {report.sonno_minuti === null && <p className="testo-secondario">Time in bed wasn't seen last night.</p>}
      {report.sonno_minuti !== null && (
        <div>
          <p>
            <span className="numero-medio">{durata(report.sonno_minuti)}</span>{" "}
            <span className="testo-secondario">in bed</span>
          </p>
          {orari !== "" && <p className="testo-secondario">{orari}</p>}
        </div>
      )}
      <div className="tessere">
        <div className="tessera">
          <span className="numero-medio">{report.alzate_notturne}</span>
          <span className="testo-secondario">times up at night</span>
        </div>
        <div className="tessera">
          <span className="numero-medio">{durata(report.minuti_fuori_letto_notte)}</span>
          <span className="testo-secondario">out of bed at night</span>
        </div>
      </div>
    </div>
  );
}
