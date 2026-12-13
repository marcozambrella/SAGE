// Il giorno scelto nelle pagine Water, Food e Medications: una striscia degli ultimi giorni, come in History.
// Nella casa demo si parte dall'ultimo giorno con dati (/demo/periodo), nella casa del cliente da oggi.
import { useEffect, useState } from "react";
import type { Personalizzazione, ReportGiornaliero } from "./contratti";
import { leggiPeriodo, leggiPersonalizzazione, leggiReportGiornaliero, messaggioErrore, type GiorniCasa } from "./api";
import { spostaGiorno } from "./formato";

// Quanti giorni si possono scegliere nella striscia in alto.
export const GIORNI_NELLA_STRISCIA = 14;

// I giorni della striscia dal più recente ("ultimo"), senza andare prima di "primo" ("" = nessun limite).
export function giorniDellaStriscia(ultimo: string, primo: string): string[] {
  const giorni: string[] = [];
  for (let i = 0; i < GIORNI_NELLA_STRISCIA; i++) {
    const giorno = spostaGiorno(ultimo, -i);
    if (primo === "" || giorno >= primo) {
      giorni.push(giorno);
    }
  }
  return giorni;
}

// I giorni da mostrare, la personalizzazione della casa e il giorno scelto (all'inizio l'ultimo).
export function useCasa(demo: boolean) {
  const [periodo, setPeriodo] = useState<GiorniCasa | null>(null);
  const [personalizzazione, setPersonalizzazione] = useState<Personalizzazione | null>(null);
  const [giorno, setGiorno] = useState("");
  const [errore, setErrore] = useState("");

  useEffect(() => {
    async function carica() {
      try {
        const giorni = await leggiPeriodo(demo);
        setPersonalizzazione(await leggiPersonalizzazione(demo));
        setPeriodo(giorni);
        setGiorno(giorni.al);
      } catch (problema) {
        setErrore(messaggioErrore(problema));
      }
    }
    carica();
  }, [demo]);

  return {
    periodo: periodo,
    personalizzazione: personalizzazione,
    giorno: giorno,
    setGiorno: setGiorno,
    errore: errore,
  };
}

// Il report del giorno scelto (null mentre arriva, di nuovo null quando si cambia giorno).
export function useReportDelGiorno(demo: boolean, giorno: string) {
  const [report, setReport] = useState<ReportGiornaliero | null>(null);
  const [errore, setErrore] = useState("");
  // cambia quando la famiglia risponde alla clip di una pillola possibile: il report si rilegge
  const [versione, setVersione] = useState(0);

  useEffect(() => {
    async function carica() {
      if (giorno === "") {
        return;
      }
      setReport(null);
      setErrore("");
      try {
        setReport(await leggiReportGiornaliero(demo, giorno));
      } catch (problema) {
        setErrore(messaggioErrore(problema));
      }
    }
    carica();
  }, [demo, giorno, versione]);

  function ricarica() {
    setVersione(versione + 1);
  }

  return { report: report, errore: errore, ricarica: ricarica };
}
