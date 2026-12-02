// Notifiche del browser per gli avvisi urgenti (Marco, 02/12: "web app + notifica del browser").
// Arrivano solo mentre la web app è aperta in una scheda, anche in secondo piano: con il browser chiuso no.
// Se il browser non le ha o il permesso è negato resta solo il riquadro rosso, senza errori.
import type { Avviso } from "./contratti";

const CHIAVE_NOTIFICATI = "sage.avvisi.notificati";
// Gli avvisi sono pochi al giorno: bastano gli ultimi 200 id.
const MASSIMO_RICORDATI = 200;

export type StatoNotifiche = "non_supportate" | "da_chiedere" | "permesse" | "negate";

export function statoNotifiche(): StatoNotifiche {
  if (!("Notification" in window)) {
    return "non_supportate";
  }
  if (Notification.permission === "granted") {
    return "permesse";
  }
  if (Notification.permission === "denied") {
    return "negate";
  }
  return "da_chiedere";
}

// Il service worker serve solo alle notifiche: sui telefoni Android "new Notification" non è permesso.
async function registraServiceWorker() {
  if (!("serviceWorker" in navigator)) {
    return;
  }
  try {
    await navigator.serviceWorker.register("avvisi-sw.js");
  } catch {
    // Senza service worker si prova con la notifica semplice.
  }
}

// Chiede il permesso (dal pulsante "Turn on alerts on this device") e dice com'è andata.
export async function attivaNotifiche(): Promise<StatoNotifiche> {
  if (statoNotifiche() === "non_supportate") {
    return "non_supportate";
  }
  try {
    await Notification.requestPermission();
  } catch {
    return statoNotifiche();
  }
  if (statoNotifiche() === "permesse") {
    await registraServiceWorker();
  }
  return statoNotifiche();
}

// Gli id già notificati; null se questo browser non ne ha ancora mai ricordati.
function leggiNotificati(): string[] | null {
  let testo: string | null = null;
  try {
    testo = localStorage.getItem(CHIAVE_NOTIFICATI);
  } catch {
    return null;
  }
  if (testo === null) {
    return null;
  }
  try {
    return JSON.parse(testo) as string[];
  } catch {
    return null;
  }
}

function salvaNotificati(ids: string[]) {
  try {
    localStorage.setItem(CHIAVE_NOTIFICATI, JSON.stringify(ids.slice(-MASSIMO_RICORDATI)));
  } catch {
    // Senza spazio locale si rischia solo di rivedere una notifica.
  }
}

function tornaAllApp(evento: Event) {
  window.focus();
  const notifica = evento.target as Notification;
  notifica.close();
}

async function mostraNotifica(avviso: Avviso) {
  const opzioni: NotificationOptions = { body: avviso.testo, tag: avviso.id, icon: "favicon.svg" };
  try {
    if ("serviceWorker" in navigator) {
      const registrazione = await navigator.serviceWorker.getRegistration();
      if (registrazione !== undefined) {
        await registrazione.showNotification("SAGE", opzioni);
        return;
      }
    }
  } catch {
    // Si prova con la notifica semplice qui sotto.
  }
  try {
    const notifica = new Notification("SAGE", opzioni);
    notifica.onclick = tornaAllApp;
  } catch {
    // Il browser non la permette: resta il riquadro rosso nella web app.
  }
}

// Per ogni avviso urgente mai visto parte una notifica, se la famiglia l'ha permessa. La prima volta in assoluto
// gli avvisi già presenti si segnano soltanto: si notifica quello che arriva dopo, non una raffica di vecchi.
export function notificaUrgentiNuovi(avvisi: Avviso[]) {
  const giaVisti = leggiNotificati();
  const ids: string[] = [];
  if (giaVisti !== null) {
    for (const id of giaVisti) {
      ids.push(id);
    }
  }
  const permesse = statoNotifiche() === "permesse";
  let cambiati = giaVisti === null;
  for (const avviso of avvisi) {
    if (!avviso.urgente || ids.includes(avviso.id)) {
      continue;
    }
    if (permesse && giaVisti !== null) {
      mostraNotifica(avviso);
    }
    ids.push(avviso.id);
    cambiati = true;
  }
  if (cambiati) {
    salvaNotificati(ids);
  }
}

// All'apertura dell'app: se le notifiche erano già permesse, il service worker c'è di nuovo.
export function preparaNotifiche() {
  if (statoNotifiche() === "permesse") {
    registraServiceWorker();
  }
}
