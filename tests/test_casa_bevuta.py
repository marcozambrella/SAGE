"""Test della bevuta: formula di Marco (D9), controllo sui pixel del livello (percentuale nello stesso fotogramma, da
vicino e da lontano, bottiglia, bicchiere e tazza opaca) e analizzatore provvisorio su una scena sintetica."""

import datetime
from zoneinfo import ZoneInfo

import cv2
import numpy as np
import pytest

from contratti.configurazione import Personalizzazione, TelecameraLocale
from contratti.eventi import LETTORE_EVENTO, leggi_evento

from casa.bevuta import (CONFIDENZA_SORSO, AnalizzatoreBevuta, TracciaContenitore, alla_bocca, calo_dal_confronto,
                         colori_delle_righe, contenitore_della_personalizzazione, frazione_piena_dai_pixel,
                         percentuale_scesa, valori_bevuta)
from casa.percezione import Oggetto, Osservazione, Persona

ROMA = ZoneInfo("Europe/Rome")
CUCINA = TelecameraLocale.model_validate({
    "id": "cucina", "nome": "Kitchen", "stanza": "kitchen", "sorgente": "x.mp4", "analizzatori": ["bevuta"],
})
PERSONALIZZAZIONE = Personalizzazione.model_validate({
    "anziano": {"nome": "Anna"},
    "contenitori": [
        {"id": "bottiglia-acqua", "nome": "Water bottle", "tipo": "bottiglia", "capienza_ml": 1500},
        {"id": "bicchiere", "nome": "Glass", "tipo": "bicchiere", "capienza_ml": 250},
    ],
})


def test_esempio_di_marco():
    # scende 10 px su una bottiglia alta 100 px da 2 L → 10% → 200 ml
    valori = valori_bevuta("bottiglia", None, 2000, 100, 10, True)
    assert valori.livello_sceso_px == pytest.approx(10)
    assert valori.ml == pytest.approx(200)
    assert valori.contenitore == "bottiglia"
    assert valori.contenitore_id is None
    assert valori.altezza_contenitore_px == 100


def contenitore_disegnato(classe: str, frazione_piena: float, altezza_px: float, tazza: str = "liscia"):
    """Cucina con un contenitore alto 200 px, poi rimpicciolita perché sia alto altezza_px (più lontano), con un po'
    di sfocatura e di rumore. Bottiglia (tappo blu) e bicchiere (bordo e fondo spesso) sono trasparenti: sopra il
    livello si vede il muro, sotto il liquido; hanno un riflesso verticale. La tazza ("cup") è opaca: liscia,
    sfumata dalla luce o con una striscia disegnata. Ritorna l'immagine e il box del rilevatore (un po' più largo)."""
    immagine = np.zeros((400, 600, 3), np.float32)
    for riga in range(400):
        immagine[riga] = (150 + riga * 0.1, 160, 170 - riga * 0.05)  # muro con una sfumatura
    immagine[300:] = (60, 90, 120)  # tavolo
    larghezze = {"bottle": 64, "wine glass": 90, "cup": 150}
    x1 = 250
    y1 = 100
    x2 = x1 + larghezze[classe]
    y2 = y1 + 200
    if classe == "cup":
        for colonna in range(x1, x2):
            ombra = 1 - 0.5 * abs(colonna - (x1 + x2) / 2) / ((x2 - x1) / 2)  # più scura ai lati
            immagine[y1:y2, colonna] = np.array((40, 60, 200)) * ombra
        if tazza == "sfumata":
            for riga in range(y1, y2):
                immagine[riga, x1:x2] = immagine[riga, x1:x2] * (1 - 0.6 * (riga - y1) / 200)
        if tazza == "striscia":
            immagine[160:180, x1:x2] = 220
        cv2.ellipse(immagine, (x2 + 15, y1 + 90), (25, 45), 0, -90, 90, (40, 60, 180), 12)  # manico
    else:
        riga_liquido = y2 - int(200 * frazione_piena)
        immagine[y1:riga_liquido, x1:x2] = immagine[y1:riga_liquido, x1:x2] * 1.08 + 5
        immagine[riga_liquido:y2, x1:x2] = immagine[riga_liquido:y2, x1:x2] * 0.85 + np.array((15, 5, -5))
        immagine[y1:y2, x1 + 8:x1 + 14] = immagine[y1:y2, x1 + 8:x1 + 14] + 50  # riflesso
        if classe == "bottle":
            immagine[y1:y1 + 16, x1:x2] = immagine[y1:y1 + 16, x1 - 64:x2 - 64]  # collo: si vede il muro
            immagine[y1:y1 + 16, x1 + 16:x2 - 16] = (200, 90, 30)              # tappo
        else:
            immagine[y1:y1 + 3, x1:x2] = 230                                        # bordo
            immagine[y2 - 14:y2, x1:x2] = immagine[y2 - 14:y2, x1:x2] * 1.15 + 10  # fondo spesso
    immagine = cv2.GaussianBlur(np.clip(immagine, 0, 255).astype(np.uint8), (5, 5), 1.2)
    scala = altezza_px / 200
    lontana = cv2.resize(immagine, None, fx=scala, fy=scala, interpolation=cv2.INTER_AREA)
    rumore = np.random.default_rng(0).normal(0, 4, lontana.shape)
    lontana = np.clip(lontana + rumore, 0, 255).astype(np.uint8)
    box = np.array([x1 - 4, y1 - 3, x2 + 4, y2 + 3], np.float32)
    if classe == "cup":
        box[2] = x2 + 45  # il manico è nel box
    return lontana, box * scala


@pytest.mark.parametrize("classe", ["bottle", "wine glass"])
@pytest.mark.parametrize("piena", [0.8, 0.5, 0.3])
@pytest.mark.parametrize("altezza_px", [200, 60, 24])
def test_livello_di_bottiglia_e_bicchiere_vicini_e_lontani(classe, piena, altezza_px):
    immagine, box = contenitore_disegnato(classe, piena, altezza_px)
    assert frazione_piena_dai_pixel(immagine, box, classe) == pytest.approx(piena, abs=0.03)


def test_percentuale_in_ogni_fotogramma_anche_se_cambia_la_distanza():
    # prima la bottiglia è lontana (alta 30 px) e piena all'80%; dopo è vicina (150 px) e piena al 60%
    lontana, box_lontano = contenitore_disegnato("bottle", 0.8, 30)
    vicina, box_vicino = contenitore_disegnato("bottle", 0.6, 150)
    prima = frazione_piena_dai_pixel(lontana, box_lontano, "bottle")
    dopo = frazione_piena_dai_pixel(vicina, box_vicino, "bottle")
    assert percentuale_scesa(prima, dopo) == pytest.approx(20, abs=3)
    # livello salito (riempito): non è sceso niente
    assert percentuale_scesa(0.5, 0.9) == 0


@pytest.mark.parametrize("tazza", ["liscia", "sfumata", "striscia"])
@pytest.mark.parametrize("altezza_px", [200, 40])
def test_tazza_opaca_livello_non_visibile(tazza, altezza_px):
    immagine, box = contenitore_disegnato("cup", 0.5, altezza_px, tazza)
    assert frazione_piena_dai_pixel(immagine, box, "cup") is None


def test_contenitore_troppo_lontano_non_si_misura():
    immagine, box = contenitore_disegnato("bottle", 0.5, 12)
    assert frazione_piena_dai_pixel(immagine, box, "bottle") is None


def immagine_con_bottiglia(riga_liquido: int, x1: int = 150) -> np.ndarray:
    """Cucina grigia 200×200 con una bottiglia alta 60 px (righe 100-160) larga 20 px: aria sopra, liquido sotto."""
    immagine = np.full((200, 200, 3), 60, np.uint8)
    immagine[100:160, x1:x1 + 20] = 90
    immagine[riga_liquido:160, x1:x1 + 20] = 180
    return immagine


BOX_SUL_TAVOLO = np.array([150, 100, 170, 160], np.float32)


def test_livello_nella_scena_semplice():
    # liquido dalla riga 112: 12 righe vuote su 60 → piena per l'80%
    assert frazione_piena_dai_pixel(immagine_con_bottiglia(112), BOX_SUL_TAVOLO, "bottle") == pytest.approx(0.8)
    assert frazione_piena_dai_pixel(immagine_con_bottiglia(124), BOX_SUL_TAVOLO, "bottle") == pytest.approx(0.6)
    # tutta uguale: nessuna riga del liquido
    assert frazione_piena_dai_pixel(immagine_con_bottiglia(100), BOX_SUL_TAVOLO, "bottle") is None


def test_contenitore_della_personalizzazione():
    assert contenitore_della_personalizzazione(PERSONALIZZAZIONE, "bottle").id == "bottiglia-acqua"
    # "cup" di COCO: prima tazza, poi bicchiere
    assert contenitore_della_personalizzazione(PERSONALIZZAZIONE, "cup").id == "bicchiere"
    vuota = Personalizzazione.model_validate({"anziano": {"nome": "Anna"}})
    assert contenitore_della_personalizzazione(vuota, "wine glass") is None


def persona_al_tavolo(beve: bool) -> Persona:
    """Seduta al tavolo: naso in (110, 40), spalle larghe 40 px; se beve il polso destro è alla bocca."""
    keypoint = np.zeros((17, 3), np.float32)
    keypoint[0] = [110, 40, 0.9]    # naso
    keypoint[5] = [90, 60, 0.9]     # spalla sinistra
    keypoint[6] = [130, 60, 0.9]    # spalla destra
    keypoint[9] = [90, 120, 0.9]    # polso sinistro
    keypoint[10] = [130, 120, 0.9]  # polso destro
    if beve:
        keypoint[10] = [112, 55, 0.9]
    return Persona(1, np.array([80, 20, 160, 190], np.float32), 0.9, keypoint)


def passo(ora: datetime.datetime, dove: str, riga_liquido: int, classe: str = "bottle") -> Osservazione:
    """La bottiglia è "tavolo", "bocca" o "mano" (tenuta vicino al polso sinistro, inclinata: livello sbagliato)."""
    immagine = immagine_con_bottiglia(riga_liquido)
    if dove == "bocca":
        bottiglia = Oggetto(classe, np.array([105, 30, 120, 90], np.float32), 0.7)
    elif dove == "mano":
        immagine = immagine_con_bottiglia(riga_liquido, 80)
        bottiglia = Oggetto(classe, np.array([80, 100, 100, 160], np.float32), 0.7)
    else:
        bottiglia = Oggetto(classe, BOX_SUL_TAVOLO, 0.7)
    persona = persona_al_tavolo(dove == "bocca")
    return Osservazione("cucina", "kitchen", ora, immagine, [persona], [bottiglia])


def scena_bevuta(secondi_alla_bocca: int, riga_dopo: int, classe: str = "bottle",
                 personalizzazione: Personalizzazione = PERSONALIZZAZIONE, secondi_in_mano: int = 0) -> list:
    """6 s con la bottiglia sul tavolo (piena all'80%), il sorso, qualche secondo in mano, poi 15 s con la bottiglia
    di nuovo sul tavolo."""
    analizzatore = AnalizzatoreBevuta(CUCINA, personalizzazione)
    inizio = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=ROMA)
    sequenza = []
    for secondo in range(6):
        sequenza.append(("tavolo", 112))
    for secondo in range(secondi_alla_bocca):
        sequenza.append(("bocca", 112))
    for secondo in range(secondi_in_mano):
        sequenza.append(("mano", 145))
    for secondo in range(15):
        sequenza.append(("tavolo", riga_dopo))
    eventi = []
    for indice in range(len(sequenza)):
        ora = inizio + datetime.timedelta(seconds=indice)
        osservazione = passo(ora, sequenza[indice][0], sequenza[indice][1], classe)
        for evento in analizzatore.elabora(osservazione):
            eventi.append(evento)
    for evento in analizzatore.fine():
        eventi.append(evento)
    return eventi


def test_bevuta_dalla_bottiglia():
    eventi = scena_bevuta(3, 124)
    assert len(eventi) == 1
    evento = eventi[0]
    inizio = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=ROMA)
    assert evento.tipo == "bevuta"
    assert evento.inizio == inizio + datetime.timedelta(seconds=6)
    assert evento.fine == inizio + datetime.timedelta(seconds=8)
    # dall'80% al 60% della bottiglia da 1,5 L della personalizzazione
    assert evento.valori.percentuale == pytest.approx(20)
    assert evento.valori.ml == pytest.approx(300)
    assert evento.valori.contenitore == "bottiglia"
    assert evento.valori.contenitore_id == "bottiglia-acqua"
    assert evento.valori.altezza_contenitore_px == pytest.approx(60)
    assert evento.valori.livello_sceso_px == pytest.approx(12)
    assert evento.valori.livello_visibile
    # gesto con il contenitore e calo dal confronto: sbagliata solo se sbagliano tutti e due
    assert evento.confidenza == pytest.approx(1 - 0.63 * 5 / 85)
    assert evento.foto_prova is not None
    assert leggi_evento(LETTORE_EVENTO.dump_python(evento, mode="json")) == evento


def test_in_mano_il_livello_non_si_misura():
    # in mano la bottiglia sembra quasi vuota (inclinata): conta solo il livello quando è di nuovo appoggiata
    eventi = scena_bevuta(3, 124, secondi_in_mano=8)
    assert len(eventi) == 1
    assert eventi[0].valori.percentuale == pytest.approx(20)


def test_un_attimo_alla_bocca_non_e_un_sorso():
    assert scena_bevuta(1, 124) == []


def test_livello_non_visibile_stima_dai_sorsi():
    # la bottiglia rimessa giù è tutta uguale (il liquido sembra salito: non è un calo): bevuta vista, livello non
    # misurato, 25 ml dal sorso (Marco, 10/12) e la confidenza del gesto, non dimezzata (coordinatore, 09/12)
    eventi = scena_bevuta(3, 100)
    assert len(eventi) == 1
    assert eventi[0].valori.ml == 25
    assert eventi[0].valori.stimato
    assert eventi[0].valori.sorsi == 1
    assert not eventi[0].valori.livello_visibile
    assert eventi[0].confidenza == pytest.approx(CONFIDENZA_SORSO)


def test_livello_non_visibile_arriva_al_backend():
    evento = scena_bevuta(3, 100)[0]
    dati = LETTORE_EVENTO.dump_python(evento, mode="json")
    assert dati["valori"]["livello_visibile"] is False
    assert dati["valori"]["stimato"] is True
    assert dati["valori"]["ml"] == 25
    assert leggi_evento(dati).valori.stimato


def test_contenitore_non_nella_personalizzazione():
    vuota = Personalizzazione.model_validate({"anziano": {"nome": "Anna"}})
    eventi = scena_bevuta(3, 124, "wine glass", vuota)
    assert len(eventi) == 1
    assert eventi[0].valori.contenitore == "bicchiere"
    assert eventi[0].valori.contenitore_id is None
    assert eventi[0].valori.capienza_ml == 250
    assert eventi[0].valori.ml == pytest.approx(50)


def test_regola_dei_gesti_polso_al_naso_e_contenitore_alla_testa():
    bottiglia_alla_bocca = Oggetto("bottle", np.array([105, 30, 120, 90], np.float32), 0.7)
    assert alla_bocca(persona_al_tavolo(True), bottiglia_alla_bocca)
    # la bottiglia tocca il naso ma i polsi sono giù: non è un sorso
    assert not alla_bocca(persona_al_tavolo(False), bottiglia_alla_bocca)
    # polso al naso, bottiglia sul tavolo: nemmeno
    assert not alla_bocca(persona_al_tavolo(True), Oggetto("bottle", BOX_SUL_TAVOLO, 0.7))


# tazza alla bocca vista male dal rilevatore: coperta dalla mano, confidenza bassa
TAZZA_COPERTA = Oggetto("cup", np.array([100, 35, 125, 60], np.float32), 0.08)


# la stessa tazza appoggiata sul tavolo davanti alla persona, ben vista
TAZZA_SUL_TAVOLO = Oggetto("cup", np.array([140, 150, 160, 175], np.float32), 0.7)


def scena_gesti(sequenza: list, secondi_tazza_sul_tavolo: list | None = None) -> list:
    """Un passo al secondo: sequenza[i] = (polso alla bocca, tazza coperta vista vicino alla testa)."""
    if secondi_tazza_sul_tavolo is None:
        secondi_tazza_sul_tavolo = []
    analizzatore = AnalizzatoreBevuta(CUCINA, PERSONALIZZAZIONE)
    inizio = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=ROMA)
    eventi = []
    for indice in range(len(sequenza)):
        ora = inizio + datetime.timedelta(seconds=indice)
        polso_alla_bocca = sequenza[indice][0]
        incerti = []
        if sequenza[indice][1]:
            incerti.append(TAZZA_COPERTA)
        sicuri = []
        if indice in secondi_tazza_sul_tavolo:
            sicuri.append(TAZZA_SUL_TAVOLO)
        immagine = np.full((200, 200, 3), 80, np.uint8)
        osservazione = Osservazione("cucina", "kitchen", ora, immagine, [persona_al_tavolo(polso_alla_bocca)], sicuri,
                                    incerti)
        for evento in analizzatore.elabora(osservazione):
            eventi.append(evento)
    for evento in analizzatore.fine():
        eventi.append(evento)
    return eventi


def test_contenitore_visto_male_intorno_al_gesto():
    # gesto ai secondi 3-4; la tazza (confidenza 0,08) vista al secondo 1, 2 s prima: è un sorso
    prima = [(False, False), (False, True), (False, False), (True, False), (True, False)] + [(False, False)] * 3
    eventi = scena_gesti(prima)
    assert len(eventi) == 1
    assert eventi[0].valori.contenitore in ("tazza", "bicchiere")  # "cup" di COCO: dipende dalla personalizzazione
    assert not eventi[0].valori.livello_visibile
    # vista al secondo 0, 3 s prima: no
    troppo_prima = [(False, True)] + [(False, False)] * 2 + [(True, False)] * 2 + [(False, False)] * 3
    assert scena_gesti(troppo_prima) == []
    # gesto ai secondi 1-2, tazza vista al secondo 4 (2 s dopo): sì; al secondo 5: no
    dopo = [(False, False), (True, False), (True, False), (False, False), (False, True)] + [(False, False)] * 3
    assert len(scena_gesti(dopo)) == 1
    troppo_dopo = [(False, False), (True, False), (True, False)] + [(False, False)] * 2 + [(False, True)]
    assert scena_gesti(troppo_dopo + [(False, False)] * 2) == []
    # senza tazza il solo polso non è una bevuta
    assert scena_gesti([(True, False)] * 4 + [(False, False)] * 3) == []


def test_la_confidenza_non_dipende_da_quanto_si_vede_la_tazza():
    # gesto ai secondi 3-4 con la tazza coperta (0,08) al secondo 4; livello mai visto: stima dai sorsi. La confidenza
    # è quella della regola su Charades (coordinatore, 09/12), con la tazza vista a 0,08 o a 0,7
    sequenza = [(False, False)] * 3 + [(True, False), (True, True)] + [(False, False)] * 3
    assert scena_gesti(sequenza)[0].confidenza == pytest.approx(CONFIDENZA_SORSO)
    assert scena_gesti(sequenza, [2])[0].confidenza == pytest.approx(CONFIDENZA_SORSO)


def test_un_fotogramma_o_due_senza_polso_restano_un_sorso():
    # a 5 al secondo la posa perde il polso per due fotogrammi a metà del gesto: un sorso solo
    analizzatore = AnalizzatoreBevuta(CUCINA, PERSONALIZZAZIONE)
    inizio = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=ROMA)
    polso = [False] * 5 + [True] * 4 + [False] * 2 + [True] * 4 + [False] * 20
    eventi = []
    for indice in range(len(polso)):
        ora = inizio + datetime.timedelta(seconds=indice * 0.2)
        incerti = [TAZZA_COPERTA]
        osservazione = Osservazione("cucina", "kitchen", ora, np.full((200, 200, 3), 80, np.uint8),
                                    [persona_al_tavolo(polso[indice])], [], incerti)
        eventi = eventi + analizzatore.elabora(osservazione)
    eventi = eventi + analizzatore.fine()
    assert len(eventi) == 1
    assert eventi[0].valori.sorsi == 1


def immagine_con_due(riga_bottiglia: int, riga_bicchiere: int, bicchiere_x: int = 30) -> np.ndarray:
    """La bottiglia a destra (come immagine_con_bottiglia) e un bicchiere a sinistra, righe 120-160."""
    immagine = immagine_con_bottiglia(riga_bottiglia)
    immagine[120:160, bicchiere_x:bicchiere_x + 24] = 100
    immagine[riga_bicchiere:160, bicchiere_x:bicchiere_x + 24] = 200
    return immagine


def test_ogni_contenitore_ha_il_suo_livello():
    # coordinatore, 09/12: bottiglia e bicchiere sul tavolo, beve dal bicchiere (che scende dal 75% al 50%), la
    # bottiglia resta com'è: il calo è quello del bicchiere, non della bottiglia
    personalizzazione = Personalizzazione.model_validate({"anziano": {"nome": "Anna"}})
    analizzatore = AnalizzatoreBevuta(CUCINA, personalizzazione)
    inizio = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=ROMA)
    bottiglia = Oggetto("bottle", BOX_SUL_TAVOLO, 0.7)
    bicchiere_sul_tavolo = Oggetto("cup", np.array([30, 120, 54, 160], np.float32), 0.6)
    bicchiere_alla_bocca = Oggetto("cup", np.array([100, 35, 124, 75], np.float32), 0.5)
    eventi = []
    for secondo in range(26):
        ora = inizio + datetime.timedelta(seconds=secondo)
        if secondo < 6:
            immagine = immagine_con_due(112, 130)
            oggetti = [bottiglia, bicchiere_sul_tavolo]
        elif secondo < 9:
            immagine = immagine_con_bottiglia(112)
            oggetti = [bottiglia, bicchiere_alla_bocca]
        else:
            immagine = immagine_con_due(112, 140)
            oggetti = [bottiglia, bicchiere_sul_tavolo]
        persona = persona_al_tavolo(6 <= secondo < 9)
        persona.box = np.array([20, 20, 160, 190], np.float32)
        osservazione = Osservazione("cucina", "kitchen", ora, immagine, [persona], oggetti)
        eventi = eventi + analizzatore.elabora(osservazione)
    eventi = eventi + analizzatore.fine()
    assert len(eventi) == 1
    assert eventi[0].valori.contenitore == "tazza"
    assert eventi[0].valori.percentuale == pytest.approx(25, abs=1)
    assert not eventi[0].valori.stimato


def test_forma_alta_e_stretta_e_una_bottiglia():
    traccia = TracciaContenitore(1, np.array([0, 0, 20, 60], np.float32), {"cup": 1.4, "bottle": 0.6}, 0.7, None,
                                 None, None, None, [], [], None, np.zeros(4, np.float32), None)
    assert traccia.classe() == "bottle"
    traccia.box = np.array([0, 0, 30, 40], np.float32)
    assert traccia.classe() == "cup"


def profilo(riga_liquido: int, etichetta: bool = False) -> np.ndarray:
    immagine = immagine_con_bottiglia(riga_liquido)
    if etichetta:
        immagine[140:150, 150:170] = 20
    return colori_delle_righe(immagine, BOX_SUL_TAVOLO)


def test_confronto_tra_prima_e_dopo():
    # dall'80% al 60%: 20 righe di fila cambiate
    assert calo_dal_confronto(profilo(112), profilo(124), "bottle") == pytest.approx(20, abs=0.5)
    # il box del rilevatore spostato di 2 pixel in giù dopo: si allinea
    spostata = np.full((200, 200, 3), 60, np.uint8)
    spostata[102:162, 150:170] = 90
    spostata[126:162, 150:170] = 180
    dopo = colori_delle_righe(spostata, np.array([150, 102, 170, 162], np.float32))
    assert calo_dal_confronto(profilo(112), dopo, "bottle") == pytest.approx(20, abs=1)
    # liquido salito (bottiglia riempita): non è un calo
    assert calo_dal_confronto(profilo(124), profilo(112), "bottle") is None
    # cambiata anche una fascia sotto il liquido (un'etichetta, la bottiglia girata): il confronto non vale
    assert calo_dal_confronto(profilo(112), profilo(124, True), "bottle") is None
    # niente di cambiato
    assert calo_dal_confronto(profilo(112), profilo(112), "bottle") == 0.0


def scena_presa(passi: list, con_tazza_nuova: bool = False, telecamera: TelecameraLocale = CUCINA) -> list:
    """Un passo al secondo: passi[i] = (mano, x della bottiglia o None se non si vede, riga del liquido). mano è
    "giu", "bottiglia" (il polso destro sulla bottiglia sul tavolo) o "bocca". La bottiglia alla bocca non si vede
    mai (seconda prova a casa, 09/12: trasparente, inclinata e coperta dalla mano). con_tazza_nuova: quando la
    bottiglia torna compare anche una tazza bassa, ferma e a portata."""
    analizzatore = AnalizzatoreBevuta(telecamera, PERSONALIZZAZIONE)
    inizio = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=ROMA)
    eventi = []
    tornata = False
    for indice in range(len(passi)):
        ora = inizio + datetime.timedelta(seconds=indice)
        mano = passi[indice][0]
        x_bottiglia = passi[indice][1]
        persona = persona_al_tavolo(mano == "bocca")
        oggetti = []
        immagine = np.full((200, 200, 3), 60, np.uint8)
        if x_bottiglia is not None:
            immagine = immagine_con_bottiglia(passi[indice][2], x_bottiglia)
            box = np.array([x_bottiglia, 100, x_bottiglia + 20, 160], np.float32)
            oggetti.append(Oggetto("bottle", box, 0.7))
            if mano == "bottiglia":
                persona.keypoint[10] = [x_bottiglia + 2, 130, 0.9]
            if x_bottiglia != 150:
                tornata = True
        if con_tazza_nuova and tornata:
            immagine[140:160, 62:82] = 100
            immagine[150:160, 62:82] = 200
            oggetti.append(Oggetto("cup", np.array([62, 140, 82, 160], np.float32), 0.7))
        osservazione = Osservazione("cucina", "kitchen", ora, immagine, [persona], oggetti)
        eventi = eventi + analizzatore.elabora(osservazione)
    eventi = eventi + analizzatore.fine()
    return eventi


# 6 s la bottiglia ferma sul tavolo (piena all'80%), 1 s la mano sopra
PRIMA_DELLA_PRESA = [("giu", 150, 112)] * 6 + [("bottiglia", 150, 112)]


@pytest.mark.parametrize("con_tazza_nuova", [False, True])
def test_bevuta_dalla_bottiglia_presa_senza_vederla_alla_bocca(con_tazza_nuova):
    # coordinatore, 09/12: la bottiglia lascia il suo posto con la mano, la mano va alla bocca mentre è via, poi
    # torna sul tavolo dall'altra parte (una traccia nuova) al 60%: bevuta, livello prima e dopo. Con una tazza
    # comparsa insieme si sceglie il contenitore di altezza simile (la bottiglia, non la tazza)
    passi = (PRIMA_DELLA_PRESA + [("bocca", None, 0)] * 3 + [("giu", None, 0)] + [("giu", 36, 124)] * 15)
    eventi = scena_presa(passi, con_tazza_nuova)
    assert len(eventi) == 1
    evento = eventi[0]
    inizio = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=ROMA)
    assert evento.inizio == inizio + datetime.timedelta(seconds=7)
    assert evento.valori.contenitore == "bottiglia"
    assert evento.valori.percentuale == pytest.approx(20)
    assert not evento.valori.stimato
    assert evento.confidenza == pytest.approx(1 - (1 - CONFIDENZA_SORSO) * 5 / 85)


def test_bottiglia_coperta_senza_mano_non_e_presa():
    # la bottiglia sparisce senza che una mano la tocchi (qualcuno ci passa davanti) e intanto un polso va alla
    # bocca: non è una bevuta
    passi = [("giu", 150, 112)] * 7 + [("bocca", None, 0)] * 3 + [("giu", 150, 112)] * 15
    assert scena_presa(passi) == []


def test_bottiglia_presa_dopo_il_boccone_non_e_una_bevuta():
    # seconda prova a casa, 09/12: la mano alla bocca con la bottiglia ancora sul tavolo (un boccone), poi la mano
    # prende la bottiglia: il gesto era già finito, non è un sorso
    passi = ([("giu", 150, 112)] * 6 + [("bocca", 150, 112)] * 3 + [("bottiglia", 150, 112)] + [("giu", None, 0)] * 2
             + [("giu", 36, 124)] * 15)
    assert scena_presa(passi) == []


def test_il_portapillole_visto_come_tazza_non_e_una_bevuta():
    # seconda prova a casa, 09/12: il rilevatore vede il portapillole come una tazza; la mano lo tocca e va alla bocca
    # (un boccone): con la zona portapillole lì sopra non è un contenitore da bere
    con_portapillole = TelecameraLocale.model_validate({
        "id": "cucina", "nome": "Kitchen", "stanza": "kitchen", "sorgente": "x.mp4", "analizzatori": ["bevuta"],
        "zone": [{"id": "pillole", "tipo": "portapillole",
                  "punti": [[0.72, 0.45], [0.88, 0.45], [0.88, 0.85], [0.72, 0.85]]}],
    })
    passi = PRIMA_DELLA_PRESA + [("bocca", None, 0)] * 3 + [("giu", None, 0)] + [("giu", 36, 124)] * 15
    assert scena_presa(passi, telecamera=con_portapillole) == []


def test_i_sorsi_mentre_la_bottiglia_e_via():
    # due volte alla bocca mentre la bottiglia è via, e non torna più: stima dai sorsi, 2 × 25 ml
    passi = (PRIMA_DELLA_PRESA + [("bocca", None, 0)] * 3 + [("giu", None, 0)] * 2 + [("bocca", None, 0)] * 3
             + [("giu", None, 0)] * 65)
    eventi = scena_presa(passi)
    assert len(eventi) == 1
    assert eventi[0].valori.sorsi == 2
    assert eventi[0].valori.ml == 50
    assert eventi[0].valori.stimato


def test_bottiglia_stretta_spostata_di_poco_resta_la_stessa():
    # prova a casa 10/12: una bottiglia stretta rimessa giù 12 px più in là si sovrappone poco al box di prima, ma è
    # la stessa (prima diventava un contenitore nuovo e il livello non si confrontava mai)
    analizzatore = AnalizzatoreBevuta(CUCINA, PERSONALIZZAZIONE)
    ora = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=ROMA)
    prima = Oggetto("bottle", np.array([150, 100, 170, 160], np.float32), 0.7)
    dopo = Oggetto("bottle", np.array([162, 102, 182, 162], np.float32), 0.7)
    immagine = immagine_con_bottiglia(112)
    analizzatore.elabora(Osservazione("cucina", "kitchen", ora, immagine, [], [prima]))
    analizzatore.elabora(Osservazione("cucina", "kitchen", ora + datetime.timedelta(seconds=1), immagine, [], [dopo]))
    assert len(analizzatore.contenitori) == 1


def test_acqua_dal_livello_da_piena_all_ultimo_livello():
    # Marco, 10/12: dal primo livello visto all'ultimo, calcolato alla fine. Dall'80% al 60% della bottiglia da 1,5 L
    # della personalizzazione: 300 ml. Il collo tagliato dal box conta poco: si usa il box fermo più alto
    analizzatore = AnalizzatoreBevuta(CUCINA, PERSONALIZZAZIONE)
    inizio = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=ROMA)
    sequenza = [("tavolo", 112)] * 6 + [("bocca", 112)] * 3 + [("tavolo", 124)] * 15
    for indice in range(len(sequenza)):
        ora = inizio + datetime.timedelta(seconds=indice)
        analizzatore.elabora(passo(ora, sequenza[indice][0], sequenza[indice][1]))
    analizzatore.fine()
    assert analizzatore.ml_dal_livello() == pytest.approx(300, abs=15)


def test_acqua_dal_livello_bottiglia_sparita_tiene_l_ultimo_livello():
    # la bottiglia esce dalla vista e non torna: la sua traccia si dimentica ma l'ultimo livello resta
    analizzatore = AnalizzatoreBevuta(CUCINA, PERSONALIZZAZIONE)
    inizio = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=ROMA)
    sequenza = [("tavolo", 112)] * 6 + [("bocca", 112)] * 3 + [("tavolo", 124)] * 15
    for indice in range(len(sequenza)):
        ora = inizio + datetime.timedelta(seconds=indice)
        analizzatore.elabora(passo(ora, sequenza[indice][0], sequenza[indice][1]))
    dopo = inizio + datetime.timedelta(seconds=len(sequenza) + 200)
    analizzatore.elabora(Osservazione("cucina", "kitchen", dopo, immagine_con_bottiglia(124), [], []))
    assert len(analizzatore.contenitori) == 0
    assert analizzatore.ml_dal_livello() == pytest.approx(300, abs=15)
