// La pizza di Food (Marco, 03/12 sera): una pizza intera di 6 spicchi che finisce man mano che durante il giorno
// si mangia. Ogni pasto vale 2 spicchi (3 pasti al giorno): "tutto" ne toglie 2, "metà" 1, "meno di metà" mezzo
// (uno spicchio morso), "niente" nessuno. Contano i pasti visti dalle telecamere e quelli segnati a mano. Un pasto
// con la quantità non misurata non toglie niente: la pizza mostra solo quello che si sa.
// Quando uno spicchio se ne va c'è una piccola animazione (niente con "riduci movimento").
// Il disegno (Marco, 04/12: "sembra fatta con l'intelligenza artificiale") è nello stile della campanella: argilla
// piatta, colori pieni senza sfumature, solo il filo di luce e d'ombra sul bordo (FiltroArgilla). Forme fatte a mano:
// la crosta ondulata e più spessa in qualche punto, il pomodoro che non arriva uguale dappertutto, la mozzarella a
// chiazze, salami un po' diversi tra loro, foglie di basilico con la nervatura. Poche cose; il piatto è semplice.
import { useId, useState, type CSSProperties } from "react";
import type { QuantoMangiatoAMano } from "../inserimenti";
import FiltroArgilla from "./FiltroArgilla";

const SPICCHI = 6;
const PIATTO = 104;
// Lo spicchio morso tiene solo la parte vicino al centro.
const MORSO = 50;
// Ogni spicchio è spostato un poco verso fuori: tra uno spicchio e l'altro resta il taglio, largo uguale fino al centro
const TAGLIO = 2.4;

const COLORE_PIATTO = "#f5efe7";
const COLORE_FONDO_PIATTO = "#ece3d8";
const COLORE_CROSTA = "#eebb73";
const COLORE_POMODORO = "#dc5a37";
const COLORE_MOZZARELLA = "#fdf2d6";
const COLORE_SALAME = "#a3302c";
const COLORE_BASILICO = "#4d9a46";
const COLORE_NERVATURA = "#9fd08e";

// Le forme fatte a mano: quanto si allarga o si stringe una chiazza (o un salame) in 8 direzioni intorno al centro.
// Chiazze sciolte: si allargano e si stringono piano, senza punte
const FORME_MOZZARELLA = [
  [1.12, 1.05, 0.92, 0.84, 0.9, 1.06, 1.2, 1.14, 0.98, 0.9],
  [0.86, 0.96, 1.14, 1.22, 1.08, 0.9, 0.8, 0.88, 1.02, 0.94],
  [1.2, 1.1, 0.94, 0.88, 0.98, 1.1, 1.0, 0.84, 0.86, 1.04],
];
// I salami quasi tondi, un poco ovali o schiacciati da una parte
const FORME_SALAME = [
  [1.06, 1, 0.95, 0.92, 0.96, 1.03, 1.07, 1.02],
  [0.94, 1.02, 1.08, 1.03, 0.97, 0.93, 1, 1.05],
  [1, 1.07, 1.01, 0.94, 1.03, 1.06, 0.96, 0.92],
];

// Dove stanno le cose in ogni spicchio: distanza dal centro, angolo rispetto al mezzo dello spicchio (gradi),
// misura, forma (indice in FORME_...) e rotazione. Scelte a mano, diverse da spicchio a spicchio.
type Pezzo = {
  raggio: number;
  angolo: number;
  misura: number;
  forma: number;
  rotazione: number;
};

const MOZZARELLE: Pezzo[][] = [
  [
    { raggio: 40, angolo: -12, misura: 15, forma: 0, rotazione: 10 },
    { raggio: 66, angolo: 14, misura: 11, forma: 2, rotazione: 70 },
  ],
  [
    { raggio: 52, angolo: 4, misura: 16, forma: 1, rotazione: -30 },
    { raggio: 22, angolo: -20, misura: 10, forma: 2, rotazione: 40 },
  ],
  [
    { raggio: 34, angolo: 16, misura: 13, forma: 2, rotazione: 120 },
    { raggio: 62, angolo: -10, misura: 14, forma: 0, rotazione: -60 },
  ],
  [{ raggio: 46, angolo: -4, misura: 18, forma: 1, rotazione: 15 }],
  [
    { raggio: 28, angolo: 10, misura: 12, forma: 0, rotazione: 200 },
    { raggio: 60, angolo: 8, misura: 15, forma: 2, rotazione: 30 },
  ],
  [
    { raggio: 44, angolo: -16, misura: 14, forma: 1, rotazione: 90 },
    { raggio: 68, angolo: 12, misura: 9, forma: 0, rotazione: -20 },
  ],
];

const SALAMI: Pezzo[][] = [
  [
    { raggio: 56, angolo: -6, misura: 9.5, forma: 0, rotazione: 0 },
    { raggio: 26, angolo: 12, misura: 7.5, forma: 1, rotazione: 30 },
  ],
  [{ raggio: 38, angolo: 12, misura: 9, forma: 2, rotazione: 60 }],
  [
    { raggio: 64, angolo: 4, misura: 8.5, forma: 1, rotazione: 110 },
    { raggio: 30, angolo: -14, misura: 9.8, forma: 0, rotazione: 200 },
  ],
  [{ raggio: 62, angolo: 12, misura: 10, forma: 0, rotazione: 45 }],
  [
    { raggio: 46, angolo: -14, misura: 8.8, forma: 2, rotazione: 15 },
    { raggio: 70, angolo: 16, misura: 7.8, forma: 1, rotazione: 80 },
  ],
  [{ raggio: 32, angolo: 6, misura: 9.4, forma: 2, rotazione: 160 }],
];

// Una foglia di basilico ogni due spicchi (null: niente foglia). La misura è la lunghezza della foglia.
const BASILICI: (Pezzo | null)[] = [
  { raggio: 70, angolo: 18, misura: 1, forma: 0, rotazione: 40 },
  null,
  { raggio: 50, angolo: -2, misura: 0.9, forma: 0, rotazione: -70 },
  null,
  { raggio: 36, angolo: -12, misura: 1.05, forma: 0, rotazione: 150 },
  null,
];

type Proprieta = {
  // Quanto ha mangiato a ogni pasto del giorno (null: quantità non misurata).
  quanti: (QuantoMangiatoAMano | null)[];
};

// Mezzi spicchi mangiati in un pasto.
function mezziSpicchi(quanto: QuantoMangiatoAMano | null): number {
  if (quanto === "tutto") {
    return 4;
  }
  if (quanto === "meta") {
    return 2;
  }
  if (quanto === "meno_di_meta") {
    return 1;
  }
  return 0;
}

function mezziSpicchiMangiati(quanti: (QuantoMangiatoAMano | null)[]): number {
  let mezzi = 0;
  for (const quanto of quanti) {
    mezzi = mezzi + mezziSpicchi(quanto);
  }
  return Math.min(mezzi, SPICCHI * 2);
}

// Com'è lo spicchio numero "i" quando sono stati mangiati "mezzi" mezzi spicchi (si parte dall'alto, in senso orario).
function statoSpicchio(i: number, mezzi: number): "intero" | "morso" | "via" {
  if (mezzi >= 2 * i + 2) {
    return "via";
  }
  if (mezzi === 2 * i + 1) {
    return "morso";
  }
  return "intero";
}

// Un punto a "raggio" dal centro, all'angolo in gradi (0 = destra, -90 = in alto).
function punto(raggio: number, gradi: number): { x: number; y: number } {
  const radianti = (gradi * Math.PI) / 180;
  return { x: raggio * Math.cos(radianti), y: raggio * Math.sin(radianti) };
}

// Il bordo fuori della crosta: un cerchio un poco ondulato, come una pizza stesa a mano.
function raggioCrosta(gradi: number): number {
  const t = (gradi * Math.PI) / 180;
  return 88 + 2.2 * Math.sin(3 * t + 0.7) + 1.4 * Math.sin(7 * t + 2.1) + 0.9 * Math.sin(11 * t + 0.3);
}

// Dove finisce il pomodoro: la crosta resta più spessa in qualche punto e più sottile in altri.
function raggioPomodoro(gradi: number): number {
  const t = (gradi * Math.PI) / 180;
  return 76 + 2.8 * Math.sin(4 * t + 1.3) + 1.6 * Math.sin(9 * t + 0.4);
}

// Lo spicchio dal centro fino al bordo (della crosta o del pomodoro), con il bordo disegnato ogni 2 gradi.
function fetta(da: number, a: number, quale: "crosta" | "pomodoro"): string {
  let percorso = "M 0 0";
  for (let gradi = da; gradi <= a + 0.01; gradi = gradi + 2) {
    let raggio = raggioCrosta(gradi);
    if (quale === "pomodoro") {
      raggio = raggioPomodoro(gradi);
    }
    const p = punto(raggio, gradi);
    percorso = percorso + " L " + p.x.toFixed(2) + " " + p.y.toFixed(2);
  }
  return percorso + " Z";
}

// Una chiazza morbida intorno a (cx, cy): 8 punti a distanze diverse, uniti da curve che passano a metà tra l'uno e
// l'altro, così il bordo è tondo ma irregolare.
function chiazza(cx: number, cy: number, misura: number, forma: number[], rotazione: number): string {
  const punti: { x: number; y: number }[] = [];
  for (let k = 0; k < forma.length; k++) {
    const p = punto(misura * forma[k], rotazione + k * (360 / forma.length));
    punti.push({ x: cx + p.x, y: cy + p.y });
  }
  const ultimo = punti[punti.length - 1];
  let percorso = "M " + ((ultimo.x + punti[0].x) / 2).toFixed(2) + " " + ((ultimo.y + punti[0].y) / 2).toFixed(2);
  for (let k = 0; k < punti.length; k++) {
    const qui = punti[k];
    const dopo = punti[(k + 1) % punti.length];
    const mezzoX = (qui.x + dopo.x) / 2;
    const mezzoY = (qui.y + dopo.y) / 2;
    percorso = percorso + " Q " + qui.x.toFixed(2) + " " + qui.y.toFixed(2) + " " + mezzoX.toFixed(2) + " ";
    percorso = percorso + mezzoY.toFixed(2);
  }
  return percorso + " Z";
}

// Una foglia di basilico vera, lunga 22 e un po' storta, con la nervatura in mezzo e due venature per lato.
function Basilico({
  x,
  y,
  misura,
  rotazione,
  filtro,
}: {
  x: number;
  y: number;
  misura: number;
  rotazione: number;
  filtro: string;
}) {
  const posto = "translate(" + x.toFixed(2) + " " + y.toFixed(2) + ") rotate(" + rotazione + ") scale(" + misura + ")";
  return (
    <g transform={posto}>
      <path
        d="M -11 0 C -6 -7.5 4 -8 11 -0.5 C 4 6 -5 6.5 -11 0 Z"
        fill={COLORE_BASILICO}
        filter={"url(#" + filtro + ")"}
      />
      <g fill="none" stroke={COLORE_NERVATURA} strokeWidth={1.1} strokeLinecap="round">
        <path d="M -10 0 Q 0 -1 9.5 -0.6" />
        <path d="M -4 -0.6 Q -2 -3.4 0 -4.6 M 2.5 -0.8 Q 4.5 -3 6 -3.8" />
        <path d="M -3 -0.4 Q -1 2.6 1 3.8 M 3.5 -0.7 Q 5.5 1.6 7 2.6" />
      </g>
    </g>
  );
}

// Il disegno di uno spicchio intero: crosta, pomodoro, mozzarella a chiazze, salame e qualche foglia di basilico.
// "id" è il prefisso degli id dei filtri e dei ritagli di questa pizza.
function Spicchio({ i, id }: { i: number; id: string }) {
  const da = -90 + i * (360 / SPICCHI);
  const a = da + 360 / SPICCHI;
  const mezzo = (da + a) / 2;
  const spostato = punto(TAGLIO, mezzo);
  const pomodoro = fetta(da, a, "pomodoro");
  const ritaglio = id + "-ritaglio-" + i;

  const condimenti = [];
  for (let k = 0; k < MOZZARELLE[i].length; k++) {
    const pezzo = MOZZARELLE[i][k];
    const centro = punto(pezzo.raggio, mezzo + pezzo.angolo);
    const forma = FORME_MOZZARELLA[pezzo.forma];
    condimenti.push(
      <path
        key={"mozzarella-" + k}
        d={chiazza(centro.x, centro.y, pezzo.misura, forma, pezzo.rotazione)}
        fill={COLORE_MOZZARELLA}
        filter={"url(#" + id + "-mozzarella)"}
      />,
    );
  }
  for (let k = 0; k < SALAMI[i].length; k++) {
    const pezzo = SALAMI[i][k];
    const centro = punto(pezzo.raggio, mezzo + pezzo.angolo);
    const forma = FORME_SALAME[pezzo.forma];
    condimenti.push(
      <path
        key={"salame-" + k}
        d={chiazza(centro.x, centro.y, pezzo.misura, forma, pezzo.rotazione)}
        fill={COLORE_SALAME}
        filter={"url(#" + id + "-salame)"}
      />,
    );
  }
  const foglia = BASILICI[i];
  if (foglia !== null) {
    const centro = punto(foglia.raggio, mezzo + foglia.angolo);
    condimenti.push(
      <Basilico
        key="basilico"
        x={centro.x}
        y={centro.y}
        misura={foglia.misura}
        rotazione={foglia.rotazione}
        filtro={id + "-basilico"}
      />,
    );
  }

  return (
    <g transform={"translate(" + spostato.x.toFixed(2) + " " + spostato.y.toFixed(2) + ")"}>
      <clipPath id={ritaglio}>
        <path d={pomodoro} />
      </clipPath>
      <path d={fetta(da, a, "crosta")} fill={COLORE_CROSTA} filter={"url(#" + id + "-crosta)"} />
      <path d={pomodoro} fill={COLORE_POMODORO} filter={"url(#" + id + "-pomodoro)"} />
      <g clipPath={"url(#" + ritaglio + ")"}>{condimenti}</g>
    </g>
  );
}

// La direzione in cui se ne va uno spicchio: verso fuori, lungo il suo angolo di mezzo.
function direzione(i: number): CSSProperties {
  const mezzo = -90 + i * (360 / SPICCHI) + 180 / SPICCHI;
  const verso = punto(22, mezzo);
  const stile: Record<string, string> = { "--dx": verso.x + "px", "--dy": verso.y + "px" };
  return stile;
}

// La maschera del morso: tiene il cerchio vicino al centro, con tre morsi tondi sul bordo.
function MascheraMorso({ i, id }: { i: number; id: string }) {
  const mezzo = -90 + i * (360 / SPICCHI) + 180 / SPICCHI;
  const morsi = [punto(MORSO + 2, mezzo - 17), punto(MORSO + 5, mezzo), punto(MORSO + 2, mezzo + 17)];
  const cerchi = [];
  for (let k = 0; k < morsi.length; k++) {
    cerchi.push(<circle key={k} cx={morsi[k].x} cy={morsi[k].y} r="10" fill="black" />);
  }
  return (
    <mask id={id + "-morso-" + i}>
      <circle r={MORSO} fill="white" />
      {cerchi}
    </mask>
  );
}

export default function Pizza({ quanti }: Proprieta) {
  // Gli id dei filtri, dei ritagli e delle maschere sono unici per ogni pizza nella pagina
  const id = "pizza" + useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const mezzi = mezziSpicchiMangiati(quanti);
  // Quanti mezzi spicchi c'erano prima dell'ultimo cambiamento: gli spicchi appena mangiati si disegnano ancora,
  // mentre se ne vanno con l'animazione. È il modo di React per ricordare il valore precedente (si aggiorna durante
  // il disegno, quando "mezzi" cambia).
  const [ultimi, setUltimi] = useState(mezzi);
  const [prima, setPrima] = useState(mezzi);
  if (mezzi !== ultimi) {
    setPrima(ultimi);
    setUltimi(mezzi);
  }

  const disegni = [];
  for (let i = 0; i < SPICCHI; i++) {
    const adesso = statoSpicchio(i, mezzi);
    const stavaCosi = statoSpicchio(i, prima);
    if (adesso === "intero") {
      disegni.push(<Spicchio key={"intero-" + i} i={i} id={id} />);
    }
    if (adesso === "morso") {
      disegni.push(
        <g key={"morso-" + i} mask={"url(#" + id + "-morso-" + i + ")"}>
          <Spicchio i={i} id={id} />
        </g>,
      );
    }
    // Quello che se ne va (solo quando si è mangiato, non quando si toglie un pasto): lo spicchio intero (o morso) di
    // prima, che vola via verso fuori e sparisce
    if (mezzi > prima && adesso !== stavaCosi && stavaCosi !== "via") {
      let maschera: string | undefined = undefined;
      if (stavaCosi === "morso") {
        maschera = "url(#" + id + "-morso-" + i + ")";
      }
      disegni.push(
        <g key={"via-" + i + "-" + mezzi} className="spicchio-via" style={direzione(i)} mask={maschera}>
          <Spicchio i={i} id={id} />
        </g>,
      );
    }
  }

  // Per i lettori di schermo: quanti spicchi su sei, con i mezzi.
  let mangiati = String(Math.floor(mezzi / 2));
  if (mezzi % 2 === 1) {
    mangiati = mangiati + " and a half";
  }

  return (
    <svg
      className="pizza"
      viewBox="-110 -110 220 220"
      role="img"
      aria-label={"Pizza: " + mangiati + " of 6 slices eaten"}
    >
      <defs>
        <FiltroArgilla id={id + "-piatto"} passo={3.5} />
        {/* Sulle cose piccole il filo di luce è sottile, altrimenti sembrano lucide */}
        <FiltroArgilla id={id + "-crosta"} passo={2.2} />
        <FiltroArgilla id={id + "-pomodoro"} passo={1.2} />
        <FiltroArgilla id={id + "-mozzarella"} passo={1} />
        <FiltroArgilla id={id + "-salame"} passo={0.7} />
        <FiltroArgilla id={id + "-basilico"} passo={0.6} />
        {mezzi % 2 === 1 && <MascheraMorso i={Math.floor(mezzi / 2)} id={id} />}
        {prima % 2 === 1 && prima !== mezzi && <MascheraMorso i={Math.floor(prima / 2)} id={id} />}
      </defs>
      {/* Il piatto: argilla piatta, il bordo e il fondo appena più scuro dove sta la pizza */}
      <circle r={PIATTO} fill={COLORE_PIATTO} filter={"url(#" + id + "-piatto)"} />
      <circle r={94} fill={COLORE_FONDO_PIATTO} />
      {disegni}
    </svg>
  );
}
