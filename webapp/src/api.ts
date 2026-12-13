// Chiamate al backend, vedi contratti/API.md. Due case: la casa demo (D22), in sola lettura e senza login, e la casa
// del cliente (Marco, 06/12), con il token della sessione. Ogni lettura riceve "demo" per sapere quale delle due.
// Se VITE_API_URL non è impostato (file .env.local) la casa demo usa i dati finti di dati-sviluppo.ts.
import type {
  Avviso,
  Casa,
  Evento,
  PeriodoDemo,
  Personalizzazione,
  ReportGiornaliero,
  ReportPeriodo,
  Sessione,
  TipoEvento,
  TokenProgramma,
  Utente,
} from "./contratti";
import {
  PERSONALIZZAZIONE_DEMO,
  avvisiSviluppo,
  eventiSviluppo,
  periodoSviluppo,
  reportGiornalieroSviluppo,
  reportMensileSviluppo,
  reportSettimanaleSviluppo,
} from "./dati-sviluppo";
import { oggiNellaCasa } from "./formato";
import type { InserimentoAMano } from "./inserimenti";
import { dimenticaSessione, tokenSessione } from "./sessione";

let indirizzo = "";
if (import.meta.env.VITE_API_URL) {
  indirizzo = import.meta.env.VITE_API_URL.trim();
}
// Su Render l'indirizzo si incolla a mano: con la "/" finale i percorsi diventerebbero "//demo/..."
if (indirizzo.endsWith("/")) {
  indirizzo = indirizzo.slice(0, -1);
}
export const INDIRIZZO_API = indirizzo;
export const USA_DATI_SVILUPPO = INDIRIZZO_API === "";

// Dove va la web app quando la sessione è scaduta.
export const PAGINA_ACCESSO = "/sign-in";

// La guida passo passo per scaricare SAGE Home (Marco, 06/12): pagina statica sul sito, lo zip nelle Release di GitHub.
// VITE_INDIRIZZO_GUIDA solo per provare tutto in locale, con la guida e lo zip serviti dal PC (Marco, 08/12).
let guida = "https://marcozambrella.github.io/SAGE/download.html";
if (import.meta.env.VITE_INDIRIZZO_GUIDA) {
  guida = import.meta.env.VITE_INDIRIZZO_GUIDA.trim();
}
export const INDIRIZZO_GUIDA = guida;

// Una chiamata al backend. Con la sessione si manda il suo token; se il server risponde 401 la sessione è scaduta:
// si dimentica e si torna alla pagina di accesso.
async function chiedi(metodo: string, percorso: string, corpo: unknown, conSessione: boolean): Promise<Response> {
  const intestazioni: Record<string, string> = {};
  const token = tokenSessione();
  if (conSessione && token !== null) {
    intestazioni["Authorization"] = "Bearer " + token;
  }
  let testo: string | undefined = undefined;
  if (corpo !== null) {
    intestazioni["Content-Type"] = "application/json";
    testo = JSON.stringify(corpo);
  }
  let risposta: Response;
  try {
    risposta = await fetch(INDIRIZZO_API + percorso, { method: metodo, headers: intestazioni, body: testo });
  } catch {
    // Niente rete, oppure il server gratuito si sta ancora svegliando.
    throw new Error("The server can't be reached right now. Please try again in a minute.");
  }
  if (risposta.status === 401 && conSessione && token !== null) {
    dimenticaSessione();
    // indirizzi con "#" (main.tsx); si ricarica la web app da capo, senza l'utente di prima
    window.location.hash = PAGINA_ACCESSO;
    window.location.reload();
    throw new Error("Your session has expired: please sign in again.");
  }
  if (!risposta.ok) {
    throw new Error(await messaggioDelServer(risposta, percorso));
  }
  return risposta;
}

// Il messaggio d'errore del backend ({detail: "..."}), se c'è.
async function messaggioDelServer(risposta: Response, percorso: string): Promise<string> {
  try {
    const dati = await risposta.json();
    if (typeof dati.detail === "string") {
      return dati.detail;
    }
  } catch {
    // Risposta che non è JSON.
  }
  return "The server answered " + risposta.status + " for " + percorso + ".";
}

async function leggiJson<T>(percorso: string, conSessione: boolean): Promise<T> {
  const risposta = await chiedi("GET", percorso, null, conSessione);
  return (await risposta.json()) as T;
}

async function mandaJson<T>(metodo: string, percorso: string, corpo: unknown): Promise<T> {
  const risposta = await chiedi(metodo, percorso, corpo, true);
  return (await risposta.json()) as T;
}

// Il testo da mostrare per un errore preso con catch (senza "Error:" davanti).
export function messaggioErrore(problema: unknown): string {
  if (problema instanceof Error) {
    return problema.message;
  }
  return String(problema);
}

// "/demo" o "/casa": il resto del percorso è uguale per le due case.
function prefisso(demo: boolean): string {
  if (demo) {
    return "/demo";
  }
  return "/casa";
}

// ---------- letture di una casa (demo o del cliente) ----------

// Il primo e l'ultimo giorno da mostrare. Today mostra l'ultimo, gli altri giorni si scorrono fino al primo.
export type GiorniCasa = {
  dal: string;
  al: string;
};

// Casa demo: i giorni con dati (quelli dei video registrati). Casa del cliente: da oggi indietro fino al primo
// giorno con dati (o solo oggi se il programma di casa non ha ancora mandato niente).
export async function leggiPeriodo(demo: boolean): Promise<GiorniCasa> {
  if (!demo) {
    const personalizzazione = await leggiPersonalizzazione(false);
    const periodoCasa = await leggiJson<PeriodoDemo>("/casa/periodo", true);
    const oggi = oggiNellaCasa(personalizzazione.fuso_orario);
    let primo = oggi;
    if (periodoCasa.dal !== null && periodoCasa.dal < oggi) {
      primo = periodoCasa.dal;
    }
    return { dal: primo, al: oggi };
  }
  let periodo: PeriodoDemo | null = null;
  if (USA_DATI_SVILUPPO) {
    periodo = periodoSviluppo();
  } else {
    periodo = await leggiJson<PeriodoDemo | null>("/demo/periodo", false);
  }
  // Senza giorni la casa demo è vuota: lo si dice come un errore, con la scheda di Caricamento.
  if (periodo === null || periodo.dal === null || periodo.al === null) {
    throw new Error("The demo home has no data yet.");
  }
  return { dal: periodo.dal, al: periodo.al };
}

export async function leggiPersonalizzazione(demo: boolean): Promise<Personalizzazione> {
  if (demo && USA_DATI_SVILUPPO) {
    return PERSONALIZZAZIONE_DEMO;
  }
  return leggiJson<Personalizzazione>(prefisso(demo) + "/personalizzazione", !demo);
}

// Eventi dal giorno "dal" al giorno "al" compresi (AAAA-MM-GG), in ordine di inizio.
export async function leggiEventi(demo: boolean, dal: string, al: string, tipo: TipoEvento | null): Promise<Evento[]> {
  if (demo && USA_DATI_SVILUPPO) {
    return eventiSviluppo(dal, al, tipo);
  }
  let percorso = prefisso(demo) + "/eventi?dal=" + dal + "&al=" + al;
  if (tipo !== null) {
    percorso = percorso + "&tipo=" + tipo;
  }
  return leggiJson<Evento[]>(percorso, !demo);
}

// Indirizzo della foto di prova di un evento con ha_foto; null con i dati di sviluppo (non hanno immagini).
// Per la casa del cliente la foto vuole il login: la scarica leggiFotoEvento.
export function indirizzoFotoEvento(demo: boolean, evento: Evento): string | null {
  if ((demo && USA_DATI_SVILUPPO) || !evento.ha_foto) {
    return null;
  }
  return INDIRIZZO_API + prefisso(demo) + "/eventi/" + evento.id + "/foto";
}

// La clip di conferma della pillola possibile (Marco, 13/12): le foto JPEG in base64, in ordine.
export async function leggiClip(idEvento: string): Promise<string[]> {
  const risposta = await chiedi("GET", "/casa/eventi/" + idEvento + "/clip", null, true);
  const clip = (await risposta.json()) as { foto: string[] };
  return clip.foto;
}

// La risposta della famiglia: true "sì, una pillola" (conta come dose), false "no" (l'evento si toglie).
export async function confermaPillola(idEvento: string, pillola: boolean): Promise<void> {
  await chiedi("POST", "/casa/eventi/" + idEvento + "/conferma", { pillola: pillola }, true);
}

// La foto di prova della casa del cliente come Blob (con il token della sessione).
export async function leggiFotoEvento(idEvento: string): Promise<Blob> {
  const risposta = await chiedi("GET", "/casa/eventi/" + idEvento + "/foto", null, true);
  return await risposta.blob();
}

export async function leggiReportGiornaliero(demo: boolean, giorno: string): Promise<ReportGiornaliero> {
  if (demo && USA_DATI_SVILUPPO) {
    const report = reportGiornalieroSviluppo(giorno);
    if (report === null) {
      throw new Error("No data for " + giorno + " in the demo home");
    }
    return report;
  }
  return leggiJson<ReportGiornaliero>(prefisso(demo) + "/report/giornaliero?data=" + giorno, !demo);
}

// Avvisi (urgenti e promemoria) di un giorno, in ordine di ora (D60).
export async function leggiAvvisi(demo: boolean, giorno: string): Promise<Avviso[]> {
  if (demo && USA_DATI_SVILUPPO) {
    return avvisiSviluppo(giorno);
  }
  return leggiJson<Avviso[]>(prefisso(demo) + "/avvisi?data=" + giorno, !demo);
}

// I 7 giorni da "dal".
export async function leggiReportSettimanale(demo: boolean, dal: string): Promise<ReportPeriodo> {
  if (demo && USA_DATI_SVILUPPO) {
    return reportSettimanaleSviluppo(dal);
  }
  return leggiJson<ReportPeriodo>(prefisso(demo) + "/report/settimanale?dal=" + dal, !demo);
}

// mese = "AAAA-MM"
export async function leggiReportMensile(demo: boolean, mese: string): Promise<ReportPeriodo> {
  if (demo && USA_DATI_SVILUPPO) {
    return reportMensileSviluppo(mese);
  }
  return leggiJson<ReportPeriodo>(prefisso(demo) + "/report/mensile?mese=" + mese, !demo);
}

// ---------- account (Marco, 06/12) ----------

export async function registrati(email: string, password: string, nome: string): Promise<Sessione> {
  const risposta = await chiedi("POST", "/account/registrati", { email: email, password: password, nome: nome }, false);
  return (await risposta.json()) as Sessione;
}

export async function accedi(email: string, password: string): Promise<Sessione> {
  const risposta = await chiedi("POST", "/account/accedi", { email: email, password: password }, false);
  return (await risposta.json()) as Sessione;
}

export async function leggiUtente(): Promise<Utente> {
  return leggiJson<Utente>("/account/io", true);
}

export async function esci() {
  await chiedi("POST", "/account/esci", null, true);
}

export async function cancellaAccount() {
  await chiedi("DELETE", "/account", null, true);
}

// ---------- casa del cliente ----------

export async function creaCasa(): Promise<Casa> {
  return mandaJson<Casa>("POST", "/casa", null);
}

export async function uniscitiAllaCasa(codiceInvito: string): Promise<Casa> {
  return mandaJson<Casa>("POST", "/casa/unisciti", { codice_invito: codiceInvito });
}

export async function leggiCasa(): Promise<Casa> {
  return leggiJson<Casa>("/casa", true);
}

export async function nuovoCodiceInvito(): Promise<Casa> {
  return mandaJson<Casa>("POST", "/casa/codice-invito", null);
}

// Il token nuovo per il programma di casa: si vede solo ora, quello vecchio smette di valere.
export async function nuovoTokenProgramma(): Promise<TokenProgramma> {
  return mandaJson<TokenProgramma>("POST", "/casa/token-programma", null);
}

// null se la famiglia non ha ancora fatto la personalizzazione (404).
export async function cercaPersonalizzazione(): Promise<Personalizzazione | null> {
  const token = tokenSessione();
  const intestazioni: Record<string, string> = {};
  if (token !== null) {
    intestazioni["Authorization"] = "Bearer " + token;
  }
  let risposta: Response;
  try {
    risposta = await fetch(INDIRIZZO_API + "/casa/personalizzazione", { headers: intestazioni });
  } catch {
    throw new Error("The server can't be reached right now. Please try again in a minute.");
  }
  if (risposta.status === 404) {
    return null;
  }
  if (!risposta.ok) {
    throw new Error(await messaggioDelServer(risposta, "/casa/personalizzazione"));
  }
  return (await risposta.json()) as Personalizzazione;
}

export async function salvaPersonalizzazioneSulServer(
  personalizzazione: Personalizzazione,
): Promise<Personalizzazione> {
  return mandaJson<Personalizzazione>("PUT", "/casa/personalizzazione", personalizzazione);
}

// immagine: "data:image/jpeg;base64,..." (foto.ts)
export async function salvaFotoFarmaco(fotoId: string, immagine: string) {
  await chiedi("PUT", "/casa/foto-farmaci/" + fotoId, { immagine: immagine }, true);
}

export async function leggiFotoFarmaco(fotoId: string): Promise<string> {
  const foto = await leggiJson<{ immagine: string }>("/casa/foto-farmaci/" + fotoId, true);
  return foto.immagine;
}

// Tutti gli inserimenti a mano della casa (sono pochi al giorno).
export async function leggiInserimentiDelServer(): Promise<InserimentoAMano[]> {
  return leggiJson<InserimentoAMano[]>("/casa/inserimenti?dal=2000-01-01&al=2100-12-31", true);
}

export async function salvaInserimentoSulServer(inserimento: InserimentoAMano) {
  await chiedi("PUT", "/casa/inserimenti/" + inserimento.id, inserimento, true);
}

export async function cancellaInserimentoSulServer(id: string) {
  await chiedi("DELETE", "/casa/inserimenti/" + id, null, true);
}
