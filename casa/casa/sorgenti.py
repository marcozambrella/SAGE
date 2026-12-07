"""Sorgenti delle telecamere lette con OpenCV (D2): file video (video registrati della demo, D6), RTSP,
telefono come telecamera IP, webcam.

Ogni sorgente dà al massimo `fps` fotogrammi al secondo, ognuno con i secondi passati dall'inizio della sorgente:
il programma li trasforma in ore vere sommandoli all'ora di inizio (vedi principale.py).
Gli indirizzi delle sorgenti restano sul PC di casa: non finiscono mai negli eventi né nei messaggi (D21).
"""

from dataclasses import dataclass
import math
import queue
import threading
import time

import cv2
import numpy as np

from casa.aiuto import aiuto

PREFISSI_DAL_VIVO = ("rtsp://", "rtsps://", "http://", "https://")
# Riconnessione di un flusso dal vivo caduto: attesa che raddoppia a ogni tentativo, al massimo un minuto.
ATTESA_MINIMA_SECONDI = 1.0
ATTESA_MASSIMA_SECONDI = 60.0
# Decodifica con un filo solo: OpenCV di base ne usa uno per core, che su un video 1080p a 30 al secondo costano
# 0,26 s di CPU per secondo di video (decodifica e conversione in BGR) invece di 0,10. I pixel sono gli stessi (FFmpeg
# decodifica uguale con qualunque numero di fili). Pesa soprattutto in standby, dove la decodifica è quasi tutto.
FILI_DECODIFICA = 1
# Fotogrammi che il thread di lettura di un file può preparare prima che il ciclo li chieda: ne basta uno per non far
# aspettare il ciclo; due assorbono le differenze di tempo tra un fotogramma e l'altro senza tenere memoria inutile.
FOTOGRAMMI_IN_ANTICIPO = 2


@dataclass
class Fotogramma:
    immagine: np.ndarray  # BGR, (altezza, larghezza, 3)
    secondi: float        # dall'inizio della sorgente


def e_dal_vivo(sorgente: str) -> bool:
    """Webcam ("0", "1", ...) o flusso di rete (RTSP, telefono come telecamera IP); altrimenti è un file video."""
    if sorgente.isdigit():
        return True
    for prefisso in PREFISSI_DAL_VIVO:
        if sorgente.startswith(prefisso):
            return True
    return False


def nuova_cattura(sorgente: str) -> cv2.VideoCapture:
    """Apre la sorgente con OpenCV (può non riuscire: va controllato isOpened)."""
    if sorgente.isdigit():
        return cv2.VideoCapture(int(sorgente))
    return cv2.VideoCapture(sorgente, cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, FILI_DECODIFICA])


def apri_cattura(sorgente: str, telecamera_id: str) -> cv2.VideoCapture:
    cattura = nuova_cattura(sorgente)
    if not cattura.isOpened():
        # solo l'id nel messaggio: l'indirizzo può contenere utente e password della telecamera
        raise RuntimeError("camera " + telecamera_id + ": its video address cannot be opened")
    return cattura


class VideoRegistrato:
    """File video: si prende un fotogramma ogni 1/fps secondi del video, senza aspettare il tempo vero
    (si elabora veloce quanto la CPU, D23). Il tempo viene dal file, quindi vale anche per i video del telefono
    con frequenza variabile.

    Un thread legge il file mentre il ciclo lavora (coordinatore, 03/12): così la decodifica, fatta con un filo solo
    per spendere meno CPU, avviene mentre si controllano i pixel o girano i modelli sul fotogramma di adesso, invece
    di aspettare. I fotogrammi arrivano a `leggi` tutti e nello stesso ordine di prima: ritorni indietro, notte e
    standby lavorano sui fotogrammi già letti e non cambiano."""

    def __init__(self, percorso: str, fps: float, telecamera_id: str, da_secondi: float = 0.0):
        self.cattura = apri_cattura(percorso, telecamera_id)
        self.passo = 1.0 / fps
        self.prossimo_secondo = 0.0
        if da_secondi > 0:
            # si parte da un istante del file (passaggio tra file grande e copia piccola). La ricerca di OpenCV può
            # fermarsi un fotogramma prima o dopo: si va un secondo prima e i fotogrammi prima del turno si saltano
            self.cattura.set(cv2.CAP_PROP_POS_MSEC, max(0.0, da_secondi - 1.0) * 1000)
            # il turno in cui cade da_secondi, sulla stessa griglia (k × passo) della lettura dall'inizio: così si
            # prendono gli stessi istanti che si sarebbero presi leggendo il file da capo
            self.prossimo_secondo = math.floor((da_secondi + 0.001) / self.passo) * self.passo
        self.finita = False              # la usa solo il ciclo: True dopo aver ricevuto la fine del video
        # coda piccola: il thread va avanti al massimo di FOTOGRAMMI_IN_ANTICIPO e poi aspetta, senza buttarne
        self.coda = queue.Queue(maxsize=FOTOGRAMMI_IN_ANTICIPO)
        self.fermo = threading.Event()   # per fermare il thread prima della fine del file (programma chiuso)
        self.lettore = threading.Thread(target=self.decodifica, daemon=True)
        self.lettore.start()

    def prossimo_del_file(self) -> Fotogramma | None:
        """Il prossimo fotogramma da elaborare letto dal file; None a fine video o se il file non si legge più."""
        while True:
            # grab senza retrieve: i fotogrammi saltati non vengono convertiti in immagine
            if not self.cattura.grab():
                return None
            secondi = self.cattura.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
            # un millesimo di tolleranza: i tempi del file sono arrotondati al millisecondo
            if secondi + 0.001 >= self.prossimo_secondo:
                riuscito, immagine = self.cattura.retrieve()
                if not riuscito:
                    continue
                self.prossimo_secondo = self.prossimo_secondo + self.passo
                # se il video ha meno fotogrammi al secondo di `fps` il turno non deve restare indietro
                if self.prossimo_secondo < secondi:
                    self.prossimo_secondo = secondi + self.passo
                return Fotogramma(immagine, secondi)

    def decodifica(self) -> None:
        """Il thread: mette in coda i fotogrammi in ordine (se la coda è piena aspetta) e alla fine None. Il None
        arriva anche se la lettura si rompe, altrimenti il ciclo aspetterebbe per sempre."""
        try:
            fotogramma = self.prossimo_del_file()
            while fotogramma is not None and not self.fermo.is_set():
                self.coda.put(fotogramma)
                fotogramma = self.prossimo_del_file()
        finally:
            self.cattura.release()
            self.coda.put(None)

    def leggi(self) -> Fotogramma | None:
        """Il prossimo fotogramma da elaborare; None a fine video (e da lì `finita` è True)."""
        if self.finita:
            return None
        fotogramma = self.coda.get()
        if fotogramma is None:
            self.finita = True
        return fotogramma

    def ferma(self) -> None:
        """Chiusura prima della fine del file (programma chiuso): il thread smette di leggere e chiude il file."""
        self.fermo.set()
        # svuotando la coda il thread, se aspettava di metterci un fotogramma, riparte, vede `fermo` ed esce
        while not self.coda.empty():
            self.coda.get_nowait()
        self.lettore.join(timeout=5)
        self.finita = True


def prossima_attesa(attesa: float) -> float:
    """Attesa prima del tentativo dopo: doppia ogni volta, fino al tetto."""
    return min(attesa * 2, ATTESA_MASSIMA_SECONDI)


class FlussoDalVivo:
    """RTSP, telefono o webcam. Un thread legge di continuo e tiene solo l'ultimo fotogramma: così il ritardo non
    cresce quando l'elaborazione è più lenta della telecamera. `leggi` non aspetta mai, perché lo stesso ciclo
    serve tutte le telecamere.

    Un flusso dal vivo non finisce: se cade (rete, telecamera spenta, webcam staccata) il thread riapre la sorgente
    con attese crescenti (1, 2, 4, ... fino a 60 s). Per la famiglia (Marco, 07/12) tre messaggi soli: collegata,
    video perso, video tornato; niente riga a ogni tentativo. `messaggi` False per il flusso grande di FlussoConPiccolo,
    che si riapre a ogni risveglio: i messaggi li dà il piccolo, sempre aperto."""

    def __init__(self, sorgente: str, fps: float, telecamera_id: str, apri_nel_thread: bool = False,
                 messaggi: bool = True):
        self.sorgente = sorgente
        self.telecamera_id = telecamera_id   # nei messaggi: il nome della telecamera, mai l'indirizzo
        self.messaggi = messaggi
        self.cattura = None
        if not apri_nel_thread:
            self.cattura = apri_cattura(sorgente, telecamera_id)
        self.passo = 1.0 / fps
        self.inizio = time.monotonic()
        self.ultimo_dato = None          # time.monotonic() dell'ultimo fotogramma dato
        self.ultima_immagine = None
        self.numero_arrivato = 0         # fotogrammi letti dal thread
        self.numero_dato = 0             # numero dell'ultimo fotogramma dato (per non ridare lo stesso)
        self.persa = False               # caduta e non ancora ricollegata
        self.finita = False              # resta False: c'è solo per avere la stessa interfaccia di VideoRegistrato
        self.serratura = threading.Lock()
        self.fermo = threading.Event()   # per fermare il thread (anche mentre aspetta un nuovo tentativo)
        self.lettore = threading.Thread(target=self.ricevi, daemon=True)
        self.lettore.start()

    def ricevi(self) -> None:
        if self.cattura is None:
            # flusso grande riaperto al risveglio: si apre qui perché ci vuole qualche secondo e il ciclo, che serve
            # tutte le telecamere, non deve aspettare; se non si apre, ci pensano i tentativi qui sotto
            self.cattura = nuova_cattura(self.sorgente)
        attesa = ATTESA_MINIMA_SECONDI
        while not self.fermo.is_set():
            riuscito, immagine = self.cattura.read()
            if riuscito:
                if self.persa:
                    self.scrivi(self.telecamera_id + ": the video is back.")
                    self.persa = False
                    attesa = ATTESA_MINIMA_SECONDI
                elif self.numero_arrivato == 0:
                    self.scrivi(self.telecamera_id + ": connected.")
                with self.serratura:
                    self.ultima_immagine = immagine
                    self.numero_arrivato = self.numero_arrivato + 1
                continue
            # caduta (o riapertura non riuscita): si chiude, si aspetta e si riprova
            if not self.persa:
                self.scrivi(self.telecamera_id + ": no video. SAGE Home keeps trying by itself: check that the camera "
                            "is on and connected to the home Wi-Fi. " + aiuto("problem-camera"))
            self.persa = True
            self.cattura.release()
            self.fermo.wait(attesa)
            attesa = prossima_attesa(attesa)
            self.cattura = nuova_cattura(self.sorgente)
        self.cattura.release()

    def scrivi(self, messaggio: str) -> None:
        if self.messaggi:
            print(messaggio)

    def ferma(self) -> None:
        self.fermo.set()
        self.lettore.join(timeout=5)

    def leggi(self) -> Fotogramma | None:
        """L'ultimo fotogramma arrivato se è il suo turno (al massimo fps al secondo), altrimenti None."""
        adesso = time.monotonic()
        if self.ultimo_dato is not None and adesso - self.ultimo_dato < self.passo:
            return None
        with self.serratura:
            nuovo = self.numero_arrivato > self.numero_dato
            immagine = self.ultima_immagine
            numero = self.numero_arrivato
        if not nuovo:
            return None
        self.numero_dato = numero
        self.ultimo_dato = adesso
        return Fotogramma(immagine, adesso - self.inizio)


def ingrandito(fotogramma: Fotogramma, larghezza: int, altezza: int) -> Fotogramma:
    """Il fotogramma portato alla misura del flusso grande: tracker e analizzatori lavorano in pixel, quindi un
    fotogramma piccolo in mezzo ai grandi deve avere la stessa misura."""
    if fotogramma.immagine.shape[1] == larghezza and fotogramma.immagine.shape[0] == altezza:
        return fotogramma
    immagine = cv2.resize(fotogramma.immagine, (larghezza, altezza), interpolation=cv2.INTER_LINEAR)
    return Fotogramma(immagine, fotogramma.secondi)


class VideoConCopiaPiccola:
    """File video con la sua copia piccola (copia_piccola.py, stessi istanti) da leggere in standby (Marco, 03/12).
    A ogni passaggio si apre l'altro file all'istante giusto: in standby la copia dal fotogramma dopo l'ultimo letto;
    al risveglio il file grande dal primo fotogramma in memoria (un secondo prima). Così il ritorno indietro
    rianalizza i fotogrammi grandi, gli stessi che si avrebbero senza copia piccola."""

    def __init__(self, percorso: str, percorso_piccolo: str, fps: float, telecamera_id: str):
        self.percorso = percorso
        self.percorso_piccolo = percorso_piccolo
        self.fps = fps
        self.telecamera_id = telecamera_id
        # la copia si prova subito: meglio un errore all'avvio che al primo standby
        apri_cattura(percorso_piccolo, telecamera_id).release()
        self.video = VideoRegistrato(percorso, fps, telecamera_id)
        self.in_standby = False
        self.finita = False
        self.larghezza = 0    # misura dei fotogrammi grandi
        self.altezza = 0

    def leggi(self) -> Fotogramma | None:
        fotogramma = self.video.leggi()
        self.finita = self.video.finita
        if fotogramma is not None and not self.in_standby:
            self.altezza = fotogramma.immagine.shape[0]
            self.larghezza = fotogramma.immagine.shape[1]
        return fotogramma

    def passa_alla_piccola(self, ultimi_secondi: float) -> None:
        """Standby: da qui si legge la copia, dal fotogramma dopo quello dei secondi dati."""
        self.video.ferma()
        da_secondi = ultimi_secondi + 1.0 / self.fps
        self.video = VideoRegistrato(self.percorso_piccolo, self.fps, self.telecamera_id, da_secondi)
        self.in_standby = True

    def passa_alla_grande(self, piccoli: list) -> list:
        """Risveglio: i fotogrammi grandi degli stessi istanti dei fotogrammi in memoria; poi si continua dal grande."""
        self.video.ferma()
        self.video = VideoRegistrato(self.percorso, self.fps, self.telecamera_id, piccoli[0].secondi)
        self.in_standby = False
        grandi = []
        for piccolo in piccoli:
            fotogramma = self.video.leggi()
            if fotogramma is None:
                # il file grande finisce prima della copia: si usa il piccolo, alla misura giusta
                fotogramma = ingrandito(piccolo, self.larghezza, self.altezza)
            grandi.append(fotogramma)
        return grandi

    def ferma(self) -> None:
        self.video.ferma()


class FlussoConPiccolo:
    """Telecamera dal vivo con il flusso piccolo per lo standby (Marco, 03/12). Il piccolo resta sempre aperto (costa
    poco); il grande si chiude in standby e si riapre al risveglio, nel suo thread. Un flusso dal vivo non si può
    riavvolgere e il grande, chiuso, non ha il secondo prima: il ritorno indietro rianalizza i fotogrammi piccoli in
    memoria, ingranditi, e si usano i piccoli ingranditi anche finché il grande non arriva (qualche secondo). Il
    modello della posa rimpicciolisce comunque l'immagine a 640 di lato, quindi vede quasi la stessa cosa.
    I due flussi non sono sincronizzati al fotogramma: i loro fotogrammi non si accoppiano mai, conta solo che i
    secondi partano dallo stesso istante."""

    def __init__(self, sorgente: str, sorgente_piccola: str, fps: float, telecamera_id: str):
        self.sorgente = sorgente
        self.fps = fps
        self.telecamera_id = telecamera_id
        # aperti nei loro thread: una telecamera spenta all'avvio non ferma il programma, si riprova da soli
        self.grande = FlussoDalVivo(sorgente, fps, telecamera_id, apri_nel_thread=True, messaggi=False)
        self.piccolo = FlussoDalVivo(sorgente_piccola, fps, telecamera_id, apri_nel_thread=True)
        self.piccolo.inizio = self.grande.inizio
        self.in_standby = False
        self.grande_arrivato = True   # False dal risveglio finché il grande non dà il primo fotogramma
        self.finita = False           # un flusso dal vivo non finisce
        self.larghezza = 0            # misura dei fotogrammi grandi
        self.altezza = 0

    def leggi(self) -> Fotogramma | None:
        if self.in_standby:
            return self.piccolo.leggi()
        fotogramma = self.grande.leggi()
        if fotogramma is not None:
            self.grande_arrivato = True
            self.altezza = fotogramma.immagine.shape[0]
            self.larghezza = fotogramma.immagine.shape[1]
            return fotogramma
        if self.grande_arrivato:
            return None
        piccolo = self.piccolo.leggi()
        if piccolo is None:
            return None
        return ingrandito(piccolo, self.larghezza, self.altezza)

    def passa_alla_piccola(self, ultimi_secondi: float) -> None:
        """Standby: si chiude il grande e si legge il piccolo."""
        self.grande.ferma()
        self.in_standby = True

    def passa_alla_grande(self, piccoli: list) -> list:
        """Risveglio: si riapre il grande; per il secondo prima i piccoli in memoria, ingranditi."""
        self.grande = FlussoDalVivo(self.sorgente, self.fps, self.telecamera_id, apri_nel_thread=True, messaggi=False)
        self.grande.inizio = self.piccolo.inizio
        self.grande_arrivato = False
        self.in_standby = False
        grandi = []
        for piccolo in piccoli:
            grandi.append(ingrandito(piccolo, self.larghezza, self.altezza))
        return grandi

    def ferma(self) -> None:
        self.grande.ferma()
        self.piccolo.ferma()


def apri_sorgente(sorgente: str, fps: float, telecamera_id: str, sorgente_piccola: str | None = None):
    """VideoRegistrato o FlussoDalVivo: tutte e due hanno `leggi()`, `finita` e `ferma()`. Con il flusso piccolo per
    lo standby VideoConCopiaPiccola o FlussoConPiccolo, che hanno anche `passa_alla_piccola` e `passa_alla_grande`.
    I flussi dal vivo si aprono nel loro thread (Marco, 07/12): se la telecamera è spenta quando parte il programma
    (per esempio dopo un'interruzione di corrente) il programma non si ferma e la ricollega appena torna."""
    if sorgente_piccola is not None:
        if e_dal_vivo(sorgente):
            return FlussoConPiccolo(sorgente, sorgente_piccola, fps, telecamera_id)
        return VideoConCopiaPiccola(sorgente, sorgente_piccola, fps, telecamera_id)
    if e_dal_vivo(sorgente):
        return FlussoDalVivo(sorgente, fps, telecamera_id, apri_nel_thread=True)
    return VideoRegistrato(sorgente, fps, telecamera_id)
