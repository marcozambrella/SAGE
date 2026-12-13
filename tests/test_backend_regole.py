"""Test della logica pura del backend: fasce orarie, dosi, uscite, notte, report e scelta degli allarmi.

La casa è a Roma: a dicembre l'ora locale è UTC+1.
"""

import datetime

import pytest

from backend.allarmi import serve_allarme, frase_avviso_urgente
from backend.regole import (
    alzata_di_notte,
    con_regole_del_backend,
    errore_nella_personalizzazione,
    ora_nella_fascia,
    stato_delle_dosi,
    uscita_in_orario_vietato,
)
from backend.report import (acqua_in_parole, calcola_report_giornaliero, calcola_report_periodo, giorni_del_mese,
                            ora_scritta)
from contratti.configurazione import FasciaOraria, Personalizzazione, TelecameraPrevista
from contratti.eventi import leggi_evento

GIORNO = datetime.date(2026, 12, 1)
# molto dopo il giorno di prova: tutte le finestre delle dosi sono finite
DOPO = datetime.datetime(2026, 12, 10, 12, 0, tzinfo=datetime.UTC)
FONTI = [{"telecamera_id": "cucina", "analizzatore": "prova", "confidenza": 0.9}]


def crea_personalizzazione(farmaci: list[dict] | None = None, regole: dict | None = None) -> Personalizzazione:
    dati = {"anziano": {"nome": "Anna", "obiettivo_acqua_ml": 1500}}
    if farmaci is not None:
        dati["farmaci"] = farmaci
    if regole is not None:
        dati["regole"] = regole
    return Personalizzazione.model_validate(dati)


def crea_evento(tipo: str, inizio: str, valori: dict, fine: str | None = None, simulato: bool = False):
    # l'id viene dal tipo e dall'ora: basta per i test, dove non ci sono due eventi uguali
    dati = {
        "id": tipo + "-" + inizio,
        "tipo": tipo,
        "inizio": inizio,
        "fine": fine,
        "stanza": "kitchen",
        "confidenza": 0.9,
        "fonti": FONTI,
        "valori": valori,
        "simulato": simulato,
    }
    return leggi_evento(dati)


def presa(inizio: str, farmaco_id: str | None):
    valori = {"farmaco_id": farmaco_id, "portapillole_aperto": True, "mano_alla_bocca": True}
    return crea_evento("farmaco", inizio, valori)


def bevuta(inizio: str, ml: float):
    valori = {"contenitore": "bicchiere", "capienza_ml": 250, "altezza_contenitore_px": 100,
              "livello_sceso_px": ml / 250 * 100, "percentuale": ml / 250 * 100, "ml": ml}
    return crea_evento("bevuta", inizio, valori)


DONEPEZIL = {"id": "donepezil", "nome": "Donepezil", "dose": "1 tablet", "orari": ["08:00"], "tolleranza_minuti": 30}


# --- fasce orarie ---

@pytest.mark.parametrize("ora, dentro", [
    ("09:00", True), ("16:59", True), ("17:00", False), ("08:59", False),
])
def test_fascia_normale(ora, dentro):
    fascia = FasciaOraria(dalle="09:00", alle="17:00")
    assert ora_nella_fascia(datetime.time.fromisoformat(ora), fascia) == dentro


@pytest.mark.parametrize("ora, dentro", [
    ("22:00", True), ("23:30", True), ("00:00", True), ("06:59", True), ("07:00", False), ("12:00", False),
    ("21:59", False),
])
def test_fascia_che_passa_la_mezzanotte(ora, dentro):
    fascia = FasciaOraria(dalle="22:00", alle="07:00")
    assert ora_nella_fascia(datetime.time.fromisoformat(ora), fascia) == dentro


def test_uscita_in_orario_vietato_nel_fuso_della_casa():
    personalizzazione = crea_personalizzazione(regole={"orari_uscita_vietati": [{"dalle": "22:00", "alle": "07:00"}]})
    # 21:30 UTC = 22:30 a Roma: vietata; 20:30 UTC = 21:30 a Roma: permessa
    di_notte = crea_evento("uscita", "2026-12-01T21:30:00+00:00", {"zona_id": "porta"})
    di_sera = crea_evento("uscita", "2026-12-01T20:30:00+00:00", {"zona_id": "porta"})
    assert uscita_in_orario_vietato(di_notte, personalizzazione)
    assert not uscita_in_orario_vietato(di_sera, personalizzazione)


def test_uscita_con_piu_fasce_vietate():
    fasce = [{"dalle": "22:00", "alle": "07:00"}, {"dalle": "13:00", "alle": "15:00"}]
    personalizzazione = crea_personalizzazione(regole={"orari_uscita_vietati": fasce})
    dopo_pranzo = crea_evento("uscita", "2026-12-01T14:00:00+01:00", {"zona_id": "porta"})
    assert uscita_in_orario_vietato(dopo_pranzo, personalizzazione)


def test_senza_fasce_vietate_nessuna_uscita_vietata():
    personalizzazione = crea_personalizzazione()
    uscita = crea_evento("uscita", "2026-12-01T03:00:00+01:00", {"zona_id": "porta"})
    assert not uscita_in_orario_vietato(uscita, personalizzazione)


def test_alzata_conta_solo_di_notte():
    personalizzazione = crea_personalizzazione()
    alle_tre = crea_evento("alzata_notturna", "2026-12-01T03:00:00+01:00", {"stanze": ["bathroom"]})
    di_pomeriggio = crea_evento("alzata_notturna", "2026-12-01T15:00:00+01:00", {"stanze": ["bathroom"]})
    assert alzata_di_notte(alle_tre, personalizzazione)
    assert not alzata_di_notte(di_pomeriggio, personalizzazione)


def test_personalizzazione_controllata():
    assert errore_nella_personalizzazione(crea_personalizzazione(farmaci=[DONEPEZIL])) is None
    fuso_sbagliato = crea_personalizzazione()
    fuso_sbagliato.fuso_orario = "Europe/Atlantide"
    assert "time zone" in errore_nella_personalizzazione(fuso_sbagliato)


# --- stato delle dosi (D38): in orario da un'ora prima fino a 30 minuti dopo, in ritardo fino a 2 ore dopo ---

def stato_unico(prese: list, adesso: datetime.datetime = DOPO, farmaci: list[dict] | None = None):
    if farmaci is None:
        farmaci = [DONEPEZIL]
    dosi = stato_delle_dosi(GIORNO, crea_personalizzazione(farmaci=farmaci), prese, adesso)
    assert len(dosi) == 1
    return dosi[0]


def test_dose_in_orario():
    dose = stato_unico([presa("2026-12-01T08:20:00+01:00", "donepezil")])
    assert dose.stato == "in_orario"
    assert dose.minuti_ritardo is None
    assert dose.farmaco_riconosciuto is True
    assert dose.ora_presa == datetime.datetime.fromisoformat("2026-12-01T08:20:00+01:00")


def test_dose_presa_fino_a_un_ora_prima_e_in_orario():
    assert stato_unico([presa("2026-12-01T07:20:00+01:00", "donepezil")]).stato == "in_orario"
    assert stato_unico([presa("2026-12-01T07:00:00+01:00", "donepezil")]).stato == "in_orario"


def test_dose_presa_piu_di_un_ora_prima_non_conta():
    assert stato_unico([presa("2026-12-01T06:59:00+01:00", "donepezil")]).stato == "saltata"


def test_dose_in_ritardo_con_minuti():
    dose = stato_unico([presa("2026-12-01T08:47:30+01:00", "donepezil")])
    assert dose.stato == "in_ritardo"
    assert dose.minuti_ritardo == 47


def test_fino_a_due_ore_dopo_e_in_ritardo_poi_saltata():
    dose = stato_unico([presa("2026-12-01T10:00:00+01:00", "donepezil")])
    assert dose.stato == "in_ritardo"
    assert dose.minuti_ritardo == 120
    assert stato_unico([presa("2026-12-01T10:01:00+01:00", "donepezil")]).stato == "saltata"


def test_dose_in_attesa_poi_saltata():
    # le 10:00 di Roma: la finestra della dose delle 8 finisce proprio adesso
    fine_finestra = datetime.datetime(2026, 12, 1, 9, 0, tzinfo=datetime.UTC)
    assert stato_unico([], adesso=fine_finestra).stato == "in_attesa"
    dose = stato_unico([], adesso=fine_finestra + datetime.timedelta(seconds=1))
    assert dose.stato == "saltata"
    assert dose.ora_presa is None
    assert dose.farmaco_riconosciuto is None


def test_tolleranza_piu_lunga_di_due_ore():
    farmaco = dict(DONEPEZIL)
    farmaco["tolleranza_minuti"] = 180
    assert stato_unico([presa("2026-12-01T10:30:00+01:00", "donepezil")], farmaci=[farmaco]).stato == "in_orario"
    assert stato_unico([presa("2026-12-01T11:01:00+01:00", "donepezil")], farmaci=[farmaco]).stato == "saltata"


def test_presa_non_riconosciuta_vale_per_la_dose():
    dose = stato_unico([presa("2026-12-01T08:10:00+01:00", None)])
    assert dose.stato == "in_orario"
    assert dose.farmaco_riconosciuto is False


def test_pillola_senza_portapillole_non_vale_per_la_dose():
    # solo possibile (Marco, 10/12): non è presa; senza risposta della famiglia la dose è "forse" (Marco, 13/12)
    possibile = presa("2026-12-01T08:10:00+01:00", None)
    possibile.valori.dal_portapillole = False
    dose = stato_unico([possibile])
    assert dose.stato == "forse"
    assert dose.id_evento == possibile.id
    # con il sì della famiglia alla clip conta (Marco, 13/12)
    possibile.valori.confermato = True
    assert stato_unico([possibile]).stato == "in_orario"


def test_presa_di_un_altro_farmaco_non_conta():
    assert stato_unico([presa("2026-12-01T08:10:00+01:00", "memantine")]).stato == "saltata"


def test_presa_riconosciuta_preferita_a_quella_non_riconosciuta():
    prese = [presa("2026-12-01T08:00:00+01:00", None), presa("2026-12-01T08:50:00+01:00", "donepezil")]
    dose = stato_unico(prese)
    assert dose.stato == "in_ritardo"
    assert dose.farmaco_riconosciuto is True


def test_una_presa_conta_per_una_sola_dose():
    memantine = {"id": "memantine", "nome": "Memantine", "dose": "1 tablet", "orari": ["08:00"]}
    personalizzazione = crea_personalizzazione(farmaci=[DONEPEZIL, memantine])
    dosi = stato_delle_dosi(GIORNO, personalizzazione, [presa("2026-12-01T08:05:00+01:00", None)], DOPO)
    assert dosi[0].stato == "in_orario"
    assert dosi[1].stato == "saltata"


def test_due_dosi_dello_stesso_farmaco():
    farmaco = dict(DONEPEZIL)
    farmaco["orari"] = ["20:00", "08:00"]
    personalizzazione = crea_personalizzazione(farmaci=[farmaco])
    dosi = stato_delle_dosi(GIORNO, personalizzazione, [presa("2026-12-01T08:10:00+01:00", "donepezil")], DOPO)
    # in ordine di orario, e la presa delle 8 non vale anche per le 20
    assert dosi[0].orario_previsto == "08:00"
    assert dosi[0].stato == "in_orario"
    assert dosi[1].orario_previsto == "20:00"
    assert dosi[1].stato == "saltata"


def test_dose_di_sera_presa_dopo_mezzanotte():
    farmaco = dict(DONEPEZIL)
    farmaco["orari"] = ["23:30"]
    dose = stato_unico([presa("2026-12-02T00:10:00+01:00", "donepezil")], farmaci=[farmaco])
    assert dose.stato == "in_ritardo"
    assert dose.minuti_ritardo == 40


# --- report giornaliero ---

def eventi_di_una_giornata() -> tuple[list, Personalizzazione]:
    regole = {"orari_uscita_vietati": [{"dalle": "21:00", "alle": "07:00"}]}
    pasto = {"cibi": ["pasta", "salad"], "quanto_mangiato": "tutto"}
    eventi = [
        bevuta("2026-12-01T09:00:00+01:00", 200),
        bevuta("2026-12-01T13:00:00+01:00", 250.5),
        # 23:30 UTC = 00:30 del 2 dicembre a Roma: è del giorno dopo
        bevuta("2026-12-01T23:30:00+00:00", 300),
        crea_evento("pasto", "2026-12-01T12:30:00+01:00", pasto),
        crea_evento("pasto", "2026-12-01T19:30:00+01:00", {"cibi": ["soup"], "quanto_mangiato": "meno_di_meta"}),
        # piatto coperto: il pasto c'è, ma quanto ha mangiato non si sa
        crea_evento("pasto", "2026-12-01T08:00:00+01:00", {"cibi": ["coffee"], "quanto_mangiato": None}),
        crea_evento("alzata_notturna", "2026-12-01T02:00:00+01:00", {"stanze": ["bathroom"]},
                    fine="2026-12-01T02:12:00+01:00"),
        crea_evento("alzata_notturna", "2026-12-01T04:00:00+01:00", {"stanze": ["kitchen"]},
                    fine="2026-12-01T04:06:30+01:00"),
        # ancora in corso: conta, ma senza minuti
        crea_evento("alzata_notturna", "2026-12-01T23:00:00+01:00", {"stanze": ["hall"]}),
        # di giorno: non è un'alzata notturna
        crea_evento("alzata_notturna", "2026-12-01T15:00:00+01:00", {"stanze": ["hall"]},
                    fine="2026-12-01T15:30:00+01:00"),
        crea_evento("caduta", "2026-12-01T10:00:00+01:00", {"secondi_a_terra": 30}),
        crea_evento("uscita", "2026-12-01T11:00:00+01:00", {"zona_id": "porta"}),
        crea_evento("uscita", "2026-12-01T22:15:00+01:00", {"zona_id": "porta"}),
        presa("2026-12-01T08:40:00+01:00", "donepezil"),
    ]
    return eventi, crea_personalizzazione(farmaci=[DONEPEZIL], regole=regole)


def test_report_giornaliero():
    eventi, personalizzazione = eventi_di_una_giornata()
    report = calcola_report_giornaliero(GIORNO, eventi, personalizzazione, DOPO)
    assert report.data == GIORNO
    assert report.acqua_ml == 450.5
    assert report.bevute == 2
    assert report.obiettivo_acqua_ml == 1500
    # in ordine di ora: colazione non misurata, pranzo tutto, cena meno di metà
    assert len(report.pasti) == 3
    assert report.pasti[0].quanto_mangiato is None
    assert report.pasti[1].cibi == ["pasta", "salad"]
    assert report.pasti[1].quanto_mangiato == "tutto"
    assert report.pasti[2].quanto_mangiato == "meno_di_meta"
    assert report.alzate_notturne == 3
    assert report.minuti_fuori_letto_notte == 18.5
    assert report.cadute == 1
    assert report.uscite == 2
    assert report.uscite_in_orario_vietato == 1
    assert report.dosi[0].stato == "in_ritardo"
    assert report.dosi[0].minuti_ritardo == 40
    assert report.simulato is False


def test_giorno_dopo_prende_la_bevuta_dopo_mezzanotte():
    eventi, personalizzazione = eventi_di_una_giornata()
    report = calcola_report_giornaliero(datetime.date(2026, 12, 2), eventi, personalizzazione, DOPO)
    assert report.acqua_ml == 300
    assert report.bevute == 1


def test_report_di_un_giorno_simulato():
    eventi = [crea_evento("caduta", "2026-12-01T10:00:00+01:00", {}, simulato=True)]
    report = calcola_report_giornaliero(GIORNO, eventi, crea_personalizzazione(), DOPO)
    assert report.simulato is True
    assert report.cadute == 1


def test_report_di_un_giorno_vuoto():
    report = calcola_report_giornaliero(GIORNO, [], crea_personalizzazione(farmaci=[DONEPEZIL]), DOPO)
    assert report.acqua_ml == 0
    assert report.pasti == []
    assert report.dosi[0].stato == "saltata"


# --- ore di sonno (API.md, "Ore di sonno") ---

def sonno(inizio: str, fine: str | None):
    return crea_evento("sonno", inizio, {"zona_id": "letto"}, fine=fine)


def test_notte_normale():
    eventi = [sonno("2026-11-30T22:40:00+01:00", "2026-12-01T06:40:00+01:00")]
    report = calcola_report_giornaliero(GIORNO, eventi, crea_personalizzazione(), DOPO)
    assert report.sonno_minuti == 480
    assert report.addormentato_alle == datetime.datetime(2026, 11, 30, 21, 40, tzinfo=datetime.UTC)
    assert report.sveglio_alle == datetime.datetime(2026, 12, 1, 5, 40, tzinfo=datetime.UTC)


def test_notte_a_pezzi_con_un_alzata():
    eventi = [
        sonno("2026-11-30T23:00:00+01:00", "2026-12-01T02:00:00+01:00"),
        crea_evento("alzata_notturna", "2026-12-01T02:00:00+01:00", {"stanze": ["bathroom"]},
                    fine="2026-12-01T02:15:00+01:00"),
        sonno("2026-12-01T02:15:00+01:00", "2026-12-01T06:30:00+01:00"),
    ]
    report = calcola_report_giornaliero(GIORNO, eventi, crea_personalizzazione(), DOPO)
    # il buco dell'alzata non è sonno: 3 ore + 4 ore e 15
    assert report.sonno_minuti == 435
    assert report.alzate_notturne == 1
    assert report.minuti_fuori_letto_notte == 15
    assert report.addormentato_alle == datetime.datetime(2026, 11, 30, 22, 0, tzinfo=datetime.UTC)
    assert report.sveglio_alle == datetime.datetime(2026, 12, 1, 5, 30, tzinfo=datetime.UTC)


def test_nessun_sonno_visto():
    report = calcola_report_giornaliero(GIORNO, [], crea_personalizzazione(), DOPO)
    assert report.sonno_minuti is None
    assert report.addormentato_alle is None
    assert report.sveglio_alle is None


def test_sonno_a_cavallo_della_mezzanotte_conta_nel_giorno_dopo():
    # si addormenta la sera del primo dicembre: è la notte che finisce il 2
    eventi = [
        sonno("2026-12-01T23:30:00+01:00", "2026-12-02T01:00:00+01:00"),
        sonno("2026-12-02T01:10:00+01:00", "2026-12-02T07:00:00+01:00"),
    ]
    personalizzazione = crea_personalizzazione()
    report_del_primo = calcola_report_giornaliero(GIORNO, eventi, personalizzazione, DOPO)
    assert report_del_primo.sonno_minuti is None
    report_del_due = calcola_report_giornaliero(datetime.date(2026, 12, 2), eventi, personalizzazione, DOPO)
    assert report_del_due.sonno_minuti == 90 + 350
    assert report_del_due.addormentato_alle == datetime.datetime(2026, 12, 1, 22, 30, tzinfo=datetime.UTC)


def test_sonno_solo_nella_finestra_della_notte():
    # orari di notte 22:00 → 07:00: contano i pezzi che iniziano dalle 20:00 alle 11:00 (escluse)
    eventi = [
        sonno("2026-11-30T19:30:00+01:00", "2026-11-30T19:50:00+01:00"),
        sonno("2026-11-30T20:00:00+01:00", "2026-11-30T20:30:00+01:00"),
        sonno("2026-12-01T10:30:00+01:00", "2026-12-01T10:45:00+01:00"),
        # il riposino del pomeriggio non è sonno della notte
        sonno("2026-12-01T15:00:00+01:00", "2026-12-01T16:00:00+01:00"),
        # ancora in corso: non ha una durata e non conta
        sonno("2026-12-01T05:00:00+01:00", None),
    ]
    report = calcola_report_giornaliero(GIORNO, eventi, crea_personalizzazione(), DOPO)
    assert report.sonno_minuti == 30 + 15
    assert report.addormentato_alle == datetime.datetime(2026, 11, 30, 19, 0, tzinfo=datetime.UTC)
    assert report.sveglio_alle == datetime.datetime(2026, 12, 1, 9, 45, tzinfo=datetime.UTC)


def test_sonno_con_la_notte_della_personalizzazione():
    # notte tutta dopo la mezzanotte (01:00 → 06:00): la finestra va dalle 23:00 del giorno prima alle 10:00
    personalizzazione = crea_personalizzazione(regole={"orari_notte": {"dalle": "01:00", "alle": "06:00"}})
    eventi = [
        sonno("2026-11-30T22:30:00+01:00", "2026-11-30T22:50:00+01:00"),
        sonno("2026-11-30T23:10:00+01:00", "2026-12-01T06:10:00+01:00"),
    ]
    report = calcola_report_giornaliero(GIORNO, eventi, personalizzazione, DOPO)
    assert report.sonno_minuti == 420


def test_sonno_di_un_giorno_simulato():
    eventi = [crea_evento("sonno", "2026-11-30T22:40:00+01:00", {"zona_id": "letto"},
                          fine="2026-12-01T06:40:00+01:00", simulato=True)]
    report = calcola_report_giornaliero(GIORNO, eventi, crea_personalizzazione(), DOPO)
    assert report.simulato is True


def test_sonno_medio_sulle_notti_viste():
    eventi = [
        sonno("2026-11-30T22:00:00+01:00", "2026-12-01T06:00:00+01:00"),
        sonno("2026-12-01T23:00:00+01:00", "2026-12-02T05:00:00+01:00"),
    ]
    report = calcola_report_periodo("settimanale", GIORNO, datetime.date(2026, 12, 7), eventi,
                                    crea_personalizzazione(), DOPO)
    assert report.giorni[0].sonno_minuti == 480
    assert report.giorni[1].sonno_minuti == 360
    assert report.giorni[2].sonno_minuti is None
    # le notti senza dati non abbassano la media
    assert report.sonno_medio_minuti == 420


def test_sonno_medio_senza_notti_viste():
    report = calcola_report_periodo("settimanale", GIORNO, datetime.date(2026, 12, 7), [], crea_personalizzazione(),
                                    DOPO)
    assert report.sonno_medio_minuti is None


# --- bottiglia dalle 21 alle 21 (API.md, "Livello della bottiglia dalle 21 alle 21") ---

def bevuta_bottiglia(inizio: str, ml: float):
    valori = {"contenitore": "bottiglia", "capienza_ml": 1500, "altezza_contenitore_px": 300,
              "livello_sceso_px": ml / 1500 * 300, "percentuale": ml / 1500 * 100, "ml": ml}
    return crea_evento("bevuta", inizio, valori)


def bottiglia_giorno(livello_inizio: float | None, livello_fine: float | None, piu_persone: bool = False,
                     riempita: bool = False, capienza_ml: float = 1500, contenitore_id: str | None = None,
                     fine: str = "2026-12-01T21:00:00+01:00"):
    """Le 24 ore che finiscono alle 21 del primo dicembre (di base)."""
    inizio = datetime.datetime.fromisoformat(fine) - datetime.timedelta(days=1)
    valori = {"contenitore_id": contenitore_id, "capienza_ml": capienza_ml, "livello_inizio": livello_inizio,
              "livello_fine": livello_fine, "piu_persone": piu_persone, "riempita": riempita}
    return crea_evento("bottiglia_giorno", inizio.isoformat(), valori, fine=fine)


# 500 ml dalla bottiglia e 250 da un bicchiere nel primo dicembre
BEVUTE_DEL_GIORNO = [
    bevuta_bottiglia("2026-12-01T09:00:00+01:00", 300),
    bevuta("2026-12-01T12:00:00+01:00", 250),
    bevuta_bottiglia("2026-12-01T15:00:00+01:00", 200),
]


def test_bottiglia_giorno_valido():
    # calo 90% → 50% di 1500 ml = 600 ml; pesati 0.6 × 600 + 0.4 × 500 = 560; correzione 560 - 500 = 60
    eventi = BEVUTE_DEL_GIORNO + [bottiglia_giorno(90, 50)]
    report = calcola_report_giornaliero(GIORNO, eventi, crea_personalizzazione(), DOPO)
    assert report.correzione_bottiglia_ml == 60
    assert report.acqua_ml == 810
    assert report.bevute == 3
    periodo = calcola_report_periodo("settimanale", GIORNO, datetime.date(2026, 12, 7), eventi,
                                     crea_personalizzazione(), DOPO)
    assert periodo.giorni[0].correzione_bottiglia_ml == 60
    assert periodo.giorni[0].acqua_ml == 810
    assert periodo.giorni[1].correzione_bottiglia_ml is None
    assert periodo.acqua_media_ml == round(810 / 7, 1)


@pytest.mark.parametrize("bottiglia", [
    # una visita: almeno un fotogramma con due o più persone
    bottiglia_giorno(90, 50, piu_persone=True),
    # riempita o cambiata nelle 24 ore
    bottiglia_giorno(90, 50, riempita=True),
    # un livello non letto (bottiglia non visibile alle 21)
    bottiglia_giorno(90, None),
    bottiglia_giorno(None, 50),
    # il livello è salito senza che risulti riempita: lettura sbagliata
    bottiglia_giorno(50, 60),
])
def test_bottiglia_quando_la_regola_non_vale(bottiglia):
    eventi = BEVUTE_DEL_GIORNO + [bottiglia]
    report = calcola_report_giornaliero(GIORNO, eventi, crea_personalizzazione(), DOPO)
    assert report.correzione_bottiglia_ml is None
    assert report.acqua_ml == 750


def test_bevute_da_bicchiere_non_toccate():
    bicchieri = [bevuta("2026-12-01T09:00:00+01:00", 250), bevuta("2026-12-01T13:00:00+01:00", 250)]
    # niente bevute viste dalla bottiglia, ma il livello è sceso del 10%: 150 ml, pesati 0.6 × 150 = 90
    eventi = bicchieri + [bottiglia_giorno(80, 70)]
    report = calcola_report_giornaliero(GIORNO, eventi, crea_personalizzazione(), DOPO)
    assert report.correzione_bottiglia_ml == 90
    assert report.acqua_ml == 500 + 90


def test_correzione_nel_giorno_in_cui_finiscono_le_24_ore():
    # bevuta dalla bottiglia alle 22 del 30 novembre: dentro le 24 ore che finiscono alle 21 del primo dicembre
    eventi = [bevuta_bottiglia("2026-11-30T22:00:00+01:00", 400), bottiglia_giorno(90, 60)]
    personalizzazione = crea_personalizzazione()
    # calo 30% di 1500 = 450 ml; pesati 0.6 × 450 + 0.4 × 400 = 430; correzione 30, il primo dicembre
    primo = calcola_report_giornaliero(GIORNO, eventi, personalizzazione, DOPO)
    assert primo.correzione_bottiglia_ml == 30
    assert primo.acqua_ml == 30
    # la bevuta resta nel giorno in cui è iniziata, senza correzione
    ieri = calcola_report_giornaliero(datetime.date(2026, 11, 30), eventi, personalizzazione, DOPO)
    assert ieri.correzione_bottiglia_ml is None
    assert ieri.acqua_ml == 400


def test_acqua_con_la_correzione_mai_sotto_zero():
    # 1000 ml visti dalla bottiglia la sera prima, ma il livello non è sceso: correzione -600 il giorno dopo
    eventi = [bevuta_bottiglia("2026-11-30T22:00:00+01:00", 1000), bottiglia_giorno(80, 80)]
    report = calcola_report_giornaliero(GIORNO, eventi, crea_personalizzazione(), DOPO)
    assert report.correzione_bottiglia_ml == -600
    assert report.acqua_ml == 0


def test_capienza_della_bottiglia_dalla_personalizzazione():
    personalizzazione = Personalizzazione.model_validate({
        "anziano": {"nome": "Anna"},
        "contenitori": [{"id": "bottiglia-anna", "nome": "Water bottle", "tipo": "bottiglia", "capienza_ml": 2000}],
    })
    riconosciuta = con_regole_del_backend(bottiglia_giorno(90, 50, contenitore_id="bottiglia-anna"), personalizzazione)
    assert riconosciuta.valori.capienza_ml == 2000
    # contenitore che non c'è nella personalizzazione: resta la capienza mandata
    sconosciuta = con_regole_del_backend(bottiglia_giorno(90, 50, contenitore_id="altra"), personalizzazione)
    assert sconosciuta.valori.capienza_ml == 1500
    # calo 40% di 2000 = 800; pesati 0.6 × 800 + 0.4 × 500 = 680; correzione 180
    report = calcola_report_giornaliero(GIORNO, BEVUTE_DEL_GIORNO + [riconosciuta], personalizzazione, DOPO)
    assert report.correzione_bottiglia_ml == 180


# --- agitazione, inattività, bagno (API.md, "Funzioni dalla ricerca su Alzheimer e demenza") ---

def test_agitazione_inattivita_e_bagno_nel_report():
    eventi = [
        crea_evento("agitazione", "2026-12-01T17:00:00+01:00", {"inversioni": 12},
                    fine="2026-12-01T17:20:00+01:00"),
        crea_evento("agitazione", "2026-12-01T18:30:00+01:00", {"inversioni": 6},
                    fine="2026-12-01T18:37:30+01:00"),
        # ancora in corso: non ha minuti
        crea_evento("agitazione", "2026-12-01T19:00:00+01:00", {"inversioni": 3}),
        crea_evento("inattivita", "2026-12-01T13:00:00+01:00", {"ultima_telecamera_id": "cucina"},
                    fine="2026-12-01T16:30:00+01:00"),
        crea_evento("visita_bagno", "2026-12-01T03:10:00+01:00", {"zona_id": "porta-bagno"}),
        crea_evento("visita_bagno", "2026-12-01T10:00:00+01:00", {"zona_id": "porta-bagno"}),
        crea_evento("visita_bagno", "2026-12-01T23:15:00+01:00", {"zona_id": "porta-bagno"}),
        # del giorno dopo
        crea_evento("visita_bagno", "2026-12-02T01:00:00+01:00", {"zona_id": "porta-bagno"}),
    ]
    personalizzazione = crea_personalizzazione()
    report = calcola_report_giornaliero(GIORNO, eventi, personalizzazione, DOPO)
    assert report.agitazione_minuti == 27.5
    assert report.allarmi_inattivita == 1
    assert report.visite_bagno == 3
    # negli orari di notte (22:00 → 07:00): quella delle 3:10 e quella delle 23:15
    assert report.visite_bagno_notte == 2
    periodo = calcola_report_periodo("settimanale", GIORNO, datetime.date(2026, 12, 7), eventi, personalizzazione,
                                     DOPO)
    assert periodo.giorni[0].agitazione_minuti == 27.5
    assert periodo.giorni[0].visite_bagno == 3
    assert periodo.giorni[1].visite_bagno == 1


# --- cambi di routine (API.md, "Cambi di routine") ---

# il periodo confrontato: la settimana dal 7 dicembre, con le 4 settimane prima (dal 9 novembre)
SETTIMANA = datetime.date(2026, 12, 7)
DOPO_LA_SETTIMANA = datetime.datetime(2026, 12, 20, 12, 0, tzinfo=datetime.UTC)


def giornata_tipo(data: datetime.date, bicchieri: int, sveglia: str, agitazione: str | None, bagno: int,
                  bagno_di_notte: int) -> list:
    """Un giorno semplice: bicchieri da 200 ml, sonno dalle 22:30 della sera prima alla sveglia, un'agitazione dalle
    17:00 (fine `agitazione`), visite al bagno di giorno e di notte, un'uscita."""
    giorno = data.isoformat() + "T"
    sera_prima = (data - datetime.timedelta(days=1)).isoformat() + "T"
    eventi = [
        sonno(sera_prima + "22:30:00+01:00", giorno + sveglia + ":00+01:00"),
        crea_evento("uscita", giorno + "10:30:00+01:00", {"zona_id": "porta"}),
    ]
    for numero in range(bicchieri):
        ora = str(9 + numero).zfill(2)
        eventi.append(bevuta(giorno + ora + ":00:00+01:00", 200))
    if agitazione is not None:
        eventi.append(crea_evento("agitazione", giorno + "17:00:00+01:00", {"inversioni": 10},
                                  fine=giorno + agitazione + ":00+01:00"))
    for numero in range(bagno):
        ora = str(9 + numero).zfill(2)
        eventi.append(crea_evento("visita_bagno", giorno + ora + ":30:00+01:00", {"zona_id": "porta-bagno"}))
    for numero in range(bagno_di_notte):
        ora = str(2 + numero).zfill(2)
        eventi.append(crea_evento("visita_bagno", giorno + ora + ":15:00+01:00", {"zona_id": "porta-bagno"}))
    return eventi


def settimane_tipo(dal: datetime.date, giorni: int, bicchieri: int, sveglia: str, agitazione: str | None,
                   bagno: int = 4, bagno_di_notte: int = 0) -> list:
    eventi = []
    for indice in range(giorni):
        data = dal + datetime.timedelta(days=indice)
        eventi.extend(giornata_tipo(data, bicchieri, sveglia, agitazione, bagno, bagno_di_notte))
    return eventi


def cambiamenti(eventi: list, personalizzazione: Personalizzazione | None = None) -> list[tuple[str, str]]:
    if personalizzazione is None:
        personalizzazione = crea_personalizzazione()
    al = SETTIMANA + datetime.timedelta(days=6)
    report = calcola_report_periodo("settimanale", SETTIMANA, al, eventi, personalizzazione, DOPO_LA_SETTIMANA)
    coppie = []
    for cambiamento in report.cambiamenti:
        coppie.append((cambiamento.cosa, cambiamento.testo))
    return coppie


PRIMA_DELLA_SETTIMANA = SETTIMANA - datetime.timedelta(weeks=4)


def test_cambiamenti_veri_con_le_frasi():
    # di solito: 1200 ml, sveglia alle 6:30 (8 ore di sonno), 5 minuti di agitazione
    eventi = settimane_tipo(PRIMA_DELLA_SETTIMANA, 28, 6, "06:30", "17:05")
    # questa settimana: 800 ml, sveglia alle 8:00 (9 ore e mezza), mezz'ora di agitazione
    eventi.extend(settimane_tipo(SETTIMANA, 7, 4, "08:00", "17:30"))
    assert cambiamenti(eventi) == [
        ("sveglia", "Gets up about 1.5 hours later than usual (08:00 instead of 06:30)."),
        ("sonno", "Spends about 1.5 hours more in bed than usual (9.5 h instead of 8 h a night)."),
        ("acqua", "Drinks 33% less water than usual (800 ml instead of 1200 ml a day)."),
        ("agitazione", "Agitated (pacing) more than usual (30 minutes a day instead of 5)."),
    ]
    # nelle case con le unità americane: orologio di 12 ore e once liquide (coordinatore, 09/12)
    americana = crea_personalizzazione().model_copy(update={"unita": "usa"})
    testi = dict(cambiamenti(eventi, americana))
    assert testi["sveglia"] == "Gets up about 1.5 hours later than usual (8:00 AM instead of 6:30 AM)."
    assert testi["acqua"] == "Drinks 33% less water than usual (27 fl oz instead of 41 fl oz a day)."


def test_piccole_differenze_non_sono_cambiamenti():
    eventi = settimane_tipo(PRIMA_DELLA_SETTIMANA, 28, 6, "06:30", "17:05")
    # 1000 ml invece di 1200 (-17%), sveglia 20 minuti prima, 10 minuti di agitazione invece di 5
    eventi.extend(settimane_tipo(SETTIMANA, 7, 5, "06:10", "17:10"))
    assert cambiamenti(eventi) == []


def test_niente_confronto_senza_le_settimane_prima():
    assert cambiamenti(settimane_tipo(SETTIMANA, 7, 2, "09:00", "18:00")) == []
    # una settimana sola prima non basta per sapere com'è di solito
    eventi = settimane_tipo(SETTIMANA - datetime.timedelta(days=7), 7, 6, "06:30", None)
    eventi.extend(settimane_tipo(SETTIMANA, 7, 2, "06:30", None))
    assert cambiamenti(eventi) == []


def test_i_giorni_senza_eventi_non_contano_come_zero():
    # nelle 4 settimane prima la casa ha mandato eventi solo per 15 giorni
    eventi = settimane_tipo(PRIMA_DELLA_SETTIMANA + datetime.timedelta(days=13), 15, 6, "06:30", None)
    eventi.extend(settimane_tipo(SETTIMANA, 7, 6, "06:30", None))
    assert cambiamenti(eventi) == []


def test_oggi_non_conta_nel_confronto():
    eventi = settimane_tipo(PRIMA_DELLA_SETTIMANA, 28, 6, "06:30", None)
    eventi.extend(settimane_tipo(SETTIMANA, 4, 6, "06:30", None))
    # l'11 dicembre alle 9:00 ha bevuto ancora poco: non è un calo dell'acqua
    eventi.append(bevuta("2026-12-11T08:30:00+01:00", 200))
    adesso = datetime.datetime(2026, 12, 11, 8, 0, tzinfo=datetime.UTC)
    report = calcola_report_periodo("settimanale", SETTIMANA, SETTIMANA + datetime.timedelta(days=6), eventi,
                                    crea_personalizzazione(), adesso)
    assert report.cambiamenti == []


def test_bagno_solo_se_le_visite_sono_attive():
    eventi = settimane_tipo(PRIMA_DELLA_SETTIMANA, 28, 6, "06:30", None, bagno=4, bagno_di_notte=0)
    eventi.extend(settimane_tipo(SETTIMANA, 7, 6, "06:30", None, bagno=6, bagno_di_notte=2))
    assert cambiamenti(eventi) == []
    attive = crea_personalizzazione(regole={"visite_bagno_attive": True})
    assert cambiamenti(eventi, attive) == [
        ("bagno", "Goes to the bathroom more often than usual (8 times a day instead of 4)."),
        ("bagno", "Goes to the bathroom more often at night (2 times a night instead of 0)."),
    ]


# --- report di periodo ---

def test_report_settimanale():
    eventi, personalizzazione = eventi_di_una_giornata()
    al = datetime.date(2026, 12, 7)
    report = calcola_report_periodo("settimanale", GIORNO, al, eventi, personalizzazione, DOPO)
    assert len(report.giorni) == 7
    assert report.giorni[0].acqua_ml == 450.5
    assert report.giorni[0].dosi_in_ritardo == 1
    assert report.giorni[0].pasti == 3
    assert report.giorni[0].pasti_meno_di_meta == 1
    assert report.giorni[1].acqua_ml == 300
    assert report.giorni[1].pasti == 0
    assert report.giorni[1].pasti_meno_di_meta == 0
    assert report.acqua_media_ml == round(750.5 / 7, 1)
    # 1 dose presa su 7 previste
    assert report.aderenza_farmaci_percentuale == round(1 / 7 * 100, 1)
    assert report.cadute == 1
    assert report.uscite_in_orario_vietato == 1
    assert report.alzate_notturne_medie == round(3 / 7, 2)


def test_report_di_periodo_senza_giorni_futuri():
    eventi, personalizzazione = eventi_di_una_giornata()
    # il 2 dicembre alle 8:15 di Roma: la dose delle 8 è ancora in attesa e non conta nell'aderenza
    adesso = datetime.datetime(2026, 12, 2, 7, 15, tzinfo=datetime.UTC)
    report = calcola_report_periodo("settimanale", GIORNO, datetime.date(2026, 12, 7), eventi, personalizzazione,
                                    adesso)
    assert len(report.giorni) == 2
    assert report.giorni[1].dosi_previste == 1
    assert report.giorni[1].dosi_saltate == 0
    assert report.aderenza_farmaci_percentuale == 100


def test_aderenza_senza_farmaci():
    report = calcola_report_periodo("settimanale", GIORNO, datetime.date(2026, 12, 7), [], crea_personalizzazione(),
                                    DOPO)
    # nessuna dose da valutare: la web app scrive "nessun dato"
    assert report.aderenza_farmaci_percentuale is None
    assert report.acqua_media_ml == 0


def test_giorni_del_mese():
    assert giorni_del_mese(2028, 2) == (datetime.date(2028, 2, 1), datetime.date(2028, 2, 29))
    assert giorni_del_mese(2026, 12) == (datetime.date(2026, 12, 1), datetime.date(2026, 12, 31))
    with pytest.raises(ValueError):
        giorni_del_mese(2026, 13)


# --- avvisi urgenti (API.md, "Avvisi nella web app") ---

def personalizzazione_uscite(regole_extra: dict | None = None) -> Personalizzazione:
    regole = {"orari_uscita_vietati": [{"dalle": "21:00", "alle": "07:00"}]}
    if regole_extra is not None:
        regole.update(regole_extra)
    return crea_personalizzazione(regole=regole)


USCITA_DI_NOTTE = crea_evento("uscita", "2026-12-01T23:00:00+01:00", {"zona_id": "porta"})


def test_caduta_sempre_avviso():
    caduta = crea_evento("caduta", "2026-12-01T10:00:00+01:00", {})
    assert serve_allarme(caduta, personalizzazione_uscite())
    assert serve_allarme(caduta, None)
    # anche nello storico simulato, che così ha i suoi avvisi nei giorni passati
    simulata = crea_evento("caduta", "2026-12-01T10:00:00+01:00", {}, simulato=True)
    assert serve_allarme(simulata, personalizzazione_uscite())


def test_eventi_non_urgenti_nessun_avviso():
    assert not serve_allarme(bevuta("2026-12-01T09:00:00+01:00", 200), personalizzazione_uscite())


def test_uscita_vietata_avviso():
    assert serve_allarme(USCITA_DI_NOTTE, personalizzazione_uscite())
    di_giorno = crea_evento("uscita", "2026-12-01T11:00:00+01:00", {"zona_id": "porta"})
    assert not serve_allarme(di_giorno, personalizzazione_uscite())
    # senza personalizzazione non si sanno gli orari vietati
    assert not serve_allarme(USCITA_DI_NOTTE, None)


def test_uscita_con_allarme_spento():
    assert not serve_allarme(USCITA_DI_NOTTE, personalizzazione_uscite({"allarme_uscita_attivo": False}))


def test_uscita_durante_la_pausa():
    in_pausa = personalizzazione_uscite({"pausa_fino_a": "2026-12-02T00:00:00+01:00"})
    assert not serve_allarme(USCITA_DI_NOTTE, in_pausa)
    pausa_finita = personalizzazione_uscite({"pausa_fino_a": "2026-12-01T22:00:00+01:00"})
    assert serve_allarme(USCITA_DI_NOTTE, pausa_finita)


INATTIVITA = crea_evento("inattivita", "2026-12-01T13:05:00+01:00", {"ultima_telecamera_id": "cucina"})


def test_inattivita_avviso_solo_se_non_si_e_ancora_rivista():
    assert serve_allarme(INATTIVITA, personalizzazione_uscite())
    assert serve_allarme(INATTIVITA, None)
    # già ricomparsa quando arriva (Marco, 2/12): resta nel registro e nei report, senza avviso
    gia_ricomparsa = crea_evento("inattivita", "2026-12-01T13:05:00+01:00", {"ultima_telecamera_id": "cucina"},
                                 fine="2026-12-01T16:40:00+01:00")
    assert not serve_allarme(gia_ricomparsa, personalizzazione_uscite())


def test_testi_degli_avvisi_con_ora_locale():
    caduta = crea_evento("caduta", "2026-12-01T09:05:00+00:00", {})
    assert frase_avviso_urgente(caduta, personalizzazione_uscite()) == "Possible fall in the kitchen at 10:05"
    testo = frase_avviso_urgente(USCITA_DI_NOTTE, personalizzazione_uscite())
    assert testo == "Left home at 23:00 (not allowed at this time)"
    # nelle case con le unità americane l'orologio di 12 ore, come la web app (coordinatore, 09/12)
    americana = personalizzazione_uscite().model_copy(update={"unita": "usa"})
    assert frase_avviso_urgente(caduta, americana) == "Possible fall in the kitchen at 10:05 AM"
    assert frase_avviso_urgente(USCITA_DI_NOTTE, americana) == "Left home at 11:00 PM (not allowed at this time)"


def test_ore_e_acqua_nelle_unita_della_casa():
    assert ora_scritta(datetime.time(0, 5), "usa") == "12:05 AM"
    assert ora_scritta(datetime.time(12, 0), "usa") == "12:00 PM"
    assert ora_scritta(datetime.time(15, 20), "usa") == "3:20 PM"
    assert ora_scritta(datetime.time(6, 30), "metrico") == "06:30"
    # once liquide intere: 1 fl oz = 29,5735 ml
    assert acqua_in_parole(1200, "usa") == "41 fl oz"
    assert acqua_in_parole(800.4, "metrico") == "800 ml"


def test_testo_di_inattivita_con_la_stanza_dell_ultima_telecamera():
    personalizzazione = crea_personalizzazione()
    personalizzazione.telecamere = [TelecameraPrevista(id="cucina", nome="Kitchen", stanza="living room")]
    testo = frase_avviso_urgente(INATTIVITA, personalizzazione)
    assert testo == "Not seen since 13:05 (last seen in the living room)"
    # senza la telecamera nella personalizzazione resta la stanza dell'evento
    assert frase_avviso_urgente(INATTIVITA, None) == "Not seen since 13:05 (last seen in the kitchen)"


# --- valori che scrive il backend ---

def bevuta_con_contenitore(contenitore_id: str | None):
    # mezza bottiglia vista da lontano: 30 px su 60 px, il programma di casa pensava a una capienza di 1000 ml
    valori = {"contenitore": "bottiglia", "contenitore_id": contenitore_id, "capienza_ml": 1000,
              "altezza_contenitore_px": 60, "livello_sceso_px": 30, "percentuale": 50, "ml": 500}
    return crea_evento("bevuta", "2026-12-01T09:00:00+01:00", valori)


def test_ml_ricalcolati_con_la_capienza_del_contenitore():
    contenitori = [{"id": "bottiglia-anna", "nome": "Water bottle", "tipo": "bottiglia", "capienza_ml": 1500}]
    personalizzazione = Personalizzazione.model_validate({"anziano": {"nome": "Anna"}, "contenitori": contenitori})
    ricalcolata = con_regole_del_backend(bevuta_con_contenitore("bottiglia-anna"), personalizzazione)
    assert ricalcolata.valori.ml == 750
    assert ricalcolata.valori.capienza_ml == 1500
    # contenitore sconosciuto o non riconosciuto: restano i ml del programma di casa
    assert con_regole_del_backend(bevuta_con_contenitore("altro"), personalizzazione).valori.ml == 500
    assert con_regole_del_backend(bevuta_con_contenitore(None), personalizzazione).valori.ml == 500
    assert con_regole_del_backend(bevuta_con_contenitore("bottiglia-anna"), None).valori.ml == 500


def test_ml_stimati_dai_sorsi_non_si_ricalcolano():
    # coordinatore, 09/12: con "stimato" i ml vengono dai sorsi (20 ml a sorso) e non dalla percentuale
    contenitori = [{"id": "bottiglia-anna", "nome": "Water bottle", "tipo": "bottiglia", "capienza_ml": 1500}]
    personalizzazione = Personalizzazione.model_validate({"anziano": {"nome": "Anna"}, "contenitori": contenitori})
    valori = {"contenitore": "bottiglia", "contenitore_id": "bottiglia-anna", "capienza_ml": 1500,
              "altezza_contenitore_px": 60, "livello_sceso_px": 0.8, "percentuale": 1.3, "ml": 40,
              "livello_visibile": False, "stimato": True, "sorsi": 2}
    stimata = con_regole_del_backend(crea_evento("bevuta", "2026-12-01T09:00:00+01:00", valori), personalizzazione)
    assert stimata.valori.ml == 40
    assert stimata.valori.capienza_ml == 1500


def test_uscita_segnata_in_orario_vietato():
    personalizzazione = crea_personalizzazione(regole={"orari_uscita_vietati": [{"dalle": "22:00", "alle": "07:00"}]})
    di_notte = crea_evento("uscita", "2026-12-01T23:00:00+01:00", {"zona_id": "porta"})
    di_giorno = crea_evento("uscita", "2026-12-01T11:00:00+01:00", {"zona_id": "porta"})
    assert di_notte.valori.in_orario_vietato is None
    assert con_regole_del_backend(di_notte, personalizzazione).valori.in_orario_vietato is True
    assert con_regole_del_backend(di_giorno, personalizzazione).valori.in_orario_vietato is False
