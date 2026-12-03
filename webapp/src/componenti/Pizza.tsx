// La pizza di Food (Marco, 03/12 sera): una pizza intera di 6 spicchi che finisce man mano che durante il giorno
// si mangia. Ogni pasto vale 2 spicchi (3 pasti al giorno): "tutto" ne toglie 2, "metà" 1, "meno di metà" mezzo
// (uno spicchio morso), "niente" nessuno. Contano i pasti visti dalle telecamere e quelli segnati a mano. Un pasto
// con la quantità non misurata non toglie niente: la pizza mostra solo quello che si sa.
// Quando uno spicchio se ne va c'è una piccola animazione (niente con "riduci movimento").
import { useState, type CSSProperties } from "react";
import type { QuantoMangiatoAMano } from "../inserimenti";

const SPICCHI = 6;
// Raggi: il bordo della pizza, il pomodoro, la mozzarella, il piatto.
const CROSTA = 88;
const POMODORO = 79;
const MOZZARELLA = 74;
const PIATTO = 104;
// Lo spicchio morso tiene solo la parte vicino al centro.
const MORSO = 50;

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

// Lo spicchio come fetta di torta, dal centro al raggio dato.
function fetta(raggio: number, da: number, a: number): string {
  const inizio = punto(raggio, da);
  const fine = punto(raggio, a);
  return (
    "M 0 0 L " + inizio.x + " " + inizio.y + " A " + raggio + " " + raggio + " 0 0 1 " + fine.x + " " + fine.y + " Z"
  );
}

// Il disegno di uno spicchio intero: crosta, pomodoro, mozzarella, due fette di salame e una foglia di basilico.
function Spicchio({ i }: { i: number }) {
  const da = -90 + i * (360 / SPICCHI);
  const a = da + 360 / SPICCHI;
  const mezzo = (da + a) / 2;
  const salame1 = punto(54, mezzo + 6);
  const salame2 = punto(28, mezzo - 10);
  const basilico = punto(66, mezzo - 16);
  return (
    <>
      <path d={fetta(CROSTA, da, a)} fill="url(#pizza-crosta)" />
      <path d={fetta(POMODORO, da + 1, a - 1)} fill="#d4502b" />
      <path d={fetta(MOZZARELLA, da + 2, a - 2)} fill="url(#pizza-mozzarella)" />
      <circle cx={salame1.x} cy={salame1.y} r="9" fill="url(#pizza-salame)" />
      <circle cx={salame2.x} cy={salame2.y} r="7" fill="url(#pizza-salame)" />
      <ellipse
        cx={basilico.x}
        cy={basilico.y}
        rx="6"
        ry="3.2"
        fill="#3f8f3a"
        transform={"rotate(" + (mezzo + 60) + " " + basilico.x + " " + basilico.y + ")"}
      />
    </>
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
function MascheraMorso({ i }: { i: number }) {
  const mezzo = -90 + i * (360 / SPICCHI) + 180 / SPICCHI;
  const morsi = [punto(MORSO + 2, mezzo - 17), punto(MORSO + 5, mezzo), punto(MORSO + 2, mezzo + 17)];
  return (
    <mask id={"pizza-morso-" + i}>
      <circle r={MORSO} fill="white" />
      {morsi.map((morso, k) => (
        <circle key={k} cx={morso.x} cy={morso.y} r="10" fill="black" />
      ))}
    </mask>
  );
}

// Due briciole dove c'era uno spicchio.
function Briciole({ i }: { i: number }) {
  const mezzo = -90 + i * (360 / SPICCHI) + 180 / SPICCHI;
  const prima = punto(60, mezzo - 8);
  const seconda = punto(38, mezzo + 9);
  return (
    <>
      <circle cx={prima.x} cy={prima.y} r="2.4" fill="#d9a35b" />
      <circle cx={seconda.x} cy={seconda.y} r="1.8" fill="#d9a35b" />
    </>
  );
}

export default function Pizza({ quanti }: Proprieta) {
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
    if (adesso === "via") {
      disegni.push(<Briciole key={"briciole-" + i} i={i} />);
    }
    if (adesso === "intero") {
      disegni.push(<Spicchio key={"intero-" + i} i={i} />);
    }
    if (adesso === "morso") {
      disegni.push(
        <g key={"morso-" + i} mask={"url(#pizza-morso-" + i + ")"}>
          <Spicchio i={i} />
        </g>,
      );
    }
    // Quello che se ne va (solo quando si è mangiato, non quando si toglie un pasto): lo spicchio intero (o morso) di
    // prima, che vola via verso fuori e sparisce
    if (mezzi > prima && adesso !== stavaCosi && stavaCosi !== "via") {
      let maschera: string | undefined = undefined;
      if (stavaCosi === "morso") {
        maschera = "url(#pizza-morso-" + i + ")";
      }
      disegni.push(
        <g key={"via-" + i + "-" + mezzi} className="spicchio-via" style={direzione(i)} mask={maschera}>
          <Spicchio i={i} />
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
        <radialGradient id="pizza-piatto" cx="35%" cy="28%" r="80%">
          <stop offset="0%" stopColor="#ffffff" />
          <stop offset="60%" stopColor="#f6f1ea" />
          <stop offset="100%" stopColor="#e4dbd0" />
        </radialGradient>
        <radialGradient id="pizza-crosta" cx="40%" cy="35%" r="75%">
          <stop offset="0%" stopColor="#f4c47c" />
          <stop offset="100%" stopColor="#c98a3e" />
        </radialGradient>
        <radialGradient id="pizza-mozzarella" cx="40%" cy="35%" r="75%">
          <stop offset="0%" stopColor="#fff3c4" />
          <stop offset="100%" stopColor="#f7c95a" />
        </radialGradient>
        <radialGradient id="pizza-salame" cx="35%" cy="30%" r="70%">
          <stop offset="0%" stopColor="#e0614d" />
          <stop offset="100%" stopColor="#a52a22" />
        </radialGradient>
        {mezzi % 2 === 1 && <MascheraMorso i={Math.floor(mezzi / 2)} />}
        {prima % 2 === 1 && prima !== mezzi && <MascheraMorso i={Math.floor(prima / 2)} />}
      </defs>
      {/* Il piatto d'argilla: corpo pieno, luce in alto a sinistra e un incavo dove sta la pizza */}
      <circle r={PIATTO} fill="url(#pizza-piatto)" />
      <circle r={CROSTA + 5} fill="#efe7dd" />
      <circle r={CROSTA + 5} fill="none" stroke="rgba(96, 82, 74, 0.12)" strokeWidth="3" />
      {disegni}
    </svg>
  );
}
