// La mascotte di SAGE (Marco, 04/12): la campanella di argilla color burro, in 2D (SVG). Disegno, stile e
// comportamento vengono dalla pagina dei loghi scelta da Marco (funzioni campanella, faccia, filtroArgilla).
// - "bene": non sta mai ferma, ogni 2,2-6 s fa un'azione a caso (mai la stessa due volte di fila) e sbatte le ciglia.
// - "acqua" e "dose": preoccupata, guarda il fumetto e ogni pochi secondi suona per richiamare.
// - "notte" e "avviso": solo il CSS (dorme; suona forte con le onde rosse).
// - Toccata salta di gioia. Con "riduci movimento" sta ferma; con la scheda nascosta il motore si ferma.
// Gli occhi restano nitidi: i filtri SVG stanno solo sul corpo, sulle parti e sull'ombra a terra, mai sulla faccia.
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import "../stile/mascotte.css";

export type StatoMascotte = "bene" | "acqua" | "dose" | "notte" | "avviso";

const BURRO_CORPO = "#ffd98a";
const BURRO_PARTI = "#f0bb58";
const BURRO_ONDE = "#e8a93a";
const NERO = "#1d2738";
const CAMPANA =
  "M100 46 C128 46 142 68 144 96 C146 124 150 142 164 156 C168 160 166 166 160 166 H40 C34 166 32 160 36 156 " +
  "C50 142 54 124 56 96 C58 68 72 46 100 46 Z";

// Le azioni a caso quando va tutto bene: ognuna mette la classe "fa-<nome>" per la sua durata (ms). Il peso dice
// quanto spesso esce.
type Azione = {
  nome: string;
  durata: number;
  peso: number;
};

const AZIONI: Azione[] = [
  { nome: "din", durata: 1700, peso: 3 },
  { nome: "saltello", durata: 900, peso: 3 },
  { nome: "guarda", durata: 2600, peso: 3 },
  { nome: "saggia", durata: 3200, peso: 2 },
  { nome: "sorriso", durata: 1800, peso: 2 },
  { nome: "occhiolino", durata: 800, peso: 2 },
  { nome: "canticchia", durata: 2800, peso: 2 },
  { nome: "giravolta", durata: 1100, peso: 1 },
  { nome: "ballo", durata: 2400, peso: 1 },
  { nome: "sbadiglio", durata: 2200, peso: 1 },
  { nome: "stupore", durata: 1800, peso: 1 },
];

// Con acqua poca o una dose da prendere suona per ricordare
const RICHIAMO: Azione = { nome: "din", durata: 1700, peso: 0 };

// Un'azione a caso secondo i pesi, mai quella appena fatta.
function scegliAzione(ultima: string): Azione {
  let totale = 0;
  for (const azione of AZIONI) {
    if (azione.nome !== ultima) {
      totale = totale + azione.peso;
    }
  }
  let resto = Math.random() * totale;
  for (const azione of AZIONI) {
    if (azione.nome === ultima) {
      continue;
    }
    resto = resto - azione.peso;
    if (resto <= 0) {
      return azione;
    }
  }
  return AZIONI[0];
}

function attesaACaso(minimo: number, massimo: number): number {
  return minimo + Math.random() * (massimo - minimo);
}

// Argilla piatta: colore pieno, solo un filo di luce dentro il bordo in alto e di ombra dentro il bordo in basso.
function FiltroArgilla({ id, passo }: { id: string; passo: number }) {
  return (
    <filter id={id} x="-10%" y="-10%" width="120%" height="120%">
      <feOffset in="SourceAlpha" dx={-passo} dy={-passo * 1.3} result="su" />
      <feGaussianBlur in="su" stdDeviation={passo * 0.8} result="su-sfumato" />
      <feComposite in="SourceAlpha" in2="su-sfumato" operator="out" result="bordo-basso" />
      <feFlood floodColor="#7a4a00" floodOpacity={0.2} />
      <feComposite in2="bordo-basso" operator="in" result="ombra" />
      <feOffset in="SourceAlpha" dx={passo} dy={passo * 1.3} result="giu" />
      <feGaussianBlur in="giu" stdDeviation={passo * 0.8} result="giu-sfumato" />
      <feComposite in="SourceAlpha" in2="giu-sfumato" operator="out" result="bordo-alto" />
      <feFlood floodColor="#ffffff" floodOpacity={0.65} />
      <feComposite in2="bordo-alto" operator="in" result="luce" />
      <feMerge>
        <feMergeNode in="SourceGraphic" />
        <feMergeNode in="ombra" />
        <feMergeNode in="luce" />
      </feMerge>
    </filter>
  );
}

// La faccia: due puntini con tutte le varianti (saggio, chiuso, felice), le sopracciglia e quattro bocche. Il CSS
// mostra quella giusta per lo stato e per l'azione.
function Faccia() {
  const occhi = [
    { lato: "sx", x: 91 },
    { lato: "dx", x: 121 },
  ];
  const y = 110;
  const aperti: ReactNode[] = [];
  const chiusi: ReactNode[] = [];
  const felici: ReactNode[] = [];
  for (const o of occhi) {
    const palpebra = "M" + (o.x - 7) + " " + (y - 1) + " A7 7.5 0 0 0 " + (o.x + 7) + " " + (y - 1) + " Z";
    const ciglio = "M" + (o.x - 8) + " " + (y - 1.5) + " H" + (o.x + 8);
    aperti.push(
      <g key={o.lato} className={"occhio occhio-" + o.lato}>
        <circle className="puntino" cx={o.x} cy={y} r={6} />
        <g className="saggio">
          <path d={palpebra} />
          <path d={ciglio} stroke={NERO} strokeWidth={3} strokeLinecap="round" />
        </g>
      </g>,
    );
    const chiuso = "M" + (o.x - 6.5) + " " + y + " Q" + o.x + " " + (y + 5) + " " + (o.x + 6.5) + " " + y;
    chiusi.push(<path key={o.lato} className={"chiuso chiuso-" + o.lato} d={chiuso} />);
    const felice = "M" + (o.x - 6.5) + " " + (y + 2) + " Q" + o.x + " " + (y - 6) + " " + (o.x + 6.5) + " " + (y + 2);
    felici.push(<path key={o.lato} className="felice" d={felice} />);
  }
  return (
    <>
      <g fill={NERO}>
        <g className="pupille">{aperti}</g>
      </g>
      <g fill="none" stroke={NERO} strokeWidth={3.2} strokeLinecap="round">
        {chiusi}
        <g className="felice-occhi">{felici}</g>
        <path className="sopracciglia" d="M83 100 L97 96 M129 100 L115 96" />
        <path className="bocca-sorriso" d="M100.5 123 Q106 128 111.5 123" />
      </g>
      <ellipse className="bocca-o" cx={106} cy={126} rx={3.2} ry={3.8} fill={NERO} />
      <ellipse className="bocca-sbadiglio" cx={106} cy={128} rx={5.5} ry={7.5} fill={NERO} />
      <circle className="bocca-fischio" cx={110} cy={125} r={2.6} fill={NERO} />
    </>
  );
}

export default function Mascotte({ stato }: { stato: StatoMascotte }) {
  // Gli id dei filtri sono unici per ogni mascotte nella pagina (useId), senza i caratteri che url(#...) non vuole
  const id = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const [azione, setAzione] = useState("");
  const [batte, setBatte] = useState(false);
  const [gioia, setGioia] = useState(false);
  const timerGioia = useRef(0);

  // Il motore delle azioni a caso e del battito di ciglia, con i timer puliti a ogni cambio di stato e alla fine
  useEffect(() => {
    if (stato === "avviso" || stato === "notte") {
      return;
    }
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }
    let timerGiro = 0;
    let timerAzione = 0;
    let timerBattito = 0;
    let timerCiglia = 0;
    let inCorso = false;
    let ultima = "";

    function fineAzione() {
      inCorso = false;
      setAzione("");
    }

    function esegui(scelta: Azione) {
      inCorso = true;
      setAzione(scelta.nome);
      timerAzione = window.setTimeout(fineAzione, scelta.durata);
    }

    function unGiro() {
      if (!inCorso) {
        if (stato === "bene") {
          const scelta = scegliAzione(ultima);
          ultima = scelta.nome;
          esegui(scelta);
        } else {
          esegui(RICHIAMO);
        }
      }
      giro();
    }

    function giro() {
      timerGiro = window.setTimeout(unGiro, attesaACaso(2200, 6000));
    }

    function riapri() {
      setBatte(false);
    }

    function unBattito() {
      setBatte(true);
      timerCiglia = window.setTimeout(riapri, 200);
      battito();
    }

    function battito() {
      timerBattito = window.setTimeout(unBattito, attesaACaso(1800, 6000));
    }

    function ferma() {
      window.clearTimeout(timerGiro);
      window.clearTimeout(timerAzione);
      window.clearTimeout(timerBattito);
      window.clearTimeout(timerCiglia);
      inCorso = false;
      setAzione("");
      setBatte(false);
    }

    // Con la scheda nascosta si ferma; quando torna visibile riparte da capo
    function cambiaVisibilita() {
      ferma();
      if (document.visibilityState === "visible") {
        giro();
        battito();
      }
    }

    if (document.visibilityState === "visible") {
      giro();
      battito();
    }
    document.addEventListener("visibilitychange", cambiaVisibilita);
    return () => {
      document.removeEventListener("visibilitychange", cambiaVisibilita);
      ferma();
    };
  }, [stato]);

  useEffect(() => {
    return () => window.clearTimeout(timerGioia.current);
  }, []);

  function fineGioia() {
    setGioia(false);
  }

  // Toccata salta di gioia (due salti); un tocco mentre salta non fa niente
  function tocca() {
    if (gioia) {
      return;
    }
    setGioia(true);
    timerGioia.current = window.setTimeout(fineGioia, 1500);
  }

  let classe = "mascotte";
  if (azione !== "") {
    classe = classe + " fa-" + azione;
  }
  if (batte) {
    classe = classe + " batte";
  }
  if (gioia) {
    classe = classe + " gioia";
  }

  return (
    <button type="button" className="mascotte-pulsante" aria-label="SAGE bell: tap to make it jump" onClick={tocca}>
      <svg className={classe} data-stato={stato} viewBox="0 0 200 200" aria-hidden="true">
        <defs>
          <FiltroArgilla id={"argilla" + id} passo={3.5} />
          <FiltroArgilla id={"argilla-parti" + id} passo={1.8} />
          <filter id={"sfuma" + id} x="-30%" y="-100%" width="160%" height="300%">
            <feGaussianBlur stdDeviation={3} />
          </filter>
          <radialGradient id={"rosso" + id}>
            <stop offset={0} stopColor="#ff6b6b" stopOpacity={0.45} />
            <stop offset={1} stopColor="#ff6b6b" stopOpacity={0} />
          </radialGradient>
        </defs>
        <circle className="alone" cx={100} cy={110} r={88} fill={"url(#rosso" + id + ")"} />
        <ellipse
          className="ombra-terra"
          cx={100}
          cy={188}
          rx={56}
          ry={7}
          fill="#0b1b3a"
          opacity={0.12}
          filter={"url(#sfuma" + id + ")"}
        />
        <g className="onde" fill="none" stroke={BURRO_ONDE} strokeWidth={4} strokeLinecap="round">
          <path d="M28 92 Q20 104 28 116" />
          <path d="M15 85 Q4 104 15 123" />
          <path d="M172 92 Q180 104 172 116" />
          <path d="M185 85 Q196 104 185 123" />
        </g>
        <g className="corpo-wrap">
          <g className="corpo">
            <g className="dondola">
              <g className="batacchio">
                <circle cx={100} cy={172} r={11} fill={BURRO_PARTI} filter={"url(#argilla-parti" + id + ")"} />
              </g>
              <circle cx={100} cy={40} r={9} fill={BURRO_PARTI} filter={"url(#argilla-parti" + id + ")"} />
              <path d={CAMPANA} fill={BURRO_CORPO} filter={"url(#argilla" + id + ")"} />
              <Faccia />
            </g>
          </g>
        </g>
        <g className="nota" fill={BURRO_ONDE}>
          <ellipse cx={156} cy={74} rx={5} ry={4} transform="rotate(-20 156 74)" />
          <path
            d="M160 73 V56 Q166 57 168 63"
            fill="none"
            stroke={BURRO_ONDE}
            strokeWidth={2.6}
            strokeLinecap="round"
          />
        </g>
        <g className="nota nota-2" fill={BURRO_ONDE}>
          <ellipse cx={170} cy={92} rx={4} ry={3.2} transform="rotate(-20 170 92)" />
          <path d="M173.5 91 V78" fill="none" stroke={BURRO_ONDE} strokeWidth={2.2} strokeLinecap="round" />
        </g>
        <path
          className="scintilla"
          d="M156 40 Q158 48 166 50 Q158 52 156 60 Q154 52 146 50 Q154 48 156 40 Z"
          fill={BURRO_ONDE}
        />
        <g className="fumetto fumetto-acqua">
          <circle cx={160} cy={38} r={18} fill="#ffffff" />
          <circle cx={145} cy={57} r={4.5} fill="#ffffff" />
          <path d="M160 27 C164 33 168 37 168 41.5 A8 8 0 0 1 152 41.5 C152 37 156 33 160 27 Z" fill="#3d8ff5" />
        </g>
        <g className="fumetto fumetto-dose">
          <circle cx={160} cy={38} r={18} fill="#ffffff" />
          <circle cx={145} cy={57} r={4.5} fill="#ffffff" />
          <g transform="rotate(-35 160 38)">
            <rect x={149} y={33} width={22} height={10} rx={5} fill="#ffffff" stroke="#8b7cf6" strokeWidth={2} />
            <path d="M160 33 h6 a5 5 0 0 1 0 10 h-6 z" fill="#8b7cf6" />
          </g>
        </g>
        <g className="avviso">
          <circle cx={160} cy={38} r={16} fill="#ff5a5f" />
          <rect x={157.6} y={28} width={4.8} height={13} rx={2.4} fill="#ffffff" />
          <circle cx={160} cy={46} r={2.6} fill="#ffffff" />
        </g>
        <g className="zzz">
          <text x={150} y={52} fontSize={17}>
            z
          </text>
          <text className="z-piccola" x={164} y={36} fontSize={12}>
            z
          </text>
        </g>
      </svg>
    </button>
  );
}
