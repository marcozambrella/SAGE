"""Livello della bottiglia dalle 21 alle 21 (Marco, 04/12). Alle 21, nel fuso della casa, si legge il livello della
bottiglia appoggiata; il calo tra le 21 di ieri e le 21 di oggi è quanto si è bevuto dalla bottiglia in quelle 24
ore. Si manda un evento bottiglia_giorno con i due livelli e due avvertenze per le stesse 24 ore:
- piu_persone: almeno un fotogramma di una telecamera qualsiasi con due o più persone (solo il conteggio);
- riempita: il livello è salito almeno una volta (bottiglia riempita o cambiata).
La regola (60% il calo, 40% la somma delle bevute) la applica il backend: qui si mandano solo i dati.

Il livello è lo stesso controllo sui pixel delle bevute (bevuta.py: frazione dell'altezza, margini della bottiglia,
mediana di più misure, solo appoggiata e non in mano). Mai un modello del liquido.

Scelte semplici (da riportare al coordinatore):
- la bottiglia si legge solo nella prima telecamera della configurazione con l'analizzatore "bevuta": letture di
  telecamere diverse potrebbero essere di bottiglie diverse;
- un fotogramma con più di una bottiglia non dà misure: non si sa quale sia quella di cui si beve;
- alle 21 si prende la prima lettura buona; se la più vicina alle 21 è una dalle 20:30 in poi, quella; se fino alle
  21:30 non se ne trova nessuna, il livello è None. Dalle 21 finché non c'è la lettura la telecamera della bottiglia
  resta sveglia (in standby non si misura niente), al massimo fino alle 21:30.
Un solo analizzatore per tutta la casa, come l'inattività: il ciclo principale gli passa le osservazioni di tutte le
telecamere, anche dopo un risveglio dallo standby, quindi le persone si contano sempre.
"""

from dataclasses import dataclass
import datetime
import statistics
import uuid

from contratti.configurazione import Personalizzazione, TelecameraLocale
from contratti.eventi import EventoBottigliaGiorno, Fonte, ValoriBottigliaGiorno

from casa.bevuta import (CAPIENZA_PREDEFINITA, MISURE_PER_LIVELLO, alla_bocca, contenitore_della_personalizzazione,
                         frazione_piena_dai_pixel, in_mano)
from casa.percezione import Osservazione

ORA_DELLA_LETTURA = 21
FINESTRA = datetime.timedelta(minutes=30)  # se alle 21 non si legge: la lettura buona più vicina entro mezz'ora
SECONDI_TRA_MISURE = 10.0   # misure più distanti di così non sono la stessa lettura (la bottiglia è stata mossa)
# Punti percentuali di altezza: una lettura più alta della precedente di così è una bottiglia riempita o cambiata.
# Una riga del ritaglio è l'1% e da lontano una riga di pixel vale fino al 6%: 10 punti stanno sopra il rumore
# della mediana; chi aggiunge meno di un decimo di bottiglia non si vede
MARGINE_RIEMPITA = 10.0
CLASSE_BOTTIGLIA = "bottle"


@dataclass
class Misura:
    ora: datetime.datetime
    frazione: float        # parte dell'altezza piena (0-1)
    confidenza: float      # del rilevatore sulla bottiglia


@dataclass
class Lettura:
    """Mediana di MISURE_PER_LIVELLO misure vicine nel tempo."""

    ora: datetime.datetime
    livello: float         # percentuale dell'altezza piena (0-100), come nel contratto
    confidenza: float


@dataclass
class GiornoDaChiudere:
    """24 ore finite alle 21 che aspettano la lettura delle 21."""

    inizio: datetime.datetime
    fine: datetime.datetime
    lettura_inizio: Lettura | None
    piu_persone: bool
    riempita: bool
    ultima_prima: Lettura | None   # l'ultima lettura dalle 20:30 alle 21


def prossime_21(ora: datetime.datetime) -> datetime.datetime:
    """Le prime 21 da quest'ora in poi, nel fuso dell'ora (quello della casa)."""
    alle_21 = ora.replace(hour=ORA_DELLA_LETTURA, minute=0, second=0, microsecond=0)
    if alle_21 < ora:
        alle_21 = alle_21 + datetime.timedelta(days=1)
    return alle_21


def la_piu_vicina(prima: Lettura | None, dopo: Lettura | None, alle_21: datetime.datetime) -> Lettura | None:
    if prima is None:
        return dopo
    if dopo is None:
        return prima
    if alle_21 - prima.ora < dopo.ora - alle_21:
        return prima
    return dopo


class AnalizzatoreBottigliaGiorno:
    def __init__(self, telecamera: TelecameraLocale, personalizzazione: Personalizzazione):
        self.telecamera_id = telecamera.id   # la telecamera della bottiglia
        self.stanza = telecamera.stanza
        self.personalizzazione = personalizzazione
        self.fine_periodo = None             # le 21 alla fine delle 24 ore in corso
        self.piu_persone = False             # delle 24 ore in corso
        self.riempita = False
        self.lettura_di_ieri = None          # la lettura delle 21 con cui sono cominciate le 24 ore in corso
        self.misure = []                     # Misura della lettura in corso
        self.ultima_lettura = None
        self.da_chiudere = None              # GiornoDaChiudere, dalle 21 finché non c'è la lettura

    def passa_il_tempo(self, ora: datetime.datetime) -> list[EventoBottigliaGiorno]:
        """A ogni fotogramma letto da ogni telecamera, anche in standby: alle 21 finiscono le 24 ore (l'evento parte
        con la lettura delle 21); alle 21:30 senza lettura parte con quello che c'è."""
        if self.fine_periodo is None:
            self.fine_periodo = prossime_21(ora)
        eventi = []
        if self.da_chiudere is not None and ora >= self.da_chiudere.fine + FINESTRA:
            eventi.append(self.chiudi(None))
        while ora >= self.fine_periodo:
            if self.da_chiudere is not None:
                eventi.append(self.chiudi(None))  # più di un giorno senza fotogrammi
            ultima_prima = None
            if self.ultima_lettura is not None and self.ultima_lettura.ora >= self.fine_periodo - FINESTRA:
                ultima_prima = self.ultima_lettura
            inizio = self.fine_periodo - datetime.timedelta(days=1)
            self.da_chiudere = GiornoDaChiudere(inizio, self.fine_periodo, self.lettura_di_ieri, self.piu_persone,
                                                self.riempita, ultima_prima)
            self.piu_persone = False
            self.riempita = False
            self.fine_periodo = self.fine_periodo + datetime.timedelta(days=1)
        return eventi

    def elabora(self, osservazione: Osservazione) -> list[EventoBottigliaGiorno]:
        """Ogni fotogramma analizzato di ogni telecamera: si contano le persone; in quella della bottiglia si misura
        il livello."""
        if len(osservazione.persone) >= 2:
            self.piu_persone = True
        if osservazione.telecamera_id != self.telecamera_id:
            return []
        lettura = self.leggi_il_livello(osservazione)
        if lettura is None:
            return []
        if self.ultima_lettura is not None and lettura.livello > self.ultima_lettura.livello + MARGINE_RIEMPITA:
            # la salita va alle 24 ore dell'ultima lettura: riempita alle 20:50 e letta alle 21:01 è di ieri
            if self.da_chiudere is not None and self.ultima_lettura.ora < self.da_chiudere.fine:
                self.da_chiudere.riempita = True
            else:
                self.riempita = True
        self.ultima_lettura = lettura
        eventi = []
        if self.da_chiudere is not None:
            if lettura.ora >= self.da_chiudere.fine:
                eventi.append(self.chiudi(lettura))
            elif lettura.ora >= self.da_chiudere.fine - FINESTRA:
                # fotogramma di prima delle 21 rianalizzato dopo (ritorno indietro)
                self.da_chiudere.ultima_prima = lettura
        return eventi

    def leggi_il_livello(self, osservazione: Osservazione) -> Lettura | None:
        """Una misura della bottiglia appoggiata; la lettura (mediana) quando ci sono abbastanza misure vicine."""
        bottiglie = []
        for oggetto in osservazione.oggetti:
            if oggetto.classe == CLASSE_BOTTIGLIA:
                bottiglie.append(oggetto)
        if len(bottiglie) != 1:
            return None
        bottiglia = bottiglie[0]
        for persona in osservazione.persone:
            # in mano può essere inclinata o coperta dalle dita
            if alla_bocca(persona, bottiglia) or in_mano(persona, bottiglia):
                return None
        frazione = frazione_piena_dai_pixel(osservazione.immagine, bottiglia.box, CLASSE_BOTTIGLIA)
        if frazione is None:
            return None
        if len(self.misure) > 0:
            secondi = (osservazione.ora - self.misure[-1].ora).total_seconds()
            if secondi > SECONDI_TRA_MISURE:
                self.misure = []
        self.misure.append(Misura(osservazione.ora, frazione, bottiglia.confidenza))
        self.misure = self.misure[-MISURE_PER_LIVELLO:]
        if len(self.misure) < MISURE_PER_LIVELLO:
            return None
        frazioni = []
        confidenze = []
        for misura in self.misure:
            frazioni.append(misura.frazione)
            confidenze.append(misura.confidenza)
        return Lettura(osservazione.ora, statistics.median(frazioni) * 100, statistics.median(confidenze))

    def vuole_leggere(self, telecamera_id: str) -> bool:
        """Dalle 21 finché non c'è la lettura (al massimo fino alle 21:30) la telecamera della bottiglia non va in
        standby e, se c'era, si sveglia: in standby non si misura niente."""
        return telecamera_id == self.telecamera_id and self.da_chiudere is not None

    def chiudi(self, lettura_dopo: Lettura | None) -> EventoBottigliaGiorno:
        """L'evento delle 24 ore finite, con la lettura più vicina alle 21; la lettura di oggi è l'inizio di domani."""
        giorno = self.da_chiudere
        lettura = la_piu_vicina(giorno.ultima_prima, lettura_dopo, giorno.fine)
        self.da_chiudere = None
        self.lettura_di_ieri = lettura
        return self.evento(giorno, lettura)

    def fine(self) -> list[EventoBottigliaGiorno]:
        """Fine dei video: le 24 ore che aspettano la lettura delle 21 si chiudono con quello che c'è."""
        if self.da_chiudere is None:
            return []
        return [self.chiudi(None)]

    def evento(self, giorno: GiornoDaChiudere, lettura_fine: Lettura | None) -> EventoBottigliaGiorno:
        livello_inizio = None
        livello_fine = None
        confidenze = []
        if giorno.lettura_inizio is not None:
            livello_inizio = giorno.lettura_inizio.livello
            confidenze.append(giorno.lettura_inizio.confidenza)
        if lettura_fine is not None:
            livello_fine = lettura_fine.livello
            confidenze.append(lettura_fine.confidenza)
        riempita = giorno.riempita
        # più alta alle 21 di oggi che a quelle di ieri: riempita anche se la salita non si è vista
        if livello_inizio is not None and livello_fine is not None and livello_fine > livello_inizio + MARGINE_RIEMPITA:
            riempita = True
        # la confidenza delle letture (il rilevatore sulla bottiglia); 0 se non si è letto niente
        confidenza = 0.0
        if len(confidenze) > 0:
            confidenza = min(confidenze)
        contenitore = contenitore_della_personalizzazione(self.personalizzazione, CLASSE_BOTTIGLIA)
        contenitore_id = None
        capienza = CAPIENZA_PREDEFINITA["bottiglia"]
        if contenitore is not None:
            contenitore_id = contenitore.id
            capienza = contenitore.capienza_ml
        valori = ValoriBottigliaGiorno(contenitore_id=contenitore_id, capienza_ml=capienza,
                                       livello_inizio=livello_inizio, livello_fine=livello_fine,
                                       piu_persone=giorno.piu_persone, riempita=riempita)
        fonte = Fonte(telecamera_id=self.telecamera_id, analizzatore="bottiglia_giorno", confidenza=confidenza)
        return EventoBottigliaGiorno(id=str(uuid.uuid4()), tipo="bottiglia_giorno", inizio=giorno.inizio,
                                     fine=giorno.fine, stanza=self.stanza, confidenza=confidenza, fonti=[fonte],
                                     valori=valori)
