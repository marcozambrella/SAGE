"""Test delle persone mai mosse (coordinatore, 09/12: un vestito appeso al muro visto come persona per più di 15
minuti): ignorate dopo 10 minuti senza essersi mai mosse; una persona che si è mossa non si ignora mai."""

import datetime

import numpy as np

from casa import principale
from casa.ferme import SECONDI_PER_IGNORARLA, PersoneFerme
from casa.percezione import Osservazione, Persona
from casa.principale import Letto, Telecamera, analizza
from casa.registro import RegistroLocale
from casa.segni import RilevatoreSegni
from casa.sorgenti import Fotogramma
from test_casa_standby import SOGGIORNO

INIZIO = datetime.datetime(2026, 12, 9, 10, 0, tzinfo=datetime.timezone.utc)
# un vestito appeso: 200 pixel di altezza, keypoint sicuri sulle spalle e sui polsi
BOX_VESTITO = [400, 100, 480, 300]


def persona(id_traccia: int, box: list, polso_y: float = 220.0) -> Persona:
    keypoint = np.zeros((17, 3), np.float32)
    keypoint[5] = [420, 140, 0.9]
    keypoint[6] = [460, 140, 0.9]
    keypoint[9] = [415, polso_y, 0.9]
    keypoint[10] = [465, polso_y, 0.9]
    return Persona(id_traccia, np.array(box, np.float32), 0.75, keypoint)


def osservazione(secondi: float, persone: list) -> Osservazione:
    ora = INIZIO + datetime.timedelta(seconds=secondi)
    return Osservazione("soggiorno", "living room", ora, np.zeros((480, 640, 3), np.uint8), persone, [], [],
                        list(persone))


def tremolante(id_traccia: int, numero: int) -> Persona:
    """Il vestito con il tremolio del box di una cosa ferma (fino a 2 pixel, l'1% dell'altezza)."""
    scarto = float(numero % 3 - 1) * 2
    box = [BOX_VESTITO[0] + scarto, BOX_VESTITO[1], BOX_VESTITO[2] + scarto, BOX_VESTITO[3] - scarto]
    return persona(id_traccia, box)


def test_mai_mossa_si_ignora_dopo_dieci_minuti():
    ferme = PersoneFerme()
    secondi = 0.0
    numero = 0
    while secondi < SECONDI_PER_IGNORARLA - 1:
        assert ferme.togli(osservazione(secondi, [tremolante(7, numero)])).persone != []
        secondi = secondi + 0.5
        numero = numero + 1
    vista = ferme.togli(osservazione(SECONDI_PER_IGNORARLA, [tremolante(7, numero)]))
    assert vista.persone == []
    assert vista.persone_rilevate == []
    assert ferme.per_il_diario() == [7]


def test_un_salto_di_un_fotogramma_non_e_un_movimento():
    # su un fotogramma solo il box di una persona ferma vera arriva al 4,6% e un keypoint al 10% (ferme.py): un salto
    # più grande, ma di un fotogramma, non conta
    ferme = PersoneFerme()
    secondi = 0.0
    while secondi <= SECONDI_PER_IGNORARLA:
        box = BOX_VESTITO
        if int(secondi) % 60 == 30 and secondi == int(secondi):
            box = [450, 100, 530, 300]
        ferme.togli(osservazione(secondi, [persona(7, box)]))
        secondi = secondi + 0.5
    assert ferme.togli(osservazione(secondi, [persona(7, BOX_VESTITO)])).persone == []


def test_chi_si_e_mosso_e_poi_resta_fermo_non_si_ignora_mai():
    ferme = PersoneFerme()
    # entra camminando per 3 s, poi si siede e resta ferma per 20 minuti
    for passo in range(6):
        x = 100 + passo * 50
        ferme.togli(osservazione(passo * 0.5, [persona(3, [x, 100, x + 80, 300])]))
    secondi = 3.0
    while secondi < 1200:
        vista = ferme.togli(osservazione(secondi, [persona(3, BOX_VESTITO)]))
        assert len(vista.persone) == 1
        secondi = secondi + 5


def test_il_polso_che_va_alla_bocca_e_un_movimento():
    # seduta al tavolo con il box fermo: solo il polso si muove, per più di un secondo
    ferme = PersoneFerme()
    ferme.togli(osservazione(0.0, [persona(4, BOX_VESTITO)]))
    for numero in range(1, 4):
        ferme.togli(osservazione(numero * 0.5, [persona(4, BOX_VESTITO, polso_y=150.0)]))
    assert len(ferme.togli(osservazione(SECONDI_PER_IGNORARLA + 10, [persona(4, BOX_VESTITO)])).persone) == 1


def test_traccia_ricreata_nello_stesso_posto_resta_ignorata_finche_non_si_muove():
    ferme = PersoneFerme()
    ferme.togli(osservazione(0.0, [persona(7, BOX_VESTITO)]))
    assert ferme.togli(osservazione(SECONDI_PER_IGNORARLA, [persona(7, BOX_VESTITO)])).persone == []
    # il tracker la perde e la ricrea con un altro numero: subito ignorata
    assert ferme.togli(osservazione(SECONDI_PER_IGNORARLA + 20, [persona(9, BOX_VESTITO)])).persone == []
    # una persona vera nello stesso posto si muove: da lì conta, e il posto non è più fermo
    secondi = SECONDI_PER_IGNORARLA + 21
    for passo in range(4):
        x = 400 + (passo + 1) * 30
        vista = ferme.togli(osservazione(secondi + passo * 0.5, [persona(9, [x, 100, x + 80, 300])]))
    assert len(vista.persone) == 1
    assert ferme.posti_fermi == []


class AnalizzatoreCheConta:
    usa_oggetti = False

    def __init__(self):
        self.persone_viste = []

    def elabora(self, osservazione) -> list:
        self.persone_viste.append(len(osservazione.persone))
        return []

    def in_corso(self) -> bool:
        return False


class AnalizzatoreCheVedeTutto:
    """Un analizzatore delle altre regole (per esempio l'uscita): vede anche le persone mai mosse."""

    usa_oggetti = False

    def __init__(self):
        self.persone_viste = []

    def elabora(self, osservazione) -> list:
        self.persone_viste.append(len(osservazione.persone))
        return []

    def in_corso(self) -> bool:
        return False


class PercezioneDelVestito:
    def osserva(self, immagine, tracker, con_oggetti, telecamera_id, stanza, ora) -> Osservazione:
        return Osservazione(telecamera_id, stanza, ora, immagine, [persona(7, BOX_VESTITO)], [], [], None)


def test_gli_analizzatori_delle_cinque_regole_non_vedono_il_vestito(tmp_path, monkeypatch):
    regole = AnalizzatoreCheConta()
    altro = AnalizzatoreCheVedeTutto()
    monkeypatch.setattr(principale, "ANALIZZATORI_SENZA_PERSONE_FERME", (AnalizzatoreCheConta,))
    telecamera = Telecamera("soggiorno", "living room", None, [regole, altro], False,
                            RilevatoreSegni(SOGGIORNO, None))
    registro = RegistroLocale(str(tmp_path / "registro.sqlite3"))
    numero = 0
    for secondi in (0.0, SECONDI_PER_IGNORARLA):
        letto = Letto(numero, Fotogramma(np.zeros((480, 640, 3), np.uint8), secondi))
        telecamera.letti.append(letto)
        analizza(telecamera, letto, PercezioneDelVestito(), INIZIO, registro, None)
        numero = numero + 1
    registro.chiudi()
    assert regole.persone_viste == [1, 0]
    assert altro.persone_viste == [1, 1]
