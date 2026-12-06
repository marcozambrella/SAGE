// Il token della sessione dopo il login (Marco, 06/12): sta nel browser e va nell'header Authorization delle
// chiamate /account e /casa. Niente cookie: web app e server sono su due indirizzi diversi di onrender.com, e il
// browser tratterebbe i cookie come di un altro sito (Safari li blocca).
const CHIAVE = "sage.sessione";

// Copia del token in memoria: vale anche nei browser che non permettono lo spazio locale (navigazione privata con i
// dati bloccati), finché la pagina resta aperta.
let tokenInMemoria: string | null = leggiTokenSalvato();

function leggiTokenSalvato(): string | null {
  try {
    return localStorage.getItem(CHIAVE);
  } catch {
    return null;
  }
}

// null se nessuno ha fatto il login in questo browser.
export function tokenSessione(): string | null {
  return tokenInMemoria;
}

export function salvaTokenSessione(token: string) {
  tokenInMemoria = token;
  try {
    localStorage.setItem(CHIAVE, token);
  } catch {
    // Resta solo in memoria.
  }
}

export function dimenticaSessione() {
  tokenInMemoria = null;
  try {
    localStorage.removeItem(CHIAVE);
  } catch {
    // Niente da togliere.
  }
}
