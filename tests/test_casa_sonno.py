"""Test del sonno come "persona nel box del letto" (regola di Marco, 02/12): persone scritte a mano, un fotogramma al
secondo, letto dalla zona letto o da un rilevatore finto."""

import datetime
from zoneinfo import ZoneInfo

import numpy as np

from contratti.configurazione import Personalizzazione, TelecameraLocale
from contratti.eventi import LETTORE_EVENTO, leggi_evento

from casa.percezione import Oggetto, Osservazione, Persona
from casa.principale import Specialisti, crea_analizzatori
from casa.segni import RilevatoreSegni
from casa.sonno import SECONDI_PER_ENTRARE, AnalizzatoreSonno

ROMA = ZoneInfo("Europe/Rome")
INIZIO = datetime.datetime(2026, 12, 1, 22, 0, tzinfo=ROMA)
# camera da letto 200×200: la zona letto è il quarto in basso a destra (box 100-200 × 100-200; il box interno ×0,75
# allargato in alto va da 112,5 a 187,5 in orizzontale, da 62,5 a 187,5 in verticale)
CAMERA = TelecameraLocale.model_validate({
    "id": "camera", "nome": "Bedroom", "stanza": "bedroom", "sorgente": "x.mp4", "analizzatori": ["sonno"],
    "zone": [{"id": "letto-camera", "tipo": "letto", "punti": [[0.5, 0.5], [1, 0.5], [1, 1], [0.5, 1]]}],
})
SENZA_ZONA = TelecameraLocale.model_validate({
    "id": "camera", "nome": "Bedroom", "stanza": "bedroom", "sorgente": "x.mp4", "analizzatori": ["sonno"]})


def persona(id_traccia: int, anche: list | None, box: list) -> Persona:
    keypoint = np.zeros((17, 3), np.float32)
    if anche is not None:
        keypoint[11] = [anche[0], anche[1], 0.9]
        keypoint[12] = [anche[0] + 10, anche[1], 0.9]
    return Persona(id_traccia, np.array(box, np.float32), 0.8, keypoint)


# sdraiata nel letto: anche in (150, 140)
NEL_LETTO = persona(1, [145, 140], [110, 120, 190, 160])
# in piedi a sinistra, fuori dal letto
FUORI = persona(3, [45, 90], [30, 20, 70, 140])
# seduta sul bordo del letto: anche dentro il box del letto ma fuori dal box interno
SUL_BORDO = persona(1, [100, 150], [90, 100, 125, 170])
# anche coperte: conta il centro del box, nel letto
SOTTO_LE_COPERTE = persona(1, None, [120, 130, 180, 170])


class RilevatoreFinto:
    """Dà i letti scritti nel test, una lista per chiamata (poi l'ultima); conta le chiamate."""

    def __init__(self, chiamate: list):
        self.risposte = chiamate
        self.chiamate = 0

    def letti(self, immagine):
        indice = min(self.chiamate, len(self.risposte) - 1)
        self.chiamate = self.chiamate + 1
        return self.risposte[indice]


def letto(box: list, confidenza: float) -> Oggetto:
    return Oggetto("bed", np.array(box, np.float32), confidenza)


def ripeti(persone: list, quante: int) -> list:
    sequenza = []
    for volta in range(quante):
        sequenza.append(persone)
    return sequenza


def scena(sequenza: list, telecamera: TelecameraLocale = CAMERA, rilevatore=None, con_fine: bool = True) -> list:
    """sequenza[i] = le persone viste al secondo i."""
    analizzatore = AnalizzatoreSonno(telecamera, rilevatore)
    immagine = np.zeros((200, 200, 3), np.uint8)
    eventi = []
    for secondo in range(len(sequenza)):
        ora = INIZIO + datetime.timedelta(seconds=secondo)
        osservazione = Osservazione("camera", "bedroom", ora, immagine, sequenza[secondo], [])
        for evento in analizzatore.elabora(osservazione):
            eventi.append(evento)
    if con_fine:
        for evento in analizzatore.fine():
            eventi.append(evento)
    return eventi


def secondi(numero: float) -> datetime.datetime:
    return INIZIO + datetime.timedelta(seconds=numero)


def test_un_pezzo_di_sonno():
    # a letto 400 s, poi fuori per più di 3 minuti: il pezzo va da quando entra al primo momento fuori (con un
    # fotogramma al secondo la maggioranza sugli ultimi 2 s lo dice al secondo fotogramma fuori)
    eventi = scena(ripeti([NEL_LETTO], 400) + ripeti([FUORI], 200))
    assert len(eventi) == 1
    evento = eventi[0]
    assert evento.tipo == "sonno"
    assert evento.inizio == secondi(0)
    assert evento.fine == secondi(401)
    assert evento.valori.zona_id == "letto-camera"
    assert evento.confidenza == 0.8
    assert leggi_evento(LETTORE_EVENTO.dump_python(evento, mode="json")) == evento


def test_un_minuto_dentro_non_conta_tre_minuti_si():
    # Marco, 02/12: "a letto" solo dopo 3 minuti di fila dentro
    assert scena(ripeti([NEL_LETTO], 60) + ripeti([FUORI], 200)) == []
    eventi = scena(ripeti([FUORI], 10) + ripeti([NEL_LETTO], 181))
    assert len(eventi) == 1
    assert eventi[0].inizio == secondi(10)


def test_seduta_sul_bordo_non_conta():
    # il box interno: seduta sul bordo anche per 5 minuti non è a letto
    assert scena(ripeti([SUL_BORDO], 300)) == []


def test_sotto_le_coperte_conta_il_centro_del_box():
    eventi = scena(ripeti([SOTTO_LE_COPERTE], 200))
    assert len(eventi) == 1
    assert eventi[0].inizio == secondi(0)
    assert eventi[0].fine is None


def test_sparita_nel_letto_dorme_ancora():
    # a letto 200 s, poi la posa non la vede per 10 minuti, poi è fuori: il pezzo finisce al primo momento fuori
    analizzatore = AnalizzatoreSonno(CAMERA)
    immagine = np.zeros((200, 200, 3), np.uint8)
    sequenza = ripeti([NEL_LETTO], 200) + ripeti([], 600) + ripeti([FUORI], 200)
    eventi = []
    for secondo in range(len(sequenza)):
        ora = secondi(secondo)
        for evento in analizzatore.elabora(Osservazione("camera", "bedroom", ora, immagine, sequenza[secondo], [])):
            eventi.append(evento)
        if secondo == 500:
            assert analizzatore.dorme()
            assert not analizzatore.in_corso()  # pezzo aperto, nessuno in vista: va bene in standby
    assert len(eventi) == 1
    assert eventi[0].fine == secondi(800)


def test_fuori_per_meno_di_tre_minuti_non_sveglia():
    eventi = scena(ripeti([NEL_LETTO], 200) + ripeti([FUORI], 120) + ripeti([NEL_LETTO], 20), con_fine=True)
    assert len(eventi) == 1
    assert eventi[0].fine is None


def test_il_compagno_in_giro_non_sveglia():
    eventi = scena(ripeti([NEL_LETTO], 200) + ripeti([NEL_LETTO, FUORI], 60), con_fine=True)
    assert len(eventi) == 1
    assert eventi[0].fine is None


def test_letto_dal_rilevatore_il_piu_sicuro_ogni_10_minuti():
    # senza zona: il letto è il box del rilevatore (in alto a sinistra), zona_id "letto"; una ricerca dopo dieci
    # minuti trova un box meno sicuro che non sostituisce il primo
    nel_letto_rilevato = persona(1, [40, 40], [10, 20, 80, 60])
    rilevatore = RilevatoreFinto([[letto([0, 20, 100, 80], 0.7)], [letto([100, 100, 200, 200], 0.5)]])
    eventi = scena(ripeti([nel_letto_rilevato], 700) + ripeti([FUORI], 200), SENZA_ZONA, rilevatore)
    assert rilevatore.chiamate == 2
    assert len(eventi) == 1
    assert eventi[0].valori.zona_id == "letto"
    assert eventi[0].confidenza == 0.7  # la minore tra persona (0,8) e letto (0,7)
    assert eventi[0].fine == secondi(701)


def test_senza_letto_trovato_vale_la_zona_e_senza_zona_niente(capsys):
    rilevatore = RilevatoreFinto([[]])
    eventi = scena(ripeti([NEL_LETTO], 200), CAMERA, rilevatore)
    assert len(eventi) == 1
    assert eventi[0].valori.zona_id == "letto-camera"
    assert scena(ripeti([NEL_LETTO], 200), SENZA_ZONA, RilevatoreFinto([[]])) == []
    assert "disegna la zona letto" in capsys.readouterr().out


def test_letto_rilevato_fuori_dalla_zona_letto_non_conta():
    # coordinatore, 02/12: con una zona letto disegnata un "letto" rilevato altrove (un divano con la coperta in alto a
    # sinistra, più sicuro) non conta; vale quello sulla zona e chi è sul divano non dorme
    sul_divano = persona(1, [40, 40], [10, 20, 80, 60])
    divano_e_letto = [letto([0, 20, 90, 80], 0.9), letto([100, 110, 200, 200], 0.6)]
    assert scena(ripeti([sul_divano], 300), CAMERA, RilevatoreFinto([divano_e_letto])) == []
    eventi = scena(ripeti([NEL_LETTO], 300), CAMERA, RilevatoreFinto([divano_e_letto]))
    assert len(eventi) == 1
    assert eventi[0].valori.zona_id == "letto-camera"
    assert eventi[0].confidenza == 0.6
    # solo il divano: vale la zona disegnata
    eventi = scena(ripeti([NEL_LETTO], 300), CAMERA, RilevatoreFinto([[letto([0, 20, 90, 80], 0.9)]]))
    assert len(eventi) == 1
    assert eventi[0].confidenza == 0.8


def test_in_corso_solo_mentre_entra_o_esce():
    analizzatore = AnalizzatoreSonno(CAMERA)
    immagine = np.zeros((200, 200, 3), np.uint8)
    for secondo in range(int(SECONDI_PER_ENTRARE) + 10):
        analizzatore.elabora(Osservazione("camera", "bedroom", secondi(secondo), immagine, [NEL_LETTO], []))
        if secondo == 10:
            assert analizzatore.in_corso()  # sta entrando: il tempo deve passare
    assert analizzatore.dorme()
    assert not analizzatore.in_corso()  # dorme ferma nel letto: va bene in standby


def test_sonno_con_rilevatore_o_zona_e_non_e_un_primo_segno():
    personalizzazione = Personalizzazione.model_validate({"anziano": {"nome": "Anna"}})
    analizzatori = crea_analizzatori(CAMERA, personalizzazione, Specialisti())
    assert len(analizzatori) == 1
    assert isinstance(analizzatori[0], AnalizzatoreSonno)
    assert crea_analizzatori(SENZA_ZONA, personalizzazione, Specialisti()) == []
    con_rilevatore = crea_analizzatori(SENZA_ZONA, personalizzazione, Specialisti(letti=RilevatoreFinto([[]])))
    assert len(con_rilevatore) == 1
    # chi dorme non fa passare a 10 fotogrammi al secondo
    osservazione = Osservazione("camera", "bedroom", INIZIO, np.zeros((200, 200, 3), np.uint8), [NEL_LETTO], [])
    assert not RilevatoreSegni(CAMERA, None).c_e_un_segno(osservazione)
