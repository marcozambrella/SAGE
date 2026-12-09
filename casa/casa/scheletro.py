"""Geometria dello scheletro (17 punti COCO della posa YOLO) per la regola dei gesti (bevuta e farmaco) e per la
geometria delle cadute."""

from dataclasses import dataclass
import datetime
import math

import numpy as np

from casa.percezione import Oggetto, Persona

NASO = 0
SPALLA_SX = 5
SPALLA_DX = 6
GOMITO_SX = 7
GOMITO_DX = 8
POLSO_SX = 9
POLSO_DX = 10
ANCA_SX = 11
ANCA_DX = 12
CAVIGLIA_SX = 15
CAVIGLIA_DX = 16

VISIBILITA_MINIMA = 0.3       # sotto questa confidenza il punto non si usa
# la posa non ha punti della mano: il palmo, dove si tiene la pillola, è oltre il polso, sul prolungamento
# dell'avambraccio. Punto della mano = polso + 0,4 × (polso − gomito) (coordinatore, 09/12)
FRAZIONE_AVAMBRACCIO_MANO = 0.4
# Le dita, per il portapillole: dal polso, sul prolungamento dell'avambraccio, per la lunghezza della mano. Con il
# braccio verso la telecamera l'avambraccio visto è corto e il punto della mano resta vicino al polso (seconda prova a
# casa, 09/12: le dita dentro il portapillole, il punto della mano 60 px sopra la zona); la lunghezza della mano si
# prende allora dalle spalle, che non si accorciano: mano 0,108 H e spalle 0,259 H (Drillis e Contini 1966, in Winter,
# "Biomechanics and Motor Control of Human Movement", fig. 4.1) → 0,42 larghezze di spalle.
FRAZIONE_SPALLE_MANO = 0.42

# Regola dei gesti (Marco, 25/11: nessun modello del gesto): un polso vicino al naso, di fila, + l'oggetto del
# rilevatore vicino alla testa (bicchiere o bottiglia: bevuta; scatola, blister o pillola: farmaco), visto almeno una
# volta da 2 s prima a 2 s dopo il gesto: alla bocca la mano lo copre e il rilevatore quasi non lo vede. Soglie
# dell'agente di allenamento, tarate su Charades (25/11: sul test 161 bevute prese su 300, 77 falsi all'ora; nello
# stesso fotogramma del gesto il contenitore non si vedeva quasi mai).
FRAZIONE_ALTEZZA_POLSO_NASO = 0.25   # polso dal naso, in altezze del box della persona
# ... o in larghezze di spalle (seconda prova a casa, 09/12: seduto dietro il tavolo il box finisce al tavolo, è alto
# la metà, e la pillola alla bocca con la testa all'indietro aveva il polso a 0,26-0,31 altezze dal naso). Su Charades
# (tara_gesti.py, polso per 1 s) "0,25 altezze o 1 larghezza di spalle" è la migliore sulla validazione tra 0,5 e 1
# larghezza (F1 0,649 contro 0,609 del solo box); sul test gesti presi dal 79% all'87%, tratti giusti dal 55% al 54%,
# tratti senza gesto da 116 a 134 all'ora. Una larghezza di spalle è il limite di "alla bocca" della taratura.
FRAZIONE_SPALLE_POLSO_NASO = 1.0
# dal primo all'ultimo fotogramma del gesto: 5 fotogrammi di fila a 5 al secondo (1 s nella taratura)
SECONDI_GESTO = 0.8
# Un buco di un fotogramma o due nel gesto (la posa perde il polso): a 5 al secondo sono 0,6 s tra due fotogrammi con
# il polso al naso (coordinatore, 09/12). Lo usano bevuta e pasto; il farmaco no
SECONDI_BUCO_DEL_GESTO = 0.6
FRAZIONE_ALTEZZA_OGGETTO_TESTA = 0.2  # box dell'oggetto dal naso, in altezze del box della persona come il polso
SECONDI_INTORNO_AL_GESTO = 2.0        # l'oggetto conta se visto da tanto prima dell'inizio a tanto dopo la fine
# "vicino alla persona", anche appoggiato: a portata di mano, un quarto d'altezza come il polso dal naso. Serve alla
# confidenza dell'evento: la più alta vista per l'oggetto intorno al gesto (coordinatore, 25/11: alla bocca il
# rilevatore lo vede a 0,05-0,16 e un evento con quella confidenza nella web app sembra un errore)
FRAZIONE_ALTEZZA_VICINO_ALLA_PERSONA = 0.25


@dataclass
class Gesto:
    """Fotogrammi di fila con un polso vicino al naso."""

    inizio: datetime.datetime
    ultimo: datetime.datetime   # ultimo fotogramma con il polso vicino al naso
    in_corso: bool              # anche nell'ultimo fotogramma visto il polso era vicino al naso
    confermato: bool            # con l'oggetto è già diventato un sorso (bevuta)

    def abbastanza_lungo(self) -> bool:
        return (self.ultimo - self.inizio).total_seconds() >= SECONDI_GESTO

    def oggetto_visto_intorno(self, ora_vista: datetime.datetime | None) -> bool:
        """L'oggetto visto vicino alla testa a quell'ora conta per questo gesto?"""
        if ora_vista is None:
            return False
        prima_dell_inizio = (self.inizio - ora_vista).total_seconds()
        dopo_la_fine = (ora_vista - self.ultimo).total_seconds()
        return prima_dell_inizio <= SECONDI_INTORNO_AL_GESTO and dopo_la_fine <= SECONDI_INTORNO_AL_GESTO

    def scaduto(self, ora: datetime.datetime) -> bool:
        """Finito da più di 2 s: un oggetto visto adesso non conta più."""
        return (ora - self.ultimo).total_seconds() > SECONDI_INTORNO_AL_GESTO


@dataclass
class VistaOggetto:
    """Un oggetto visto vicino a una persona, e quando."""

    ora: datetime.datetime
    oggetto: Oggetto


def viste_recenti(viste: list, nuovi: list, ora: datetime.datetime) -> list:
    """Le VistaOggetto degli ultimi SECONDI_INTORNO_AL_GESTO più gli oggetti visti adesso."""
    recenti = []
    for vista in viste:
        if (ora - vista.ora).total_seconds() <= SECONDI_INTORNO_AL_GESTO:
            recenti.append(vista)
    for oggetto in nuovi:
        recenti.append(VistaOggetto(ora, oggetto))
    return recenti


def alza_la_massima(massime: dict, oggetto: Oggetto) -> None:
    """massime: classe → confidenza più alta vista finora."""
    if oggetto.classe not in massime or oggetto.confidenza > massime[oggetto.classe]:
        massime[oggetto.classe] = oggetto.confidenza


def massime_delle_viste(viste: list) -> dict:
    massime = {}
    for vista in viste:
        alza_la_massima(massime, vista.oggetto)
    return massime


def gesto_dopo(gesto: Gesto | None, polso_al_naso: bool, ora: datetime.datetime,
               secondi_di_buco: float = 0.0) -> Gesto | None:
    """Il gesto aggiornato con un fotogramma; se il polso torna vicino al naso dopo un'interruzione è un gesto nuovo,
    a meno che l'interruzione duri al massimo secondi_di_buco (la posa che perde il polso per un fotogramma o due)."""
    if not polso_al_naso:
        if gesto is not None:
            gesto.in_corso = False
        return gesto
    riprende = False
    if gesto is not None:
        riprende = gesto.in_corso or (ora - gesto.ultimo).total_seconds() <= secondi_di_buco
    if not riprende:
        return Gesto(ora, ora, True, False)
    gesto.ultimo = ora
    gesto.in_corso = True
    return gesto


def punto(persona: Persona, indice: int) -> np.ndarray | None:
    """(x, y) in pixel del punto, o None se la posa non lo vede bene."""
    if persona.keypoint[indice, 2] < VISIBILITA_MINIMA:
        return None
    return persona.keypoint[indice, 0:2]


def media_dei_punti(persona: Persona, indici: list) -> np.ndarray | None:
    visti = []
    for indice in indici:
        punto_visto = punto(persona, indice)
        if punto_visto is not None:
            visti.append(punto_visto)
    if len(visti) == 0:
        return None
    return np.mean(np.stack(visti), axis=0)


def distanza(punto_a: np.ndarray, punto_b: np.ndarray) -> float:
    return float(np.linalg.norm(punto_a - punto_b))


def misura(persona: Persona) -> float:
    """Scala della persona in pixel: larghezza delle spalle, o un quarto dell'altezza del box se non si vedono."""
    spalla_sx = punto(persona, SPALLA_SX)
    spalla_dx = punto(persona, SPALLA_DX)
    if spalla_sx is not None and spalla_dx is not None:
        larghezza = distanza(spalla_sx, spalla_dx)
        if larghezza > 10:
            return larghezza
    return float(persona.box[3] - persona.box[1]) / 4


def polsi(persona: Persona) -> list:
    risultato = []
    for indice in (POLSO_SX, POLSO_DX):
        polso = punto(persona, indice)
        if polso is not None:
            risultato.append(polso)
    return risultato


def mani(persona: Persona) -> list:
    """Il punto di ogni mano vista (FRAZIONE_AVAMBRACCIO_MANO); il polso solo se la posa non vede il gomito."""
    risultato = []
    for indice_polso, indice_gomito in ((POLSO_SX, GOMITO_SX), (POLSO_DX, GOMITO_DX)):
        polso = punto(persona, indice_polso)
        if polso is None:
            continue
        gomito = punto(persona, indice_gomito)
        if gomito is None:
            risultato.append(polso)
        else:
            risultato.append(polso + FRAZIONE_AVAMBRACCIO_MANO * (polso - gomito))
    return risultato


def dita(persona: Persona) -> list:
    """Per ogni mano con polso e gomito visti: (polso, punta delle dita) (FRAZIONE_SPALLE_MANO)."""
    risultato = []
    lunghezza_mano = FRAZIONE_SPALLE_MANO * misura(persona)
    for indice_polso, indice_gomito in ((POLSO_SX, GOMITO_SX), (POLSO_DX, GOMITO_DX)):
        polso = punto(persona, indice_polso)
        gomito = punto(persona, indice_gomito)
        if polso is None or gomito is None:
            continue
        avambraccio = polso - gomito
        lunghezza = float(np.linalg.norm(avambraccio))
        if lunghezza < 1:
            continue
        risultato.append((polso, polso + avambraccio / lunghezza * lunghezza_mano))
    return risultato


def mano_alla_bocca(persona: Persona) -> bool:
    """Un polso vicino al naso (la bocca non è tra i punti della posa; il naso è il più vicino): entro 0,25 altezze del
    box o una larghezza di spalle (misura: senza spalle un quarto del box, cioè lo stesso)."""
    naso = punto(persona, NASO)
    if naso is None:
        return False
    altezza = float(persona.box[3] - persona.box[1])
    vicino = max(FRAZIONE_ALTEZZA_POLSO_NASO * altezza, FRAZIONE_SPALLE_POLSO_NASO * misura(persona))
    for polso in polsi(persona):
        if distanza(naso, polso) < vicino:
            return True
    return False


def oggetto_alla_testa(persona: Persona, box: np.ndarray) -> bool:
    """Il box dell'oggetto (x1, y1, x2, y2 in pixel) è vicino al naso."""
    naso = punto(persona, NASO)
    if naso is None:
        return False
    altezza = float(persona.box[3] - persona.box[1])
    return distanza_dal_box(naso, box) <= FRAZIONE_ALTEZZA_OGGETTO_TESTA * altezza


def angolo_del_busto(persona: Persona) -> float | None:
    """Gradi del busto (dal centro delle anche al centro delle spalle) rispetto alla verticale: 0 in piedi,
    90 sdraiato. None se la posa non vede spalle o anche."""
    spalle = media_dei_punti(persona, [SPALLA_SX, SPALLA_DX])
    anche = media_dei_punti(persona, [ANCA_SX, ANCA_DX])
    if spalle is None or anche is None:
        return None
    dx = float(spalle[0] - anche[0])
    dy = float(anche[1] - spalle[1])  # in su è positivo (le y dell'immagine crescono in giù)
    if dx == 0 and dy == 0:
        return None
    return math.degrees(math.atan2(abs(dx), dy))


def vicino_alla_persona(persona: Persona, box: np.ndarray) -> bool:
    """Il box dell'oggetto è a portata di mano: tra i due box c'è al massimo un quarto dell'altezza della persona."""
    dx = max(float(persona.box[0]) - float(box[2]), 0.0, float(box[0]) - float(persona.box[2]))
    dy = max(float(persona.box[1]) - float(box[3]), 0.0, float(box[1]) - float(persona.box[3]))
    altezza = float(persona.box[3] - persona.box[1])
    return math.hypot(dx, dy) <= FRAZIONE_ALTEZZA_VICINO_ALLA_PERSONA * altezza


def distanza_dal_box(posizione: np.ndarray, box: np.ndarray) -> float:
    """Distanza in pixel da un punto al rettangolo x1, y1, x2, y2 (0 se il punto è dentro)."""
    dx = max(float(box[0]) - float(posizione[0]), 0.0, float(posizione[0]) - float(box[2]))
    dy = max(float(box[1]) - float(posizione[1]), 0.0, float(posizione[1]) - float(box[3]))
    return math.hypot(dx, dy)
