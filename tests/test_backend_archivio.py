"""Test dell'archivio: gli stessi su SQLite e su PostgreSQL (D36).

SQLite gira sempre, in un file temporaneo. PostgreSQL solo se la variabile SAGE_POSTGRES_DI_PROVA contiene l'indirizzo
di un database di prova (che viene svuotato!), per esempio un secondo database su Neon; altrimenti quei test sono
saltati.
"""

import datetime
import os
import sqlite3

import psycopg
import pytest
from pydantic import TypeAdapter

from backend.archivio import CASA_DEMO, ArchivioDatabase
from contratti.account import InserimentoAMano
from contratti.configurazione import Personalizzazione
from contratti.eventi import LETTORE_EVENTO, leggi_evento

POSTGRES_DI_PROVA = os.environ.get("SAGE_POSTGRES_DI_PROVA", "")
# anche quelle vecchie, senza casa_id (fino al 06/12)
TABELLE = ["personalizzazione", "eventi_grezzi", "foto", "allarmi_mandati", "personalizzazioni", "grezzi", "foto_prova",
           "allarmi", "sessioni", "inserimenti", "abitazioni", "utenti", "foto_farmaci"]
FONTI = [{"telecamera_id": "cucina", "analizzatore": "prova", "confidenza": 0.9}]
FOTO = b"\xff\xd8\xff\xe0finto jpeg"
LETTORE_INSERIMENTO = TypeAdapter(InserimentoAMano)
# le tabelle del database online fino al 06/12 (archivio.py di main c45327c)
TABELLE_VECCHIE = [
    "CREATE TABLE personalizzazione (id INTEGER PRIMARY KEY, dati TEXT NOT NULL)",
    "CREATE TABLE eventi_grezzi (id TEXT PRIMARY KEY, tipo TEXT NOT NULL, inizio_utc TEXT NOT NULL, dati TEXT NOT NULL)",
    "CREATE TABLE allarmi_mandati (id_grezzo TEXT PRIMARY KEY)",
]


@pytest.fixture(params=["sqlite", "postgres"])
def archivio(request, tmp_path):
    if request.param == "sqlite":
        return ArchivioDatabase(str(tmp_path / "prova.sqlite3"))
    if POSTGRES_DI_PROVA == "":
        pytest.skip("SAGE_POSTGRES_DI_PROVA non impostata")
    # si riparte da tabelle vuote
    with psycopg.connect(POSTGRES_DI_PROVA) as connessione:
        for tabella in TABELLE:
            connessione.execute("DROP TABLE IF EXISTS " + tabella)
    return ArchivioDatabase(POSTGRES_DI_PROVA)


def personalizzazione(nome: str, attivo: bool = True) -> Personalizzazione:
    return Personalizzazione.model_validate({"anziano": {"nome": nome}, "regole": {"allarme_uscita_attivo": attivo}})


def evento(id_evento: str, tipo: str, inizio: str, valori: dict):
    dati = {"id": id_evento, "tipo": tipo, "inizio": inizio, "stanza": "kitchen", "confidenza": 0.9,
            "fonti": FONTI, "valori": valori}
    return leggi_evento(dati)


def ids(eventi: list) -> list[str]:
    risultato = []
    for letto in eventi:
        risultato.append(letto.id)
    return risultato


def test_personalizzazione(archivio):
    assert archivio.leggi_personalizzazione(CASA_DEMO) is None
    archivio.salva_personalizzazione(CASA_DEMO, personalizzazione("Anna"))
    assert archivio.leggi_personalizzazione(CASA_DEMO).anziano.nome == "Anna"
    archivio.salva_personalizzazione(CASA_DEMO, personalizzazione("Bruno"))
    assert archivio.leggi_personalizzazione(CASA_DEMO).anziano.nome == "Bruno"


def test_allarme_uscita_salvato_com_e_arrivato(archivio):
    archivio.salva_personalizzazione(CASA_DEMO, personalizzazione("Anna", attivo=False))
    assert archivio.leggi_personalizzazione(CASA_DEMO).regole.allarme_uscita_attivo is False
    # una personalizzazione nuova cambia anche l'allarme uscita: non c'è più nessun altro che lo decide sul backend
    archivio.salva_personalizzazione(CASA_DEMO, personalizzazione("Anna", attivo=True))
    assert archivio.leggi_personalizzazione(CASA_DEMO).regole.allarme_uscita_attivo is True


def test_eventi_nuovi_una_volta_sola(archivio):
    prima = evento("a", "caduta", "2026-12-01T10:00:00+01:00", {})
    seconda = evento("b", "caduta", "2026-12-01T11:00:00+01:00", {})
    assert archivio.aggiungi_grezzi(CASA_DEMO, [prima, seconda], [None, None]) == [True, True]
    assert archivio.aggiungi_grezzi(CASA_DEMO, [seconda], [None]) == [False]
    # doppione dentro la stessa lista
    terza = evento("c", "caduta", "2026-12-01T12:00:00+01:00", {})
    assert archivio.aggiungi_grezzi(CASA_DEMO, [terza, terza], [None, None]) == [True, False]
    assert len(archivio.leggi_grezzi(CASA_DEMO, None, None, None)) == 3


def test_evento_riletto_uguale_senza_foto(archivio):
    originale = evento("b1", "bevuta", "2026-12-01T09:00:00+01:00", {
        "contenitore": "bottiglia", "capienza_ml": 2000, "altezza_contenitore_px": 100, "livello_sceso_px": 10,
        "percentuale": 10, "ml": 200})
    originale = originale.model_copy(update={"foto_prova": "base64 qualsiasi", "simulato": True})
    archivio.aggiungi_grezzi(CASA_DEMO, [originale], [FOTO])
    riletto = archivio.leggi_grezzi(CASA_DEMO, None, None, None)[0]
    # così com'è, ma la foto sta nella sua tabella e ha_foto lo dice
    assert riletto == originale.model_copy(update={"foto_prova": None, "ha_foto": True})
    assert archivio.leggi_grezzo(CASA_DEMO, "b1") == riletto
    assert archivio.leggi_grezzo(CASA_DEMO, "altro") is None
    # il fuso orario con cui è arrivato resta
    assert riletto.inizio.isoformat() == "2026-12-01T09:00:00+01:00"


def test_eventi_filtrati_e_in_ordine_di_tempo(archivio):
    eventi = [
        # 07:30 UTC
        evento("dopo", "caduta", "2026-12-01T07:30:00+00:00", {}),
        # 07:00 UTC, scritto con il fuso di Roma
        evento("prima", "caduta", "2026-12-01T08:00:00+01:00", {}),
        evento("uscita", "uscita", "2026-12-01T07:15:00+00:00", {"zona_id": "porta"}),
        evento("giorno-dopo", "caduta", "2026-12-02T07:00:00+00:00", {}),
    ]
    archivio.aggiungi_grezzi(CASA_DEMO, eventi, [None, None, None, None])
    assert ids(archivio.leggi_grezzi(CASA_DEMO, None, None, None)) == ["prima", "uscita", "dopo", "giorno-dopo"]
    dal = datetime.datetime(2026, 12, 1, 7, 15, tzinfo=datetime.UTC)
    al = datetime.datetime(2026, 12, 2, 7, 0, tzinfo=datetime.UTC)
    # dal compreso, al escluso
    assert ids(archivio.leggi_grezzi(CASA_DEMO, dal, al, None)) == ["uscita", "dopo"]
    assert ids(archivio.leggi_grezzi(CASA_DEMO, None, al, "caduta")) == ["prima", "dopo"]


def test_foto(archivio):
    con_foto = evento("c1", "caduta", "2026-12-01T10:00:00+01:00", {})
    archivio.aggiungi_grezzi(CASA_DEMO, [con_foto], [FOTO])
    assert archivio.leggi_foto(CASA_DEMO, "c1") == FOTO
    assert archivio.leggi_foto(CASA_DEMO, "altro") is None
    # un evento rimandato con un'altra foto non la cambia
    archivio.aggiungi_grezzi(CASA_DEMO, [con_foto], [b"altra foto"])
    assert archivio.leggi_foto(CASA_DEMO, "c1") == FOTO


def test_primo_e_ultimo_inizio(archivio):
    assert archivio.inizio_primo_e_ultimo(CASA_DEMO) == (None, None)
    eventi = [
        evento("b", "caduta", "2026-12-03T10:00:00+01:00", {}),
        evento("a", "caduta", "2026-12-01T10:00:00+01:00", {}),
    ]
    archivio.aggiungi_grezzi(CASA_DEMO, eventi, [None, None])
    primo, ultimo = archivio.inizio_primo_e_ultimo(CASA_DEMO)
    assert primo == datetime.datetime(2026, 12, 1, 9, 0, tzinfo=datetime.UTC)
    assert ultimo == datetime.datetime(2026, 12, 3, 9, 0, tzinfo=datetime.UTC)


def test_grezzi_con_allarme(archivio):
    assert archivio.grezzi_con_allarme(CASA_DEMO, []) == []
    assert archivio.grezzi_con_allarme(CASA_DEMO, ["a", "b"]) == []
    archivio.segna_allarme(CASA_DEMO, "b")
    archivio.segna_allarme(CASA_DEMO, "b")
    assert archivio.grezzi_con_allarme(CASA_DEMO, ["a", "b"]) == ["b"]
    assert archivio.grezzi_con_allarme(CASA_DEMO, ["c"]) == []


def test_dati_restano_dopo_un_riavvio(tmp_path):
    percorso = str(tmp_path / "prova.sqlite3")
    primo = ArchivioDatabase(percorso)
    primo.salva_personalizzazione(CASA_DEMO, personalizzazione("Anna"))
    primo.aggiungi_grezzi(CASA_DEMO, [evento("c1", "caduta", "2026-12-01T10:00:00+01:00", {})], [None])
    secondo = ArchivioDatabase(percorso)
    assert secondo.leggi_personalizzazione(CASA_DEMO).anziano.nome == "Anna"
    assert len(secondo.leggi_grezzi(CASA_DEMO, None, None, None)) == 1


# --- più case (Marco, 06/12) ---

def test_case_separate(archivio):
    altra = archivio.crea_casa("codice-altra")
    # la casa demo è la 1, le nuove partono da 2
    assert altra >= 2
    archivio.salva_personalizzazione(altra, personalizzazione("Bruno"))
    assert archivio.leggi_personalizzazione(CASA_DEMO) is None
    # lo stesso id di evento in due case: sono due eventi diversi
    stesso = evento("x", "caduta", "2026-12-01T10:00:00+01:00", {})
    assert archivio.aggiungi_grezzi(CASA_DEMO, [stesso], [FOTO]) == [True]
    assert archivio.aggiungi_grezzi(altra, [stesso], [None]) == [True]
    assert archivio.leggi_foto(altra, "x") is None
    archivio.segna_allarme(altra, "x")
    assert archivio.grezzi_con_allarme(CASA_DEMO, ["x"]) == []
    assert len(archivio.leggi_grezzi(altra, None, None, None)) == 1


def test_utenti_sessioni_e_casa(archivio):
    anna = archivio.crea_utente("anna@esempio.it", "Anna", "sale$impronta", None)
    assert archivio.utente_per_email("anna@esempio.it").id == anna
    assert archivio.utente_per_email("altro@esempio.it") is None
    assert archivio.utente(anna).casa_id is None
    archivio.collega_google(anna, "sub-1")
    assert archivio.utente_per_google("sub-1").id == anna

    adesso = datetime.datetime(2026, 12, 6, 12, 0, tzinfo=datetime.UTC)
    archivio.crea_sessione("impronta-s", anna, adesso + datetime.timedelta(days=30))
    assert archivio.utente_della_sessione("impronta-s", adesso) == anna
    assert archivio.utente_della_sessione("impronta-s", adesso + datetime.timedelta(days=31)) is None
    archivio.cancella_sessione("impronta-s")
    assert archivio.utente_della_sessione("impronta-s", adesso) is None

    casa_id = archivio.crea_casa("codice-1")
    archivio.metti_nella_casa(anna, casa_id)
    assert archivio.casa_del_codice("codice-1") == casa_id
    archivio.cambia_codice_invito(casa_id, "codice-2")
    assert archivio.casa_del_codice("codice-1") is None
    archivio.cambia_impronta_token(casa_id, "impronta-token")
    assert archivio.casa_del_token("impronta-token") == casa_id
    assert archivio.casa(casa_id).ultimo_contatto is None
    archivio.segna_contatto(casa_id, adesso)
    assert archivio.casa(casa_id).ultimo_contatto == adesso
    bruno = archivio.crea_utente("bruno@esempio.it", "Bruno", None, "sub-2")
    archivio.metti_nella_casa(bruno, casa_id)
    nomi = []
    for membro in archivio.membri(casa_id):
        nomi.append(membro.nome)
    assert nomi == ["Anna", "Bruno"]


def test_cancella_casa_con_i_dati(archivio):
    casa_id = archivio.crea_casa("codice")
    anna = archivio.crea_utente("anna@esempio.it", "Anna", None, None)
    archivio.metti_nella_casa(anna, casa_id)
    archivio.salva_personalizzazione(casa_id, personalizzazione("Anna"))
    archivio.aggiungi_grezzi(casa_id, [evento("x", "caduta", "2026-12-01T10:00:00+01:00", {})], [FOTO])
    archivio.salva_foto_farmaco(casa_id, "f1", FOTO)
    archivio.aggiungi_grezzi(CASA_DEMO, [evento("y", "caduta", "2026-12-01T10:00:00+01:00", {})], [None])
    archivio.cancella_casa(casa_id)
    assert archivio.casa(casa_id) is None
    assert archivio.leggi_personalizzazione(casa_id) is None
    assert archivio.leggi_grezzi(casa_id, None, None, None) == []
    assert archivio.leggi_foto_farmaco(casa_id, "f1") is None
    assert archivio.utente(anna).casa_id is None
    # la casa demo non si tocca
    assert len(archivio.leggi_grezzi(CASA_DEMO, None, None, None)) == 1
    with pytest.raises(ValueError):
        archivio.cancella_casa(CASA_DEMO)
    archivio.cancella_utente(anna)
    assert archivio.utente(anna) is None


def test_foto_farmaci(archivio):
    casa_id = archivio.crea_casa("codice")
    archivio.salva_foto_farmaco(casa_id, "f1", FOTO)
    archivio.salva_foto_farmaco(casa_id, "f2", b"seconda")
    archivio.salva_foto_farmaco(casa_id, "f2", b"seconda nuova")
    assert archivio.leggi_foto_farmaco(casa_id, "f2") == b"seconda nuova"
    assert archivio.leggi_foto_farmaco(CASA_DEMO, "f1") is None
    archivio.tieni_solo_foto_farmaci(casa_id, ["f2"])
    assert archivio.leggi_foto_farmaco(casa_id, "f1") is None
    assert archivio.leggi_foto_farmaco(casa_id, "f2") == b"seconda nuova"
    archivio.tieni_solo_foto_farmaci(casa_id, [])
    assert archivio.leggi_foto_farmaco(casa_id, "f2") is None


def test_inserimenti(archivio):
    casa_id = archivio.crea_casa("codice")
    dopo = LETTORE_INSERIMENTO.validate_python({"id": "b", "tipo": "bevuta", "giorno": "2026-12-01", "ora": "18:00",
                                                "ml": 200})
    prima = LETTORE_INSERIMENTO.validate_python({"id": "a", "tipo": "pasto", "giorno": "2026-12-01", "ora": "12:30",
                                                 "quanto": "meta"})
    altro_giorno = LETTORE_INSERIMENTO.validate_python({"id": "c", "tipo": "bevuta", "giorno": "2026-12-03",
                                                        "ora": "08:00", "ml": 100})
    archivio.salva_inserimento(casa_id, dopo)
    archivio.salva_inserimento(casa_id, prima)
    archivio.salva_inserimento(casa_id, altro_giorno)
    assert ids(archivio.leggi_inserimenti(casa_id, "2026-12-01", "2026-12-01")) == ["a", "b"]
    assert ids(archivio.leggi_inserimenti(casa_id, "2026-12-01", "2026-12-03")) == ["a", "b", "c"]
    assert archivio.leggi_inserimenti(CASA_DEMO, "2026-12-01", "2026-12-03") == []
    # stesso id: lo sostituisce
    archivio.salva_inserimento(casa_id, dopo.model_copy(update={"ml": 300}))
    assert archivio.leggi_inserimenti(casa_id, "2026-12-01", "2026-12-01")[1].ml == 300
    archivio.cancella_inserimento(casa_id, "a")
    assert ids(archivio.leggi_inserimenti(casa_id, "2026-12-01", "2026-12-01")) == ["b"]


@pytest.mark.parametrize("database", ["sqlite", "postgres"])
def test_migrazione_dalle_tabelle_vecchie(database, tmp_path):
    # un database come quello online fino al 06/12: una sola casa, tabelle senza casa_id
    if database == "sqlite":
        indirizzo = str(tmp_path / "vecchio.sqlite3")
        vecchio = sqlite3.connect(indirizzo)
        segnaposto = "?"
        tabella_foto = "CREATE TABLE foto (id_grezzo TEXT PRIMARY KEY, jpeg BLOB NOT NULL)"
    else:
        if POSTGRES_DI_PROVA == "":
            pytest.skip("SAGE_POSTGRES_DI_PROVA non impostata")
        indirizzo = POSTGRES_DI_PROVA
        vecchio = psycopg.connect(indirizzo)
        for tabella in TABELLE:
            vecchio.execute("DROP TABLE IF EXISTS " + tabella)
        segnaposto = "%s"
        tabella_foto = "CREATE TABLE foto (id_grezzo TEXT PRIMARY KEY, jpeg BYTEA NOT NULL)"
    for istruzione in TABELLE_VECCHIE:
        vecchio.execute(istruzione)
    vecchio.execute(tabella_foto)
    caduta = evento("c1", "caduta", "2026-12-01T10:00:00+01:00", {})
    righe = [
        ("INSERT INTO personalizzazione (id, dati) VALUES (1, ?)", (personalizzazione("Anna").model_dump_json(),)),
        ("INSERT INTO eventi_grezzi (id, tipo, inizio_utc, dati) VALUES (?, ?, ?, ?)",
         ("c1", "caduta", "2026-12-01T09:00:00.000000", LETTORE_EVENTO.dump_json(caduta).decode())),
        ("INSERT INTO foto (id_grezzo, jpeg) VALUES (?, ?)", ("c1", FOTO)),
        ("INSERT INTO allarmi_mandati (id_grezzo) VALUES (?)", ("c1",)),
    ]
    for sql, parametri in righe:
        vecchio.execute(sql.replace("?", segnaposto), parametri)
    vecchio.commit()
    vecchio.close()

    archivio = ArchivioDatabase(indirizzo)
    assert archivio.leggi_personalizzazione(CASA_DEMO).anziano.nome == "Anna"
    assert ids(archivio.leggi_grezzi(CASA_DEMO, None, None, None)) == ["c1"]
    assert archivio.leggi_foto(CASA_DEMO, "c1") == FOTO
    assert archivio.grezzi_con_allarme(CASA_DEMO, ["c1"]) == ["c1"]
    assert not archivio.esiste_tabella("eventi_grezzi")
    # al riavvio dopo non succede niente di nuovo, e le case nuove non prendono l'id della demo
    di_nuovo = ArchivioDatabase(indirizzo)
    assert len(di_nuovo.leggi_grezzi(CASA_DEMO, None, None, None)) == 1
    assert di_nuovo.crea_casa("codice") == 2
