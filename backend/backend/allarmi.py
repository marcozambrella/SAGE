"""Avvisi per la famiglia nella web app (API.md, "Avvisi nella web app", D60): quali eventi fanno nascere un avviso
urgente, quali promemoria valgono in un giorno e con che testo (D15, D16, D38). I testi sono in inglese (D13).

Logica pura. Un avviso urgente si decide quando arriva l'evento (app.py segna nell'archivio il grezzo che l'ha fatto
nascere): dipende da cose che valgono in quel momento, come la pausa dell'allarme uscita o se la persona si è già
rivista. I promemoria invece si calcolano a ogni lettura dagli eventi: così sono sempre gli stessi, anche dopo un
riavvio del server, e valgono anche nei giorni dello storico simulato.
"""

import datetime
from zoneinfo import ZoneInfo

from contratti.configurazione import Farmaco, Personalizzazione
from contratti.eventi import TIPI_URGENTI, EventoBase
from contratti.report import Avviso

from backend.coordinatore import Coordinato
from backend.regole import (
    FUSO_ORARIO_PREDEFINITO,
    fine_della_finestra,
    giorno_locale,
    leggi_ora,
    ora_locale,
    stato_delle_dosi,
    uscita_in_orario_vietato,
)
from backend.report import acqua_in_parole, calcola_report_giornaliero, ora_scritta

# I promemoria valgono solo se il programma di casa ha mandato eventi veri (non simulati) nelle ORE_CASA_ATTIVA ore
# prima (Marco, 26/11): senza, la casa demo (che riceve eventi solo quando Marco elabora i video) avrebbe ogni giorno
# un promemoria per ogni dose. Nei giorni dello storico simulato valgono gli eventi simulati di quel giorno.
ORE_CASA_ATTIVA = 24
# Promemoria dell'acqua (API.md, Marco 25/11): uno al giorno alle 16:00 della casa, se fin lì ha bevuto meno di metà
# dell'obiettivo.
ORA_PROMEMORIA_ACQUA = "16:00"


def serve_allarme(evento: EventoBase, personalizzazione: Personalizzazione | None) -> bool:
    """True se l'evento appena arrivato fa nascere un avviso urgente (anche nello storico simulato, che così ha i suoi
    avvisi nei giorni passati)."""
    if evento.tipo not in TIPI_URGENTI:
        return False
    # caduta: sempre
    if evento.tipo == "caduta":
        return True
    # inattività (Marco, 26/11 e 2/12): solo se quando arriva la persona non si è ancora rivista; se la fine arriva
    # insieme al primo grezzo l'evento resta nel registro e nei report, senza avviso
    if evento.tipo == "inattivita":
        return evento.fine is None
    # uscita: senza personalizzazione non si sanno gli orari vietati
    if personalizzazione is None:
        return False
    regole = personalizzazione.regole
    if not regole.allarme_uscita_attivo:
        return False
    # in pausa (D16): l'uscita è iniziata prima della fine della pausa
    if regole.pausa_fino_a is not None and evento.inizio < regole.pausa_fino_a:
        return False
    return uscita_in_orario_vietato(evento, personalizzazione)


def stanza_della_telecamera(personalizzazione: Personalizzazione | None, evento: EventoBase) -> str:
    """La stanza dell'ultima telecamera che ha visto la persona; senza, la stanza dell'evento."""
    if personalizzazione is not None:
        for telecamera in personalizzazione.telecamere:
            if telecamera.id == evento.valori.ultima_telecamera_id:
                return telecamera.stanza
    return evento.stanza


def frase_avviso_urgente(evento: EventoBase, personalizzazione: Personalizzazione | None) -> str:
    """La frase dell'avviso, con l'ora locale della casa (scritta come nelle sue unità)."""
    fuso_orario = FUSO_ORARIO_PREDEFINITO
    unita = "metrico"
    if personalizzazione is not None:
        fuso_orario = personalizzazione.fuso_orario
        unita = personalizzazione.unita
    ora = ora_scritta(ora_locale(evento.inizio, fuso_orario), unita)
    if evento.tipo == "caduta":
        return "Possible fall in the " + evento.stanza + " at " + ora
    if evento.tipo == "inattivita":
        # inizio = l'ultima volta che si è vista una persona (contratti/eventi.py)
        stanza = stanza_della_telecamera(personalizzazione, evento)
        return "Not seen since " + ora + " (last seen in the " + stanza + ")"
    return "Left home at " + ora + " (not allowed at this time)"


def avvisi_urgenti(
    data: datetime.date,
    coordinati: list[Coordinato],
    grezzi_con_allarme: list[str],
    personalizzazione: Personalizzazione | None,
) -> list[Avviso]:
    """Un avviso per ogni evento coordinato del giorno con un grezzo segnato all'arrivo (API.md): l'id viene dal grezzo
    segnato, quindi resta lo stesso anche se poi arrivano doppioni."""
    fuso_orario = FUSO_ORARIO_PREDEFINITO
    if personalizzazione is not None:
        fuso_orario = personalizzazione.fuso_orario
    avvisi = []
    for coordinato in coordinati:
        evento = coordinato.evento
        if evento.tipo not in TIPI_URGENTI:
            continue
        if giorno_locale(evento.inizio, fuso_orario) != data:
            continue
        segnato = None
        for id_grezzo in coordinato.grezzi:
            if segnato is None and id_grezzo in grezzi_con_allarme:
                segnato = id_grezzo
        if segnato is None:
            continue
        avviso = Avviso(
            id=evento.tipo + "-" + segnato,
            tipo=evento.tipo,
            urgente=True,
            ora=evento.inizio,
            testo=frase_avviso_urgente(evento, personalizzazione),
            evento_id=evento.id,
        )
        avvisi.append(avviso)
    return avvisi


def casa_attiva(eventi: list[EventoBase], momento: datetime.datetime, fuso_orario: str) -> bool:
    """True se c'è un evento vero nelle ORE_CASA_ATTIVA ore prima di `momento`, oppure un evento simulato nello stesso
    giorno (i giorni dello storico simulato, D22)."""
    limite = momento - datetime.timedelta(hours=ORE_CASA_ATTIVA)
    giorno = giorno_locale(momento, fuso_orario)
    for evento in eventi:
        if evento.simulato:
            if giorno_locale(evento.inizio, fuso_orario) == giorno:
                return True
        elif limite <= evento.inizio <= momento:
            return True
    return False


def farmaco_con_id(personalizzazione: Personalizzazione, farmaco_id: str) -> Farmaco:
    for farmaco in personalizzazione.farmaci:
        if farmaco.id == farmaco_id:
            return farmaco
    raise ValueError("Farmaco sconosciuto: " + farmaco_id)


def avvisi_farmaci_saltati(
    data: datetime.date,
    eventi: list[EventoBase],
    personalizzazione: Personalizzazione,
    adesso: datetime.datetime,
) -> list[Avviso]:
    """Un promemoria per ogni dose diventata "saltata" nel giorno (D15, D38), all'ora in cui finisce la sua finestra.
    Le dosi della sera prima possono diventare saltate dopo la mezzanotte: si guardano anche quelle.
    `eventi`: almeno quelli dal giorno prima di ieri a domani."""
    fuso_orario = personalizzazione.fuso_orario
    eventi_farmaco = []
    for evento in eventi:
        if evento.tipo == "farmaco":
            eventi_farmaco.append(evento)
    avvisi = []
    ieri = data - datetime.timedelta(days=1)
    for giorno_della_dose in [ieri, data]:
        for dose in stato_delle_dosi(giorno_della_dose, personalizzazione, eventi_farmaco, adesso):
            if dose.stato != "saltata":
                continue
            farmaco = farmaco_con_id(personalizzazione, dose.farmaco_id)
            fine = fine_della_finestra(giorno_della_dose, dose.orario_previsto, farmaco, fuso_orario)
            if giorno_locale(fine, fuso_orario) != data:
                continue
            if not casa_attiva(eventi, fine, fuso_orario):
                continue
            avviso = Avviso(
                id="farmaco_saltato-" + giorno_della_dose.isoformat() + "-" + farmaco.id + "-" + dose.orario_previsto,
                tipo="farmaco_saltato",
                urgente=False,
                ora=fine,
                testo=(farmaco.nome + " " + ora_scritta(leggi_ora(dose.orario_previsto), personalizzazione.unita)
                       + " was not taken"),
            )
            avvisi.append(avviso)
    return avvisi


def avvisi_acqua_poca(
    data: datetime.date,
    eventi: list[EventoBase],
    personalizzazione: Personalizzazione,
    adesso: datetime.datetime,
) -> list[Avviso]:
    """Il promemoria dell'acqua del giorno in una lista (vuota se non serve): alle 16:00, se fin lì ha bevuto meno di
    metà dell'obiettivo e il promemoria è acceso. Uno solo al giorno: l'id è il giorno."""
    if not personalizzazione.regole.promemoria_acqua_attivo:
        return []
    fuso_orario = personalizzazione.fuso_orario
    alle_16 = datetime.datetime.combine(data, leggi_ora(ORA_PROMEMORIA_ACQUA), tzinfo=ZoneInfo(fuso_orario))
    if adesso < alle_16:
        return []
    if not casa_attiva(eventi, alle_16, fuso_orario):
        return []
    # l'acqua bevuta fino alle 16, senza la bottiglia dalle 21 alle 21: a quell'ora la lettura delle 21 non c'è ancora
    prima_delle_16 = []
    for evento in eventi:
        if evento.inizio < alle_16 and evento.tipo != "bottiglia_giorno":
            prima_delle_16.append(evento)
    report = calcola_report_giornaliero(data, prima_delle_16, personalizzazione, adesso)
    obiettivo = personalizzazione.anziano.obiettivo_acqua_ml
    if report.acqua_ml >= obiettivo / 2:
        return []
    avviso = Avviso(
        id="acqua_poca-" + data.isoformat(),
        tipo="acqua_poca",
        urgente=False,
        ora=alle_16,
        testo=("Drank " + acqua_in_parole(report.acqua_ml, personalizzazione.unita) + " of "
               + acqua_in_parole(obiettivo, personalizzazione.unita) + " today: remind "
               + personalizzazione.anziano.nome + " to drink"),
    )
    return [avviso]


def ora_avviso(avviso: Avviso) -> datetime.datetime:
    """Chiave per mettere gli avvisi in ordine di ora."""
    return avviso.ora


def avvisi_del_giorno(
    data: datetime.date,
    coordinati: list[Coordinato],
    grezzi_con_allarme: list[str],
    personalizzazione: Personalizzazione | None,
    adesso: datetime.datetime,
) -> list[Avviso]:
    """Gli avvisi del giorno `data` (nel fuso della casa) in ordine di ora: gli urgenti e, se la casa è configurata,
    i promemoria già scattati. `coordinati`: almeno quelli dal giorno prima di ieri a domani."""
    avvisi = avvisi_urgenti(data, coordinati, grezzi_con_allarme, personalizzazione)
    if personalizzazione is not None:
        eventi = []
        for coordinato in coordinati:
            eventi.append(coordinato.evento)
        avvisi.extend(avvisi_farmaci_saltati(data, eventi, personalizzazione, adesso))
        avvisi.extend(avvisi_acqua_poca(data, eventi, personalizzazione, adesso))
    return sorted(avvisi, key=ora_avviso)
