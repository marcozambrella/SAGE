// La mascotte che spunta anche nella guida (Marco, 08/12): la stessa campanella della web app
// (webapp/src/componenti/MascotteCheSpunta.tsx), in JavaScript semplice, senza librerie. Lo stile è in mascotte.css.
// - Sbuca a metà dal bordo in basso (a sinistra, al centro o a destra), fa un'emozione e rientra; poi riappare ogni
//   20-60 secondi in un altro punto. Nel sito niente bordo in alto: lì c'è la testata che resta ferma.
// - Mai sopra il contenuto: esce solo dove sotto c'è il fondo della pagina; se scorrendo arriva del testo, rientra.
// - Scorrendo guarda e si sporge nel verso dello scorrimento; toccata, si spaventa e scappa.
// - Con la scheda nascosta si ferma; con "riduci movimento" non c'è.

const POSTI_SPUNTA = ["sinistra", "centro", "destra"];
const EMOZIONI_SPUNTA = ["saluta", "occhiolino", "stupore", "risata", "cuore"];
// Quanto aspetta (ms): la prima volta poco, poi tra 20 e 60 secondi; quanto dura l'uscita e quanto l'emozione.
const PRIMA_VOLTA_DA = 6000;
const PRIMA_VOLTA_A = 12000;
const OGNI_DA = 20000;
const OGNI_A = 60000;
const MILLISECONDI_USCITA = 700;
const MILLISECONDI_EMOZIONE = 2200;

// Il disegno: lo stesso SVG della web app (lì gli id dei gradienti sono unici con useId; qui c'è una sola mascotte).
const DISEGNO_SPUNTA = `
  <div class="spunta-corpo">
    <svg class="spunta-disegno" viewBox="0 0 100 100">
      <defs>
        <linearGradient id="spunta-corpo-colore" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#ffe7b0" />
          <stop offset="0.6" stop-color="#ffd98a" />
          <stop offset="1" stop-color="#f3c46a" />
        </linearGradient>
        <radialGradient id="spunta-luce" cx="0.38" cy="0.25" r="0.5">
          <stop offset="0" stop-color="#ffffff" stop-opacity="0.75" />
          <stop offset="1" stop-color="#ffffff" stop-opacity="0" />
        </radialGradient>
      </defs>
      <g class="spunta-braccio">
        <rect x="74" y="44" width="8" height="20" rx="4" fill="#f6c86e" />
        <circle cx="78" cy="44" r="5.5" fill="#ffd98a" />
      </g>
      <path class="spunta-cuore" d="M50 14c-5-3.4-8-6-8-9a3.8 3.8 0 0 1 8-1.7 3.8 3.8 0 0 1 8 1.7c0 3-3 5.6-8 9z" fill="#ff8fa8" />
      <circle cx="50" cy="15" r="5.5" fill="#f3c46a" />
      <path d="M50 19C68 19 76 32 77 48C78 62 80 71 88 78C91 81 89 86 85 86H15C11 86 9 81 12 78C20 71 22 62 23 48C24 32 32 19 50 19Z" fill="url(#spunta-corpo-colore)" />
      <path d="M50 19C68 19 76 32 77 48C78 62 80 71 88 78C91 81 89 86 85 86H15C11 86 9 81 12 78C20 71 22 62 23 48C24 32 32 19 50 19Z" fill="url(#spunta-luce)" />
      <circle cx="50" cy="91" r="5" fill="#e9b456" />
      <ellipse class="spunta-guancia" cx="34" cy="58" rx="5" ry="3" fill="#ff9fb5" opacity="0.5" />
      <ellipse class="spunta-guancia" cx="66" cy="58" rx="5" ry="3" fill="#ff9fb5" opacity="0.5" />
      <g class="spunta-occhi">
        <g class="spunta-occhio-sinistro"><ellipse cx="41" cy="48" rx="5" ry="6.2" fill="#1d2738" /></g>
        <g class="spunta-occhio-destro"><ellipse cx="59" cy="48" rx="5" ry="6.2" fill="#1d2738" /></g>
        <g class="spunta-pupille" fill="#ffffff">
          <circle cx="39.4" cy="45.6" r="1.9" />
          <circle cx="57.4" cy="45.6" r="1.9" />
        </g>
      </g>
      <g fill="none" stroke="#1d2738" stroke-width="2.6" stroke-linecap="round">
        <path class="spunta-occhiolino" d="M54 49Q59 44 64 49" />
        <path class="spunta-ride" d="M36 49Q41 44 46 49M54 49Q59 44 64 49" />
      </g>
      <path class="spunta-sorriso" d="M45.5 57Q50 61 54.5 57" fill="none" stroke="#1d2738" stroke-width="2.2" stroke-linecap="round" />
      <ellipse class="spunta-bocca-o" cx="50" cy="59" rx="3" ry="3.6" fill="#1d2738" />
      <path class="spunta-bocca-ride" d="M44 56Q50 66 56 56Z" fill="#1d2738" />
    </svg>
  </div>`;

let spunta = null;
let postoSpunta = "";
let fuoriSpunta = false;
let timerSpunta = 0;
let timerSguardo = 0;
let ultimaY = window.scrollY;

function aCasoTra(da, a) {
  return da + Math.random() * (a - da);
}

// La misura della mascotte e quanto esce dal bordo (occhi e bocca), in px. Sul telefono più piccola.
function misureSpunta() {
  if (window.innerWidth < 600) {
    return { lato: 52, sporgenza: 32 };
  }
  return { lato: 76, sporgenza: 48 };
}

function centroSpunta(posto, lato) {
  if (posto === "sinistra") {
    return 24 + lato / 2;
  }
  if (posto === "destra") {
    return window.innerWidth - 24 - lato / 2;
  }
  return window.innerWidth / 2;
}

// Un elemento senza niente da leggere: la pagina, le sezioni e gli spazi tra le schede. Il resto è contenuto.
function soloFondo(elemento) {
  if (elemento === document.documentElement || elemento === document.body) {
    return true;
  }
  const nome = elemento.tagName;
  if (nome === "MAIN" || nome === "SECTION" || nome === "OL") {
    return true;
  }
  const classi = elemento.classList;
  return classi.contains("problemi") || classi.contains("griglia-tre") || classi.contains("griglia-due");
}

// true se nel punto dove spunterebbe (con un po' di margine) c'è solo il fondo: si guarda in 15 punti.
function postoLibero(posto) {
  const misure = misureSpunta();
  const centro = centroSpunta(posto, misure.lato);
  const alto = window.innerHeight - misure.sporgenza - 6;
  const basso = window.innerHeight - 1;
  const sinistra = Math.max(1, centro - misure.lato / 2 - 8);
  const destra = Math.min(window.innerWidth - 1, centro + misure.lato / 2 + 8);
  for (let colonna = 0; colonna <= 4; colonna++) {
    for (let riga = 0; riga <= 2; riga++) {
      const x = sinistra + ((destra - sinistra) * colonna) / 4;
      const y = alto + ((basso - alto) * riga) / 2;
      // il primo elemento sotto il punto che non è la mascotte
      let primo = null;
      for (const elemento of document.elementsFromPoint(x, y)) {
        if (!spunta.contains(elemento)) {
          primo = elemento;
          break;
        }
      }
      if (primo !== null && !soloFondo(primo)) {
        return false;
      }
    }
  }
  return true;
}

function classeDiBase() {
  return "spunta spunta-basso spunta-" + postoSpunta;
}

function programmaSpunta(millisecondi) {
  clearTimeout(timerSpunta);
  timerSpunta = setTimeout(scegliPosto, millisecondi);
}

// Sceglie un posto libero diverso dall'ultimo e ci si mette, ancora nascosta; se non ce n'è, riprova più tardi.
function scegliPosto() {
  const liberi = [];
  for (const posto of POSTI_SPUNTA) {
    // sul telefono niente centro: solo gli angoli
    const permesso = window.innerWidth >= 600 || posto !== "centro";
    if (posto !== postoSpunta && permesso && postoLibero(posto)) {
      liberi.push(posto);
    }
  }
  if (liberi.length === 0) {
    programmaSpunta(aCasoTra(OGNI_DA, OGNI_A));
    return;
  }
  postoSpunta = liberi[Math.floor(Math.random() * liberi.length)];
  const misure = misureSpunta();
  spunta.style.left = centroSpunta(postoSpunta, misure.lato) - misure.lato / 2 + "px";
  spunta.style.width = misure.lato + "px";
  spunta.style.height = misure.lato + "px";
  spunta.style.setProperty("--sporgenza", misure.sporgenza + "px");
  spunta.className = classeDiBase();
  // un attimo per spostarsi nel posto nuovo senza farsi vedere, poi esce
  timerSpunta = setTimeout(esce, 60);
}

function esce() {
  spunta.classList.add("fuori");
  fuoriSpunta = true;
  timerSpunta = setTimeout(emoziona, MILLISECONDI_USCITA);
}

function emoziona() {
  const emozione = EMOZIONI_SPUNTA[Math.floor(Math.random() * EMOZIONI_SPUNTA.length)];
  spunta.classList.add("fa-" + emozione);
  timerSpunta = setTimeout(rientra, MILLISECONDI_EMOZIONE);
}

// L'emozione resta mentre rientra; la toglie scegliPosto() alla prossima uscita.
function rientra() {
  spunta.classList.remove("fuori");
  fuoriSpunta = false;
  programmaSpunta(aCasoTra(OGNI_DA, OGNI_A));
}

// Toccata: fa la faccia stupita e un attimo dopo scappa in fretta.
function tocca() {
  if (!fuoriSpunta) {
    return;
  }
  clearTimeout(timerSpunta);
  spunta.className = classeDiBase() + " fuori fa-stupore";
  timerSpunta = setTimeout(scappaVia, 300);
}

function scappaVia() {
  spunta.classList.add("scappa");
  rientra();
}

// Scheda nascosta: rientra e si ferma; tornati sulla scheda riparte da capo.
function cambioScheda() {
  if (document.hidden) {
    clearTimeout(timerSpunta);
    spunta.classList.remove("fuori");
    fuoriSpunta = false;
  } else {
    programmaSpunta(aCasoTra(PRIMA_VOLTA_DA, PRIMA_VOLTA_A));
  }
}

function smettiDiGuardare() {
  spunta.classList.remove("guarda-giu");
  spunta.classList.remove("guarda-su");
}

// Scorrendo guarda nel verso dello scorrimento; se sotto di lei arriva del contenuto, rientra subito.
function scorre() {
  const y = window.scrollY;
  smettiDiGuardare();
  if (y > ultimaY) {
    spunta.classList.add("guarda-giu");
  }
  if (y < ultimaY) {
    spunta.classList.add("guarda-su");
  }
  ultimaY = y;
  clearTimeout(timerSguardo);
  timerSguardo = setTimeout(smettiDiGuardare, 450);
  if (fuoriSpunta && !postoLibero(postoSpunta)) {
    clearTimeout(timerSpunta);
    rientra();
  }
}

if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
  spunta = document.createElement("div");
  spunta.className = "spunta spunta-basso";
  spunta.setAttribute("aria-hidden", "true");
  spunta.innerHTML = DISEGNO_SPUNTA;
  document.body.appendChild(spunta);
  spunta.querySelector(".spunta-corpo").addEventListener("click", tocca);
  document.addEventListener("visibilitychange", cambioScheda);
  window.addEventListener("scroll", scorre, { passive: true });
  programmaSpunta(aCasoTra(PRIMA_VOLTA_DA, PRIMA_VOLTA_A));
}
