// Avvisi della casa (D60), demo o del cliente: si leggono ogni 10 secondi mentre la web app è aperta. Per ogni
// urgente nuovo parte anche una notifica del browser, se la famiglia l'ha permessa (notifiche.ts).
import { useEffect, useState } from "react";
import type { Avviso, Personalizzazione, TipoAvviso } from "./contratti";
import { leggiAvvisi, leggiPeriodo, leggiPersonalizzazione } from "./api";
import type { NomeIcona } from "./componenti/Icona";
import { giornoDellaCasa, oggiNellaCasa } from "./formato";
import { notificaUrgentiNuovi, preparaNotifiche } from "./notifiche";

const OGNI_QUANTI_MILLISECONDI = 10000;

// ---------- Allarme uscita in pausa o spento ----------
// Pausa e spegnimento si decidono solo nella web app: nella casa del cliente dentro la personalizzazione sul server
// (che li usa anche per non far nascere gli avvisi), nella casa demo nel browser, sotto una chiave sua. Finché l'allarme è in pausa o spento la web app non
// mostra e non notifica gli avvisi "uscita"; l'evento resta comunque in History.
const CHIAVE_USCITA_DEMO = "sage.allarme-uscita.demo";

export type AllarmeUscita = {
  attivo: boolean;
  // Fino a quando è in pausa (ISO con fuso), null se non è in pausa.
  pausa_fino_a: string | null;
};

// True se la pausa non è ancora finita.
export function inPausa(pausaFinoA: string | null): boolean {
  if (pausaFinoA === null) {
    return false;
  }
  return new Date(pausaFinoA).getTime() > Date.now();
}

export function allarmeUscitaMuto(allarme: AllarmeUscita): boolean {
  return !allarme.attivo || inPausa(allarme.pausa_fino_a);
}

// Quello che la famiglia ha deciso nella casa demo; null se non ha mai toccato l'allarme in questo browser.
export function leggiAllarmeUscitaDemo(): AllarmeUscita | null {
  let testo: string | null = null;
  try {
    testo = localStorage.getItem(CHIAVE_USCITA_DEMO);
  } catch {
    return null;
  }
  if (testo === null) {
    return null;
  }
  try {
    return JSON.parse(testo) as AllarmeUscita;
  } catch {
    return null;
  }
}

export function salvaAllarmeUscitaDemo(allarme: AllarmeUscita) {
  try {
    localStorage.setItem(CHIAVE_USCITA_DEMO, JSON.stringify(allarme));
  } catch {
    // Senza spazio locale la scelta vale finché la pagina resta aperta.
  }
}

// L'allarme uscita della casa demo: la scelta fatta nel browser, altrimenti quello della personalizzazione.
export function allarmeUscitaDemo(personalizzazione: Personalizzazione): AllarmeUscita {
  const salvato = leggiAllarmeUscitaDemo();
  if (salvato !== null) {
    return salvato;
  }
  return {
    attivo: personalizzazione.regole.allarme_uscita_attivo,
    pausa_fino_a: personalizzazione.regole.pausa_fino_a,
  };
}

// L'allarme uscita di una casa: nella demo quello scelto nel browser, in quella del cliente quello salvato sul server
// nella personalizzazione (Marco, 06/12).
export function allarmeUscita(demo: boolean, personalizzazione: Personalizzazione): AllarmeUscita {
  if (demo) {
    return allarmeUscitaDemo(personalizzazione);
  }
  return {
    attivo: personalizzazione.regole.allarme_uscita_attivo,
    pausa_fino_a: personalizzazione.regole.pausa_fino_a,
  };
}

export function senzaUsciteMute(avvisi: Avviso[], allarme: AllarmeUscita): Avviso[] {
  if (!allarmeUscitaMuto(allarme)) {
    return avvisi;
  }
  const rimasti: Avviso[] = [];
  for (const avviso of avvisi) {
    if (avviso.tipo !== "uscita") {
      rimasti.push(avviso);
    }
  }
  return rimasti;
}

// Gli avvisi della casa (demo o del cliente) letti ogni 10 secondi; null finché non arriva la prima risposta.
export function useAvvisi(demo: boolean): Avviso[] | null {
  const [avvisi, setAvvisi] = useState<Avviso[] | null>(null);

  useEffect(() => {
    let fermato = false;
    // letta al primo giro: fuso orario e allarme uscita
    let personalizzazione: Personalizzazione | null = null;
    async function leggi() {
      try {
        if (personalizzazione === null) {
          personalizzazione = await leggiPersonalizzazione(demo);
        }
        // Gli avvisi del giorno che mostra Today: nella casa demo l'ultimo con dati, in quella del cliente oggi.
        let giorno = oggiNellaCasa(personalizzazione.fuso_orario);
        if (demo) {
          giorno = (await leggiPeriodo(true)).al;
        }
        const nuovi = await leggiAvvisi(demo, giorno);
        if (!fermato) {
          setAvvisi(nuovi);
          // Con l'allarme uscita in pausa o spento le uscite non si notificano (e non diventano "già viste").
          notificaUrgentiNuovi(senzaUsciteMute(nuovi, allarmeUscita(demo, personalizzazione)));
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

// I promemoria di un tipo solo: in Today la dose saltata va nella sfera Medications, l'acqua poca in quella Water.
export function avvisiDelTipo(avvisi: Avviso[], tipo: TipoAvviso): Avviso[] {
  const scelti: Avviso[] = [];
  for (const avviso of avvisi) {
    if (avviso.tipo === tipo) {
      scelti.push(avviso);
    }
  }
  return scelti;
}

// Dove si apre in History l'evento di un avviso (con la foto di prova), nella casa demo o in quella del cliente.
export function indirizzoInHistory(demo: boolean, avviso: Avviso, fusoOrario: string): string {
  let evento = "";
  if (avviso.evento_id !== null) {
    evento = avviso.evento_id;
  }
  let pagina = "/history";
  if (demo) {
    pagina = "/demo/history";
  }
  return pagina + "?giorno=" + giornoDellaCasa(avviso.ora, fusoOrario) + "&evento=" + encodeURIComponent(evento);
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
