// Come si mostrano ore, giorni e quantità. I testi dell'interfaccia sono in inglese (D13).
// Le ore degli eventi si mostrano nel fuso orario della casa, non in quello del telefono di chi guarda.
// Unità della casa (Marco, 08/12): "metrico" con ml, 24 ore e giorno/mese; "usa" con fl oz, 12 ore e mese/giorno.
// Le quantità si salvano sempre in ml: l'unità cambia solo come si mostrano e come si scrivono nei campi.
import type { Unita } from "./contratti";

const LINGUA = "en-GB";

// Millilitri in un'oncia liquida americana.
export const ML_PER_ONCIA = 29.5735;

// La lingua delle date che hanno giorno e mese: "14 December" oppure "December 14".
function linguaDelleDate(unita: Unita): string {
  if (unita === "usa") {
    return "en-US";
  }
  return LINGUA;
}

// "08:07" da una data ISO con fuso, nel fuso orario della casa.
export function oraDellaCasa(iso: string, fusoOrario: string): string {
  const formato = new Intl.DateTimeFormat(LINGUA, {
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone: fusoOrario,
  });
  return formato.format(new Date(iso));
}

// "08:07" (a 24 ore, come lo salvano server e moduli), oppure "8:07 AM" con le unità americane.
export function orario(hhmm: string, unita: Unita): string {
  if (unita !== "usa") {
    return hhmm;
  }
  const ore = Number(hhmm.slice(0, 2));
  const minuti = hhmm.slice(3, 5);
  let parte = "AM";
  if (ore >= 12) {
    parte = "PM";
  }
  let ore12 = ore % 12;
  if (ore12 === 0) {
    ore12 = 12;
  }
  return ore12 + ":" + minuti + " " + parte;
}

// Un'ora tonda per gli assi: 6 → "06:00", oppure "6 AM" con le unità americane (corta, ci sta sul telefono).
export function oraTonda(ora: number, unita: Unita): string {
  const hhmm = String(ora).padStart(2, "0") + ":00";
  if (unita !== "usa") {
    return hhmm;
  }
  return orario(hhmm, unita).replace(":00", "");
}

// L'ora di un evento da mostrare, nel fuso della casa: "08:07" oppure "8:07 AM". Per i calcoli resta oraDellaCasa.
export function oraDaMostrare(iso: string, fusoOrario: string, unita: Unita): string {
  return orario(oraDellaCasa(iso, fusoOrario), unita);
}

// "AAAA-MM-GG" del giorno in cui è successo l'evento, nel fuso orario della casa.
export function giornoDellaCasa(iso: string, fusoOrario: string): string {
  // Il formato canadese scrive le date proprio come "AAAA-MM-GG".
  const formato = new Intl.DateTimeFormat("en-CA", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    timeZone: fusoOrario,
  });
  return formato.format(new Date(iso));
}

// Il giorno di adesso nel fuso della casa (cambia solo a mezzanotte: va bene leggerlo mentre si disegna la pagina).
export function oggiNellaCasa(fusoOrario: string): string {
  return giornoDellaCasa(new Date().toISOString(), fusoOrario);
}

// I giorni "AAAA-MM-GG" si leggono a mezzogiorno UTC: così nessun fuso orario li sposta al giorno prima o dopo.
function giornoComeData(giorno: string): Date {
  return new Date(giorno + "T12:00:00Z");
}

// "Monday 14 December", oppure "Monday, December 14" con le unità americane
export function giornoLungo(giorno: string, unita: Unita): string {
  const opzioni: Intl.DateTimeFormatOptions = { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" };
  const formato = new Intl.DateTimeFormat(linguaDelleDate(unita), opzioni);
  return formato.format(giornoComeData(giorno));
}

// "Mon 14"
export function giornoBreve(giorno: string): string {
  const formato = new Intl.DateTimeFormat(LINGUA, { weekday: "short", day: "numeric", timeZone: "UTC" });
  return formato.format(giornoComeData(giorno));
}

// "Mon"
export function giornoSettimana(giorno: string): string {
  const formato = new Intl.DateTimeFormat(LINGUA, { weekday: "short", timeZone: "UTC" });
  return formato.format(giornoComeData(giorno));
}

// "8" da "2026-12-08"
export function giornoDelMese(giorno: string): string {
  return String(Number(giorno.slice(8, 10)));
}

// "14 Dec", oppure "Dec 14" con le unità americane
export function giornoEMese(giorno: string, unita: Unita): string {
  const formato = new Intl.DateTimeFormat(linguaDelleDate(unita), { day: "numeric", month: "short", timeZone: "UTC" });
  return formato.format(giornoComeData(giorno));
}

// "December 2026" da "2026-12"
export function meseLungo(mese: string): string {
  const formato = new Intl.DateTimeFormat(LINGUA, { month: "long", year: "numeric", timeZone: "UTC" });
  return formato.format(giornoComeData(mese + "-15"));
}

// Giorno "AAAA-MM-GG" spostato di n giorni (n può essere negativo).
export function spostaGiorno(giorno: string, n: number): string {
  const data = giornoComeData(giorno);
  data.setUTCDate(data.getUTCDate() + n);
  return data.toISOString().slice(0, 10);
}

// "1,150"
export function numero(valore: number): string {
  return Math.round(valore).toLocaleString(LINGUA);
}

// "96%", oppure "No data" se il valore non c'è (es. aderenza senza dosi valutate).
export function percentuale(valore: number | null): string {
  if (valore === null) {
    return "No data";
  }
  return Math.round(valore) + "%";
}

// Il numero di una quantità d'acqua nell'unità della casa, senza l'unità: "1,150" (ml) oppure "39" (fl oz). Sotto le
// 10 once resta un decimale ("6.8"): un sorso e un bicchiere piccolo non diventano lo stesso numero.
export function numeroQuantita(ml: number, unita: Unita): string {
  if (unita !== "usa") {
    return numero(ml);
  }
  const once = ml / ML_PER_ONCIA;
  if (once < 10) {
    return String(Math.round(once * 10) / 10);
  }
  return numero(once);
}

// "ml" oppure "fl oz"
export function nomeUnita(unita: Unita): string {
  if (unita === "usa") {
    return "fl oz";
  }
  return "ml";
}

// "1,150 ml" oppure "39 fl oz"
export function millilitri(valore: number, unita: Unita): string {
  return numeroQuantita(valore, unita) + " " + nomeUnita(unita);
}

// La quantità da mettere in un campo: ml interi, oppure once con al massimo un decimale.
export function quantitaNelCampo(ml: number, unita: Unita): string {
  if (unita === "usa") {
    return String(Math.round((ml / ML_PER_ONCIA) * 10) / 10);
  }
  return String(Math.round(ml));
}

// Il numero scritto in un campo → ml da salvare (0 se il campo è vuoto o non è un numero). In once si possono scrivere
// i decimali; i ml che ne escono si arrotondano.
export function mlDalCampo(testo: string, unita: Unita): number {
  const valore = Number(testo);
  if (testo.trim() === "" || Number.isNaN(valore)) {
    return 0;
  }
  if (unita === "usa") {
    return Math.round(valore * ML_PER_ONCIA);
  }
  return valore;
}

// "1 h 05 min" oppure "18 min"
export function durata(minuti: number): string {
  const tondi = Math.round(minuti);
  if (tondi < 60) {
    return tondi + " min";
  }
  const ore = Math.floor(tondi / 60);
  const resto = tondi % 60;
  return ore + " h " + String(resto).padStart(2, "0") + " min";
}

// "1 fall", "2 falls"
export function quanti(numero: number, singolare: string, plurale: string): string {
  if (numero === 1) {
    return numero + " " + singolare;
  }
  return numero + " " + plurale;
}

// Prima lettera maiuscola: "pasta with tomato sauce" → "Pasta with tomato sauce"
export function maiuscola(testo: string): string {
  if (testo === "") {
    return testo;
  }
  return testo[0].toUpperCase() + testo.slice(1);
}

// Quanti minuti da "HH:MM" a "HH:MM" nello stesso giorno (negativi se la seconda ora viene prima).
export function minutiDallOrario(orarioPrevisto: string, ora: string): number {
  const prima = Number(orarioPrevisto.slice(0, 2)) * 60 + Number(orarioPrevisto.slice(3, 5));
  const dopo = Number(ora.slice(0, 2)) * 60 + Number(ora.slice(3, 5));
  return dopo - prima;
}
