"""Report che il backend calcola dal registro unico e che la web app mostra (oggi, storico, trend, report)."""

import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel

from contratti.eventi import QuantoMangiato

# Urgenti (caduta, uscita, inattività) e promemoria (dose saltata, poca acqua): li decide il backend (D60).
TipoAvviso = Literal["caduta", "uscita", "inattivita", "farmaco_saltato", "acqua_poca"]


class Avviso(BaseModel):
    """Allarme o promemoria per la famiglia, mostrato nella web app (Telegram tolto: Marco, 02/12)."""

    # Stabile: la web app ricorda nel browser quelli già mostrati e non rifà la notifica.
    id: str
    tipo: TipoAvviso
    # True per caduta, uscita e inattività: riquadro rosso e notifica del browser.
    urgente: bool
    ora: AwareDatetime
    # Frase in inglese per la web app, es. "Possible fall in the kitchen at 10:05".
    testo: str
    # L'evento coordinato da aprire in History (con la foto); None per i promemoria.
    evento_id: str | None = None


# in_attesa: la finestra della dose non è ancora finita e la presa non si è vista.
# "forse" (Marco, 13/12): nessuna presa che conta, ma una pillola possibile del modello dei gesti senza risposta della
# famiglia; ora_presa e id_evento sono quelli della pillola possibile, da confermare con la clip
StatoDose = Literal["in_orario", "in_ritardo", "saltata", "in_attesa", "forse"]


class DoseFarmaco(BaseModel):
    farmaco_id: str
    nome: str
    orario_previsto: str
    stato: StatoDose
    ora_presa: AwareDatetime | None = None
    minuti_ritardo: int | None = None
    # False: gesto visto ma farmaco non riconosciuto dalle foto. None: dose non presa.
    farmaco_riconosciuto: bool | None = None
    # Solo per "forse": l'evento della pillola possibile (clip e conferma: /casa/eventi/{id}/clip e /conferma).
    id_evento: str | None = None


class PastoDelGiorno(BaseModel):
    ora: AwareDatetime
    cibi: list[str]
    quanto_mangiato: QuantoMangiato | None


class CambiamentoRoutine(BaseModel):
    """Cosa è cambiato nel periodo rispetto al solito (le 4 settimane prima), per il report (Marco, 25/11)."""

    # Che cosa: "sveglia", "acqua", "pasti", "sonno", "agitazione", "bagno", "uscite".
    cosa: str
    # Frase in inglese per la web app, es. "Gets up about 1 hour later than usual".
    testo: str


class ReportGiornaliero(BaseModel):
    data: datetime.date
    acqua_ml: float
    # Correzione dei ml bevuti dalla bottiglia con il livello dalle 21 alle 21 (Marco, 04/12), già compresa in
    # acqua_ml: 60% calo del livello + 40% somma delle bevute dalla bottiglia, meno quella somma. None se quel giorno
    # la regola non valeva (più persone, bottiglia riempita, livello non letto).
    correzione_bottiglia_ml: float | None = None
    obiettivo_acqua_ml: int
    bevute: int
    dosi: list[DoseFarmaco]
    pasti: list[PastoDelGiorno]
    alzate_notturne: int
    minuti_fuori_letto_notte: float
    # Sonno della notte che finisce la mattina di questo giorno (Marco, 25/11). None se non si è visto dormire.
    sonno_minuti: float | None = None
    addormentato_alle: AwareDatetime | None = None
    sveglio_alle: AwareDatetime | None = None
    # Funzioni dalla ricerca su Alzheimer e demenza (Marco, 25/11).
    agitazione_minuti: float = 0
    allarmi_inattivita: int = 0
    visite_bagno: int = 0
    visite_bagno_notte: int = 0
    cadute: int
    uscite: int
    uscite_in_orario_vietato: int
    simulato: bool = False


class RiassuntoGiorno(BaseModel):
    """Una riga per giorno nei report settimanali e mensili: serve anche ai grafici dei trend."""

    data: datetime.date
    acqua_ml: float
    # Correzione dei ml bevuti dalla bottiglia con il livello dalle 21 alle 21 (Marco, 04/12), già compresa in
    # acqua_ml: 60% calo del livello + 40% somma delle bevute dalla bottiglia, meno quella somma. None se quel giorno
    # la regola non valeva (più persone, bottiglia riempita, livello non letto).
    correzione_bottiglia_ml: float | None = None
    dosi_previste: int
    dosi_in_orario: int
    dosi_in_ritardo: int
    dosi_saltate: int
    # Pillole possibili senza risposta della famiglia (Marco, 13/12): un colore a parte nel grafico delle dosi.
    dosi_forse: int = 0
    pasti: int
    # Pasti con meno di metà del piatto mangiato: il segnale che conta per la famiglia (Marco, 25/11).
    pasti_meno_di_meta: int
    alzate_notturne: int
    # Come nel report giornaliero: None se quella notte non si è visto dormire.
    sonno_minuti: float | None = None
    agitazione_minuti: float = 0
    visite_bagno: int = 0
    cadute: int
    uscite_in_orario_vietato: int
    simulato: bool = False


class ReportPeriodo(BaseModel):
    tipo: Literal["settimanale", "mensile"]
    dal: datetime.date
    al: datetime.date
    giorni: list[RiassuntoGiorno]
    acqua_media_ml: float
    # Dosi in orario + in ritardo sulle dosi già valutate (quelle "in_attesa" non contano), da 0 a 100.
    # None se nel periodo non c'è ancora nessuna dose valutata (la web app scrive "nessun dato").
    aderenza_farmaci_percentuale: float | None
    cadute: int
    uscite_in_orario_vietato: int
    alzate_notturne_medie: float
    # Media sulle notti in cui si è visto dormire; None se nessuna.
    sonno_medio_minuti: float | None = None
    cambiamenti: list[CambiamentoRoutine] = []
