"""Test del programma di casa: file di configurazione, fasce orarie, sorgenti video con limite di fotogrammi."""

import datetime
import json
from pathlib import Path
import time

import cv2
import numpy as np
import pytest

from contratti.configurazione import FasciaOraria, TelecameraLocale
from casa import sorgenti
from casa.configurazione import dentro_fascia, leggi_configurazione
from casa.sorgenti import FlussoDalVivo, VideoRegistrato, apri_sorgente, e_dal_vivo, immagine_di, prossima_attesa



def scrivi_video(percorso: Path, numero_fotogrammi: int, fps: float) -> None:
    """Video sintetico 64×48: il fotogramma i ha tutti i pixel uguali a i×5 modulo 256 (per riconoscerlo)."""
    scrittore = cv2.VideoWriter(str(percorso), cv2.VideoWriter_fourcc(*"mp4v"), fps, (64, 48))
    for indice in range(numero_fotogrammi):
        immagine = np.full((48, 64, 3), (indice * 5) % 256, np.uint8)
        scrittore.write(immagine)
    scrittore.release()


def test_configurazione_si_legge_dal_file(tmp_path):
    dati = {
        "telecamere": [
            {"id": "camera-letto", "nome": "Bedroom", "stanza": "bedroom", "sorgente": "data/video/camera.mp4",
             "analizzatori": ["alzata_notturna", "caduta"],
             "zone": [{"id": "letto", "tipo": "letto", "punti": [[0.3, 0.4], [0.85, 0.4], [0.85, 0.95]]}]},
            {"id": "ingresso", "nome": "Front door", "stanza": "hall", "sorgente": "rtsp://192.168.1.20:554/s1",
             "analizzatori": ["uscita"],
             "zone": [{"id": "porta-ingresso", "tipo": "porta", "punti": [[0.4, 0.2], [0.65, 0.2], [0.65, 1]]}]},
        ],
        "personalizzazione": {"anziano": {"nome": "Anna"}, "regole": {"orari_notte": {"dalle": "22:00",
                                                                                     "alle": "07:00"}}},
        "cartella_foto_farmaci": "data/foto_farmaci",
    }
    percorso = tmp_path / "configurazione.json"
    percorso.write_text(json.dumps(dati), encoding="utf-8")
    configurazione = leggi_configurazione(str(percorso))
    assert len(configurazione.telecamere) == 2
    assert configurazione.telecamere[1].zone[0].tipo == "porta"
    assert configurazione.personalizzazione.regole.orari_notte.dalle == "22:00"


def test_fascia_che_passa_la_mezzanotte():
    notte = FasciaOraria(dalle="22:00", alle="07:00")
    assert dentro_fascia(datetime.datetime(2026, 12, 1, 23, 0), notte)
    assert dentro_fascia(datetime.datetime(2026, 12, 1, 6, 59), notte)
    assert dentro_fascia(datetime.datetime(2026, 12, 1, 22, 0), notte)
    assert not dentro_fascia(datetime.datetime(2026, 12, 1, 7, 0), notte)
    assert not dentro_fascia(datetime.datetime(2026, 12, 1, 12, 0), notte)


def test_fascia_di_giorno():
    giorno = FasciaOraria(dalle="09:00", alle="17:30")
    assert dentro_fascia(datetime.datetime(2026, 12, 1, 17, 29), giorno)
    assert not dentro_fascia(datetime.datetime(2026, 12, 1, 17, 30), giorno)
    assert not dentro_fascia(datetime.datetime(2026, 12, 1, 8, 0), giorno)


def test_riconosce_le_sorgenti_dal_vivo():
    assert e_dal_vivo("0")
    assert e_dal_vivo("rtsp://utente:password@192.168.1.20:554/stream1")
    assert e_dal_vivo("http://192.168.1.30:8080/video")
    assert not e_dal_vivo("data/video/cucina.mp4")


def test_video_registrato_a_5_fotogrammi_al_secondo(tmp_path):
    percorso = tmp_path / "prova.mp4"
    scrivi_video(percorso, 50, 25)  # 2 secondi
    video = VideoRegistrato(str(percorso), 5, "prova")
    secondi = []
    while True:
        fotogramma = video.leggi()
        if fotogramma is None:
            break
        secondi.append(fotogramma.secondi)
        assert fotogramma.immagine.shape == (48, 64, 3)
    assert video.finita
    # uno ogni 5 fotogrammi del file: 0, 0.2, ..., 1.8 secondi
    assert len(secondi) == 10
    assert secondi == pytest.approx([0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6, 1.8])


def test_video_decodificato_con_un_filo(tmp_path):
    percorso = tmp_path / "prova.mp4"
    scrivi_video(percorso, 10, 25)
    cattura = sorgenti.nuova_cattura(str(percorso))
    assert cattura.get(cv2.CAP_PROP_N_THREADS) == sorgenti.FILI_DECODIFICA
    cattura.release()


class FileFinto:
    """Al posto di cv2.VideoCapture per un file: `quanti` fotogrammi a 10 al secondo (il pixel vale il numero del
    fotogramma), poi grab() non riesce più come a fine file. Con rotto=True grab() dà un errore (disco scollegato)."""

    def __init__(self, quanti: int, rotto: bool = False):
        self.quanti = quanti
        self.rotto = rotto
        self.presi = 0
        self.aperta = True

    def isOpened(self) -> bool:
        return self.aperta

    def grab(self) -> bool:
        if self.presi >= self.quanti:
            if self.rotto:
                raise OSError("disco scollegato")
            return False
        self.presi = self.presi + 1
        return True

    def get(self, proprieta) -> float:
        return (self.presi - 1) * 100.0  # millisecondi del fotogramma preso

    def retrieve(self):
        return True, np.full((4, 4, 3), self.presi, np.uint8)

    def release(self) -> None:
        self.aperta = False


def leggi_tutti(video: VideoRegistrato) -> list:
    valori = []
    while True:
        fotogramma = video.leggi()
        if fotogramma is None:
            break
        valori.append(int(fotogramma.immagine[0, 0, 0]))
    return valori


def test_video_letto_in_anticipo_senza_correre_avanti_ne_perdere_fotogrammi(monkeypatch):
    finto = FileFinto(30)
    apertura = AperturaFinta([finto])
    monkeypatch.setattr(sorgenti, "nuova_cattura", apertura.apri)
    video = VideoRegistrato("finto.mp4", 10, "prova")
    # il thread si ferma quando la coda è piena: al massimo quelli in coda più quello che sta per metterci. Si
    # aspetta che la coda sia piena, non un tempo fisso (con il PC occupato il thread parte tardi)
    scadenza = time.monotonic() + 10
    while not video.coda.full() and time.monotonic() < scadenza:
        time.sleep(0.005)
    assert video.coda.full()
    assert finto.presi <= sorgenti.FOTOGRAMMI_IN_ANTICIPO + 1
    assert leggi_tutti(video) == list(range(1, 31))
    # fine del file: il thread finisce da solo e chiude il file
    assert video.finita
    video.lettore.join(timeout=5)
    assert not video.lettore.is_alive()
    assert not finto.aperta
    assert video.leggi() is None


def test_video_fermato_prima_della_fine(monkeypatch):
    # il programma si chiude a metà video (Ctrl+C): il thread esce e chiude il file
    finto = FileFinto(1000)
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta([finto]).apri)
    video = VideoRegistrato("finto.mp4", 10, "prova")
    assert int(video.leggi().immagine[0, 0, 0]) == 1
    assert int(video.leggi().immagine[0, 0, 0]) == 2
    video.ferma()
    assert not video.lettore.is_alive()
    assert not finto.aperta
    assert finto.presi < 1000
    assert video.finita
    assert video.leggi() is None


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_video_che_non_si_legge_piu_finisce_senza_bloccare(monkeypatch):
    # errore di lettura a metà (file su un disco scollegato): i fotogrammi letti arrivano, poi la fine del video
    finto = FileFinto(5, rotto=True)
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta([finto]).apri)
    video = VideoRegistrato("finto.mp4", 10, "prova")
    assert leggi_tutti(video) == [1, 2, 3, 4, 5]
    assert video.finita
    video.lettore.join(timeout=5)
    assert not video.lettore.is_alive()
    assert not finto.aperta


def test_video_con_meno_fotogrammi_di_quelli_chiesti(tmp_path):
    percorso = tmp_path / "lento.mp4"
    scrivi_video(percorso, 10, 5)
    video = VideoRegistrato(str(percorso), 25, "prova")
    numero = 0
    while video.leggi() is not None:
        numero = numero + 1
    # non si inventano fotogrammi: si danno tutti quelli del file
    assert numero == 10


def test_sorgente_non_apribile_senza_indirizzo_nel_messaggio(tmp_path):
    percorso = str(tmp_path / "manca.mp4")
    with pytest.raises(RuntimeError) as errore:
        VideoRegistrato(percorso, 5, "cucina")
    assert "cucina" in str(errore.value)
    assert percorso not in str(errore.value)




class CatturaFinta:
    """Telecamera finta al posto di cv2.VideoCapture: dà `quanti` fotogrammi 4×4 (il pixel vale base + numero del
    fotogramma) e poi cade. Con aperta=False è una riapertura non riuscita. Il PTS è passo_ms × numero del fotogramma
    (con passo_ms 0 non vale niente, come quello di certe webcam); i fotogrammi arrivano a gruppi di `gruppo`, come
    dalla rete, con l'attesa giusta per il loro PTS. Con velocita_pts 0,5 il PTS va a metà dell'orologio, come negli
    stream MJPEG via HTTP (ffmpeg suppone 25 fotogrammi al secondo). Con gop > 0 il PTS va a velocita_pts solo dentro
    ogni gruppo di gop fotogrammi e torna giusto al primo del gruppo dopo. Con un OrologioFinto le attese fanno
    avanzare quello invece di aspettare davvero. `arrivi`: l'ora di ogni fotogramma."""

    def __init__(self, base: int, quanti: int, aperta: bool = True, passo_ms: float = 0.0, gruppo: int = 1,
                 velocita_pts: float = 1.0, pausa_a: int = -1, pausa_s: float = 0.0, gop: int = 0,
                 orologio=None):
        self.base = base
        self.quanti = quanti
        self.letti = 0
        self.aperta = aperta
        self.passo_ms = passo_ms
        self.gruppo = gruppo
        self.velocita_pts = velocita_pts
        self.pausa_a = pausa_a   # prima di questo fotogramma il thread resta fermo pausa_s (PC occupato)
        self.pausa_s = pausa_s
        self.gop = gop
        self.orologio = orologio
        self.arrivi = []

    def isOpened(self) -> bool:
        return self.aperta

    def grab(self) -> bool:
        if not self.aperta or self.letti >= self.quanti:
            return False
        if self.letti % self.gruppo == 0:
            # come una telecamera vera: un fotogramma (o un gruppo) alla volta
            self.aspetta(max(0.002, self.passo_ms * self.gruppo / 1000))
        if self.letti == self.pausa_a:
            self.aspetta(self.pausa_s)
        self.letti = self.letti + 1
        if self.orologio is None:
            self.arrivi.append(time.monotonic())
        else:
            self.arrivi.append(self.orologio.monotonic())
        return True

    def aspetta(self, secondi: float) -> None:
        if self.orologio is None:
            time.sleep(secondi)
        else:
            self.orologio.adesso = self.orologio.adesso + secondi

    def get(self, proprieta) -> float:
        numero = self.letti - 1
        if self.gop > 0:
            primo_del_gruppo = numero - numero % self.gop
            return (primo_del_gruppo + (numero - primo_del_gruppo) * self.velocita_pts) * self.passo_ms
        return numero * self.passo_ms * self.velocita_pts

    def retrieve(self):
        return True, np.full((4, 4, 3), (self.base + self.letti - 1) % 256, np.uint8)

    def release(self) -> None:
        self.aperta = False


class OrologioFinto:
    """Al posto del modulo time dentro sorgenti: il tempo lo fa passare la telecamera finta, non l'orologio del PC. I
    test non dipendono da quanto è veloce il PC."""

    def __init__(self):
        self.adesso = 1000.0

    def monotonic(self) -> float:
        return self.adesso

    def perf_counter(self) -> float:
        return self.adesso


class AperturaFinta:
    """Al posto di sorgenti.nuova_cattura: dà le catture finte nell'ordine (poi sempre l'ultima)."""

    def __init__(self, catture: list):
        self.catture = catture
        self.aperture = 0

    def apri(self, sorgente: str) -> CatturaFinta:
        indice = min(self.aperture, len(self.catture) - 1)
        self.aperture = self.aperture + 1
        return self.catture[indice]


@pytest.fixture
def attese_brevi(monkeypatch):
    # nei test la riconnessione aspetta millisecondi invece di secondi; i fotogrammi si salvano anche in una /tmp
    # piccola (sotto i 10 GB liberi il programma vero smette di salvare)
    monkeypatch.setattr(sorgenti, "ATTESA_MINIMA_SECONDI", 0.01)
    monkeypatch.setattr(sorgenti, "ATTESA_MASSIMA_SECONDI", 0.04)
    monkeypatch.setattr(sorgenti, "GB_LIBERI_MINIMI", 0)


def valore(fotogramma) -> int:
    """Il pixel del fotogramma salvato in JPEG (un'immagine tutta uguale torna uguale a meno di un paio di livelli)."""
    return int(immagine_di(fotogramma)[0, 0, 0])


def aspetta_fotogramma(flusso: FlussoDalVivo, valore_minimo: int):
    """Il primo fotogramma con il pixel almeno uguale a valore_minimo (None se non arriva entro 5 s)."""
    scadenza = time.monotonic() + 5
    while time.monotonic() < scadenza:
        fotogramma = flusso.leggi()
        if fotogramma is not None and valore(fotogramma) >= valore_minimo:
            return fotogramma
        time.sleep(0.005)
    return None


def aspetta_che_cada(flusso: FlussoDalVivo) -> None:
    scadenza = time.monotonic() + 5
    while not flusso.persa and time.monotonic() < scadenza:
        time.sleep(0.005)


def test_flusso_dal_vivo_salva_tutti_i_fotogrammi_in_ordine_con_l_ora_del_pts(monkeypatch, attese_brevi, tmp_path):
    # 50 al secondo per 1,2 s, arrivati a gruppi di 6: si tengono quelli a 0,1 s di distanza secondo il PTS (non
    # secondo quando arrivano), tutti, in ordine, ognuno nel suo file
    catture = [CatturaFinta(0, 60, passo_ms=20, gruppo=6), CatturaFinta(0, 0, aperta=False)]
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta(catture).apri)
    flusso = FlussoDalVivo("rtsp://telecamera-finta", 10, "prova", tmp_path / "prova", time.monotonic())
    aspetta_che_cada(flusso)
    fotogrammi = []
    while flusso.prossimi_secondi() is not None:
        fotogrammi.append(flusso.leggi())
    assert flusso.leggi() is None
    assert len(fotogrammi) == 12
    for indice in range(12):
        assert abs(valore(fotogrammi[indice]) - 5 * indice) <= 2
        assert Path(fotogrammi[indice].percorso).exists()
        assert Path(fotogrammi[indice].percorso).name.startswith(str(indice).zfill(8) + "_")
        assert fotogrammi[indice].immagine is None
    for indice in range(1, 12):
        assert fotogrammi[indice].secondi - fotogrammi[indice - 1].secondi == pytest.approx(0.1, abs=0.0015)
    # il controllo dei pixel l'ha fatto il thread: il primo fotogramma è sempre cambiato
    assert fotogrammi[0].cambiata
    flusso.lascia(fotogrammi[0])
    assert not Path(fotogrammi[0].percorso).exists()
    flusso.ferma()
    assert not flusso.finita


def test_flusso_fermato_lascia_i_fotogrammi_in_attesa(monkeypatch, attese_brevi, tmp_path):
    catture = [CatturaFinta(0, 20, passo_ms=10), CatturaFinta(0, 0, aperta=False)]
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta(catture).apri)
    cartella = tmp_path / "prova"
    cartella.mkdir()
    (cartella / "00000007_700.jpg").write_bytes(b"avanzo di un giro finito male")
    flusso = FlussoDalVivo("rtsp://telecamera-finta", 10, "prova", cartella, time.monotonic())
    assert not (cartella / "00000007_700.jpg").exists()
    aspetta_che_cada(flusso)
    assert len(list(cartella.iterdir())) > 0
    flusso.ferma()
    assert list(cartella.iterdir()) == []


def test_ora_dall_orologio_se_il_pts_non_vale(monkeypatch, attese_brevi, tmp_path):
    # PTS sempre 0: l'ora viene dall'orologio del PC, comunque sempre in avanti
    catture = [CatturaFinta(0, 30, passo_ms=0), CatturaFinta(0, 0, aperta=False)]
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta(catture).apri)
    flusso = FlussoDalVivo("rtsp://telecamera-finta", 1000, "prova", tmp_path / "prova", time.monotonic())
    aspetta_che_cada(flusso)
    secondi = []
    while flusso.prossimi_secondi() is not None:
        secondi.append(flusso.leggi().secondi)
    flusso.ferma()
    assert len(secondi) == 30
    for indice in range(1, 30):
        assert secondi[indice] >= secondi[indice - 1]
    assert secondi[-1] - secondi[0] > 0.03


def test_mjpeg_via_http_usa_l_orologio(monkeypatch, attese_brevi, tmp_path):
    # MJPEG via HTTP (prova a mano del 09/12): il PTS va a metà dell'orologio (ffmpeg suppone 25 al secondo); con il
    # PTS l'ora restava indietro e a 15 al secondo se ne salvavano 6 invece di 10. Per questi stream vale l'orologio
    # orologio finto: l'ora di arrivo e quella che legge sorgenti sono la stessa, anche con il PC occupato
    orologio = OrologioFinto()
    monkeypatch.setattr(sorgenti, "time", orologio)
    cattura = CatturaFinta(0, 40, passo_ms=40, velocita_pts=0.5, orologio=orologio)
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta([cattura, CatturaFinta(0, 0, aperta=False)]).apri)
    inizio = orologio.monotonic()
    flusso = FlussoDalVivo("http://telecamera-finta/video", 10, "prova", tmp_path / "prova", inizio)
    aspetta_che_cada(flusso)
    controllati = 0
    while flusso.prossimi_secondi() is not None:
        fotogramma = flusso.leggi()
        numero = min(valore(fotogramma), len(cattura.arrivi) - 1)
        # l'ora è quella di arrivo (il JPEG sbaglia il numero di ±2, 80 ms)
        assert abs(fotogramma.secondi - (cattura.arrivi[numero] - inizio)) < 0.15
        controllati = controllati + 1
    statistiche = flusso.statistiche_del_minuto()
    flusso.ferma()
    assert controllati >= 10
    assert statistiche["ora_dal_pts_percento"] == 0.0


def test_pts_che_resta_indietro_si_lascia_per_l_orologio(monkeypatch, attese_brevi, tmp_path):
    # una telecamera RTSP con il PTS che va a metà dell'orologio: quando è indietro più di PTS_INDIETRO_MASSIMO vale
    # l'orologio fino alla prossima connessione
    monkeypatch.setattr(sorgenti, "PTS_INDIETRO_MASSIMO", 0.4)
    cattura = CatturaFinta(0, 75, passo_ms=40, velocita_pts=0.5)
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta([cattura, CatturaFinta(0, 0, aperta=False)]).apri)
    inizio = time.monotonic()
    flusso = FlussoDalVivo("rtsp://telecamera-finta/stream1", 10, "prova", tmp_path / "prova", inizio)
    aspetta_che_cada(flusso)
    controllati = 0
    while flusso.prossimi_secondi() is not None:
        fotogramma = flusso.leggi()
        numero = min(valore(fotogramma), len(cattura.arrivi) - 1)
        # dopo 1,2 s (scarto di 0,4 s a 0,8 s): l'ora è quella di arrivo
        if numero >= 30:
            assert abs(fotogramma.secondi - (cattura.arrivi[numero] - inizio)) < 0.15
            controllati = controllati + 1
    flusso.ferma()
    assert controllati >= 10


def test_dopo_un_ritardo_del_thread_resta_l_ora_del_pts(monkeypatch, attese_brevi, tmp_path):
    # prova a casa del 09/12: 6,4 fotogrammi salvati al secondo invece di 10. Il PC occupato ferma il thread più di
    # 2 s: prima da lì valeva l'orologio, e con i fotogrammi che arrivano a gruppi ne restava uno per gruppo. Il PTS
    # dice l'ora vera anche quando il thread è indietro: si tengono tutti quelli della griglia
    catture = [CatturaFinta(0, 100, passo_ms=20, gruppo=5, pausa_a=40, pausa_s=2.5), CatturaFinta(0, 0, aperta=False)]
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta(catture).apri)
    flusso = FlussoDalVivo("rtsp://telecamera-finta", 20, "prova", tmp_path / "prova", time.monotonic())
    aspetta_che_cada(flusso)
    secondi = []
    while flusso.prossimi_secondi() is not None:
        secondi.append(flusso.leggi().secondi)
    statistiche = flusso.statistiche_del_minuto()
    flusso.ferma()
    # 100 fotogrammi a 50 al secondo (2 s di PTS) e la griglia a 20 al secondo: 40, senza buchi (un fotogramma ogni
    # 20 ms, quindi a 40 o 60 ms l'uno dall'altro)
    assert len(secondi) >= 39
    for indice in range(1, len(secondi)):
        assert secondi[indice] - secondi[indice - 1] < 0.065
    assert statistiche["ora_dal_pts_percento"] > 95


def test_pts_che_va_piano_dentro_ogni_gop_si_lascia_per_l_orologio(monkeypatch, attese_brevi, tmp_path):
    # seconda prova a casa, 09/12: Tapo a 15 al secondo, salvati 6,4 al secondo invece di 10. Nei nomi dei file un buco
    # di 0,4 s ogni secondo: il PTS va avanti di 40 ms a fotogramma invece di 67 (ffmpeg suppone 25 al secondo) e
    # torna giusto a ogni gruppo di immagini (un secondo). Il passo tipico del PTS (40 ms) non è il tempo tra due
    # fotogrammi arrivati (67 ms): vale l'orologio, e se ne salvano 10 al secondo
    orologio = OrologioFinto()
    monkeypatch.setattr(sorgenti, "time", orologio)
    cattura = CatturaFinta(0, 450, passo_ms=1000 / 15, velocita_pts=0.6, gop=15, orologio=orologio)
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta([cattura, CatturaFinta(0, 0, aperta=False)]).apri)
    flusso = FlussoDalVivo("rtsp://telecamera-finta/stream1", 10, "prova", tmp_path / "prova", orologio.monotonic())
    aspetta_che_cada(flusso)
    secondi = []
    while flusso.prossimi_secondi() is not None:
        secondi.append(flusso.leggi().secondi)
    flusso.ferma()
    # dopo il controllo dei primi 10 s: 10 al secondo, e l'ora è quella di arrivo
    dopo_il_controllo = []
    for valore_secondi in secondi:
        if valore_secondi >= sorgenti.SECONDI_CONTROLLO_PTS + 1:
            dopo_il_controllo.append(valore_secondi)
    durata = dopo_il_controllo[-1] - dopo_il_controllo[0]
    assert len(dopo_il_controllo) / durata == pytest.approx(10, abs=0.3)
    for indice in range(1, len(dopo_il_controllo)):
        assert dopo_il_controllo[indice] - dopo_il_controllo[indice - 1] < 0.14


def test_pts_lento_del_20_per_cento_si_lascia_dopo_30_secondi_di_ritardo(monkeypatch, attese_brevi, tmp_path):
    # piano 11/12: una telecamera a 12 al secondo con il PTS all'80% dell'orologio passa il controllo del passo (30% di
    # tolleranza: al 10% anche un flusso giusto veniva preso per sbagliato all'avvio, 9,3 salvati al secondo invece di
    # 10) e si salvano 8 al secondo; quando il PTS resta indietro di PTS_INDIETRO_MASSIMO (dopo 150 s) vale l'orologio
    orologio = OrologioFinto()
    monkeypatch.setattr(sorgenti, "time", orologio)
    cattura = CatturaFinta(0, 2400, passo_ms=1000 / 12, velocita_pts=0.8, orologio=orologio)
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta([cattura, CatturaFinta(0, 0, aperta=False)]).apri)
    flusso = FlussoDalVivo("rtsp://telecamera-finta/stream1", 10, "prova", tmp_path / "prova", orologio.monotonic())
    aspetta_che_cada(flusso)
    secondi = []
    while flusso.prossimi_secondi() is not None:
        secondi.append(flusso.leggi().secondi)
    flusso.ferma()
    # gli ultimi 30 s (ora dall'orologio; alla riconnessione il PTS si riprova da capo): 10 al secondo
    ultimi = []
    for valore_secondi in secondi:
        if valore_secondi >= secondi[-1] - 30:
            ultimi.append(valore_secondi)
    assert len(ultimi) / 30 == pytest.approx(10, abs=0.3)


def test_fotogrammi_a_gruppi_con_l_orologio_se_ne_salvano_10_al_secondo(monkeypatch, attese_brevi, tmp_path):
    # MJPEG via HTTP (ora dall'orologio) a 15 al secondo, che arrivano a gruppi di 3 ogni 0,2 s: la griglia di 0,1 s
    # recupera i punti saltati tenendo due fotogrammi dello stesso gruppo, e se ne salvano 10 al secondo, non 5
    orologio = OrologioFinto()
    monkeypatch.setattr(sorgenti, "time", orologio)
    cattura = CatturaFinta(0, 150, passo_ms=1000 / 15, gruppo=3, orologio=orologio)
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta([cattura, CatturaFinta(0, 0, aperta=False)]).apri)
    flusso = FlussoDalVivo("http://telecamera-finta/video", 10, "prova", tmp_path / "prova", orologio.monotonic())
    aspetta_che_cada(flusso)
    quanti = 0
    while flusso.prossimi_secondi() is not None:
        flusso.leggi()
        quanti = quanti + 1
    flusso.ferma()
    # 150 fotogrammi in 10 s
    assert quanti == pytest.approx(100, abs=3)


def test_disco_pieno_niente_salvataggi_e_un_messaggio(monkeypatch, attese_brevi, tmp_path, capsys):
    catture = [CatturaFinta(0, 20, passo_ms=10), CatturaFinta(0, 0, aperta=False)]
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta(catture).apri)
    monkeypatch.setattr(sorgenti, "GB_LIBERI_MINIMI", 10 ** 9)
    flusso = FlussoDalVivo("rtsp://telecamera-finta", 1000, "Kitchen camera", tmp_path / "prova", time.monotonic())
    aspetta_che_cada(flusso)
    assert flusso.leggi() is None
    statistiche = flusso.statistiche_del_minuto()
    flusso.ferma()
    assert statistiche["salvati"] == 0
    assert statistiche["saltati"] == 20
    assert capsys.readouterr().out.count("disk of this computer is almost full") == 1


def test_flusso_caduto_si_ricollega(monkeypatch, capsys, attese_brevi, tmp_path):
    # cade dopo 3 fotogrammi, la prima riapertura non riesce, la seconda sì
    catture = [CatturaFinta(0, 3), CatturaFinta(0, 0, aperta=False), CatturaFinta(100, 100)]
    apertura = AperturaFinta(catture)
    monkeypatch.setattr(sorgenti, "nuova_cattura", apertura.apri)
    flusso = FlussoDalVivo("rtsp://telecamera-finta", 1000, "ingresso", tmp_path / "ingresso", time.monotonic())
    fotogramma = aspetta_fotogramma(flusso, 95)
    statistiche = flusso.statistiche_del_minuto()
    flusso.ferma()
    assert fotogramma is not None
    assert apertura.aperture >= 3
    assert statistiche["riconnessioni"] >= 2
    assert not flusso.finita
    registro = capsys.readouterr().out
    assert "ingresso: connected." in registro
    # un messaggio solo per la caduta, anche se la prima riapertura non riesce (Marco, 07/12: niente riga a tentativo)
    assert registro.count("ingresso: no video.") == 1
    assert "ingresso: the video is back." in registro
    # mai l'indirizzo nel registro
    assert "rtsp://" not in registro


def telecamera_locale(sorgente: str) -> TelecameraLocale:
    return TelecameraLocale(id="cucina", nome="Kitchen camera", stanza="kitchen", sorgente=sorgente,
                            analizzatori=["caduta"])


def test_telecamera_spenta_all_avvio_non_ferma_il_programma(monkeypatch, attese_brevi, tmp_path):
    # apri_sorgente apre i flussi dal vivo nel thread: niente errore se all'inizio la telecamera non risponde
    catture = [CatturaFinta(0, 0, aperta=False), CatturaFinta(50, 100)]
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta(catture).apri)
    monkeypatch.setattr(sorgenti, "CARTELLA_FOTOGRAMMI", tmp_path / "fotogrammi")
    flusso = apri_sorgente(telecamera_locale("rtsp://telecamera-finta"), 1000, None, time.monotonic())
    fotogramma = aspetta_fotogramma(flusso, 45)
    flusso.ferma()
    assert fotogramma is not None
    # la cartella è quella dell'id della telecamera
    assert Path(fotogramma.percorso).parent == tmp_path / "fotogrammi" / "cucina"


def test_attesa_crescente_con_tetto():
    assert prossima_attesa(1) == 2
    assert prossima_attesa(16) == 32
    assert prossima_attesa(32) == 60
    assert prossima_attesa(60) == 60


def test_apri_sorgente_sceglie_il_tipo(tmp_path):
    percorso = tmp_path / "prova.mp4"
    scrivi_video(percorso, 5, 25)
    video = apri_sorgente(telecamera_locale(str(percorso)), 5, None, time.monotonic())
    assert isinstance(video, VideoRegistrato)
    video.ferma()


def test_video_registrato_dice_i_secondi_del_prossimo_senza_perderlo(tmp_path):
    percorso = tmp_path / "prova.mp4"
    scrivi_video(percorso, 10, 10)
    video = VideoRegistrato(str(percorso), 10, "prova")
    assert video.prossimi_secondi() == pytest.approx(0.0)
    assert video.prossimi_secondi() == pytest.approx(0.0)
    assert video.leggi().secondi == pytest.approx(0.0)
    assert video.prossimi_secondi() == pytest.approx(0.1)
    numero = 1
    while video.leggi() is not None:
        numero = numero + 1
    assert numero == 10
    assert video.prossimi_secondi() is None
    assert video.finita


def test_senza_video_dopo_30_secondi_o_se_caduta():
    # Marco, 10/12: la web app avvisa se la telecamera non manda video; anche una lettura bloccata senza errore
    flusso = FlussoDalVivo.__new__(FlussoDalVivo)
    flusso.persa = False
    flusso.ultimo_arrivo = 100.0
    assert not flusso.senza_video(120.0)
    assert flusso.senza_video(131.0)
    flusso.persa = True
    assert flusso.senza_video(101.0)
