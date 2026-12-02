// Avvisi della casa demo (D60): si leggono ogni 10 secondi mentre la web app è aperta. Per ogni urgente nuovo
// parte anche una notifica del browser, se la famiglia l'ha permessa (notifiche.ts).
import { useEffect, useState } from "react";
import type { Avviso, TipoAvviso } from "./contratti";
import { leggiAvvisiDemo, leggiPeriodoDemo } from "./api";
import type { NomeIcona } from "./componenti/Icona";
import { notificaUrgentiNuovi, preparaNotifiche } from "./notifiche";

const OGNI_QUANTI_MILLISECONDI = 10000;

// null finché non è arrivata la prima risposta (e sempre, fuori dalla casa demo).
export function useAvvisiDemo(demo: boolean): Avviso[] | null {
  const [avvisi, setAvvisi] = useState<Avviso[] | null>(null);

  useEffect(() => {
    if (!demo) {
      return;
    }
    let fermato = false;
    async function leggi() {
      try {
        // Gli avvisi del giorno che la casa demo mostra in Today (l'ultimo con dati).
        const giorno = (await leggiPeriodoDemo()).al;
        const nuovi = await leggiAvvisiDemo(giorno);
        if (!fermato) {
          setAvvisi(nuovi);
          notificaUrgentiNuovi(nuovi);
        }
      } catch {
        // Niente rete o server che si sta svegliando: si riprova al giro dopo.
      }
    }
    preparaNotifiche();
    leggi();
    const timer = window.setInterval(leggi, OGNI_QUANTI_MILLISECONDI);
    return () => {
      fermato = true;
      window.clearInterval(timer);
    };
  }, [demo]);

  return avvisi;
}

export function urgenti(avvisi: Avviso[] | null): Avviso[] {
  const scelti: Avviso[] = [];
  if (avvisi === null) {
    return scelti;
  }
  for (const avviso of avvisi) {
    if (avviso.urgente) {
      scelti.push(avviso);
    }
  }
  return scelti;
}

export function promemoria(avvisi: Avviso[] | null): Avviso[] {
  const scelti: Avviso[] = [];
  if (avvisi === null) {
    return scelti;
  }
  for (const avviso of avvisi) {
    if (!avviso.urgente) {
      scelti.push(avviso);
    }
  }
  return scelti;
}

export function iconaAvviso(tipo: TipoAvviso): NomeIcona {
  if (tipo === "uscita") {
    return "porta";
  }
  if (tipo === "inattivita") {
    return "clessidra";
  }
  if (tipo === "farmaco_saltato") {
    return "pillola";
  }
  if (tipo === "acqua_poca") {
    return "goccia";
  }
  return "avviso";
}
