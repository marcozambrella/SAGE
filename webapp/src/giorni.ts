// Il giorno scelto nelle pagine Water, Food e Medications: una striscia degli ultimi giorni, come in History.
// Nella casa demo si parte dall'ultimo giorno con dati (/demo/periodo), nella casa propria da oggi.
import { useEffect, useState } from "react";
import type { Personalizzazione, ReportGiornaliero } from "./contratti";
import {
  leggiPeriodoDemo,
  leggiPersonalizzazioneDemo,
  leggiReportGiornaliero,
  messaggioErrore,
  type GiorniDemo,
} from "./api";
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

// Casa demo: i giorni con dati, la sua personalizzazione e il giorno scelto (all'inizio l'ultimo).
export function useCasaDemo() {
  const [periodo, setPeriodo] = useState<GiorniDemo | null>(null);
  const [personalizzazione, setPersonalizzazione] = useState<Personalizzazione | null>(null);
  const [giorno, setGiorno] = useState("");
  const [errore, setErrore] = useState("");

  useEffect(() => {
    async function carica() {
      try {
        const giorniDemo = await leggiPeriodoDemo();
        setPersonalizzazione(await leggiPersonalizzazioneDemo());
        setPeriodo(giorniDemo);
        setGiorno(giorniDemo.al);
      } catch (problema) {
        setErrore(messaggioErrore(problema));
      }
    }
    carica();
  }, []);

  return {
    periodo: periodo,
    personalizzazione: personalizzazione,
    giorno: giorno,
    setGiorno: setGiorno,
    errore: errore,
  };
}

// Casa demo: il report del giorno scelto (null mentre arriva, di nuovo null quando si cambia giorno).
export function useReportDelGiorno(giorno: string) {
  const [report, setReport] = useState<ReportGiornaliero | null>(null);
  const [errore, setErrore] = useState("");

  useEffect(() => {
    async function carica() {
      if (giorno === "") {
        return;
      }
      setReport(null);
      setErrore("");
      try {
        setReport(await leggiReportGiornaliero(giorno));
      } catch (problema) {
        setErrore(messaggioErrore(problema));
      }
    }
    carica();
  }, [giorno]);

  return { report: report, errore: errore };
}
