"""Dove il backend tiene i dati della casa demo: personalizzazione, eventi grezzi, foto di prova e i grezzi che hanno
fatto nascere un avviso urgente.

Si salvano gli eventi grezzi così come arrivano dal programma di casa (API.md, "Coordinamento degli eventi"): gli
eventi coordinati li calcola coordinatore.py a ogni lettura.

SQLite in sviluppo e PostgreSQL online (D12), con sqlite3 e psycopg scritti a mano (D36). L'SQL è scritto una volta
sola con i segnaposto "?" di sqlite3: per PostgreSQL diventano "%s" (adatta). Le tabelle sono le stesse sui due
database; cambia solo il tipo dei byte delle foto (BLOB / BYTEA). L'evento è salvato come JSON in una colonna.

Si apre una connessione nuova per ogni operazione: niente connessioni condivise tra le richieste e niente
connessioni scadute quando Neon si sospende dopo qualche minuto senza query.
"""

import datetime
import sqlite3

import psycopg

from contratti.configurazione import Personalizzazione
from contratti.eventi import LETTORE_EVENTO, EventoBase

TABELLE = [
    # una riga sola (id = 1): c'è una sola casa, la casa demo (D27)
    "CREATE TABLE IF NOT EXISTS personalizzazione (id INTEGER PRIMARY KEY, dati TEXT NOT NULL)",
    # inizio_utc: testo a lunghezza fissa in UTC, così l'ordine alfabetico è l'ordine nel tempo
    "CREATE TABLE IF NOT EXISTS eventi_grezzi (id TEXT PRIMARY KEY, tipo TEXT NOT NULL, inizio_utc TEXT NOT NULL, "
    "dati TEXT NOT NULL)",
    "CREATE INDEX IF NOT EXISTS eventi_grezzi_per_inizio ON eventi_grezzi (inizio_utc)",
    # il grezzo che ha fatto nascere un avviso urgente: un avviso per evento coordinato, anche se i doppioni arrivano
    # dopo (API.md, "Avvisi nella web app")
    "CREATE TABLE IF NOT EXISTS allarmi_mandati (id_grezzo TEXT PRIMARY KEY)",
]
TABELLA_FOTO_SQLITE = "CREATE TABLE IF NOT EXISTS foto (id_grezzo TEXT PRIMARY KEY, jpeg BLOB NOT NULL)"
TABELLA_FOTO_POSTGRES = "CREATE TABLE IF NOT EXISTS foto (id_grezzo TEXT PRIMARY KEY, jpeg BYTEA NOT NULL)"

LEGGI_PERSONALIZZAZIONE = "SELECT dati FROM personalizzazione WHERE id = 1"
SCRIVI_PERSONALIZZAZIONE = (
    "INSERT INTO personalizzazione (id, dati) VALUES (1, ?) ON CONFLICT (id) DO UPDATE SET dati = excluded.dati"
)
# un id già visto viene ignorato (API.md): il numero di righe inserite dice se l'evento è nuovo
NUOVO_GREZZO = (
    "INSERT INTO eventi_grezzi (id, tipo, inizio_utc, dati) VALUES (?, ?, ?, ?) ON CONFLICT (id) DO NOTHING"
)
LEGGI_GREZZO = "SELECT dati FROM eventi_grezzi WHERE id = ?"
# senza bottiglia_giorno: comincia alle 21 del giorno prima e allargherebbe il periodo di un giorno quasi vuoto
PRIMO_E_ULTIMO = "SELECT MIN(inizio_utc), MAX(inizio_utc) FROM eventi_grezzi WHERE tipo <> 'bottiglia_giorno'"
NUOVA_FOTO = "INSERT INTO foto (id_grezzo, jpeg) VALUES (?, ?) ON CONFLICT (id_grezzo) DO NOTHING"
LEGGI_FOTO = "SELECT jpeg FROM foto WHERE id_grezzo = ?"
NUOVO_ALLARME = "INSERT INTO allarmi_mandati (id_grezzo) VALUES (?) ON CONFLICT (id_grezzo) DO NOTHING"


FORMATO_UTC = "%Y-%m-%dT%H:%M:%S.%f"


def testo_utc(momento: datetime.datetime) -> str:
    """Il momento in UTC come testo a lunghezza fissa (es. 2026-12-01T07:05:00.000000)."""
    return momento.astimezone(datetime.UTC).strftime(FORMATO_UTC)


def momento_da_testo_utc(testo: str) -> datetime.datetime:
    return datetime.datetime.strptime(testo, FORMATO_UTC).replace(tzinfo=datetime.UTC)


def e_postgres(indirizzo: str) -> bool:
    return indirizzo.startswith("postgresql://") or indirizzo.startswith("postgres://")


class ArchivioDatabase:
    def __init__(self, indirizzo: str) -> None:
        """indirizzo: "postgresql://..." (Neon) oppure il percorso di un file SQLite. Crea le tabelle che mancano."""
        self.indirizzo = indirizzo
        self.postgres = e_postgres(indirizzo)
        self.crea_tabelle()

    # --- accesso al database ---

    def connetti(self) -> sqlite3.Connection | psycopg.Connection:
        if self.postgres:
            # prepare_threshold=None: niente istruzioni preparate, che passando dal pooler di Neon possono perdersi
            return psycopg.connect(self.indirizzo, prepare_threshold=None)
        return sqlite3.connect(self.indirizzo)

    def adatta(self, sql: str) -> str:
        """I segnaposto: "?" per sqlite3, "%s" per psycopg. L'SQL qui non contiene altri "?" né "%"."""
        if self.postgres:
            return sql.replace("?", "%s")
        return sql

    def esegui(self, sql: str, parametri: tuple) -> int:
        """Esegue un'istruzione che scrive e dà il numero di righe cambiate."""
        connessione = self.connetti()
        try:
            cursore = connessione.cursor()
            cursore.execute(self.adatta(sql), parametri)
            righe_cambiate = cursore.rowcount
            connessione.commit()
        finally:
            connessione.close()
        return righe_cambiate

    def leggi(self, sql: str, parametri: tuple) -> list[tuple]:
        connessione = self.connetti()
        try:
            cursore = connessione.cursor()
            cursore.execute(self.adatta(sql), parametri)
            righe = cursore.fetchall()
        finally:
            connessione.close()
        return righe

    def crea_tabelle(self) -> None:
        for istruzione in TABELLE:
            self.esegui(istruzione, ())
        if self.postgres:
            self.esegui(TABELLA_FOTO_POSTGRES, ())
        else:
            self.esegui(TABELLA_FOTO_SQLITE, ())

    # --- personalizzazione ---

    def leggi_personalizzazione(self) -> Personalizzazione | None:
        righe = self.leggi(LEGGI_PERSONALIZZAZIONE, ())
        if len(righe) == 0:
            return None
        return Personalizzazione.model_validate_json(righe[0][0])

    def salva_personalizzazione(self, personalizzazione: Personalizzazione) -> Personalizzazione:
        """Salva quella mandata così com'è, pausa e spegnimento dell'allarme uscita compresi (API.md)."""
        self.esegui(SCRIVI_PERSONALIZZAZIONE, (personalizzazione.model_dump_json(),))
        return personalizzazione

    # --- eventi grezzi e foto ---

    def aggiungi_grezzi(self, grezzi: list[EventoBase], foto_dei_grezzi: list[bytes | None]) -> list[bool]:
        """Salva i grezzi nuovi così come sono, con le loro foto, tutti in una transazione (lo storico simulato ne
        manda centinaia). Per ogni grezzo dice se era nuovo: un id già visto viene ignorato, anche nella stessa
        lista."""
        nuovi = []
        connessione = self.connetti()
        try:
            cursore = connessione.cursor()
            for grezzo, foto in zip(grezzi, foto_dei_grezzi):
                # la foto sta nella sua tabella; ha_foto lo dice a chi legge il grezzo senza caricarla
                senza_foto = grezzo.model_copy(update={"foto_prova": None, "ha_foto": foto is not None})
                dati = LETTORE_EVENTO.dump_json(senza_foto).decode()
                parametri = (grezzo.id, grezzo.tipo, testo_utc(grezzo.inizio), dati)
                cursore.execute(self.adatta(NUOVO_GREZZO), parametri)
                nuovo = cursore.rowcount == 1
                if nuovo and foto is not None:
                    cursore.execute(self.adatta(NUOVA_FOTO), (grezzo.id, foto))
                nuovi.append(nuovo)
            connessione.commit()
        finally:
            connessione.close()
        return nuovi

    def leggi_grezzi(
        self,
        dal: datetime.datetime | None,
        al: datetime.datetime | None,
        tipo: str | None,
    ) -> list[EventoBase]:
        """I grezzi con inizio da `dal` (compreso) ad `al` (escluso), in ordine di inizio. None: nessun limite."""
        condizioni = []
        parametri = []
        if dal is not None:
            condizioni.append("inizio_utc >= ?")
            parametri.append(testo_utc(dal))
        if al is not None:
            condizioni.append("inizio_utc < ?")
            parametri.append(testo_utc(al))
        if tipo is not None:
            condizioni.append("tipo = ?")
            parametri.append(tipo)
        sql = "SELECT dati FROM eventi_grezzi"
        if len(condizioni) > 0:
            sql = sql + " WHERE " + " AND ".join(condizioni)
        sql = sql + " ORDER BY inizio_utc, id"

        grezzi = []
        for riga in self.leggi(sql, tuple(parametri)):
            grezzi.append(LETTORE_EVENTO.validate_json(riga[0]))
        return grezzi

    def leggi_grezzo(self, id_grezzo: str) -> EventoBase | None:
        righe = self.leggi(LEGGI_GREZZO, (id_grezzo,))
        if len(righe) == 0:
            return None
        return LETTORE_EVENTO.validate_json(righe[0][0])

    def inizio_primo_e_ultimo(self) -> tuple[datetime.datetime | None, datetime.datetime | None]:
        """Inizio del primo e dell'ultimo grezzo (None se non ce ne sono): per GET /demo/periodo."""
        primo, ultimo = self.leggi(PRIMO_E_ULTIMO, ())[0]
        if primo is None:
            return None, None
        return momento_da_testo_utc(primo), momento_da_testo_utc(ultimo)

    def leggi_foto(self, id_grezzo: str) -> bytes | None:
        righe = self.leggi(LEGGI_FOTO, (id_grezzo,))
        if len(righe) == 0:
            return None
        # psycopg può dare un memoryview per BYTEA: sempre bytes
        return bytes(righe[0][0])

    # --- avvisi urgenti ---

    def segna_allarme(self, id_grezzo: str) -> None:
        self.esegui(NUOVO_ALLARME, (id_grezzo,))

    def grezzi_con_allarme(self, ids_grezzi: list[str]) -> list[str]:
        """Quali di questi grezzi hanno fatto nascere un avviso urgente."""
        if len(ids_grezzi) == 0:
            return []
        segnaposti = ", ".join(["?"] * len(ids_grezzi))
        sql = "SELECT id_grezzo FROM allarmi_mandati WHERE id_grezzo IN (" + segnaposti + ")"
        segnati = []
        for riga in self.leggi(sql, tuple(ids_grezzi)):
            segnati.append(riga[0])
        return segnati
