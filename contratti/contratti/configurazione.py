"""Configurazione di SAGE.

- Personalizzazione: quello che la famiglia imposta nella web app, salvato sul server per la sua casa (Marco, 06/12);
  il programma di casa la scarica. Quella della casa demo la manda il programma di casa di Marco dal file locale.
- ConfigurazioneCasa: il file locale del programma di casa, con le sorgenti e le zone delle telecamere.
  Gli indirizzi delle telecamere non passano mai dal server (D21): il file lo salva la pagina per collegare le
  telecamere, sul PC di casa (casa/collega.py, Marco 07/12).
"""

from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field

from contratti.eventi import TipoContenitore

# Un'ora locale "HH:MM" (00:00 - 23:59): un orario scritto male viene rifiutato subito.
Ora = Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
# Id di una foto di un farmaco: il programma di casa la salva come <id>.jpg, quindi niente "/" né "..".
IdFoto = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")]
TipoZona = Literal["porta", "letto", "tavolo", "portapillole", "bagno"]
Unita = Literal["metrico", "usa"]
Analizzatore = Literal["caduta", "uscita", "bevuta", "farmaco", "pasto", "alzata_notturna", "sonno", "agitazione",
                       "inattivita", "bagno"]


class FasciaOraria(BaseModel):
    # Ore locali della casa, "HH:MM". Se alle < dalle la fascia passa la mezzanotte (es. 22:00 → 07:00).
    dalle: Ora
    alle: Ora


class Anziano(BaseModel):
    # Niente note né anno di nascita (Marco, 08/12): nessuno li leggeva. Le personalizzazioni già salvate con quei
    # campi si caricano lo stesso (pydantic ignora i campi in più).
    nome: str
    obiettivo_acqua_ml: int = 1500


class Farmaco(BaseModel):
    id: str
    nome: str
    # Testo libero mostrato nei report, es. "1 tablet".
    dose: str
    # Orari previsti, "HH:MM".
    orari: list[Ora]
    # Entro questa finestra la dose è "in orario", dopo "in ritardo"; finita la finestra senza presa è "saltata".
    tolleranza_minuti: int = 30
    # Foto di scatola/blister caricate dall'app: servono a riconoscere il farmaco (D15).
    foto_ids: list[IdFoto] = []


class Contenitore(BaseModel):
    id: str
    nome: str
    tipo: TipoContenitore
    capienza_ml: int


class TelecameraPrevista(BaseModel):
    """Telecamera come la vede il server: nome, stanza e analizzatori, nessun indirizzo (D21)."""

    id: str
    nome: str
    stanza: str
    # Scelti nella web app (Marco, 06/12); la pagina per collegare le telecamere li copia nel file locale.
    analizzatori: list[Analizzatore] = []


class RegoleAllarmi(BaseModel):
    orari_uscita_vietati: list[FasciaOraria] = []
    orari_notte: FasciaOraria = FasciaOraria(dalle="22:00", alle="07:00")
    # Spento dalla web app (D16).
    allarme_uscita_attivo: bool = True
    # Pausa dell'allarme uscita per N ore: fino a quando.
    pausa_fino_a: AwareDatetime | None = None
    # Id della zona "porta" che è il portone di casa, scelto nell'app (Marco, 25/11): l'uscita si conta solo lì.
    # None: valgono tutte le zone porta.
    portone_zona_id: str | None = None
    # Ore di giorno (fuori da orari_notte) senza vedere nessuno prima dell'allarme di inattività (Marco, 25/11).
    ore_inattivita: float = 3
    # Visite al bagno: spente finché la famiglia non le accende dall'app (Marco, 25/11).
    visite_bagno_attive: bool = False
    # Al massimo un avviso al giorno nella web app, tra le 16:00 e le 17:00, se ha bevuto poco (Marco, 25/11).
    promemoria_acqua_attivo: bool = True


class Personalizzazione(BaseModel):
    anziano: Anziano
    farmaci: list[Farmaco] = []
    contenitori: list[Contenitore] = []
    telecamere: list[TelecameraPrevista] = []
    regole: RegoleAllarmi = RegoleAllarmi()
    # I giorni dei report si contano in questo fuso orario.
    fuso_orario: str = "Europe/Rome"
    # Unità mostrate alla famiglia (Marco, 08/12): "usa" = once liquide, orario a 12 ore e date mese/giorno. Tutto
    # si salva sempre in ml: si converte solo a video e negli input.
    unita: Unita = "metrico"


class Zona(BaseModel):
    id: str
    tipo: TipoZona
    # Poligono con coordinate da 0 a 1 rispetto al fotogramma: [[x, y], [x, y], ...].
    punti: list[list[float]]


class TelecameraLocale(BaseModel):
    """Telecamera nel file del programma di casa."""

    id: str
    nome: str
    stanza: str
    # Indirizzo RTSP, numero della webcam ("0") o percorso di un file video (video registrati della demo, D6).
    sorgente: str
    # Flusso a bassa risoluzione della stessa telecamera (Marco, 03/12): si legge in standby, quando la stanza è ferma,
    # e si passa a `sorgente` appena qualcosa si muove. Per un file video il programma di casa può farne una copia
    # piccola. None: lo standby legge `sorgente`.
    sorgente_piccola: str | None = None
    analizzatori: list[Analizzatore]
    zone: list[Zona] = []


class ConfigurazioneCasa(BaseModel):
    telecamere: list[TelecameraLocale]
    # Nel file solo per la casa demo, che la manda al server. Senza (case dei clienti, Marco 06/12) il programma di
    # casa la scarica dal server insieme alle foto dei farmaci.
    personalizzazione: Personalizzazione | None = None
    # Cartella con le foto dei farmaci, un file <foto_id>.jpg per foto. None: si usa la cartella dove il programma
    # salva le foto scaricate dal server.
    cartella_foto_farmaci: str | None = None
