"""Analizzatore pasto:
- a tavola (coordinatore, 09/12): il punto di una mano o un'anca dentro la zona "tavolo", fuori dalla zona
  portapillole allargata come nella presa del farmaco (chi prende le pillole sul tavolo non sta mangiando). Durante
  un boccone la mano lascia il tavolo: una persona resta a tavola per SECONDI_A_TAVOLA_SENZA_PUNTI dall'ultima volta;
- il pasto si apre solo dopo GESTI_PER_APRIRE mani alla bocca in SECONDI_PER_APRIRE (la regola del gesto di bevuta e
  farmaco) e conta se dura almeno 2 minuti con del cibo nuovo sul tavolo, o con il cibo che c'era già e che durante
  i bocconi scende almeno quanto la categoria "meta" (Marco, 09/12: il piatto già sul tavolo, o messo prima della foto
  del tavolo vuoto). Si guarda la zona, non l'id della persona: in un pasto lungo il tracker può cambiarlo;
- cibo nuovo (coordinatore, 09/12): rispetto alla foto del tavolo vuoto, presa quando nessuno è a tavola da almeno
  60 s, al massimo ogni 10 minuti. Un piatto o un cibo del rilevatore pre-allenato (ciotola, pizza, ...) conta se sul
  tavolo vuoto lì non c'era; il cibo del modello del piatto conta solo nei pixel che sul tavolo vuoto non erano cibo
  (la fruttiera sempre sul tavolo non è un pasto). Senza la foto del tavolo vuoto (appena acceso con qualcuno già a
  tavola) nessun cibo è nuovo: conta solo il cibo che scende;
- cibi: i cibi nuovi che il rilevatore pre-allenato riconosce nella zona (poi: il modello visione+linguaggio sulla
  foto del piatto, che è la foto di prova, D14);
- quanto ha mangiato: il modello allenato di segmentazione del cibo (25/11) dà la parte del piatto coperta di cibo.
  Gira solo all'inizio del pasto (appena a tavola si vede cibo nuovo; senza cibo nuovo dal primo boccone, su tutto il
  cibo del tavolo) e alla fine (appena la persona si alza); la percentuale mangiata diventa una delle tre categorie
  del contratto. Senza pesi del modello: non misurato. Le persone
  coprono il piatto solo con braccia, busto e testa (dai punti della posa), non con tutto il box: seduta dietro il
  tavolo il suo box copre quasi tutto il tavolo (coordinatore, 09/12).
"""

from dataclasses import dataclass
import datetime
import statistics
import uuid

import cv2
import numpy as np

from contratti.configurazione import TelecameraLocale, Zona
from contratti.eventi import EventoPasto, Fonte, ValoriPasto

from casa.aspetto_zona import AreaZona
from casa.farmaco import FATTORE_ZONA_PORTAPILLOLE
from casa.ferme import sovrapposizione
from casa.percezione import CIBI_COCO, Osservazione, Persona, foto_prova
from casa.scheletro import (ANCA_DX, ANCA_SX, GOMITO_DX, GOMITO_SX, NASO, POLSO_DX, POLSO_SX, SECONDI_BUCO_DEL_GESTO,
                            SPALLA_DX, SPALLA_SX, gesto_dopo, mani, mano_alla_bocca, misura, punto)
from casa.zone import dentro_zona, zona_allargata, zone_del_tipo

CLASSI_PIATTO = ("bowl",) + CIBI_COCO
SECONDI_MINIMI_PASTO = 120.0
SECONDI_FINE_PASTO = 60.0          # nessuno a tavola da tanto: pasto finito
# un boccone con l'unica mano sul tavolo: la mano torna in pochi secondi, la persona resta a tavola
SECONDI_A_TAVOLA_SENZA_PUNTI = 10.0
# Gesti (coordinatore, 09/12: "il pasto si apre dopo N gesti in M minuti"). Shen e altri (IEEE JBHI 2017, Clemson
# Cafeteria, 271 persone): 14,7 ± 5,6 s tra un boccone e l'altro in mensa, 19,1 ± 6,4 s in laboratorio. Il più lento
# plausibile (19,1 + 2 × 6,4 = 32 s) fa quasi 2 bocconi al minuto; la regola del gesto ne prende il 79% su Charades
# (BENCHMARKS.md): circa 1,5 al minuto, 4,5 in 3 minuti. Con 3 in 3 minuti un pasto lento si apre nella prima finestra
# 8 volte su 10 (Poisson) e quasi sempre entro 6 minuti. Chiedere di più non serve: su Charades, a tavola senza
# mangiare, la regola vede 3,3 gesti al minuto e mangiando 5,7 (BENCHMARKS.md). I gesti dicono che la mano va alla
# bocca; che è un pasto lo dice il cibo nuovo.
GESTI_PER_APRIRE = 3
SECONDI_PER_APRIRE = 180.0
SECONDI_TAVOLO_VUOTO = 60.0        # nessuno a tavola da tanto: si fotografa il tavolo vuoto
SECONDI_TRA_FOTO_DEL_VUOTO = 600.0  # al massimo una foto del tavolo vuoto ogni 10 minuti (il modello costa)
# lo stesso oggetto del tavolo vuoto: box sovrapposti almeno per metà (IoU 0,5, il criterio di PASCAL VOC)
SOVRAPPOSIZIONE_STESSO_OGGETTO = 0.5
# Braccia: linee spalla-gomito-polso-dita spesse 0,4 larghezze di spalle (un braccio con la manica è largo circa un
# quarto delle spalle; il resto è margine per la posata e l'errore della posa). Le dita arrivano a 0,74 avambracci
# oltre il polso (Drillis e Contini, 1966: mano 0,108 e avambraccio 0,146 dell'altezza). Testa: un cerchio sul naso
# di raggio mezza larghezza di spalle.
SPESSORE_BRACCIO = 0.4
FRAZIONE_AVAMBRACCIO_DITA = 0.74
RAGGIO_TESTA = 0.5
MISURE_PER_PIATTO = 3              # misure del piatto all'inizio e alla fine (mediana)
SECONDI_TRA_MISURE = 2.0           # tra due misure dello stesso momento del pasto
SECONDI_TRA_MISURE_SENZA_CIBO = 10.0  # a tavola ma il cibo non c'è ancora: si riguarda di rado (il modello costa)
COPERTURA_MINIMA = 0.02            # meno cibo di così: non c'è cibo
PIXEL_MINIMI_VISIBILI = 100        # meno pixel del piatto visibili di così (persone davanti): non si misura
CONFIDENZA_CIBO = 0.25
LATO_MODELLO_CIBO = 640
# Confidenza dalle prove (coordinatore, 09/12), come il farmaco: pesi scelti a priori e MAI dalla prova a casa. Non
# c'è un video pubblico di pasti interi ripresi da una telecamera fissa per tararli (BENCHMARKS.md, "Meals").
CONFIDENZA_PASTO = 0.5           # il minimo per l'evento: 3 bocconi in 3 minuti, 2 minuti a tavola, cibo nuovo
PIU_CIBO_DEL_RILEVATORE = 0.2    # il piatto o il cibo nuovo l'ha visto anche il rilevatore, non solo il modello
PIU_CIBO_SCESO = 0.3             # il cibo nel piatto è sceso almeno di un terzo (categoria meta o tutto)
# la percentuale del piatto non è abbastanza precisa per un numero: tre categorie (Marco, 25/11, API.md)
SOGLIA_META = 35.0
SOGLIA_TUTTO = 75.0


class ModelloPiatto:
    """Segmentazione allenata del cibo (classe unica "cibo") sul ritaglio del tavolo o del piatto."""

    def __init__(self, percorso: str):
        from ultralytics import YOLO  # lento da importare: solo quando serve davvero

        self.modello = YOLO(percorso, task="segment")

    def __deepcopy__(self, memo: dict) -> "ModelloPiatto":
        # il modello non è stato: le copie per tornare indietro di un secondo (principale.py) lo condividono
        return self

    def maschera_cibo(self, ritaglio: np.ndarray) -> np.ndarray:
        """True nei pixel del ritaglio coperti di cibo."""
        # retina_masks: maschere grandi come il ritaglio, non come l'immagine ridotta del modello
        risultato = self.modello.predict(ritaglio, conf=CONFIDENZA_CIBO, imgsz=LATO_MODELLO_CIBO, device="cpu",
                                         retina_masks=True, verbose=False)[0]
        maschera = np.zeros(ritaglio.shape[:2], bool)
        if risultato.masks is None:
            return maschera
        for una_maschera in risultato.masks.data.cpu().numpy():
            maschera = maschera | (una_maschera > 0.5)
        return maschera


def quanto_mangiato(percentuale: float) -> str:
    """Categoria del contratto: sotto il 35% meno_di_meta, dal 35 al 75% meta, oltre il 75% tutto."""
    if percentuale < SOGLIA_META:
        return "meno_di_meta"
    if percentuale <= SOGLIA_TUTTO:
        return "meta"
    return "tutto"


@dataclass
class Scena:
    """Un fotogramma del tavolo con quello che copre o delimita il piatto."""

    immagine: np.ndarray
    persone: list
    box_piatti: list


@dataclass
class TavoloVuoto:
    """Il tavolo senza pasto: i cibi che ci vede il rilevatore e i pixel di cibo del modello del piatto."""

    ora: datetime.datetime
    box_cibi: list
    cibo: np.ndarray | None            # nel riquadro della zona; None senza il modello del piatto


@dataclass
class Tavolo:
    """Lo stato di una zona tavolo."""

    zona: Zona
    area: AreaZona
    vuoto: TavoloVuoto | None
    ultima_persona: datetime.datetime  # l'ultima volta che qualcuno era a tavola (all'inizio: il primo fotogramma)
    viste: dict                        # id traccia → ultima volta a tavola
    gesti: dict                        # id traccia → Gesto


@dataclass
class Pasto:
    zona_id: str
    inizio: datetime.datetime          # seduta a tavola
    aperto: datetime.datetime | None   # primo gesto della finestra che ha aperto il pasto: l'inizio del pasto
    gesti: list                        # inizio di ogni mano alla bocca a tavola
    ultima_a_tavola: datetime.datetime
    prima: list                        # coperture del cibo nuovo all'inizio, appena a tavola si vede cibo
    dopo: list                         # coperture del cibo nuovo appena la persona si alza
    tutto_prima: list                  # coperture di tutto il cibo dal primo boccone, senza cibo nuovo
    tutto_dopo: list                   # coperture di tutto il cibo appena la persona si alza
    ultima_misura: datetime.datetime | None
    ultima_scena: Scena | None         # l'ultimo momento a tavola: la fine, se il piatto sparisce o il video finisce
    cibi: list
    piatto_visto: bool                 # cibo nuovo visto dal rilevatore o dal modello del piatto
    dal_rilevatore: bool               # cibo nuovo visto dal rilevatore
    immagine: np.ndarray


def area_del_box(box: np.ndarray) -> float:
    return max(float(box[2] - box[0]), 0.0) * max(float(box[3] - box[1]), 0.0)


def area_in_comune(box_a: np.ndarray, box_b: np.ndarray) -> float:
    x1 = max(float(box_a[0]), float(box_b[0]))
    y1 = max(float(box_a[1]), float(box_b[1]))
    x2 = min(float(box_a[2]), float(box_b[2]))
    y2 = min(float(box_a[3]), float(box_b[3]))
    return area_del_box(np.array([x1, y1, x2, y2]))


def punto_a_tavola(persona: Persona, zona: Zona, portapillole: list, larghezza: int, altezza: int) -> bool:
    """Il punto di una mano o un'anca è dentro la zona tavolo e fuori dalle zone portapillole (già allargate)."""
    punti = mani(persona)
    for indice in (ANCA_SX, ANCA_DX):
        anca = punto(persona, indice)
        if anca is not None:
            punti.append(anca)
    for un_punto in punti:
        x = float(un_punto[0])
        y = float(un_punto[1])
        if not dentro_zona(x, y, zona, larghezza, altezza):
            continue
        alle_pillole = False
        for zona_pillole in portapillole:
            if dentro_zona(x, y, zona_pillole, larghezza, altezza):
                alle_pillole = True
        if not alle_pillole:
            return True
    return False


def cibi_sul_tavolo(osservazione: Osservazione, zona: Zona) -> list:
    """Piatti e cibi del rilevatore con il centro dentro la zona."""
    altezza = osservazione.immagine.shape[0]
    larghezza = osservazione.immagine.shape[1]
    cibi = []
    for oggetto in osservazione.oggetti:
        centro_x = float(oggetto.box[0] + oggetto.box[2]) / 2
        centro_y = float(oggetto.box[1] + oggetto.box[3]) / 2
        if oggetto.classe in CLASSI_PIATTO and dentro_zona(centro_x, centro_y, zona, larghezza, altezza):
            cibi.append(oggetto)
    return cibi


def braccio(persona: Persona, spalla: int, gomito: int, polso: int) -> list | None:
    """Spalla, gomito, polso e punta delle dita in pixel; None se la posa non vede uno dei tre punti."""
    punto_spalla = punto(persona, spalla)
    punto_gomito = punto(persona, gomito)
    punto_polso = punto(persona, polso)
    if punto_spalla is None or punto_gomito is None or punto_polso is None:
        return None
    dita = punto_polso + FRAZIONE_AVAMBRACCIO_DITA * (punto_polso - punto_gomito)
    return [punto_spalla, punto_gomito, punto_polso, dita]


def coperti_dalle_persone(area: AreaZona, persone: list) -> np.ndarray:
    """Pixel del riquadro della zona coperti da braccia, busto e testa. Chi non ha spalle, gomiti e polsi visti copre
    tutto il suo box: la sua mano potrebbe essere sul piatto."""
    disegno = np.zeros(area.maschera.shape, np.uint8)
    origine = np.array([area.x1, area.y1], np.float32)
    box_interi = []
    for persona in persone:
        sinistro = braccio(persona, SPALLA_SX, GOMITO_SX, POLSO_SX)
        destro = braccio(persona, SPALLA_DX, GOMITO_DX, POLSO_DX)
        if sinistro is None or destro is None:
            box_interi.append(persona.box)
            continue
        scala = misura(persona)
        spessore = max(int(round(SPESSORE_BRACCIO * scala)), 1)
        for punti_braccio in (sinistro, destro):
            linea = np.round(np.stack(punti_braccio) - origine).astype(np.int32)
            cv2.polylines(disegno, [linea], False, 1, spessore)
        # busto: spalle e anche; senza anche (coperte dal tavolo) fino al fondo del box
        anca_sx = punto(persona, ANCA_SX)
        anca_dx = punto(persona, ANCA_DX)
        if anca_sx is None or anca_dx is None:
            fondo = float(persona.box[3])
            anca_sx = np.array([sinistro[0][0], fondo], np.float32)
            anca_dx = np.array([destro[0][0], fondo], np.float32)
        busto = np.stack([sinistro[0], destro[0], anca_dx, anca_sx]) - origine
        cv2.fillPoly(disegno, [np.round(busto).astype(np.int32)], 1)
        naso = punto(persona, NASO)
        if naso is not None:
            centro = np.round(naso - origine).astype(np.int32)
            cv2.circle(disegno, (int(centro[0]), int(centro[1])), int(round(RAGGIO_TESTA * scala)), 1, -1)
    return disegno.astype(bool) | area.dentro_i_box(box_interi)


def copertura_cibo(area: AreaZona, scena: Scena, modello: ModelloPiatto, vuoto: TavoloVuoto | None) -> tuple:
    """(cibo nuovo, tutto il cibo). Cibo nuovo: parte dei pixel visibili della zona (o dei piatti nuovi, se il
    rilevatore li vede) coperta di cibo, senza il cibo del tavolo vuoto; None senza la sua foto. Tutto il cibo: i pixel
    di cibo visibili, in parte della zona intera (il piatto che c'era già il rilevatore lo vede a tratti, e così una
    persona davanti al cibo lo fa sembrare meno, mai di più). Visibili: non coperti dalle persone; None se sono
    troppo pochi."""
    visibili_tutti = area.maschera & ~coperti_dalle_persone(area, scena.persone)
    cibo = modello.maschera_cibo(area.ritaglio(scena.immagine))
    tutto = None
    if int(visibili_tutti.sum()) >= PIXEL_MINIMI_VISIBILI:
        tutto = int((cibo & visibili_tutti).sum()) / int(area.maschera.sum())
    if vuoto is None:
        return None, tutto
    visibili = visibili_tutti
    if len(scena.box_piatti) > 0:
        visibili = visibili & area.dentro_i_box(scena.box_piatti)
    if vuoto.cibo is not None:
        visibili = visibili & ~vuoto.cibo  # la fruttiera di sempre non è il pasto
    quanti_visibili = int(visibili.sum())
    if quanti_visibili < PIXEL_MINIMI_VISIBILI:
        return None, tutto
    return int((cibo & visibili).sum()) / quanti_visibili, tutto


def e_ora_di_misurare(pasto: Pasto, ora: datetime.datetime, secondi_tra_misure: float) -> bool:
    if pasto.ultima_misura is None:
        return True
    return (ora - pasto.ultima_misura).total_seconds() >= secondi_tra_misure


class AnalizzatorePasto:
    usa_oggetti = True

    def __init__(self, telecamera: TelecameraLocale, modello_piatto: ModelloPiatto | None = None):
        self.telecamera_id = telecamera.id
        self.stanza = telecamera.stanza
        self.modello_piatto = modello_piatto
        self.zone_tavolo = zone_del_tipo(telecamera, "tavolo")
        self.portapillole = []
        for zona in zone_del_tipo(telecamera, "portapillole"):
            self.portapillole.append(zona_allargata(zona, FATTORE_ZONA_PORTAPILLOLE))
        self.tavoli = {}            # id zona → Tavolo (al primo fotogramma)
        self.pasti = {}             # id zona → Pasto in corso

    def elabora(self, osservazione: Osservazione) -> list[EventoPasto]:
        eventi = []
        for zona in self.zone_tavolo:
            evento = self.elabora_tavolo(zona, osservazione)
            if evento is not None:
                eventi.append(evento)
        return eventi

    def misura(self, tavolo: Tavolo, scena: Scena) -> tuple:
        """(cibo nuovo, tutto il cibo) come copertura_cibo; (None, None) senza il modello del piatto."""
        if self.modello_piatto is None:
            return None, None
        return copertura_cibo(tavolo.area, scena, self.modello_piatto, tavolo.vuoto)

    def persone_a_tavola(self, tavolo: Tavolo, osservazione: Osservazione) -> list:
        """Le persone a tavola adesso o da meno di SECONDI_A_TAVOLA_SENZA_PUNTI."""
        ora = osservazione.ora
        altezza = osservazione.immagine.shape[0]
        larghezza = osservazione.immagine.shape[1]
        for persona in osservazione.persone:
            if punto_a_tavola(persona, tavolo.zona, self.portapillole, larghezza, altezza):
                tavolo.viste[persona.id_traccia] = ora
        vecchie = []
        for id_traccia in tavolo.viste:
            if (ora - tavolo.viste[id_traccia]).total_seconds() > SECONDI_A_TAVOLA_SENZA_PUNTI:
                vecchie.append(id_traccia)
        for id_traccia in vecchie:
            del tavolo.viste[id_traccia]
            if id_traccia in tavolo.gesti:
                del tavolo.gesti[id_traccia]
        a_tavola = []
        for persona in osservazione.persone:
            if persona.id_traccia in tavolo.viste:
                a_tavola.append(persona)
        return a_tavola

    def cibi_nuovi(self, tavolo: Tavolo, osservazione: Osservazione) -> list:
        """I piatti e i cibi del rilevatore che sul tavolo vuoto non c'erano; nessuno senza la foto del vuoto."""
        nuovi = []
        if tavolo.vuoto is None:
            return nuovi
        for oggetto in cibi_sul_tavolo(osservazione, tavolo.zona):
            gia_li = False
            for box in tavolo.vuoto.box_cibi:
                if sovrapposizione(oggetto.box, box) >= SOVRAPPOSIZIONE_STESSO_OGGETTO:
                    gia_li = True
            if not gia_li:
                nuovi.append(oggetto)
        return nuovi

    def fotografa_il_vuoto(self, tavolo: Tavolo, osservazione: Osservazione) -> None:
        """La foto del tavolo vuoto: nessuno a tavola da SECONDI_TAVOLO_VUOTO, nessuno davanti, al massimo ogni
        SECONDI_TRA_FOTO_DEL_VUOTO."""
        ora = osservazione.ora
        if (ora - tavolo.ultima_persona).total_seconds() < SECONDI_TAVOLO_VUOTO:
            return
        if tavolo.vuoto is not None and (ora - tavolo.vuoto.ora).total_seconds() < SECONDI_TRA_FOTO_DEL_VUOTO:
            return
        riquadro = np.array([tavolo.area.x1, tavolo.area.y1, tavolo.area.x2, tavolo.area.y2], np.float32)
        for persona in osservazione.persone:
            if area_in_comune(persona.box, riquadro) > 0:
                return  # qualcuno passa davanti al tavolo: coprirebbe quello che c'è sopra
        box_cibi = []
        for oggetto in cibi_sul_tavolo(osservazione, tavolo.zona):
            box_cibi.append(oggetto.box)
        cibo = None
        if self.modello_piatto is not None:
            cibo = self.modello_piatto.maschera_cibo(tavolo.area.ritaglio(osservazione.immagine))
        tavolo.vuoto = TavoloVuoto(ora, box_cibi, cibo)

    def conta_i_gesti(self, tavolo: Tavolo, pasto: Pasto, persona: Persona, ora: datetime.datetime) -> None:
        """Mano alla bocca come in bevuta; il pasto si apre con GESTI_PER_APRIRE gesti in SECONDI_PER_APRIRE."""
        prima = None
        if persona.id_traccia in tavolo.gesti:
            prima = tavolo.gesti[persona.id_traccia]
        gesto = gesto_dopo(prima, mano_alla_bocca(persona), ora, SECONDI_BUCO_DEL_GESTO)
        if gesto is None:
            return
        tavolo.gesti[persona.id_traccia] = gesto
        if gesto.confermato or not gesto.abbastanza_lungo():
            return
        gesto.confermato = True  # contato una volta sola
        pasto.gesti.append(gesto.inizio)
        if pasto.aperto is not None:
            return
        nella_finestra = []
        for inizio in pasto.gesti:
            if (gesto.inizio - inizio).total_seconds() <= SECONDI_PER_APRIRE:
                nella_finestra.append(inizio)
        if len(nella_finestra) >= GESTI_PER_APRIRE:
            pasto.aperto = min(nella_finestra)

    def elabora_tavolo(self, zona: Zona, osservazione: Osservazione) -> EventoPasto | None:
        ora = osservazione.ora
        immagine = osservazione.immagine
        if zona.id not in self.tavoli:
            self.tavoli[zona.id] = Tavolo(zona, AreaZona(zona, immagine), None, ora, {}, {})
        tavolo = self.tavoli[zona.id]
        a_tavola = self.persone_a_tavola(tavolo, osservazione)
        cibi = self.cibi_nuovi(tavolo, osservazione)
        box_piatti = []
        for oggetto in cibi:
            if oggetto.classe == "bowl":
                box_piatti.append(oggetto.box)
        scena = Scena(immagine, osservazione.persone, box_piatti)

        pasto = self.pasti.get(zona.id)
        if len(a_tavola) > 0:
            tavolo.ultima_persona = ora
            if pasto is None:
                pasto = Pasto(zona.id, ora, None, [], ora, [], [], [], [], None, None, [], False, False, immagine)
                self.pasti[zona.id] = pasto
            pasto.ultima_a_tavola = ora
            pasto.ultima_scena = scena
            # si è rimessa a tavola: il "dopo" ricomincia quando si alza
            pasto.dopo = []
            pasto.tutto_dopo = []
            for persona in a_tavola:
                self.conta_i_gesti(tavolo, pasto, persona, ora)
            for oggetto in cibi:
                pasto.piatto_visto = True
                pasto.dal_rilevatore = True
                if oggetto.classe in CIBI_COCO and oggetto.classe not in pasto.cibi:
                    pasto.cibi.append(oggetto.classe)
            # inizio del pasto: si riguarda finché si vede cibo nuovo, poi qualche misura ravvicinata. Senza cibo
            # nuovo, dal primo boccone, qualche misura di tutto il cibo del tavolo
            manca_nuovo = tavolo.vuoto is not None and len(pasto.prima) < MISURE_PER_PIATTO
            manca_tutto = not pasto.piatto_visto and len(pasto.gesti) > 0
            manca_tutto = manca_tutto and len(pasto.tutto_prima) < MISURE_PER_PIATTO
            attesa = SECONDI_TRA_MISURE_SENZA_CIBO
            if len(pasto.prima) > 0 or manca_tutto:
                attesa = SECONDI_TRA_MISURE
            if (manca_nuovo or manca_tutto) and e_ora_di_misurare(pasto, ora, attesa):
                nuovo, tutto = self.misura(tavolo, scena)
                pasto.ultima_misura = ora
                if manca_nuovo and nuovo is not None and nuovo >= COPERTURA_MINIMA:
                    pasto.prima.append(nuovo)
                    pasto.piatto_visto = True  # il cibo lo vede il modello anche se il rilevatore COCO no
                if manca_tutto and tutto is not None and tutto >= COPERTURA_MINIMA:
                    pasto.tutto_prima.append(tutto)
            return None

        if pasto is None:
            self.fotografa_il_vuoto(tavolo, osservazione)
            return None
        # fine del pasto: qualche misura appena la persona si è alzata
        mancano = len(pasto.dopo) < MISURE_PER_PIATTO and len(pasto.tutto_dopo) < MISURE_PER_PIATTO
        if mancano and e_ora_di_misurare(pasto, ora, SECONDI_TRA_MISURE):
            nuovo, tutto = self.misura(tavolo, scena)
            pasto.ultima_misura = ora
            if nuovo is not None:
                pasto.dopo.append(nuovo)
            if tutto is not None:
                pasto.tutto_dopo.append(tutto)
        if (ora - pasto.ultima_a_tavola).total_seconds() < SECONDI_FINE_PASTO:
            return None
        self.pasti.pop(zona.id)
        return self.evento_se_pasto(pasto)

    def stato_per_il_diario(self) -> dict:
        """Lo stato in breve per la modalità prova (diagnostica.py)."""
        foto_del_vuoto = {}
        for id_zona in self.tavoli:
            vuoto = self.tavoli[id_zona].vuoto
            if vuoto is not None:
                foto_del_vuoto[id_zona] = vuoto.ora
        return {"pasti": self.pasti, "foto_del_tavolo_vuoto": foto_del_vuoto}

    def fine(self) -> list[EventoPasto]:
        eventi = []
        for id_zona in self.pasti:
            evento = self.evento_se_pasto(self.pasti[id_zona])
            if evento is not None:
                eventi.append(evento)
        self.pasti = {}
        return eventi

    def in_corso(self) -> bool:
        """Un pasto aperto finisce dopo SECONDI_FINE_PASTO senza nessuno a tavola, con le misure del piatto appena la
        persona si alza: con la stanza ferma il tempo deve passare lo stesso."""
        return len(self.pasti) > 0

    def calo(self, pasto: Pasto, prima: list, dopo: list, di_tutto: bool) -> float | None:
        """Quanto cibo è sceso, in percentuale, dall'inizio alla fine: la fine è dopo che si è alzata; se lì il piatto
        non si vede più (portato via con sé) o il video finisce a tavola, l'ultimo momento a tavola. di_tutto: tutto il
        cibo, non solo quello nuovo."""
        cibo_dopo = None
        if len(dopo) > 0:
            cibo_dopo = statistics.median(dopo)
        if (cibo_dopo is None or cibo_dopo < COPERTURA_MINIMA) and pasto.ultima_scena is not None:
            nuovo, tutto = self.misura(self.tavoli[pasto.zona_id], pasto.ultima_scena)
            a_tavola = nuovo
            if di_tutto:
                a_tavola = tutto
            if a_tavola is not None:
                cibo_dopo = a_tavola
        if cibo_dopo is None:
            return None
        cibo_prima = statistics.median(prima)
        return (cibo_prima - cibo_dopo) / cibo_prima * 100

    def evento_se_pasto(self, pasto: Pasto) -> EventoPasto | None:
        if pasto.aperto is None:
            return None  # seduta senza mangiare: non è un pasto
        durata = (pasto.ultima_a_tavola - pasto.aperto).total_seconds()
        if durata < SECONDI_MINIMI_PASTO:
            return None  # troppo poco per un pasto
        percentuale = None
        if pasto.piatto_visto:
            if len(pasto.prima) > 0:
                percentuale = self.calo(pasto, pasto.prima, pasto.dopo, False)
        else:
            # niente cibo nuovo: è un pasto se il cibo che c'era già è sceso almeno quanto "meta" (Marco, 09/12)
            if len(pasto.tutto_prima) > 0:
                percentuale = self.calo(pasto, pasto.tutto_prima, pasto.tutto_dopo, True)
            if percentuale is None or percentuale < SOGLIA_META:
                return None  # seduta senza cibo nuovo e senza cibo che scende: non è un pasto
        confidenza = CONFIDENZA_PASTO
        if pasto.dal_rilevatore:
            confidenza = confidenza + PIU_CIBO_DEL_RILEVATORE
        categoria = None
        if percentuale is not None:
            categoria = quanto_mangiato(percentuale)
            if categoria != "meno_di_meta":
                confidenza = confidenza + PIU_CIBO_SCESO
        else:
            print("camera " + self.telecamera_id + ": meal seen, how much was eaten not measured")
        fonte = Fonte(telecamera_id=self.telecamera_id, analizzatore="pasto", confidenza=confidenza)
        return EventoPasto(
            id=str(uuid.uuid4()),
            tipo="pasto",
            inizio=pasto.aperto,
            fine=pasto.ultima_a_tavola,
            stanza=self.stanza,
            confidenza=confidenza,
            fonti=[fonte],
            foto_prova=foto_prova(pasto.immagine),
            valori=ValoriPasto(cibi=pasto.cibi, quanto_mangiato=categoria),
        )
