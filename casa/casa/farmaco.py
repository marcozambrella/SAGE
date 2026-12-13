"""Analizzatore farmaco (D15), rete ibrida (Marco, 24/11). Tre parti separate, ognuna sostituibile dal suo modello:
1. presa: la mano prende il farmaco dal portapillole. PROVVISORIO: il punto della mano (scheletro.py: il polso più
   0,4 volte l'avambraccio) o un punto delle dita (dal polso per la lunghezza della mano) dentro la zona
   "portapillole" allargata di 1,5 volte (coordinatore, 09/12: con la mano sul portapillole il polso può restare
   fuori dalla zona), e la mano ci resta almeno 1 s (seconda prova a casa, 09/12: con il piatto accanto al
   portapillole la mano che va al piatto ci passa sopra per un fotogramma); il portapillole è aperto se la zona
   cambia aspetto (aspetto_zona.py). Il rilevatore allenato farmaci_det (25/11: pillola, blister, scatola_farmaco,
   portapillole, scomparto) gira solo quando una mano è vicino alla zona.
2. gesto: la mano porta la pillola alla bocca entro 2 minuti. È la regola dei gesti (scheletro.py, Marco 25/11): un
   polso vicino al naso per almeno 1 s. Qui resta il polso e non il punto della mano: la soglia è tarata sui polsi
   (tara_gesti.py su Charades). Durante la presa farmaci_det guarda anche il riquadro intorno al naso. farmaci_det non
   è più obbligatorio (coordinatore, 09/12): una pillola, un blister o una scatola vista vicino alla mano o alla testa,
   da 2 s prima a 2 s dopo il gesto, alza solo la confidenza. Un contenitore alla bocca senza un farmaco visto alla
   testa è una bevuta, non la pillola.
3. riconoscimento: quale farmaco, confrontando i ritagli con le foto di scatola/blister (riconoscimento_farmaci.py,
   CLIP congelato). I ritagli sono i box di scatola e blister di farmaci_det; senza, i ritagli intorno alla mano.
Dopo il gesto l'evento aspetta fino a 90 s una bevuta della stessa persona (Marco, 08/12: la pillola si prende quasi
sempre con l'acqua; coordinatore, 09/12): se beve, bevuta_dopo e più confidenza. Il rilevatore di oggetti gira sempre
(Marco, 11/12: niente più zona del portapillole da disegnare, conta il gesto; quella vecchia, se c'è, vale ancora). Se il tracker cambia id, la presa e l'evento
in attesa passano alla traccia nuova più vicina (come eredita_in_piedi in caduta.py). Le prese senza la mano alla
bocca non sono eventi: in modalità prova vanno nel diario (scartati.jsonl).
Pillola senza portapillole (Marco, 10/12: il portapillole è piccolo, si sposta e spesso non c'è; 13/12: decide il
modello dei gesti, casa/gesti.py): una mano alla bocca con il contenitore per meno di metà del gesto, che il modello
chiama "pillola". Aspetta fino a 90 s una bevuta (più confidenza), poi parte comunque. Solo "possibile"
(dal_portapillole False) con una clip di 5 s (25 foto) perché la famiglia confermi: il backend la conta come dose solo
con il sì della famiglia. Senza i pesi del modello niente pillole senza portapillole.
Se la presa è in orario, in ritardo o saltata lo decide il backend. Lo stato è per persona (id del tracker).
"""

from dataclasses import dataclass
import datetime
import uuid

import numpy as np

from contratti.configurazione import TelecameraLocale
from contratti.eventi import EventoFarmaco, Fonte, ValoriFarmaco

from casa import diagnostica
from casa.aspetto_zona import AreaZona, RiferimentoZona
from casa.bevuta import TIPI_DA_CLASSE, alla_bocca
from casa.caduta import box_si_toccano
from casa.gesti import ModelloGesti, misure_del_gesto, scheletri_intorno
from casa.percezione import Oggetto, Osservazione, Persona, foto_prova
from casa.riconoscimento_farmaci import RiconoscitoreFarmaci
from casa.scheletro import (NASO, SECONDI_BUCO_DEL_GESTO, SECONDI_INTORNO_AL_GESTO, Gesto, alza_la_massima, dita,
                            distanza, gesto_dopo, mani, mano_alla_bocca, massime_delle_viste, misura,
                            oggetto_alla_testa, punto, viste_recenti)
from casa.zone import dentro_zona, zona_allargata, zone_del_tipo

SECONDI_DALLA_PRESA_ALLA_BOCCA = 120.0
SECONDI_ATTESA_BEVUTA = 90.0     # l'evento aspetta al massimo tanto una bevuta dopo la pillola (coordinatore, 09/12)
RITAGLI_MASSIMI = 8              # ritagli della mano per il riconoscimento (i primi, con la mano sul farmaco)
LATO_RITAGLIO_SPALLE = 1.0       # lato del ritaglio intorno alla mano, in larghezze di spalle (una scatola ci sta)
LATO_MANO_SPALLE = 0.5           # quadrato intorno alla mano che non conta per dire se il portapillole è aperto
LATO_MINIMO_RITAGLIO = 16
FATTORE_ZONA_PORTAPILLOLE = 1.5  # la presa e il rilevatore: la zona allargata di un quarto per lato
PUNTI_LUNGO_LE_DITA = 4          # punti dal polso alla punta delle dita da provare nella zona
# La mano resta sul portapillole almeno tanto (con buchi della posa fino a SECONDI_BUCO_DEL_GESTO): prendere un
# oggetto piccolo da una vaschetta costa a chi ha più di 60 anni circa 2 s a oggetto, tra andare, prendere, portare
# e lasciare (Purdue Pegboard: 12-14 spinette in 30 s; Desrosiers e altri 1995, Am J Occup Ther 49:2); prenderlo è
# circa la metà. La mano che passa sopra il portapillole per andare al piatto ci resta un fotogramma o due.
SECONDI_MANO_SUL_PORTAPILLOLE = 1.0
CONFIDENZA_FARMACI = 0.5         # agente di allenamento (v3, 25/11); i ritagli sbagliati vanno a CLIP
LATO_MODELLO_FARMACI = 640       # come nell'allenamento
SECONDI_TRA_RILEVAMENTI = 0.2    # il rilevatore costa ~60-80 ms: al massimo 5 volte al secondo anche durante gli eventi
CLASSI_DA_RICONOSCERE = ("scatola_farmaco", "blister")  # le foto caricate nell'app sono di scatole e blister
CLASSI_DEL_GESTO = ("pillola", "blister", "scatola_farmaco")  # l'oggetto vicino alla testa (Marco, 25/11)
CONFIDENZA_FARMACI_TESTA = 0.05  # come i contenitori della bevuta: alla bocca la mano copre il farmaco
LATO_RIQUADRO_TESTA = 0.6        # lato del riquadro intorno al naso, in altezze del box: lo 0,2 della regola + oggetto
MARGINE_RITAGLIO_FARMACO = 0.1   # un po' di bordo intorno al box della scatola
# Confidenza dalle prove viste (coordinatore, 09/12). Pesi scelti a priori, per quanto ogni prova da sola distingue
# una presa vera, e MAI dalla prova a casa: non ci sono dati pubblici di prese di farmaci per tararli. Il totale
# arriva a 1, e l'evento non è mai più sicuro della persona vista dalla posa.
CONFIDENZA_PRESA_E_BOCCA = 0.5   # il minimo per l'evento: la mano sul portapillole e poi alla bocca
PIU_PORTAPILLOLE_APERTO = 0.1
PIU_FARMACO_VISTO = 0.15         # per la confidenza di farmaci_det: una pillola vista a 0,1 alla bocca vale poco
PIU_RICONOSCIUTO = 0.1           # CLIP ha riconosciuto un farmaco del piano dalle foto
PIU_BEVUTA_DOPO = 0.15
# Pillola senza portapillole (Marco, 13/12): il modello dei gesti, "Maybe took a pill" con la clip di conferma
CONFIDENZA_SENZA_PORTAPILLOLE = 0.5
QUOTA_BEVUTA = 0.5               # contenitore alla testa in almeno metà del gesto: è una bevuta (come nell'allenamento)
SECONDI_TRA_SCHELETRI = 0.2      # il modello è allenato a 5 fotogrammi al secondo
SECONDI_STORIA = 15.0            # scheletri e foto tenuti per il gesto e la sua clip
SECONDI_CLIP_PRIMA = 1.5         # la clip (Marco, 13/12: al massimo 5 s) parte poco prima del gesto
SECONDI_CLIP = 5.0
FOTO_CLIP = 25                   # 5 al secondo, che la web app fa scorrere
LATO_FOTO_CLIP = 320


class ModelloFarmaci:
    """Rilevatore allenato farmaci_det sul riquadro della zona portapillole allargata."""

    def __init__(self, percorso: str):
        from ultralytics import YOLO  # lento da importare: solo quando serve davvero

        self.modello = YOLO(percorso, task="detect")

    def __deepcopy__(self, memo: dict) -> "ModelloFarmaci":
        # il modello non è stato: le copie per tornare indietro di un secondo (principale.py) lo condividono
        return self

    def oggetti_delle_classi(self, ritaglio: np.ndarray, x1: int, y1: int, classi_cercate: tuple,
                             confidenza: float) -> list[Oggetto]:
        """Oggetti delle classi cercate nel ritaglio che parte da x1, y1 (box in pixel dell'immagine intera)."""
        risultato = self.modello.predict(ritaglio, conf=confidenza, imgsz=LATO_MODELLO_FARMACI, device="cpu",
                                         verbose=False)[0]
        box_ritaglio = risultato.boxes.xyxy.cpu().numpy()
        classi = risultato.boxes.cls.int().cpu().numpy()
        confidenze = risultato.boxes.conf.cpu().numpy()
        spostamento = np.array([x1, y1, x1, y1], np.float32)
        oggetti = []
        for indice in range(len(box_ritaglio)):
            nome = risultato.names[int(classi[indice])]
            if nome in classi_cercate:
                oggetti.append(Oggetto(nome, box_ritaglio[indice] + spostamento, float(confidenze[indice])))
        return oggetti

    def scatole_e_blister(self, immagine: np.ndarray, area: AreaZona) -> list[Oggetto]:
        """Scatole e blister nel riquadro dell'area."""
        return self.oggetti_delle_classi(area.ritaglio(immagine), area.x1, area.y1, CLASSI_DA_RICONOSCERE,
                                         CONFIDENZA_FARMACI)

    def farmaci_nel_riquadro(self, immagine: np.ndarray, riquadro: np.ndarray) -> list[Oggetto]:
        """Pillole, blister e scatole nel riquadro (x1, y1, x2, y2 in pixel, tagliato ai bordi)."""
        x1 = max(int(riquadro[0]), 0)
        y1 = max(int(riquadro[1]), 0)
        x2 = min(int(riquadro[2]), immagine.shape[1])
        y2 = min(int(riquadro[3]), immagine.shape[0])
        if x2 - x1 < LATO_MINIMO_RITAGLIO or y2 - y1 < LATO_MINIMO_RITAGLIO:
            return []
        return self.oggetti_delle_classi(immagine[y1:y2, x1:x2], x1, y1, CLASSI_DEL_GESTO, CONFIDENZA_FARMACI_TESTA)


@dataclass
class Presa:
    inizio: datetime.datetime
    ultima_mano_nella_zona: datetime.datetime
    portapillole_aperto: bool
    ritagli: list            # intorno alla mano
    immagine: np.ndarray
    confidenza: float        # la più alta della persona vista dalla posa
    ritagli_farmaci: list    # box di scatole e blister del rilevatore farmaci_det
    gesto: Gesto | None                             # polso vicino al naso
    ultima_vista_farmaco: datetime.datetime | None  # ultima volta che farmaci_det ha visto un farmaco alla testa
    viste_vicine: list       # VistaOggetto dei farmaci visti vicino alla persona negli ultimi 2 s
    massime_al_gesto: dict   # classe → confidenza più alta da 2 s prima del gesto a 2 s dopo
    box: np.ndarray          # ultimo box della persona: per passare la presa a una traccia nuova
    arrivo_mano: datetime.datetime  # da quando la mano è sul portapillole senza staccarsi
    mano_ferma: bool         # la mano è rimasta sul portapillole almeno SECONDI_MANO_SUL_PORTAPILLOLE


@dataclass
class PresaInAttesa:
    """La pillola è già andata alla bocca: l'evento aspetta una bevuta fino a SECONDI_ATTESA_BEVUTA."""

    presa: Presa
    id_traccia: int
    ora_bocca: datetime.datetime   # quando il gesto è durato abbastanza: la fine dell'evento
    gesto_bevuta: Gesto | None     # polso vicino al naso dopo la pillola
    ultimo_contenitore: datetime.datetime | None  # ultima volta con un contenitore vicino alla testa
    bevuta_dopo: bool


@dataclass
class GestoLibero:
    """Le mani alla bocca di una persona lontano dal portapillole: un boccone, una bevuta o una pillola senza
    portapillole."""

    gesto: Gesto | None                         # la mano alla bocca adesso (o finita da meno di 2 s)
    immagine_del_gesto: np.ndarray | None       # il primo fotogramma del gesto (foto di prova)
    storia: list                                # (ora, Persona, contenitore alla testa) a 5 al secondo
    candidato: Gesto | None                     # la pillola secondo il modello, che aspetta la bevuta
    immagine_del_candidato: np.ndarray | None
    clip_del_candidato: list                    # le foto della clip (base64)
    confidenza: float                           # la più alta della persona vista dalla posa


def quota_con_contenitore(storia: list, gesto: Gesto) -> float:
    """La quota dei passi della storia dentro il gesto con un contenitore alla testa."""
    nel_gesto = 0
    con_contenitore = 0
    for ora, persona, contenitore in storia:
        if gesto.inizio <= ora <= gesto.ultimo:
            nel_gesto = nel_gesto + 1
            if contenitore:
                con_contenitore = con_contenitore + 1
    if nel_gesto == 0:
        return 0.0
    return con_contenitore / nel_gesto


def quadrato(centro: np.ndarray, lato: float) -> np.ndarray:
    meta = lato / 2
    return np.array([centro[0] - meta, centro[1] - meta, centro[0] + meta, centro[1] + meta], np.float32)


def ritaglio_intorno(immagine: np.ndarray, centro: np.ndarray, lato: float) -> np.ndarray | None:
    box = quadrato(centro, lato)
    x1 = max(int(box[0]), 0)
    y1 = max(int(box[1]), 0)
    x2 = min(int(box[2]), immagine.shape[1])
    y2 = min(int(box[3]), immagine.shape[0])
    if x2 - x1 < LATO_MINIMO_RITAGLIO or y2 - y1 < LATO_MINIMO_RITAGLIO:
        return None
    return immagine[y1:y2, x1:x2].copy()


def ritaglio_del_box(immagine: np.ndarray, box: np.ndarray) -> np.ndarray | None:
    margine_x = MARGINE_RITAGLIO_FARMACO * float(box[2] - box[0])
    margine_y = MARGINE_RITAGLIO_FARMACO * float(box[3] - box[1])
    x1 = max(int(box[0] - margine_x), 0)
    y1 = max(int(box[1] - margine_y), 0)
    x2 = min(int(box[2] + margine_x), immagine.shape[1])
    y2 = min(int(box[3] + margine_y), immagine.shape[0])
    if x2 - x1 < LATO_MINIMO_RITAGLIO or y2 - y1 < LATO_MINIMO_RITAGLIO:
        return None
    return immagine[y1:y2, x1:x2].copy()


def sta_bevendo(persona: Persona, oggetti: list) -> bool:
    for oggetto in oggetti:
        if oggetto.classe in TIPI_DA_CLASSE and alla_bocca(persona, oggetto):
            return True
    return False


def contenitore_alla_testa(persona: Persona, osservazione: Osservazione) -> bool:
    """Un bicchiere, una tazza o una bottiglia vicino al naso, anche visto male (alla bocca la mano lo copre)."""
    for oggetto in osservazione.oggetti + osservazione.contenitori_incerti:
        if oggetto.classe in TIPI_DA_CLASSE and oggetto_alla_testa(persona, oggetto.box):
            return True
    return False


def farmaco_alla_testa_da_poco(presa: Presa, ora: datetime.datetime) -> bool:
    if presa.ultima_vista_farmaco is None:
        return False
    return (ora - presa.ultima_vista_farmaco).total_seconds() <= SECONDI_INTORNO_AL_GESTO


def centro_del_box(box: np.ndarray) -> np.ndarray:
    return (box[0:2] + box[2:4]) / 2


def traccia_vicina(box: np.ndarray, persone: list) -> Persona | None:
    """Tra le persone, quella con il box che tocca `box` e il centro più vicino; None se nessuna lo tocca."""
    vicina = None
    distanza_minima = 0.0
    for persona in persone:
        if not box_si_toccano(box, persona.box):
            continue
        distanza_centri = distanza(centro_del_box(box), centro_del_box(persona.box))
        if vicina is None or distanza_centri < distanza_minima:
            vicina = persona
            distanza_minima = distanza_centri
    return vicina


def confidenza_del_farmaco(presa: Presa, riconosciuto: bool, bevuta_dopo: bool) -> float:
    """Presa e mano alla bocca, più le prove viste (vedi CONFIDENZA_PRESA_E_BOCCA)."""
    confidenza = CONFIDENZA_PRESA_E_BOCCA
    if presa.portapillole_aperto:
        confidenza = confidenza + PIU_PORTAPILLOLE_APERTO
    if len(presa.massime_al_gesto) > 0:
        confidenza = confidenza + PIU_FARMACO_VISTO * max(presa.massime_al_gesto.values())
    if riconosciuto:
        confidenza = confidenza + PIU_RICONOSCIUTO
    if bevuta_dopo:
        confidenza = confidenza + PIU_BEVUTA_DOPO
    return min(confidenza, presa.confidenza)


class AnalizzatoreFarmaco:
    # gli oggetti servono a escludere le bevute e a vedere la bevuta dopo la pillola: senza la zona del portapillole
    # (Marco, 11/12) la pillola si riconosce dal gesto e dalla bevuta, quindi il rilevatore serve sempre
    usa_oggetti = True

    def __init__(self, telecamera: TelecameraLocale, riconoscitore: RiconoscitoreFarmaci | None,
                 modello_farmaci: ModelloFarmaci | None = None, modello_gesti: ModelloGesti | None = None):
        self.telecamera_id = telecamera.id
        self.stanza = telecamera.stanza
        self.riconoscitore = riconoscitore
        self.modello_farmaci = modello_farmaci
        self.portapillole = zone_del_tipo(telecamera, "portapillole")
        self.riferimenti = {}  # id zona → RiferimentoZona ("portapillole chiuso")
        self.vicino_al_portapillole = []  # zone allargate
        for zona in self.portapillole:
            self.riferimenti[zona.id] = RiferimentoZona(zona)
            self.vicino_al_portapillole.append(zona_allargata(zona, FATTORE_ZONA_PORTAPILLOLE))
        self.ultimo_rilevamento = None
        self.prese = {}          # id traccia → Presa in corso
        self.in_attesa = []      # PresaInAttesa
        self.ultime_tracce = set()  # id delle persone del fotogramma prima
        self.gesti_liberi = {}   # id traccia → GestoLibero
        self.modello_gesti = modello_gesti
        self.foto_recenti = []   # (ora, foto base64) a 5 al secondo, per la clip di conferma

    def e_ora_di_rilevare(self, ora: datetime.datetime) -> bool:
        if self.ultimo_rilevamento is None:
            return True
        return (ora - self.ultimo_rilevamento).total_seconds() >= SECONDI_TRA_RILEVAMENTI

    def mano_vicino_alla_zona(self, persona: Persona, zona, larghezza: int, altezza: int) -> np.ndarray | None:
        for mano in mani(persona):
            if dentro_zona(float(mano[0]), float(mano[1]), zona, larghezza, altezza):
                return mano
        for polso, punta in dita(persona):
            for passo in range(1, PUNTI_LUNGO_LE_DITA + 1):
                punto_dita = polso + (punta - polso) * passo / PUNTI_LUNGO_LE_DITA
                if dentro_zona(float(punto_dita[0]), float(punto_dita[1]), zona, larghezza, altezza):
                    return punto_dita
        return None

    def mano_sul_portapillole(self, persona: Persona, larghezza: int, altezza: int) -> np.ndarray | None:
        """Il punto della mano dentro una zona portapillole allargata, o None."""
        for zona in self.vicino_al_portapillole:
            mano = self.mano_vicino_alla_zona(persona, zona, larghezza, altezza)
            if mano is not None:
                return mano
        return None

    def rileva_farmaci(self, presa: Presa, persona: Persona, immagine: np.ndarray,
                       ora: datetime.datetime) -> list[Oggetto]:
        """Il rilevatore farmaci_det sulle zone portapillole (allargate) a cui una mano della persona è vicina."""
        trovati = []
        if len(presa.ritagli_farmaci) >= RITAGLI_MASSIMI:
            return trovati
        if not self.e_ora_di_rilevare(ora):
            return trovati
        altezza = immagine.shape[0]
        larghezza = immagine.shape[1]
        for zona in self.vicino_al_portapillole:
            if self.mano_vicino_alla_zona(persona, zona, larghezza, altezza) is None:
                continue
            self.ultimo_rilevamento = ora
            for oggetto in self.modello_farmaci.scatole_e_blister(immagine, AreaZona(zona, immagine)):
                trovati.append(oggetto)
                ritaglio = ritaglio_del_box(immagine, oggetto.box)
                if ritaglio is not None and len(presa.ritagli_farmaci) < RITAGLI_MASSIMI:
                    presa.ritagli_farmaci.append(ritaglio)
        return trovati

    def farmaci_intorno_alla_testa(self, persona: Persona, immagine: np.ndarray,
                                   ora: datetime.datetime) -> list[Oggetto]:
        """farmaci_det sul riquadro intorno al naso: pillole, blister e scatole lì intorno."""
        naso = punto(persona, NASO)
        if naso is None or not self.e_ora_di_rilevare(ora):
            return []
        self.ultimo_rilevamento = ora
        lato = LATO_RIQUADRO_TESTA * float(persona.box[3] - persona.box[1])
        return self.modello_farmaci.farmaci_nel_riquadro(immagine, quadrato(naso, lato))

    def portapillole_aperto(self, immagine: np.ndarray, persone: list) -> bool:
        """Una zona portapillole ha cambiato aspetto (senza contare i pixel intorno alle mani)?"""
        quadrati_mani = []
        for persona in persone:
            for mano in mani(persona):
                quadrati_mani.append(quadrato(mano, LATO_MANO_SPALLE * misura(persona)))
        for zona in self.portapillole:
            if self.riferimenti[zona.id].cambiata(immagine, quadrati_mani):
                return True
        return False

    def passa_alle_tracce_nuove(self, osservazione: Osservazione) -> None:
        """Se il tracker cambia id (la mano che va dal portapillole alla bocca cambia di colpo la sagoma), la presa e
        l'evento in attesa di una traccia sparita passano alla traccia nuova più vicina che tocca il suo ultimo box."""
        presenti = set()
        nuove = []
        for persona in osservazione.persone:
            presenti.add(persona.id_traccia)
            if persona.id_traccia not in self.ultime_tracce and persona.id_traccia not in self.prese:
                nuove.append(persona)
        sparite = []
        for id_traccia in self.prese:
            if id_traccia not in presenti:
                sparite.append(id_traccia)
        for id_traccia in sparite:
            vicina = traccia_vicina(self.prese[id_traccia].box, nuove)
            if vicina is not None:
                self.prese[vicina.id_traccia] = self.prese.pop(id_traccia)
                nuove.remove(vicina)
        for attesa in self.in_attesa:
            if attesa.id_traccia in presenti:
                continue
            vicina = traccia_vicina(attesa.presa.box, nuove)
            if vicina is not None:
                attesa.id_traccia = vicina.id_traccia
                nuove.remove(vicina)
        self.ultime_tracce = presenti

    def guarda_la_bevuta(self, attesa: PresaInAttesa, persona: Persona, osservazione: Osservazione) -> None:
        """Dopo la pillola: un polso vicino al naso per 1 s con un contenitore vicino alla testa da 2 s prima a 2 s
        dopo, la stessa regola della bevuta (scheletro.py)."""
        ora = osservazione.ora
        presa = attesa.presa
        presa.box = persona.box
        # il farmaco visto fino a 2 s dopo il gesto conta ancora per la confidenza
        if self.modello_farmaci is not None:
            if (ora - attesa.ora_bocca).total_seconds() <= SECONDI_INTORNO_AL_GESTO:
                for oggetto in self.farmaci_intorno_alla_testa(persona, osservazione.immagine, ora):
                    alza_la_massima(presa.massime_al_gesto, oggetto)
        if contenitore_alla_testa(persona, osservazione):
            attesa.ultimo_contenitore = ora
        attesa.gesto_bevuta = gesto_dopo(attesa.gesto_bevuta, mano_alla_bocca(persona), ora)
        gesto = attesa.gesto_bevuta
        if gesto is not None and gesto.abbastanza_lungo() and gesto.oggetto_visto_intorno(attesa.ultimo_contenitore):
            attesa.bevuta_dopo = True

    def aggiorna_le_attese(self, osservazione: Osservazione) -> list[EventoFarmaco]:
        """Gli eventi in attesa partono con la bevuta o dopo SECONDI_ATTESA_BEVUTA."""
        ora = osservazione.ora
        persone = {}
        for persona in osservazione.persone:
            persone[persona.id_traccia] = persona
        eventi = []
        rimaste = []
        for attesa in self.in_attesa:
            if attesa.id_traccia in persone:
                self.guarda_la_bevuta(attesa, persone[attesa.id_traccia], osservazione)
            scaduta = (ora - attesa.ora_bocca).total_seconds() >= SECONDI_ATTESA_BEVUTA
            if attesa.bevuta_dopo or scaduta:
                eventi.append(self.evento(attesa))
            else:
                rimaste.append(attesa)
        self.in_attesa = rimaste
        return eventi

    def scarta(self, presa: Presa, motivo: str) -> None:
        """Una presa senza la mano alla bocca non è un evento: in modalità prova va nel diario (coordinatore, 09/12)."""
        if diagnostica.diario is None:
            return
        diagnostica.diario.scartato({"telecamera": self.telecamera_id, "analizzatore": "farmaco",
                                     "inizio": presa.inizio.isoformat(),
                                     "ultima_mano_sul_portapillole": presa.ultima_mano_nella_zona.isoformat(),
                                     "portapillole_aperto": presa.portapillole_aperto, "motivo": motivo})

    def elabora(self, osservazione: Osservazione) -> list[EventoFarmaco]:
        ora = osservazione.ora
        immagine = osservazione.immagine
        altezza = immagine.shape[0]
        larghezza = immagine.shape[1]
        self.passa_alle_tracce_nuove(osservazione)
        # prima le attese di prima: il gesto della pillola appena finito non è la bevuta dopo
        eventi = self.aggiorna_le_attese(osservazione)
        aperto = self.portapillole_aperto(immagine, osservazione.persone)
        mani_al_portapillole = False
        for persona in osservazione.persone:
            mano_sul_portapillole = self.mano_sul_portapillole(persona, larghezza, altezza)
            presa = self.prese.get(persona.id_traccia)
            if mano_sul_portapillole is not None:
                mani_al_portapillole = True
                if persona.id_traccia in self.gesti_liberi:
                    # la mano è al portapillole: vale la regola con il portapillole
                    self.gesti_liberi.pop(persona.id_traccia)
                if presa is None:
                    presa = Presa(ora, ora, False, [], immagine, 0.0, [], None, None, [], {}, persona.box, ora, False)
                    self.prese[persona.id_traccia] = presa
                if (ora - presa.arrivo_mano).total_seconds() >= SECONDI_MANO_SUL_PORTAPILLOLE:
                    presa.mano_ferma = True
                presa.ultima_mano_nella_zona = ora
                presa.confidenza = max(presa.confidenza, persona.confidenza)
                if len(presa.ritagli) < RITAGLI_MASSIMI:
                    lato = LATO_RITAGLIO_SPALLE * misura(persona)
                    ritaglio = ritaglio_intorno(immagine, mano_sul_portapillole, lato)
                    if ritaglio is not None:
                        presa.ritagli.append(ritaglio)
            if presa is None:
                continue
            lontana_da = (ora - presa.ultima_mano_nella_zona).total_seconds()
            if not presa.mano_ferma and lontana_da > SECONDI_BUCO_DEL_GESTO:
                # la mano è solo passata sopra il portapillole: non è una presa
                self.prese.pop(persona.id_traccia)
                continue
            presa.box = persona.box
            if aperto:
                presa.portapillole_aperto = True
            vicini = []  # farmaci visti adesso vicino alla persona (portapillole o testa): per la confidenza
            if self.modello_farmaci is not None:
                for oggetto in self.rileva_farmaci(presa, persona, immagine, ora):
                    vicini.append(oggetto)
                # la testa si guarda per tutta la presa: il farmaco conta anche visto fino a 2 s prima del gesto
                # (il rilevatore sul portapillole ha la precedenza: un rilevamento ogni 0,2 s in tutto)
                for oggetto in self.farmaci_intorno_alla_testa(persona, immagine, ora):
                    vicini.append(oggetto)
                    if oggetto_alla_testa(persona, oggetto.box):
                        presa.ultima_vista_farmaco = ora
            presa.viste_vicine = viste_recenti(presa.viste_vicine, vicini, ora)
            polso_al_naso = presa.mano_ferma and mano_sul_portapillole is None and mano_alla_bocca(persona)
            # un contenitore alla bocca è una bevuta, a meno che farmaci_det veda anche il farmaco alla testa (la
            # pillola presa con l'acqua è un farmaco e una bevuta)
            if sta_bevendo(persona, osservazione.oggetti) and not farmaco_alla_testa_da_poco(presa, ora):
                polso_al_naso = False
            presa.gesto = gesto_dopo(presa.gesto, polso_al_naso, ora)
            if presa.gesto is None:
                continue
            if presa.gesto.inizio == ora:
                presa.massime_al_gesto = massime_delle_viste(presa.viste_vicine)
            else:
                for oggetto in vicini:
                    alza_la_massima(presa.massime_al_gesto, oggetto)
            if not presa.gesto.abbastanza_lungo():
                continue
            self.in_attesa.append(PresaInAttesa(presa, persona.id_traccia, ora, None, None, False))
            self.prese.pop(persona.id_traccia)

        if self.modello_gesti is not None:
            self.ricorda_la_foto(osservazione)
        for persona in osservazione.persone:
            evento = self.segui_il_gesto_libero(persona, osservazione)
            if evento is not None:
                eventi.append(evento)
        self.dimentica_i_gesti_liberi(osservazione)

        dimenticate = []
        for id_traccia in self.prese:
            if (ora - self.prese[id_traccia].ultima_mano_nella_zona).total_seconds() > SECONDI_DALLA_PRESA_ALLA_BOCCA:
                dimenticate.append(id_traccia)
        for id_traccia in dimenticate:
            self.scarta(self.prese.pop(id_traccia), "no hand to the mouth within 2 minutes")

        # riferimento "portapillole chiuso": quando nessuna mano ci sta sopra e nessuno sta prendendo un farmaco
        if not mani_al_portapillole and len(self.prese) == 0:
            for zona in self.portapillole:
                self.riferimenti[zona.id].aggiorna(immagine)
        return eventi

    def in_attesa_della_bevuta(self, id_traccia: int) -> bool:
        for attesa in self.in_attesa:
            if attesa.id_traccia == id_traccia:
                return True
        return False

    def segui_il_gesto_libero(self, persona: Persona, osservazione: Osservazione) -> EventoFarmaco | None:
        """La pillola senza portapillole: una mano alla bocca che il modello dei gesti chiama "pillola". Il gesto si
        giudica quando è finito da 2 s; poi aspetta fino a SECONDI_ATTESA_BEVUTA una bevuta, che alza la
        confidenza."""
        if self.modello_gesti is None:
            return None
        ora = osservazione.ora
        id_traccia = persona.id_traccia
        if id_traccia in self.prese or self.in_attesa_della_bevuta(id_traccia):
            return None  # c'è già la regola con il portapillole
        stato = self.gesti_liberi.get(id_traccia)
        if stato is None:
            stato = GestoLibero(None, None, [], None, None, [], 0.0)
            self.gesti_liberi[id_traccia] = stato
        stato.confidenza = max(stato.confidenza, persona.confidenza)
        if len(stato.storia) == 0 or (ora - stato.storia[-1][0]).total_seconds() >= SECONDI_TRA_SCHELETRI:
            stato.storia.append((ora, persona, contenitore_alla_testa(persona, osservazione)))
            while (ora - stato.storia[0][0]).total_seconds() > SECONDI_STORIA:
                stato.storia.pop(0)
        prima = stato.gesto
        stato.gesto = gesto_dopo(prima, mano_alla_bocca(persona), ora, SECONDI_BUCO_DEL_GESTO)
        if stato.gesto is not None and stato.gesto is not prima:
            stato.immagine_del_gesto = osservazione.immagine
        if stato.candidato is not None:
            if (ora - stato.candidato.ultimo).total_seconds() > SECONDI_ATTESA_BEVUTA:
                # nessuna bevuta: la pillola parte lo stesso, con meno confidenza
                evento = self.evento_senza_portapillole(stato, False)
                stato.candidato = None
                return evento
        gesto = stato.gesto
        if gesto is None or not gesto.scaduto(ora):
            return None
        stato.gesto = None
        if not gesto.abbastanza_lungo():
            return None
        quota = quota_con_contenitore(stato.storia, gesto)
        if quota >= QUOTA_BEVUTA:
            # una bevuta: se prima c'era la pillola, ha bevuto dopo
            if stato.candidato is None:
                return None
            evento = self.evento_senza_portapillole(stato, True)
            stato.candidato = None
            return evento
        if self.classe_del_gesto(stato.storia, gesto, quota) != "pillola":
            return None
        evento = None
        if stato.candidato is not None:
            # un'altra pillola prima della bevuta: la prima parte così com'è
            evento = self.evento_senza_portapillole(stato, False)
        stato.candidato = gesto
        stato.immagine_del_candidato = stato.immagine_del_gesto
        stato.clip_del_candidato = self.clip_intorno(gesto)
        return evento

    def classe_del_gesto(self, storia: list, gesto: Gesto, quota: float) -> str:
        persone = []
        for ora, persona, contenitore in storia:
            persone.append((ora.timestamp(), persona))
        scheletri = scheletri_intorno(persone, gesto.inizio.timestamp(), gesto.ultimo.timestamp())
        durata = (gesto.ultimo - gesto.inizio).total_seconds()
        misure = misure_del_gesto(scheletri, durata, quota)
        if misure is None:
            return "niente"
        return self.modello_gesti.classe(misure)

    def ricorda_la_foto(self, osservazione: Osservazione) -> None:
        ora = osservazione.ora
        if len(self.foto_recenti) > 0 and (ora - self.foto_recenti[-1][0]).total_seconds() < SECONDI_TRA_SCHELETRI:
            return
        self.foto_recenti.append((ora, foto_prova(osservazione.immagine, LATO_FOTO_CLIP)))
        while (ora - self.foto_recenti[0][0]).total_seconds() > SECONDI_STORIA:
            self.foto_recenti.pop(0)

    def clip_intorno(self, gesto: Gesto) -> list[str]:
        """Le foto da poco prima del gesto, al massimo FOTO_CLIP (5 s)."""
        clip = []
        for ora, foto in self.foto_recenti:
            dall_inizio = (ora - gesto.inizio).total_seconds()
            if -SECONDI_CLIP_PRIMA <= dall_inizio <= SECONDI_CLIP - SECONDI_CLIP_PRIMA and len(clip) < FOTO_CLIP:
                clip.append(foto)
        return clip

    def dimentica_i_gesti_liberi(self, osservazione: Osservazione) -> None:
        """Via le persone sparite senza una pillola in attesa della bevuta."""
        presenti = set()
        for persona in osservazione.persone:
            presenti.add(persona.id_traccia)
        sparite = []
        for id_traccia in self.gesti_liberi:
            if id_traccia not in presenti and self.gesti_liberi[id_traccia].candidato is None:
                sparite.append(id_traccia)
        for id_traccia in sparite:
            self.gesti_liberi.pop(id_traccia)

    def evento_senza_portapillole(self, stato: GestoLibero, bevuta_dopo: bool) -> EventoFarmaco:
        gesto = stato.candidato
        confidenza = CONFIDENZA_SENZA_PORTAPILLOLE
        if bevuta_dopo:
            confidenza = confidenza + PIU_BEVUTA_DOPO
        confidenza = min(confidenza, stato.confidenza)
        clip = None
        if len(stato.clip_del_candidato) > 0:
            clip = stato.clip_del_candidato
        fonte = Fonte(telecamera_id=self.telecamera_id, analizzatore="farmaco", confidenza=confidenza)
        return EventoFarmaco(
            id=str(uuid.uuid4()),
            tipo="farmaco",
            inizio=gesto.inizio,
            fine=gesto.ultimo,
            stanza=self.stanza,
            confidenza=confidenza,
            fonti=[fonte],
            foto_prova=foto_prova(stato.immagine_del_candidato),
            clip_conferma=clip,
            valori=ValoriFarmaco(farmaco_id=None, portapillole_aperto=False, mano_alla_bocca=True,
                                 bevuta_dopo=bevuta_dopo, dal_portapillole=False),
        )

    def stato_per_il_diario(self) -> dict:
        """Lo stato in breve per la modalità prova (diagnostica.py)."""
        return {"prese": self.prese, "in_attesa": self.in_attesa, "gesti_liberi": self.gesti_liberi}

    def fine(self) -> list[EventoFarmaco]:
        # senza la mano alla bocca non è una presa: le prese a metà a fine video vanno solo nel diario; gli eventi in
        # attesa della bevuta partono come sono
        for id_traccia in self.prese:
            self.scarta(self.prese[id_traccia], "the video ended before the hand went to the mouth")
        self.prese = {}
        eventi = []
        for attesa in self.in_attesa:
            eventi.append(self.evento(attesa))
        self.in_attesa = []
        # le pillole senza portapillole che aspettavano la bevuta partono senza
        for stato in self.gesti_liberi.values():
            if stato.candidato is not None:
                eventi.append(self.evento_senza_portapillole(stato, False))
                stato.candidato = None
        return eventi

    def in_corso(self) -> bool:
        """Una presa dal portapillole aspetta la mano alla bocca, o un evento aspetta la bevuta (anche senza
        portapillole)."""
        if len(self.prese) > 0 or len(self.in_attesa) > 0:
            return True
        for stato in self.gesti_liberi.values():
            if stato.candidato is not None:
                return True
        return False

    def evento(self, attesa: PresaInAttesa) -> EventoFarmaco:
        presa = attesa.presa
        farmaco_id = None
        somiglianza = None
        ritagli = presa.ritagli_farmaci
        if len(ritagli) == 0:
            ritagli = presa.ritagli
        if self.riconoscitore is not None:
            riconoscimento = self.riconoscitore.riconosci(ritagli)
            if riconoscimento is not None:
                farmaco_id = riconoscimento.farmaco_id
                somiglianza = riconoscimento.somiglianza
        confidenza = confidenza_del_farmaco(presa, farmaco_id is not None, attesa.bevuta_dopo)
        fonte = Fonte(telecamera_id=self.telecamera_id, analizzatore="farmaco", confidenza=confidenza)
        return EventoFarmaco(
            id=str(uuid.uuid4()),
            tipo="farmaco",
            inizio=presa.inizio,
            fine=attesa.ora_bocca,
            stanza=self.stanza,
            confidenza=confidenza,
            fonti=[fonte],
            foto_prova=foto_prova(presa.immagine),
            valori=ValoriFarmaco(farmaco_id=farmaco_id, somiglianza=somiglianza,
                                 portapillole_aperto=presa.portapillole_aperto, mano_alla_bocca=True,
                                 bevuta_dopo=attesa.bevuta_dopo),
        )
