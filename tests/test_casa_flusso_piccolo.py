"""Test del flusso piccolo per lo standby (Marco, 03/12): copia piccola dei file, lettura da un istante del file,
passaggi tra grande e piccolo per i file e per le telecamere dal vivo, ciclo vero con la copia piccola."""

import time

import cv2
import numpy as np

from contratti.configurazione import ConfigurazioneCasa

from casa import sorgenti
from casa.caduta import AnalizzatoreCaduta
from casa.copia_piccola import fai_la_copia, misura_della_copia, percorso_della_copia
from casa.principale import Specialisti, fine_sorgente, nuovo_fotogramma, prepara_telecamere
from casa.sorgenti import FlussoConPiccolo, VideoConCopiaPiccola, VideoRegistrato
from casa.uscita import AnalizzatoreUscita
from test_casa_sorgenti import scrivi_video
from test_casa_standby import (GIORNO, SOGGIORNO, PercezioneScritta, Scena, disegna, persona_in, registro_in,
                               telecamera_con)


def leggi_tutti(video) -> list:
    """(secondi, valore del pixel, larghezza) di tutti i fotogrammi fino alla fine."""
    uscita = []
    while True:
        fotogramma = video.leggi()
        if fotogramma is None:
            break
        uscita.append((round(fotogramma.secondi, 3), int(fotogramma.immagine[0, 0, 0]), fotogramma.immagine.shape[1]))
    return uscita


def test_misura_e_nome_della_copia():
    assert misura_della_copia(1920, 1080, 640) == (640, 360)
    assert misura_della_copia(64, 48, 640) == (64, 48)  # un video già piccolo non si ingrandisce
    assert percorso_della_copia("data/video/cucina.mp4") == "data/video/cucina_piccola.mp4"


def colonna_chiara(fotogramma) -> int:
    """Dov'è la colonna chiara a metà altezza (in pixel dell'immagine)."""
    immagine = fotogramma.immagine
    return int(np.argmax(immagine[immagine.shape[0] // 2, :, 0]))


def test_copia_piccola_con_gli_stessi_istanti(tmp_path):
    # nel fotogramma i una colonna chiara a x = 2i: nella copia larga la metà dev'essere a x = i, agli stessi secondi
    percorso = str(tmp_path / "grande.mp4")
    scrittore = cv2.VideoWriter(percorso, cv2.VideoWriter_fourcc(*"mp4v"), 25, (128, 64))
    for indice in range(50):
        immagine = np.full((64, 128, 3), 30, np.uint8)
        immagine[:, 2 * indice:2 * indice + 4] = 250
        scrittore.write(immagine)
    scrittore.release()
    copia = str(tmp_path / "piccola.mp4")
    assert fai_la_copia(percorso, copia, 64) == 50
    grande = VideoRegistrato(percorso, 25, "prova")
    piccola = VideoRegistrato(copia, 25, "prova")
    for indice in range(50):
        fotogramma_grande = grande.leggi()
        fotogramma_piccolo = piccola.leggi()
        assert fotogramma_piccolo.immagine.shape == (32, 64, 3)
        assert fotogramma_piccolo.secondi == fotogramma_grande.secondi
        assert abs(2 * colonna_chiara(fotogramma_piccolo) - colonna_chiara(fotogramma_grande)) <= 2
    assert piccola.leggi() is None


def test_video_letto_da_un_istante_come_da_capo(tmp_path):
    percorso = tmp_path / "prova.mp4"
    scrivi_video(percorso, 100, 25)  # 4 s, letti a 10 al secondo
    da_capo = leggi_tutti(VideoRegistrato(str(percorso), 10, "prova"))
    for indice in [1, 7, 23]:
        da_qui = leggi_tutti(VideoRegistrato(str(percorso), 10, "prova", da_capo[indice][0]))
        assert da_qui == da_capo[indice:]
    # da un istante che non è di un fotogramma preso: si parte dal turno in cui cade
    assert leggi_tutti(VideoRegistrato(str(percorso), 10, "prova", 1.25))[0][0] == 1.2


def test_video_con_copia_piccola_passa_dall_uno_all_altro(tmp_path):
    grande = tmp_path / "grande.mp4"
    scrivi_video(grande, 100, 25)
    piccola = str(tmp_path / "piccola.mp4")
    fai_la_copia(str(grande), piccola, 32)
    da_capo = leggi_tutti(VideoRegistrato(str(grande), 10, "prova"))
    video = VideoConCopiaPiccola(str(grande), piccola, 10, "prova")
    letti = []
    for volta in range(10):
        letti.append(video.leggi())
    video.passa_alla_piccola(letti[-1].secondi)
    in_standby = []
    for volta in range(15):
        in_standby.append(video.leggi())
    # in standby la copia, dal fotogramma dopo: gli istanti continuano senza buchi
    for indice in range(15):
        assert in_standby[indice].immagine.shape[1] == 32
        assert round(in_standby[indice].secondi, 3) == da_capo[10 + indice][0]
    # risveglio: per l'ultimo secondo (11 fotogrammi) i fotogrammi grandi degli stessi istanti, poi si va avanti
    grandi = video.passa_alla_grande(in_standby[4:])
    assert len(grandi) == 11
    for indice in range(11):
        assert grandi[indice].immagine.shape[1] == 64
        assert grandi[indice].secondi == in_standby[4 + indice].secondi
        assert abs(int(grandi[indice].immagine[0, 0, 0]) - da_capo[14 + indice][1]) <= 3
    assert leggi_tutti(video) == da_capo[25:]
    assert video.finita
    video.ferma()


class TelecameraFinta:
    """Telecamera dal vivo finta: fotogrammi senza fine della misura data, con il pixel uguale a `valore`."""

    def __init__(self, larghezza: int, altezza: int, valore: int):
        self.larghezza = larghezza
        self.altezza = altezza
        self.valore = valore
        self.aperta = True

    def isOpened(self) -> bool:
        return self.aperta

    def read(self):
        if not self.aperta:
            return False, None
        time.sleep(0.002)
        return True, np.full((self.altezza, self.larghezza, 3), self.valore, np.uint8)

    def release(self) -> None:
        self.aperta = False


class AperturePerIndirizzo:
    """Al posto di sorgenti.nuova_cattura: per ogni indirizzo le catture finte nell'ordine in cui si aprono."""

    def __init__(self, catture: dict):
        self.catture = catture

    def apri(self, sorgente: str) -> TelecameraFinta:
        return self.catture[sorgente].pop(0)


def aspetta(flusso, quanti: int) -> list:
    """I prossimi `quanti` fotogrammi del flusso (entro 5 s)."""
    fotogrammi = []
    scadenza = time.monotonic() + 5
    while len(fotogrammi) < quanti and time.monotonic() < scadenza:
        fotogramma = flusso.leggi()
        if fotogramma is not None:
            fotogrammi.append(fotogramma)
        time.sleep(0.003)
    return fotogrammi


def test_flusso_dal_vivo_con_piccolo(monkeypatch):
    grande_riaperta = TelecameraFinta(80, 60, 200)
    aperture = AperturePerIndirizzo({"rtsp://grande": [TelecameraFinta(80, 60, 100), grande_riaperta],
                                     "rtsp://piccolo": [TelecameraFinta(40, 30, 50)]})
    monkeypatch.setattr(sorgenti, "nuova_cattura", aperture.apri)
    flusso = FlussoConPiccolo("rtsp://grande", "rtsp://piccolo", 100, "prova")
    tutti = aspetta(flusso, 3)
    assert int(tutti[-1].immagine[0, 0, 0]) == 100
    # standby: il grande si chiude, si legge il piccolo
    flusso.passa_alla_piccola(tutti[-1].secondi)
    piccoli = aspetta(flusso, 5)
    assert piccoli[-1].immagine.shape == (30, 40, 3)
    tutti = tutti + piccoli
    # risveglio: il secondo prima sono i piccoli ingranditi alla misura del grande
    for fotogramma in flusso.passa_alla_grande(piccoli):
        assert fotogramma.immagine.shape == (60, 80, 3)
    # finché il grande riaperto non arriva i piccoli ingranditi, poi il grande
    dopo = aspetta(flusso, 40)
    tutti = tutti + dopo
    for fotogramma in dopo:
        assert fotogramma.immagine.shape == (60, 80, 3)
    assert int(dopo[-1].immagine[0, 0, 0]) == 200
    # un solo tempo per i due flussi: i secondi non tornano mai indietro
    for indice in range(1, len(tutti)):
        assert tutti[indice].secondi >= tutti[indice - 1].secondi
    flusso.ferma()
    assert not grande_riaperta.aperta


class PercezioneCheMisura(PercezioneScritta):
    """Come PercezioneScritta, e ricorda anche la larghezza delle immagini analizzate."""

    def __init__(self, scena, inizio):
        super().__init__(scena, inizio)
        self.larghezze = []

    def osserva(self, immagine, tracker, con_oggetti, telecamera_id, stanza, ora):
        self.larghezze.append(immagine.shape[1])
        return super().osserva(immagine, tracker, con_oggetti, telecamera_id, stanza, ora)


def gira_sul_file(sorgente, scena: Scena, registro) -> tuple:
    """Il ciclo vero su una sorgente da file; ridà la percezione e la larghezza dei fotogrammi letti in standby."""
    percezione = PercezioneCheMisura(scena, GIORNO)
    telecamera = telecamera_con([AnalizzatoreCaduta(SOGGIORNO), AnalizzatoreUscita(SOGGIORNO, None)])
    telecamera.sorgente = sorgente
    telecamera.tracker = percezione.nuovo_tracker()
    letti_in_standby = []
    while True:
        era_in_standby = telecamera.in_standby
        fotogramma = sorgente.leggi()
        if fotogramma is None:
            break
        if era_in_standby:
            letti_in_standby.append(fotogramma.immagine.shape[1])
        nuovo_fotogramma(telecamera, fotogramma, percezione, GIORNO, registro, None)
    fine_sorgente(telecamera, registro, None)
    return percezione, letti_in_standby


def test_ciclo_con_la_copia_piccola_analizza_gli_stessi_fotogrammi_grandi(tmp_path):
    # ferma fino a 8 s, poi si sposta: in standby si legge la copia 100×100, al risveglio si rianalizza da 7 s sui
    # fotogrammi grandi, esattamente come senza copia
    scena = Scena([persona_in(100)], [persona_in(140)], 8)
    grande = str(tmp_path / "grande.mp4")
    scrittore = cv2.VideoWriter(grande, cv2.VideoWriter_fourcc(*"mp4v"), 10, (200, 200))
    for indice in range(120):
        scrittore.write(disegna(scena.persone(indice / 10), indice, False))
    scrittore.release()
    piccola = str(tmp_path / "piccola.mp4")
    fai_la_copia(grande, piccola, 100)
    senza_copia, letti = gira_sul_file(VideoRegistrato(grande, 10, "prova"), scena, registro_in(tmp_path))
    (tmp_path / "copia").mkdir()
    con_copia, letti_in_standby = gira_sul_file(VideoConCopiaPiccola(grande, piccola, 10, "prova"), scena,
                                                registro_in(tmp_path / "copia"))
    assert len(letti_in_standby) > 30
    for larghezza in letti_in_standby:
        assert larghezza == 100
    assert 7.0 in con_copia.analizzati
    assert con_copia.analizzati == senza_copia.analizzati
    for larghezza in con_copia.larghezze:
        assert larghezza == 200


def test_la_copia_piccola_si_usa_solo_con_il_risparmio(tmp_path):
    grande = tmp_path / "grande.mp4"
    scrivi_video(grande, 20, 10)
    piccola = str(tmp_path / "piccola.mp4")
    fai_la_copia(str(grande), piccola, 32)
    configurazione = ConfigurazioneCasa.model_validate({
        "telecamere": [{"id": "soggiorno", "nome": "Living room", "stanza": "living room", "sorgente": str(grande),
                        "sorgente_piccola": piccola, "analizzatori": ["caduta"]}],
        "personalizzazione": {"anziano": {"nome": "Anna"}}, "cartella_foto_farmaci": str(tmp_path)})
    con_risparmio = prepara_telecamere(configurazione, 10, Specialisti(), True)
    senza_risparmio = prepara_telecamere(configurazione, 10, Specialisti(), False)
    assert isinstance(con_risparmio[0].sorgente, VideoConCopiaPiccola)
    assert isinstance(senza_risparmio[0].sorgente, VideoRegistrato)
    con_risparmio[0].sorgente.ferma()
    senza_risparmio[0].sorgente.ferma()
