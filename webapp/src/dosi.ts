// Le dosi di un giorno come le mostra la web app: quelle del backend (casa demo) o del piano (casa propria), con
// sopra le dosi segnate a mano dalla famiglia (Marco, 03/12: "Log a dose"). Lo stato di una dose segnata a mano si
// calcola come nel backend (API.md, D38): da 1 ora prima fino alla tolleranza dopo → in orario; fino a 2 ore dopo →
// in ritardo; fuori da questa finestra la presa non conta per quella dose.
import type { DoseFarmaco, Farmaco, StatoDose, Unita } from "./contratti";
import { dosiAMano, type DoseAMano, type InserimentoAMano } from "./inserimenti";
import { minutiDallOrario, oraDellaCasa, orario } from "./formato";

export const MINUTI_PRIMA = 60;
export const MINUTI_DOPO = 120;

// "non_segnata": casa propria senza telecamere, nessuno l'ha segnata.
export type StatoDoseDelGiorno = StatoDose | "non_segnata";

export type DoseDelGiorno = {
  farmaco_id: string;
  nome: string;
  orario_previsto: string;
  stato: StatoDoseDelGiorno;
  // "HH:MM" nel fuso della casa, null se non presa.
  ora_presa: string | null;
  minuti_ritardo: number | null;
  // false: gesto visto ma farmaco non riconosciuto. null: dose non presa o segnata a mano.
  farmaco_riconosciuto: boolean | null;
  // L'id dell'inserimento a mano se la presa l'ha segnata la famiglia, altrimenti "".
  id_a_mano: string;
  // Solo per "forse": l'evento della pillola possibile da confermare con la clip, altrimenti "".
  id_evento: string;
};

export function dentroLaFinestra(orarioPrevisto: string, ora: string): boolean {
  const minuti = minutiDallOrario(orarioPrevisto, ora);
  return minuti >= -MINUTI_PRIMA && minuti <= MINUTI_DOPO;
}

// "07:00" e "10:00" per una dose delle 08:00: la finestra in cui una presa conta per quella dose.
export function oraSpostata(orario: string, minuti: number): string {
  let totale = minutiDallOrario("00:00", orario) + minuti;
  totale = Math.min(Math.max(totale, 0), 23 * 60 + 59);
  const ore = String(Math.floor(totale / 60)).padStart(2, "0");
  const resto = String(totale % 60).padStart(2, "0");
  return ore + ":" + resto;
}

function presaAMano(presa: DoseAMano, tolleranza: number): DoseDelGiorno {
  const minuti = minutiDallOrario(presa.orario_previsto, presa.ora);
  let stato: StatoDose = "in_orario";
  let ritardo: number | null = null;
  if (minuti > tolleranza) {
    stato = "in_ritardo";
    ritardo = minuti;
  }
  return {
    farmaco_id: presa.farmaco_id,
    nome: presa.nome,
    orario_previsto: presa.orario_previsto,
    stato: stato,
    ora_presa: presa.ora,
    minuti_ritardo: ritardo,
    farmaco_riconosciuto: null,
    id_a_mano: presa.id,
    id_evento: "",
  };
}

function tolleranzaDi(farmaci: Farmaco[], farmacoId: string): number {
  for (const farmaco of farmaci) {
    if (farmaco.id === farmacoId) {
      return farmaco.tolleranza_minuti;
    }
  }
  return 30;
}

function presaDi(prese: DoseAMano[], farmacoId: string, orarioPrevisto: string): DoseAMano | null {
  for (const presa of prese) {
    if (presa.farmaco_id === farmacoId && presa.orario_previsto === orarioPrevisto) {
      return presa;
    }
  }
  return null;
}

// Casa demo: le dosi del report del giorno. Se il backend dice saltata o in attesa e la famiglia l'ha segnata,
// vince la presa segnata a mano.
export function dosiDelGiornoDemo(
  dosi: DoseFarmaco[],
  farmaci: Farmaco[],
  inserimenti: InserimentoAMano[],
  giorno: string,
  fusoOrario: string,
): DoseDelGiorno[] {
  const prese = dosiAMano(inserimenti, giorno);
  const risultato: DoseDelGiorno[] = [];
  for (const dose of dosi) {
    const presa = presaDi(prese, dose.farmaco_id, dose.orario_previsto);
    if (presa !== null && (dose.stato === "saltata" || dose.stato === "in_attesa" || dose.stato === "forse")) {
      risultato.push(presaAMano(presa, tolleranzaDi(farmaci, dose.farmaco_id)));
      continue;
    }
    let idEventoForse = "";
    if (dose.id_evento !== null) {
      idEventoForse = dose.id_evento;
    }
    let oraPresa: string | null = null;
    if (dose.ora_presa !== null) {
      oraPresa = oraDellaCasa(dose.ora_presa, fusoOrario);
    }
    risultato.push({
      farmaco_id: dose.farmaco_id,
      nome: dose.nome,
      orario_previsto: dose.orario_previsto,
      stato: dose.stato,
      ora_presa: oraPresa,
      minuti_ritardo: dose.minuti_ritardo,
      farmaco_riconosciuto: dose.farmaco_riconosciuto,
      id_a_mano: "",
      id_evento: idEventoForse,
    });
  }
  return risultato;
}

// Le dosi che la famiglia può ancora segnare: quelle non prese (saltate, in attesa o non segnate).
export function dosiDaSegnare(dosi: DoseDelGiorno[]): DoseDelGiorno[] {
  const libere: DoseDelGiorno[] = [];
  for (const dose of dosi) {
    if (
      dose.stato === "saltata" ||
      dose.stato === "in_attesa" ||
      dose.stato === "non_segnata" ||
      dose.stato === "forse"
    ) {
      libere.push(dose);
    }
  }
  return libere;
}

// "Planned 08:00 · taken 08:30" (con le unità americane "Planned 8:00 AM..."). Niente "pill not recognised" (Marco,
// 09/12): quale farmaco fosse di solito non si riconosce.
export function testoOrariDose(dose: DoseDelGiorno, unita: Unita): string {
  let testo = "Planned " + orario(dose.orario_previsto, unita);
  if (dose.ora_presa !== null) {
    testo = testo + " · taken " + orario(dose.ora_presa, unita);
  }
  return testo;
}
