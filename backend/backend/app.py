"""API del backend SAGE (contratti/API.md): lettura pubblica della casa demo per la web app (avvisi compresi),
chiamate del programma di casa con il suo token e chiamata per il cron esterno. Documentazione su /docs.

Avvio in sviluppo, dalla radice del repo:  uv run uvicorn backend.app:app --reload
Variabili d'ambiente (in sviluppo nel file backend/.env, mai nel repo; online nelle impostazioni del servizio):
- TOKEN_CASA: il token "Bearer" del programma di casa, lo stesso che ha nel suo .env.
- TOKEN_CRON: il token "Bearer" del cron esterno che chiama /cron/controlli (D39).
- DATABASE_URL: l'indirizzo PostgreSQL (Neon) online; se manca si usa il file SQLite backend/sage.sqlite3.
"""

import base64
import datetime
import hashlib
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from contratti.configurazione import Personalizzazione
from contratti.eventi import TIPI_URGENTI, Evento, EventoBase
from contratti.report import Avviso, ReportGiornaliero, ReportPeriodo

from backend.allarmi import avvisi_del_giorno, serve_allarme
from backend.archivio import CASA_DEMO, ArchivioDatabase, e_postgres
from backend.coordinatore import Coordinato, coordina, fine_o_inizio
from backend.regole import (
    FUSO_ORARIO_PREDEFINITO,
    con_regole_del_backend,
    errore_nella_personalizzazione,
    giorno_locale,
)
from backend.report import (
    SETTIMANE_DI_CONFRONTO,
    calcola_report_giornaliero,
    calcola_report_periodo,
    giorni_del_mese,
    giorni_della_settimana,
    inizio_del_giorno,
)

CARTELLA_BACKEND = Path(__file__).parent.parent
# Per coordinare i grezzi ai bordi di un intervallo se ne leggono anche un po' prima e dopo: basta per i doppioni
# (pochi secondi) e per gli eventi lunghi fino a un'ora.
MARGINE_COORDINAMENTO = datetime.timedelta(hours=1)
# il database di sviluppo, ignorato da git
SQLITE_PREDEFINITO = CARTELLA_BACKEND / "sage.sqlite3"


@asynccontextmanager
async def ciclo_di_vita(app: FastAPI):
    """All'avvio del server: segreti e database (FastAPI vuole un generatore: prima di yield l'avvio, dopo la
    chiusura). I test non lo fanno partire: mettono loro nello stato un database di prova e token di prova."""
    # backend/.env; le variabili già impostate (es. sul server online) hanno la precedenza
    load_dotenv(CARTELLA_BACKEND / ".env")
    app.state.token_casa = os.environ.get("TOKEN_CASA", "")
    app.state.token_cron = os.environ.get("TOKEN_CRON", "")
    # Su Render l'indirizzo si incolla a mano: tolgo spazi e virgolette intorno (03/12, primo deploy fallito)
    indirizzo_database = os.environ.get("DATABASE_URL", "").strip().strip("\"'")
    if indirizzo_database == "":
        indirizzo_database = str(SQLITE_PREDEFINITO)
    elif not e_postgres(indirizzo_database):
        # Altrimenti lo prenderebbe per il nome di un file SQLite ("unable to open database file")
        raise RuntimeError("DATABASE_URL deve iniziare con postgresql:// (l'indirizzo di Neon, senza 'psql' davanti)")
    app.state.archivio = ArchivioDatabase(indirizzo_database)
    yield


app = FastAPI(title="SAGE backend", description="Safety Alert Guardian Engine: demo home API", lifespan=ciclo_di_vita)
# CORS aperto: la web app sta su un altro indirizzo e legge solo i dati pubblici della casa demo (D27)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# auto_error=False: senza token la risposta la decidono le funzioni controlla_token_* (401)
lettore_token = HTTPBearer(auto_error=False)


class RispostaEventi(BaseModel):
    ricevuti: int
    # quelli con un id mai visto prima: gli altri sono stati ignorati
    nuovi: int


class PeriodoDemo(BaseModel):
    # primo e ultimo giorno con eventi nella casa demo, None se non ce ne sono (API.md)
    dal: datetime.date | None
    al: datetime.date | None


class RispostaControlli(BaseModel):
    # il server ha risposto: il cron lo tiene sveglio (D39)
    sveglio: bool


def adesso() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def impronta(segreto: str) -> str:
    """sha256 di un token lungo e casuale: nel database c'è solo questa, chi la legge non può usarla come token."""
    return hashlib.sha256(segreto.encode()).hexdigest()


def segreto_giusto(ricevuto: str, atteso: str) -> bool:
    # senza segreto configurato nessuno passa
    if atteso == "":
        return False
    # confronto a tempo costante: non dice quanti caratteri del segreto sono giusti
    return secrets.compare_digest(ricevuto.encode(), atteso.encode())


def casa_del_programma(
    request: Request,
    credenziali: Annotated[HTTPAuthorizationCredentials | None, Depends(lettore_token)],
) -> int:
    """Le chiamate /programma-casa/* vogliono il token del programma di casa (API.md): dice di quale casa sono.
    TOKEN_CASA è quello della casa demo; quelli dei clienti sono nel database come impronta (sha256)."""
    if credenziali is None:
        raise HTTPException(status_code=401, detail="Missing or invalid home token")
    if segreto_giusto(credenziali.credentials, request.app.state.token_casa):
        return CASA_DEMO
    casa_id = request.app.state.archivio.casa_del_token(impronta(credenziali.credentials))
    if casa_id is None:
        raise HTTPException(status_code=401, detail="Missing or invalid home token")
    return casa_id


def controlla_token_cron(
    request: Request,
    credenziali: Annotated[HTTPAuthorizationCredentials | None, Depends(lettore_token)],
) -> None:
    """/cron/controlli vuole il token del cron esterno (D39)."""
    if credenziali is None or not segreto_giusto(credenziali.credentials, request.app.state.token_cron):
        raise HTTPException(status_code=401, detail="Missing or invalid cron token")


def personalizzazione_o_404(archivio: ArchivioDatabase, casa_id: int) -> Personalizzazione:
    personalizzazione = archivio.leggi_personalizzazione(casa_id)
    if personalizzazione is None:
        raise HTTPException(status_code=404, detail="This home is not configured yet")
    return personalizzazione


def fuso_della_casa(archivio: ArchivioDatabase, casa_id: int) -> str:
    personalizzazione = archivio.leggi_personalizzazione(casa_id)
    if personalizzazione is None:
        return FUSO_ORARIO_PREDEFINITO
    return personalizzazione.fuso_orario


def eventi_dei_giorni(
    archivio: ArchivioDatabase,
    casa_id: int,
    dal: datetime.date | None,
    al: datetime.date | None,
    fuso_orario: str,
    tipo: str | None,
) -> list[EventoBase]:
    """Gli eventi coordinati dei giorni da `dal` ad `al` compresi, contati nel fuso orario della casa.
    None: nessun limite."""
    inizio = None
    if dal is not None:
        inizio = inizio_del_giorno(dal, fuso_orario)
    fine = None
    if al is not None:
        fine = inizio_del_giorno(al + datetime.timedelta(days=1), fuso_orario)
    eventi = []
    for coordinato in leggi_coordinati(archivio, casa_id, inizio, fine, tipo):
        eventi.append(coordinato.evento)
    return eventi


def leggi_coordinati(
    archivio: ArchivioDatabase,
    casa_id: int,
    dal: datetime.datetime | None,
    al: datetime.datetime | None,
    tipo: str | None,
) -> list[Coordinato]:
    """Gli eventi coordinati con inizio da `dal` (compreso) ad `al` (escluso), dai grezzi salvati (API.md:
    web app, report e avvisi usano solo questi)."""
    inizio_lettura = None
    if dal is not None:
        inizio_lettura = dal - MARGINE_COORDINAMENTO
    fine_lettura = None
    if al is not None:
        fine_lettura = al + MARGINE_COORDINAMENTO
    grezzi = archivio.leggi_grezzi(casa_id, inizio_lettura, fine_lettura, tipo)
    personalizzazione = archivio.leggi_personalizzazione(casa_id)
    scelti = []
    for coordinato in coordina(grezzi):
        if dal is not None and coordinato.evento.inizio < dal:
            continue
        if al is not None and coordinato.evento.inizio >= al:
            continue
        coordinato.evento = con_regole_del_backend(coordinato.evento, personalizzazione)
        scelti.append(coordinato)
    return scelti


def coordinato_del_grezzo(archivio: ArchivioDatabase, casa_id: int, id_grezzo: str) -> Coordinato | None:
    """L'evento coordinato di cui fa parte un grezzo (l'id di un coordinato è quello del suo primo grezzo)."""
    grezzo = archivio.leggi_grezzo(casa_id, id_grezzo)
    if grezzo is None:
        return None
    dal = grezzo.inizio - MARGINE_COORDINAMENTO
    al = fine_o_inizio(grezzo) + MARGINE_COORDINAMENTO
    for coordinato in coordina(archivio.leggi_grezzi(casa_id, dal, al, grezzo.tipo)):
        if id_grezzo in coordinato.grezzi:
            personalizzazione = archivio.leggi_personalizzazione(casa_id)
            coordinato.evento = con_regole_del_backend(coordinato.evento, personalizzazione)
            return coordinato
    return None


def report_di_periodo(
    archivio: ArchivioDatabase,
    casa_id: int,
    tipo: Literal["settimanale", "mensile"],
    dal: datetime.date,
    al: datetime.date,
) -> ReportPeriodo:
    personalizzazione = personalizzazione_o_404(archivio, casa_id)
    # un giorno in più prima e dopo: le dosi vicine alla mezzanotte si possono prendere nel giorno accanto (e il sonno
    # comincia la sera prima); prima ancora le settimane con cui si confrontano i cambi di routine
    un_giorno = datetime.timedelta(days=1)
    primo = dal - datetime.timedelta(weeks=SETTIMANE_DI_CONFRONTO) - un_giorno
    eventi = eventi_dei_giorni(archivio, casa_id, primo, al + un_giorno, personalizzazione.fuso_orario, None)
    return calcola_report_periodo(tipo, dal, al, eventi, personalizzazione, adesso())


def leggi_foto_prova(evento: EventoBase) -> bytes | None:
    """La foto di prova arriva in base64 (contratti/eventi.py); None se l'evento non ce l'ha."""
    if evento.foto_prova is None:
        return None
    try:
        return base64.b64decode(evento.foto_prova, validate=True)
    except ValueError:
        # anche binascii.Error è un ValueError; un carattere non ASCII dà un ValueError semplice
        raise HTTPException(status_code=422, detail="foto_prova of event " + evento.id + " is not valid base64")


# --- letture di una casa: le stesse per la casa demo (pubblica) e per la casa del cliente (con sessione) ---

def periodo_della_casa(archivio: ArchivioDatabase, casa_id: int) -> PeriodoDemo:
    """Primo e ultimo giorno con eventi: la web app ci apre lo storico e i trend."""
    primo, ultimo = archivio.inizio_primo_e_ultimo(casa_id)
    if primo is None:
        return PeriodoDemo(dal=None, al=None)
    fuso_orario = fuso_della_casa(archivio, casa_id)
    return PeriodoDemo(dal=giorno_locale(primo, fuso_orario), al=giorno_locale(ultimo, fuso_orario))


def eventi_della_casa(
    archivio: ArchivioDatabase,
    casa_id: int,
    dal: datetime.date | None,
    al: datetime.date | None,
    tipo: str | None,
) -> list[EventoBase]:
    """Eventi dei giorni da `dal` ad `al` compresi, in ordine di inizio; `foto_prova` sempre null (c'è /foto).
    Senza `tipo` niente bottiglia_giorno: servono ai report e la web app non li conosce (API.md)."""
    eventi = eventi_dei_giorni(archivio, casa_id, dal, al, fuso_della_casa(archivio, casa_id), tipo)
    if tipo is not None:
        return eventi
    scelti = []
    for evento in eventi:
        if evento.tipo != "bottiglia_giorno":
            scelti.append(evento)
    return scelti


def foto_della_casa(archivio: ArchivioDatabase, casa_id: int, id_evento: str) -> Response:
    """La foto dell'evento coordinato: quella del suo grezzo più sicuro che ne ha una."""
    coordinato = coordinato_del_grezzo(archivio, casa_id, id_evento)
    if coordinato is None or coordinato.id_foto is None:
        raise HTTPException(status_code=404, detail="No photo for this event")
    return Response(content=archivio.leggi_foto(casa_id, coordinato.id_foto), media_type="image/jpeg")


def avvisi_della_casa(archivio: ArchivioDatabase, casa_id: int, data: datetime.date | None) -> list[Avviso]:
    """Gli avvisi del giorno (di base oggi, nel fuso della casa) in ordine di ora (API.md, "Avvisi nella web app")."""
    personalizzazione = archivio.leggi_personalizzazione(casa_id)
    fuso_orario = fuso_della_casa(archivio, casa_id)
    momento = adesso()
    if data is None:
        data = giorno_locale(momento, fuso_orario)
    # dal giorno prima di ieri a domani: le dosi della sera prima e le prese vicine alla mezzanotte
    dal = inizio_del_giorno(data - datetime.timedelta(days=2), fuso_orario)
    al = inizio_del_giorno(data + datetime.timedelta(days=2), fuso_orario)
    coordinati = leggi_coordinati(archivio, casa_id, dal, al, None)
    ids_urgenti = []
    for coordinato in coordinati:
        if coordinato.evento.tipo in TIPI_URGENTI:
            ids_urgenti.extend(coordinato.grezzi)
    grezzi_con_allarme = archivio.grezzi_con_allarme(casa_id, ids_urgenti)
    return avvisi_del_giorno(data, coordinati, grezzi_con_allarme, personalizzazione, momento)


def report_giornaliero_della_casa(archivio: ArchivioDatabase, casa_id: int, data: datetime.date) -> ReportGiornaliero:
    personalizzazione = personalizzazione_o_404(archivio, casa_id)
    # anche il giorno prima e dopo: le dosi vicine alla mezzanotte si possono prendere nel giorno accanto
    un_giorno = datetime.timedelta(days=1)
    eventi = eventi_dei_giorni(archivio, casa_id, data - un_giorno, data + un_giorno, personalizzazione.fuso_orario,
                               None)
    return calcola_report_giornaliero(data, eventi, personalizzazione, adesso())


def report_mensile_della_casa(archivio: ArchivioDatabase, casa_id: int, mese: str) -> ReportPeriodo:
    anno = int(mese[0:4])
    numero_mese = int(mese[5:7])
    try:
        primo, ultimo = giorni_del_mese(anno, numero_mese)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid month: " + mese)
    return report_di_periodo(archivio, casa_id, "mensile", primo, ultimo)


# --- casa demo: lettura pubblica per la web app ---

@app.get("/demo/personalizzazione", response_model=Personalizzazione)
def personalizzazione_demo(request: Request) -> Personalizzazione:
    return personalizzazione_o_404(request.app.state.archivio, CASA_DEMO)


@app.get("/demo/periodo", response_model=PeriodoDemo)
def periodo_demo(request: Request) -> PeriodoDemo:
    return periodo_della_casa(request.app.state.archivio, CASA_DEMO)


@app.get("/demo/eventi", response_model=list[Evento])
def eventi_demo(
    request: Request,
    dal: datetime.date | None = None,
    al: datetime.date | None = None,
    tipo: str | None = None,
) -> list[EventoBase]:
    return eventi_della_casa(request.app.state.archivio, CASA_DEMO, dal, al, tipo)


@app.get(
    "/demo/eventi/{id_evento}/foto",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}, 404: {"description": "No photo for this event"}},
)
def foto_evento_demo(request: Request, id_evento: str) -> Response:
    return foto_della_casa(request.app.state.archivio, CASA_DEMO, id_evento)


@app.get("/demo/avvisi", response_model=list[Avviso])
def avvisi_demo(request: Request, data: datetime.date | None = None) -> list[Avviso]:
    return avvisi_della_casa(request.app.state.archivio, CASA_DEMO, data)


@app.get("/demo/report/giornaliero", response_model=ReportGiornaliero)
def report_giornaliero_demo(request: Request, data: datetime.date) -> ReportGiornaliero:
    return report_giornaliero_della_casa(request.app.state.archivio, CASA_DEMO, data)


@app.get("/demo/report/settimanale", response_model=ReportPeriodo)
def report_settimanale_demo(request: Request, dal: datetime.date) -> ReportPeriodo:
    primo, ultimo = giorni_della_settimana(dal)
    return report_di_periodo(request.app.state.archivio, CASA_DEMO, "settimanale", primo, ultimo)


@app.get("/demo/report/mensile", response_model=ReportPeriodo)
def report_mensile_demo(
    request: Request,
    mese: Annotated[str, Query(pattern=r"^\d{4}-\d{2}$", examples=["2026-12"])],
) -> ReportPeriodo:
    return report_mensile_della_casa(request.app.state.archivio, CASA_DEMO, mese)


# --- programma di casa: con il token della sua casa ---

@app.put("/programma-casa/personalizzazione", response_model=Personalizzazione)
def ricevi_personalizzazione(
    request: Request,
    personalizzazione: Personalizzazione,
    casa_id: Annotated[int, Depends(casa_del_programma)],
) -> Personalizzazione:
    errore = errore_nella_personalizzazione(personalizzazione)
    if errore is not None:
        raise HTTPException(status_code=422, detail=errore)
    return request.app.state.archivio.salva_personalizzazione(casa_id, personalizzazione)


@app.post("/programma-casa/eventi", response_model=RispostaEventi)
def ricevi_eventi(
    request: Request,
    eventi: list[Evento],
    casa_id: Annotated[int, Depends(casa_del_programma)],
) -> RispostaEventi:
    """Salva i grezzi nuovi (un id già visto nella casa viene ignorato) e decide subito gli avvisi urgenti, uno per
    evento coordinato (API.md, "Avvisi nella web app")."""
    archivio = request.app.state.archivio
    # prima si leggono tutte le foto: se una è sbagliata non si salva niente
    foto_degli_eventi = []
    for evento in eventi:
        foto_degli_eventi.append(leggi_foto_prova(evento))

    personalizzazione = archivio.leggi_personalizzazione(casa_id)
    sono_nuovi = archivio.aggiungi_grezzi(casa_id, eventi, foto_degli_eventi)
    archivio.segna_contatto(casa_id, adesso())
    nuovi = 0
    for evento, nuovo in zip(eventi, sono_nuovi):
        # un grezzo rimandato non fa nascere un altro avviso
        if not nuovo:
            continue
        nuovi = nuovi + 1
        if evento.tipo in TIPI_URGENTI:
            controlla_allarme(archivio, casa_id, evento.id, personalizzazione)
    return RispostaEventi(ricevuti=len(eventi), nuovi=nuovi)


def controlla_allarme(
    archivio: ArchivioDatabase,
    casa_id: int,
    id_grezzo: str,
    personalizzazione: Personalizzazione | None,
) -> None:
    """Un avviso urgente per evento coordinato: si segna il grezzo che lo fa nascere, la web app lo legge dagli
    avvisi della casa. Un doppione (da un'altra telecamera o arrivato dopo) aggiorna l'evento coordinato ma non fa
    nascere un altro avviso."""
    coordinato = coordinato_del_grezzo(archivio, casa_id, id_grezzo)
    if not serve_allarme(coordinato.evento, personalizzazione):
        return
    if len(archivio.grezzi_con_allarme(casa_id, coordinato.grezzi)) > 0:
        return
    archivio.segna_allarme(casa_id, id_grezzo)


# --- cron esterno ogni 5-10 minuti (D39): tiene sveglio il server online ---

@app.post("/cron/controlli", response_model=RispostaControlli, dependencies=[Depends(controlla_token_cron)])
def controlli_periodici() -> RispostaControlli:
    """I promemoria non hanno più bisogno del cron (si calcolano a ogni lettura degli avvisi): resta perché il server
    gratuito si addormenta dopo qualche minuto senza richieste."""
    return RispostaControlli(sveglio=True)
