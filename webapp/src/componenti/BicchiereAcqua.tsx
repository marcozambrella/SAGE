// Il bicchiere "liquid chrome" di Water (Marco, 03/12 sera): si riempie piano fino alla parte dell'obiettivo
// raggiunta; si sposta e si inclina un poco col dito o col mouse e l'acqua dentro ondeggia. La fisica e il disegno
// sono in bicchiere.ts. È solo un disegno (aria-hidden): i ml e la percentuale sono scritti accanto.
// L'animazione si ferma quando la scheda del browser non è visibile o il bicchiere è fuori dallo schermo; con
// "riduci movimento" il bicchiere è fermo al suo livello.
import { useEffect, useRef } from "react";
import { ALTEZZA, LARGHEZZA, avanza, creaStato, disegna, lascia, nuovaPercentuale, trascina } from "../bicchiere";
import type { StatoBicchiere } from "../bicchiere";

type Proprieta = {
  percentuale: number;
};

// Porta il canvas alla sua misura vera (anche per gli schermi ad alta densità) e ci disegna il bicchiere.
function disegnaSulCanvas(canvas: HTMLCanvasElement, stato: StatoBicchiere) {
  const ctx = canvas.getContext("2d");
  if (ctx === null || canvas.clientWidth === 0) {
    return;
  }
  const densita = window.devicePixelRatio;
  const larghezza = Math.round(canvas.clientWidth * densita);
  const altezza = Math.round(canvas.clientHeight * densita);
  if (canvas.width !== larghezza || canvas.height !== altezza) {
    canvas.width = larghezza;
    canvas.height = altezza;
  }
  const scala = larghezza / LARGHEZZA;
  ctx.setTransform(scala, 0, 0, scala, 0, 0);
  disegna(ctx, stato);
}

export default function BicchiereAcqua({ percentuale }: Proprieta) {
  const tela = useRef<HTMLCanvasElement>(null);
  const stato = useRef<StatoBicchiere | null>(null);
  // Dove è iniziato il trascinamento (px dello schermo), null se nessuno lo sta trascinando.
  const inizio = useRef<number | null>(null);

  if (stato.current === null) {
    const fermo = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    stato.current = creaStato(fermo);
  }

  // Il totale del giorno cambia (una bevuta segnata o tolta): il bicchiere sale o scende.
  useEffect(() => {
    const bicchiere = stato.current;
    if (bicchiere === null) {
      return;
    }
    nuovaPercentuale(bicchiere, percentuale);
    if (bicchiere.fermo && tela.current !== null) {
      disegnaSulCanvas(tela.current, bicchiere);
    }
  }, [percentuale]);

  // Il giro dell'animazione: un fotogramma alla volta, solo quando il bicchiere si vede.
  useEffect(() => {
    const canvas = tela.current;
    const bicchiere = stato.current;
    if (canvas === null || bicchiere === null) {
      return;
    }
    disegnaSulCanvas(canvas, bicchiere);
    if (bicchiere.fermo) {
      return;
    }
    let giro = 0;
    let ultimo = 0;
    let sulloSchermo = true;

    function fotogramma(adesso: number) {
      if (canvas === null || bicchiere === null) {
        return;
      }
      let dt = 1 / 60;
      if (ultimo > 0) {
        dt = Math.min(0.05, (adesso - ultimo) / 1000);
      }
      ultimo = adesso;
      avanza(bicchiere, dt);
      disegnaSulCanvas(canvas, bicchiere);
      giro = requestAnimationFrame(fotogramma);
    }

    function avviaOFerma() {
      const visibile = sulloSchermo && !document.hidden;
      if (visibile && giro === 0) {
        ultimo = 0;
        giro = requestAnimationFrame(fotogramma);
      }
      if (!visibile && giro !== 0) {
        cancelAnimationFrame(giro);
        giro = 0;
      }
    }

    const osservatore = new IntersectionObserver((voci) => {
      sulloSchermo = voci[0].isIntersecting;
      avviaOFerma();
    });
    osservatore.observe(canvas);
    document.addEventListener("visibilitychange", avviaOFerma);
    avviaOFerma();
    return () => {
      cancelAnimationFrame(giro);
      osservatore.disconnect();
      document.removeEventListener("visibilitychange", avviaOFerma);
    };
  }, []);

  // Trascinare: lo spostamento del dito diventa uno spostamento piccolo del bicchiere (le misure del disegno sono
  // quelle di un bicchiere largo LARGHEZZA px).
  function giu(evento: React.PointerEvent<HTMLCanvasElement>) {
    if (stato.current === null || stato.current.fermo) {
      return;
    }
    inizio.current = evento.clientX;
    evento.currentTarget.setPointerCapture(evento.pointerId);
  }

  function muovi(evento: React.PointerEvent<HTMLCanvasElement>) {
    if (stato.current === null || inizio.current === null) {
      return;
    }
    const scala = LARGHEZZA / evento.currentTarget.clientWidth;
    trascina(stato.current, (evento.clientX - inizio.current) * scala);
  }

  function su() {
    if (stato.current === null) {
      return;
    }
    inizio.current = null;
    lascia(stato.current);
  }

  return (
    <canvas
      ref={tela}
      className="bicchiere"
      width={LARGHEZZA}
      height={ALTEZZA}
      aria-hidden="true"
      onPointerDown={giu}
      onPointerMove={muovi}
      onPointerUp={su}
      onPointerCancel={su}
    />
  );
}
