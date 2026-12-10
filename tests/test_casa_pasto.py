"""Test dell'analizzatore pasto con un tavolo sintetico (piatto bianco, cibo arancione) e un modello del piatto finto
che vede il cibo dai pixel colorati; una prova dei pesi veri se ci sono."""

import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import cv2
import numpy as np
import pytest

from contratti.configurazione import TelecameraLocale, Zona
from contratti.eventi import LETTORE_EVENTO, leggi_evento

from casa.aspetto_zona import AreaZona
from casa.pasto import AnalizzatorePasto, ModelloPiatto, coperti_dalle_persone, punto_a_tavola, quanto_mangiato
from casa.percezione import Oggetto, Osservazione, Persona
from casa.principale import PESI_CIBO
from casa.zone import zona_allargata

ROMA = ZoneInfo("Europe/Rome")
INIZIO = datetime.datetime(2026, 12, 1, 12, 30, tzinfo=ROMA)
# tavolo: pixel 40-160 × 100-180 di un fotogramma 200×200
SALA = TelecameraLocale.model_validate({
    "id": "sala", "nome": "Dining room", "stanza": "dining room", "sorgente": "x.mp4", "analizzatori": ["pasto"],
    "zone": [{"id": "tavolo", "tipo": "tavolo", "punti": [[0.2, 0.5], [0.8, 0.5], [0.8, 0.9], [0.2, 0.9]]}],
})
PIATTO = Oggetto("bowl", np.array([80, 120, 120, 160], np.float32), 0.6)
PIZZA = Oggetto("pizza", np.array([85, 122, 115, 140], np.float32), 0.5)
SENZA_PIATTO = -1


def con_punti(punti: dict) -> np.ndarray:
    keypoint = np.zeros((17, 3), np.float32)
    for indice in punti:
        keypoint[indice] = [punti[indice][0], punti[indice][1], 0.9]
    return keypoint


# seduta dietro il tavolo (piatto a 80-120 × 120-160): mani e anche sul tavolo, braccia e busto fuori dal piatto
PUNTI_SEDUTA = {0: (100, 55), 5: (80, 75), 6: (120, 75), 7: (65, 95), 8: (135, 95), 9: (70, 104), 10: (130, 104),
                11: (85, 112), 12: (115, 112)}
SEDUTA = Persona(1, np.array([60, 40, 140, 115], np.float32), 0.85, con_punti(PUNTI_SEDUTA))
# un boccone: il polso destro al naso
PUNTI_BOCCONE = dict(PUNTI_SEDUTA)
PUNTI_BOCCONE[8] = (115, 90)
PUNTI_BOCCONE[10] = (102, 62)
BOCCONE = Persona(1, np.array([60, 40, 140, 115], np.float32), 0.85, con_punti(PUNTI_BOCCONE))


class ModelloPiattoFinto:
    """Il cibo sono i pixel colorati (il piatto è bianco, il tavolo grigio); ricorda quante volte l'hanno chiamato."""

    def __init__(self):
        self.chiamate = 0

    def maschera_cibo(self, ritaglio: np.ndarray) -> np.ndarray:
        self.chiamate = self.chiamate + 1
        hsv = cv2.cvtColor(ritaglio, cv2.COLOR_BGR2HSV)
        return hsv[:, :, 1] >= 60


def fotogramma(righe_di_cibo: int) -> np.ndarray:
    """Tavolo grigio con il piatto bianco (40×40 px) e il cibo arancione nelle prime righe del piatto."""
    immagine = np.full((200, 200, 3), 150, np.uint8)
    if righe_di_cibo == SENZA_PIATTO:
        return immagine
    immagine[120:160, 80:120] = 230
    immagine[120:120 + righe_di_cibo, 80:120] = (30, 120, 220)
    return immagine


def analizza(analizzatore: AnalizzatorePasto, sequenza: list) -> list:
    """Un passo ogni 10 secondi: sequenza[i] = (persona o None, righe di cibo, oggetti visti)."""
    eventi = []
    for passo in range(len(sequenza)):
        persone = []
        if sequenza[passo][0] is not None:
            persone.append(sequenza[passo][0])
        ora = INIZIO + datetime.timedelta(seconds=passo * 10)
        osservazione = Osservazione("sala", "dining room", ora, fotogramma(sequenza[passo][1]), persone,
                                    sequenza[passo][2])
        for evento in analizzatore.elabora(osservazione):
            eventi.append(evento)
    for evento in analizzatore.fine():
        eventi.append(evento)
    return eventi


def scena(sequenza: list, modello=None) -> list:
    if modello is None:
        modello = ModelloPiattoFinto()
    return analizza(AnalizzatorePasto(SALA, modello), sequenza)


def ripeti(persona: Persona | None, righe_di_cibo: int, quante: int, oggetti: list) -> list:
    sequenza = []
    for volta in range(quante):
        sequenza.append((persona, righe_di_cibo, oggetti))
    return sequenza


def mangia(righe_di_cibo: int, quante: int, oggetti: list) -> list:
    """A tavola, un boccone ogni 30 s: due passi con il polso al naso (un gesto) e uno con le mani sul tavolo."""
    sequenza = []
    for volta in range(quante):
        persona = BOCCONE
        if volta % 3 == 2:
            persona = SEDUTA
        sequenza.append((persona, righe_di_cibo, oggetti))
    return sequenza


# il tavolo vuoto per 70 s: a 60 s si fotografa
VUOTO = ripeti(None, SENZA_PIATTO, 7, [])


def test_quanto_mangiato_tre_categorie():
    assert quanto_mangiato(0) == "meno_di_meta"
    assert quanto_mangiato(34.9) == "meno_di_meta"
    assert quanto_mangiato(35) == "meta"
    assert quanto_mangiato(75) == "meta"
    assert quanto_mangiato(75.1) == "tutto"
    assert quanto_mangiato(100) == "tutto"


def test_pasto_con_quanto_mangiato():
    # tavolo vuoto, poi a tavola il piatto è pieno al 60% (24 righe su 40): mangia per 3 minuti, si alza e lascia il
    # piatto al 15%: 75%
    sequenza = VUOTO + mangia(24, 18, [PIATTO, PIZZA]) + ripeti(None, 6, 10, [PIATTO])
    modello = ModelloPiattoFinto()
    eventi = scena(sequenza, modello)
    # il modello gira solo sul tavolo vuoto (1), all'inizio (3 misure) e alla fine (3 misure)
    assert modello.chiamate == 7
    assert len(eventi) == 1
    evento = eventi[0]
    assert evento.tipo == "pasto"
    # dal primo boccone all'ultimo momento a tavola
    assert evento.inizio == INIZIO + datetime.timedelta(seconds=70)
    assert evento.fine == INIZIO + datetime.timedelta(seconds=240)
    assert evento.valori.cibi == ["pizza"]
    assert evento.valori.quanto_mangiato == "meta"
    # tutte le prove: bocconi e cibo nuovo, visto anche dal rilevatore, e sceso
    assert evento.confidenza == pytest.approx(1.0)
    assert evento.foto_prova is not None
    assert leggi_evento(LETTORE_EVENTO.dump_python(evento, mode="json")) == evento


def test_seduta_senza_piatto_non_e_pasto():
    assert scena(VUOTO + mangia(0, 30, []) + ripeti(None, 0, 10, [])) == []


def test_seduta_poco_non_e_pasto():
    # quattro bocconi in 110 s: il pasto si apre ma dura meno di 2 minuti
    assert scena(VUOTO + mangia(24, 12, [PIATTO]) + ripeti(None, 6, 10, [PIATTO])) == []


def test_a_tavola_senza_bocconi_non_e_pasto():
    # piatto pieno davanti per 3 minuti, ma la mano non va mai alla bocca
    assert scena(VUOTO + ripeti(SEDUTA, 24, 18, [PIATTO, PIZZA]) + ripeti(None, 24, 10, [PIATTO])) == []


def test_due_bocconi_non_aprono_il_pasto():
    # due bocconi, poi 3 minuti senza: il terzo arriva troppo tardi per la stessa finestra di 3 minuti
    sequenza = VUOTO + mangia(24, 6, [PIATTO]) + ripeti(SEDUTA, 24, 18, [PIATTO]) + mangia(24, 3, [PIATTO])
    assert scena(sequenza + ripeti(None, 6, 10, [PIATTO])) == []


def test_la_fruttiera_del_tavolo_vuoto_non_e_un_pasto():
    # la ciotola con il cibo era già sul tavolo vuoto: né il rilevatore né il modello del piatto la contano
    sequenza = (ripeti(None, 24, 7, [PIATTO, PIZZA]) + mangia(24, 18, [PIATTO, PIZZA])
                + ripeti(None, 24, 10, [PIATTO, PIZZA]))
    assert scena(sequenza) == []


def test_senza_foto_del_tavolo_vuoto_conta_il_cibo_che_scende():
    # a tavola già dal primo fotogramma: non si sa che cosa sul tavolo è nuovo, ma il cibo scende da 24 a 8 righe
    # durante i bocconi (67%, almeno "meta"): è un pasto (Marco, 09/12). Il rilevatore non conta (niente di nuovo)
    eventi = scena(mangia(24, 18, [PIATTO, PIZZA]) + ripeti(None, 8, 10, [PIATTO]))
    assert len(eventi) == 1
    assert eventi[0].valori.quanto_mangiato == "meta"
    assert eventi[0].confidenza == pytest.approx(0.8)
    # il cibo resta com'era (o scende meno di un terzo): seduta a tavola, non un pasto
    assert scena(mangia(24, 18, [PIATTO, PIZZA]) + ripeti(None, 24, 10, [PIATTO])) == []
    assert scena(mangia(24, 18, [PIATTO, PIZZA]) + ripeti(None, 18, 10, [PIATTO])) == []


def test_il_piatto_della_foto_del_vuoto_che_scende_e_un_pasto():
    # seconda prova a casa, 09/12: il piatto era già sul tavolo nella foto del tavolo vuoto. Non è nuovo, ma durante
    # i bocconi scende da 24 a 0 righe: è un pasto, mangiato tutto
    sequenza = (ripeti(None, 24, 7, [PIATTO, PIZZA]) + mangia(24, 10, [PIATTO, PIZZA]) + mangia(0, 8, [PIATTO])
                + ripeti(None, 0, 10, [PIATTO]))
    eventi = scena(sequenza)
    assert len(eventi) == 1
    assert eventi[0].valori.quanto_mangiato == "tutto"


def test_pasto_ancora_in_corso_a_fine_video():
    # nessun "dopo": la fine è l'ultimo momento a tavola (6 righe di 24)
    eventi = scena(VUOTO + mangia(24, 10, [PIATTO]) + mangia(6, 10, [PIATTO]))
    assert len(eventi) == 1
    assert eventi[0].valori.cibi == []
    assert eventi[0].valori.quanto_mangiato == "meta"


def test_piatto_portato_via_alzandosi():
    # finisce metà piatto (da 24 a 12 righe) e si porta via il piatto: conta l'ultimo momento a tavola, non "tutto"
    eventi = scena(VUOTO + mangia(24, 10, [PIATTO]) + mangia(12, 8, [PIATTO]) + ripeti(None, SENZA_PIATTO, 10, []))
    assert len(eventi) == 1
    assert eventi[0].valori.quanto_mangiato == "meta"


def test_cibo_visto_solo_dal_modello_del_piatto():
    # il rilevatore COCO non vede né piatto né cibo (es. un piatto piano): il pasto lo dice il modello del piatto
    # mangia tutto a tavola e lascia il piatto vuoto
    eventi = scena(VUOTO + mangia(24, 10, []) + mangia(0, 8, []) + ripeti(None, 0, 10, []))
    assert len(eventi) == 1
    assert eventi[0].valori.quanto_mangiato == "tutto"
    assert eventi[0].confidenza == pytest.approx(0.8)


def test_senza_pesi_del_piatto_non_misurato():
    analizzatore = AnalizzatorePasto(SALA, None)
    eventi = analizza(analizzatore, VUOTO + mangia(24, 18, [PIATTO]) + ripeti(None, 6, 10, [PIATTO]))
    assert len(eventi) == 1
    assert eventi[0].valori.quanto_mangiato is None


def test_a_tavola_mani_o_anche_ma_non_al_portapillole():
    # portapillole a 100-120 × 100-120 del tavolo (allargato: 95-125 × 95-125)
    portapillole = [zona_allargata(Zona(id="p", tipo="portapillole",
                                        punti=[[0.5, 0.5], [0.6, 0.5], [0.6, 0.6], [0.5, 0.6]]), 1.5)]
    tavolo = SALA.zone[0]
    assert punto_a_tavola(SEDUTA, tavolo, portapillole, 200, 200)
    # solo una mano, nel portapillole allargato: prende le pillole, non è a tavola
    alle_pillole = Persona(2, np.array([90, 30, 140, 99], np.float32), 0.8,
                           con_punti({0: (110, 40), 6: (120, 60), 8: (121, 85), 10: (120, 98)}))
    assert not punto_a_tavola(alle_pillole, tavolo, portapillole, 200, 200)
    # la stessa mano sul tavolo lontano dal portapillole
    lontano = Persona(2, np.array([120, 30, 170, 99], np.float32), 0.8,
                      con_punti({0: (140, 40), 6: (150, 60), 8: (151, 85), 10: (150, 98)}))
    assert punto_a_tavola(lontano, tavolo, portapillole, 200, 200)
    # niente punti della posa: il box sopra il tavolo non basta
    senza_punti = Persona(3, np.array([40, 40, 160, 180], np.float32), 0.8, np.zeros((17, 3), np.float32))
    assert not punto_a_tavola(senza_punti, tavolo, portapillole, 200, 200)


def test_coprono_braccia_busto_e_testa_non_tutto_il_box():
    area = AreaZona(SALA.zone[0], fotogramma(24))
    # il box della seduta scende fino a coprire il piatto, braccia e busto no
    davanti = Persona(1, np.array([60, 40, 140, 170], np.float32), 0.85, con_punti(PUNTI_SEDUTA))
    coperti = coperti_dalle_persone(area, [davanti])
    piatto = area.dentro_i_box([PIATTO.box])
    assert not np.any(coperti & piatto)
    assert coperti[112 - area.y1, 100 - area.x1]   # busto (fino alle anche)
    assert coperti[104 - area.y1, 70 - area.x1]    # polso sinistro
    # senza polsi visti la mano potrebbe essere sul piatto: tutto il box
    senza_polsi = dict(PUNTI_SEDUTA)
    del senza_polsi[9]
    coperti = coperti_dalle_persone(area, [Persona(1, davanti.box, 0.85, con_punti(senza_polsi))])
    assert np.all(coperti[piatto])


@pytest.mark.skipif(not Path(PESI_CIBO).exists(), reason="pesi del cibo non presenti (fuori dal repo)")
def test_modello_vero_del_piatto():
    modello = ModelloPiatto(PESI_CIBO)
    assert list(modello.modello.names.values()) == ["cibo"]
    ritaglio = np.full((120, 160, 3), 128, np.uint8)
    maschera = modello.maschera_cibo(ritaglio)
    assert maschera.shape == (120, 160)
    assert maschera.dtype == bool


def test_piatto_non_misurato():
    # quasi niente cibo all'inizio: quanto ha mangiato non si misura, niente prova che il cibo è sceso
    eventi = scena(VUOTO + mangia(0, 18, [PIATTO]) + ripeti(None, 0, 10, [PIATTO]))
    assert len(eventi) == 1
    assert eventi[0].valori.quanto_mangiato is None
    assert eventi[0].confidenza == pytest.approx(0.7)
