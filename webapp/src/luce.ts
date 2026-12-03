// Il riflesso lucido delle superfici gonfiabili segue il puntatore (gonfiabile.css): si aggiornano le variabili
// --luce-x e --luce-y della superficie sotto il mouse. Niente sul telefono (il dito copre la luce) e niente con
// "riduci movimento".
const SUPERFICI = ".pulsante, .giorno-pallina, .bolla-giorno, .logo-grande, .scheda, .striscia-demo, .barra-basso";

function segui(evento: PointerEvent) {
  if (evento.pointerType !== "mouse") {
    return;
  }
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    return;
  }
  if (!(evento.target instanceof Element)) {
    return;
  }
  const superficie = evento.target.closest(SUPERFICI);
  if (!(superficie instanceof HTMLElement)) {
    return;
  }
  const box = superficie.getBoundingClientRect();
  // Il riflesso resta sulla bombatura, mai sul bordo.
  const x = Math.min(75, Math.max(25, ((evento.clientX - box.left) / box.width) * 100));
  const y = Math.min(60, Math.max(14, ((evento.clientY - box.top) / box.height) * 100));
  superficie.style.setProperty("--luce-x", x + "%");
  superficie.style.setProperty("--luce-y", y + "%");
}

export function accendiLuce() {
  document.addEventListener("pointermove", segui, { passive: true });
}
