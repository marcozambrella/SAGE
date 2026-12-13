"""Formato unico degli eventi di SAGE (registro unico, D3).

Gli analizzatori del programma di casa producono eventi in questo formato, l'unione toglie i doppioni tra telecamere,
il backend li riceve e da qui calcola report e allarmi. Ogni tipo di evento ha i suoi "valori".
"""

from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, TypeAdapter

TipoContenitore = Literal["bicchiere", "bottiglia", "tazza"]

# Quanto del piatto è stato mangiato, in tre categorie: la percentuale dal modello del piatto non è abbastanza precisa
# per un numero (Marco, 25/11). La arrotonda il programma di casa.
QuantoMangiato = Literal["meno_di_meta", "meta", "tutto"]

# Questi tipi fanno partire subito un avviso urgente nella web app (D16, D60; inattività: Marco 25/11); gli altri vanno solo nel registro e nei report.
TIPI_URGENTI = ["caduta", "uscita", "inattivita"]


class Fonte(BaseModel):
    """Un evento grezzo da cui viene l'evento unito: quale telecamera e quale analizzatore l'ha visto."""

    telecamera_id: str
    analizzatore: str
    confidenza: float = Field(ge=0, le=1)


class EventoBase(BaseModel):
    """Campi comuni a tutti gli eventi."""

    # Scelto dal programma di casa (uuid): se un evento viene rimandato, il backend non lo duplica.
    id: str
    # Sempre con il fuso orario (es. 2026-12-01T08:05:00+01:00).
    inizio: AwareDatetime
    # None se l'evento è istantaneo o ancora in corso.
    fine: AwareDatetime | None = None
    stanza: str
    confidenza: float = Field(ge=0, le=1)
    # Le telecamere e gli analizzatori che hanno visto l'evento: più di una se l'unione ha fuso dei doppioni.
    fonti: list[Fonte]
    # Fotogramma di prova, JPEG piccolo in base64 (avvisi urgenti e storico).
    foto_prova: str | None = None
    # Lo mette il backend: True se l'evento ha una foto di prova (nelle liste foto_prova è sempre None).
    ha_foto: bool = False
    # Clip di conferma (Marco, 13/12): 25 JPEG piccoli in base64, 5 s, solo per la pillola senza portapillole. Il
    # backend la tiene 24 ore; nelle liste è sempre None e ha_clip dice se c'è ancora.
    clip_conferma: list[str] | None = None
    ha_clip: bool = False
    # True solo per lo storico simulato della casa demo (D22): la web app lo segnala come simulato.
    simulato: bool = False


class ValoriCaduta(BaseModel):
    # Secondi passati a terra, se si sa (None se non si è ancora rialzato).
    secondi_a_terra: float | None = None


class ValoriUscita(BaseModel):
    # La zona "porta" dove la persona apre il portone ed esce (Marco, 24/11).
    zona_id: str
    # Lo mette il backend con le regole degli allarmi (D16): None finché non l'ha valutato.
    in_orario_vietato: bool | None = None


class ValoriBevuta(BaseModel):
    """Calcolo dei ml dalla percentuale di altezza (D9): ml = livello_sceso_px / altezza_contenitore_px × capienza."""

    contenitore: TipoContenitore
    # Il contenitore della personalizzazione, se il programma di casa l'ha riconosciuto: il backend ricalcola i ml
    # con la sua capienza (Marco, 24/11).
    contenitore_id: str | None = None
    capienza_ml: float
    altezza_contenitore_px: float
    livello_sceso_px: float
    # livello_sceso_px / altezza_contenitore_px × 100
    percentuale: float
    # percentuale / 100 × capienza_ml
    ml: float
    # False se il livello non si vedeva (tazza opaca, poco contrasto): ml = 0 vuol dire "non misurato", non
    # "non ha bevuto" (24/11).
    livello_visibile: bool = True
    # True se i ml non vengono dal livello ma dai sorsi (Marco, 08/12: stime basse, 20 ml a sorso, al massimo 100 ml
    # a bevuta): il backend non li ricalcola con la capienza.
    stimato: bool = False
    # Quante volte il contenitore è arrivato alla bocca in questa bevuta.
    sorsi: int = 0


class ValoriFarmaco(BaseModel):
    """Presa di un farmaco (D15). Se è in orario lo decide il backend confrontando con il piano dell'app."""

    # None se il farmaco non è stato riconosciuto dalle foto di scatola/blister caricate nell'app.
    farmaco_id: str | None
    # Somiglianza con le foto del farmaco riconosciuto (0-1).
    somiglianza: float | None = None
    portapillole_aperto: bool
    mano_alla_bocca: bool
    # True se subito dopo ha bevuto (Marco, 08/12: la pillola si prende quasi sempre con l'acqua): alza la confidenza.
    bevuta_dopo: bool = False
    # False se il portapillole non c'era (Marco, 10/12: si sposta o non si usa): la pillola l'ha vista il modello dei
    # gesti (13/12). È una pillola "possibile": conta come dose presa solo se la famiglia la conferma.
    dal_portapillole: bool = True
    # La risposta della famiglia alla clip (Marco, 13/12): None senza risposta, True "sì, una pillola" (conta come
    # dose). Il "no" toglie l'evento.
    confermato: bool | None = None


class ValoriPasto(BaseModel):
    # Cosa c'era nel piatto (dal modello visione+linguaggio, una foto a pasto, D14).
    cibi: list[str]
    # Confrontando il piatto prima e dopo. None se non si è potuto misurare (piatto coperto, poco cibo all'inizio).
    quanto_mangiato: QuantoMangiato | None


class ValoriAlzataNotturna(BaseModel):
    """Alzata dal letto negli orari di notte: inizio = esce dalla zona letto, fine = ci torna."""

    # Stanze attraversate prima di tornare a letto (dall'unione tra telecamere).
    stanze: list[str]


class ValoriSonno(BaseModel):
    """Sonno a letto: dorme quando la posa vede la persona dentro il box del letto trovato dal rilevatore di oggetti
    (regola di Marco, 02/12: il 99% sui dati pubblici non si raggiungeva). inizio = entra nel box del letto, fine = ne
    esce. Una notte può avere più pezzi: le ore di sonno le somma il backend."""

    # Il letto: id della zona "letto" se c'è, altrimenti quello che il programma di casa dà al letto rilevato.
    zona_id: str


class ValoriAgitazione(BaseModel):
    """Agitazione (Marco, 25/11): cammina avanti e indietro a lungo senza meta (pacing), spesso nel tardo pomeriggio
    e la sera (sundowning). inizio e fine sono quelli dell'episodio."""

    # Quante volte ha invertito la direzione durante l'episodio.
    inversioni: int


class ValoriInattivita(BaseModel):
    """Di giorno nessuno si è visto davanti alle telecamere per troppe ore (Marco, 25/11): avviso urgente.
    inizio = l'ultima volta che si è vista una persona, fine = quando ricompare (None finché non ricompare)."""

    # La telecamera dove la persona si è vista l'ultima volta.
    ultima_telecamera_id: str


class ValoriVisitaBagno(BaseModel):
    """Visita al bagno (Marco, 25/11; si accende dall'app): entra dalla porta del bagno e poi esce. Nessuna
    telecamera dentro il bagno."""

    # La zona "bagno" (la porta del bagno vista da fuori).
    zona_id: str


class ValoriBottigliaGiorno(BaseModel):
    """Livello della bottiglia dalle 21 alle 21 (Marco, 04/12): lo si legge alle 21 (bottiglia appoggiata e
    visibile) e il calo nelle 24 ore corregge i ml bevuti dalla bottiglia. inizio = le 21 del giorno prima,
    fine = le 21 del giorno a cui va la correzione. La regola la applica il backend: vale solo con una persona sola,
    bottiglia mai riempita e i due livelli letti; altrimenti resta la somma delle bevute."""

    # Il contenitore della personalizzazione, se riconosciuto: il backend usa la sua capienza.
    contenitore_id: str | None = None
    capienza_ml: float
    # Percentuale di altezza piena della bottiglia (0-100), come in ValoriBevuta. None se non si è potuta leggere.
    livello_inizio: float | None
    livello_fine: float | None
    # Almeno un fotogramma di una telecamera con due o più persone nelle 24 ore (solo conteggio, Marco 04/12).
    piu_persone: bool
    # Il livello è salito almeno una volta nelle 24 ore (riempita o cambiata): la regola non vale (Marco, 04/12).
    riempita: bool


class EventoCaduta(EventoBase):
    tipo: Literal["caduta"]
    valori: ValoriCaduta


class EventoUscita(EventoBase):
    tipo: Literal["uscita"]
    valori: ValoriUscita


class EventoBevuta(EventoBase):
    tipo: Literal["bevuta"]
    valori: ValoriBevuta


class EventoFarmaco(EventoBase):
    tipo: Literal["farmaco"]
    valori: ValoriFarmaco


class EventoPasto(EventoBase):
    tipo: Literal["pasto"]
    valori: ValoriPasto


class EventoAlzataNotturna(EventoBase):
    tipo: Literal["alzata_notturna"]
    valori: ValoriAlzataNotturna


class EventoSonno(EventoBase):
    tipo: Literal["sonno"]
    valori: ValoriSonno


class EventoAgitazione(EventoBase):
    tipo: Literal["agitazione"]
    valori: ValoriAgitazione


class EventoInattivita(EventoBase):
    tipo: Literal["inattivita"]
    valori: ValoriInattivita


class EventoVisitaBagno(EventoBase):
    tipo: Literal["visita_bagno"]
    valori: ValoriVisitaBagno


class EventoBottigliaGiorno(EventoBase):
    tipo: Literal["bottiglia_giorno"]
    valori: ValoriBottigliaGiorno


# Un evento è uno di questi tipi: il campo "tipo" dice quale (e quindi che "valori" aspettarsi).
Evento = Annotated[
    EventoCaduta | EventoUscita | EventoBevuta | EventoFarmaco | EventoPasto | EventoAlzataNotturna | EventoSonno
    | EventoAgitazione | EventoInattivita | EventoVisitaBagno | EventoBottigliaGiorno,
    Field(discriminator="tipo"),
]

LETTORE_EVENTO = TypeAdapter(Evento)


def leggi_evento(dati: dict) -> EventoBase:
    """Trasforma un dizionario (per esempio letto da JSON) nell'evento del tipo giusto, controllando i campi."""
    return LETTORE_EVENTO.validate_python(dati)
