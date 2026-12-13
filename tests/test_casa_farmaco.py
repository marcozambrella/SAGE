"""Test dell'analizzatore farmaco (regole provvisorie) e del riconoscimento dalle foto, con un incorporatore finto al
posto di CLIP (il colore medio dell'immagine): così il test non carica modelli."""

import datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import cv2
import numpy as np
import pytest

from contratti.configurazione import Personalizzazione, TelecameraLocale
from contratti.eventi import LETTORE_EVENTO, leggi_evento

from casa import diagnostica
from casa.aspetto_zona import AreaZona
from casa.farmaco import AnalizzatoreFarmaco, ModelloFarmaci
from casa.percezione import Oggetto, Osservazione, Persona
from casa.principale import PESI_FARMACI
from casa.riconoscimento_farmaci import RiconoscitoreFarmaci, crea_riconoscitore
from casa.scheletro import mani, mano_alla_bocca

ROMA = ZoneInfo("Europe/Rome")
INIZIO = datetime.datetime(2026, 12, 1, 8, 0, tzinfo=ROMA)
# portapillole sul tavolo: pixel 140-160 × 100-120 di un fotogramma 200×200
CUCINA = TelecameraLocale.model_validate({
    "id": "cucina", "nome": "Kitchen", "stanza": "kitchen", "sorgente": "x.mp4", "analizzatori": ["farmaco"],
    "zone": [{"id": "portapillole", "tipo": "portapillole", "punti": [[0.7, 0.5], [0.8, 0.5], [0.8, 0.6],
                                                                       [0.7, 0.6]]}],
})
PERSONALIZZAZIONE = Personalizzazione.model_validate({
    "anziano": {"nome": "Anna"},
    "farmaci": [
        {"id": "donepezil", "nome": "Donepezil", "dose": "1 tablet", "orari": ["08:00"], "foto_ids": ["scatola-rossa"]},
        {"id": "memantina", "nome": "Memantine", "dose": "1 tablet", "orari": ["20:00"], "foto_ids": ["scatola-blu",
                                                                                                    "manca"]},
    ],
})


class IncorporatoreFinto:
    """Al posto di CLIP: il vettore è il colore medio dell'immagine, normalizzato."""

    def incorpora(self, immagini: list) -> np.ndarray:
        vettori = []
        for immagine in immagini:
            vettori.append(immagine.reshape(-1, 3).mean(axis=0))
        vettori = np.array(vettori, np.float32)
        return vettori / np.linalg.norm(vettori, axis=1, keepdims=True)


@pytest.fixture
def riconoscitore(tmp_path):
    cv2.imwrite(str(tmp_path / "scatola-rossa.jpg"), np.full((60, 90, 3), (0, 0, 200), np.uint8))
    cv2.imwrite(str(tmp_path / "scatola-blu.jpg"), np.full((60, 90, 3), (200, 0, 0), np.uint8))
    return RiconoscitoreFarmaci(IncorporatoreFinto(), PERSONALIZZAZIONE, str(tmp_path))


def test_riconoscimento_dalle_foto(riconoscitore):
    rossiccio = np.full((40, 40, 3), (40, 40, 180), np.uint8)
    riconoscimento = riconoscitore.riconosci([np.full((40, 40, 3), 80, np.uint8), rossiccio])
    assert riconoscimento.farmaco_id == "donepezil"
    assert 0.75 <= riconoscimento.somiglianza <= 1
    # un ritaglio grigio non somiglia abbastanza a nessuna scatola
    assert riconoscitore.riconosci([np.full((40, 40, 3), 80, np.uint8)]) is None
    assert riconoscitore.riconosci([]) is None


def test_senza_foto_niente_riconoscitore(tmp_path):
    senza_foto = Personalizzazione.model_validate({"anziano": {"nome": "Anna"}, "farmaci": [
        {"id": "f", "nome": "F", "dose": "1", "orari": ["08:00"]}]})
    assert crea_riconoscitore(senza_foto, str(tmp_path)) is None


def persona(mano: str) -> Persona:
    """Seduta al tavolo (naso in 110, 40; spalle larghe 40 px). mano: "giu", "portapillole" o "bocca"."""
    keypoint = np.zeros((17, 3), np.float32)
    keypoint[0] = [110, 40, 0.9]
    keypoint[5] = [90, 60, 0.9]
    keypoint[6] = [130, 60, 0.9]
    keypoint[9] = [90, 150, 0.9]
    keypoint[10] = [130, 150, 0.9]
    if mano == "portapillole":
        keypoint[10] = [150, 110, 0.9]
    if mano == "bocca":
        keypoint[10] = [112, 48, 0.9]
    return Persona(1, np.array([80, 20, 160, 190], np.float32), 0.85, keypoint)


def fotogramma(portapillole_aperto: bool, scatola_rossa_in_mano: bool) -> np.ndarray:
    immagine = np.full((200, 200, 3), 80, np.uint8)
    immagine[100:120, 140:160] = 120
    if portapillole_aperto:
        immagine[100:120, 140:160] = 220
    if scatola_rossa_in_mano:
        immagine[95:125, 135:165] = (0, 0, 200)
    return immagine


def scena(sequenza: list, riconoscitore=None) -> list:
    """Un passo al secondo: sequenza[i] = (mano, portapillole aperto, scatola rossa in mano, oggetti)."""
    analizzatore = AnalizzatoreFarmaco(CUCINA, riconoscitore)
    eventi = []
    for secondo in range(len(sequenza)):
        passo = sequenza[secondo]
        ora = INIZIO + datetime.timedelta(seconds=secondo)
        osservazione = Osservazione("cucina", "kitchen", ora, fotogramma(passo[1], passo[2]), [persona(passo[0])],
                                    passo[3])
        for evento in analizzatore.elabora(osservazione):
            eventi.append(evento)
    for evento in analizzatore.fine():
        eventi.append(evento)
    return eventi


def ripeti(mano: str, aperto: bool, quante: int, scatola: bool = False, oggetti: list | None = None) -> list:
    if oggetti is None:
        oggetti = []
    sequenza = []
    for volta in range(quante):
        sequenza.append((mano, aperto, scatola, oggetti))
    return sequenza


def test_presa_dal_portapillole_e_mano_alla_bocca(riconoscitore):
    sequenza = (ripeti("giu", False, 3) + ripeti("portapillole", True, 2, scatola=True) + ripeti("giu", True, 2)
                + ripeti("bocca", True, 2) + ripeti("giu", True, 3))
    eventi = scena(sequenza, riconoscitore)
    assert len(eventi) == 1
    evento = eventi[0]
    assert evento.tipo == "farmaco"
    assert evento.inizio == INIZIO + datetime.timedelta(seconds=3)
    # il gesto inizia al secondo 7 e conta dal secondo 8 (almeno 1 s di fila)
    assert evento.fine == INIZIO + datetime.timedelta(seconds=8)
    assert evento.valori.portapillole_aperto
    assert evento.valori.mano_alla_bocca
    assert evento.valori.farmaco_id == "donepezil"
    assert evento.valori.somiglianza >= 0.75
    assert not evento.valori.bevuta_dopo
    # presa e bocca 0,5 + portapillole aperto 0,1 + riconosciuto 0,1 (sotto lo 0,85 della persona)
    assert evento.confidenza == pytest.approx(0.7)
    assert leggi_evento(LETTORE_EVENTO.dump_python(evento, mode="json")) == evento


def test_senza_riconoscitore_farmaco_non_riconosciuto():
    sequenza = ripeti("giu", False, 3) + ripeti("portapillole", False, 2) + ripeti("bocca", False, 2)
    eventi = scena(sequenza)
    assert len(eventi) == 1
    assert eventi[0].valori.farmaco_id is None
    assert eventi[0].valori.somiglianza is None
    assert not eventi[0].valori.portapillole_aperto


def test_mano_alla_bocca_senza_presa_non_e_farmaco():
    assert scena(ripeti("giu", False, 3) + ripeti("bocca", False, 3)) == []


def test_presa_senza_bocca_entro_due_minuti_non_conta():
    sequenza = ripeti("giu", False, 3) + ripeti("portapillole", False, 2) + ripeti("giu", False, 125)
    sequenza = sequenza + ripeti("bocca", False, 1)
    assert scena(sequenza) == []


def test_bere_non_e_la_pillola_alla_bocca():
    bottiglia_alla_bocca = [Oggetto("bottle", np.array([105, 30, 120, 90], np.float32), 0.7)]
    sequenza = (ripeti("giu", False, 3) + ripeti("portapillole", False, 2)
                + ripeti("bocca", False, 2, oggetti=bottiglia_alla_bocca))
    assert scena(sequenza) == []
    # dopo aver bevuto, la pillola alla bocca conta
    assert len(scena(sequenza + ripeti("giu", False, 1) + ripeti("bocca", False, 2))) == 1


def test_il_gesto_deve_durare_un_secondo():
    presa = ripeti("giu", False, 3) + ripeti("portapillole", False, 2)
    # un fotogramma alla bocca, poi giù, poi un altro: due gesti brevi, nessuno dura
    assert scena(presa + ripeti("bocca", False, 1) + ripeti("giu", False, 1) + ripeti("bocca", False, 1)) == []
    assert len(scena(presa + ripeti("bocca", False, 2))) == 1


# una pillola tra le dita alla bocca (naso in 110, 40) e una giù sul tavolo, lontana dalla testa
PILLOLA_ALLA_BOCCA = Oggetto("pillola", np.array([108, 44, 116, 50], np.float32), 0.6)
PILLOLA_SUL_TAVOLO = Oggetto("pillola", np.array([120, 140, 128, 146], np.float32), 0.6)
SEGNO = 255  # valore del pixel in alto a sinistra dei fotogrammi segnati dalla scena


class ModelloFarmaciFinto:
    """Sul portapillole vede la scatola rossa del fotogramma (box 135-165 × 95-125) se c'è. Intorno alla testa vede
    `vicino_alla_testa`; con `per_segno` invece vede la lista del valore del pixel in alto a sinistra, con cui la
    scena segna i fotogrammi (niente in quelli non segnati). Ricorda le chiamate."""

    def __init__(self, vicino_alla_testa: list | None = None, per_segno: dict | None = None):
        if vicino_alla_testa is None:
            vicino_alla_testa = [PILLOLA_ALLA_BOCCA]
        self.vicino_alla_testa = vicino_alla_testa
        self.per_segno = per_segno
        self.chiamate = 0
        self.chiamate_testa = 0

    def scatole_e_blister(self, immagine: np.ndarray, area) -> list:
        self.chiamate = self.chiamate + 1
        if immagine[110, 150, 2] != 200:
            return []
        return [Oggetto("scatola_farmaco", np.array([135, 95, 165, 125], np.float32), 0.9)]

    def farmaci_nel_riquadro(self, immagine: np.ndarray, riquadro: np.ndarray) -> list:
        self.chiamate_testa = self.chiamate_testa + 1
        if self.per_segno is None:
            return self.vicino_alla_testa
        return self.per_segno.get(int(immagine[0, 0, 0]), [])


class RiconoscitoreCheRicorda:
    def __init__(self):
        self.ritagli = None

    def riconosci(self, ritagli: list):
        self.ritagli = ritagli
        return None


def scena_con_rilevatore(sequenza: list, modello: ModelloFarmaciFinto, riconoscitore,
                         secondi_segnati: dict | None = None) -> list:
    """secondi_segnati: secondo → valore del pixel in alto a sinistra di quel fotogramma."""
    if secondi_segnati is None:
        secondi_segnati = {}
    analizzatore = AnalizzatoreFarmaco(CUCINA, riconoscitore, modello)
    eventi = []
    for secondo in range(len(sequenza)):
        passo = sequenza[secondo]
        ora = INIZIO + datetime.timedelta(seconds=secondo)
        immagine = fotogramma(passo[1], passo[2])
        if secondo in secondi_segnati:
            immagine[0, 0] = secondi_segnati[secondo]
        osservazione = Osservazione("cucina", "kitchen", ora, immagine, [persona(passo[0])], passo[3])
        for evento in analizzatore.elabora(osservazione):
            eventi.append(evento)
    # gli eventi che aspettano ancora la bevuta (90 s) partono a fine video
    for evento in analizzatore.fine():
        eventi.append(evento)
    return eventi


def test_ritagli_dal_rilevatore_dei_farmaci():
    modello = ModelloFarmaciFinto()
    riconoscitore = RiconoscitoreCheRicorda()
    sequenza = (ripeti("giu", False, 3) + ripeti("portapillole", True, 2, scatola=True) + ripeti("giu", True, 2)
                + ripeti("bocca", True, 2))
    eventi = scena_con_rilevatore(sequenza, modello, riconoscitore)
    assert len(eventi) == 1
    # sul portapillole il rilevatore gira solo con il polso vicino (2 s); intorno alla testa per il resto della presa
    # (2 s con la mano giù e 2 alla bocca), perché il farmaco conta anche visto poco prima del gesto
    assert modello.chiamate == 2
    assert modello.chiamate_testa == 4
    # al riconoscimento vanno i box della scatola con un decimo di bordo: 30 px + 3 px per lato
    assert len(riconoscitore.ritagli) == 2
    assert riconoscitore.ritagli[0].shape == (36, 36, 3)


def test_senza_scatole_viste_i_ritagli_della_mano():
    modello = ModelloFarmaciFinto()
    riconoscitore = RiconoscitoreCheRicorda()
    sequenza = ripeti("giu", False, 3) + ripeti("portapillole", True, 2) + ripeti("bocca", True, 2)
    scena_con_rilevatore(sequenza, modello, riconoscitore)
    assert len(riconoscitore.ritagli) == 2
    assert riconoscitore.ritagli[0].shape == (40, 40, 3)  # lato = larghezza delle spalle intorno al polso


def test_farmaci_det_non_obbligatorio_alza_la_confidenza():
    # coordinatore, 09/12: senza il farmaco visto alla testa l'evento parte lo stesso; visto vicino alla persona (anche
    # sul tavolo, nel riquadro della testa) alza la confidenza di 0,15 × la sua confidenza (0,6)
    sequenza = ripeti("giu", False, 3) + ripeti("portapillole", True, 2) + ripeti("bocca", True, 3)
    niente = ModelloFarmaciFinto([])
    eventi = scena_con_rilevatore(sequenza, niente, None)
    assert len(eventi) == 1
    assert eventi[0].confidenza == pytest.approx(0.6)  # presa e bocca 0,5 + portapillole aperto 0,1
    # la testa si guarda nella presa (secondi 5 e 6) e fino a 2 s dopo il gesto (secondo 7)
    assert niente.chiamate_testa == 3
    lontana = scena_con_rilevatore(sequenza, ModelloFarmaciFinto([PILLOLA_SUL_TAVOLO]), None)
    assert lontana[0].confidenza == pytest.approx(0.69)
    alla_bocca = scena_con_rilevatore(sequenza, ModelloFarmaciFinto(), None)
    assert alla_bocca[0].confidenza == pytest.approx(0.69)


def col_segno() -> ModelloFarmaciFinto:
    """Vede la pillola alla bocca solo nei fotogrammi segnati."""
    return ModelloFarmaciFinto(per_segno={SEGNO: [PILLOLA_ALLA_BOCCA]})


def test_il_farmaco_conta_da_2_s_prima_a_2_s_dopo_il_gesto():
    presa = ripeti("giu", False, 3) + ripeti("portapillole", True, 2)  # presa dal secondo 3
    # pillola vista al secondo 6, gesto ai secondi 7-8: 1 s prima, conta (0,6 + 0,15 × 0,6)
    prima = presa + ripeti("giu", True, 2) + ripeti("bocca", True, 2)
    assert scena_con_rilevatore(prima, col_segno(), None, {6: SEGNO})[0].confidenza == pytest.approx(0.69)
    # vista al secondo 5, gesto ai secondi 9-10: 4 s prima, non conta
    troppo_prima = presa + ripeti("giu", True, 4) + ripeti("bocca", True, 2)
    assert scena_con_rilevatore(troppo_prima, col_segno(), None, {5: SEGNO})[0].confidenza == pytest.approx(0.6)
    # gesto ai secondi 5-6, vista al secondo 8 (2 s dopo): conta; la fine dell'evento resta il gesto
    dopo = presa + ripeti("bocca", True, 2) + ripeti("giu", True, 3)
    eventi = scena_con_rilevatore(dopo, col_segno(), None, {8: SEGNO})
    assert len(eventi) == 1
    assert eventi[0].confidenza == pytest.approx(0.69)
    assert eventi[0].fine == INIZIO + datetime.timedelta(seconds=6)
    # vista al secondo 9 (3 s dopo): non conta
    assert scena_con_rilevatore(dopo, col_segno(), None, {9: SEGNO})[0].confidenza == pytest.approx(0.6)


def test_confidenza_del_farmaco_la_piu_alta_intorno_al_gesto():
    # blister in mano ben visto (0,9) nel riquadro della testa ma lontano dal naso; pillola alla bocca vista male
    blister = Oggetto("blister", np.array([62, 75, 80, 88], np.float32), 0.9)
    pillola_coperta = Oggetto("pillola", PILLOLA_ALLA_BOCCA.box, 0.1)
    presa = ripeti("giu", False, 3) + ripeti("portapillole", False, 2)
    # blister al secondo 6, gesto ai secondi 7-8 con la pillola al secondo 8: conta il blister (0,5 + 0,15 × 0,9)
    sequenza = presa + ripeti("giu", False, 2) + ripeti("bocca", False, 2)
    modello = ModelloFarmaciFinto(per_segno={SEGNO: [blister], SEGNO - 1: [pillola_coperta]})
    eventi = scena_con_rilevatore(sequenza, modello, None, {6: SEGNO, 8: SEGNO - 1})
    assert len(eventi) == 1
    assert eventi[0].confidenza == pytest.approx(0.635)
    # senza il blister resta la pillola vista male (0,5 + 0,15 × 0,1)
    modello = ModelloFarmaciFinto(per_segno={SEGNO - 1: [pillola_coperta]})
    eventi = scena_con_rilevatore(sequenza, modello, None, {8: SEGNO - 1})
    assert eventi[0].confidenza == pytest.approx(0.515)
    # blister al secondo 5 e gesto dal secondo 8: 3 s prima, non conta
    sequenza = presa + ripeti("giu", False, 3) + ripeti("bocca", False, 2)
    modello = ModelloFarmaciFinto(per_segno={SEGNO: [blister], SEGNO - 1: [pillola_coperta]})
    eventi = scena_con_rilevatore(sequenza, modello, None, {5: SEGNO, 9: SEGNO - 1})
    assert eventi[0].confidenza == pytest.approx(0.515)


def eventi_coi_secondi(persone: list, oggetti: dict | None = None, modello_gesti=None) -> list:
    """Un passo al secondo, portapillole chiuso: persone[i] = la persona al secondo i. oggetti: secondo → oggetti.
    (secondo, evento), con secondo None per quelli partiti a fine video."""
    if oggetti is None:
        oggetti = {}
    analizzatore = AnalizzatoreFarmaco(CUCINA, None, None, modello_gesti)
    risultato = []
    for secondo in range(len(persone)):
        ora = INIZIO + datetime.timedelta(seconds=secondo)
        osservazione = Osservazione("cucina", "kitchen", ora, fotogramma(False, False), [persone[secondo]],
                                    oggetti.get(secondo, []))
        for evento in analizzatore.elabora(osservazione):
            risultato.append((secondo, evento))
    for evento in analizzatore.fine():
        risultato.append((None, evento))
    return risultato


def con_gomito(polso: list, gomito: list | None) -> Persona:
    """Come persona("giu") ma con il polso destro (e il gomito, se c'è) dove si vuole."""
    giu = persona("giu")
    keypoint = giu.keypoint.copy()
    keypoint[10] = [polso[0], polso[1], 0.9]
    if gomito is not None:
        keypoint[8] = [gomito[0], gomito[1], 0.9]
    return Persona(1, giu.box, giu.confidenza, keypoint)


def con_id(persona_vista: Persona, id_traccia: int, box: list | None = None) -> Persona:
    nuovo_box = persona_vista.box
    if box is not None:
        nuovo_box = np.array(box, np.float32)
    return Persona(id_traccia, nuovo_box, persona_vista.confidenza, persona_vista.keypoint)


def test_punto_della_mano_nel_portapillole_allargato():
    # portapillole 140-160 × 100-120, allargato 135-165 × 95-125. Polso in 128 (fuori anche dalla zona allargata),
    # gomito in 108: la mano è in 128 + 0,4 × 20 = 136, dentro la zona allargata: è una presa
    assert mani(con_gomito([128, 110], [108, 110]))[0] == pytest.approx([90, 150])  # la sinistra, senza gomito: il polso
    assert mani(con_gomito([128, 110], [108, 110]))[1] == pytest.approx([136, 110])
    giu = [persona("giu")] * 3
    bocca = [persona("bocca")] * 2
    assert len(eventi_coi_secondi(giu + [con_gomito([128, 110], [108, 110])] * 2 + bocca)) == 1
    # senza il gomito conta il polso, fuori dalla zona allargata: niente presa
    assert eventi_coi_secondi(giu + [con_gomito([128, 110], None)] * 2 + bocca) == []
    # polso in 137 senza gomito: fuori dalla zona (140) ma dentro quella allargata
    assert len(eventi_coi_secondi(giu + [con_gomito([137, 110], None)] * 2 + bocca)) == 1


def test_le_dita_nel_portapillole_con_l_avambraccio_corto():
    # seconda prova a casa, 09/12: il braccio va verso la telecamera, l'avambraccio visto è corto (10 px) e il punto
    # della mano (92) resta sopra la zona allargata (95); le dita, lunghe 0,42 × 40 px di spalle, arrivano a 104.8,
    # dentro il portapillole: è una presa
    giu = [persona("giu")] * 3
    bocca = [persona("bocca")] * 2
    assert len(eventi_coi_secondi(giu + [con_gomito([150, 88], [150, 78])] * 2 + bocca)) == 1
    # senza il gomito non si sa dove vanno le dita: conta solo il polso, fuori
    assert eventi_coi_secondi(giu + [con_gomito([150, 88], None)] * 2 + bocca) == []


def test_alla_bocca_seduto_dietro_il_tavolo():
    # seconda prova a casa, 09/12: il box finisce al tavolo (alto 100 px, spalle larghe 40). La pillola alla bocca con
    # la testa all'indietro: polso a 30 px dal naso, 0,3 altezze del box ma meno di una larghezza di spalle
    keypoint = np.zeros((17, 3), np.float32)
    keypoint[0] = [100, 30, 0.9]
    keypoint[5] = [80, 50, 0.9]
    keypoint[6] = [120, 50, 0.9]
    keypoint[10] = [100, 60, 0.9]
    seduta = Persona(1, np.array([70, 10, 130, 110], np.float32), 0.9, keypoint)
    assert mano_alla_bocca(seduta)
    # polso a 45 px: più di una larghezza di spalle e di 0,25 altezze, non è alla bocca
    keypoint[10] = [100, 75, 0.9]
    assert not mano_alla_bocca(seduta)


def test_la_mano_che_passa_sopra_il_portapillole_non_e_una_presa():
    # seconda prova a casa, 09/12: il piatto accanto al portapillole, la mano ci passa sopra per un fotogramma e poi
    # va alla bocca (un boccone): non è una presa. Ci deve restare almeno 1 s
    giu = [persona("giu")] * 3
    bocca = [persona("bocca")] * 2
    assert eventi_coi_secondi(giu + [persona("portapillole")] + bocca) == []
    assert eventi_coi_secondi(giu + [persona("portapillole")] + [persona("giu")] + bocca) == []
    assert len(eventi_coi_secondi(giu + [persona("portapillole")] * 2 + bocca)) == 1


def test_la_presa_passa_alla_traccia_nuova():
    # presa con l'id 1, poi il tracker cambia id (2) mentre la mano va alla bocca: la presa passa alla traccia nuova
    presa = [persona("giu")] * 3 + [persona("portapillole")] * 2
    bocca_id_2 = [con_id(persona("bocca"), 2)] * 2
    assert len(eventi_coi_secondi(presa + bocca_id_2)) == 1
    # la traccia nuova lontana (il box non tocca quello di prima) è un'altra persona
    lontana = [con_id(persona("bocca"), 2, [170, 20, 199, 190])] * 2
    assert eventi_coi_secondi(presa + lontana) == []


def test_la_bevuta_dopo_la_pillola():
    # pillola alla bocca ai secondi 5-6, mano giù, poi un sorso dalla bottiglia ai secondi 9-10: bevuta_dopo, più
    # confidenza (0,5 + 0,15) e l'evento parte subito, senza aspettare i 90 s
    bottiglia_alla_bocca = [Oggetto("bottle", np.array([105, 30, 120, 90], np.float32), 0.7)]
    presa = [persona("giu")] * 3 + [persona("portapillole")] * 2 + [persona("bocca")] * 2
    sequenza = presa + [persona("giu")] * 2 + [persona("bocca")] * 2 + [persona("giu")] * 3
    eventi = eventi_coi_secondi(sequenza, {9: bottiglia_alla_bocca, 10: bottiglia_alla_bocca})
    assert len(eventi) == 1
    assert eventi[0][0] == 10
    assert eventi[0][1].valori.bevuta_dopo
    assert eventi[0][1].confidenza == pytest.approx(0.65)
    assert eventi[0][1].fine == INIZIO + datetime.timedelta(seconds=6)
    # un'altra volta la mano alla bocca senza contenitore non è una bevuta: parte a fine video, senza bevuta_dopo
    eventi = eventi_coi_secondi(sequenza)
    assert eventi[0][0] is None
    assert not eventi[0][1].valori.bevuta_dopo


def test_l_evento_aspetta_la_bevuta_al_massimo_90_secondi():
    presa = [persona("giu")] * 3 + [persona("portapillole")] * 2 + [persona("bocca")] * 2
    eventi = eventi_coi_secondi(presa + [persona("giu")] * 100)
    # gesto durato abbastanza al secondo 6: parte al secondo 96
    assert len(eventi) == 1
    assert eventi[0][0] == 96
    assert not eventi[0][1].valori.bevuta_dopo


def test_la_presa_senza_bocca_va_nel_diario(monkeypatch, tmp_path):
    diario = diagnostica.Diario(tmp_path, False)
    monkeypatch.setattr(diagnostica, "diario", diario)
    sequenza = [persona("giu")] * 3 + [persona("portapillole")] * 2 + [persona("giu")] * 125
    assert eventi_coi_secondi(sequenza) == []
    # e una presa a metà a fine video
    assert eventi_coi_secondi([persona("giu")] * 3 + [persona("portapillole")] * 2) == []
    diario.chiudi()
    righe = (tmp_path / "scartati.jsonl").read_text().splitlines()
    assert len(righe) == 2
    assert json.loads(righe[0])["motivo"] == "no hand to the mouth within 2 minutes"
    assert json.loads(righe[0])["inizio"] == (INIZIO + datetime.timedelta(seconds=3)).isoformat()
    assert json.loads(righe[1])["motivo"] == "the video ended before the hand went to the mouth"


@pytest.mark.skipif(not Path(PESI_FARMACI).exists(), reason="pesi dei farmaci non presenti (fuori dal repo)")
def test_modello_vero_dei_farmaci():
    modello = ModelloFarmaci(PESI_FARMACI)
    nomi = list(modello.modello.names.values())
    assert nomi == ["pillola", "blister", "scatola_farmaco", "portapillole", "scomparto"]
    immagine = np.full((200, 200, 3), 128, np.uint8)
    area = AreaZona(CUCINA.zone[0], immagine)
    assert modello.scatole_e_blister(immagine, area) == []
    assert modello.farmaci_nel_riquadro(immagine, np.array([50, 50, 150, 150], np.float32)) == []
    assert modello.farmaci_nel_riquadro(immagine, np.array([190, 190, 260, 260], np.float32)) == []  # 10 px: troppo


BOTTIGLIA_ALLA_BOCCA = [Oggetto("bottle", np.array([105, 30, 120, 90], np.float32), 0.7)]


class ModelloGestiFinto:
    """Dice sempre la stessa classe: le prove guardano la regola intorno al modello, non il modello."""

    def __init__(self, classe: str):
        self.risposta = classe

    def classe(self, misure: np.ndarray) -> str:
        return self.risposta


def test_pillola_senza_portapillole_poi_la_bevuta():
    # Marco, 13/12: il modello dei gesti dice pillola per la mano alla bocca ai secondi 3-4, poi un sorso ai secondi
    # 12-13: pillola possibile con la bevuta dopo e la clip per la famiglia
    sequenza = [persona("giu")] * 3 + [persona("bocca")] * 2 + [persona("giu")] * 7 + [persona("bocca")] * 2
    sequenza = sequenza + [persona("giu")] * 5
    oggetti = {12: BOTTIGLIA_ALLA_BOCCA, 13: BOTTIGLIA_ALLA_BOCCA}
    eventi = eventi_coi_secondi(sequenza, oggetti, ModelloGestiFinto("pillola"))
    assert len(eventi) == 1
    evento = eventi[0][1]
    assert not evento.valori.dal_portapillole
    assert evento.valori.bevuta_dopo
    assert evento.valori.farmaco_id is None
    assert evento.valori.confermato is None
    assert evento.inizio == INIZIO + datetime.timedelta(seconds=3)
    # clip da 1,5 s prima del gesto: a un passo al secondo i secondi 2-6
    assert len(evento.clip_conferma) == 5


def test_pillola_senza_portapillole_e_senza_bevuta_parte_dopo_90_secondi():
    sequenza = [persona("giu")] * 3 + [persona("bocca")] * 2 + [persona("giu")] * 100
    eventi = eventi_coi_secondi(sequenza, None, ModelloGestiFinto("pillola"))
    assert len(eventi) == 1
    assert eventi[0][0] == 95
    assert not eventi[0][1].valori.bevuta_dopo
    assert eventi[0][1].confidenza < 0.5 + 0.01


def test_il_boccone_per_il_modello_non_e_una_pillola():
    sequenza = [persona("giu")] * 3 + [persona("bocca")] * 2 + [persona("giu")] * 7 + [persona("bocca")] * 2
    sequenza = sequenza + [persona("giu")] * 5
    oggetti = {12: BOTTIGLIA_ALLA_BOCCA, 13: BOTTIGLIA_ALLA_BOCCA}
    assert eventi_coi_secondi(sequenza, oggetti, ModelloGestiFinto("boccone")) == []


def test_senza_il_modello_dei_gesti_niente_pillole_senza_portapillole():
    sequenza = [persona("giu")] * 3 + [persona("bocca")] * 2 + [persona("giu")] * 7 + [persona("bocca")] * 2
    sequenza = sequenza + [persona("giu")] * 5
    assert eventi_coi_secondi(sequenza, {12: BOTTIGLIA_ALLA_BOCCA, 13: BOTTIGLIA_ALLA_BOCCA}) == []
