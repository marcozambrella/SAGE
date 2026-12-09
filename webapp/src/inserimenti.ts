// Inserimenti a mano dei familiari (API.md, Marco 25/11): se e quanto ha mangiato e bevuto, segnati da un parente.
// Nella casa del cliente si salvano sul server e li vedono tutti i familiari (Marco, 06/12); nella casa demo restano
// nel browser, dove si sommano agli eventi delle telecamere senza toccare il backend.
import { useEffect, useState } from "react";
import {
  cancellaInserimentoSulServer,
  leggiInserimentiDelServer,
  messaggioErrore,
  salvaInserimentoSulServer,
} from "./api";
import type { Farmaco, QuantoMangiato, ReportPeriodo, RiassuntoGiorno, Unita } from "./contratti";
import { millilitri, minutiDallOrario, ML_PER_ONCIA, quanti } from "./formato";

// "niente" vuol dire che il pasto è stato saltato.
export type QuantoMangiatoAMano = "niente" | QuantoMangiato;

export interface BevutaAMano {
  id: string;
  tipo: "bevuta";
  // Giorno "AAAA-MM-GG" e ora "HH:MM" nel fuso della casa.
  giorno: string;
  ora: string;
  ml: number;
  // Se è stata segnata a bicchieri: quanti (da ML_BICCHIERE_NORMALE l'uno).
  bicchieri: number | null;
}

export interface PastoAMano {
  id: string;
  tipo: "pasto";
  giorno: string;
  ora: string;
  // Testo libero, può restare vuoto.
  cibi: string;
  quanto: QuantoMangiatoAMano;
}

// Una dose presa, segnata dalla famiglia (Marco, 03/12): conta per la dose prevista scelta (farmaco e orario).
export interface DoseAMano {
  id: string;
  tipo: "dose";
  giorno: string;
  // Ora in cui l'ha presa, "HH:MM".
  ora: string;
  farmaco_id: string;
  // Il nome del farmaco quel giorno: la dose resta leggibile anche se poi il farmaco cambia nome.
  nome: string;
  orario_previsto: string;
}

export type InserimentoAMano = BevutaAMano | PastoAMano | DoseAMano;

// Un bicchiere segnato a mano (API.md): i contenitori non si personalizzano più (Marco, 03/12).
export const ML_BICCHIERE_NORMALE = 200;

// Il bicchiere con le unità americane: 8 fl oz, il "cup" di chi beve in once (Marco, 08/12).
export function mlDelBicchiere(unita: Unita): number {
  if (unita === "usa") {
    return Math.round(8 * ML_PER_ONCIA);
  }
  return ML_BICCHIERE_NORMALE;
}

// Gli inserimenti a mano della casa demo, nel browser.
const CHIAVE_DEMO = "sage.inserimenti.demo";

// Lista vuota se non c'è niente, se il testo salvato è rovinato o se lo spazio locale non è disponibile.
function leggiInserimentiDemo(): InserimentoAMano[] {
  let testo: string | null = null;
  try {
    testo = localStorage.getItem(CHIAVE_DEMO);
  } catch {
    return [];
  }
  if (testo === null) {
    return [];
  }
  try {
    return JSON.parse(testo) as InserimentoAMano[];
  } catch {
    return [];
  }
}

function salvaInserimentiDemo(inserimenti: InserimentoAMano[]) {
  try {
    localStorage.setItem(CHIAVE_DEMO, JSON.stringify(inserimenti));
  } catch {
    // Senza spazio locale valgono finché la pagina resta aperta.
  }
}

function confrontaOra(a: InserimentoAMano, b: InserimentoAMano): number {
  if (a.ora < b.ora) {
    return -1;
  }
  if (a.ora > b.ora) {
    return 1;
  }
  return 0;
}

export function bevuteAMano(inserimenti: InserimentoAMano[], giorno: string): BevutaAMano[] {
  const bevute: BevutaAMano[] = [];
  for (const inserimento of inserimenti) {
    if (inserimento.tipo === "bevuta" && inserimento.giorno === giorno) {
      bevute.push(inserimento);
    }
  }
  bevute.sort(confrontaOra);
  return bevute;
}

export function pastiAMano(inserimenti: InserimentoAMano[], giorno: string): PastoAMano[] {
  const pasti: PastoAMano[] = [];
  for (const inserimento of inserimenti) {
    if (inserimento.tipo === "pasto" && inserimento.giorno === giorno) {
      pasti.push(inserimento);
    }
  }
  pasti.sort(confrontaOra);
  return pasti;
}

export function dosiAMano(inserimenti: InserimentoAMano[], giorno: string): DoseAMano[] {
  const dosi: DoseAMano[] = [];
  for (const inserimento of inserimenti) {
    if (inserimento.tipo === "dose" && inserimento.giorno === giorno) {
      dosi.push(inserimento);
    }
  }
  dosi.sort(confrontaOra);
  return dosi;
}

export function delGiorno(inserimenti: InserimentoAMano[], giorno: string): InserimentoAMano[] {
  const delGiorno: InserimentoAMano[] = [];
  for (const inserimento of inserimenti) {
    if (inserimento.giorno === giorno) {
      delGiorno.push(inserimento);
    }
  }
  delGiorno.sort(confrontaOra);
  return delGiorno;
}

export function sommaMl(bevute: BevutaAMano[]): number {
  let ml = 0;
  for (const bevuta of bevute) {
    ml = ml + bevuta.ml;
  }
  return ml;
}

// I giorni del periodo con dentro anche gli inserimenti a mano: nei Trends i dati vengono dal backend, che non li
// conosce. Un pasto saltato conta tra quelli con meno di metà mangiato. Una dose segnata a mano si può segnare solo
// se il backend non l'ha vista presa: toglie una dose saltata (se ce n'è) e conta come presa, in orario o in
// ritardo come in dosi.ts.
export function aggiungiAiGiorni(
  giorni: RiassuntoGiorno[],
  inserimenti: InserimentoAMano[],
  farmaci: Farmaco[],
): RiassuntoGiorno[] {
  const nuovi: RiassuntoGiorno[] = [];
  for (const riga of giorni) {
    const pasti = pastiAMano(inserimenti, riga.data);
    let menoDiMeta = 0;
    for (const pasto of pasti) {
      if (pasto.quanto === "niente" || pasto.quanto === "meno_di_meta") {
        menoDiMeta = menoDiMeta + 1;
      }
    }
    const nuova: RiassuntoGiorno = { ...riga };
    nuova.acqua_ml = riga.acqua_ml + sommaMl(bevuteAMano(inserimenti, riga.data));
    nuova.pasti = riga.pasti + pasti.length;
    nuova.pasti_meno_di_meta = riga.pasti_meno_di_meta + menoDiMeta;
    for (const dose of dosiAMano(inserimenti, riga.data)) {
      if (nuova.dosi_saltate > 0) {
        nuova.dosi_saltate = nuova.dosi_saltate - 1;
      }
      let tolleranza = 30;
      for (const farmaco of farmaci) {
        if (farmaco.id === dose.farmaco_id) {
          tolleranza = farmaco.tolleranza_minuti;
        }
      }
      if (minutiDallOrario(dose.orario_previsto, dose.ora) > tolleranza) {
        nuova.dosi_in_ritardo = nuova.dosi_in_ritardo + 1;
      } else {
        nuova.dosi_in_orario = nuova.dosi_in_orario + 1;
      }
    }
    nuovi.push(nuova);
  }
  return nuovi;
}

// Il report del periodo fino al giorno "ultimo" compreso, con gli inserimenti a mano: le medie si rifanno come nel
// backend (report.py). Il backend arriva fino a oggi, ma la casa demo ha dati solo fino all'ultimo giorno di
// /demo/periodo: i giorni dopo sembrerebbero dosi saltate e acqua a zero (Marco, 03/12).
export function aggiungiAlPeriodo(
  report: ReportPeriodo,
  inserimenti: InserimentoAMano[],
  ultimo: string,
  farmaci: Farmaco[],
): ReportPeriodo {
  const finoAllUltimo: RiassuntoGiorno[] = [];
  for (const riga of report.giorni) {
    if (riga.data <= ultimo) {
      finoAllUltimo.push(riga);
    }
  }
  const giorni = aggiungiAiGiorni(finoAllUltimo, inserimenti, farmaci);
  let acqua = 0;
  let alzate = 0;
  let cadute = 0;
  let uscite = 0;
  let dosiPrese = 0;
  let dosiSaltate = 0;
  let sonno = 0;
  let nottiConSonno = 0;
  for (const riga of giorni) {
    acqua = acqua + riga.acqua_ml;
    alzate = alzate + riga.alzate_notturne;
    cadute = cadute + riga.cadute;
    uscite = uscite + riga.uscite_in_orario_vietato;
    dosiPrese = dosiPrese + riga.dosi_in_orario + riga.dosi_in_ritardo;
    dosiSaltate = dosiSaltate + riga.dosi_saltate;
    if (riga.sonno_minuti !== null) {
      sonno = sonno + riga.sonno_minuti;
      nottiConSonno = nottiConSonno + 1;
    }
  }
  const nuovo: ReportPeriodo = { ...report };
  nuovo.giorni = giorni;
  nuovo.cadute = cadute;
  nuovo.uscite_in_orario_vietato = uscite;
  nuovo.acqua_media_ml = 0;
  nuovo.alzate_notturne_medie = 0;
  if (giorni.length > 0) {
    nuovo.acqua_media_ml = acqua / giorni.length;
    nuovo.alzate_notturne_medie = alzate / giorni.length;
  }
  // Le dosi in attesa non contano, come nel backend: null se non c'è niente da valutare.
  nuovo.aderenza_farmaci_percentuale = null;
  if (dosiPrese + dosiSaltate > 0) {
    nuovo.aderenza_farmaci_percentuale = (dosiPrese / (dosiPrese + dosiSaltate)) * 100;
  }
  nuovo.sonno_medio_minuti = null;
  if (nottiConSonno > 0) {
    nuovo.sonno_medio_minuti = sonno / nottiConSonno;
  }
  return nuovo;
}

// "2 glasses of 200 ml" (o "of 8 fl oz"), oppure "" se è stata segnata in ml.
export function testoBicchieri(bevuta: BevutaAMano, unita: Unita): string {
  if (bevuta.bicchieri === null) {
    return "";
  }
  // La capienza usata allora: le bevute vecchie potevano avere un bicchiere della personalizzazione.
  const numero = quanti(bevuta.bicchieri, "glass", "glasses");
  return numero + " of " + millilitri(Math.round(bevuta.ml / bevuta.bicchieri), unita);
}

// Gli inserimenti a mano di una casa, con le due azioni che li cambiano: nella casa demo si salvano nel browser,
// in quella del cliente sul server (e si leggono da lì all'apertura della pagina).
export function useInserimenti(demo: boolean) {
  let iniziali: InserimentoAMano[] = [];
  if (demo) {
    iniziali = leggiInserimentiDemo();
  }
  const [inserimenti, setInserimenti] = useState<InserimentoAMano[]>(iniziali);

  useEffect(() => {
    if (demo) {
      return;
    }
    async function carica() {
      try {
        setInserimenti(await leggiInserimentiDelServer());
      } catch (problema) {
        window.alert("Couldn't load the entries logged by family: " + messaggioErrore(problema));
      }
    }
    carica();
  }, [demo]);

  async function aggiungi(nuovo: InserimentoAMano) {
    const nuovi = inserimenti.concat([nuovo]);
    if (demo) {
      salvaInserimentiDemo(nuovi);
      setInserimenti(nuovi);
      return;
    }
    try {
      await salvaInserimentoSulServer(nuovo);
      setInserimenti(nuovi);
    } catch (problema) {
      window.alert("Couldn't save: " + messaggioErrore(problema));
    }
  }

  async function cancella(id: string) {
    if (!window.confirm("Delete this entry logged by family?")) {
      return;
    }
    const rimasti: InserimentoAMano[] = [];
    for (const inserimento of inserimenti) {
      if (inserimento.id !== id) {
        rimasti.push(inserimento);
      }
    }
    if (demo) {
      salvaInserimentiDemo(rimasti);
      setInserimenti(rimasti);
      return;
    }
    try {
      await cancellaInserimentoSulServer(id);
      setInserimenti(rimasti);
    } catch (problema) {
      window.alert("Couldn't delete: " + messaggioErrore(problema));
    }
  }

  return { inserimenti: inserimenti, aggiungi: aggiungi, cancella: cancella };
}
