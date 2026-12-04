// Una bolla gonfia di Today (Marco, 03/12): mostra solo il numero chiave; toccata si apre e sotto compaiono i
// dettagli. Una sola bolla aperta alla volta: lo decide la pagina (aperta / onTocca).
import { useEffect, useId, useRef, type CSSProperties, type ReactNode } from "react";
import Icona, { type NomeIcona } from "./Icona";

type Proprieta = {
  // Il posto sull'anello del desktop (--angolo), vedi Oggi.tsx.
  posto: CSSProperties;
  // Il pastello della bolla e dei suoi dettagli (gonfiabile.css), es. "area-acqua".
  area: string;
  nome: string;
  icona: NomeIcona;
  numero: string;
  sotto: string;
  // Senza dati (Marco, 04/12: le sfere ci sono sempre): al posto del numero una parola neutra, "No data yet" o
  // "Off", scritta più piccola.
  vuota: boolean;
  // "critico" colora la bolla di rosso tenue: c'è qualcosa da guardare (una caduta, una dose saltata...).
  attenzione: boolean;
  // Quanti promemoria ha l'area: un campanello sulla sfera, e la frase nei dettagli (Marco, 04/12).
  richiami: number;
  aperta: boolean;
  onTocca: () => void;
  children: ReactNode;
};

function testoRichiami(quanti: number): string {
  if (quanti === 1) {
    return "1 reminder";
  }
  return quanti + " reminders";
}

export default function BollaGiorno(proprieta: Proprieta) {
  const { posto, area, nome, icona, numero, sotto, vuota, attenzione, richiami, aperta, onTocca, children } = proprieta;
  const id = useId();
  const dettagli = useRef<HTMLElement>(null);

  // Aperta, i dettagli possono finire sotto il bordo dello schermo (sul telefono, o sotto l'anello): la pagina scorre
  // quel tanto che basta per vederli.
  useEffect(() => {
    if (aperta && dettagli.current !== null) {
      dettagli.current.scrollIntoView({ block: "nearest" });
    }
  }, [aperta]);

  let classeBlocco = "bolla-giorno-blocco " + area;
  if (aperta) {
    classeBlocco = classeBlocco + " aperta";
  }
  let classeNumero = "bolla-giorno-numero";
  if (vuota) {
    classeNumero = classeNumero + " bolla-giorno-vuota";
  }
  let classeBolla = "bolla-giorno";
  if (attenzione) {
    classeBolla = classeBolla + " bolla-giorno-attenzione";
  }
  return (
    <div className={classeBlocco} style={posto}>
      <button type="button" className={classeBolla} aria-expanded={aperta} aria-controls={id} onClick={onTocca}>
        <span className="bolla-icona bolla-piccola" aria-hidden="true">
          <Icona nome={icona} dimensione={18} />
        </span>
        <span className="bolla-giorno-nome">{nome}</span>
        <strong className={classeNumero}>{numero}</strong>
        <span className="bolla-giorno-sotto">{sotto}</span>
        {richiami > 0 && (
          <>
            <span className="bolla-giorno-richiamo" aria-hidden="true">
              <Icona nome="campanella" dimensione={16} />
            </span>
            <span className="solo-lettore-schermo">, {testoRichiami(richiami)}</span>
          </>
        )}
      </button>
      {aperta && (
        <section
          ref={dettagli}
          id={id}
          className="scheda bolla-giorno-dettagli entrata-singola"
          aria-label={nome + ", details"}
        >
          {children}
        </section>
      )}
    </div>
  );
}
