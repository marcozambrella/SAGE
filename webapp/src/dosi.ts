// Le dosi di un giorno come le mostra la web app: quelle del backend (casa demo) o del piano (casa propria), con
// sopra le dosi segnate a mano dalla famiglia (Marco, 03/12: "Log a dose"). Lo stato di una dose segnata a mano si
// calcola come nel backend (API.md, D38): da 1 ora prima fino alla tolleranza dopo → in orario; fino a 2 ore dopo →
// in ritardo; fuori da questa finestra la presa non conta per quella dose.
import type { DoseFarmaco, Farmaco, StatoDose } from "./contratti";
import { dosiAMano, type DoseAMano, type InserimentoAMano } from "./inserimenti";
import { minutiDallOrario, oraDellaCasa } from "./formato";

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
    if (presa !== null && (dose.stato === "saltata" || dose.stato === "in_attesa")) {
      risultato.push(presaAMano(presa, tolleranzaDi(farmaci, dose.farmaco_id)));
      continue;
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
    });
  }
  return risultato;
}

// Casa propria (senza telecamere): le dosi del piano, prese solo se la famiglia le ha segnate.
export function dosiDelGiornoCasa(
  farmaci: Farmaco[],
  inserimenti: InserimentoAMano[],
  giorno: string,
): DoseDelGiorno[] {
  const prese = dosiAMano(inserimenti, giorno);
  const risultato: DoseDelGiorno[] = [];
  for (const farmaco of farmaci) {
    for (const orario of farmaco.orari) {
      const presa = presaDi(prese, farmaco.id, orario);
      if (presa !== null) {
        risultato.push(presaAMano(presa, farmaco.tolleranza_minuti));
        continue;
      }
      risultato.push({
        farmaco_id: farmaco.id,
        nome: farmaco.nome,
        orario_previsto: orario,
        stato: "non_segnata",
        ora_presa: null,
        minuti_ritardo: null,
        farmaco_riconosciuto: null,
        id_a_mano: "",
      });
    }
  }
  risultato.sort(confrontaOrario);
  return risultato;
}

function confrontaOrario(a: DoseDelGiorno, b: DoseDelGiorno): number {
  if (a.orario_previsto < b.orario_previsto) {
    return -1;
  }
  if (a.orario_previsto > b.orario_previsto) {
    return 1;
  }
  return 0;
}

// Le dosi che la famiglia può ancora segnare: quelle non prese (saltate, in attesa o non segnate).
export function dosiDaSegnare(dosi: DoseDelGiorno[]): DoseDelGiorno[] {
  const libere: DoseDelGiorno[] = [];
  for (const dose of dosi) {
    if (dose.stato === "saltata" || dose.stato === "in_attesa" || dose.stato === "non_segnata") {
      libere.push(dose);
    }
  }
  return libere;
}

// "Planned 08:00 · taken 08:30 · pill not recognised"
export function testoOrariDose(dose: DoseDelGiorno): string {
  let testo = "Planned " + dose.orario_previsto;
  if (dose.ora_presa !== null) {
    testo = testo + " · taken " + dose.ora_presa;
  }
  if (dose.farmaco_riconosciuto === false) {
    testo = testo + " · pill not recognised";
  }
  return testo;
}
