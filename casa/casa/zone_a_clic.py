"""Zone delle telecamere disegnate cliccando sull'immagine (Marco, 06/12): porta, letto, tavolo, portapillole, bagno.

Uso, nella cartella del programma di casa:
    uv run python -m casa.zone_a_clic --configurazione configurazione.json
Per ogni telecamera si apre una finestra con un fotogramma preso dalla sua sorgente. Tasti:
    1 porta, 2 letto, 3 tavolo, 4 portapillole, 5 bagno   tipo della prossima zona
    clic sinistro                                        aggiunge un punto
    Invio                                                chiude la zona (almeno 3 punti)
    Backspace                                            toglie l'ultimo punto, o l'ultima zona se non ci sono punti
    N                                                    salva e passa alla telecamera dopo
    Esc                                                  salva ed esce
Le zone vanno in zone.json (si salva a ogni zona chiusa), che il programma di casa legge all'avvio.
"""

import argparse
from dataclasses import dataclass, field

import cv2
import numpy as np

from contratti.configurazione import TelecameraLocale, Zona

from casa.configurazione import leggi_configurazione, leggi_zone, salva_zone
from casa.sorgenti import nuova_cattura

TIPI_PER_TASTO = {"1": "porta", "2": "letto", "3": "tavolo", "4": "portapillole", "5": "bagno"}
# i nomi che vede la famiglia nella finestra (testi per l'utente in inglese)
NOMI_DEI_TIPI = {
    "porta": "front door",
    "letto": "bed",
    "tavolo": "table",
    "portapillole": "pill box",
    "bagno": "bathroom door",
}
# colori BGR per tipo, come nella web app
COLORI = {
    "porta": (60, 60, 220),
    "letto": (200, 140, 90),
    "tavolo": (80, 170, 80),
    "portapillole": (180, 90, 180),
    "bagno": (190, 170, 60),
}
# l'immagine si mostra al massimo così larga: le coordinate si salvano da 0 a 1, quindi la grandezza non conta
LARGHEZZA_FINESTRA = 1280
# le webcam danno qualche fotogramma scuro appena aperte
FOTOGRAMMI_DA_SALTARE = 10
TASTO_INVIO = (10, 13)
TASTO_BACKSPACE = (8, 127)
TASTO_ESC = 27


@dataclass
class Disegno:
    """Quello che si sta disegnando su una telecamera."""

    tipo: str = "porta"
    # punti della zona in corso, da 0 a 1
    punti: list[list[float]] = field(default_factory=list)
    zone: list[Zona] = field(default_factory=list)
    larghezza: int = 1
    altezza: int = 1


def punto_normalizzato(x: int, y: int, larghezza: int, altezza: int) -> list[float]:
    """Il clic in pixel della finestra → coordinate da 0 a 1."""
    return [round(x / larghezza, 4), round(y / altezza, 4)]


def nuova_zona(tipo: str, punti: list[list[float]], zone: list[Zona]) -> Zona:
    """Id unico nella telecamera: "porta-1", "porta-2"..."""
    ids = []
    for zona in zone:
        ids.append(zona.id)
    numero = 1
    while tipo + "-" + str(numero) in ids:
        numero = numero + 1
    return Zona(id=tipo + "-" + str(numero), tipo=tipo, punti=punti)


def al_clic(evento: int, x: int, y: int, flag: int, disegno: Disegno) -> None:
    if evento == cv2.EVENT_LBUTTONDOWN:
        disegno.punti.append(punto_normalizzato(x, y, disegno.larghezza, disegno.altezza))


def in_pixel(punti: list[list[float]], larghezza: int, altezza: int) -> np.ndarray:
    return (np.array(punti, np.float32) * np.array([larghezza, altezza], np.float32)).astype(np.int32)


def disegna(immagine: np.ndarray, disegno: Disegno, nome: str) -> np.ndarray:
    tela = immagine.copy()
    larghezza = disegno.larghezza
    altezza = disegno.altezza
    for zona in disegno.zone:
        poligono = in_pixel(zona.punti, larghezza, altezza)
        velo = tela.copy()
        cv2.fillPoly(velo, [poligono], COLORI[zona.tipo])
        tela = cv2.addWeighted(velo, 0.3, tela, 0.7, 0)
        cv2.polylines(tela, [poligono], True, COLORI[zona.tipo], 2)
        nome_zona = NOMI_DEI_TIPI[zona.tipo]
        cv2.putText(tela, nome_zona, tuple(poligono[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    if len(disegno.punti) > 0:
        punti = in_pixel(disegno.punti, larghezza, altezza)
        cv2.polylines(tela, [punti], False, COLORI[disegno.tipo], 2)
        for punto in punti:
            cv2.circle(tela, tuple(punto), 4, COLORI[disegno.tipo], -1)
    righe = [
        nome + "  -  next zone: " + NOMI_DEI_TIPI[disegno.tipo],
        # righe corte: devono stare anche sull'immagine di una webcam larga 640 pixel
        "1 front door  2 bed  3 table  4 pill box  5 bathroom door",
        "click: corner | Enter: close zone | Backspace: undo",
        "N: next camera | Esc: save and quit",
    ]
    # fascia scura dietro le scritte: con OpenCV 5 un contorno nero più spesso non combacia con il testo
    fascia = tela.copy()
    cv2.rectangle(fascia, (0, 0), (tela.shape[1], 12 + 24 * len(righe)), (0, 0, 0), -1)
    tela = cv2.addWeighted(fascia, 0.55, tela, 0.45, 0)
    for numero, riga in enumerate(righe):
        posizione = (10, 25 + 24 * numero)
        cv2.putText(tela, riga, posizione, cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
    return tela


def fotogramma_della_telecamera(telecamera: TelecameraLocale) -> np.ndarray | None:
    """Un fotogramma dalla sorgente, rimpicciolito per la finestra. None se la telecamera non risponde."""
    cattura = nuova_cattura(telecamera.sorgente)
    immagine = None
    for _ in range(FOTOGRAMMI_DA_SALTARE):
        letto, fotogramma = cattura.read()
        if letto:
            immagine = fotogramma
    cattura.release()
    if immagine is None:
        return None
    altezza, larghezza = immagine.shape[:2]
    if larghezza > LARGHEZZA_FINESTRA:
        nuova_altezza = round(altezza * LARGHEZZA_FINESTRA / larghezza)
        immagine = cv2.resize(immagine, (LARGHEZZA_FINESTRA, nuova_altezza))
    return immagine


def aggiorna_zone(percorso: str, tutte: dict[str, list[Zona]], telecamera_id: str, zone: list[Zona]) -> None:
    """zone.json con le zone di questa telecamera (le altre restano)."""
    tutte[telecamera_id] = list(zone)
    salva_zone(percorso, tutte)


def disegna_telecamera(telecamera: TelecameraLocale, percorso: str, tutte: dict[str, list[Zona]]) -> bool:
    """Apre la finestra della telecamera e salva le zone in zone.json a ogni zona chiusa o tolta. False se si è
    premuto Esc (fine), True per passare alla prossima."""
    immagine = fotogramma_della_telecamera(telecamera)
    if immagine is None:
        print("camera " + telecamera.nome + ": no picture from its address (check it on the Cameras page), skipping it")
        return True
    esistenti = []
    if telecamera.id in tutte:
        esistenti = tutte[telecamera.id]
    disegno = Disegno(zone=list(esistenti), larghezza=immagine.shape[1], altezza=immagine.shape[0])
    nome = "SAGE zones - " + telecamera.nome
    cv2.namedWindow(nome, cv2.WINDOW_AUTOSIZE)
    cv2.setMouseCallback(nome, al_clic, disegno)
    avanti = True
    while True:
        cv2.imshow(nome, disegna(immagine, disegno, telecamera.nome))
        tasto = cv2.waitKey(30) & 0xFF
        # finestra chiusa con la X: come N
        if cv2.getWindowProperty(nome, cv2.WND_PROP_VISIBLE) < 1:
            break
        if tasto == 255:
            continue
        lettera = chr(tasto).lower()
        if lettera in TIPI_PER_TASTO:
            disegno.tipo = TIPI_PER_TASTO[lettera]
            disegno.punti = []
        elif tasto in TASTO_INVIO and len(disegno.punti) >= 3:
            disegno.zone.append(nuova_zona(disegno.tipo, disegno.punti, disegno.zone))
            disegno.punti = []
            aggiorna_zone(percorso, tutte, telecamera.id, disegno.zone)
        elif tasto in TASTO_BACKSPACE:
            if len(disegno.punti) > 0:
                disegno.punti.pop()
            elif len(disegno.zone) > 0:
                disegno.zone.pop()
                aggiorna_zone(percorso, tutte, telecamera.id, disegno.zone)
        elif lettera == "n":
            break
        elif tasto == TASTO_ESC:
            avanti = False
            break
    cv2.destroyWindow(nome)
    print(telecamera.nome + ": " + str(len(disegno.zone)) + " zones saved in " + percorso)
    return avanti


def main(argomenti: list | None = None) -> None:
    lettore = argparse.ArgumentParser(description="Disegna le zone delle telecamere di SAGE")
    lettore.add_argument("--configurazione", default="configurazione.json", help="file delle telecamere")
    lettore.add_argument("--zone", default="zone.json", help="dove salvare le zone")
    lettore.add_argument("--telecamera", help="id di una sola telecamera (di base tutte)")
    scelte = lettore.parse_args(argomenti)

    configurazione = leggi_configurazione(scelte.configurazione)
    tutte = leggi_zone(scelte.zone)
    for telecamera in configurazione.telecamere:
        if scelte.telecamera is not None and telecamera.id != scelte.telecamera:
            continue
        avanti = disegna_telecamera(telecamera, scelte.zone, tutte)
        if not avanti:
            break


if __name__ == "__main__":
    main()
