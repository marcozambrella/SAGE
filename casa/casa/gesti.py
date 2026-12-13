"""Il modello dei gesti (Marco, 13/12): dato un gesto mano alla bocca, dice se è una bevuta, una pillola, un boccone o
niente (gesto finto). Allenato da allenamento/allena_gesti_casa.py sui video di Marco; qui le dieci misure del gesto
(le stesse dell'allenamento) e il modello, una regressione logistica: pochi numeri in un JSON, basta numpy.
"""

import json

import numpy as np

from casa.percezione import Persona
from casa.scheletro import GOMITO_DX, GOMITO_SX, NASO, POLSO_DX, POLSO_SX, SPALLA_DX, SPALLA_SX

PESI_GESTI = "pesi/gesti_casa.json"
SECONDI_INTORNO = 1.0    # lo scheletro da tanto prima a tanto dopo il gesto
LONTANO = 10.0           # distanza di un punto che non si vede
VISIBILE = 0.3


def scheletro_normalizzato(punti: np.ndarray) -> np.ndarray | None:
    """Punti (17, 3) centrati tra le spalle e divisi per la larghezza delle spalle; None senza le due spalle."""
    if punti[SPALLA_SX, 2] < VISIBILE or punti[SPALLA_DX, 2] < VISIBILE:
        return None
    centro = (punti[SPALLA_SX, :2] + punti[SPALLA_DX, :2]) / 2
    larghezza = float(np.linalg.norm(punti[SPALLA_SX, :2] - punti[SPALLA_DX, :2]))
    if larghezza < 1:
        return None
    xy = (punti[:, :2] - centro) / larghezza
    # i punti non visti valgono 0 (al centro delle spalle) con la loro visibilità accanto
    visibili = punti[:, 2:3] >= VISIBILE
    return np.concatenate([xy * visibili, visibili.astype(np.float32)], axis=1)  # (17, 3)


def distanza_dal_naso(scheletro: np.ndarray, punto: int) -> float:
    """Distanza (in larghezze di spalle) del punto dal naso; grande se uno dei due non si vede."""
    if scheletro[NASO, 2] == 0 or scheletro[punto, 2] == 0:
        return LONTANO
    return float(np.linalg.norm(scheletro[punto, :2] - scheletro[NASO, :2]))


def misure_del_gesto(scheletri: list[np.ndarray], durata: float, quota_contenitore: float) -> np.ndarray | None:
    """Dieci misure del gesto dagli scheletri normalizzati da 1 s prima a 1 s dopo (70 esempi non bastano per lo
    scheletro intero: il modello lo imparava a memoria). None con meno di 3 scheletri."""
    if len(scheletri) < 3:
        return None
    vicinanze = []       # la mano più vicina al naso, per fotogramma
    due_mani = 0
    gomiti = []          # il gomito più alto (y più piccola), per fotogramma
    nasi = []
    lati = []            # di quanto la mano più vicina è di lato rispetto al naso
    mani_vicine = []     # il punto della mano più vicina, per la velocità
    for scheletro in scheletri:
        sinistra = distanza_dal_naso(scheletro, POLSO_SX)
        destra = distanza_dal_naso(scheletro, POLSO_DX)
        vicinanze.append(min(sinistra, destra))
        if sinistra < 1.0 and destra < 1.0:
            due_mani = due_mani + 1
        polso = POLSO_SX
        if destra < sinistra:
            polso = POLSO_DX
        mani_vicine.append(scheletro[polso, :2])
        lati.append(abs(float(scheletro[polso, 0] - scheletro[NASO, 0])))
        altezze_gomiti = []
        for gomito in (GOMITO_SX, GOMITO_DX):
            if scheletro[gomito, 2] > 0:
                altezze_gomiti.append(float(scheletro[gomito, 1]))
        if len(altezze_gomiti) > 0:
            gomiti.append(min(altezze_gomiti))
        if scheletro[NASO, 2] > 0:
            nasi.append(float(scheletro[NASO, 1]))
    velocita = [0.0]
    for indice in range(1, len(mani_vicine)):
        velocita.append(float(np.linalg.norm(mani_vicine[indice] - mani_vicine[indice - 1])))
    if len(gomiti) == 0:
        gomiti = [0.0]
    if len(nasi) == 0:
        nasi = [0.0]
    vicine = np.array(vicinanze)
    misure = [durata, float(vicine.min()), float(np.median(vicine)), float((vicine < 0.6).mean()),
              due_mani / len(scheletri), min(gomiti), max(nasi) - min(nasi), float(np.median(lati)),
              max(velocita), quota_contenitore]
    return np.array(misure, np.float32)


class ModelloGesti:
    """La regressione logistica allenata: pesi (classi × misure), scarto e media delle misure."""

    def __init__(self, percorso: str):
        with open(percorso, encoding="utf-8") as file:
            dati = json.load(file)
        self.classi = dati["classi"]
        self.pesi = np.array(dati["pesi"], np.float32)
        self.bias = np.array(dati["bias"], np.float32)
        self.media = np.array(dati["media"], np.float32)
        self.scarto = np.array(dati["scarto"], np.float32)

    def classe(self, misure: np.ndarray) -> str:
        punteggi = self.pesi @ ((misure - self.media) / self.scarto) + self.bias
        return self.classi[int(np.argmax(punteggi))]


def scheletri_intorno(storia: list[tuple[float, Persona]], inizio: float, fine: float) -> list[np.ndarray]:
    """Gli scheletri normalizzati della storia (secondi, persona) da SECONDI_INTORNO prima dell'inizio a tanto dopo
    la fine del gesto."""
    scheletri = []
    for secondi, persona in storia:
        if secondi < inizio - SECONDI_INTORNO or secondi > fine + SECONDI_INTORNO:
            continue
        scheletro = scheletro_normalizzato(persona.keypoint)
        if scheletro is not None:
            scheletri.append(scheletro)
    return scheletri
