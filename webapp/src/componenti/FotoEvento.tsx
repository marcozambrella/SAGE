// La foto di prova di un evento, solo se ha_foto. Nella casa demo ha un indirizzo pubblico; in quella del cliente
// vuole il login (Marco, 06/12), quindi si scarica con il token e si mostra da un indirizzo locale del browser.
// Se poi non arriva, il riquadro sparisce.
import { useEffect, useState } from "react";
import type { Evento } from "../contratti";
import { USA_DATI_SVILUPPO, indirizzoFotoEvento, leggiFotoEvento } from "../api";
import Icona from "./Icona";

type Proprieta = {
  demo: boolean;
  evento: Evento;
  descrizione: string;
};

export default function FotoEvento({ demo, evento, descrizione }: Proprieta) {
  // Casa del cliente: l'indirizzo locale della foto scaricata (null finché non arriva).
  const [scaricata, setScaricata] = useState<string | null>(null);
  const [mancante, setMancante] = useState(false);
  const idEvento = evento.id;
  const haFoto = evento.ha_foto;

  useEffect(() => {
    if (!haFoto || demo) {
      return;
    }
    let fermato = false;
    let locale: string | null = null;
    async function carica() {
      try {
        const immagine = await leggiFotoEvento(idEvento);
        if (fermato) {
          return;
        }
        locale = URL.createObjectURL(immagine);
        setScaricata(locale);
      } catch {
        if (!fermato) {
          setMancante(true);
        }
      }
    }
    carica();
    // Uscendo dalla pagina l'indirizzo locale si libera.
    return () => {
      fermato = true;
      if (locale !== null) {
        URL.revokeObjectURL(locale);
      }
    };
  }, [demo, idEvento, haFoto]);

  if (!haFoto || mancante) {
    return null;
  }
  // Con i dati di sviluppo non ci sono immagini: si mostra solo dove andrà la foto.
  if (demo && USA_DATI_SVILUPPO) {
    return (
      <div className="evento-foto evento-foto-segnaposto">
        <Icona nome="foto" dimensione={28} />
        <span>Evidence photo</span>
      </div>
    );
  }
  let indirizzo = scaricata;
  if (demo) {
    indirizzo = indirizzoFotoEvento(true, evento);
  }
  if (indirizzo === null) {
    return null;
  }
  return (
    <img
      className="evento-foto"
      src={indirizzo}
      alt={"Evidence photo: " + descrizione}
      loading="lazy"
      onError={() => setMancante(true)}
    />
  );
}
