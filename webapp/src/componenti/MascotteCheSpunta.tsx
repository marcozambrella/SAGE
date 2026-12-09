// La mascotte che spunta (Marco, 08/12): la campanella color burro, disegnata da capo e più piccola, che ogni tanto
// sbuca da un bordo della pagina, fa un'emozione e rientra. Disegni e animazioni sono nuovi e separati da quelli di
// Today (Mascotte.tsx e mascotte.css non si toccano). Sta in Struttura, su tutte le pagine tranne Today.
// - Sbuca a metà da un bordo (in alto o in basso, a sinistra, al centro o a destra), poi riappare ogni 20-60 s altrove.
// - Mai sopra il contenuto: prima di uscire controlla che in quel punto ci sia solo il fondo della pagina; se scorrendo
//   arriva del contenuto sotto di lei, rientra subito. Sta sotto la barra in basso e il foglio More.
// - Mentre la pagina scorre guarda e si sporge nel verso dello scorrimento; toccata, si spaventa e scappa.
// - Con la scheda nascosta si ferma; con "riduci movimento" non c'è.
import { useEffect, useId, useRef, useState } from "react";
import "../stile/mascotte-che-spunta.css";

type Posto = {
  nome: string;
  lato: "alto" | "basso";
  dove: "sinistra" | "centro" | "destra";
};

const POSTI: Posto[] = [
  { nome: "alto-sinistra", lato: "alto", dove: "sinistra" },
  { nome: "alto-centro", lato: "alto", dove: "centro" },
  { nome: "alto-destra", lato: "alto", dove: "destra" },
  { nome: "basso-sinistra", lato: "basso", dove: "sinistra" },
  { nome: "basso-centro", lato: "basso", dove: "centro" },
  { nome: "basso-destra", lato: "basso", dove: "destra" },
];

const EMOZIONI = ["saluta", "occhiolino", "stupore", "risata", "cuore"];

// Quanto aspetta (ms): la prima volta poco, poi tra 20 e 60 secondi.
const PRIMA_VOLTA_DA = 6000;
const PRIMA_VOLTA_A = 12000;
const OGNI_DA = 20000;
const OGNI_A = 60000;
// Quanto dura l'uscita e quanto l'emozione, prima di rientrare.
const MILLISECONDI_USCITA = 700;
const MILLISECONDI_EMOZIONE = 2200;

function aCaso(da: number, a: number): number {
  return da + Math.random() * (a - da);
}

// Un indice a caso da 0 a quanti - 1.
function indiceACaso(quanti: number): number {
  return Math.floor(Math.random() * quanti);
}

// La misura della mascotte e quanto esce dal bordo (poco più di metà: occhi e bocca), in px. Sul telefono più piccola.
function misure(): { lato: number; sporgenza: number } {
  if (window.innerWidth < 600) {
    return { lato: 52, sporgenza: 32 };
  }
  return { lato: 76, sporgenza: 48 };
}

// Il centro orizzontale della mascotte per un posto.
function centroX(posto: Posto, lato: number): number {
  if (posto.dove === "sinistra") {
    return 24 + lato / 2;
  }
  if (posto.dove === "destra") {
    return window.innerWidth - 24 - lato / 2;
  }
  return window.innerWidth / 2;
}

// Sul telefono niente centro: solo gli angoli, dove una sbirciata piccola dà meno fastidio.
function postoPermesso(posto: Posto): boolean {
  return window.innerWidth >= 600 || posto.dove !== "centro";
}

// Un elemento senza niente da leggere: la pagina, la struttura, la testata vuota o la colonna della pagina fuori dalle
// schede. Tutto il resto (schede, testi, pulsanti, la barra in basso, la striscia della demo) è contenuto.
function soloFondo(elemento: Element): boolean {
  if (elemento === document.documentElement || elemento === document.body) {
    return true;
  }
  const classi = elemento.classList;
  if (classi.contains("struttura") || classi.contains("struttura-centro") || classi.contains("contenuto")) {
    return true;
  }
  if (classi.contains("testata")) {
    return true;
  }
  const genitore = elemento.parentElement;
  return classi.contains("pila-larga") && genitore !== null && genitore.classList.contains("contenuto");
}

// true se dove spunterebbe (con un po' di margine) c'è solo il fondo: si guarda in 15 punti del rettangolo.
function postoLibero(posto: Posto, mascotte: Element | null): boolean {
  const { lato, sporgenza } = misure();
  const centro = centroX(posto, lato);
  let alto = 1;
  let basso = sporgenza + 6;
  if (posto.lato === "basso") {
    alto = window.innerHeight - sporgenza - 6;
    basso = window.innerHeight - 1;
  }
  const sinistra = Math.max(1, centro - lato / 2 - 8);
  const destra = Math.min(window.innerWidth - 1, centro + lato / 2 + 8);
  for (let colonna = 0; colonna <= 4; colonna++) {
    for (let riga = 0; riga <= 2; riga++) {
      const x = sinistra + ((destra - sinistra) * colonna) / 4;
      const y = alto + ((basso - alto) * riga) / 2;
      // Il primo elemento sotto il punto che non è la mascotte stessa
      let primo: Element | null = null;
      for (const elemento of document.elementsFromPoint(x, y)) {
        if (mascotte === null || !mascotte.contains(elemento)) {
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

export default function MascotteCheSpunta() {
  const id = useId();
  const [ridotto] = useState(window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const [posto, setPosto] = useState<Posto>(POSTI[5]);
  const [fuori, setFuori] = useState(false);
  const [scappa, setScappa] = useState(false);
  const [emozione, setEmozione] = useState("");
  const [sguardo, setSguardo] = useState("");
  const radice = useRef<HTMLDivElement>(null);
  const timer = useRef(0);
  // Copie per gli ascoltatori (scorrimento, scheda nascosta), che non vedono lo stato aggiornato
  const postoAdesso = useRef<Posto>(POSTI[5]);
  const fuoriAdesso = useRef(false);

  function programma(millisecondi: number) {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(spunta, millisecondi);
  }

  // Sceglie un posto libero diverso dall'ultimo e ci si mette, ancora nascosta; se non ce n'è, riprova più tardi.
  function spunta() {
    const liberi: Posto[] = [];
    for (const candidato of POSTI) {
      const diverso = candidato.nome !== postoAdesso.current.nome;
      if (diverso && postoPermesso(candidato) && postoLibero(candidato, radice.current)) {
        liberi.push(candidato);
      }
    }
    if (liberi.length === 0) {
      programma(aCaso(OGNI_DA, OGNI_A));
      return;
    }
    const scelto = liberi[indiceACaso(liberi.length)];
    postoAdesso.current = scelto;
    setPosto(scelto);
    setScappa(false);
    setEmozione("");
    // Un attimo per spostarsi nel posto nuovo senza farsi vedere, poi esce
    timer.current = window.setTimeout(esce, 60);
  }

  function esce() {
    setFuori(true);
    fuoriAdesso.current = true;
    timer.current = window.setTimeout(emoziona, MILLISECONDI_USCITA);
  }

  function emoziona() {
    setEmozione(EMOZIONI[indiceACaso(EMOZIONI.length)]);
    timer.current = window.setTimeout(rientra, MILLISECONDI_EMOZIONE);
  }

  // L'emozione resta mentre rientra; la toglie spunta() alla prossima uscita.
  function rientra() {
    setFuori(false);
    fuoriAdesso.current = false;
    programma(aCaso(OGNI_DA, OGNI_A));
  }

  // Toccata: fa la faccia stupita e un attimo dopo scappa in fretta.
  function tocca() {
    if (!fuoriAdesso.current) {
      return;
    }
    window.clearTimeout(timer.current);
    setEmozione("stupore");
    timer.current = window.setTimeout(scappaVia, 300);
  }

  function scappaVia() {
    setScappa(true);
    rientra();
  }

  useEffect(() => {
    if (ridotto) {
      return;
    }
    programma(aCaso(PRIMA_VOLTA_DA, PRIMA_VOLTA_A));

    // Scheda nascosta: rientra e si ferma; tornati sulla scheda riparte da capo.
    function cambioScheda() {
      if (document.hidden) {
        window.clearTimeout(timer.current);
        setFuori(false);
        fuoriAdesso.current = false;
      } else {
        programma(aCaso(PRIMA_VOLTA_DA, PRIMA_VOLTA_A));
      }
    }

    // Scorrendo guarda nel verso dello scorrimento; se sotto di lei arriva del contenuto, rientra subito.
    let ultimaY = window.scrollY;
    let fermo = 0;
    function smettiDiGuardare() {
      setSguardo("");
    }
    function scorre() {
      const y = window.scrollY;
      if (y > ultimaY) {
        setSguardo("giu");
      }
      if (y < ultimaY) {
        setSguardo("su");
      }
      ultimaY = y;
      window.clearTimeout(fermo);
      fermo = window.setTimeout(smettiDiGuardare, 450);
      if (fuoriAdesso.current && !postoLibero(postoAdesso.current, radice.current)) {
        window.clearTimeout(timer.current);
        rientra();
      }
    }

    document.addEventListener("visibilitychange", cambioScheda);
    window.addEventListener("scroll", scorre, { passive: true });
    return () => {
      window.clearTimeout(timer.current);
      window.clearTimeout(fermo);
      document.removeEventListener("visibilitychange", cambioScheda);
      window.removeEventListener("scroll", scorre);
    };
    // Una volta sola: le funzioni usano solo i riferimenti e le funzioni che cambiano lo stato, che non cambiano.
  }, [ridotto]);

  if (ridotto) {
    return null;
  }

  const { lato, sporgenza } = misure();
  const stile: Record<string, string> = {
    left: centroX(posto, lato) - lato / 2 + "px",
    width: lato + "px",
    height: lato + "px",
    "--sporgenza": sporgenza + "px",
  };
  let classe = "spunta spunta-" + posto.lato + " spunta-" + posto.dove;
  if (fuori) {
    classe = classe + " fuori";
  }
  if (scappa) {
    classe = classe + " scappa";
  }
  if (emozione !== "") {
    classe = classe + " fa-" + emozione;
  }
  if (sguardo !== "") {
    classe = classe + " guarda-" + sguardo;
  }

  const corpo = id + "-corpo";
  const luce = id + "-luce";
  return (
    <div ref={radice} className={classe} style={stile} aria-hidden="true">
      <div className="spunta-corpo" onClick={tocca}>
        <svg className="spunta-disegno" viewBox="0 0 100 100">
          <defs>
            <linearGradient id={corpo} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#ffe7b0" />
              <stop offset="0.6" stopColor="#ffd98a" />
              <stop offset="1" stopColor="#f3c46a" />
            </linearGradient>
            <radialGradient id={luce} cx="0.38" cy="0.25" r="0.5">
              <stop offset="0" stopColor="#ffffff" stopOpacity="0.75" />
              <stop offset="1" stopColor="#ffffff" stopOpacity="0" />
            </radialGradient>
          </defs>
          {/* Il braccino che saluta, dietro il corpo */}
          <g className="spunta-braccio">
            <rect x="74" y="44" width="8" height="20" rx="4" fill="#f6c86e" />
            <circle cx="78" cy="44" r="5.5" fill="#ffd98a" />
          </g>
          {/* Il cuore che sale dalla testa */}
          <path
            className="spunta-cuore"
            d="M50 14c-5-3.4-8-6-8-9a3.8 3.8 0 0 1 8-1.7 3.8 3.8 0 0 1 8 1.7c0 3-3 5.6-8 9z"
            fill="#ff8fa8"
          />
          {/* Il pomello, la campana con la luce, il batacchio */}
          <circle cx="50" cy="15" r="5.5" fill="#f3c46a" />
          <path
            d="M50 19C68 19 76 32 77 48C78 62 80 71 88 78C91 81 89 86 85 86H15C11 86 9 81 12 78C20 71 22 62 23 48C24 32 32 19 50 19Z"
            fill={"url(#" + corpo + ")"}
          />
          <path
            d="M50 19C68 19 76 32 77 48C78 62 80 71 88 78C91 81 89 86 85 86H15C11 86 9 81 12 78C20 71 22 62 23 48C24 32 32 19 50 19Z"
            fill={"url(#" + luce + ")"}
          />
          <circle cx="50" cy="91" r="5" fill="#e9b456" />
          {/* Le guance */}
          <ellipse className="spunta-guancia" cx="34" cy="58" rx="5" ry="3" fill="#ff9fb5" opacity="0.5" />
          <ellipse className="spunta-guancia" cx="66" cy="58" rx="5" ry="3" fill="#ff9fb5" opacity="0.5" />
          {/* Gli occhi aperti, con le pupille che seguono lo scorrimento */}
          <g className="spunta-occhi">
            <g className="spunta-occhio-sinistro">
              <ellipse cx="41" cy="48" rx="5" ry="6.2" fill="#1d2738" />
            </g>
            <g className="spunta-occhio-destro">
              <ellipse cx="59" cy="48" rx="5" ry="6.2" fill="#1d2738" />
            </g>
            <g className="spunta-pupille" fill="#ffffff">
              <circle cx="39.4" cy="45.6" r="1.9" />
              <circle cx="57.4" cy="45.6" r="1.9" />
            </g>
          </g>
          {/* L'occhiolino e gli occhi che ridono: archetti */}
          <g fill="none" stroke="#1d2738" strokeWidth="2.6" strokeLinecap="round">
            <path className="spunta-occhiolino" d="M54 49Q59 44 64 49" />
            <path className="spunta-ride" d="M36 49Q41 44 46 49M54 49Q59 44 64 49" />
          </g>
          {/* Le bocche: il sorriso, la "o" dello stupore, la risata */}
          <path
            className="spunta-sorriso"
            d="M45.5 57Q50 61 54.5 57"
            fill="none"
            stroke="#1d2738"
            strokeWidth="2.2"
            strokeLinecap="round"
          />
          <ellipse className="spunta-bocca-o" cx="50" cy="59" rx="3" ry="3.6" fill="#1d2738" />
          <path className="spunta-bocca-ride" d="M44 56Q50 66 56 56Z" fill="#1d2738" />
        </svg>
      </div>
    </div>
  );
}
