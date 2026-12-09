"""Test della telecamera spostata (coordinatore, 09/12: zone finite sulla finestra e sulla porta a vetri, pasto e
farmaco falsi): ORB + omografia contro la foto salvata con le zone; zone che seguono uno spostamento piccolo,
analizzatori di zona fermi per uno grande."""

from pathlib import Path

import cv2
import numpy as np
import ultralytics

from contratti.configurazione import Personalizzazione, TelecameraLocale

from casa.farmaco import AnalizzatoreFarmaco
from casa.caduta import AnalizzatoreCaduta
from casa.principale import (Specialisti, Telecamera, controlla_lo_spostamento, crea_analizzatori)
from casa.registro import RegistroLocale
from casa.segni import RilevatoreSegni
from casa.sorgenti import Fotogramma
from casa.spostamento import ControlloSpostamento, percorso_riferimento, zone_spostate

GENERATORE = np.random.default_rng(0)


def scena() -> np.ndarray:
    """Una stanza vera: la foto d'esempio di Ultralytics (zidane.jpg, 1280×720)."""
    return cv2.imread(str(Path(ultralytics.__file__).parent / "assets" / "zidane.jpg"))


def con_rumore(immagine: np.ndarray) -> np.ndarray:
    rumore = GENERATORE.normal(0, 4, immagine.shape)
    return np.clip(immagine + rumore, 0, 255).astype(np.uint8)


def spostata(immagine: np.ndarray, dx: float, dy: float) -> np.ndarray:
    """La telecamera girata: l'immagine scorre di dx, dy (frazioni della misura)."""
    altezza, larghezza = immagine.shape[:2]
    matrice = np.array([[1, 0, dx * larghezza], [0, 1, dy * altezza]], np.float32)
    return con_rumore(cv2.warpAffine(immagine, matrice, (larghezza, altezza), borderMode=cv2.BORDER_REPLICATE))


def test_ferma_poco_e_molto():
    controllo = ControlloSpostamento(scena())
    assert controllo.controlla(con_rumore(scena())).tipo == "ferma"
    # spostata del 4%: serve la conferma di un secondo controllo, poi le zone seguono
    assert controllo.controlla(spostata(scena(), 0.04, 0.0)) is None
    esito = controllo.controlla(spostata(scena(), 0.04, 0.0))
    assert esito.tipo == "poco"
    angolo = cv2.perspectiveTransform(np.array([[[0.0, 0.0]]], np.float32), esito.omografia)[0, 0]
    assert abs(angolo[0] - 0.04) < 0.01
    assert abs(angolo[1]) < 0.01
    # spostata del 25%: troppo, le zone vanno ridisegnate
    assert controllo.controlla(spostata(scena(), 0.25, 0.0)) is None
    assert controllo.controlla(spostata(scena(), 0.25, 0.0)).tipo == "molto"


def test_un_muro_bianco_non_e_uno_spostamento():
    # buio o un muro senza dettagli: il confronto fallisce, ma non dice che la telecamera si è mossa
    controllo = ControlloSpostamento(scena())
    for volta in range(5):
        assert controllo.controlla(np.full((720, 1280, 3), 128, np.uint8)) is None


def test_una_scena_diversa_per_tre_controlli_e_spostata_di_molto():
    controllo = ControlloSpostamento(scena())
    altra = cv2.imread(str(Path(ultralytics.__file__).parent / "assets" / "bus.jpg"))
    assert controllo.controlla(altra) is None
    assert controllo.controlla(altra) is None
    assert controllo.controlla(altra).tipo == "molto"


def test_zone_spostate_dentro_l_immagine():
    zone = TelecameraLocale.model_validate({
        "id": "c", "nome": "C", "stanza": "s", "sorgente": "0", "analizzatori": [],
        "zone": [{"id": "t", "tipo": "tavolo", "punti": [[0.5, 0.5], [0.98, 0.5], [0.98, 0.9]]}]}).zone
    traslazione = np.array([[1, 0, 0.04], [0, 1, 0], [0, 0, 1]], np.float64)
    nuove = zone_spostate(zone, traslazione)
    assert nuove[0].punti == [[0.54, 0.5], [1.0, 0.5], [1.0, 0.9]]
    assert nuove[0].id == "t"


def telecamera_con_zone(tmp_path) -> Telecamera:
    locale = TelecameraLocale.model_validate({
        "id": "soggiorno", "nome": "Living room", "stanza": "living room", "sorgente": "rtsp://finta",
        "analizzatori": ["caduta", "farmaco"],
        "zone": [{"id": "letto", "tipo": "letto", "punti": [[0.1, 0.5], [0.4, 0.5], [0.4, 0.9], [0.1, 0.9]]},
                 {"id": "pillole", "tipo": "portapillole",
                  "punti": [[0.6, 0.6], [0.7, 0.6], [0.7, 0.7], [0.6, 0.7]]}]})
    personalizzazione = Personalizzazione.model_validate({"anziano": {"nome": "Anna"}})
    specialisti = Specialisti()
    analizzatori = crea_analizzatori(locale, personalizzazione, specialisti)
    telecamera = Telecamera(locale.id, locale.stanza, None, analizzatori, False, RilevatoreSegni(locale, None))
    telecamera.locale = locale
    telecamera.personalizzazione = personalizzazione
    telecamera.specialisti = specialisti
    telecamera.cartella_riferimenti = tmp_path
    return telecamera


def letto_del_letto(telecamera: Telecamera) -> list:
    for analizzatore in telecamera.analizzatori:
        if isinstance(analizzatore, AnalizzatoreCaduta):
            return analizzatore.letti[0].punti
    return []


def ha_il_farmaco(telecamera: Telecamera) -> bool:
    for analizzatore in telecamera.analizzatori:
        if isinstance(analizzatore, AnalizzatoreFarmaco):
            return True
    return False


def test_le_zone_seguono_la_telecamera_e_si_fermano_se_spostata_di_molto(tmp_path, capsys):
    telecamera = telecamera_con_zone(tmp_path)
    registro = RegistroLocale(str(tmp_path / "registro.sqlite3"))
    # senza foto (zone di prima di questa versione): si prende quella di adesso
    controlla_lo_spostamento(telecamera, Fotogramma(con_rumore(scena()), 0.0), registro, None)
    assert percorso_riferimento(tmp_path, "soggiorno").exists()
    assert telecamera.spostamento is not None
    # spostata del 4%: al secondo 30 non si guarda ancora (un controllo al minuto); al 60 sì, e dopo la conferma
    # (10 s) le zone si spostano con lei
    controlla_lo_spostamento(telecamera, Fotogramma(spostata(scena(), 0.04, 0.0), 30.0), registro, None)
    assert telecamera.secondi_prossimo_controllo == 60.0
    controlla_lo_spostamento(telecamera, Fotogramma(spostata(scena(), 0.04, 0.0), 60.0), registro, None)
    assert telecamera.secondi_prossimo_controllo == 70.0
    controlla_lo_spostamento(telecamera, Fotogramma(spostata(scena(), 0.04, 0.0), 70.0), registro, None)
    assert abs(letto_del_letto(telecamera)[0][0] - 0.14) < 0.01
    assert ha_il_farmaco(telecamera)
    # poi spostata di molto: il farmaco si ferma (la caduta no) e la finestra lo dice una volta sola
    for secondi in (130.0, 140.0, 150.0, 160.0):
        controlla_lo_spostamento(telecamera, Fotogramma(spostata(scena(), 0.3, 0.0), secondi), registro, None)
    assert not ha_il_farmaco(telecamera)
    assert letto_del_letto(telecamera)[0][0] == 0.1
    uscita = capsys.readouterr().out
    assert uscita.count("Living room: The camera has moved. Draw the zones again: http://127.0.0.1:48731/") == 1
    assert "problem-moved" in uscita
    # rimessa a posto: tutto come prima
    controlla_lo_spostamento(telecamera, Fotogramma(con_rumore(scena()), 230.0), registro, None)
    assert ha_il_farmaco(telecamera)
    assert "back where its zones were drawn" in capsys.readouterr().out
    registro.chiudi()
