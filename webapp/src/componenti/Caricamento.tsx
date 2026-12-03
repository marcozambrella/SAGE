import { useEffect, useState } from "react";

// Dopo quanti millisecondi di attesa si spiega che il server si sta svegliando.
const ATTESA_LUNGA = 4000;

// Mentre arrivano i dati della casa demo, oppure se il backend non risponde.
export default function Caricamento({ errore }: { errore: string }) {
  const [attesaLunga, setAttesaLunga] = useState(false);

  // Il server gratuito di Render si addormenta dopo un po' senza visite: la prima risposta può metterci un minuto.
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setAttesaLunga(true);
    }, ATTESA_LUNGA);
    return () => {
      window.clearTimeout(timer);
    };
  }, []);

  if (errore !== "") {
    return (
      <section className="scheda pila" role="alert">
        <h2>We couldn't open the demo home</h2>
        <p className="testo-secondario">{errore}</p>
        <p className="testo-secondario">Check your connection and reload the page.</p>
      </section>
    );
  }
  return (
    <section className="scheda caricamento" aria-busy="true">
      <span className="caricamento-pallina" aria-hidden="true" />
      <div className="pila" style={{ gap: 4 }}>
        <p className="testo-secondario">Opening the demo home…</p>
        {attesaLunga && (
          <p className="testo-secondario">
            The demo server sleeps when nobody visits. The first visit can take up to a minute while it wakes up.
          </p>
        )}
      </div>
    </section>
  );
}
