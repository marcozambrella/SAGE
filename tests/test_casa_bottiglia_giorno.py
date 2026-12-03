"""Test del livello della bottiglia dalle 21 alle 21 (Marco, 04/12): giorno valido, due persone in un fotogramma,
bottiglia riempita, livello non letto alle 21, primo giorno, passaggio di giorno, risveglio dallo standby alle 21."""

import datetime

import numpy as np

from contratti.configurazione import Personalizzazione, TelecameraLocale
from contratti.eventi import leggi_evento

from casa.bottiglia_giorno import MARGINE_RIEMPITA, AnalizzatoreBottigliaGiorno
from casa.caduta import AnalizzatoreCaduta
from casa.percezione import Oggetto, Osservazione
from casa.principale import nuovo_fotogramma
from casa.sorgenti import Fotogramma
from test_casa_bevuta import BOX_SUL_TAVOLO, PERSONALIZZAZIONE, ROMA, immagine_con_bottiglia, persona_al_tavolo
from test_casa_standby import SOGGIORNO, disegna, persona_in, registro_in, telecamera_con

CUCINA = TelecameraLocale.model_validate({
    "id": "cucina", "nome": "Kitchen", "stanza": "kitchen", "sorgente": "x.mp4", "analizzatori": ["bevuta"],
})
# riga del liquido nell'immagine di test_casa_bevuta: bottiglia dalla riga 100 alla 160 (sopra l'84% c'è il tappo e
# il livello non si legge)
PIENA_80 = 112
PIENA_60 = 124
PIENA_50 = 130


def alle(giorno: int, ore: int, minuti: int, secondi: float = 0.0) -> datetime.datetime:
    inizio = datetime.datetime(2026, 12, giorno, ore, minuti, tzinfo=ROMA)
    return inizio + datetime.timedelta(seconds=secondi)


def un_altra_persona():
    """Una seconda persona lontana dalla bottiglia (stesso scheletro spostato a sinistra)."""
    persona = persona_al_tavolo(False)
    persona.id_traccia = 2
    persona.box = persona.box - np.array([80, 0, 80, 0], np.float32)
    persona.keypoint = persona.keypoint.copy()
    persona.keypoint[:, 0] = persona.keypoint[:, 0] - 80
    return persona


def guarda(bottiglia: AnalizzatoreBottigliaGiorno, ora: datetime.datetime, riga_liquido: int | None,
           persone: int = 1, telecamera: str = "cucina") -> list:
    """Un fotogramma analizzato, come nel ciclo principale; riga_liquido None: nessuna bottiglia in vista."""
    eventi = bottiglia.passa_il_tempo(ora)
    oggetti = []
    immagine = np.full((200, 200, 3), 60, np.uint8)
    if riga_liquido is not None:
        immagine = immagine_con_bottiglia(riga_liquido)
        oggetti.append(Oggetto("bottle", BOX_SUL_TAVOLO, 0.7))
    tutte = [persona_al_tavolo(False)]
    if persone == 2:
        tutte.append(un_altra_persona())
    osservazione = Osservazione(telecamera, "kitchen", ora, immagine, tutte, oggetti)
    for evento in bottiglia.elabora(osservazione):
        eventi.append(evento)
    return eventi


def leggi(bottiglia: AnalizzatoreBottigliaGiorno, ora: datetime.datetime, riga_liquido: int | None) -> list:
    """Un secondo di fotogrammi a 5 al secondo: con la bottiglia appoggiata è una lettura."""
    eventi = []
    for passo in range(5):
        for evento in guarda(bottiglia, ora + datetime.timedelta(seconds=passo * 0.2), riga_liquido):
            eventi.append(evento)
    return eventi


def test_primo_giorno_senza_la_lettura_di_ieri():
    bottiglia = AnalizzatoreBottigliaGiorno(CUCINA, PERSONALIZZAZIONE)
    assert leggi(bottiglia, alle(3, 15, 0), PIENA_50) == []
    eventi = leggi(bottiglia, alle(3, 21, 0), PIENA_80)
    assert len(eventi) == 1
    evento = eventi[0]
    assert evento.tipo == "bottiglia_giorno"
    assert evento.inizio == alle(2, 21, 0)
    assert evento.fine == alle(3, 21, 0)
    assert evento.valori.livello_inizio is None
    assert abs(evento.valori.livello_fine - 80) < 1
    # il contratto lo legge: nessuna foto, stanza e fonte della telecamera della bottiglia
    assert leggi_evento(evento.model_dump(mode="json")) == evento
    assert evento.foto_prova is None
    assert evento.stanza == "kitchen"
    assert evento.fonti[0].telecamera_id == "cucina"


def giorno(bottiglia: AnalizzatoreBottigliaGiorno, numero: int, riga_alle_21: int | None, persone: int = 1,
           righe_di_giorno: list | None = None) -> list:
    """Un giorno: alle 12 una persona (o due) in un'altra stanza, letture di giorno, poi le 21 e le 21:31."""
    eventi = guarda(bottiglia, alle(numero, 12, 0), None, persone, "salotto")
    if righe_di_giorno is not None:
        for ora in range(len(righe_di_giorno)):
            for evento in leggi(bottiglia, alle(numero, 14 + ora, 0), righe_di_giorno[ora]):
                eventi.append(evento)
    for evento in leggi(bottiglia, alle(numero, 21, 0), riga_alle_21):
        eventi.append(evento)
    for evento in guarda(bottiglia, alle(numero, 21, 31), None):
        eventi.append(evento)
    return eventi


def test_giorno_valido():
    bottiglia = AnalizzatoreBottigliaGiorno(CUCINA, PERSONALIZZAZIONE)
    giorno(bottiglia, 3, PIENA_80)
    # di giorno beve: il livello scende (una lettura un po' più alta, sotto il margine, è solo rumore)
    eventi = giorno(bottiglia, 4, PIENA_60, 1, [PIENA_80 + 2, PIENA_80 - 3])
    assert len(eventi) == 1
    valori = eventi[0].valori
    assert abs(valori.livello_inizio - 80) < 1
    assert abs(valori.livello_fine - 60) < 1
    assert not valori.piu_persone
    assert not valori.riempita
    assert valori.contenitore_id == "bottiglia-acqua"
    assert valori.capienza_ml == 1500
    assert eventi[0].inizio == alle(3, 21, 0)
    assert eventi[0].fine == alle(4, 21, 0)


def test_capienza_di_base_senza_contenitore_nella_personalizzazione():
    bottiglia = AnalizzatoreBottigliaGiorno(CUCINA, Personalizzazione.model_validate({"anziano": {"nome": "Anna"}}))
    valori = giorno(bottiglia, 3, PIENA_80)[0].valori
    assert valori.contenitore_id is None
    assert valori.capienza_ml == 1500


def test_due_persone_in_un_solo_fotogramma():
    bottiglia = AnalizzatoreBottigliaGiorno(CUCINA, PERSONALIZZAZIONE)
    giorno(bottiglia, 3, PIENA_80)
    eventi = giorno(bottiglia, 4, PIENA_60, 2)  # un fotogramma del salotto con due persone
    assert eventi[0].valori.piu_persone
    assert abs(eventi[0].valori.livello_fine - 60) < 1


def test_bottiglia_riempita():
    bottiglia = AnalizzatoreBottigliaGiorno(CUCINA, PERSONALIZZAZIONE)
    giorno(bottiglia, 3, PIENA_80)
    # alle 14 al 50%, alle 15 all'80% (30 punti, più del margine): riempita, anche se alle 21 è più bassa di ieri
    assert 80 - 50 > MARGINE_RIEMPITA
    eventi = giorno(bottiglia, 4, PIENA_60, 1, [PIENA_50, PIENA_80])
    assert eventi[0].valori.riempita


def test_riempita_tra_le_20_e_30_e_le_21_va_a_ieri():
    bottiglia = AnalizzatoreBottigliaGiorno(CUCINA, PERSONALIZZAZIONE)
    giorno(bottiglia, 3, PIENA_80)
    leggi(bottiglia, alle(4, 20, 40), PIENA_50)
    # riempita alle 20:50, letta alle 21: la salita è delle 24 ore che finiscono alle 21
    eventi = leggi(bottiglia, alle(4, 21, 0), PIENA_80)
    assert eventi[0].valori.riempita
    eventi = giorno(bottiglia, 5, PIENA_80)
    assert not eventi[0].valori.riempita


def test_livello_non_letto_alle_21():
    bottiglia = AnalizzatoreBottigliaGiorno(CUCINA, PERSONALIZZAZIONE)
    giorno(bottiglia, 3, PIENA_80)
    # alle 21 la bottiglia non si vede: dalle 21 la telecamera della bottiglia resta sveglia, fino alle 21:30
    assert guarda(bottiglia, alle(4, 21, 0), None) == []
    assert bottiglia.vuole_leggere("cucina")
    assert not bottiglia.vuole_leggere("salotto")
    assert guarda(bottiglia, alle(4, 21, 29), None) == []
    eventi = guarda(bottiglia, alle(4, 21, 30), None)
    assert len(eventi) == 1
    assert eventi[0].valori.livello_fine is None
    assert abs(eventi[0].valori.livello_inizio - 80) < 1
    assert not bottiglia.vuole_leggere("cucina")
    # e il giorno dopo manca l'inizio
    eventi = giorno(bottiglia, 5, PIENA_60)
    assert eventi[0].valori.livello_inizio is None


def test_alle_21_non_si_legge_ma_alle_20_e_45_si():
    bottiglia = AnalizzatoreBottigliaGiorno(CUCINA, PERSONALIZZAZIONE)
    giorno(bottiglia, 3, PIENA_80)
    leggi(bottiglia, alle(4, 20, 10), PIENA_50)  # fuori dalla mezz'ora
    leggi(bottiglia, alle(4, 20, 45), PIENA_60)
    eventi = guarda(bottiglia, alle(4, 21, 0), None) + guarda(bottiglia, alle(4, 21, 30), None)
    assert abs(eventi[0].valori.livello_fine - 60) < 1


def test_passaggio_di_giorno():
    bottiglia = AnalizzatoreBottigliaGiorno(CUCINA, PERSONALIZZAZIONE)
    primo = giorno(bottiglia, 3, PIENA_80)[0]
    secondo = giorno(bottiglia, 4, PIENA_60, 2)[0]
    terzo = giorno(bottiglia, 5, PIENA_50)[0]
    # la lettura delle 21 di oggi è l'inizio di domani; le avvertenze ripartono ogni giorno
    assert secondo.valori.livello_inizio == primo.valori.livello_fine
    assert terzo.valori.livello_inizio == secondo.valori.livello_fine
    assert secondo.valori.piu_persone
    assert not terzo.valori.piu_persone
    assert terzo.inizio == secondo.fine


def test_due_bottiglie_nessuna_misura():
    bottiglia = AnalizzatoreBottigliaGiorno(CUCINA, PERSONALIZZAZIONE)
    for passo in range(5):
        ora = alle(3, 21, 0, passo * 0.2)
        bottiglia.passa_il_tempo(ora)
        due = [Oggetto("bottle", BOX_SUL_TAVOLO, 0.7), Oggetto("bottle", np.array([20, 100, 40, 160], np.float32), 0.6)]
        osservazione = Osservazione("cucina", "kitchen", ora, immagine_con_bottiglia(PIENA_80), [], due)
        assert bottiglia.elabora(osservazione) == []
    assert bottiglia.vuole_leggere("cucina")


class PercezioneConBottiglia:
    """Persone della scena (una, poi due) e la bottiglia sempre appoggiata sul tavolo."""

    def __init__(self, inizio: datetime.datetime, arriva_la_seconda: float):
        self.inizio = inizio
        self.arriva_la_seconda = arriva_la_seconda
        self.analizzati = []

    def nuovo_tracker(self):
        return None

    def persone(self, secondi: float) -> list:
        if secondi < self.arriva_la_seconda:
            return [persona_in(100)]
        return [persona_in(100), persona_in(40, 2)]

    def osserva(self, immagine, tracker, con_oggetti, telecamera_id, stanza, ora) -> Osservazione:
        secondi = (ora - self.inizio).total_seconds()
        self.analizzati.append(round(secondi, 1))
        bottiglia = Oggetto("bottle", BOX_SUL_TAVOLO, 0.7)
        return Osservazione(telecamera_id, stanza, ora, immagine, self.persone(secondi), [bottiglia])


def test_alle_21_la_telecamera_della_bottiglia_si_sveglia_dallo_standby(tmp_path):
    # dalle 20:59 una persona ferma e la bottiglia all'80%; alle 20:59:30 arriva una seconda persona e si ferma
    inizio = alle(4, 20, 59)
    percezione = PercezioneConBottiglia(inizio, 30)
    telecamera = telecamera_con([AnalizzatoreCaduta(SOGGIORNO)])
    telecamera.bottiglia = AnalizzatoreBottigliaGiorno(SOGGIORNO, PERSONALIZZAZIONE)
    telecamera.tracker = None
    registro = registro_in(tmp_path)
    standby = []
    for indice in range(75 * 10):
        secondi = indice / 10
        immagine = disegna(percezione.persone(secondi), indice, False)
        immagine[100:160, 150:170] = 90
        immagine[PIENA_80:160, 150:170] = 180
        nuovo_fotogramma(telecamera, Fotogramma(immagine, secondi), percezione, inizio, registro, None)
        standby.append(telecamera.in_standby)
    assert standby[100]          # 20:59:10, scena ferma
    assert not standby[300]      # 20:59:30, arriva la seconda persona: sveglia, la conta
    assert standby[550]          # 20:59:55, di nuovo ferma
    # alle 21 si sveglia anche se la scena è ferma, legge il livello e torna in standby
    assert not standby[600]
    assert standby[740]
    eventi = registro.tutti()
    assert len(eventi) == 1
    assert eventi[0].tipo == "bottiglia_giorno"
    assert abs(eventi[0].valori.livello_fine - 80) < 1
    assert eventi[0].valori.piu_persone
    assert 60.0 in percezione.analizzati
