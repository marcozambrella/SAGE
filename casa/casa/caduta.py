"""Analizzatore caduta, rete ibrida (Marco, 25/11): la geometria dello scheletro decide, il classificatore allenato
sugli scheletri (classificatore_cadute.py) conferma, per avere meno falsi allarmi. Per ogni persona tracciata (id del
tracker):
- "a terra": busto inclinato di almeno 60° dalla verticale e box non più alto che largo (chi si china a raccogliere
  qualcosa ha il busto inclinato ma il box alto), fuori dalla zona letto. Con isteresi: si esce da "a terra" solo dopo
  1 s chiaramente in piedi (un fotogramma "in piedi" può essere un errore della posa);
- caduta: era in piedi meno di 3 s prima di finire a terra (chi si sdraia piano non è caduto) e resta a terra
  almeno 2 s. Se nella caduta il tracker cambia id (la sagoma cambia di colpo), la traccia nuova eredita il momento
  "in piedi" della traccia vecchia che tocca (coordinatore, 25/11; forma valutata dall'agente di allenamento);
- conferma: il classificatore (un passo solo, scheletri a 5 al secondo, una finestra ogni 0,5 s per persona) ha
  visto una caduta, per k finestre di fila, da poco prima di finire a terra in poi; e, per far partire l'allarme, il
  busto è quasi orizzontale (70°, se la posa lo vede). Le due cose contro i falsi allarmi le ha scelte l'agente di
  allenamento sui dati pubblici (25/11). Le cadute non fanno passare a 10 fotogrammi al secondo: una volta caduta la
  persona resta a terra e si vede lo stesso (Marco, 25/11).
- senza conferma l'allarme parte lo stesso se resta a terra 15 s (Marco 10/12; prima 30), anche senza la caduta rapida (coordinatore, 09/12:
  chi scivola giù piano, o è già a terra quando la telecamera lo vede, prima non dava mai l'allarme). Senza pesi del
  classificatore basta la geometria per la caduta rapida;
- corpo tagliato dal bordo dell'immagine (coordinatore, 09/12): il box non dice più com'è la persona, conta solo il
  busto; se la posa non vede il busto, come sono sparsi i punti del corpo visti (almeno 5);
- il classificatore molto sicuro (le ultime finestre_sicure finestre sopra soglia_sicura) fa partire l'allarme anche
  senza la geometria (Marco, 25/11 sera; regola dell'agente di allenamento). Una persona non dà mai due allarmi a meno
  di 10 s l'uno dall'altro, e una serie di conferme sicure di fila è un allarme solo.
L'evento parte subito (urgente: avviso nella web app) con secondi_a_terra None. Quando la persona si rialza si manda
un secondo evento grezzo con la fine e i secondi a terra: il backend lo coordina con il primo (API.md, "la stessa
telecamera in pezzi vicini") e non rimanda l'allarme.
"""

from dataclasses import dataclass
import datetime
import uuid

import numpy as np

from contratti.configurazione import TelecameraLocale
from contratti.eventi import EventoCaduta, Fonte, ValoriCaduta

from casa.classificatore_cadute import (PASSO_SECONDI, ClassificatoreCadute, Scheletro, ScheletriDelFotogramma,
                                       finestra_della_traccia)
from casa.percezione import Osservazione, Persona, foto_prova
from casa.scheletro import VISIBILITA_MINIMA, angolo_del_busto
from casa.zone import zona_della_persona, zone_del_tipo

ANGOLO_A_TERRA = 60.0
ANGOLO_IN_PIEDI = 30.0
RAPPORTO_A_TERRA = 1.0             # larghezza / altezza del box
RAPPORTO_A_TERRA_SENZA_BUSTO = 1.5  # se la posa non vede spalle e anche conta solo il box
SECONDI_CADUTA_RAPIDA = 3.0
SECONDI_A_TERRA = 2.0
SECONDI_RIALZATO = 3.0             # non più a terra da tanto: si è rialzato
SECONDI_TRACCIA_DIMENTICATA = 60.0
SECONDI_A_TERRA_SENZA_CONFERMA = 15.0  # Marco, 10/12: 30 s erano troppi
# con la conferma del classificatore l'allarme parte solo con il busto ad almeno 70° ("a terra" resta 60°): sul test
# pubblico i falsi allarmi scendono da 16 a 8 all'ora con la posa n e da 20 a 8 con la s, perdendo una caduta su 39
# con la s (agente di allenamento, 25/11, insieme alle 3 finestre di fila in principale.py)
ANGOLO_A_TERRA_CONFERMATA = 70.0
SECONDI_STESSO_ALLARME = 10.0      # allarmi o conferme sicure della stessa persona più vicini di così: uno solo
# Confidenza dell'allarme (coordinatore, 09/12): quante volte un allarme dello stesso percorso era giusto sulla
# validazione pubblica (BENCHMARKS.md, posa n e s insieme, codice di casa com'è), con la regola di Laplace
# (giusti + 1) / (allarmi + 2) perché gli allarmi sono pochi. MAI dalla prova a casa. I filmati pubblici sono pieni di
# cadute: a casa, dove cadere è raro, la precisione vera è più bassa.
CONFIDENZA_CONFERMATA = 0.91             # caduta rapida + conferma del classificatore: 29 giusti su 31
CONFIDENZA_CLASSIFICATORE_SICURO = 0.94  # il classificatore molto sicuro da solo: 29 giusti su 30
# a terra da 15 s senza conferma, o senza classificatore: nessun allarme così nei filmati pubblici (troppo corti),
# quindi nessuna prova: (0 + 1) / (0 + 2)
CONFIDENZA_SENZA_CONFERMA = 0.5
# isteresi su "a terra" (coordinatore, 25/11; valore dell'agente di allenamento sulla validazione pubblica)
SECONDI_IN_PIEDI_PER_RIALZARSI = 1.0
# box che arriva a meno di questa frazione del lato dal bordo: la persona è tagliata. 1% perché il box del tracker
# (filtro di Kalman) può fermarsi qualche pixel prima del bordo
MARGINE_BORDO = 0.01
# corpo tagliato e busto non visto: servono almeno 5 punti del corpo (spalle, gomiti, polsi, anche, ginocchia,
# caviglie). I 5 della faccia no: occhi e orecchie stanno sempre in orizzontale, anche in piedi
PRIMO_PUNTO_DEL_CORPO = 5
PUNTI_DEL_CORPO_MINIMI = 5


def rapporto_del_box(persona: Persona) -> float:
    larghezza = float(persona.box[2] - persona.box[0])
    altezza = float(persona.box[3] - persona.box[1])
    if altezza <= 0:
        return 0.0
    return larghezza / altezza


def tagliata_dal_bordo(persona: Persona, larghezza: int, altezza: int) -> bool:
    """Il box tocca un bordo dell'immagine: una parte della persona è fuori."""
    margine_x = MARGINE_BORDO * larghezza
    margine_y = MARGINE_BORDO * altezza
    if persona.box[0] <= margine_x or persona.box[1] <= margine_y:
        return True
    return bool(persona.box[2] >= larghezza - margine_x or persona.box[3] >= altezza - margine_y)


def rapporto_dei_punti(persona: Persona) -> float | None:
    """Larghezza / altezza del rettangolo dei punti del corpo visti; None se ne vede meno di PUNTI_DEL_CORPO_MINIMI."""
    xs = []
    ys = []
    for indice in range(PRIMO_PUNTO_DEL_CORPO, 17):
        if persona.keypoint[indice, 2] >= VISIBILITA_MINIMA:
            xs.append(float(persona.keypoint[indice, 0]))
            ys.append(float(persona.keypoint[indice, 1]))
    if len(xs) < PUNTI_DEL_CORPO_MINIMI:
        return None
    larghezza = max(xs) - min(xs)
    altezza = max(ys) - min(ys)
    if altezza <= 0:
        return float("inf")
    return larghezza / altezza


def a_terra(persona: Persona, larghezza: int, altezza: int) -> bool:
    angolo = angolo_del_busto(persona)
    if tagliata_dal_bordo(persona, larghezza, altezza):
        if angolo is not None:
            return angolo >= ANGOLO_A_TERRA
        rapporto = rapporto_dei_punti(persona)
        return rapporto is not None and rapporto >= RAPPORTO_A_TERRA_SENZA_BUSTO
    if angolo is None:
        return rapporto_del_box(persona) >= RAPPORTO_A_TERRA_SENZA_BUSTO
    return angolo >= ANGOLO_A_TERRA and rapporto_del_box(persona) >= RAPPORTO_A_TERRA


def in_piedi(persona: Persona, larghezza: int, altezza: int) -> bool:
    angolo = angolo_del_busto(persona)
    if tagliata_dal_bordo(persona, larghezza, altezza):
        if angolo is not None:
            return angolo <= ANGOLO_IN_PIEDI
        rapporto = rapporto_dei_punti(persona)
        return rapporto is not None and rapporto <= 1 / RAPPORTO_A_TERRA_SENZA_BUSTO
    if angolo is None:
        return rapporto_del_box(persona) <= 1 / RAPPORTO_A_TERRA_SENZA_BUSTO
    return angolo <= ANGOLO_IN_PIEDI and rapporto_del_box(persona) < RAPPORTO_A_TERRA


@dataclass
class StatoPersona:
    vista: datetime.datetime                    # ultima volta vista
    in_piedi: datetime.datetime | None          # ultima volta vista in piedi
    a_terra_da: datetime.datetime | None        # primo fotogramma a terra dopo essere stata in piedi
    non_a_terra_da: datetime.datetime | None    # da quando non è più a terra (per capire se si è rialzata)
    segnalata: bool                             # l'evento urgente è già partito
    confidenza: float
    immagine: np.ndarray | None
    valutata: datetime.datetime | None          # ultima finestra data al classificatore
    probabilita_recenti: list                   # probabilità delle ultime finestre_di_fila finestre
    confermata: datetime.datetime | None        # ultima volta che il classificatore ha visto una caduta
    considerata_a_terra: bool                   # "a terra" con l'isteresi
    chiaramente_in_piedi_da: datetime.datetime | None  # da quando è in piedi mentre è considerata a terra
    box: np.ndarray | None                      # ultimo box in cui è stata vista
    probabilita_sicure: list                    # probabilità delle ultime finestre_sicure finestre
    ultima_conferma_sicura: datetime.datetime | None
    ultimo_allarme: datetime.datetime | None    # ultimo allarme mandato, di qualunque tipo
    caduta_rapida: bool                         # a terra meno di 3 s dopo essere stata in piedi


def nuovo_stato(ora: datetime.datetime, in_piedi: datetime.datetime | None) -> StatoPersona:
    return StatoPersona(ora, in_piedi, None, None, False, 0.0, None, None, [], None, False, None, None, [], None, None,
                        False)


def box_si_toccano(box_a: np.ndarray, box_b: np.ndarray) -> bool:
    """I due box (x1, y1, x2, y2) si sovrappongono o si toccano anche solo con i bordi."""
    in_orizzontale = box_a[0] <= box_b[2] and box_b[0] <= box_a[2]
    in_verticale = box_a[1] <= box_b[3] and box_b[1] <= box_a[3]
    return bool(in_orizzontale and in_verticale)


class AnalizzatoreCaduta:
    usa_oggetti = False

    def __init__(self, telecamera: TelecameraLocale, classificatore: ClassificatoreCadute | None = None):
        self.telecamera_id = telecamera.id
        self.stanza = telecamera.stanza
        self.letti = zone_del_tipo(telecamera, "letto")
        self.classificatore = classificatore
        self.fotogrammi = []  # ScheletriDelFotogramma degli ultimi secondi, per le finestre del classificatore
        self.persone = {}     # id traccia → StatoPersona

    def cambia_classificatore(self, classificatore: ClassificatoreCadute | None) -> None:
        """Cambio di posa (Marco, 08/12): il classificatore allenato sugli scheletri della posa nuova. Le finestre e le
        probabilità di quella vecchia si buttano (mai due pose nella stessa finestra); restano lo stato a terra / in
        piedi di ogni persona e gli ultimi allarmi."""
        self.classificatore = classificatore
        self.fotogrammi = []
        for stato in self.persone.values():
            stato.valutata = None
            stato.probabilita_recenti = []
            stato.probabilita_sicure = []
            stato.confermata = None

    def ricorda_fotogramma(self, osservazione: Osservazione) -> None:
        scheletri = {}
        for persona in osservazione.persone:
            altezza_box = float(persona.box[3] - persona.box[1])
            scheletri[persona.id_traccia] = Scheletro(persona.keypoint, altezza_box)
        self.fotogrammi.append(ScheletriDelFotogramma(osservazione.ora, scheletri))
        # la finestra più un secondo
        secondi_da_tenere = self.classificatore.secondi + 1
        tenuti = []
        for fotogramma in self.fotogrammi:
            if (osservazione.ora - fotogramma.ora).total_seconds() <= secondi_da_tenere:
                tenuti.append(fotogramma)
        self.fotogrammi = tenuti

    def valuta(self, stato: StatoPersona, id_traccia: int, ora: datetime.datetime) -> bool:
        """Una finestra per ogni mezzo secondo dell'orologio (PASSO_SECONDI) per persona, come nell'allenamento: a 5
        fotogrammi al secondo "ogni 0,5 s dall'ultima" diventerebbe ogni 0,6 s. True se c'è una conferma sicura nuova
        (nessun'altra della persona nei 10 s prima)."""
        if stato.valutata is not None:
            mezzo_secondo_adesso = int(ora.timestamp() / PASSO_SECONDI)
            if mezzo_secondo_adesso == int(stato.valutata.timestamp() / PASSO_SECONDI):
                return False
        stato.valutata = ora
        finestra = finestra_della_traccia(self.fotogrammi, id_traccia, ora, self.classificatore.fps,
                                          self.classificatore.lunghezza)
        probabilita = self.classificatore.probabilita_caduta(finestra)
        stato.probabilita_recenti.append(probabilita)
        stato.probabilita_recenti = stato.probabilita_recenti[-self.classificatore.finestre_di_fila:]
        if len(stato.probabilita_recenti) == self.classificatore.finestre_di_fila:
            if min(stato.probabilita_recenti) >= self.classificatore.soglia:
                stato.confermata = ora
        stato.probabilita_sicure.append(probabilita)
        stato.probabilita_sicure = stato.probabilita_sicure[-self.classificatore.finestre_sicure:]
        if len(stato.probabilita_sicure) < self.classificatore.finestre_sicure:
            return False
        if min(stato.probabilita_sicure) < self.classificatore.soglia_sicura:
            return False
        nuova = True
        if stato.ultima_conferma_sicura is not None:
            nuova = (ora - stato.ultima_conferma_sicura).total_seconds() > SECONDI_STESSO_ALLARME
        # si aggiorna anche con le conferme non nuove: una serie di conferme di fila è un allarme solo
        stato.ultima_conferma_sicura = ora
        return nuova

    def allarme_recente(self, stato: StatoPersona, ora: datetime.datetime) -> bool:
        if stato.ultimo_allarme is None:
            return False
        return (ora - stato.ultimo_allarme).total_seconds() <= SECONDI_STESSO_ALLARME

    def a_terra_con_isteresi(self, stato: StatoPersona, persona: Persona, ora: datetime.datetime, larghezza: int,
                             altezza: int) -> bool:
        """Si entra in "a terra" come con a_terra(); si esce solo dopo 1 s chiaramente in piedi (in_piedi())."""
        if not stato.considerata_a_terra:
            stato.considerata_a_terra = a_terra(persona, larghezza, altezza)
            stato.chiaramente_in_piedi_da = None
            return stato.considerata_a_terra
        if not in_piedi(persona, larghezza, altezza):
            stato.chiaramente_in_piedi_da = None
            return True
        if stato.chiaramente_in_piedi_da is None:
            stato.chiaramente_in_piedi_da = ora
        if (ora - stato.chiaramente_in_piedi_da).total_seconds() < SECONDI_IN_PIEDI_PER_RIALZARSI:
            return True
        stato.considerata_a_terra = False
        stato.chiaramente_in_piedi_da = None
        return False

    def eredita_in_piedi(self, osservazione: Osservazione) -> None:
        """Una traccia nuova che tocca il box (del fotogramma prima) di una traccia vista in piedi da meno di 3 s
        prende il suo momento "in piedi", il più recente se sono più di una."""
        ora = osservazione.ora
        for persona in osservazione.persone:
            if persona.id_traccia in self.persone:
                continue
            da_ereditare = None
            for stato in self.persone.values():
                if stato.in_piedi is None or stato.box is None:
                    continue
                if (ora - stato.in_piedi).total_seconds() > SECONDI_CADUTA_RAPIDA:
                    continue
                if not box_si_toccano(stato.box, persona.box):
                    continue
                if da_ereditare is None or stato.in_piedi > da_ereditare:
                    da_ereditare = stato.in_piedi
            if da_ereditare is not None:
                self.persone[persona.id_traccia] = nuovo_stato(ora, da_ereditare)

    def confermata(self, stato: StatoPersona, persona: Persona, secondi_a_terra: float) -> bool:
        if self.classificatore is None or secondi_a_terra >= SECONDI_A_TERRA_SENZA_CONFERMA:
            return True
        if stato.confermata is None:
            return False
        # la caduta si vede nelle finestre da poco prima di finire a terra
        if stato.confermata < stato.a_terra_da - datetime.timedelta(seconds=SECONDI_CADUTA_RAPIDA):
            return False
        # se la posa non vede spalle o anche il busto non blocca
        angolo = angolo_del_busto(persona)
        return angolo is None or angolo >= ANGOLO_A_TERRA_CONFERMATA

    def elabora(self, osservazione: Osservazione) -> list[EventoCaduta]:
        ora = osservazione.ora
        altezza = osservazione.immagine.shape[0]
        larghezza = osservazione.immagine.shape[1]
        if self.classificatore is not None:
            self.ricorda_fotogramma(osservazione)
        # prima di aggiornare i box: si confronta con quelli dei fotogrammi prima
        self.eredita_in_piedi(osservazione)
        eventi = []
        for persona in osservazione.persone:
            stato = self.persone.get(persona.id_traccia)
            if stato is None:
                stato = nuovo_stato(ora, None)
                self.persone[persona.id_traccia] = stato
            stato.vista = ora
            stato.box = persona.box
            conferma_sicura = False
            if self.classificatore is not None:
                conferma_sicura = self.valuta(stato, persona.id_traccia, ora)
            # il classificatore molto sicuro fa partire l'allarme anche se la geometria non la vede a terra
            if conferma_sicura and not self.allarme_recente(stato, ora):
                stato.ultimo_allarme = ora
                inizio = ora
                if stato.a_terra_da is not None:
                    inizio = stato.a_terra_da
                eventi.append(self.evento_caduta(inizio, None, None, CONFIDENZA_CLASSIFICATORE_SICURO,
                                                 osservazione.immagine))
            nel_letto = zona_della_persona(persona, self.letti, larghezza, altezza) is not None
            # l'isteresi si aggiorna a ogni fotogramma, anche nel letto
            if self.a_terra_con_isteresi(stato, persona, ora, larghezza, altezza) and not nel_letto:
                stato.non_a_terra_da = None
                if stato.a_terra_da is None:
                    # a terra da adesso anche senza la caduta rapida: vale per l'allarme dei 15 s
                    caduta_rapida = stato.in_piedi is not None
                    if caduta_rapida:
                        caduta_rapida = (ora - stato.in_piedi).total_seconds() <= SECONDI_CADUTA_RAPIDA
                    stato.a_terra_da = ora
                    stato.caduta_rapida = caduta_rapida
                    stato.confidenza = 0.0
                secondi_a_terra = (ora - stato.a_terra_da).total_seconds()
                if stato.caduta_rapida:
                    pronta = secondi_a_terra >= SECONDI_A_TERRA and self.confermata(stato, persona, secondi_a_terra)
                else:
                    pronta = secondi_a_terra >= SECONDI_A_TERRA_SENZA_CONFERMA
                if conferma_sicura:
                    stato.confidenza = max(stato.confidenza, CONFIDENZA_CLASSIFICATORE_SICURO)
                if not stato.segnalata and pronta:
                    # con un allarme negli ultimi 10 s (quello del classificatore molto sicuro) non si rimanda, ma la
                    # caduta conta già segnalata: alla rialzata parte l'evento di fine
                    stato.segnalata = True
                    stato.immagine = osservazione.immagine
                    stato.confidenza = max(stato.confidenza, self.confidenza_dell_allarme(stato, secondi_a_terra))
                    if not self.allarme_recente(stato, ora):
                        stato.ultimo_allarme = ora
                        eventi.append(self.evento(stato, None))
                continue
            if in_piedi(persona, larghezza, altezza):
                stato.in_piedi = ora
            if stato.a_terra_da is None:
                continue
            if stato.non_a_terra_da is None:
                stato.non_a_terra_da = ora
            if (ora - stato.non_a_terra_da).total_seconds() < SECONDI_RIALZATO:
                continue
            # rialzata: se l'allarme era partito si manda la fine con i secondi a terra
            if stato.segnalata:
                eventi.append(self.evento(stato, stato.non_a_terra_da))
            stato.a_terra_da = None
            stato.non_a_terra_da = None
            stato.segnalata = False
            stato.immagine = None

        dimenticate = []
        for id_traccia in self.persone:
            if (ora - self.persone[id_traccia].vista).total_seconds() >= SECONDI_TRACCIA_DIMENTICATA:
                dimenticate.append(id_traccia)
        for id_traccia in dimenticate:
            self.persone.pop(id_traccia)
        return eventi

    def stato_per_il_diario(self) -> dict:
        """Lo stato in breve per la modalità prova (diagnostica.py)."""
        return {"persone": self.persone}

    def fine(self) -> list[EventoCaduta]:
        return []

    def in_corso(self) -> bool:
        """Qualcuno a terra dopo una caduta (l'allarme dei 15 s deve partire anche se resta fermo) o il classificatore
        che vede una caduta adesso: niente standby (coordinatore, 02/12: "mai standby con una persona a terra"). Chi
        è a terra senza la caduta rapida conta solo fino al suo allarme dei 15 s: chi dorme sul divano non deve
        tenere SAGE Home sveglio e sulla posa più lenta per ore."""
        for stato in self.persone.values():
            if stato.a_terra_da is not None and (stato.caduta_rapida or not stato.segnalata):
                return True
            if self.classificatore is not None and len(stato.probabilita_recenti) > 0:
                if stato.probabilita_recenti[-1] >= self.classificatore.soglia:
                    return True
        return False

    def a_terra_fuori_dal_letto(self, persone: list, larghezza: int, altezza: int) -> bool:
        """Qualcuna di queste persone è a terra (la regola del primo fotogramma, senza isteresi) fuori dal letto: di
        notte fa rianalizzare a ritmo pieno gli ultimi secondi (principale.py)."""
        for persona in persone:
            fuori_dal_letto = zona_della_persona(persona, self.letti, larghezza, altezza) is None
            if a_terra(persona, larghezza, altezza) and fuori_dal_letto:
                return True
        return False

    def confidenza_dell_allarme(self, stato: StatoPersona, secondi_a_terra: float) -> float:
        """Il percorso dell'allarme della geometria: con la conferma del classificatore o senza (vedi
        CONFIDENZA_CONFERMATA)."""
        confermata = self.classificatore is not None and stato.caduta_rapida
        if confermata and secondi_a_terra < SECONDI_A_TERRA_SENZA_CONFERMA:
            return CONFIDENZA_CONFERMATA
        return CONFIDENZA_SENZA_CONFERMA

    def evento(self, stato: StatoPersona, fine: datetime.datetime | None) -> EventoCaduta:
        secondi_a_terra = None
        if fine is not None:
            secondi_a_terra = (fine - stato.a_terra_da).total_seconds()
        return self.evento_caduta(stato.a_terra_da, fine, secondi_a_terra, stato.confidenza, stato.immagine)

    def evento_caduta(self, inizio: datetime.datetime, fine: datetime.datetime | None, secondi_a_terra: float | None,
                      confidenza: float, immagine: np.ndarray) -> EventoCaduta:
        fonte = Fonte(telecamera_id=self.telecamera_id, analizzatore="caduta", confidenza=confidenza)
        return EventoCaduta(
            id=str(uuid.uuid4()),
            tipo="caduta",
            inizio=inizio,
            fine=fine,
            stanza=self.stanza,
            confidenza=confidenza,
            fonti=[fonte],
            foto_prova=foto_prova(immagine),
            valori=ValoriCaduta(secondi_a_terra=secondi_a_terra),
        )
