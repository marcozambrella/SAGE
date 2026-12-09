"""Test degli avvisi nella web app (contratti/API.md, "Avvisi nella web app"): promemoria delle dosi e dell'acqua
calcolati dagli eventi, ordine e id stabili, la chiamata /demo/avvisi e il cron che tiene sveglio il server.

La casa è a Roma: a dicembre l'ora locale è UTC+1. Gli avvisi urgenti hanno i loro test in test_backend_api.
"""

import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from backend.allarmi import ORE_CASA_ATTIVA, avvisi_del_giorno
from backend.app import app
from backend.archivio import ArchivioDatabase
from backend.coordinatore import coordina
from contratti.configurazione import Personalizzazione
from contratti.eventi import leggi_evento

ROMA = ZoneInfo("Europe/Rome")
GIORNO = datetime.date(2026, 12, 1)
FONTI = [{"telecamera_id": "cucina", "analizzatore": "prova", "confidenza": 0.9}]
DONEPEZIL = {"id": "donepezil", "nome": "Donepezil", "dose": "1 tablet", "orari": ["08:00"]}
TOKEN = "token-di-prova"
TOKEN_CRON = "token-cron-di-prova"


def crea_personalizzazione(farmaci: list[dict], regole: dict | None = None) -> Personalizzazione:
    dati = {"anziano": {"nome": "Anna", "obiettivo_acqua_ml": 1500}, "farmaci": farmaci}
    if regole is not None:
        dati["regole"] = regole
    return Personalizzazione.model_validate(dati)


def evento(id_evento: str, tipo: str, inizio: str, valori: dict, simulato: bool = False) -> dict:
    return {"id": id_evento, "tipo": tipo, "inizio": inizio, "stanza": "kitchen", "confidenza": 0.9,
            "fonti": FONTI, "valori": valori, "simulato": simulato}


def bevuta(id_evento: str, inizio: str, ml: float, simulato: bool = False) -> dict:
    valori = {"contenitore": "bicchiere", "capienza_ml": 250, "altezza_contenitore_px": 100,
              "livello_sceso_px": ml / 250 * 100, "percentuale": ml / 250 * 100, "ml": ml}
    return evento(id_evento, "bevuta", inizio, valori, simulato)


def alle(ora: str, giorno: str = "2026-12-01") -> datetime.datetime:
    return datetime.datetime.fromisoformat(giorno + "T" + ora + ":00+01:00")


def avvisi(eventi: list[dict], adesso: datetime.datetime, farmaci: list[dict] | None = None,
           acqua: bool = False, data: datetime.date = GIORNO) -> list:
    """Gli avvisi del giorno; il promemoria dell'acqua è spento se non serve al test."""
    if farmaci is None:
        farmaci = [DONEPEZIL]
    letti = []
    for dati in eventi:
        letti.append(leggi_evento(dati))
    personalizzazione = crea_personalizzazione(farmaci, {"promemoria_acqua_attivo": acqua})
    return avvisi_del_giorno(data, coordina(letti), [], personalizzazione, adesso)


# un evento vero delle 9: la casa è attiva
ATTIVA = bevuta("b-attiva", "2026-12-01T09:00:00+01:00", 600)


# --- farmaco saltato ---

def test_farmaco_saltato_quando_finisce_la_finestra():
    # la dose delle 8 diventa saltata alle 10:00 (D38)
    assert avvisi([ATTIVA], alle("09:59")) == []
    trovati = avvisi([ATTIVA], alle("10:05"))
    assert len(trovati) == 1
    avviso = trovati[0]
    assert avviso.id == "farmaco_saltato-2026-12-01-donepezil-08:00"
    assert avviso.tipo == "farmaco_saltato"
    assert avviso.urgente is False
    assert avviso.ora == alle("10:00")
    assert avviso.testo == "Donepezil 08:00 was not taken"
    assert avviso.evento_id is None
    # lo stesso a ogni lettura, anche giorni dopo
    assert avvisi([ATTIVA], alle("09:00", "2026-12-05")) == trovati


def test_niente_avviso_se_la_dose_e_presa():
    presa = evento("f1", "farmaco", "2026-12-01T08:20:00+01:00",
                   {"farmaco_id": "donepezil", "portapillole_aperto": True, "mano_alla_bocca": True})
    assert avvisi([ATTIVA, presa], alle("12:00")) == []


def test_niente_promemoria_se_la_casa_non_manda_eventi_veri():
    assert ORE_CASA_ATTIVA == 24
    # l'ultimo evento vero è di più di 24 ore prima della fine della finestra
    vecchio = bevuta("b0", "2026-11-30T09:00:00+01:00", 600)
    assert avvisi([vecchio], alle("12:00")) == []
    # un evento simulato del giorno prima non basta: la casa demo senza eventi veri non ha promemoria
    simulato_ieri = bevuta("b1", "2026-11-30T20:00:00+01:00", 600, simulato=True)
    assert avvisi([simulato_ieri], alle("12:00")) == []


def test_promemoria_nei_giorni_dello_storico_simulato():
    simulata = bevuta("b1", "2026-12-01T18:00:00+01:00", 600, simulato=True)
    trovati = avvisi([simulata], alle("09:00", "2026-12-03"))
    assert len(trovati) == 1
    assert trovati[0].testo == "Donepezil 08:00 was not taken"


def test_dose_della_sera_saltata_dopo_mezzanotte():
    memantine = {"id": "memantine", "nome": "Memantine", "dose": "1 tablet", "orari": ["23:00"]}
    sera = bevuta("b1", "2026-12-01T22:00:00+01:00", 600)
    # la finestra delle 23:00 finisce all'1:00 del giorno dopo: l'avviso è di quel giorno
    adesso = alle("12:00", "2026-12-02")
    assert avvisi([sera], adesso, farmaci=[memantine]) == []
    trovati = avvisi([sera], adesso, farmaci=[memantine], data=datetime.date(2026, 12, 2))
    assert len(trovati) == 1
    assert trovati[0].id == "farmaco_saltato-2026-12-01-memantine-23:00"
    assert trovati[0].ora == alle("01:00", "2026-12-02")


# --- poca acqua ---

def solo_acqua(trovati: list) -> list:
    scelti = []
    for avviso in trovati:
        if avviso.tipo == "acqua_poca":
            scelti.append(avviso)
    return scelti


def test_acqua_poca_alle_16_se_ha_bevuto_meno_di_meta():
    poca = [bevuta("b1", "2026-12-01T09:00:00+01:00", 250), bevuta("b2", "2026-12-01T13:00:00+01:00", 250)]
    assert solo_acqua(avvisi(poca, alle("15:59"), acqua=True)) == []
    trovati = solo_acqua(avvisi(poca, alle("16:00"), acqua=True))
    assert len(trovati) == 1
    assert trovati[0].id == "acqua_poca-2026-12-01"
    assert trovati[0].urgente is False
    assert trovati[0].ora == alle("16:00")
    assert trovati[0].testo == "Drank 500 ml of 1500 ml today: remind Anna to drink"
    # uno solo al giorno: quello che beve dopo le 16 non lo cambia
    dopo = poca + [bevuta("b3", "2026-12-01T16:30:00+01:00", 250), bevuta("b4", "2026-12-01T17:00:00+01:00", 250)]
    assert solo_acqua(avvisi(dopo, alle("21:00"), acqua=True)) == trovati


def test_niente_acqua_poca_se_ha_bevuto_meta_o_promemoria_spento_o_casa_spenta():
    abbastanza = [bevuta("b1", "2026-12-01T09:00:00+01:00", 500), bevuta("b2", "2026-12-01T13:00:00+01:00", 250)]
    assert solo_acqua(avvisi(abbastanza, alle("16:10"), acqua=True)) == []
    poca = [bevuta("b1", "2026-12-01T09:00:00+01:00", 250)]
    assert solo_acqua(avvisi(poca, alle("16:10"), acqua=False)) == []
    # nessun evento vero nelle 24 ore prima delle 16
    assert solo_acqua(avvisi([], alle("16:10"), acqua=True)) == []


def test_acqua_poca_senza_la_bottiglia_delle_21():
    poca = [bevuta("b1", "2026-12-01T09:00:00+01:00", 250), bevuta("b2", "2026-12-01T13:00:00+01:00", 250)]
    # alle 21 il livello dice che ha bevuto 900 ml dalla bottiglia: alle 16 quella lettura non c'era ancora
    bottiglia = evento("bg1", "bottiglia_giorno", "2026-11-30T21:00:00+01:00", {
        "capienza_ml": 1500, "livello_inizio": 90, "livello_fine": 30, "piu_persone": False, "riempita": False})
    bottiglia["fine"] = "2026-12-01T21:00:00+01:00"
    trovati = solo_acqua(avvisi(poca + [bottiglia], alle("22:00"), acqua=True))
    assert len(trovati) == 1
    assert trovati[0].testo == "Drank 500 ml of 1500 ml today: remind Anna to drink"


def test_testi_nelle_unita_americane():
    # coordinatore, 09/12: once liquide e orologio di 12 ore nelle case con unita "usa", come la web app
    letti = []
    for dati in [bevuta("b1", "2026-12-01T09:00:00+01:00", 250), bevuta("b2", "2026-12-01T13:00:00+01:00", 250)]:
        letti.append(leggi_evento(dati))
    personalizzazione = crea_personalizzazione([DONEPEZIL], {"promemoria_acqua_attivo": True})
    personalizzazione = personalizzazione.model_copy(update={"unita": "usa"})
    testi = []
    for avviso in avvisi_del_giorno(GIORNO, coordina(letti), [], personalizzazione, alle("16:00")):
        testi.append(avviso.testo)
    assert testi == ["Donepezil 8:00 AM was not taken", "Drank 17 fl oz of 51 fl oz today: remind Anna to drink"]


def test_avvisi_in_ordine_di_ora():
    caduta = leggi_evento(evento("c1", "caduta", "2026-12-01T12:00:00+01:00", {}))
    eventi = [leggi_evento(ATTIVA), caduta]
    personalizzazione = crea_personalizzazione([DONEPEZIL])
    trovati = avvisi_del_giorno(GIORNO, coordina(eventi), ["c1"], personalizzazione, alle("17:00"))
    tipi = []
    for avviso in trovati:
        tipi.append(avviso.tipo)
    # dose saltata alle 10, caduta alle 12, poca acqua alle 16
    assert tipi == ["farmaco_saltato", "caduta", "acqua_poca"]


# --- chiamate ---

@pytest.fixture
def client(tmp_path):
    app.state.archivio = ArchivioDatabase(str(tmp_path / "prova.sqlite3"))
    app.state.token_casa = TOKEN
    app.state.token_cron = TOKEN_CRON
    return TestClient(app)


def ore_16_e_10() -> datetime.datetime:
    return datetime.datetime(2025, 12, 1, 16, 10, tzinfo=ROMA)


def test_avvisi_di_oggi_e_acqua_una_volta_sola_anche_dopo_un_riavvio(client, monkeypatch, tmp_path):
    monkeypatch.setattr("backend.app.adesso", ore_16_e_10)
    personalizzazione = crea_personalizzazione([]).model_dump(mode="json")
    con_token = {"Authorization": "Bearer " + TOKEN}
    client.put("/programma-casa/personalizzazione", json=personalizzazione, headers=con_token)
    poca = bevuta("b1", "2025-12-01T10:00:00+01:00", 125)
    client.post("/programma-casa/eventi", json=[poca], headers=con_token)
    # senza data: oggi nel fuso della casa
    oggi = client.get("/demo/avvisi").json()
    assert oggi == [{
        "id": "acqua_poca-2025-12-01", "tipo": "acqua_poca", "urgente": False, "ora": "2025-12-01T16:00:00+01:00",
        "testo": "Drank 125 ml of 1500 ml today: remind Anna to drink", "evento_id": None,
    }]
    assert client.get("/demo/avvisi", params={"data": "2025-12-01"}).json() == oggi
    # il server si riavvia (nuova connessione allo stesso database): lo stesso avviso, una volta sola
    app.state.archivio = ArchivioDatabase(str(tmp_path / "prova.sqlite3"))
    assert client.get("/demo/avvisi").json() == oggi
    assert client.get("/demo/avvisi", params={"data": "2025-11-30"}).json() == []


def test_avvisi_senza_casa_configurata(client):
    assert client.get("/demo/avvisi", params={"data": "2025-12-01"}).json() == []


def test_cron_tiene_sveglio_il_server_con_il_suo_token(client):
    assert client.post("/cron/controlli").status_code == 401
    con_token_casa = {"Authorization": "Bearer " + TOKEN}
    assert client.post("/cron/controlli", headers=con_token_casa).status_code == 401
    con_token = {"Authorization": "Bearer " + TOKEN_CRON}
    assert client.post("/cron/controlli", headers=con_token).json() == {"sveglio": True}
