"""Persone mai mosse (coordinatore, 09/12: nella prova a casa un vestito appeso al muro è stato visto come persona al
75% per più di 15 minuti). Una traccia che da quando è comparsa non si è mai mossa, per SECONDI_PER_IGNORARLA, non
conta per cadute, inattività, pasti, farmaci e bevute (principale.py) finché non si muove. Una persona vera che si è
mossa e poi resta ferma (seduta, a letto, a terra dopo una caduta) non si ignora mai: "mossa" resta per sempre.

Soglie dal tremolio di persone ferme vere (foto pubbliche bus.jpg e zidane.jpg di Ultralytics ripetute per 30 s con
il rumore di una telecamera e il JPEG della cattura, posa n e s, 09/12): su un fotogramma solo il box tremava fino al
4,6% della sua altezza e un keypoint sicuro fino al 10%, ma per un secondo intero mai più dell'1% (box) e del 3,2%
(keypoint). Mossa = per almeno un secondo il box spostato o cambiato di più del 5%, o un keypoint sicuro spostato di
più del 10%: cinque e tre volte il tremolio. Il gesto alla bocca sposta il polso di un terzo dell'altezza o più.

Il tempo, 10 minuti, è una scelta del proprietario (BENCHMARKS.md): è dopo l'allarme della caduta (30 s) e la
finestra dei farmaci (2 minuti), e prima dei 15 minuti del vestito; il rischio è una persona vera che resta del
tutto ferma per 10 minuti con una traccia nata mentre era già ferma (all'avvio di SAGE Home, o dopo che qualcuno le è
passato davanti), per esempio addormentata sul divano.
"""

from dataclasses import dataclass
import datetime

import numpy as np

from casa.percezione import Osservazione

SECONDI_PER_IGNORARLA = 600.0
SPOSTAMENTO_BOX_MOSSA = 0.05      # frazione dell'altezza del primo box: centro spostato o misura cambiata
SPOSTAMENTO_PUNTO_MOSSA = 0.10    # frazione dell'altezza del primo box: un keypoint sicuro spostato
VISIBILITA_PUNTO_SICURO = 0.5
SECONDI_DI_MOVIMENTO = 1.0        # lo spostamento deve durare tanto: il tremolio dura un fotogramma
# Una traccia nuova quasi sullo stesso box di una ignorata (il tracker l'ha persa e ricreata) è la stessa cosa ferma.
SOVRAPPOSIZIONE_STESSO_POSTO = 0.7
SECONDI_PER_DIMENTICARE = 600.0   # tracce e posti fermi non visti da tanto si dimenticano


@dataclass
class TracciaVista:
    box: np.ndarray                     # il primo box
    punti: np.ndarray                   # i primi keypoint
    dal: datetime.datetime              # quando è comparsa (o la cosa ferma nello stesso posto)
    vista: datetime.datetime            # l'ultima volta
    mossa: bool
    spostata_da: datetime.datetime | None   # da quando è oltre le soglie, se lo è adesso


@dataclass
class PostoFermo:
    box: np.ndarray
    dal: datetime.datetime
    visto: datetime.datetime


def sovrapposizione(box_a: np.ndarray, box_b: np.ndarray) -> float:
    """Intersezione su unione di due box x1, y1, x2, y2."""
    larghezza = min(box_a[2], box_b[2]) - max(box_a[0], box_b[0])
    altezza = min(box_a[3], box_b[3]) - max(box_a[1], box_b[1])
    if larghezza <= 0 or altezza <= 0:
        return 0.0
    intersezione = float(larghezza * altezza)
    area_a = float((box_a[2] - box_a[0]) * (box_a[3] - box_a[1]))
    area_b = float((box_b[2] - box_b[0]) * (box_b[3] - box_b[1]))
    return intersezione / (area_a + area_b - intersezione)


def spostata(traccia: TracciaVista, box: np.ndarray, punti: np.ndarray) -> bool:
    """Box o keypoint sicuri oltre le soglie rispetto a quando la traccia è comparsa."""
    altezza = float(traccia.box[3] - traccia.box[1])
    larghezza = float(traccia.box[2] - traccia.box[0])
    if altezza <= 0 or larghezza <= 0:
        return True
    centro_prima = (traccia.box[0:2] + traccia.box[2:4]) / 2
    centro = (box[0:2] + box[2:4]) / 2
    if float(np.abs(centro - centro_prima).max()) > SPOSTAMENTO_BOX_MOSSA * altezza:
        return True
    if abs(float(box[3] - box[1]) - altezza) > SPOSTAMENTO_BOX_MOSSA * altezza:
        return True
    if abs(float(box[2] - box[0]) - larghezza) > SPOSTAMENTO_BOX_MOSSA * larghezza:
        return True
    sicuri = (traccia.punti[:, 2] >= VISIBILITA_PUNTO_SICURO) & (punti[:, 2] >= VISIBILITA_PUNTO_SICURO)
    if sicuri.sum() == 0:
        return False
    distanze = np.linalg.norm(punti[sicuri, 0:2] - traccia.punti[sicuri, 0:2], axis=1)
    return float(distanze.max()) > SPOSTAMENTO_PUNTO_MOSSA * altezza


class PersoneFerme:
    """Una per telecamera: ricorda per ogni traccia il primo box e se si è mossa."""

    def __init__(self):
        self.tracce = {}        # id traccia → TracciaVista
        self.posti_fermi = []   # PostoFermo: dove c'è stata una traccia ignorata

    def posto_fermo(self, box: np.ndarray) -> PostoFermo | None:
        for posto in self.posti_fermi:
            if sovrapposizione(posto.box, box) >= SOVRAPPOSIZIONE_STESSO_POSTO:
                return posto
        return None

    def guarda(self, osservazione: Osservazione) -> set:
        """Aggiorna le tracce con questo fotogramma e dà i numeri di quelle da ignorare."""
        ora = osservazione.ora
        ignorate = set()
        for persona in osservazione.persone:
            traccia = self.tracce.get(persona.id_traccia)
            if traccia is None:
                dal = ora
                posto = self.posto_fermo(persona.box)
                if posto is not None:
                    dal = posto.dal
                traccia = TracciaVista(persona.box.copy(), persona.keypoint.copy(), dal, ora, False, None)
                self.tracce[persona.id_traccia] = traccia
            traccia.vista = ora
            if not traccia.mossa:
                if not spostata(traccia, persona.box, persona.keypoint):
                    traccia.spostata_da = None
                elif traccia.spostata_da is None:
                    traccia.spostata_da = ora
                elif (ora - traccia.spostata_da).total_seconds() >= SECONDI_DI_MOVIMENTO:
                    traccia.mossa = True
                    self.lascia_il_posto(traccia.box)
            if traccia.mossa or (ora - traccia.dal).total_seconds() < SECONDI_PER_IGNORARLA:
                continue
            ignorate.add(persona.id_traccia)
            posto = self.posto_fermo(traccia.box)
            if posto is None:
                self.posti_fermi.append(PostoFermo(traccia.box, traccia.dal, ora))
            else:
                posto.visto = ora
        self.dimentica(ora)
        return ignorate

    def lascia_il_posto(self, box: np.ndarray) -> None:
        rimasti = []
        for posto in self.posti_fermi:
            if sovrapposizione(posto.box, box) < SOVRAPPOSIZIONE_STESSO_POSTO:
                rimasti.append(posto)
        self.posti_fermi = rimasti

    def dimentica(self, ora: datetime.datetime) -> None:
        for id_traccia in list(self.tracce):
            if (ora - self.tracce[id_traccia].vista).total_seconds() > SECONDI_PER_DIMENTICARE:
                self.tracce.pop(id_traccia)
        rimasti = []
        for posto in self.posti_fermi:
            if (ora - posto.visto).total_seconds() <= SECONDI_PER_DIMENTICARE:
                rimasti.append(posto)
        self.posti_fermi = rimasti

    def togli(self, osservazione: Osservazione) -> Osservazione:
        """La stessa osservazione senza le persone mai mosse (tracciate, e quelle viste senza traccia nei posti
        fermi)."""
        ignorate = self.guarda(osservazione)
        if len(ignorate) == 0 and len(self.posti_fermi) == 0:
            return osservazione
        persone = []
        for persona in osservazione.persone:
            if persona.id_traccia not in ignorate:
                persone.append(persona)
        rilevate = None
        if osservazione.persone_rilevate is not None:
            rilevate = self.fuori_dai_posti_fermi(osservazione.persone_rilevate)
        return Osservazione(osservazione.telecamera_id, osservazione.stanza, osservazione.ora, osservazione.immagine,
                            persone, osservazione.oggetti, osservazione.contenitori_incerti, rilevate)

    def fuori_dai_posti_fermi(self, persone: list) -> list:
        """Le persone (anche senza traccia: posa di controllo dell'inattività) che non sono in un posto fermo."""
        rimaste = []
        for persona in persone:
            if self.posto_fermo(persona.box) is None:
                rimaste.append(persona)
        return rimaste

    def per_il_diario(self) -> list:
        """I numeri delle tracce ignorate adesso, per la modalità prova."""
        numeri = []
        for id_traccia in self.tracce:
            traccia = self.tracce[id_traccia]
            if not traccia.mossa and (traccia.vista - traccia.dal).total_seconds() >= SECONDI_PER_IGNORARLA:
                numeri.append(id_traccia)
        return numeri
