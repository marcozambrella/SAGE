// Quello che resta nel browser: la personalizzazione vuota da cui parte la procedura guidata, la copia delle foto dei
// farmaci (l'originale è sul server, Marco 06/12) e gli indirizzi delle telecamere (solo qui, D21).
// Ogni foto sta in una chiave sua ("sage.foto.<id>"); nella personalizzazione restano solo gli id (Farmaco.foto_ids).
import type { Personalizzazione } from "./contratti";

const PREFISSO_FOTO = "sage.foto.";

export function personalizzazioneVuota(): Personalizzazione {
  // Stessi valori predefiniti di contratti/contratti/configurazione.py.
  return {
    anziano: { nome: "", anno_nascita: null, obiettivo_acqua_ml: 1500, note: "" },
    farmaci: [],
    contenitori: [],
    telecamere: [],
    regole: {
      orari_uscita_vietati: [],
      orari_notte: { dalle: "22:00", alle: "07:00" },
      allarme_uscita_attivo: true,
      pausa_fino_a: null,
      portone_zona_id: null,
      ore_inattivita: 3,
      visite_bagno_attive: false,
      promemoria_acqua_attivo: true,
    },
    fuso_orario: "Europe/Rome",
  };
}

// false se il browser non ha più spazio (o non permette di salvare).
export function salvaFoto(id: string, immagine: string): boolean {
  try {
    localStorage.setItem(PREFISSO_FOTO + id, immagine);
    return true;
  } catch {
    return false;
  }
}

// La foto come testo "data:image/jpeg;...", oppure null se non c'è.
export function leggiFoto(id: string): string | null {
  try {
    return localStorage.getItem(PREFISSO_FOTO + id);
  } catch {
    return null;
  }
}

// Identificativo per farmaci, contenitori e telecamere. Non si usa crypto.randomUUID perché sul telefono,
// aprendo la app dalla rete di casa in http, non è disponibile.
export function nuovoId(prefisso: string): string {
  const tempo = Date.now().toString(36);
  const caso = Math.random().toString(36).slice(2, 8);
  return prefisso + "-" + tempo + caso;
}

// ---------- Indirizzi delle telecamere: solo in questo browser (D21, Marco 06/12) ----------
// RTSP della telecamera IP, indirizzo dell'app del telefono o numero della webcam: servono solo per creare il file di
// configurazione del programma di casa e non vanno mai al server.
const CHIAVE_INDIRIZZI = "sage.indirizzi-telecamere";

// Per id della telecamera; vuoto se non ce ne sono.
export function leggiIndirizziTelecamere(): Record<string, string> {
  let testo: string | null = null;
  try {
    testo = localStorage.getItem(CHIAVE_INDIRIZZI);
  } catch {
    return {};
  }
  if (testo === null) {
    return {};
  }
  try {
    return JSON.parse(testo) as Record<string, string>;
  } catch {
    return {};
  }
}

export function salvaIndirizziTelecamere(indirizzi: Record<string, string>) {
  try {
    localStorage.setItem(CHIAVE_INDIRIZZI, JSON.stringify(indirizzi));
  } catch {
    // Senza spazio locale valgono finché la pagina resta aperta.
  }
}
