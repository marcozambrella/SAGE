// Foto di scatola e blister dei farmaci (D15), rimpicciolite: una foto da 640 px in JPEG pesa circa 50-80 KB.
// Si salvano sul server della casa del cliente (Marco, 06/12: il programma di casa le scarica da lì) e restano anche
// nel browser, così non si riscaricano a ogni pagina.
import { useEffect, useState } from "react";
import { leggiFotoFarmaco } from "./api";
import { leggiFoto, salvaFoto } from "./salvataggio";

// Lato più lungo della foto salvata, in pixel, e qualità del JPEG (da 0 a 1).
const LATO_MASSIMO = 640;
const QUALITA_JPEG = 0.7;

// Legge il file scelto dal telefono o dal computer e lo restituisce rimpicciolito, come testo "data:image/jpeg;...".
export async function rimpicciolisciFoto(file: File): Promise<string> {
  const immagine = await createImageBitmap(file);
  let scala = 1;
  const latoLungo = Math.max(immagine.width, immagine.height);
  if (latoLungo > LATO_MASSIMO) {
    scala = LATO_MASSIMO / latoLungo;
  }
  const larghezza = Math.round(immagine.width * scala);
  const altezza = Math.round(immagine.height * scala);

  const tela = document.createElement("canvas");
  tela.width = larghezza;
  tela.height = altezza;
  const pennello = tela.getContext("2d");
  if (pennello === null) {
    throw new Error("This browser can't resize photos.");
  }
  pennello.drawImage(immagine, 0, 0, larghezza, altezza);
  immagine.close();
  return tela.toDataURL("image/jpeg", QUALITA_JPEG);
}

// La foto di un farmaco: dal browser se c'è già, altrimenti dal server (solo casa del cliente; la casa demo non ha
// foto), che poi resta nel browser. null finché non c'è.
export function useFotoFarmaco(demo: boolean, id: string): string | null {
  const [immagine, setImmagine] = useState<string | null>(leggiFoto(id));

  useEffect(() => {
    if (demo || immagine !== null) {
      return;
    }
    let fermato = false;
    async function carica() {
      try {
        const letta = await leggiFotoFarmaco(id);
        salvaFoto(id, letta);
        if (!fermato) {
          setImmagine(letta);
        }
      } catch {
        // Foto non trovata sul server: non si mostra.
      }
    }
    carica();
    return () => {
      fermato = true;
    };
  }, [demo, id, immagine]);

  return immagine;
}
