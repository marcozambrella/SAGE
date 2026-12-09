"""Sonno, cioè le ore a letto (regola di Marco, 02/12: "se yolo pose vede la persona dentro la box oggetto di un letto
la persona sta dormendo"; nella web app "in bed": dalle telecamere non si sa se dorme davvero). Scelte e soglie
dell'agente di allenamento sulla validazione pubblica (Charades e GMDCSA, allenamento/tara_letto.py, 02/12) e di Marco
(02/12 sera: box interno, 3 minuti) e del coordinatore (letto rilevato solo sulla zona letto, se c'è):
- il letto lo trova il rilevatore pre-allenato (COCO, classe "bed", da 0,4 in su) al primo fotogramma e poi ogni
  SECONDI_TRA_RICERCHE_LETTO (il letto non si muove). Si tiene il box più sicuro mai visto: di solito è quando il letto
  è libero, una persona sdraiata lo copre e la confidenza scende. Se la telecamera ha una zona letto disegnata vale solo
  un letto rilevato che la tocca: i falsi "letto" sui dati pubblici sono divani con una coperta e una tavola con la
  tovaglia. Senza letto trovato vale la zona letto (il suo rettangolo); senza nemmeno quella niente sonno e un avviso
  ("disegna la zona letto");
- conta un box interno, lati ×0,75 con lo stesso centro (Marco), poi allargato verso l'alto di metà dell'altezza del
  letto (agente di allenamento: senza va peggio; chi è sdraiato sta sopra il materasso e con la telecamera di lato le
  sue anche finiscono sopra il bordo alto). Con il box intero chi sta seduto sul bordo o davanti al letto era preso per
  "a letto" (sul test pubblico i falsi "a letto" di chi è in piedi davanti al letto scendono da 8 a 0);
- una persona è dentro se il punto medio delle anche cade nel box interno (se le anche non si vedono, sotto le
  coperte, il centro del suo box). "A letto" in un momento se negli ultimi 2 s qualcuno era dentro in almeno metà dei
  fotogrammi in cui si vedeva qualcuno;
- dorme: a letto per 3 minuti di fila; inizio = quando è entrata;
- si sveglia: fuori dal letto (qualcuno visto, nessuno dentro) per 3 minuti di fila; fine = quando è uscita;
- la sparizione nel letto non sveglia (sotto le coperte la posa la perde): conta come "dorme ancora" finché qualcuno
  non è visto fuori dal letto, come per l'alzata notturna.
zona_id è l'id della zona letto se c'è, altrimenti LETTO_RILEVATO. Un evento per ogni pezzo di sonno, quando finisce
(a fine sorgente con fine None); le alzate notturne sono i buchi tra un pezzo e l'altro. Il sonno non è un primo segno:
resta a 5 fotogrammi al secondo.
"""

from dataclasses import dataclass
import datetime
import uuid

import numpy as np

from contratti.configurazione import TelecameraLocale
from contratti.eventi import EventoSonno, Fonte, ValoriSonno

from casa.aiuto import aiuto
from casa.percezione import Oggetto, Osservazione, Persona, foto_prova
from casa.scheletro import ANCA_DX, ANCA_SX, media_dei_punti
from casa.zone import zone_del_tipo

CONFIDENZA_LETTO = 0.4
LATO_RILEVATORE_LETTI = 640
SECONDI_TRA_RICERCHE_LETTO = 600.0
FATTORE_BOX_INTERNO = 0.75        # lati del box interno rispetto al box del letto (25% più piccolo)
ALLARGAMENTO_IN_ALTO = 0.5        # poi in alto di metà dell'altezza del letto
SECONDI_FINESTRA = 2.0            # "a letto" a maggioranza sugli ultimi 2 s
SECONDI_PER_ENTRARE = 180.0       # Marco, 02/12: "a letto" solo dopo 3 minuti di fila dentro
SECONDI_PER_USCIRE = 180.0        # e fuori dopo 3 minuti di fila fuori
LETTO_RILEVATO = "letto"          # zona_id del letto rilevato quando la telecamera non ha una zona letto


class RilevatoreLetti:
    """Il rilevatore pre-allenato (COCO) che cerca solo i letti."""

    def __init__(self, percorso: str):
        from ultralytics import YOLO  # lento da importare: solo quando serve davvero

        self.modello = YOLO(percorso, task="detect")
        self.classe_letto = None
        for indice in self.modello.names:
            if self.modello.names[indice] == "bed":
                self.classe_letto = indice

    def __deepcopy__(self, memo: dict) -> "RilevatoreLetti":
        # il modello non è stato: le copie per tornare indietro di un secondo (principale.py) lo condividono
        return self

    def letti(self, immagine: np.ndarray) -> list[Oggetto]:
        """I letti da CONFIDENZA_LETTO in su."""
        risultato = self.modello.predict(immagine, conf=CONFIDENZA_LETTO, classes=[self.classe_letto],
                                         imgsz=LATO_RILEVATORE_LETTI, device="cpu", verbose=False)[0]
        box = risultato.boxes.xyxy.cpu().numpy()
        confidenze = risultato.boxes.conf.cpu().numpy()
        letti = []
        for indice in range(len(box)):
            letti.append(Oggetto("bed", box[indice].astype(np.float32), float(confidenze[indice])))
        return letti


@dataclass
class VistaNelLetto:
    ora: datetime.datetime
    dentro: bool       # in questo fotogramma qualcuno era dentro il letto


@dataclass
class SonnoNelLetto:
    dentro_da: datetime.datetime | None   # prima di dormire: a letto da
    inizio: datetime.datetime | None      # dorme: pezzo di sonno in corso
    fuori_da: datetime.datetime | None    # mentre dorme: fuori dal letto da
    confidenza: float
    foto: np.ndarray | None


def stato_vuoto() -> SonnoNelLetto:
    return SonnoNelLetto(None, None, None, 0.0, None)


def box_della_zona(punti: list, larghezza: int, altezza: int) -> np.ndarray:
    """Il rettangolo che contiene la zona (coordinate da 0 a 1) in pixel."""
    xs = []
    ys = []
    for punto in punti:
        xs.append(punto[0] * larghezza)
        ys.append(punto[1] * altezza)
    return np.array([min(xs), min(ys), max(xs), max(ys)], np.float32)


def box_interno(box: np.ndarray) -> np.ndarray:
    """Il box più piccolo di FATTORE_BOX_INTERNO con lo stesso centro, allargato in alto di ALLARGAMENTO_IN_ALTO
    altezze del letto. Con il fattore 0,75: x1 + 0,125 w, y1 - 0,375 h, x2 - 0,125 w, y2 - 0,125 h."""
    centro_x = float(box[0] + box[2]) / 2
    centro_y = float(box[1] + box[3]) / 2
    altezza = float(box[3] - box[1])
    mezza_larghezza = float(box[2] - box[0]) / 2 * FATTORE_BOX_INTERNO
    mezza_altezza = altezza / 2 * FATTORE_BOX_INTERNO
    alto = centro_y - mezza_altezza - ALLARGAMENTO_IN_ALTO * altezza
    return np.array([centro_x - mezza_larghezza, alto, centro_x + mezza_larghezza, centro_y + mezza_altezza],
                    np.float32)


def si_toccano(box_a: np.ndarray, box_b: np.ndarray) -> bool:
    in_orizzontale = box_a[0] < box_b[2] and box_b[0] < box_a[2]
    in_verticale = box_a[1] < box_b[3] and box_b[1] < box_a[3]
    return bool(in_orizzontale and in_verticale)


def punto_della_persona(persona: Persona) -> np.ndarray:
    """Il punto medio delle anche; se non si vedono, il centro del box."""
    anche = media_dei_punti(persona, [ANCA_SX, ANCA_DX])
    if anche is not None:
        return anche
    return np.array([(persona.box[0] + persona.box[2]) / 2, (persona.box[1] + persona.box[3]) / 2], np.float32)


def dentro_il_box(punto: np.ndarray, box: np.ndarray) -> bool:
    return bool(box[0] <= punto[0] <= box[2] and box[1] <= punto[1] <= box[3])


class AnalizzatoreSonno:
    usa_oggetti = False

    def __init__(self, telecamera: TelecameraLocale, rilevatore: RilevatoreLetti | None = None):
        self.telecamera_id = telecamera.id
        self.nome_telecamera = telecamera.nome   # per il messaggio alla famiglia
        self.stanza = telecamera.stanza
        self.rilevatore = rilevatore
        self.zone = zone_del_tipo(telecamera, "letto")
        self.letto_id = LETTO_RILEVATO
        if len(self.zone) > 0:
            self.letto_id = self.zone[0].id
        self.box_rilevato = None         # il box del letto più sicuro visto dal rilevatore
        self.confidenza_letto = 0.0
        self.box_zona = None             # il rettangolo della zona letto, misurato sul primo fotogramma
        self.ultima_ricerca = None
        self.avviso_dato = False
        self.viste = []                  # VistaNelLetto degli ultimi SECONDI_FINESTRA
        # un letto per telecamera; il dizionario per id resta per l'inattività e per l'evento
        self.stati = {self.letto_id: stato_vuoto()}
        self.qualcuno_visto = False      # qualcuno nell'ultimo fotogramma analizzato

    def cerca_il_letto(self, osservazione: Osservazione) -> None:
        immagine = osservazione.immagine
        if len(self.zone) > 0 and self.box_zona is None:
            self.box_zona = box_della_zona(self.zone[0].punti, immagine.shape[1], immagine.shape[0])
        if self.rilevatore is not None:
            ora = osservazione.ora
            if self.ultima_ricerca is None or (ora - self.ultima_ricerca).total_seconds() >= SECONDI_TRA_RICERCHE_LETTO:
                self.ultima_ricerca = ora
                for letto in self.rilevatore.letti(immagine):
                    if self.box_zona is not None and not si_toccano(letto.box, self.box_zona):
                        continue  # un divano o una tavola in un'altra parte della stanza
                    if letto.confidenza > self.confidenza_letto:
                        self.box_rilevato = letto.box
                        self.confidenza_letto = letto.confidenza
        if self.box_del_letto() is None and not self.avviso_dato:
            self.avviso_dato = True
            print(self.nome_telecamera + ": no bed found in the picture. Draw the bed zone (Connect cameras). "
                  + aiuto("problem-zones"))

    def box_del_letto(self) -> np.ndarray | None:
        if self.box_rilevato is not None:
            return box_interno(self.box_rilevato)
        if self.box_zona is not None:
            return box_interno(self.box_zona)
        return None

    def elabora(self, osservazione: Osservazione) -> list[EventoSonno]:
        ora = osservazione.ora
        self.cerca_il_letto(osservazione)
        self.qualcuno_visto = len(osservazione.persone) > 0
        box = self.box_del_letto()
        if box is None:
            return []
        persone_dentro = []
        for persona in osservazione.persone:
            if dentro_il_box(punto_della_persona(persona), box):
                persone_dentro.append(persona)
        recenti = []
        for vista in self.viste:
            if (ora - vista.ora).total_seconds() < SECONDI_FINESTRA:
                recenti.append(vista)
        self.viste = recenti
        if self.qualcuno_visto:
            self.viste.append(VistaNelLetto(ora, len(persone_dentro) > 0))
        if len(self.viste) == 0 or not self.qualcuno_visto:
            return []  # nessuno visto: sotto le coperte o fuori dalla stanza, resta com'è
        quante_dentro = 0
        for vista in self.viste:
            if vista.dentro:
                quante_dentro = quante_dentro + 1
        a_letto = 2 * quante_dentro >= len(self.viste)
        return self.aggiorna(self.stati[self.letto_id], a_letto, persone_dentro, osservazione)

    def aggiorna(self, stato: SonnoNelLetto, a_letto: bool, persone_dentro: list,
                 osservazione: Osservazione) -> list[EventoSonno]:
        ora = osservazione.ora
        for persona in persone_dentro:
            stato.confidenza = max(stato.confidenza, persona.confidenza)
        if stato.inizio is None:
            if not a_letto:
                stato.dentro_da = None
                return []
            if stato.dentro_da is None:
                stato.dentro_da = ora
                stato.foto = osservazione.immagine
                stato.confidenza = 0.0
                for persona in persone_dentro:
                    stato.confidenza = max(stato.confidenza, persona.confidenza)
            if (ora - stato.dentro_da).total_seconds() >= SECONDI_PER_ENTRARE:
                stato.inizio = stato.dentro_da
            return []
        if a_letto:
            stato.fuori_da = None
            return []
        if stato.fuori_da is None:
            stato.fuori_da = ora
        if (ora - stato.fuori_da).total_seconds() >= SECONDI_PER_USCIRE:
            return self.svegliato(stato, stato.fuori_da)
        return []

    def dorme(self) -> bool:
        """C'è un pezzo di sonno aperto (anche se sotto le coperte non si vede)?"""
        for stato in self.stati.values():
            if stato.inizio is not None:
                return True
        return False

    def in_corso(self) -> bool:
        """Un pezzo di sonno aperto va bene in standby (coordinatore, 02/12): chi dorme fermo nel letto non cambia i
        pixel e il pezzo resta aperto. Niente standby mentre l'entrata o l'uscita aspettano la conferma con qualcuno
        in vista; senza nessuno in vista lo stato non cambia comunque."""
        if not self.qualcuno_visto:
            return False
        for stato in self.stati.values():
            if stato.inizio is None and stato.dentro_da is not None:
                return True
            if stato.fuori_da is not None:
                return True
        return False

    def svegliato(self, stato: SonnoNelLetto, fine: datetime.datetime) -> list[EventoSonno]:
        evento = self.evento(stato, fine)
        self.stati[self.letto_id] = stato_vuoto()
        return [evento]

    def fine(self) -> list[EventoSonno]:
        """A fine sorgente un pezzo di sonno ancora in corso esce con fine None."""
        eventi = []
        stato = self.stati[self.letto_id]
        if stato.inizio is not None:
            eventi.append(self.evento(stato, None))
        self.stati[self.letto_id] = stato_vuoto()
        return eventi

    def evento(self, stato: SonnoNelLetto, fine: datetime.datetime | None) -> EventoSonno:
        # come per la bevuta: la minore tra la persona e il letto rilevato (la zona disegnata è sicura)
        confidenza = stato.confidenza
        if self.box_rilevato is not None:
            confidenza = min(confidenza, self.confidenza_letto)
        fonte = Fonte(telecamera_id=self.telecamera_id, analizzatore="sonno", confidenza=confidenza)
        return EventoSonno(
            id=str(uuid.uuid4()),
            tipo="sonno",
            inizio=stato.inizio,
            fine=fine,
            stanza=self.stanza,
            confidenza=confidenza,
            fonti=[fonte],
            foto_prova=foto_prova(stato.foto),
            valori=ValoriSonno(zona_id=self.letto_id),
        )
