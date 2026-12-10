"""Sorgenti delle telecamere lette con OpenCV (D2): file video (video registrati della demo, D6), RTSP,
telefono come telecamera IP, webcam.

Ogni sorgente dà al massimo `fps` fotogrammi al secondo, ognuno con i secondi passati dall'inizio della sorgente:
il programma li trasforma in ore vere sommandoli all'ora di inizio (vedi principale.py).
Gli indirizzi delle sorgenti restano sul PC di casa: non finiscono mai negli eventi né nei messaggi (D21).

Telecamere dal vivo (Marco, 08/12: "la telecamera salva i fotogrammi su disco e i modelli li analizzano in ordine,
senza perderne nessuno"): un thread per telecamera legge tutti i fotogrammi, ne tiene 10 al secondo sull'ora di
cattura, li salva in JPEG nella cartella dei fotogrammi e li mette in una coda senza limiti. L'analisi prende sempre
il più vecchio: nei momenti affollati resta indietro ma non perde niente. Il file si cancella quando il fotogramma
esce dalla memoria dell'analisi (principale.py).
"""

from collections import deque
from dataclasses import dataclass
import math
from pathlib import Path
import queue
import shutil
import statistics
import threading
import time

import cv2
import numpy as np

from contratti.configurazione import TelecameraLocale

from casa import diagnostica
from casa.aiuto import aiuto
from casa.standby import ControlloPixel

PREFISSI_DAL_VIVO = ("rtsp://", "rtsps://", "http://", "https://")
# Riconnessione di un flusso dal vivo caduto: attesa che raddoppia a ogni tentativo, al massimo un minuto.
ATTESA_MINIMA_SECONDI = 1.0
ATTESA_MASSIMA_SECONDI = 60.0
# senza fotogrammi da tanto la telecamera è "senza video" per la web app (Marco, 10/12)
SECONDI_SENZA_VIDEO = 30.0
# Decodifica con un filo solo: OpenCV di base ne usa uno per core, che su un video 1080p a 30 al secondo costano
# 0,26 s di CPU per secondo di video (decodifica e conversione in BGR) invece di 0,10. I pixel sono gli stessi (FFmpeg
# decodifica uguale con qualunque numero di fili). Pesa soprattutto in standby, dove la decodifica è quasi tutto.
FILI_DECODIFICA = 1
# Fotogrammi che il thread di lettura di un file può preparare prima che il ciclo li chieda: ne basta uno per non far
# aspettare il ciclo; due assorbono le differenze di tempo tra un fotogramma e l'altro senza tenere memoria inutile.
FOTOGRAMMI_IN_ANTICIPO = 2

# Fotogrammi delle telecamere dal vivo in attesa dell'analisi, uno per file: <cartella>/<id telecamera>/
CARTELLA_FOTOGRAMMI = Path("data/fotogrammi")
# JPEG a piena risoluzione, qualità 85: su questo PC (Ryzen 5 3500U) ~7 ms per un 1080p, ~100-250 KB (circa 7 GB
# all'ora a 10 al secondo); i modelli vedono quasi gli stessi pixel del flusso
QUALITA_JPEG = 85
# Ora di cattura dal PTS dello stream, agganciata all'orologio del PC al primo fotogramma. Quando il PC è occupato
# questo thread resta indietro e i fotogrammi arrivano tardi e a gruppi: il PTS dice lo stesso l'intervallo vero, e
# l'ora dal PTS può restare indietro sull'orologio fino a PTS_INDIETRO_MASSIMO (prova a casa del 09/12: con 2 s di
# limite il PTS si lasciava, l'ora veniva dall'arrivo a gruppi e si salvavano meno fotogrammi). Più indietro di così
# il PTS non segue il tempo vero: vale l'orologio fino alla prossima connessione. Avanti sull'orologio va quando
# l'aggancio è avvenuto con il thread in ritardo: fino a PTS_AVANTI_MASSIMO va bene (l'ora ha solo uno scarto fisso),
# oltre si riaggancia. Se il PTS manca (sempre 0, certe webcam) o torna indietro, si riaggancia.
PTS_INDIETRO_MASSIMO = 30.0
PTS_AVANTI_MASSIMO = 5.0
# Gli stream MJPEG via HTTP (le app che fanno del telefono una telecamera) non hanno PTS: ffmpeg suppone 25 fotogrammi
# al secondo, e a 15 al secondo l'ora andava al 60% dell'orologio, cioè 6 fotogrammi salvati al secondo invece di 10
# (prova a mano del 09/12). Per loro vale l'orologio.
PREFISSI_SENZA_PTS = ("http://", "https://")
# Il PTS va come l'orologio? Ogni SECONDI_CONTROLLO_PTS il passo tipico del PTS (la mediana dei passi) si confronta con
# il tempo medio tra due fotogrammi arrivati. Seconda prova a casa (09/12, Tapo a 15 al secondo, 6,4 salvati al
# secondo invece di 10): nei nomi dei file un buco di 0,4 s ogni secondo, cioè il PTS avanzava di 40 ms a fotogramma
# invece di 67 (ffmpeg suppone 25 al secondo) e tornava giusto a ogni gruppo di immagini; le durate erano corte di un
# terzo. La media dei passi era giusta, la mediana no. Diversi di più di TOLLERANZA_PTS: vale l'orologio fino alla
# prossima connessione. Il 30% lascia passare il thread fermo 3 s su 10 (PC occupato).
SECONDI_CONTROLLO_PTS = 10.0
TOLLERANZA_PTS = 0.3
# Fotogrammi arrivati a gruppi (Wi-Fi, PC occupato): la griglia recupera i punti saltati fino a tanto indietro tenendo
# fotogrammi di fila (un gruppo dalla rete è di pochi fotogrammi); più indietro riparte dal fotogramma
SECONDI_DI_RECUPERO = 0.3
# Limiti del disco: sotto tanti GB liberi o sopra tanti GB di arretrato non si salva più (un buco nel video, detto
# una volta sola) finché non torna lo spazio
GB_LIBERI_MINIMI = 10
GB_ARRETRATO_MASSIMO = 30
SECONDI_TRA_CONTROLLI_DISCO = 10.0
GB = 1024 ** 3


@dataclass
class Fotogramma:
    immagine: np.ndarray | None   # BGR, (altezza, larghezza, 3); None se è su disco (si legge con immagine_di)
    secondi: float                # dall'inizio della sorgente
    percorso: str | None = None   # JPEG su disco (telecamere dal vivo)
    cambiata: bool | None = None  # controllo dei pixel già fatto dal thread di cattura (None: da fare)


def immagine_di(fotogramma: Fotogramma) -> np.ndarray:
    """L'immagine del fotogramma: in memoria per i file video, letta dal disco per le telecamere dal vivo (ogni volta:
    così in memoria non restano decine di immagini 1080p)."""
    if fotogramma.immagine is not None:
        return fotogramma.immagine
    immagine = cv2.imread(fotogramma.percorso, cv2.IMREAD_COLOR)
    if immagine is None:
        raise RuntimeError("a saved video frame could not be read")
    return immagine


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
        self.prossimo = None             # il fotogramma già preso dalla coda da prossimi_secondi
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

    def prossimi_secondi(self) -> float | None:
        """I secondi del prossimo fotogramma, per analizzare le telecamere in ordine di tempo (principale.py): il
        fotogramma si prende dalla coda e si tiene da parte per `leggi`. None a fine video."""
        if self.prossimo is None and not self.finita:
            self.prossimo = self.coda.get()
            if self.prossimo is None:
                self.finita = True
        if self.prossimo is None:
            return None
        return self.prossimo.secondi

    def leggi(self) -> Fotogramma | None:
        """Il prossimo fotogramma da elaborare; None a fine video (e da lì `finita` è True)."""
        if self.prossimo is not None:
            fotogramma = self.prossimo
            self.prossimo = None
            return fotogramma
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
        self.prossimo = None


def prossima_attesa(attesa: float) -> float:
    """Attesa prima del tentativo dopo: doppia ogni volta, fino al tetto."""
    return min(attesa * 2, ATTESA_MASSIMA_SECONDI)


class FlussoDalVivo:
    """RTSP, telefono o webcam (Marco, 08/12: fotogrammi su disco, analizzati in ordine, nessuno perso). Un thread legge
    tutti i fotogrammi con grab() e decodifica solo quelli sulla griglia di 1/fps secondi dell'ora di cattura; su
    questi fa il controllo dei pixel dello standby (standby.py), li salva in JPEG nella sua cartella e li mette in coda.
    `leggi` dà il più vecchio in attesa e non aspetta mai, perché lo stesso ciclo serve tutte le telecamere.

    Un flusso dal vivo non finisce: se cade (rete, telecamera spenta, webcam staccata) il thread riapre la sorgente
    con attese crescenti (1, 2, 4, ... fino a 60 s). Per la famiglia (Marco, 07/12) tre messaggi soli: collegata,
    video perso, video tornato; niente riga a ogni tentativo."""

    def __init__(self, sorgente: str, fps: float, nome: str, cartella: Path, inizio: float):
        self.sorgente = sorgente
        self.nome = nome                 # nei messaggi: il nome della telecamera, mai l'indirizzo
        self.cartella = cartella
        # avanzi di un giro finito male (corrente staccata): non sono più di nessuno
        if cartella.exists():
            shutil.rmtree(cartella)
        cartella.mkdir(parents=True)
        self.passo = 1.0 / fps
        self.inizio = inizio             # time.monotonic() dell'ora di inizio del programma: secondi = da lì
        self.cattura = None
        self.prossimo_secondo = 0.0      # griglia dei fotogrammi da tenere, sull'ora di cattura
        self.ancora_pts = None           # PTS (s) e secondi del fotogramma su cui è agganciato il tempo
        self.ancora_secondi = 0.0
        self.ultimo_pts = None
        self.ultimi_secondi = 0.0
        self.pts_buono = usa_il_pts(sorgente)   # False se il PTS non segue l'orologio, fino alla prossima connessione
        self.inizio_controllo = None     # orologio del primo fotogramma del controllo del PTS in corso
        self.arrivi_controllo = 0
        self.passi_controllo = []        # passi del PTS nel controllo in corso
        self.pixel = ControlloPixel()
        self.numero = 0                  # fotogrammi salvati: il numero nel nome del file
        self.arrivati = 0                # fotogrammi letti dalla telecamera
        self.persa = False               # caduta e non ancora ricollegata
        # l'ultimo fotogramma letto (time.monotonic()): anche una lettura bloccata senza errore vuol dire niente video
        self.ultimo_arrivo = time.monotonic()
        self.finita = False              # resta False: c'è solo per avere la stessa interfaccia di VideoRegistrato
        self.in_attesa = deque()         # (Fotogramma, byte del file) in ordine di cattura
        self.byte_in_attesa = 0
        self.spazio_finito = False       # sotto i limiti del disco: non si salva (detto una volta sola)
        self.ultimo_controllo_disco = None
        self.statistiche = nuove_statistiche()
        self.serratura = threading.Lock()
        self.fermo = threading.Event()   # per fermare il thread (anche mentre aspetta un nuovo tentativo)
        self.lettore = threading.Thread(target=self.ricevi, daemon=True)
        self.lettore.start()

    def ricevi(self) -> None:
        # aperta qui: ci vogliono alcuni secondi e una telecamera spenta all'avvio non deve fermare il programma
        self.cattura = nuova_cattura(self.sorgente)
        attesa = ATTESA_MINIMA_SECONDI
        while not self.fermo.is_set():
            if self.cattura.grab():
                if self.persa:
                    print(self.nome + ": the video is back.")
                    self.persa = False
                    attesa = ATTESA_MINIMA_SECONDI
                elif self.arrivati == 0:
                    print(self.nome + ": connected.")
                self.arrivati = self.arrivati + 1
                self.ultimo_arrivo = time.monotonic()
                self.tieni_se_e_il_turno()
                continue
            # caduta (o riapertura non riuscita): si chiude, si aspetta e si riprova
            if not self.persa:
                print(self.nome + ": no video. SAGE Home keeps trying by itself: check that the camera is on and "
                      "connected to the home Wi-Fi. " + aiuto("problem-camera"))
            self.persa = True
            self.cattura.release()
            self.fermo.wait(attesa)
            attesa = prossima_attesa(attesa)
            self.cattura = nuova_cattura(self.sorgente)
            # dopo una riconnessione il PTS riparte da capo: il tempo si riaggancia all'orologio
            self.ancora_pts = None
            self.pts_buono = usa_il_pts(self.sorgente)
            self.inizio_controllo = None
            with self.serratura:
                self.statistiche["riconnessioni"] = self.statistiche["riconnessioni"] + 1
        self.cattura.release()

    def ora_di_cattura(self) -> float:
        """Secondi dall'inizio del fotogramma appena preso: dal PTS dello stream, che dà l'intervallo vero tra i
        fotogrammi anche quando arrivano a gruppi dalla rete; dall'orologio se il PTS non va bene. Mai indietro,
        arrotondati al millesimo (come nel nome del file: la modalità prova li rilegge uguali)."""
        adesso = time.monotonic() - self.inizio
        pts = self.cattura.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        if self.pts_buono:
            self.controlla_il_pts(adesso, pts)
        secondi = adesso
        dal_pts = False
        if self.pts_buono and self.ancora_pts is not None and pts > self.ultimo_pts:
            secondi_pts = self.ancora_secondi + pts - self.ancora_pts
            if adesso - secondi_pts > PTS_INDIETRO_MASSIMO:
                self.pts_buono = False
            elif secondi_pts - adesso <= PTS_AVANTI_MASSIMO:
                secondi = secondi_pts
                dal_pts = True
        with self.serratura:
            self.statistiche["ore"] = self.statistiche["ore"] + 1
            if dal_pts:
                self.statistiche["dal_pts"] = self.statistiche["dal_pts"] + 1
                self.statistiche["intervalli_pts"].append(pts - self.ultimo_pts)
        if not dal_pts:
            self.ancora_pts = pts
            self.ancora_secondi = adesso
        self.ultimo_pts = pts
        if secondi < self.ultimi_secondi:
            secondi = self.ultimi_secondi
        self.ultimi_secondi = secondi
        return round(secondi, 3)

    def controlla_il_pts(self, adesso: float, pts: float) -> None:
        """Ogni SECONDI_CONTROLLO_PTS: il passo tipico del PTS contro il tempo medio tra due arrivi. Se sono troppo
        diversi il PTS non segue l'orologio: pts_buono False fino alla prossima connessione."""
        if self.inizio_controllo is None:
            self.inizio_controllo = adesso
            self.arrivi_controllo = 0
            self.passi_controllo = []
            return
        self.arrivi_controllo = self.arrivi_controllo + 1
        if pts > self.ultimo_pts:
            self.passi_controllo.append(pts - self.ultimo_pts)
        durata = adesso - self.inizio_controllo
        if durata < SECONDI_CONTROLLO_PTS:
            return
        self.inizio_controllo = None
        if len(self.passi_controllo) == 0:
            return  # PTS fermo: l'ora viene già dall'orologio
        tra_due_arrivi = durata / self.arrivi_controllo
        passo_pts = statistics.median(self.passi_controllo)
        if abs(passo_pts / tra_due_arrivi - 1) > TOLLERANZA_PTS:
            self.pts_buono = False

    def tieni_se_e_il_turno(self) -> None:
        """Il fotogramma appena preso con grab(): se è sulla griglia si decodifica, si controllano i pixel, si salva
        e va in coda. Gli altri non si decodificano nemmeno."""
        secondi = self.ora_di_cattura()
        # un millesimo di tolleranza, come per i file
        if secondi + 0.001 < self.prossimo_secondo:
            return
        riuscito, immagine = self.cattura.retrieve()
        if not riuscito:
            return
        self.prossimo_secondo = self.prossimo_secondo + self.passo
        # primo fotogramma, telecamera più lenta di fps o dopo un buco più lungo di SECONDI_DI_RECUPERO: la griglia
        # riparte da questo fotogramma, altrimenti i prossimi si terrebbero tutti
        if self.numero == 0 or self.prossimo_secondo <= secondi - SECONDI_DI_RECUPERO:
            self.prossimo_secondo = secondi + self.passo
        cambiata = self.pixel.guarda(immagine, secondi)
        if not self.c_e_spazio():
            with self.serratura:
                self.statistiche["saltati"] = self.statistiche["saltati"] + 1
            return
        partenza = time.perf_counter()
        riuscito, dati = cv2.imencode(".jpg", immagine, [cv2.IMWRITE_JPEG_QUALITY, QUALITA_JPEG])
        codificato = time.perf_counter()
        nome_file = str(self.numero).zfill(8) + "_" + str(round(secondi * 1000)) + ".jpg"
        percorso = self.cartella / nome_file
        try:
            percorso.write_bytes(dati.tobytes())
        except OSError:
            # disco pieno o staccato: il fotogramma si perde, ma il thread (e la telecamera) vanno avanti
            with self.serratura:
                self.statistiche["saltati"] = self.statistiche["saltati"] + 1
            return
        scritto = time.perf_counter()
        self.numero = self.numero + 1
        with self.serratura:
            self.in_attesa.append((Fotogramma(None, secondi, str(percorso), cambiata), len(dati)))
            self.byte_in_attesa = self.byte_in_attesa + len(dati)
            self.statistiche["salvati"] = self.statistiche["salvati"] + 1
            self.statistiche["ms_codifica"] = self.statistiche["ms_codifica"] + (codificato - partenza) * 1000
            self.statistiche["ms_scrittura"] = self.statistiche["ms_scrittura"] + (scritto - codificato) * 1000

    def c_e_spazio(self) -> bool:
        """False sotto GB_LIBERI_MINIMI liberi o sopra GB_ARRETRATO_MASSIMO di arretrato. Il disco si guarda ogni
        SECONDI_TRA_CONTROLLI_DISCO; il messaggio si scrive solo all'inizio del buco."""
        adesso = time.monotonic()
        if self.ultimo_controllo_disco is not None:
            if adesso - self.ultimo_controllo_disco < SECONDI_TRA_CONTROLLI_DISCO:
                return not self.spazio_finito
        self.ultimo_controllo_disco = adesso
        liberi = shutil.disk_usage(self.cartella).free
        with self.serratura:
            arretrato = self.byte_in_attesa
        disco_pieno = liberi < GB_LIBERI_MINIMI * GB
        troppo_indietro = arretrato > GB_ARRETRATO_MASSIMO * GB
        finito = disco_pieno or troppo_indietro
        if finito and not self.spazio_finito:
            if disco_pieno:
                print(self.nome + ": the disk of this computer is almost full, so SAGE Home skips some video until "
                      "there is space again. Free at least " + str(GB_LIBERI_MINIMI) + " GB. " + aiuto("problem-disk"))
            else:
                print(self.nome + ": SAGE Home is too far behind, so it skips some video until it catches up.")
        self.spazio_finito = finito
        return not finito

    def prossimi_secondi(self) -> float | None:
        """I secondi del fotogramma più vecchio in attesa; None se non ce n'è."""
        with self.serratura:
            if len(self.in_attesa) == 0:
                return None
            return self.in_attesa[0][0].secondi

    def leggi(self) -> Fotogramma | None:
        """Il fotogramma più vecchio in attesa, None se non ce n'è."""
        with self.serratura:
            if len(self.in_attesa) == 0:
                return None
            fotogramma, byte = self.in_attesa.popleft()
            self.byte_in_attesa = self.byte_in_attesa - byte
        return fotogramma

    def ritardo(self, fotogramma: Fotogramma) -> float:
        """Secondi tra la cattura del fotogramma e adesso."""
        return time.monotonic() - self.inizio - fotogramma.secondi

    def lascia(self, fotogramma: Fotogramma) -> None:
        """Il fotogramma è uscito dalla memoria dell'analisi: il suo file non serve più (in modalità prova si tiene,
        diagnostica.py)."""
        diagnostica.lascia_fotogramma(Path(fotogramma.percorso))

    def senza_video(self, adesso: float) -> bool:
        """Nessun fotogramma da SECONDI_SENZA_VIDEO (o caduta): la web app avvisa la famiglia (Marco, 10/12)."""
        return self.persa or adesso - self.ultimo_arrivo > SECONDI_SENZA_VIDEO

    def statistiche_del_minuto(self) -> dict:
        """Fotogrammi salvati e saltati, tempi medi di codifica e scrittura, riconnessioni e scarto degli intervalli
        del PTS dall'ultima chiamata (per la modalità prova)."""
        with self.serratura:
            statistiche = self.statistiche
            self.statistiche = nuove_statistiche(self.arrivati)
        adesso = time.monotonic()
        secondi = adesso - statistiche["da"]
        fps_telecamera = 0.0
        if secondi > 0:
            fps_telecamera = round((self.arrivati - statistiche["arrivati_prima"]) / secondi, 1)
        salvati = statistiche["salvati"]
        # salvati al secondo e quante ore vengono dal PTS: per capire se si salva meno di fps (prova a casa del 09/12)
        riassunto = {"fps_telecamera": fps_telecamera, "salvati": salvati, "saltati": statistiche["saltati"],
                     "in_attesa": len(self.in_attesa), "riconnessioni": statistiche["riconnessioni"],
                     "ms_codifica": 0.0, "ms_scrittura": 0.0, "scarto_pts_ms": 0.0, "salvati_al_secondo": 0.0,
                     "ora_dal_pts_percento": 0.0}
        if secondi > 0:
            riassunto["salvati_al_secondo"] = round(salvati / secondi, 1)
        if statistiche["ore"] > 0:
            riassunto["ora_dal_pts_percento"] = round(statistiche["dal_pts"] / statistiche["ore"] * 100, 1)
        if salvati > 0:
            riassunto["ms_codifica"] = round(statistiche["ms_codifica"] / salvati, 1)
            riassunto["ms_scrittura"] = round(statistiche["ms_scrittura"] / salvati, 1)
        intervalli = statistiche["intervalli_pts"]
        if len(intervalli) > 1:
            riassunto["scarto_pts_ms"] = round(statistics.pstdev(intervalli) * 1000, 1)
        return riassunto

    def ferma(self) -> None:
        """Ferma il thread; i fotogrammi ancora in attesa non si analizzano più e i loro file si lasciano."""
        self.fermo.set()
        self.lettore.join(timeout=5)
        with self.serratura:
            rimasti = list(self.in_attesa)
            self.in_attesa.clear()
            self.byte_in_attesa = 0
        for fotogramma, byte in rimasti:
            self.lascia(fotogramma)


def nuove_statistiche(arrivati: int = 0) -> dict:
    return {"da": time.monotonic(), "arrivati_prima": arrivati, "salvati": 0, "saltati": 0, "riconnessioni": 0,
            "ms_codifica": 0.0, "ms_scrittura": 0.0, "intervalli_pts": [], "ore": 0, "dal_pts": 0}


def usa_il_pts(sorgente: str) -> bool:
    return not sorgente.lower().startswith(PREFISSI_SENZA_PTS)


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

    def prossimi_secondi(self) -> float | None:
        secondi = self.video.prossimi_secondi()
        self.finita = self.video.finita
        return secondi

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


class CartellaDiFotogrammi:
    """I fotogrammi tenuti dalla modalità prova (diagnostica.py), da rianalizzare con casa.rivedi: i file
    <numero>_<millisecondi>.jpg in ordine, con i secondi del nome (gli stessi del vivo). I file non si toccano."""

    def __init__(self, cartella: Path):
        self.in_attesa = deque()
        for percorso in sorted(cartella.glob("*.jpg")):
            millisecondi = int(percorso.stem.split("_")[1])
            self.in_attesa.append(Fotogramma(None, millisecondi / 1000, str(percorso)))
        self.finita = False

    def prossimi_secondi(self) -> float | None:
        if len(self.in_attesa) == 0:
            self.finita = True
            return None
        return self.in_attesa[0].secondi

    def leggi(self) -> Fotogramma | None:
        if len(self.in_attesa) == 0:
            self.finita = True
            return None
        return self.in_attesa.popleft()

    def lascia(self, fotogramma: Fotogramma) -> None:
        return  # la registrazione della prova resta com'è

    def ferma(self) -> None:
        self.in_attesa.clear()


def apri_sorgente(telecamera: TelecameraLocale, fps: float, sorgente_piccola: str | None, inizio: float):
    """FlussoDalVivo per le telecamere dal vivo, che salva i fotogrammi in CARTELLA_FOTOGRAMMI/<id> con i secondi da
    `inizio` (time.monotonic() dell'ora di inizio del programma). Per i file VideoRegistrato o, con la copia piccola
    per lo standby, VideoConCopiaPiccola. Tutte hanno `prossimi_secondi()`, `leggi()`, `finita` e `ferma()`.
    I flussi dal vivo si aprono nel loro thread (Marco, 07/12): se la telecamera è spenta quando parte il programma
    (per esempio dopo un'interruzione di corrente) il programma non si ferma e la ricollega appena torna. Il loro
    flusso piccolo non si usa più (Marco, 08/12): si salva il grande e lo standby guarda i pixel nel thread."""
    # nei messaggi il nome della telecamera: è quello che la famiglia conosce (Marco, 07/12)
    if e_dal_vivo(telecamera.sorgente):
        return FlussoDalVivo(telecamera.sorgente, fps, telecamera.nome, CARTELLA_FOTOGRAMMI / telecamera.id, inizio)
    # una cartella di fotogrammi della modalità prova (casa.rivedi)
    if Path(telecamera.sorgente).is_dir():
        return CartellaDiFotogrammi(Path(telecamera.sorgente))
    if sorgente_piccola is not None:
        return VideoConCopiaPiccola(telecamera.sorgente, sorgente_piccola, fps, telecamera.nome)
    return VideoRegistrato(telecamera.sorgente, fps, telecamera.nome)


def cancella_avanzi() -> None:
    """All'avvio: i fotogrammi rimasti da un giro finito male (corrente staccata) non sono più di nessuno."""
    if CARTELLA_FOTOGRAMMI.exists():
        shutil.rmtree(CARTELLA_FOTOGRAMMI)
