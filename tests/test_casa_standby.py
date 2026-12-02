"""Test del risparmio di calcolo (Marco, 02/12): standby a scena ferma e un fotogramma ogni 3 s di notte. Fotogrammi
sintetici 200×200 a 10 al secondo in cui ogni persona è un rettangolo bianco (così i pixel cambiano quando una persona
si muove) e una percezione finta che dà le persone scritte nel test e conta le pose."""

import datetime
from zoneinfo import ZoneInfo

import numpy as np

from contratti.configurazione import FasciaOraria, RegoleAllarmi, TelecameraLocale

from casa.agitazione import AnalizzatoreAgitazione
from casa.alzata_notturna import AnalizzatoreAlzataNotturna, AnalizzatorePresenzaNotturna
from casa.bagno import AnalizzatoreBagno
from casa.caduta import AnalizzatoreCaduta
from casa.inattivita import AnalizzatoreInattivita
from casa.percezione import Osservazione, Persona
from casa.principale import FOTOGRAMMI_IN_MEMORIA_DI_NOTTE, Telecamera, fine_sorgente, nuovo_fotogramma
from casa.registro import RegistroLocale
from casa.segni import RilevatoreSegni
from casa.sonno import SECONDI_PER_ENTRARE, AnalizzatoreSonno
from casa.sorgenti import Fotogramma
from casa.standby import SECONDI_FERMA_PER_STANDBY, ControlloPixel, immagine_piccola, quota_cambiata
from casa.uscita import AnalizzatoreUscita
from test_casa_caduta import A_TERRA, IN_PIEDI, ClassificatoreFinto
from test_casa_sonno import CAMERA, NEL_LETTO

ROMA = ZoneInfo("Europe/Rome")
GIORNO = datetime.datetime(2026, 12, 2, 10, 0, tzinfo=ROMA)
NOTTE = datetime.datetime(2026, 12, 2, 2, 0, tzinfo=ROMA)
ORARI_NOTTE = FasciaOraria(dalle="22:00", alle="07:00")
SOGGIORNO = TelecameraLocale.model_validate({
    "id": "soggiorno", "nome": "Living room", "stanza": "living room", "sorgente": "x.mp4",
    "analizzatori": ["caduta", "uscita"],
    "zone": [{"id": "portone", "tipo": "porta", "punti": [[0, 0], [0.1, 0], [0.1, 0.3], [0, 0.3]]}],
})


def persona_in(x: float, id_traccia: int = 1) -> Persona:
    """In piedi con i piedi in (x + 10, 90), lontana dal portone."""
    keypoint = IN_PIEDI.keypoint.copy()
    keypoint[:, 0] = keypoint[:, 0] - 100 + x
    box = np.array([x - 10, 20, x + 30, 90], np.float32)
    return Persona(id_traccia, box, 0.8, keypoint)


def disegna(persone: list, indice: int, sfarfallio: bool) -> np.ndarray:
    immagine = np.full((200, 200, 3), 100, np.uint8)
    for persona in persone:
        x1 = int(persona.box[0])
        y1 = int(persona.box[1])
        x2 = int(persona.box[2])
        y2 = int(persona.box[3])
        immagine[y1:y2, x1:x2] = 255
    if sfarfallio:
        # una "televisione" in basso a destra: cambia a ogni fotogramma e tiene sveglia la telecamera
        immagine[160:190, 160:190] = 255 * (indice % 2)
    return immagine


class Scena:
    """Le persone prima di `momento` (secondi) e quelle da `momento` in poi."""

    def __init__(self, prima: list, dopo: list, momento: float):
        self.prima = prima
        self.dopo = dopo
        self.momento = momento

    def persone(self, secondi: float) -> list:
        if secondi < self.momento:
            return self.prima
        return self.dopo


class PercezioneScritta:
    """Le persone di ogni momento dalla Scena del test; conta le pose."""

    def __init__(self, scena: Scena, inizio: datetime.datetime):
        self.scena = scena
        self.inizio = inizio
        self.secondi_di = {}       # id dell'immagine → secondi
        self.analizzati = []       # secondi dei fotogrammi passati a osserva
        self.pose_senza_tracker = 0

    def nuovo_tracker(self):
        return None

    def osserva(self, immagine, tracker, con_oggetti, telecamera_id, stanza, ora) -> Osservazione:
        secondi = (ora - self.inizio).total_seconds()
        self.analizzati.append(round(secondi, 1))
        return Osservazione(telecamera_id, stanza, ora, immagine, self.scena.persone(secondi), [])

    def persone_senza_tracker(self, immagine) -> list:
        self.pose_senza_tracker = self.pose_senza_tracker + 1
        return self.scena.persone(self.secondi_di[id(immagine)])


def telecamera_con(analizzatori: list, risparmio: bool = True) -> Telecamera:
    telecamera = Telecamera(SOGGIORNO.id, SOGGIORNO.stanza, None, analizzatori, False, RilevatoreSegni(SOGGIORNO, None))
    telecamera.risparmio = risparmio
    telecamera.notte = ORARI_NOTTE
    return telecamera


def fai_girare(telecamera: Telecamera, percezione: PercezioneScritta, secondi: float, registro: RegistroLocale,
               sfarfallio: bool = False) -> list:
    """Legge i fotogrammi a 10 al secondo; ridà se la telecamera era in standby dopo ogni fotogramma."""
    telecamera.tracker = percezione.nuovo_tracker()
    standby = []
    for indice in range(int(round(secondi * 10))):
        momento = indice / 10
        immagine = disegna(percezione.scena.persone(momento), indice, sfarfallio)
        percezione.secondi_di[id(immagine)] = momento
        nuovo_fotogramma(telecamera, Fotogramma(immagine, momento), percezione, percezione.inizio, registro, None)
        standby.append(telecamera.in_standby)
    fine_sorgente(telecamera, registro, None)
    return standby


def registro_in(tmp_path) -> RegistroLocale:
    return RegistroLocale(str(tmp_path / "registro.sqlite3"))


def test_pixel_fermi_mossi_e_movimento_lento():
    controllo = ControlloPixel()
    ferma = disegna([persona_in(100)], 0, False)
    assert controllo.guarda(ferma, 0.0)  # il primo fotogramma è sempre "cambiato"
    rumore = np.random.default_rng(0).integers(-4, 5, ferma.shape)
    assert not controllo.guarda(np.clip(ferma + rumore, 0, 255).astype(np.uint8), 0.1)
    assert controllo.guarda(disegna([persona_in(140)], 0, False), 0.2)
    # mezzo pixel al fotogramma: tra due fotogrammi di fila non si vede, rispetto all'ultimo cambiato sì
    piccole = []
    for passo in range(40):
        piccole.append(immagine_piccola(disegna([persona_in(140 + passo // 2)], 0, False)))
    assert quota_cambiata(piccole[0], piccole[1]) == 0.0
    controllo = ControlloPixel()
    cambiati = []
    for passo in range(40):
        cambiati.append(controllo.guarda(disegna([persona_in(140 + passo // 2)], 0, False), passo / 10))
    assert sum(cambiati[1:]) >= 3


def test_standby_a_scena_ferma_e_risveglio_dal_secondo_prima(tmp_path):
    # ferma in piedi fino a 20 s, poi si sposta: standby dopo 3 s fermi, al risveglio si rianalizza da 19 s
    percezione = PercezioneScritta(Scena([persona_in(100)], [persona_in(140)], 20), GIORNO)
    telecamera = telecamera_con([AnalizzatoreCaduta(SOGGIORNO), AnalizzatoreUscita(SOGGIORNO, None)])
    standby = fai_girare(telecamera, percezione, 25, registro_in(tmp_path))
    assert standby[int(SECONDI_FERMA_PER_STANDBY * 10) + 1]
    assert standby[190]
    assert not standby[200]
    # in standby nessuna posa: da 3 s a 19 s
    for secondi in percezione.analizzati:
        assert secondi <= SECONDI_FERMA_PER_STANDBY + 0.2 or secondi >= 19.0
    assert 19.0 in percezione.analizzati
    assert 19.2 in percezione.analizzati
    assert len(percezione.analizzati) < 25 * 5 / 2


def test_mai_standby_con_una_persona_a_terra(tmp_path):
    # cade a 5 s e resta ferma a terra: il classificatore non conferma, l'allarme dei 30 s parte lo stesso
    percezione = PercezioneScritta(Scena([persona_in(100)], [A_TERRA], 5), GIORNO)
    classificatore = ClassificatoreFinto(False, 5, 2)
    telecamera = telecamera_con([AnalizzatoreCaduta(SOGGIORNO, classificatore)])
    registro = registro_in(tmp_path)
    standby = fai_girare(telecamera, percezione, 45, registro)
    assert not any(standby[50:])
    cadute = registro.tutti()
    assert len(cadute) == 1
    assert cadute[0].tipo == "caduta"
    assert cadute[0].inizio == GIORNO + datetime.timedelta(seconds=5)


def test_in_standby_chi_non_si_vede_non_e_sparito(tmp_path):
    # davanti al portone si resta svegli (l'uscita aspetta); ferma nella stanza per 10 minuti la telecamera dorme e
    # la traccia resta com'era: nessuna uscita finta e niente traccia dimenticata
    percezione = PercezioneScritta(Scena([persona_in(100)], [persona_in(140)], 600), GIORNO)
    uscita = AnalizzatoreUscita(SOGGIORNO, None)
    telecamera = telecamera_con([uscita])
    registro = registro_in(tmp_path)
    fai_girare(telecamera, percezione, 605, registro)
    assert registro.tutti() == []
    assert 1 in telecamera.analizzatori[0].tracce
    assert len(percezione.analizzati) < 100


def test_inattivita_con_la_posa_di_controllo(tmp_path):
    # di giorno, inattività dopo 60 s: chi dorme fermo sul divano lo vede la posa di controllo (niente allarme);
    # una stanza vuota in standby fa partire l'allarme
    for sul_divano in [True, False]:
        dopo = []
        if sul_divano:
            dopo = [persona_in(100)]
        percezione = PercezioneScritta(Scena([persona_in(100)], dopo, 2), GIORNO)
        telecamera = telecamera_con([AnalizzatoreCaduta(SOGGIORNO)])
        inattivita = AnalizzatoreInattivita(RegoleAllarmi())
        inattivita.secondi_inattivita = 60
        inattivita.telecamere = [telecamera]
        telecamera.inattivita = inattivita
        (tmp_path / str(sul_divano)).mkdir()
        registro = registro_in(tmp_path / str(sul_divano))
        fai_girare(telecamera, percezione, 90, registro)
        eventi = registro.tutti()
        if sul_divano:
            assert eventi == []
            assert percezione.pose_senza_tracker >= 1
        else:
            assert len(eventi) == 1
            assert eventi[0].tipo == "inattivita"


def test_di_notte_un_fotogramma_ogni_3_secondi(tmp_path):
    # una persona ferma e una televisione accesa (niente standby): di notte si analizza ogni 3 s
    percezione = PercezioneScritta(Scena([persona_in(100)], [persona_in(100)], 0), NOTTE)
    telecamera = telecamera_con([AnalizzatoreCaduta(SOGGIORNO)])
    fai_girare(telecamera, percezione, 20, registro_in(tmp_path), True)
    assert percezione.analizzati == [0.0, 3.0, 6.0, 9.0, 12.0, 15.0, 18.0]
    assert len(telecamera.letti) == FOTOGRAMMI_IN_MEMORIA_DI_NOTTE


def test_di_notte_qualcuno_compare_bisezione_e_ritmo_pieno(tmp_path):
    # stanza vuota con la televisione; una persona entra a 10,3 s: al fotogramma di 12 s si cerca il momento tra
    # quelli a 5 al secondo da 9,2 s (4 pose senza tracker): 10,4 s; si rianalizza da un secondo prima (9,4 s) a 5 al
    # secondo e si resta a ritmo pieno 5 s
    percezione = PercezioneScritta(Scena([], [persona_in(100)], 10.3), NOTTE)
    telecamera = telecamera_con([AnalizzatoreCaduta(SOGGIORNO)])
    fai_girare(telecamera, percezione, 25, registro_in(tmp_path), True)
    assert percezione.pose_senza_tracker <= 4
    dopo = []
    for secondi in percezione.analizzati:
        if secondi > 9.0:
            dopo.append(secondi)
    assert dopo[0] == 12.0  # il fotogramma a un passo ogni 3 s che vede la persona
    assert dopo[1:6] == [9.4, 9.6, 9.8, 10.0, 10.2]
    assert 11.8 in dopo
    assert 16.8 in dopo
    assert dopo[-1] - dopo[-2] >= 2.9  # finito il ritmo pieno, di nuovo ogni 3 s


def test_di_notte_a_terra_si_ripassa_tutto_l_intervallo(tmp_path):
    # in piedi (con la televisione), cade a 10,5 s e resta a terra: al fotogramma di 12 s si rianalizza tutto da
    # 9,2 s a ritmo pieno; la caduta parte e si resta a ritmo pieno finché è a terra
    percezione = PercezioneScritta(Scena([persona_in(100)], [A_TERRA], 10.5), NOTTE)
    telecamera = telecamera_con([AnalizzatoreCaduta(SOGGIORNO)])
    registro = registro_in(tmp_path)
    fai_girare(telecamera, percezione, 30, registro, True)
    assert 9.2 in percezione.analizzati
    assert 9.4 in percezione.analizzati
    assert 29.9 in percezione.analizzati or 29.8 in percezione.analizzati
    cadute = registro.tutti()
    assert len(cadute) == 1
    # il primo fotogramma a terra sulla griglia dei 5 al secondo
    assert cadute[0].inizio == NOTTE + datetime.timedelta(seconds=10.6)


def test_senza_risparmio_come_prima(tmp_path):
    percezione = PercezioneScritta(Scena([persona_in(100)], [persona_in(100)], 0), NOTTE)
    telecamera = telecamera_con([AnalizzatoreCaduta(SOGGIORNO)], risparmio=False)
    standby = fai_girare(telecamera, percezione, 10, registro_in(tmp_path))
    assert not any(standby)
    assert len(percezione.analizzati) == 50


def test_chi_aspetta_che_passi_il_tempo():
    ora = GIORNO
    immagine = np.full((200, 200, 3), 100, np.uint8)
    uscita = AnalizzatoreUscita(SOGGIORNO, None)
    assert not uscita.in_corso()
    davanti_al_portone = Persona(1, np.array([0, 20, 15, 58], np.float32), 0.8, IN_PIEDI.keypoint)
    uscita.elabora(Osservazione("soggiorno", "living room", ora, immagine, [davanti_al_portone], []))
    assert uscita.in_corso()

    bagno_locale = TelecameraLocale.model_validate({
        "id": "corridoio", "nome": "Hall", "stanza": "hall", "sorgente": "x.mp4", "analizzatori": ["bagno"],
        "zone": [{"id": "bagno", "tipo": "bagno", "punti": [[0, 0], [0.1, 0], [0.1, 0.3], [0, 0.3]]}],
    })
    bagno = AnalizzatoreBagno(bagno_locale)
    assert not bagno.in_corso()
    bagno.elabora(Osservazione("corridoio", "hall", ora, immagine, [davanti_al_portone], []))
    assert bagno.in_corso()

    agitazione = AnalizzatoreAgitazione(SOGGIORNO)
    assert not agitazione.in_corso()
    for secondo in range(4):
        persona = persona_in(40 + 30 * secondo)
        momento = ora + datetime.timedelta(seconds=secondo)
        agitazione.elabora(Osservazione("soggiorno", "living room", momento, immagine, [persona], []))
    assert agitazione.in_corso()

    camera_locale = TelecameraLocale.model_validate({
        "id": "camera", "nome": "Bedroom", "stanza": "bedroom", "sorgente": "x.mp4",
        "analizzatori": ["alzata_notturna"],
        "zone": [{"id": "letto", "tipo": "letto", "punti": [[0.5, 0], [1, 0], [1, 1], [0.5, 1]]}],
    })
    alzata = AnalizzatoreAlzataNotturna(camera_locale, ORARI_NOTTE)
    alzata.inizio = NOTTE
    assert not alzata.in_corso()  # alzata in corso con la stanza vuota: va bene in standby
    alzata.ritorno_da = NOTTE
    assert alzata.in_corso()
    presenza = AnalizzatorePresenzaNotturna(SOGGIORNO, ORARI_NOTTE)
    assert not presenza.in_corso()
    presenza.elabora(Osservazione("soggiorno", "living room", NOTTE, immagine, [persona_in(100)], []))
    assert presenza.in_corso()

    caduta = AnalizzatoreCaduta(SOGGIORNO)
    assert not caduta.in_corso()
    assert caduta.a_terra_fuori_dal_letto([A_TERRA], 200, 200)
    assert not caduta.a_terra_fuori_dal_letto([IN_PIEDI], 200, 200)


def test_chi_dorme_fermo_manda_in_standby_e_il_sonno_resta_aperto(tmp_path):
    # di notte a letto, ferma: finché il pezzo di sonno non comincia si analizza (ogni 3 s), poi standby fino alla
    # fine; il pezzo resta aperto ed esce a fine sorgente con fine None
    percezione = PercezioneScritta(Scena([NEL_LETTO], [NEL_LETTO], 0), NOTTE)
    telecamera = telecamera_con([AnalizzatoreSonno(CAMERA)])
    registro = registro_in(tmp_path)
    standby = fai_girare(telecamera, percezione, 400, registro)
    assert not standby[int(SECONDI_PER_ENTRARE * 10) - 10]
    assert all(standby[int(SECONDI_PER_ENTRARE * 10) + 40:])
    assert max(percezione.analizzati) <= SECONDI_PER_ENTRARE + 3.1
    eventi = registro.tutti()
    assert len(eventi) == 1
    assert eventi[0].tipo == "sonno"
    assert eventi[0].inizio == NOTTE
    assert eventi[0].fine is None
