// Il filtro dell'argilla piatta della campanella (Marco, 04/12), usato anche dalla pizza di Food: colore pieno, solo
// un filo di luce dentro il bordo in alto e di ombra dentro il bordo in basso. "passo": quanto è largo quel filo.
export default function FiltroArgilla({ id, passo }: { id: string; passo: number }) {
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
