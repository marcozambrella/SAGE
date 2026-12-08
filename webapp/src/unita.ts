// L'unità della casa (Marco, 08/12: un americano non deve configurare in ml): "metrico" o "usa" (fl oz, 12 ore,
// mese/giorno). Le pagine la leggono con useUnita() e la passano alle funzioni di formato.ts.
// - Casa del cliente: la personalizzazione salvata sul server (App la mette nel contesto per tutte le pagine).
// - Procedura guidata e Settings: la bozza, così i campi cambiano unità appena la si sceglie.
// - Casa demo: la personalizzazione è in sola lettura, quindi la scelta resta in questo browser.
import { createContext, useContext } from "react";
import type { Unita } from "./contratti";

export const ContestoUnita = createContext<Unita>("metrico");

export function useUnita(): Unita {
  return useContext(ContestoUnita);
}

// La prima scelta, dalla lingua del browser: "usa" per l'inglese (o lo spagnolo) degli Stati Uniti.
export function unitaDelBrowser(): Unita {
  if (navigator.language.endsWith("-US")) {
    return "usa";
  }
  return "metrico";
}

const CHIAVE_DEMO = "sage.unita.demo";

// La scelta fatta nella casa demo; se non c'è (o lo spazio locale non è disponibile), quella del browser.
export function unitaDemo(): Unita {
  try {
    const salvata = localStorage.getItem(CHIAVE_DEMO);
    if (salvata === "metrico" || salvata === "usa") {
      return salvata;
    }
  } catch {
    // Spazio locale bloccato: si usa la lingua del browser.
  }
  return unitaDelBrowser();
}

export function salvaUnitaDemo(unita: Unita) {
  try {
    localStorage.setItem(CHIAVE_DEMO, unita);
  } catch {
    // Resta solo finché la pagina è aperta.
  }
}
