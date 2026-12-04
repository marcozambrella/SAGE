// Il bicchiere d'acqua di Water (Marco, 03/12 sera): fisica e disegno su canvas, senza librerie.
// - La superficie dell'acqua è una fila di molle collegate: ogni colonna sale e scende verso il livello e tira le
//   vicine, così una spinta diventa un'onda che corre da una parete all'altra. Sopra c'è un'onda leggera sempre accesa.
// - Il bicchiere si sposta e si inclina solo un poco, col dito o col mouse, e torna al suo posto con una molla.
//   L'acqua resta in piano mentre il vetro si inclina, e i colpi del bicchiere la fanno ondeggiare.
// - Il vetro è "Liquid Glass" (Marco, terzo giro): trasparente e spesso, senza colore. Verso i bordi fa da lente
//   (una fascia più chiara e una linea scura sottile), l'orlo è una linea di luce, sopra c'è un velo appena smerigliato
//   e i riflessi bianchi sono netti, su pareti e bocca. Il solo colore è quello dell'acqua.
// Le misure sono in px di un bicchiere largo LARGHEZZA: il componente scala il disegno alla misura vera del canvas.

// 220 px di bicchiere più 16 di margine per lato (Marco, 04/12): inclinato e spostato al massimo, il bordo della bocca
// arriva a 115 px dal centro e prima si tagliava. La forma e la fisica non cambiano.
export const LARGHEZZA = 252;
export const ALTEZZA = 290;

// La forma, con l'origine al centro della base: y negativo è verso l'alto.
const ALTO = 226;
const MEZZA_BOCCA = 68;
const MEZZO_FONDO = 52;
const PARETE = 6;
const FONDO = 18;
// Da quanto in alto si guarda il bordo: l'ellisse della bocca e del fondo.
const ELLISSE = 9;
// L'acqua al 100% dell'obiettivo arriva qui, non fino all'orlo.
const PIENO = 0.9;
// Il fondo dell'interno: metà larghezza dove la parete interna incontra il fondo spesso.
const FONDO_INTERNO = MEZZO_FONDO - PARETE + ((MEZZA_BOCCA - MEZZO_FONDO) * FONDO) / ALTO;
// Quante molle ha la superficie.
const COLONNE = 32;
// Quanto si può spostare (px) e inclinare (radianti) il bicchiere.
const SPOSTAMENTO_MASSIMO = 16;
const INCLINAZIONE_MASSIMA = 0.13;

export type Goccia = {
  x: number;
  y: number;
  vx: number;
  vy: number;
  vita: number;
};

export type StatoBicchiere = {
  // Riempimento mostrato e da raggiungere, da 0 a 1 (1 = obiettivo del giorno)
  livello: number;
  obiettivo: number;
  ultimaPercentuale: number;
  // Con "riduci movimento": niente onde, niente animazioni, il bicchiere sta fermo al suo livello
  fermo: boolean;
  // Le molle della superficie: spostamento (px, positivo verso l'alto) e velocità di ogni colonna
  altezze: number[];
  velocita: number[];
  // Il bicchiere: spostamento orizzontale e inclinazione, con le loro velocità e dove li porta il dito
  spostamento: number;
  velocitaSpostamento: number;
  inclinazione: number;
  velocitaInclinazione: number;
  trascinato: boolean;
  versoSpostamento: number;
  versoInclinazione: number;
  tempo: number;
  // La goccia che cade quando si segna una bevuta, e lo schizzo quando tocca l'acqua
  cadente: Goccia | null;
  schizzo: Goccia[];
};

export function creaStato(fermo: boolean): StatoBicchiere {
  const altezze: number[] = [];
  const velocita: number[] = [];
  for (let i = 0; i < COLONNE; i++) {
    altezze.push(0);
    velocita.push(0);
  }
  return {
    livello: 0,
    obiettivo: 0,
    ultimaPercentuale: -1,
    fermo: fermo,
    altezze: altezze,
    velocita: velocita,
    spostamento: 0,
    velocitaSpostamento: 0,
    inclinazione: 0,
    velocitaInclinazione: 0,
    trascinato: false,
    versoSpostamento: 0,
    versoInclinazione: 0,
    tempo: 0,
    cadente: null,
    schizzo: [],
  };
}

// Il nuovo totale del giorno. La prima volta il bicchiere si riempie piano da vuoto; dopo, se il totale cresce (una
// bevuta segnata), cade una goccia e il livello sale con calma.
export function nuovaPercentuale(stato: StatoBicchiere, percentuale: number) {
  const riempimento = Math.min(Math.max(percentuale / 100, 0), 1);
  if (stato.fermo) {
    stato.livello = riempimento;
  } else if (stato.ultimaPercentuale >= 0 && percentuale > stato.ultimaPercentuale) {
    stato.cadente = { x: 0, y: -ALTO - 40, vx: 0, vy: 0, vita: 1 };
  }
  stato.obiettivo = riempimento;
  stato.ultimaPercentuale = percentuale;
}

// Il dito o il mouse trascina il bicchiere di "dx" px (in misure del disegno): si sposta e si inclina, ma poco.
export function trascina(stato: StatoBicchiere, dx: number) {
  stato.trascinato = true;
  stato.versoSpostamento = Math.max(-SPOSTAMENTO_MASSIMO, Math.min(SPOSTAMENTO_MASSIMO, dx * 0.35));
  stato.versoInclinazione = Math.max(-INCLINAZIONE_MASSIMA, Math.min(INCLINAZIONE_MASSIMA, dx * 0.003));
}

export function lascia(stato: StatoBicchiere) {
  stato.trascinato = false;
}

// La y della superficie (senza onde) per il riempimento dato.
function yDelLivello(livello: number): number {
  return -FONDO - livello * PIENO * (ALTO - FONDO);
}

// La x di una colonna della superficie, da parete a parete (la bocca è la parte più larga).
function xDellaColonna(i: number): number {
  return -MEZZA_BOCCA + (2 * MEZZA_BOCCA * i) / (COLONNE - 1);
}

// L'onda leggera sempre accesa: due sinusoidi lente, più piccole quando c'è poca acqua.
function ondaLeggera(stato: StatoBicchiere, x: number): number {
  if (stato.fermo) {
    return 0;
  }
  const quanta = Math.min(1, stato.livello * 6);
  const prima = 1.1 * Math.sin(x * 0.07 + stato.tempo * 1.7);
  const seconda = 0.7 * Math.sin(x * 0.12 - stato.tempo * 1.15 + 1);
  return (prima + seconda) * quanta;
}

// Una molla con smorzamento verso lo zero: rigidita e smorzamento danno un piccolo eccesso prima di fermarsi.
function molla(posizione: number, velocita: number, dt: number): number {
  const accelerazione = -90 * posizione - 9 * velocita;
  return velocita + accelerazione * dt;
}

// Un passo della simulazione, di dt secondi.
export function avanza(stato: StatoBicchiere, dt: number) {
  stato.tempo = stato.tempo + dt;

  // Il livello sale (o scende) con calma verso il totale del giorno
  stato.livello = stato.livello + (stato.obiettivo - stato.livello) * Math.min(1, dt * 0.9);

  // Il bicchiere: segue il dito mentre è trascinato, poi torna a posto con una molla
  const primaSpostamento = stato.velocitaSpostamento;
  const primaInclinazione = stato.velocitaInclinazione;
  if (stato.trascinato) {
    const seguire = Math.min(1, dt * 18);
    const nuovoSpostamento = stato.spostamento + (stato.versoSpostamento - stato.spostamento) * seguire;
    const nuovaInclinazione = stato.inclinazione + (stato.versoInclinazione - stato.inclinazione) * seguire;
    stato.velocitaSpostamento = (nuovoSpostamento - stato.spostamento) / dt;
    stato.velocitaInclinazione = (nuovaInclinazione - stato.inclinazione) / dt;
  } else {
    stato.velocitaSpostamento = molla(stato.spostamento, stato.velocitaSpostamento, dt);
    stato.velocitaInclinazione = molla(stato.inclinazione, stato.velocitaInclinazione, dt);
  }
  stato.spostamento = stato.spostamento + stato.velocitaSpostamento * dt;
  stato.inclinazione = stato.inclinazione + stato.velocitaInclinazione * dt;

  // I colpi del bicchiere spingono l'acqua: se il vetro accelera verso destra, l'acqua sale a sinistra
  const colpo = (stato.velocitaSpostamento - primaSpostamento) * 0.004;
  const colpoInclinazione = (stato.velocitaInclinazione - primaInclinazione) * 0.9;
  for (let i = 0; i < COLONNE; i++) {
    const dalCentro = (2 * i) / (COLONNE - 1) - 1;
    stato.velocita[i] = stato.velocita[i] + (colpo + colpoInclinazione) * dalCentro;
  }

  // Le molle della superficie, a passi fissi di 1/60 di secondo (le costanti sono per passo)
  const passi = Math.max(1, Math.min(4, Math.round(dt * 60)));
  for (let passo = 0; passo < passi; passo++) {
    for (let i = 0; i < COLONNE; i++) {
      stato.velocita[i] = stato.velocita[i] - 0.025 * stato.altezze[i] - 0.03 * stato.velocita[i];
      stato.altezze[i] = stato.altezze[i] + stato.velocita[i];
    }
    // Ogni colonna tira le vicine: così l'onda si allarga
    for (let giro = 0; giro < 2; giro++) {
      for (let i = 1; i < COLONNE; i++) {
        const differenza = 0.2 * (stato.altezze[i] - stato.altezze[i - 1]);
        stato.velocita[i - 1] = stato.velocita[i - 1] + differenza;
        stato.velocita[i] = stato.velocita[i] - differenza;
      }
    }
  }

  // La goccia cade; quando tocca l'acqua la spinge giù al centro e fa lo schizzo
  const superficie = yDelLivello(stato.livello);
  if (stato.cadente !== null) {
    stato.cadente.vy = stato.cadente.vy + 900 * dt;
    stato.cadente.y = stato.cadente.y + stato.cadente.vy * dt;
    if (stato.cadente.y >= superficie) {
      const centro = Math.floor(COLONNE / 2);
      for (let i = centro - 2; i <= centro + 2; i++) {
        stato.velocita[i] = stato.velocita[i] - 2.5;
      }
      for (let i = 0; i < 7; i++) {
        stato.schizzo.push({
          x: (Math.random() - 0.5) * 10,
          y: superficie - 2,
          vx: (Math.random() - 0.5) * 140,
          vy: -110 - Math.random() * 90,
          vita: 1,
        });
      }
      stato.cadente = null;
    }
  }
  const rimaste: Goccia[] = [];
  for (const goccia of stato.schizzo) {
    goccia.vy = goccia.vy + 700 * dt;
    goccia.x = goccia.x + goccia.vx * dt;
    goccia.y = goccia.y + goccia.vy * dt;
    goccia.vita = goccia.vita - dt * 1.5;
    if (goccia.vita > 0 && goccia.y < superficie + 4) {
      rimaste.push(goccia);
    }
  }
  stato.schizzo = rimaste;
}

// ---------- Disegno ----------

// Il contorno esterno del vetro: dalla base sinistra alla bocca e giù dall'altra parte.
function contornoEsterno(ctx: CanvasRenderingContext2D) {
  ctx.beginPath();
  ctx.moveTo(-MEZZA_BOCCA, -ALTO);
  ctx.lineTo(-MEZZO_FONDO, -6);
  ctx.quadraticCurveTo(-MEZZO_FONDO, 0, -MEZZO_FONDO + 8, 0);
  ctx.lineTo(MEZZO_FONDO - 8, 0);
  ctx.quadraticCurveTo(MEZZO_FONDO, 0, MEZZO_FONDO, -6);
  ctx.lineTo(MEZZA_BOCCA, -ALTO);
}

// L'interno, dove sta l'acqua.
function contornoInterno(ctx: CanvasRenderingContext2D) {
  ctx.beginPath();
  ctx.moveTo(-MEZZA_BOCCA + PARETE, -ALTO);
  ctx.lineTo(-FONDO_INTERNO, -FONDO);
  ctx.quadraticCurveTo(0, -FONDO + ELLISSE, FONDO_INTERNO, -FONDO);
  ctx.lineTo(MEZZA_BOCCA - PARETE, -ALTO);
  ctx.closePath();
}

// La superficie dell'acqua da parete a parete, chiusa sotto: serve per riempirla.
function percorsoAcqua(ctx: CanvasRenderingContext2D, punti: number[]) {
  ctx.beginPath();
  ctx.moveTo(xDellaColonna(0), punti[0]);
  for (let i = 1; i < COLONNE; i++) {
    ctx.lineTo(xDellaColonna(i), punti[i]);
  }
  ctx.lineTo(MEZZA_BOCCA, 4);
  ctx.lineTo(-MEZZA_BOCCA, 4);
  ctx.closePath();
}

// Una fascia lungo il bordo, dentro il vetro: la linea del contorno esterno, larga il doppio e tagliata sulla sagoma,
// così ne resta solo la metà interna.
function fasciaDelBordo(ctx: CanvasRenderingContext2D, larghezza: number, colore: string) {
  ctx.save();
  contornoEsterno(ctx);
  ctx.closePath();
  ctx.clip();
  ctx.lineWidth = larghezza * 2;
  ctx.lineJoin = "round";
  ctx.strokeStyle = colore;
  contornoEsterno(ctx);
  ctx.stroke();
  ctx.restore();
}

// La x della parete esterna sinistra all'altezza y (y negativo, verso l'alto).
function xParete(y: number): number {
  return -MEZZO_FONDO - ((MEZZA_BOCCA - MEZZO_FONDO) * -y) / ALTO;
}

// Un riflesso lungo e netto che segue una parete, "dentro" px all'interno del bordo. Sfuma alle due punte.
// lato 1 è la parete sinistra, -1 quella destra (lo specchio).
function riflessoSullaParete(
  ctx: CanvasRenderingContext2D,
  lato: number,
  dentro: number,
  da: number,
  a: number,
  larghezza: number,
  forza: number,
) {
  const gradiente = ctx.createLinearGradient(0, da, 0, a);
  gradiente.addColorStop(0, "rgba(255, 255, 255, 0)");
  gradiente.addColorStop(0.18, "rgba(255, 255, 255, " + forza + ")");
  gradiente.addColorStop(0.65, "rgba(255, 255, 255, " + forza * 0.8 + ")");
  gradiente.addColorStop(1, "rgba(255, 255, 255, 0)");
  ctx.strokeStyle = gradiente;
  ctx.lineWidth = larghezza;
  ctx.lineCap = "round";
  ctx.beginPath();
  ctx.moveTo(lato * (xParete(da) + dentro), da);
  ctx.lineTo(lato * (xParete(a) + dentro), a);
  ctx.stroke();
}

export function disegna(ctx: CanvasRenderingContext2D, stato: StatoBicchiere) {
  ctx.clearRect(0, 0, LARGHEZZA, ALTEZZA);
  const baseX = LARGHEZZA / 2 + stato.spostamento;
  const baseY = ALTEZZA - 22;
  const conAcqua = stato.livello > 0.004;
  // Quando il bicchiere si inclina, i riflessi scivolano un poco sulle pareti (fermo: inclinazione 0)
  const luce = stato.inclinazione * 40;

  // L'ombra morbida sotto il bicchiere, sul piano (non si inclina)
  const ombra = ctx.createRadialGradient(baseX, baseY + 4, 4, baseX, baseY + 4, MEZZO_FONDO + 24);
  ombra.addColorStop(0, "rgba(60, 70, 90, 0.26)");
  ombra.addColorStop(1, "rgba(60, 70, 90, 0)");
  ctx.fillStyle = ombra;
  ctx.beginPath();
  ctx.ellipse(baseX, baseY + 4, MEZZO_FONDO + 24, 11, 0, 0, Math.PI * 2);
  ctx.fill();
  // La luce che il fondo spesso (e l'acqua) concentra sul piano: una macchia chiara dentro l'ombra
  let coloreCaustica = "rgba(255, 255, 255, 0.7)";
  if (conAcqua) {
    coloreCaustica = "rgba(170, 220, 255, 0.75)";
  }
  const caustica = ctx.createRadialGradient(baseX + 12, baseY + 5, 1, baseX + 12, baseY + 5, 30);
  caustica.addColorStop(0, coloreCaustica);
  caustica.addColorStop(1, "rgba(255, 255, 255, 0)");
  ctx.fillStyle = caustica;
  ctx.beginPath();
  ctx.ellipse(baseX + 12, baseY + 5, 30, 6, 0, 0, Math.PI * 2);
  ctx.fill();

  ctx.save();
  ctx.translate(baseX, baseY);
  ctx.rotate(stato.inclinazione);

  // Il velo smerigliato: bianco appena velato, più chiaro in alto dove prende la luce
  const velo = ctx.createLinearGradient(0, -ALTO, 0, 0);
  velo.addColorStop(0, "rgba(255, 255, 255, 0.3)");
  velo.addColorStop(0.5, "rgba(255, 255, 255, 0.14)");
  velo.addColorStop(1, "rgba(255, 255, 255, 0.22)");
  contornoEsterno(ctx);
  ctx.closePath();
  ctx.fillStyle = velo;
  ctx.fill();

  // L'acqua, tagliata sulla forma dell'interno. La superficie resta in piano nel mondo: nel bicchiere inclinato pende
  // al contrario dell'inclinazione.
  if (conAcqua) {
    const livello = yDelLivello(stato.livello);
    const pendenza = Math.tan(stato.inclinazione);
    const punti: number[] = [];
    for (let i = 0; i < COLONNE; i++) {
      const x = xDellaColonna(i);
      punti.push(livello - x * pendenza - stato.altezze[i] - ondaLeggera(stato, x));
    }
    ctx.save();
    contornoInterno(ctx);
    ctx.clip();
    const acqua = ctx.createLinearGradient(0, livello - 10, 0, 0);
    acqua.addColorStop(0, "rgba(130, 200, 244, 0.82)");
    acqua.addColorStop(1, "rgba(40, 112, 182, 0.9)");
    percorsoAcqua(ctx, punti);
    ctx.fillStyle = acqua;
    ctx.fill();
    // La lente del vetro: vicino alle pareti l'acqua si vede più scura e stretta, al centro più chiara
    const lente = ctx.createLinearGradient(-MEZZA_BOCCA, 0, MEZZA_BOCCA, 0);
    lente.addColorStop(0, "rgba(8, 44, 96, 0.34)");
    lente.addColorStop(0.2, "rgba(8, 44, 96, 0)");
    lente.addColorStop(0.45, "rgba(255, 255, 255, 0.1)");
    lente.addColorStop(0.8, "rgba(8, 44, 96, 0)");
    lente.addColorStop(1, "rgba(8, 44, 96, 0.3)");
    percorsoAcqua(ctx, punti);
    ctx.fillStyle = lente;
    ctx.fill();
    // La pelle chiara della superficie e la fascia di luce appena sotto
    ctx.beginPath();
    ctx.moveTo(xDellaColonna(0), punti[0]);
    for (let i = 1; i < COLONNE; i++) {
      ctx.lineTo(xDellaColonna(i), punti[i]);
    }
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = "rgba(238, 249, 255, 0.95)";
    ctx.stroke();
    ctx.translate(0, 6);
    ctx.lineWidth = 7;
    ctx.strokeStyle = "rgba(255, 255, 255, 0.16)";
    ctx.stroke();
    ctx.restore();
  }

  // La goccia e lo schizzo
  ctx.fillStyle = "rgba(70, 150, 215, 0.9)";
  if (stato.cadente !== null) {
    ctx.beginPath();
    ctx.ellipse(stato.cadente.x, stato.cadente.y, 3.5, 5, 0, 0, Math.PI * 2);
    ctx.fill();
  }
  for (const goccia of stato.schizzo) {
    ctx.globalAlpha = Math.max(0, goccia.vita);
    ctx.beginPath();
    ctx.arc(goccia.x, goccia.y, 2.4, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.globalAlpha = 1;

  // Il fondo spesso: un blocco di vetro pieno, più chiaro in basso; con l'acqua sopra ne prende un po' il colore
  let coloreFondo = "rgba(255, 255, 255, 0.12)";
  if (conAcqua) {
    coloreFondo = "rgba(120, 190, 240, 0.34)";
  }
  ctx.save();
  contornoEsterno(ctx);
  ctx.closePath();
  ctx.clip();
  const fondo = ctx.createLinearGradient(0, -FONDO, 0, 0);
  fondo.addColorStop(0, coloreFondo);
  fondo.addColorStop(1, "rgba(255, 255, 255, 0.55)");
  ctx.beginPath();
  ctx.moveTo(-MEZZA_BOCCA, -FONDO);
  ctx.lineTo(-FONDO_INTERNO, -FONDO);
  ctx.quadraticCurveTo(0, -FONDO + ELLISSE, FONDO_INTERNO, -FONDO);
  ctx.lineTo(MEZZA_BOCCA, -FONDO);
  ctx.lineTo(MEZZA_BOCCA, 2);
  ctx.lineTo(-MEZZA_BOCCA, 2);
  ctx.closePath();
  ctx.fillStyle = fondo;
  ctx.fill();
  ctx.restore();

  // Lo spessore del vetro e la lente dei bordi: fuori una linea scura sottilissima che lo stacca dalla scheda, dentro
  // una fascia chiara larga (il vetro spesso visto di taglio), una linea scura dove la luce si piega e l'orlo di luce
  ctx.lineJoin = "round";
  ctx.lineWidth = 2.4;
  ctx.strokeStyle = "rgba(30, 50, 70, 0.22)";
  contornoEsterno(ctx);
  ctx.stroke();
  fasciaDelBordo(ctx, 12, "rgba(255, 255, 255, 0.2)");
  fasciaDelBordo(ctx, 5, "rgba(60, 80, 100, 0.13)");
  fasciaDelBordo(ctx, 1.6, "rgba(255, 255, 255, 0.95)");
  // La parete interna e il fondo interno: linee di luce sottili
  ctx.lineWidth = 1;
  ctx.strokeStyle = "rgba(255, 255, 255, 0.45)";
  contornoInterno(ctx);
  ctx.stroke();
  ctx.lineWidth = 1.5;
  ctx.strokeStyle = "rgba(255, 255, 255, 0.85)";
  ctx.lineCap = "round";
  ctx.beginPath();
  ctx.moveTo(-MEZZO_FONDO + 12, -3);
  ctx.quadraticCurveTo(0, 1, MEZZO_FONDO - 12, -3);
  ctx.stroke();

  // I riflessi bianchi netti: uno lungo e sottile a sinistra con un alone largo accanto, uno corto a destra
  riflessoSullaParete(ctx, 1, 18 + luce, -ALTO + 14, -FONDO - 8, 12, 0.2);
  riflessoSullaParete(ctx, 1, 9 + luce, -ALTO + 16, -FONDO - 12, 3, 0.95);
  riflessoSullaParete(ctx, -1, 7 - luce, -ALTO + 20, -ALTO + 118, 2, 0.8);

  // La bocca vista appena dall'alto: dentro un velo, dietro una linea di luce sottile, davanti l'orlo pieno di luce,
  // e due punti di luce netti sul labbro
  ctx.fillStyle = "rgba(255, 255, 255, 0.12)";
  ctx.beginPath();
  ctx.ellipse(0, -ALTO, MEZZA_BOCCA, ELLISSE, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.lineWidth = 2.6;
  ctx.strokeStyle = "rgba(30, 50, 70, 0.2)";
  ctx.stroke();
  ctx.lineWidth = 1;
  ctx.strokeStyle = "rgba(255, 255, 255, 0.55)";
  ctx.beginPath();
  ctx.ellipse(0, -ALTO, MEZZA_BOCCA - PARETE, ELLISSE - 2, 0, 0, Math.PI * 2);
  ctx.stroke();
  ctx.lineWidth = 1.3;
  ctx.strokeStyle = "rgba(255, 255, 255, 0.75)";
  ctx.beginPath();
  ctx.ellipse(0, -ALTO, MEZZA_BOCCA, ELLISSE, 0, Math.PI, Math.PI * 2);
  ctx.stroke();
  ctx.lineWidth = 2;
  ctx.strokeStyle = "rgba(255, 255, 255, 0.95)";
  ctx.beginPath();
  ctx.ellipse(0, -ALTO, MEZZA_BOCCA, ELLISSE, 0, 0, Math.PI);
  ctx.stroke();
  const scivola = stato.inclinazione * 0.8;
  ctx.lineWidth = 3.2;
  ctx.strokeStyle = "#ffffff";
  ctx.beginPath();
  ctx.ellipse(0, -ALTO, MEZZA_BOCCA, ELLISSE, 0, Math.PI * 0.64 + scivola, Math.PI * 0.84 + scivola);
  ctx.stroke();
  ctx.lineWidth = 2.4;
  ctx.beginPath();
  ctx.ellipse(0, -ALTO, MEZZA_BOCCA, ELLISSE, 0, Math.PI * 1.66 + scivola, Math.PI * 1.78 + scivola);
  ctx.stroke();

  ctx.restore();
}
