"""Telecamera spostata (coordinatore, 09/12: nella prova a casa il "tavolo" era finito sulla finestra e il
portapillole sulla porta a vetri, con un pasto falso al 93% e un farmaco falso al 60%). Quando si salvano le zone la
pagina delle telecamere salva anche una foto della telecamera (riferimenti/<id>.jpg accanto a zone.json). SAGE Home
la confronta con quello che vede all'avvio, ogni SECONDI_TRA_CONTROLLI e all'uscita dallo standby: punti ORB,
accoppiati con il rapporto di Lowe, e un'omografia con RANSAC.

- spostamento trascurabile: niente;
- spostamento piccolo: le zone seguono la telecamera (stessa omografia sui loro punti);
- spostamento grande, o la scena non si riconosce più per CONTROLLI_INCERTI_PER_DIRE_SPOSTATA controlli di fila: gli
  analizzatori che vivono di zone si fermano e la finestra chiede una volta di ridisegnarle.

Soglie e numeri su video pubblici in BENCHMARKS.md ("Camera moved").
"""

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from contratti.configurazione import Zona

LARGHEZZA_CONTROLLO = 640          # le immagini si confrontano a questa larghezza (anche la foto salvata)
PUNTI_ORB = 1000
# soglia del rilevatore di angoli FAST dentro ORB (20 di base): più bassa trova punti anche sui muri chiari di casa
SOGLIA_FAST = 7
RAPPORTO_DI_LOWE = 0.75            # come nel tutorial di OpenCV (Lowe 2004 proponeva 0,8)
SCARTO_RANSAC_PIXEL = 3.0          # il valore di base di OpenCV, a LARGHEZZA_CONTROLLO
ACCOPPIATI_MINIMI = 40             # punti che tornano con l'omografia: meno di così non si sa (BENCHMARKS.md)
# fuori dalle persone: sotto (buio, muro bianco, qualcuno davanti alla telecamera) un confronto fallito non dice niente
PUNTI_PER_UNA_SCENA_CON_DETTAGLI = 200
SPOSTAMENTO_TRASCURABILE = 0.01    # angoli dell'immagine spostati di meno dell'1% della sua misura
SPOSTAMENTO_PICCOLO_MASSIMO = 0.10
# un'omografia "piccola" deve restare quasi uno spostamento con un po' di zoom: area tra 0,8 e 1,25 volte
AREA_MINIMA = 0.8
AREA_MASSIMA = 1.25
CONTROLLI_INCERTI_PER_DIRE_SPOSTATA = 3
# Uno spostamento vale solo se due controlli di fila sono d'accordo (angoli entro il 2%): con poca trama e gente che
# passa un controllo da solo può dare un'omografia a caso (video pubblico di un corridoio, BENCHMARKS.md).
ACCORDO_TRA_CONTROLLI = 0.02
CARTELLA_RIFERIMENTI = "riferimenti"
ANGOLI = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], np.float32)


@dataclass
class Esito:
    tipo: str                         # "ferma", "poco", "molto" o "incerto"
    omografia: np.ndarray | None      # dal riferimento a adesso, in coordinate da 0 a 1
    spostamento: float                # quanto si sono spostati gli angoli, frazione della misura dell'immagine
    accoppiati: int


def grigia_piccola(immagine: np.ndarray) -> np.ndarray:
    grigia = immagine
    if immagine.ndim == 3:
        grigia = cv2.cvtColor(immagine, cv2.COLOR_BGR2GRAY)
    altezza = round(grigia.shape[0] * LARGHEZZA_CONTROLLO / grigia.shape[1])
    return cv2.resize(grigia, (LARGHEZZA_CONTROLLO, altezza), interpolation=cv2.INTER_AREA)


def percorso_riferimento(cartella: Path, telecamera_id: str) -> Path:
    return cartella / CARTELLA_RIFERIMENTI / (telecamera_id + ".jpg")


def salva_riferimento(cartella: Path, telecamera_id: str, immagine: np.ndarray) -> None:
    """La foto della telecamera quando si salvano le zone, piccola e in grigio (basta per il confronto)."""
    percorso = percorso_riferimento(cartella, telecamera_id)
    percorso.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(percorso), grigia_piccola(immagine), [cv2.IMWRITE_JPEG_QUALITY, 90])


def leggi_riferimento(cartella: Path, telecamera_id: str) -> np.ndarray | None:
    percorso = percorso_riferimento(cartella, telecamera_id)
    if not percorso.exists():
        return None
    return cv2.imread(str(percorso), cv2.IMREAD_GRAYSCALE)


def misura_dello_spostamento(omografia: np.ndarray) -> tuple[float, float]:
    """Quanto si spostano gli angoli dell'immagine (il massimo) e quanto cambia l'area del fotogramma."""
    angoli = cv2.perspectiveTransform(ANGOLI.reshape(-1, 1, 2), omografia).reshape(-1, 2)
    spostamento = float(np.linalg.norm(angoli - ANGOLI, axis=1).max())
    area = abs(float(cv2.contourArea(angoli)))
    return spostamento, area


class ControlloSpostamento:
    """Il confronto di una telecamera con la sua foto di riferimento."""

    def __init__(self, riferimento: np.ndarray):
        self.orb = cv2.ORB_create(PUNTI_ORB, fastThreshold=SOGLIA_FAST)
        self.riferimento = grigia_piccola(riferimento)
        self.punti, self.descrittori = self.orb.detectAndCompute(self.riferimento, None)
        self.incerti_di_fila = 0
        self.precedente = None   # l'esito del controllo prima

    def controlla(self, immagine: np.ndarray, persone: list | None = None) -> Esito | None:
        """L'esito su cui agire: "ferma" subito, "poco" e "molto" solo se il controllo prima diceva lo stesso (per
        "poco" con la stessa omografia). None: niente da fare per ora (si ricontrolla presto)."""
        esito = self.confronta(immagine, persone)
        precedente = self.precedente
        self.precedente = esito
        if esito.tipo == "ferma":
            return esito
        if esito.tipo == "molto" and esito.omografia is None:
            # la scena non si riconosce da CONTROLLI_INCERTI_PER_DIRE_SPOSTATA controlli di fila: già confermato
            return esito
        if esito.tipo == "incerto" or precedente is None or precedente.tipo != esito.tipo:
            return None
        if esito.tipo == "poco" and differenza(esito.omografia, precedente.omografia) > ACCORDO_TRA_CONTROLLI:
            return None
        return esito

    def confronta(self, immagine: np.ndarray, persone: list | None = None) -> Esito:
        """persone: box x1, y1, x2, y2 in pixel di chi si vede adesso; i loro punti non contano (si muovono loro, non
        la telecamera)."""
        adesso = grigia_piccola(immagine)
        maschera = np.full(adesso.shape, 255, np.uint8)
        if persone is not None:
            scala = adesso.shape[1] / immagine.shape[1]
            for box in persone:
                x1 = int(box[0] * scala)
                y1 = int(box[1] * scala)
                x2 = int(np.ceil(box[2] * scala))
                y2 = int(np.ceil(box[3] * scala))
                maschera[max(0, y1):max(0, y2), max(0, x1):max(0, x2)] = 0
        punti, descrittori = self.orb.detectAndCompute(adesso, maschera)
        esito = self.omografia(adesso, punti, descrittori)
        if esito.tipo != "incerto":
            self.incerti_di_fila = 0
            return esito
        # la scena non si riconosce: spostata solo se ha dettagli (non è buio) e succede più volte di fila
        if len(punti) < PUNTI_PER_UNA_SCENA_CON_DETTAGLI:
            return esito
        self.incerti_di_fila = self.incerti_di_fila + 1
        if self.incerti_di_fila >= CONTROLLI_INCERTI_PER_DIRE_SPOSTATA:
            return Esito("molto", None, 1.0, esito.accoppiati)
        return esito

    def omografia(self, adesso: np.ndarray, punti: tuple, descrittori: np.ndarray | None) -> Esito:
        if self.descrittori is None or descrittori is None or len(punti) < 2:
            return Esito("incerto", None, 0.0, 0)
        accoppiatore = cv2.BFMatcher(cv2.NORM_HAMMING)
        coppie = accoppiatore.knnMatch(self.descrittori, descrittori, k=2)
        buone = []
        for coppia in coppie:
            if len(coppia) == 2 and coppia[0].distance < RAPPORTO_DI_LOWE * coppia[1].distance:
                buone.append(coppia[0])
        if len(buone) < ACCOPPIATI_MINIMI:
            return Esito("incerto", None, 0.0, len(buone))
        prima = []
        dopo = []
        for coppia in buone:
            prima.append(self.punti[coppia.queryIdx].pt)
            dopo.append(punti[coppia.trainIdx].pt)
        prima = np.array(prima, np.float32).reshape(-1, 1, 2)
        dopo = np.array(dopo, np.float32).reshape(-1, 1, 2)
        omografia, tenuti = cv2.findHomography(prima, dopo, cv2.RANSAC, SCARTO_RANSAC_PIXEL)
        if omografia is None:
            return Esito("incerto", None, 0.0, 0)
        accoppiati = int(tenuti.sum())
        if accoppiati < ACCOPPIATI_MINIMI:
            return Esito("incerto", None, 0.0, accoppiati)
        # in coordinate da 0 a 1: le zone sono così
        scala_prima = np.diag([self.riferimento.shape[1], self.riferimento.shape[0], 1.0])
        scala_dopo = np.diag([1 / adesso.shape[1], 1 / adesso.shape[0], 1.0])
        normale = scala_dopo @ omografia @ scala_prima
        normale = normale / normale[2, 2]
        spostamento, area = misura_dello_spostamento(normale)
        if spostamento <= SPOSTAMENTO_TRASCURABILE:
            return Esito("ferma", normale, spostamento, accoppiati)
        if spostamento <= SPOSTAMENTO_PICCOLO_MASSIMO and AREA_MINIMA <= area <= AREA_MASSIMA:
            return Esito("poco", normale, spostamento, accoppiati)
        return Esito("molto", normale, spostamento, accoppiati)


def differenza(prima: np.ndarray, dopo: np.ndarray) -> float:
    """Quanto due omografie portano in posti diversi gli angoli dell'immagine (il massimo)."""
    angoli = ANGOLI.reshape(-1, 1, 2)
    con_prima = cv2.perspectiveTransform(angoli, prima).reshape(-1, 2)
    con_dopo = cv2.perspectiveTransform(angoli, dopo).reshape(-1, 2)
    return float(np.linalg.norm(con_prima - con_dopo, axis=1).max())


def zone_spostate(zone: list, omografia: np.ndarray) -> list:
    """Le zone portate dove sono adesso, dentro l'immagine."""
    nuove = []
    for zona in zone:
        punti = np.array(zona.punti, np.float32).reshape(-1, 1, 2)
        spostati = cv2.perspectiveTransform(punti, omografia).reshape(-1, 2)
        spostati = np.clip(spostati, 0.0, 1.0)
        lista = []
        for punto in spostati:
            lista.append([round(float(punto[0]), 4), round(float(punto[1]), 4)])
        nuove.append(Zona(id=zona.id, tipo=zona.tipo, punti=lista))
    return nuove
