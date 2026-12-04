// Le sfere di Today in 3D (Marco, 04/12: "voglio che siano gonfie le sfere, più 3d"), con three.js.
// - Un solo canvas dietro le bolle: per ogni pulsante .bolla-giorno c'è una sfera bianca, un po' schiacciata come un
//   pallone morbido, nello stesso posto e della stessa misura. Il testo e il pulsante restano HTML sopra: nitidi,
//   accessibili, cliccabili. La camera è ortografica e misura in px, così la sfera combacia con il pulsante.
// - Il materiale è vinile opaco con un po' di sheen, del colore della sua area (--sfera in gonfiabile.css: Marco,
//   04/12, "aggiungiamo colori alle sfere"); la nuvola del logo resta bianca; la luce da studio arriva dall'alto e scende verso un grigio
//   freddo, e un chiarore dal basso schiarisce il bordo inferiore. Sotto ogni sfera c'è un'ombra di contatto morbida.
// - Ogni sfera fluttua piano; al passaggio del mouse si gonfia, premuta si schiaccia (più bassa e più larga) e
//   rimbalza con una molla. Al centro, al posto del logo piatto, la nuvola del logo fatta di sfere unite, con gli occhi.
// - Si ferma quando Today non si vede, come il bicchiere. Oggi.tsx non la avvia senza WebGL o con "riduci movimento":
//   restano le sfere in CSS (gonfiabile.css).
import {
  CanvasTexture,
  DirectionalLight,
  Group,
  HemisphereLight,
  Mesh,
  MeshBasicMaterial,
  MeshPhysicalMaterial,
  NeutralToneMapping,
  OrthographicCamera,
  PlaneGeometry,
  Scene,
  SphereGeometry,
  TorusGeometry,
  WebGLRenderer,
  type Object3D,
} from "three";

// Le sfere sono un poco schiacciate: più basse che larghe e piatte davanti, come un pallone morbido.
const SCHIACCIATA_Y = 0.96;
const SCHIACCIATA_Z = 0.84;
// Quanto fluttua (px) e quanto piano.
const FLUTTUA_PX = 3;
const FLUTTUA_VELOCITA = 0.9;
// La molla dello schiacciamento: rigidità e smorzamento (un rimbalzo, poi ferma).
const RIGIDITA = 260;
const SMORZAMENTO = 13;
// Se i primi fotogrammi sono troppo lenti (WebGL disegnato in software, senza GPU: 6 al secondo nella prova) le sfere
// 3D si fermano e tornano quelle in CSS: meglio piatte che a scatti.
const FOTOGRAMMI_DI_PROVA = 40;
const FOTOGRAMMA_TROPPO_LENTO = 0.05;

type Oggetto = {
  elemento: HTMLElement;
  // Il colore della sfera letto dal CSS (--sfera): se cambia (la sfera diventa "attenzione") cambia il materiale
  colore: string;
  // La sfera, o la nuvola del logo (un gruppo di sfere con gli occhi)
  corpo: Object3D;
  ombra: Mesh;
  materialeOmbra: MeshBasicMaterial;
  nuvola: boolean;
  scalaX: number;
  scalaY: number;
  velocitaX: number;
  velocitaY: number;
  sopra: boolean;
  premuto: boolean;
  fase: number;
};

// Forme e materiali, creati una volta e condivisi da tutte le sfere.
type Pezzi = {
  sfera: SphereGeometry;
  piano: PlaneGeometry;
  sorriso: TorusGeometry;
  vinile: MeshPhysicalMaterial;
  occhio: MeshPhysicalMaterial;
  lucina: MeshBasicMaterial;
  macchia: CanvasTexture;
  guancia: MeshBasicMaterial;
  // Un vinile per ogni colore di sfera, creato la prima volta che serve
  colorati: Map<string, MeshPhysicalMaterial>;
};

type Stato = {
  contenitore: HTMLElement;
  tela: HTMLCanvasElement;
  renderer: WebGLRenderer;
  scena: Scene;
  camera: OrthographicCamera;
  pezzi: Pezzi;
  oggetti: Map<HTMLElement, Oggetto>;
  larghezza: number;
  altezza: number;
  tempo: number;
};

// Dove sta un elemento dentro il contenitore, senza contare le trasformazioni (la molla, la fluttuazione): si
// sommano gli offset fino al contenitore. null se l'elemento non è nella pagina (es. nascosto).
function posizioneNelContenitore(elemento: HTMLElement, contenitore: HTMLElement): { x: number; y: number } | null {
  let x = 0;
  let y = 0;
  let attuale: Element | null = elemento;
  while (attuale !== contenitore) {
    if (!(attuale instanceof HTMLElement)) {
      return null;
    }
    x = x + attuale.offsetLeft;
    y = y + attuale.offsetTop;
    attuale = attuale.offsetParent;
  }
  return { x: x, y: y };
}

// Una macchia bianca sfumata: colorata di grigio blu fa l'ombra di contatto, di rosa le guance della nuvola.
function creaMacchia(): CanvasTexture {
  const tela = document.createElement("canvas");
  tela.width = 128;
  tela.height = 128;
  const ctx = tela.getContext("2d");
  if (ctx !== null) {
    const gradiente = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);
    gradiente.addColorStop(0, "rgba(255, 255, 255, 1)");
    gradiente.addColorStop(0.5, "rgba(255, 255, 255, 0.5)");
    gradiente.addColorStop(1, "rgba(255, 255, 255, 0)");
    ctx.fillStyle = gradiente;
    ctx.fillRect(0, 0, 128, 128);
  }
  return new CanvasTexture(tela);
}

function creaPezzi(): Pezzi {
  const macchia = creaMacchia();
  return {
    sfera: new SphereGeometry(0.5, 64, 40),
    piano: new PlaneGeometry(1, 1),
    sorriso: new TorusGeometry(0.5, 0.11, 8, 24, Math.PI),
    // Vinile bianco opaco: ruvido quanto basta per una luce morbida, lo sheen schiarisce i bordi
    vinile: new MeshPhysicalMaterial({
      color: 0xffffff,
      roughness: 0.6,
      sheen: 0.5,
      sheenRoughness: 0.9,
      sheenColor: 0xd5e3f1,
      clearcoat: 0.12,
      clearcoatRoughness: 0.5,
    }),
    occhio: new MeshPhysicalMaterial({ color: 0x1e2b45, roughness: 0.3, clearcoat: 1, clearcoatRoughness: 0.2 }),
    lucina: new MeshBasicMaterial({ color: 0xffffff }),
    macchia: macchia,
    guancia: new MeshBasicMaterial({ map: macchia, color: 0xff9fb5, transparent: true, opacity: 0.6 }),
    colorati: new Map<string, MeshPhysicalMaterial>(),
  };
}

// Il vinile del colore dato (es. "#9fd3f7"): lo stesso materiale morbido e opaco, solo colorato. Vuoto: bianco.
function vinileDi(pezzi: Pezzi, colore: string): MeshPhysicalMaterial {
  if (colore === "") {
    return pezzi.vinile;
  }
  let materiale = pezzi.colorati.get(colore);
  if (materiale === undefined) {
    materiale = pezzi.vinile.clone();
    materiale.color.set(colore);
    // Un poco di luce propria dello stesso colore: nell'ombra la sfera resta del suo colore, non diventa grigia
    // (come la luce che passa dentro un vinile morbido)
    materiale.emissive.set(colore);
    materiale.emissiveIntensity = 0.2;
    pezzi.colorati.set(colore, materiale);
  }
  return materiale;
}

function coloreDi(elemento: HTMLElement): string {
  return getComputedStyle(elemento).getPropertyValue("--sfera").trim();
}

function liberaPezzi(pezzi: Pezzi) {
  pezzi.sfera.dispose();
  pezzi.piano.dispose();
  pezzi.sorriso.dispose();
  pezzi.vinile.dispose();
  pezzi.occhio.dispose();
  pezzi.lucina.dispose();
  pezzi.guancia.dispose();
  pezzi.macchia.dispose();
  for (const materiale of pezzi.colorati.values()) {
    materiale.dispose();
  }
}

// Una sfera di diametro 1 messa al suo posto e allungata o schiacciata (larga, alta, profonda).
function pezzo(
  pezzi: Pezzi,
  materiale: MeshPhysicalMaterial | MeshBasicMaterial,
  posto: [number, number, number],
  misura: [number, number, number],
): Mesh {
  const mesh = new Mesh(pezzi.sfera, materiale);
  mesh.position.set(posto[0], posto[1], posto[2]);
  mesh.scale.set(misura[0], misura[1], misura[2]);
  return mesh;
}

// La nuvola del logo, larga 1: tre sbuffi e una base, gli occhi con la loro lucina, le guance e il sorriso.
function creaNuvola(pezzi: Pezzi): Group {
  const gruppo = new Group();
  gruppo.add(pezzo(pezzi, pezzi.vinile, [0, -0.14, 0], [0.84, 0.36, 0.42]));
  gruppo.add(pezzo(pezzi, pezzi.vinile, [-0.23, -0.04, 0], [0.4, 0.4, 0.36]));
  gruppo.add(pezzo(pezzi, pezzi.vinile, [0, 0.08, 0.02], [0.54, 0.52, 0.44]));
  gruppo.add(pezzo(pezzi, pezzi.vinile, [0.24, -0.03, 0], [0.42, 0.42, 0.36]));
  gruppo.add(pezzo(pezzi, pezzi.occhio, [-0.1, -0.06, 0.3], [0.1, 0.125, 0.04]));
  gruppo.add(pezzo(pezzi, pezzi.occhio, [0.1, -0.06, 0.3], [0.1, 0.125, 0.04]));
  gruppo.add(pezzo(pezzi, pezzi.lucina, [-0.115, -0.035, 0.34], [0.032, 0.032, 0.01]));
  gruppo.add(pezzo(pezzi, pezzi.lucina, [0.085, -0.035, 0.34], [0.032, 0.032, 0.01]));
  const guance = [-0.2, 0.2];
  for (const x of guance) {
    const mesh = new Mesh(pezzi.piano, pezzi.guancia);
    mesh.position.set(x, -0.15, 0.33);
    mesh.scale.set(0.13, 0.07, 1);
    gruppo.add(mesh);
  }
  const sorriso = new Mesh(pezzi.sorriso, pezzi.occhio);
  sorriso.position.set(0, -0.135, 0.33);
  sorriso.scale.set(0.045, 0.045, 0.045);
  sorriso.rotation.z = Math.PI;
  gruppo.add(sorriso);
  return gruppo;
}

function aggiungi(stato: Stato, elemento: HTMLElement, nuvola: boolean) {
  let corpo: Object3D;
  let colore = "";
  if (nuvola) {
    corpo = creaNuvola(stato.pezzi);
  } else {
    colore = coloreDi(elemento);
    corpo = new Mesh(stato.pezzi.sfera, vinileDi(stato.pezzi, colore));
  }
  const materialeOmbra = new MeshBasicMaterial({
    map: stato.pezzi.macchia,
    color: 0x2c4056,
    transparent: true,
    opacity: 0.4,
    depthWrite: false,
  });
  const ombra = new Mesh(stato.pezzi.piano, materialeOmbra);
  ombra.position.z = -400;
  stato.scena.add(ombra);
  stato.scena.add(corpo);
  stato.oggetti.set(elemento, {
    elemento: elemento,
    colore: colore,
    corpo: corpo,
    ombra: ombra,
    materialeOmbra: materialeOmbra,
    nuvola: nuvola,
    scalaX: 1,
    scalaY: 1,
    velocitaX: 0,
    velocitaY: 0,
    sopra: false,
    premuto: false,
    // Ognuna fluttua con il suo passo, così non salgono tutte insieme
    fase: stato.oggetti.size * 1.3,
  });
}

function togli(stato: Stato, oggetto: Oggetto) {
  stato.scena.remove(oggetto.corpo);
  stato.scena.remove(oggetto.ombra);
  oggetto.materialeOmbra.dispose();
  oggetto.elemento.style.translate = "";
  stato.oggetti.delete(oggetto.elemento);
}

// Le bolle possono cambiare (arrivano i dati, cambia il giorno): a ogni fotogramma si aggiungono le nuove e si tolgono
// quelle sparite.
function allinea(stato: Stato) {
  const elementi: HTMLElement[] = [];
  const bolle = stato.contenitore.querySelectorAll(".bolla-giorno, .logo-grande");
  for (const bolla of bolle) {
    if (bolla instanceof HTMLElement) {
      elementi.push(bolla);
      if (!stato.oggetti.has(bolla)) {
        aggiungi(stato, bolla, bolla.classList.contains("logo-grande"));
      }
    }
  }
  const daTogliere: Oggetto[] = [];
  for (const oggetto of stato.oggetti.values()) {
    if (!elementi.includes(oggetto.elemento)) {
      daTogliere.push(oggetto);
    }
  }
  for (const oggetto of daTogliere) {
    togli(stato, oggetto);
  }
}

// Il canvas segue la misura del contenitore (CSS): se è cambiata, si rifanno il disegno e la camera.
function misuraTela(stato: Stato) {
  const larghezza = stato.tela.clientWidth;
  const altezza = stato.tela.clientHeight;
  if (larghezza === stato.larghezza && altezza === stato.altezza) {
    return;
  }
  stato.larghezza = larghezza;
  stato.altezza = altezza;
  stato.renderer.setSize(larghezza, altezza, false);
  stato.camera.right = larghezza;
  stato.camera.bottom = -altezza;
  stato.camera.updateProjectionMatrix();
}

// La molla verso la scala voluta: restituisce la nuova velocità.
function molla(scala: number, velocita: number, voluta: number, dt: number): number {
  const accelerazione = RIGIDITA * (voluta - scala) - SMORZAMENTO * velocita;
  return velocita + accelerazione * dt;
}

// Un oggetto per un fotogramma: posto, molla, fluttuazione, ombra.
function muovi(stato: Stato, oggetto: Oggetto, origine: { x: number; y: number }, dt: number) {
  const posto = posizioneNelContenitore(oggetto.elemento, stato.contenitore);
  if (posto === null) {
    oggetto.corpo.visible = false;
    oggetto.ombra.visible = false;
    return;
  }
  oggetto.corpo.visible = true;
  oggetto.ombra.visible = true;
  // Una sfera può diventare "attenzione" (rosa) o tornare del suo colore quando arrivano dati nuovi
  if (!oggetto.nuvola && oggetto.corpo instanceof Mesh) {
    const colore = coloreDi(oggetto.elemento);
    if (colore !== oggetto.colore) {
      oggetto.colore = colore;
      oggetto.corpo.material = vinileDi(stato.pezzi, colore);
    }
  }
  const diametro = oggetto.elemento.offsetWidth;
  const centroX = posto.x + diametro / 2 - origine.x;
  const centroY = posto.y + oggetto.elemento.offsetHeight / 2 - origine.y;

  // Premuta: più bassa e più larga. Sotto il mouse: un poco più gonfia. Aperta: un poco più piccola.
  let volutaX = 1;
  let volutaY = 1;
  if (oggetto.premuto) {
    volutaX = 1.07;
    volutaY = 0.88;
  } else if (oggetto.sopra) {
    volutaX = 1.04;
    volutaY = 1.04;
  } else if (oggetto.elemento.getAttribute("aria-expanded") === "true") {
    volutaX = 0.97;
    volutaY = 0.97;
  }
  oggetto.velocitaX = molla(oggetto.scalaX, oggetto.velocitaX, volutaX, dt);
  oggetto.velocitaY = molla(oggetto.scalaY, oggetto.velocitaY, volutaY, dt);
  oggetto.scalaX = oggetto.scalaX + oggetto.velocitaX * dt;
  oggetto.scalaY = oggetto.scalaY + oggetto.velocitaY * dt;

  // Fluttua: sale e scende piano; il pulsante (con il testo) si sposta con lei
  const su = Math.sin(stato.tempo * FLUTTUA_VELOCITA + oggetto.fase) * FLUTTUA_PX;
  oggetto.elemento.style.translate = "0 " + (-su).toFixed(2) + "px";

  oggetto.corpo.position.set(centroX, -centroY + su, 0);
  if (oggetto.nuvola) {
    oggetto.corpo.scale.set(diametro * oggetto.scalaX, diametro * oggetto.scalaY, diametro);
  } else {
    const larga = diametro * oggetto.scalaX;
    const alta = diametro * SCHIACCIATA_Y * oggetto.scalaY;
    oggetto.corpo.scale.set(larga, alta, diametro * SCHIACCIATA_Z);
  }

  // L'ombra resta sul piano: più piccola e più chiara quando la sfera sale
  let sottoY = centroY + diametro * 0.5 * SCHIACCIATA_Y + 9;
  if (oggetto.nuvola) {
    sottoY = centroY + diametro * 0.36;
  }
  oggetto.ombra.position.set(centroX, -sottoY, -400);
  oggetto.ombra.scale.set(diametro * (0.8 - su * 0.012) * oggetto.scalaX, diametro * 0.15, 1);
  oggetto.materialeOmbra.opacity = 0.5 - su * 0.03;
}

// L'oggetto 3D della bolla (o del logo) su cui è avvenuto un evento del puntatore.
function oggettoDi(stato: Stato, evento: Event): Oggetto | null {
  if (!(evento.target instanceof Element)) {
    return null;
  }
  const elemento = evento.target.closest(".bolla-giorno, .logo-grande");
  if (!(elemento instanceof HTMLElement)) {
    return null;
  }
  const oggetto = stato.oggetti.get(elemento);
  if (oggetto === undefined) {
    return null;
  }
  return oggetto;
}

export function avviaSfere(contenitore: HTMLElement, tela: HTMLCanvasElement): () => void {
  let renderer: WebGLRenderer;
  try {
    renderer = new WebGLRenderer({ canvas: tela, antialias: true, alpha: true });
  } catch {
    // Niente WebGL: restano le sfere in CSS
    return function () {};
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.toneMapping = NeutralToneMapping;

  const scena = new Scene();
  // Camera a pixel: x da 0 a larghezza, y da 0 a -altezza (in giù come nella pagina)
  const camera = new OrthographicCamera(0, 1, 0, -1, 1, 3000);
  camera.position.z = 1000;

  // La luce da studio: dall'alto bianca, da sotto un grigio freddo; una luce principale dall'alto davanti e una
  // debole da sotto che schiarisce il bordo inferiore (la luce che passa dentro il vinile).
  // (three divide la luce diffusa per pi greco: per un bianco pieno servono intensità intorno a 3)
  scena.add(new HemisphereLight(0xffffff, 0xaab6c4, 2.3));
  const principale = new DirectionalLight(0xffffff, 2.4);
  principale.position.set(0.05, 1, 0.55);
  scena.add(principale);
  const daSotto = new DirectionalLight(0xe8f2ff, 1.3);
  daSotto.position.set(0, -1, 0.3);
  scena.add(daSotto);

  const stato: Stato = {
    contenitore: contenitore,
    tela: tela,
    renderer: renderer,
    scena: scena,
    camera: camera,
    pezzi: creaPezzi(),
    oggetti: new Map<HTMLElement, Oggetto>(),
    larghezza: 0,
    altezza: 0,
    tempo: 0,
  };
  let ultimo = 0;
  let richiesta = 0;
  let primo = true;
  let fotogrammiProvati = 0;
  let tempoProvato = 0;

  function fotogramma(adesso: number) {
    richiesta = requestAnimationFrame(fotogramma);
    let dt = (adesso - ultimo) / 1000;
    ultimo = adesso;
    if (!primo && fotogrammiProvati < FOTOGRAMMI_DI_PROVA) {
      fotogrammiProvati = fotogrammiProvati + 1;
      tempoProvato = tempoProvato + dt;
      if (fotogrammiProvati === FOTOGRAMMI_DI_PROVA && tempoProvato / FOTOGRAMMI_DI_PROVA > FOTOGRAMMA_TROPPO_LENTO) {
        ferma();
        return;
      }
    }
    // Dopo una pausa, o con fotogrammi lenti, non si fa un salto (e la molla resta stabile)
    if (dt > 0.05) {
      dt = 0.05;
    }
    if (dt <= 0) {
      dt = 0.016;
    }
    stato.tempo = stato.tempo + dt;
    misuraTela(stato);
    allinea(stato);
    const origine = posizioneNelContenitore(tela, contenitore);
    if (origine === null) {
      return;
    }
    for (const oggetto of stato.oggetti.values()) {
      muovi(stato, oggetto, origine, dt);
    }
    renderer.render(scena, camera);
    // Alla prima immagine le sfere CSS lasciano il posto a quelle 3D
    if (primo) {
      primo = false;
      contenitore.classList.add("sfere-3d");
    }
  }

  // ---------- Mouse, dito e tastiera ----------
  function entra(evento: PointerEvent) {
    const oggetto = oggettoDi(stato, evento);
    if (oggetto !== null && evento.pointerType === "mouse") {
      oggetto.sopra = true;
    }
  }

  function esce(evento: PointerEvent) {
    const oggetto = oggettoDi(stato, evento);
    if (oggetto === null) {
      return;
    }
    // Si esce davvero solo se il puntatore non va su un pezzo interno (l'icona, il testo)
    if (evento.relatedTarget instanceof Node && oggetto.elemento.contains(evento.relatedTarget)) {
      return;
    }
    oggetto.sopra = false;
    oggetto.premuto = false;
  }

  function preme(evento: PointerEvent) {
    const oggetto = oggettoDi(stato, evento);
    if (oggetto !== null) {
      oggetto.premuto = true;
    }
  }

  function lascia() {
    for (const oggetto of stato.oggetti.values()) {
      oggetto.premuto = false;
    }
  }

  // Con la tastiera (Invio o Spazio) non c'è il dito: una spinta breve, e la molla fa il rimbalzo
  function tasto(evento: MouseEvent) {
    const oggetto = oggettoDi(stato, evento);
    if (oggetto !== null && evento.detail === 0) {
      oggetto.velocitaX = 2.5;
      oggetto.velocitaY = -3.5;
    }
  }

  contenitore.addEventListener("pointerover", entra);
  contenitore.addEventListener("pointerout", esce);
  contenitore.addEventListener("pointerdown", preme);
  contenitore.addEventListener("click", tasto);
  window.addEventListener("pointerup", lascia);
  window.addEventListener("pointercancel", lascia);

  // ---------- Si disegna solo quando Today si vede ----------
  let inVista = true;
  function aggiornaGiro() {
    const acceso = inVista && document.visibilityState === "visible";
    if (acceso && richiesta === 0) {
      ultimo = performance.now();
      richiesta = requestAnimationFrame(fotogramma);
    }
    if (!acceso && richiesta !== 0) {
      cancelAnimationFrame(richiesta);
      richiesta = 0;
    }
  }
  function vista(voci: IntersectionObserverEntry[]) {
    inVista = voci[voci.length - 1].isIntersecting;
    aggiornaGiro();
  }
  const osservatore = new IntersectionObserver(vista);
  osservatore.observe(contenitore);
  document.addEventListener("visibilitychange", aggiornaGiro);
  aggiornaGiro();

  // Si ferma una volta sola: per i fotogrammi lenti o quando si lascia Today, quello che succede prima
  let fermato = false;
  function ferma() {
    if (fermato) {
      return;
    }
    fermato = true;
    cancelAnimationFrame(richiesta);
    richiesta = 0;
    osservatore.disconnect();
    document.removeEventListener("visibilitychange", aggiornaGiro);
    contenitore.removeEventListener("pointerover", entra);
    contenitore.removeEventListener("pointerout", esce);
    contenitore.removeEventListener("pointerdown", preme);
    contenitore.removeEventListener("click", tasto);
    window.removeEventListener("pointerup", lascia);
    window.removeEventListener("pointercancel", lascia);
    const tutti: Oggetto[] = [];
    for (const oggetto of stato.oggetti.values()) {
      tutti.push(oggetto);
    }
    for (const oggetto of tutti) {
      togli(stato, oggetto);
    }
    liberaPezzi(stato.pezzi);
    renderer.dispose();
    contenitore.classList.remove("sfere-3d");
  }

  return ferma;
}
