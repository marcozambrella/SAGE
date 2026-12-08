"""Controllo leggero dei pixel per lo standby di una telecamera (Marco, 02/12: "crei uno stato di standby dove
controlli solo se i pixel sono cambiati (a ritmo pieno); se cambiano torni normale").

A ogni fotogramma letto (10 al secondo) l'immagine si rimpicciolisce e diventa grigia; si conta la parte dei pixel
che differisce da quella dell'ultimo cambiamento. Il confronto è con l'ultimo fotogramma cambiato e non con quello
subito prima: un movimento lento (chi si alza piano dal letto) cambia poco da un fotogramma all'altro ma si somma
(sui video di test pubblici il confronto con il fotogramma prima perde molto più movimento). La scena è ferma se
nessun fotogramma cambia per SECONDI_FERMA_PER_STANDBY: allora, se nessun analizzatore aspetta qualcosa, la telecamera
va in standby (principale.py). Su un fotogramma 1080p costa circa 2,5 ms (quasi tutto il rimpicciolimento); in standby
la parte più grossa del calcolo resta la lettura del video (sorgenti.py).

Limite: una televisione accesa, una finestra con le foglie mosse dal vento o una luce che lampeggia cambiano i pixel
e tengono la telecamera sveglia (niente zone da ignorare, scelta del coordinatore).
"""

import cv2
import numpy as np

# Soglie scelte sui video pubblici, mai su quelli di Marco: 86 video di test delle cadute (CAUCAFall, GMDCSA24, Le2i)
# e 6 Intel sample-videos, con gli scheletri della posa come verità. Con queste nessun movimento perso in standby (solo
# 0,1 s in cui la posa perdeva la persona ferma) e standby nell'8,5% del tempo degli Intel; con il confronto con il
# fotogramma prima, a pari standby, si perdevano decine di secondi di movimento. Soglie più larghe (25 livelli o
# l'1% dei pixel) danno più standby ma perdono movimenti veri
LARGHEZZA_PICCOLA = 64     # pixel; l'altezza segue le proporzioni del fotogramma
SOGLIA_PIXEL = 15          # livelli di grigio: un pixel è cambiato se differisce di più
QUOTA_CAMBIATA = 0.003     # parte dei pixel cambiati oltre la quale il fotogramma è cambiato
SECONDI_FERMA_PER_STANDBY = 3.0


def immagine_piccola(immagine: np.ndarray) -> np.ndarray:
    """Fotogramma BGR → immagine piccola in grigi (int16, per fare le differenze senza traboccare)."""
    altezza = immagine.shape[0]
    larghezza = immagine.shape[1]
    altezza_piccola = max(1, round(LARGHEZZA_PICCOLA * altezza / larghezza))
    # INTER_AREA fa la media dei pixel di ogni blocco: il rumore della telecamera si smorza
    piccola = cv2.resize(immagine, (LARGHEZZA_PICCOLA, altezza_piccola), interpolation=cv2.INTER_AREA)
    grigia = cv2.cvtColor(piccola, cv2.COLOR_BGR2GRAY)
    return grigia.astype(np.int16)


def quota_cambiata(prima: np.ndarray, dopo: np.ndarray) -> float:
    """Parte dei pixel che differiscono di più di SOGLIA_PIXEL tra due immagini piccole."""
    cambiati = np.abs(dopo - prima) > SOGLIA_PIXEL
    return float(cambiati.mean())


class ControlloPixel:
    """Il controllo dei pixel di una telecamera."""

    def __init__(self):
        self.riferimento = None    # immagine piccola dell'ultimo fotogramma cambiato
        self.ferma_da = None       # secondi della sorgente dell'ultimo cambiamento
        self.da_rinnovare = False  # il prossimo fotogramma diventa il riferimento senza contare come cambiato

    def nuovo_riferimento(self) -> None:
        """Si passa al flusso piccolo: lo stesso istante nei due flussi differisce un poco (misura, compressione),
        quindi il primo fotogramma piccolo fa da riferimento e non sveglia la telecamera."""
        self.da_rinnovare = True

    def guarda(self, immagine: np.ndarray, secondi: float) -> bool:
        """True se il fotogramma è cambiato rispetto all'ultimo cambiato (il primo lo è sempre)."""
        piccola = immagine_piccola(immagine)
        if self.da_rinnovare:
            self.riferimento = piccola
            self.da_rinnovare = False
            return False
        cambiata = True
        if self.riferimento is not None and self.riferimento.shape == piccola.shape:
            cambiata = quota_cambiata(self.riferimento, piccola) > QUOTA_CAMBIATA
        if cambiata:
            self.riferimento = piccola
            self.ferma_da = secondi
        return cambiata

    def segna(self, cambiata: bool, secondi: float) -> None:
        """Il confronto l'ha già fatto il thread della telecamera dal vivo (sorgenti.py, Marco 08/12): qui si tiene
        solo da quando la scena è ferma."""
        if cambiata:
            self.ferma_da = secondi

    def ferma_da_abbastanza(self, secondi: float) -> bool:
        if self.ferma_da is None:
            return False
        return secondi - self.ferma_da >= SECONDI_FERMA_PER_STANDBY
