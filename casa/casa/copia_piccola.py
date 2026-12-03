"""Copia piccola di un video registrato, da leggere in standby (sorgente_piccola della configurazione, Marco 03/12).
Si fa una volta sola per ogni video della demo; poi nella configurazione:
    "sorgente": "data/video/cucina.mp4", "sorgente_piccola": "data/video/cucina_piccola.mp4"

Uso dalla radice del repo:
    uv run python -m casa.copia_piccola data/video/cucina.mp4
La copia ha gli stessi fotogrammi al secondo e gli stessi istanti del file: il programma passa dall'uno all'altro
cercando i secondi (sorgenti.py). È larga LARGHEZZA_COPIA pixel (le telecamere vere danno di solito 640×360 nel flusso
piccolo) e si scrive con OpenCV in MPEG-4, l'unico formato .mp4 che OpenCV sa scrivere senza ffmpeg installato.
"""

import argparse
from pathlib import Path

import cv2

LARGHEZZA_COPIA = 640


def percorso_della_copia(percorso: str) -> str:
    """cucina.mp4 → cucina_piccola.mp4, nella stessa cartella."""
    originale = Path(percorso)
    return str(originale.with_name(originale.stem + "_piccola.mp4"))


def misura_della_copia(larghezza: int, altezza: int, larghezza_copia: int) -> tuple:
    """Stesse proporzioni, numeri pari (li vuole MPEG-4); un video già piccolo non si ingrandisce."""
    if larghezza <= larghezza_copia:
        larghezza_copia = larghezza
    altezza_copia = round(altezza * larghezza_copia / larghezza / 2) * 2
    larghezza_copia = round(larghezza_copia / 2) * 2
    return larghezza_copia, altezza_copia


def fai_la_copia(percorso: str, uscita: str, larghezza_copia: int) -> int:
    """Scrive la copia piccola; restituisce quanti fotogrammi ha scritto."""
    cattura = cv2.VideoCapture(percorso)
    if not cattura.isOpened():
        raise RuntimeError("video non apribile: " + percorso)
    fps = cattura.get(cv2.CAP_PROP_FPS)
    larghezza = int(cattura.get(cv2.CAP_PROP_FRAME_WIDTH))
    altezza = int(cattura.get(cv2.CAP_PROP_FRAME_HEIGHT))
    misura = misura_della_copia(larghezza, altezza, larghezza_copia)
    scrittore = cv2.VideoWriter(uscita, cv2.VideoWriter_fourcc(*"mp4v"), fps, misura)
    scritti = 0
    while True:
        riuscito, immagine = cattura.read()
        if not riuscito:
            break
        secondi = cattura.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        piccola = cv2.resize(immagine, misura, interpolation=cv2.INTER_AREA)
        # la copia ha un fotogramma ogni 1/fps secondi: il fotogramma k (a k/fps secondi) dev'essere quello del file a
        # quell'istante. Con i video a frequenza fissa si scrivono tutti una volta; con quelli del telefono, a
        # frequenza variabile, qualcuno si ripete o si salta
        while scritti / fps <= secondi + 0.5 / fps:
            scrittore.write(piccola)
            scritti = scritti + 1
    cattura.release()
    scrittore.release()
    return scritti


def main(argomenti: list | None = None) -> None:
    lettore = argparse.ArgumentParser(description="Copia piccola di un video per lo standby")
    lettore.add_argument("video")
    lettore.add_argument("--uscita", help="file della copia (di base nome_piccola.mp4 accanto al video)")
    lettore.add_argument("--larghezza", type=int, default=LARGHEZZA_COPIA, help="larghezza della copia in pixel")
    scelte = lettore.parse_args(argomenti)
    uscita = scelte.uscita
    if uscita is None:
        uscita = percorso_della_copia(scelte.video)
    scritti = fai_la_copia(scelte.video, uscita, scelte.larghezza)
    print("copia piccola: " + uscita + " (" + str(scritti) + " fotogrammi)")


if __name__ == "__main__":
    main()
