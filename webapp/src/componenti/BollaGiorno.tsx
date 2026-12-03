// Una bolla gonfia di Today (Marco, 03/12): mostra solo il numero chiave; toccata si apre e sotto compaiono i
// dettagli. Una sola bolla aperta alla volta: lo decide la pagina (aperta / onTocca).
import { useId, type ReactNode } from "react";
import Icona, { type NomeIcona } from "./Icona";

type Proprieta = {
  nome: string;
  icona: NomeIcona;
  numero: string;
  sotto: string;
  // "critico" colora la bolla di rosso tenue: c'è qualcosa da guardare (una caduta, una dose saltata...).
  attenzione: boolean;
  aperta: boolean;
  onTocca: () => void;
  children: ReactNode;
};

export default function BollaGiorno({ nome, icona, numero, sotto, attenzione, aperta, onTocca, children }: Proprieta) {
  const id = useId();
  let classeBlocco = "bolla-giorno-blocco";
  if (aperta) {
    classeBlocco = classeBlocco + " aperta";
  }
  let classeBolla = "bolla-giorno";
  if (attenzione) {
    classeBolla = classeBolla + " bolla-giorno-attenzione";
  }
  return (
    <div className={classeBlocco}>
      <button type="button" className={classeBolla} aria-expanded={aperta} aria-controls={id} onClick={onTocca}>
        <span className="bolla-icona bolla-piccola" aria-hidden="true">
          <Icona nome={icona} dimensione={18} />
        </span>
        <span className="bolla-giorno-nome">{nome}</span>
        <strong className="bolla-giorno-numero">{numero}</strong>
        <span className="bolla-giorno-sotto">{sotto}</span>
      </button>
      {aperta && (
        <section id={id} className="scheda bolla-giorno-dettagli entrata-singola" aria-label={nome + ", details"}>
          {children}
        </section>
      )}
    </div>
  );
}
