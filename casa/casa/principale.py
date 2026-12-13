"""Programma di casa di SAGE: legge le telecamere del file di configurazione, fa la percezione condivisa, passa ogni
osservazione agli analizzatori, salva gli eventi grezzi nel registro locale e li manda al backend.

Uso dalla radice del repo (D6, D23: i video registrati si elaborano sul PC di Marco o su Kaggle):
    uv run python -m casa --configurazione casa/configurazione.json --ora-inizio 2026-12-01T08:00:00+01:00

Ora vera degli eventi (PROVVISORIO, da far scegliere a Marco): ora di inizio + secondi della sorgente. Per i file
video l'ora di inizio è --ora-inizio (l'ora in cui è cominciata la registrazione); senza, e per le telecamere dal
vivo, è l'ora in cui parte il programma.
Indirizzo del backend e token della casa sono variabili d'ambiente, di solito scritte nel file .env (mai nel repo):
    INDIRIZZO_BACKEND=https://...
    TOKEN_CASA=...        (stesso nome che usa il backend)
Senza questi due valori il programma lavora senza rete e salva solo nel registro locale.

Case dei clienti (Marco, 06/12): la web app crea sage.env (indirizzo e token della casa); la pagina per collegare le
telecamere (casa.collega, 07/12) salva configurazione.json (solo le telecamere) e zone.json. Senza personalizzazione nel
file il programma la scarica dal server (impostazioni.py) e riparte da solo quando la famiglia la cambia:
    uv run python -m casa --configurazione configurazione.json --env sage.env
"""

import argparse
from collections import deque
import copy
from dataclasses import dataclass, field
import datetime
import os
from pathlib import Path
import time
import webbrowser
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

from contratti.configurazione import ConfigurazioneCasa, FasciaOraria, Personalizzazione, TelecameraLocale
from contratti.eventi import TIPI_URGENTI

from casa import diagnostica
from casa.agitazione import AnalizzatoreAgitazione
from casa.aiuto import PORTA_PAGINA, aiuto, silenzia_avvisi, tieni_sveglio, trova_chiave
from casa.alzata_notturna import AnalizzatoreAlzataNotturna, AnalizzatorePresenzaNotturna
from casa.avvio_automatico import metti_avvio_automatico
from casa.bagno import AnalizzatoreBagno
from casa.bevuta import AnalizzatoreBevuta
from casa.bottiglia_giorno import AnalizzatoreBottigliaGiorno
from casa.caduta import AnalizzatoreCaduta, in_piedi
from casa.classificatore_cadute import ClassificatoreCadute
from casa.collega import (aspetta_il_salvataggio, avvia_pagina, chi_ha_la_pagina, chiudi_pagina, indirizzo_della_pagina,
                          mostra_la_pagina)
from casa.configurazione import aggiungi_zone, dentro_fascia, leggi_configurazione
from casa.farmaco import AnalizzatoreFarmaco, ModelloFarmaci
from casa.gesti import PESI_GESTI, ModelloGesti
from casa.ferme import PersoneFerme
from casa.impostazioni import (CARTELLA_FOTO_SCARICATE, ControlloImpostazioni, aspetta_personalizzazione,
                               scarica_foto_farmaci)
from casa.inattivita import AnalizzatoreInattivita
from casa.invio import SECONDI_TRA_LOTTI, Backend, invia_in_sospeso
from casa.pasto import AnalizzatorePasto, ModelloPiatto
from casa.percezione import POSE, RILEVATORE_PREDEFINITO, Osservazione, Percezione
from casa.registro import RegistroLocale
from casa.riconoscimento_farmaci import RiconoscitoreFarmaci, crea_riconoscitore
from casa.segni import RilevatoreSegni
from casa.sonno import AnalizzatoreSonno, RilevatoreLetti
from casa.sorgenti import (Fotogramma, FlussoDalVivo, VideoConCopiaPiccola, apri_sorgente, cancella_avanzi, e_dal_vivo,
                           immagine_di)
from casa.spostamento import (SPOSTAMENTO_TRASCURABILE, ControlloSpostamento, differenza, leggi_riferimento,
                              salva_riferimento, zone_spostate)
from casa.standby import ControlloPixel
from casa.uscita import AnalizzatoreUscita, ModelloPorta
from casa.zone import zone_del_tipo

# Fotogrammi al secondo (Marco, 25/11): le sorgenti si leggono a 10 al secondo e se ne analizza uno su due (5 al
# secondo). Al primo segno di un evento (segni.py) si torna indietro di 5 fotogrammi analizzati (1 s) e si analizzano
# tutti, fino a qualche secondo dopo l'ultimo segno; poi di nuovo 5 al secondo.
FPS_LETTURA = 10
FPS_NORMALI = 5
# si analizza un fotogramma se dall'ultimo analizzato è passato almeno questo: uno su due a 10 al secondo, tutti con
# un video a 5 al secondo; mezzo passo di tolleranza per i tempi irregolari dei flussi dal vivo
SECONDI_TRA_ANALIZZATI = 1 / FPS_NORMALI - 0.5 / FPS_LETTURA
PASSI_INDIETRO = 5
FOTOGRAMMI_IN_MEMORIA = 11         # l'ultimo secondo letto a 10 al secondo, più quello di adesso
SECONDI_DOPO_IL_SEGNO = 5.0        # si resta a 10 al secondo fino a tanto dopo l'ultimo segno

# Risparmio di calcolo (Marco, 02/12: "crei uno stato di standby dove controlli solo se i pixel sono cambiati (a ritmo
# pieno); se cambiano torni normale, e solo di notte applichi 1 secondo ogni 3"; spento con --senza-risparmio):
# - standby: la scena è ferma da qualche secondo (standby.py) e nessun analizzatore aspetta che passi del tempo
#   (in_corso: mai con una persona a terra dopo una caduta). Niente modelli, solo il controllo dei pixel; gli
#   analizzatori restano com'erano, quindi chi non si vede in standby non è sparito. Appena i pixel cambiano si
#   rianalizza da un secondo prima. Per le telecamere dal vivo il controllo dei pixel lo fa il thread che salva i
#   fotogrammi (Marco, 08/12), e al risveglio il secondo prima si rilegge dal disco. Per i file della demo con
#   sorgente_piccola (Marco, 03/12) in standby si legge la copia piccola e al risveglio si torna al grande;
# - di notte (orari_notte), a scena non ferma, un fotogramma ogni 3 s. Se tra due analizzati qualcuno compare o
#   sparisce, il momento si cerca per bisezione nei fotogrammi in memoria e si rianalizza a ritmo pieno da un secondo
#   prima; con qualcuno a terra fuori dal letto si rianalizza a ritmo pieno tutto l'intervallo (il classificatore
#   delle cadute vuole la sequenza intera), con un primo segno si torna indietro come di giorno. Poi si resta a ritmo
#   pieno finché c'è un cambiamento o una caduta in corso.
SECONDI_TRA_ANALIZZATI_DI_NOTTE = 3.0 - 0.5 / FPS_LETTURA
FOTOGRAMMI_IN_MEMORIA_DI_NOTTE = 41   # i 3 s tra due analizzati più il secondo prima, a 10 al secondo
SECONDI_A_RITMO_PIENO = 5.0           # di notte, dopo un cambiamento, a ritmo pieno per tanto

# Modelli specialisti allenati (25/11), grandezza n come consiglia l'agente di allenamento: stessa precisione della s
# a metà del tempo. Pesi copiati da runs/ del worktree allenamento (mai nel repo), esportati in ONNX come le pose.
PESI_PORTA = "pesi/porta_yolo26n.onnx"
PESI_CIBO = "pesi/cibo_yolo26n.onnx"
PESI_FARMACI = "pesi/farmaci_yolo26n.onnx"

MESSAGGIO_SENZA_CHIAVE = ("Your home's key (sage.env) is missing: download it from the Cameras page of the web app. "
                          "SAGE Home finds it in the Downloads folder or in its own folder. " + aiuto("problem-key"))

# Il nome di ogni tipo di evento nella riga stampata a ogni evento (testi per l'utente in inglese, Marco 06/12).
NOMI_DEGLI_EVENTI = {
    "caduta": "fall",
    "uscita": "exit",
    "bevuta": "drink",
    "farmaco": "medication",
    "pasto": "meal",
    "alzata_notturna": "night-time rise",
    "sonno": "time in bed",
    "agitazione": "restless pacing",
    "inattivita": "inactivity",
    "visita_bagno": "bathroom visit",
    "bottiglia_giorno": "bottle level at 9 pm",
}


@dataclass
class PesiCadute:
    """Classificatore delle cadute per una posa (un passo solo, scheletri a 5 al secondo), la sua soglia e quante
    finestre di fila la devono superare; soglia e finestre di "molto sicuro" (allarme anche senza la geometria)."""

    percorso: str
    soglia: float
    finestre_di_fila: int
    soglia_sicura: float
    finestre_sicure: int


# si usa quello allenato sugli scheletri della posa in uso (di base la s, scelta di Marco): finestre di 2 s a 5 fps,
# soglia 0,94 per n e per s, 3 finestre di fila (1,5 s): scelte dall'agente di allenamento facendo girare
# AnalizzatoreCaduta sugli scheletri pubblici (25/11), insieme al busto a 70° in caduta.py. Molto sicuro (Marco, 25/11
# sera: sì all'allarme senza la geometria): 0,995 per 6 finestre (3 s) con la s, per 2 con la n, scelte allo stesso
# modo; sul test pubblico la s prende 23 cadute su 39 invece di 21, la n 22 invece di 15, stessi falsi allarmi
PESI_CADUTE = {
    "pesi/yolo26n-pose.onnx": PesiCadute("pesi/cadute_n_5fps_2s.pt", 0.94, 3, 0.995, 2),
    "pesi/yolo26s-pose.onnx": PesiCadute("pesi/cadute_s_5fps_2s.pt", 0.94, 3, 0.995, 6),
}
# Cambio di posa (Marco, 08/12): sopra tanti secondi di ritardo la n; si torna alla s a ritardo zero.
SECONDI_PER_PASSARE_A_N = 30.0
# Ritardo detto nella finestra (Marco, 08/12): oltre 2 minuti, poi ogni 10 minuti finché dura; "caught up" sotto 10 s.
SECONDI_PER_DIRE_IL_RITARDO = 120.0
SECONDI_TRA_AVVISI_DI_RITARDO = 600.0
SECONDI_DI_RITARDO_RECUPERATO = 10.0
SECONDI_TRA_RIGHE_DI_CATTURA = 60.0   # modalità prova: cattura.jsonl ogni minuto
# Telecamera spostata (coordinatore, 09/12; spostamento.py): un controllo all'avvio, poi ogni minuto e all'uscita
# dallo standby; dopo un esito dubbio di nuovo presto, per confermarlo
SECONDI_TRA_CONTROLLI_SPOSTAMENTO = 60.0
SECONDI_PER_CONFERMARE_LO_SPOSTAMENTO = 10.0


@dataclass
class Specialisti:
    """Modelli che girano solo quando servono. None se mancano i pesi: allora resta la regola provvisoria."""

    riconoscitore: RiconoscitoreFarmaci | None = None
    porta: ModelloPorta | None = None
    piatto: ModelloPiatto | None = None
    cadute: ClassificatoreCadute | None = None
    farmaci: ModelloFarmaci | None = None
    gesti: ModelloGesti | None = None
    letti: RilevatoreLetti | None = None


def carica_specialisti(configurazione: ConfigurazioneCasa, posa: str, gia_caricati: Specialisti | None = None,
                       stessi_farmaci: bool = False) -> Specialisti:
    """Carica una volta sola i modelli che servono alle telecamere della configurazione; il classificatore delle
    cadute è quello allenato sugli scheletri della posa usata. gia_caricati: impostazioni cambiate mentre SAGE Home
    gira (Ricarica): i modelli già caricati si tengono; il riconoscitore dei farmaci solo se i farmaci sono gli
    stessi, perché ha dentro le loro foto."""
    if gia_caricati is None:
        gia_caricati = Specialisti()
    nomi = []
    for telecamera_locale in configurazione.telecamere:
        for nome in telecamera_locale.analizzatori:
            nomi.append(nome)
    specialisti = Specialisti()
    if "farmaco" in nomi:
        if stessi_farmaci and gia_caricati.riconoscitore is not None:
            specialisti.riconoscitore = gia_caricati.riconoscitore
        else:
            specialisti.riconoscitore = crea_riconoscitore(configurazione.personalizzazione,
                                                           configurazione.cartella_foto_farmaci)
        if gia_caricati.farmaci is not None:
            specialisti.farmaci = gia_caricati.farmaci
        elif Path(PESI_FARMACI).exists():
            specialisti.farmaci = ModelloFarmaci(PESI_FARMACI)
        else:
            print("medication weights missing (" + PESI_FARMACI + "): crops around the hand for recognition")
        # il modello dei gesti per la pillola senza portapillole (Marco, 13/12): pochi numeri, si ricarica sempre
        if Path(PESI_GESTI).exists():
            specialisti.gesti = ModelloGesti(PESI_GESTI)
        else:
            print("gesture weights missing (" + PESI_GESTI + "): no pills without a pill box")
    if "uscita" in nomi:
        if gia_caricati.porta is not None:
            specialisti.porta = gia_caricati.porta
        elif Path(PESI_PORTA).exists():
            specialisti.porta = ModelloPorta(PESI_PORTA)
        else:
            print("door weights missing (" + PESI_PORTA + "): open door from the appearance rule")
    if "pasto" in nomi:
        if gia_caricati.piatto is not None:
            specialisti.piatto = gia_caricati.piatto
        elif Path(PESI_CIBO).exists():
            specialisti.piatto = ModelloPiatto(PESI_CIBO)
        else:
            print("food weights missing (" + PESI_CIBO + "): how much was eaten is not measured")
    if "sonno" in nomi:
        # il letto lo trova il rilevatore pre-allenato (COCO, "bed"), lo stesso degli oggetti
        if gia_caricati.letti is not None:
            specialisti.letti = gia_caricati.letti
        elif Path(RILEVATORE_PREDEFINITO).exists():
            specialisti.letti = RilevatoreLetti(RILEVATORE_PREDEFINITO)
        else:
            print("detector weights missing (" + RILEVATORE_PREDEFINITO + "): the bed is the bed zone")
    if "caduta" in nomi:
        if gia_caricati.cadute is not None:
            specialisti.cadute = gia_caricati.cadute
        else:
            specialisti.cadute = classificatore_cadute(posa)
    return specialisti


def classificatore_cadute(posa: str) -> ClassificatoreCadute | None:
    """Il classificatore delle cadute allenato sugli scheletri della posa; None (solo la regola geometrica) se manca."""
    pesi = PESI_CADUTE.get(posa)
    if pesi is None:
        print("no fall classifier for the pose " + posa + ": geometric rule only")
        return None
    if not Path(pesi.percorso).exists():
        print("fall classifier missing (" + pesi.percorso + "): geometric rule only")
        return None
    classificatore = ClassificatoreCadute(pesi.percorso, pesi.soglia, pesi.finestre_di_fila, pesi.soglia_sicura,
                                          pesi.finestre_sicure)
    if classificatore.posa != Path(posa).stem:
        print("fall classifier trained on another pose: geometric rule only")
        return None
    return classificatore


class CambioPosa:
    """La posa in uso (Marco, 08/12): la s finché l'analisi sta al passo; sopra SECONDI_PER_PASSARE_A_N di ritardo la
    n (quasi metà del tempo), se nessuna caduta è in corso; di nuovo la s solo quando tutte le code sono vuote (ritardo
    tornato a zero), e anche qui mai a metà di una caduta. Con --posa s o n, e con i video registrati, non cambia."""

    def __init__(self, posa: str, automatico: bool, classificatori: dict, registrata: dict | None = None):
        self.posa = posa                       # "s" o "n"
        self.automatico = automatico
        self.classificatori = classificatori   # "s" / "n" → ClassificatoreCadute, o None senza pesi
        # casa.rivedi --posa registrata: (id telecamera, nome del file del fotogramma) → la posa usata dal vivo
        self.registrata = registrata

    def scegli(self, ritardo: float, code_vuote: bool, caduta: bool, telecamera_id: str | None,
               fotogramma: Fotogramma | None) -> str | None:
        """La posa a cui passare prima di analizzare il fotogramma preso dalla coda (None se non ce n'è), o None se si
        resta: quella registrata dal vivo per lo stesso fotogramma, oppure la regola del ritardo."""
        if self.registrata is None:
            return self.da_cambiare(ritardo, code_vuote, caduta)
        if fotogramma is None or fotogramma.percorso is None:
            return None
        posa = self.registrata.get((telecamera_id, Path(fotogramma.percorso).name))
        if posa is None or posa == self.posa:
            return None
        return posa

    def da_cambiare(self, ritardo: float, code_vuote: bool, caduta: bool) -> str | None:
        """La posa a cui passare adesso, o None se si resta."""
        if not self.automatico or caduta:
            return None
        if self.posa == "s" and ritardo > SECONDI_PER_PASSARE_A_N:
            return "n"
        if self.posa == "n" and code_vuote:
            return "s"
        return None


class AvvisoRitardo:
    """I messaggi del ritardo per la famiglia: niente numeri tecnici, minuti e la promessa che non si perde niente."""

    def __init__(self):
        self.ultimo_avviso = None   # time.monotonic() dell'ultimo "behind"; None se non è stato detto

    def guarda(self, ritardo: float, adesso: float) -> None:
        if ritardo > SECONDI_PER_DIRE_IL_RITARDO:
            if self.ultimo_avviso is None or adesso - self.ultimo_avviso >= SECONDI_TRA_AVVISI_DI_RITARDO:
                minuti = str(round(ritardo / 60))
                print("SAGE Home is " + minuti + " minutes behind (a busy moment). Nothing is lost: events will "
                      "appear a little late. " + aiuto("problem-behind"))
                self.ultimo_avviso = adesso
        elif ritardo < SECONDI_DI_RITARDO_RECUPERATO and self.ultimo_avviso is not None:
            print("SAGE Home has caught up.")
            self.ultimo_avviso = None


def una_caduta_in_corso(telecamere: list) -> bool:
    for telecamera in telecamere:
        if caduta_in_corso(telecamera):
            return True
    return False


def controlla_la_posa(telecamere: list, percezione, cambio: CambioPosa, ritardo: float, code_vuote: bool,
                      registro: RegistroLocale, backend: Backend | None, telecamera_id: str | None = None,
                      fotogramma: Fotogramma | None = None) -> None:
    """Prima di ogni fotogramma preso dalla coda: se va cambiata, la posa cambia per tutte le telecamere. I passi
    dell'ultimo secondo partono (non si torna indietro a prima del cambio) e i classificatori delle cadute
    ricominciano le loro finestre con quello della posa nuova; inseguimento e stato a terra / in piedi restano."""
    nuova = cambio.scegli(ritardo, code_vuote, una_caduta_in_corso(telecamere), telecamera_id, fotogramma)
    if nuova is None:
        return
    for telecamera in telecamere:
        for passo in telecamera.passi:
            registra(passo.eventi, registro, backend)
        telecamera.passi.clear()
        for analizzatore in telecamera.analizzatori:
            if isinstance(analizzatore, AnalizzatoreCaduta):
                analizzatore.cambia_classificatore(cambio.classificatori[nuova])
    percezione.usa_posa(POSE[nuova])
    cambio.posa = nuova
    if cambio.registrata is not None:
        print("pose " + nuova + ", as in the live run")
    elif nuova == "n":
        print("SAGE Home is " + str(round(ritardo)) + " seconds behind: it uses its faster recognition until it "
              "catches up.")
    else:
        print("SAGE Home is back to its most accurate recognition.")


@dataclass
class StatoTelecamera:
    """Quello che cambia a ogni fotogramma analizzato: si copia per poterci tornare."""

    tracker: object
    analizzatori: list
    segni: RilevatoreSegni


@dataclass
class Letto:
    numero: int               # quanti fotogrammi la sorgente aveva già dato prima di questo
    fotogramma: Fotogramma


@dataclass
class Passo:
    """Un fotogramma analizzato dell'ultimo secondo: lo stato di prima, per tornarci, e gli eventi che ha dato. Gli
    eventi partono solo quando il passo esce dall'ultimo secondo, perché un ritorno indietro li rifà."""

    numero: int
    stato: StatoTelecamera
    eventi: list


@dataclass
class Telecamera:
    """Una telecamera mentre il programma gira."""

    id: str
    stanza: str
    sorgente: object      # VideoRegistrato o FlussoDalVivo
    analizzatori: list
    usa_oggetti: bool     # qualche analizzatore ha bisogno del rilevatore di oggetti
    segni: RilevatoreSegni
    tracker: object = None
    letti: deque = field(default_factory=deque)   # ultimi FOTOGRAMMI_IN_MEMORIA fotogrammi letti (Letto)
    passi: deque = field(default_factory=deque)   # ultimi PASSI_INDIETRO + 1 fotogrammi analizzati (Passo)
    letti_finora: int = 0
    secondi_ultimo_analizzato: float | None = None
    veloce_fino_a: datetime.datetime | None = None  # 10 al secondo fino a quest'ora
    # una sola per tutta la casa, la stessa in tutte le telecamere (vede le persone di tutte)
    inattivita: AnalizzatoreInattivita | None = None
    # livello della bottiglia dalle 21 alle 21: uno per la casa anche lui (conta le persone di tutte le telecamere)
    bottiglia: AnalizzatoreBottigliaGiorno | None = None
    notte: FasciaOraria | None = None      # orari_notte della casa
    risparmio: bool = False                # standby e notte lenta
    pixel: ControlloPixel = field(default_factory=ControlloPixel)
    in_standby: bool = False
    numero_ultimo_analizzato: int | None = None
    viste_ultimo_analizzato: int | None = None       # persone della posa, anche senza traccia
    tracciate_ultimo_analizzato: int | None = None
    pieno_fino_a: datetime.datetime | None = None    # di notte a ritmo pieno fino a quest'ora
    a_terra_ultimo_analizzato: bool = False          # di notte: qualcuno a terra fuori dal letto
    in_piedi_ultimo_analizzato: int = 0              # di notte: quante persone in piedi
    ferme: PersoneFerme = field(default_factory=PersoneFerme)   # persone mai mosse da quando sono comparse
    # telecamera spostata: le zone com'erano, per rifare gli analizzatori con le zone spostate o senza quelli di zona
    locale: TelecameraLocale | None = None
    personalizzazione: Personalizzazione | None = None
    specialisti: Specialisti | None = None
    spostamento: ControlloSpostamento | None = None
    cartella_riferimenti: Path | None = None     # dove salvare la foto di riferimento se manca
    secondi_prossimo_controllo: float | None = None
    omografia_delle_zone: object = None          # le zone sono spostate con questa (numpy 3×3), None: come disegnate
    zone_ferme: bool = False                     # spostata di molto: analizzatori di zona fermi
    box_persone_ultimo_analizzato: list = field(default_factory=list)
    ripassando: bool = False                         # dentro un ripasso (per il registro della modalità prova)


# telecamera spostata di molto: si fermano gli analizzatori che vivono di una zona (portapillole, tavolo, porta del
# bagno, portone, letto di notte). Cadute, agitazione, sonno e bevute continuano: le zone li aiutano soltanto
ANALIZZATORI_DI_ZONA = (AnalizzatoreFarmaco, AnalizzatorePasto, AnalizzatoreBagno, AnalizzatoreUscita,
                        AnalizzatoreAlzataNotturna, AnalizzatorePresenzaNotturna)
# gli analizzatori che non guardano le persone mai mosse (ferme.py); inattività, bottiglia e segni nemmeno
ANALIZZATORI_SENZA_PERSONE_FERME = (AnalizzatoreCaduta, AnalizzatoreFarmaco, AnalizzatorePasto, AnalizzatoreBevuta)


@dataclass
class Analizzato:
    osservazione: Osservazione
    segno: bool           # c'è il segno di un evento


def crea_analizzatori(telecamera: TelecameraLocale, personalizzazione: Personalizzazione,
                      specialisti: Specialisti) -> list:
    analizzatori = []
    for nome in telecamera.analizzatori:
        if nome == "uscita":
            portone = personalizzazione.regole.portone_zona_id
            analizzatori.append(AnalizzatoreUscita(telecamera, portone, specialisti.porta))
        elif nome == "caduta":
            analizzatori.append(AnalizzatoreCaduta(telecamera, specialisti.cadute))
        elif nome == "bevuta":
            analizzatori.append(AnalizzatoreBevuta(telecamera, personalizzazione))
        elif nome == "farmaco":
            analizzatori.append(AnalizzatoreFarmaco(telecamera, specialisti.riconoscitore, specialisti.farmaci,
                                                    specialisti.gesti))
        elif nome == "pasto":
            analizzatori.append(AnalizzatorePasto(telecamera, specialisti.piatto))
        elif nome == "alzata_notturna":
            notte = personalizzazione.regole.orari_notte
            # senza zona letto la telecamera dice solo che di notte qualcuno è passato di qui
            if len(zone_del_tipo(telecamera, "letto")) > 0:
                analizzatori.append(AnalizzatoreAlzataNotturna(telecamera, notte))
            else:
                analizzatori.append(AnalizzatorePresenzaNotturna(telecamera, notte))
        elif nome == "inattivita":
            continue  # una per tutta la casa: la crea prepara_telecamere
        elif nome == "bagno":
            if len(zone_del_tipo(telecamera, "bagno")) > 0:
                analizzatori.append(AnalizzatoreBagno(telecamera))
            else:
                print(telecamera.nome + ": draw the bathroom door to count bathroom visits (Connect cameras). "
                      + aiuto("problem-zones"))
        elif nome == "agitazione":
            analizzatori.append(AnalizzatoreAgitazione(telecamera))
        elif nome == "sonno":
            # il letto lo trova il rilevatore; senza rilevatore serve la zona letto
            if specialisti.letti is not None or len(zone_del_tipo(telecamera, "letto")) > 0:
                analizzatori.append(AnalizzatoreSonno(telecamera, specialisti.letti))
            else:
                print(telecamera.nome + ": draw the bed to measure time in bed (Connect cameras). "
                      + aiuto("problem-zones"))
        else:
            print(telecamera.nome + ": " + nome + " is not available yet.")
    return analizzatori


def prepara_telecamere(configurazione: ConfigurazioneCasa, fps: float, specialisti: Specialisti,
                       risparmio: bool, inizio: float | None = None, aperte: dict | None = None,
                       cartella_riferimenti: Path | None = None) -> list:
    """inizio: time.monotonic() dell'ora di inizio (ora_di_inizio), da cui contano i secondi delle telecamere dal
    vivo; None: adesso. aperte: id → (TelecameraLocale, Telecamera) di prima (Ricarica): la telecamera con lo stesso
    indirizzo tiene la sua sorgente, cioè la sua coda di fotogrammi, e il suo tracker. cartella_riferimenti: la
    cartella di zone.json, con le foto delle telecamere per accorgersi se sono state spostate (spostamento.py)."""
    if aperte is None:
        aperte = {}
    if inizio is None:
        inizio = time.monotonic()
    # inattività: basta che una telecamera la chieda; conta chi è visto da qualunque telecamera
    inattivita = None
    # livello della bottiglia dalle 21 alle 21 (Marco, 04/12): sulla prima telecamera con le bevute
    bottiglia = None
    for telecamera_locale in configurazione.telecamere:
        if "bevuta" in telecamera_locale.analizzatori and bottiglia is None:
            bottiglia = AnalizzatoreBottigliaGiorno(telecamera_locale, configurazione.personalizzazione)
    for telecamera_locale in configurazione.telecamere:
        if "inattivita" in telecamera_locale.analizzatori and inattivita is None:
            inattivita = AnalizzatoreInattivita(configurazione.personalizzazione.regole)
    telecamere = []
    for telecamera_locale in configurazione.telecamere:
        analizzatori = crea_analizzatori(telecamera_locale, configurazione.personalizzazione, specialisti)
        usa_oggetti = False
        for analizzatore in analizzatori:
            if analizzatore.usa_oggetti:
                usa_oggetti = True
        # il flusso piccolo serve solo allo standby: senza risparmio si legge sempre il grande (dal vivo sempre il
        # grande, sorgenti.py)
        sorgente_piccola = None
        if risparmio:
            sorgente_piccola = telecamera_locale.sorgente_piccola
        tracker = None
        ferme = PersoneFerme()
        if stessa_sorgente(aperte, telecamera_locale):
            vecchia = aperte[telecamera_locale.id][1]
            sorgente = vecchia.sorgente
            tracker = vecchia.tracker
            ferme = vecchia.ferme
        else:
            sorgente = apri_sorgente(telecamera_locale, fps, sorgente_piccola, inizio)
        segni = RilevatoreSegni(telecamera_locale, configurazione.personalizzazione.regole.portone_zona_id)
        telecamera = Telecamera(telecamera_locale.id, telecamera_locale.stanza, sorgente, analizzatori, usa_oggetti,
                                segni, tracker)
        telecamera.ferme = ferme
        telecamera.locale = telecamera_locale
        telecamera.personalizzazione = configurazione.personalizzazione
        telecamera.specialisti = specialisti
        if cartella_riferimenti is not None and len(telecamera_locale.zone) > 0:
            telecamera.cartella_riferimenti = cartella_riferimenti
            riferimento = leggi_riferimento(cartella_riferimenti, telecamera_locale.id)
            if riferimento is not None:
                telecamera.spostamento = ControlloSpostamento(riferimento)
        telecamera.inattivita = inattivita
        telecamera.bottiglia = bottiglia
        telecamera.notte = configurazione.personalizzazione.regole.orari_notte
        telecamera.risparmio = risparmio
        telecamere.append(telecamera)
    if inattivita is not None:
        inattivita.telecamere = telecamere  # per sapere se qualcuno dorme
    return telecamere


def stessa_sorgente(aperte: dict, telecamera_locale: TelecameraLocale) -> bool:
    """La telecamera c'era già, con lo stesso indirizzo (anche quello piccolo) e la sua sorgente ancora aperta."""
    if telecamera_locale.id not in aperte:
        return False
    vecchia_locale = aperte[telecamera_locale.id][0]
    if vecchia_locale.sorgente != telecamera_locale.sorgente:
        return False
    return vecchia_locale.sorgente_piccola == telecamera_locale.sorgente_piccola


def registra(eventi: list, registro: RegistroLocale, backend: Backend | None) -> None:
    """Salva gli eventi grezzi degli analizzatori; se c'è un urgente lo manda subito (allarme nella web app, D10).
    Niente fusione qui: i doppioni tra telecamere li coordina il backend (API.md, Marco 24/11)."""
    c_e_un_urgente = False
    for evento in eventi:
        registro.salva(evento)
        if diagnostica.diario is not None:
            diagnostica.diario.evento(evento)
        # per la famiglia quando, cosa e dove (Marco, 07/12: niente numeri tecnici come la confidenza)
        ora = evento.inizio.strftime("%Y-%m-%d %H:%M:%S")
        print(ora + "  " + NOMI_DEGLI_EVENTI[evento.tipo] + " - " + evento.stanza)
        if evento.tipo in TIPI_URGENTI:
            c_e_un_urgente = True
    if c_e_un_urgente and backend is not None:
        invia_in_sospeso(registro, backend, True)


def fine_sorgente(telecamera: Telecamera, registro: RegistroLocale, backend: Backend | None) -> None:
    """La sorgente è finita (fine del video o flusso interrotto): partono gli eventi dell'ultimo secondo e gli
    analizzatori chiudono quello che è in corso."""
    print("camera " + telecamera.id + ": video ended")
    chiudi_la_telecamera(telecamera, registro, backend)


def chiudi_la_telecamera(telecamera: Telecamera, registro: RegistroLocale, backend: Backend | None) -> None:
    for passo in telecamera.passi:
        registra(passo.eventi, registro, backend)
    telecamera.passi.clear()
    for analizzatore in telecamera.analizzatori:
        registra(analizzatore.fine(), registro, backend)


def chiudi_gli_analizzatori(telecamere: list, registro: RegistroLocale, backend: Backend | None) -> None:
    """Riavvio o Ctrl+C (Marco, 08/12): partono gli eventi dell'ultimo secondo e ogni analizzatore chiude quello che ha
    in corso (un pasto a metà), che altrimenti andrebbe perso. Anche la giornata della bottiglia che aspettava la
    lettura delle 21. Le sorgenti già finite hanno chiuso da sole (fine_sorgente)."""
    for telecamera in telecamere:
        if not telecamera.sorgente.finita:
            chiudi_la_telecamera(telecamera, registro, backend)
    if len(telecamere) > 0 and telecamere[0].bottiglia is not None:
        registra(telecamere[0].bottiglia.fine(), registro, backend)


def copia_dello_stato(telecamera: Telecamera) -> StatoTelecamera:
    # i modelli dentro gli analizzatori non si copiano (__deepcopy__ che ridà sé stesso). Nemmeno le tracce rimosse dal
    # tracker che non cambiano più: dopo ore di lavoro sono 1000 e copiarle costava 26 ms a fotogramma analizzato
    # contro 1 ms (profilo del 09/12, coordinatore: SAGE Home fino a 6 minuti indietro)
    stato = StatoTelecamera(telecamera.tracker, telecamera.analizzatori, telecamera.segni)
    memo = {}
    for traccia in tracce_ferme(telecamera.tracker):
        memo[id(traccia)] = traccia
    return copy.deepcopy(stato, memo)


def tracce_ferme(tracker) -> list:
    """Le tracce rimosse che non sono più tra quelle seguite o perse: il tracker di Ultralytics non le cambia più, le
    guarda solo per numero (sub_stracks), quindi la copia può tenere le stesse."""
    if not hasattr(tracker, "removed_stracks"):
        return []
    vive = set()
    for traccia in tracker.tracked_stracks:
        vive.add(id(traccia))
    for traccia in tracker.lost_stracks:
        vive.add(id(traccia))
    ferme = []
    for traccia in tracker.removed_stracks:
        if id(traccia) not in vive:
            ferme.append(traccia)
    return ferme


def rimetti_lo_stato(telecamera: Telecamera, stato: StatoTelecamera) -> None:
    telecamera.tracker = stato.tracker
    telecamera.analizzatori = stato.analizzatori
    telecamera.segni = stato.segni


def ora_del_letto(letto: Letto, ora_inizio: datetime.datetime) -> datetime.datetime:
    return ora_inizio + datetime.timedelta(seconds=letto.fotogramma.secondi)


def persone_viste(osservazione: Osservazione) -> list:
    """Le persone della posa anche senza traccia confermata; se la percezione non le dà, quelle tracciate."""
    if osservazione.persone_rilevate is None:
        return osservazione.persone
    return osservazione.persone_rilevate


def di_notte(telecamera: Telecamera, ora: datetime.datetime) -> bool:
    return telecamera.risparmio and telecamera.notte is not None and dentro_fascia(ora, telecamera.notte)


def veloce(telecamera: Telecamera, ora: datetime.datetime) -> bool:
    return telecamera.veloce_fino_a is not None and ora <= telecamera.veloce_fino_a


def notte_lenta(telecamera: Telecamera, ora: datetime.datetime) -> bool:
    """Di notte un fotogramma ogni 3 s, se non c'è un segno o un cambiamento recente."""
    if not di_notte(telecamera, ora) or veloce(telecamera, ora):
        return False
    return telecamera.pieno_fino_a is None or ora > telecamera.pieno_fino_a


def e_il_turno(telecamera: Telecamera, letto: Letto, ora: datetime.datetime) -> bool:
    """Si analizza questo fotogramma? Tutti dopo un segno, 5 al secondo, uno ogni 3 s di notte."""
    if telecamera.secondi_ultimo_analizzato is None or veloce(telecamera, ora):
        return True
    intervallo = SECONDI_TRA_ANALIZZATI
    if notte_lenta(telecamera, ora):
        intervallo = SECONDI_TRA_ANALIZZATI_DI_NOTTE
    return letto.fotogramma.secondi - telecamera.secondi_ultimo_analizzato >= intervallo


def controlla_le_telecamere_in_standby(inattivita: AnalizzatoreInattivita, ora: datetime.datetime, percezione,
                                       registro: RegistroLocale, backend: Backend | None) -> None:
    """Prima dell'allarme di inattività una posa di controllo sull'ultimo fotogramma delle telecamere in standby (chi
    dorme fermo sul divano non cambia i pixel, coordinatore 02/12): se una vede qualcuno, conta come vista."""
    for telecamera in inattivita.telecamere:
        if not telecamera.in_standby:
            continue
        immagine = immagine_di(telecamera.letti[-1].fotogramma)
        persone = telecamera.ferme.fuori_dai_posti_fermi(percezione.persone_senza_tracker(immagine))
        if len(persone) > 0:
            osservazione = Osservazione(telecamera.id, telecamera.stanza, ora, immagine, persone, [])
            registra(inattivita.elabora(osservazione), registro, backend)
            return


def scrivi_nel_diario(telecamera: Telecamera, letto: Letto, modo: str, osservazione: Osservazione | None) -> None:
    """Una riga di fotogrammi.jsonl in modalità prova o diagnostica (diagnostica.py): il fotogramma preso dalla coda
    o rianalizzato, con posa, modo e ritardo; se è stato analizzato anche tempi, persone, oggetti e lo stato degli
    analizzatori."""
    diario = diagnostica.diario
    if diario is None:
        return
    nome_file = None
    if letto.fotogramma.percorso is not None:
        nome_file = Path(letto.fotogramma.percorso).name
    riga = {"telecamera": telecamera.id, "numero": letto.numero, "file": nome_file,
            "secondi": letto.fotogramma.secondi, "ritardo": round(diario.ritardo, 2), "posa": diario.posa,
            "modo": modo}
    if osservazione is not None:
        riga["ms"] = dict(diagnostica.tempi)
        riga["persone"] = diagnostica.persone_per_il_diario(osservazione.persone)
        riga["oggetti"] = diagnostica.oggetti_per_il_diario(osservazione.oggetti)
        riga["contenitori_incerti"] = diagnostica.oggetti_per_il_diario(osservazione.contenitori_incerti)
        stati = {}
        for analizzatore in telecamera.analizzatori:
            if hasattr(analizzatore, "stato_per_il_diario"):
                stato = diagnostica.riassunto(analizzatore.stato_per_il_diario())
                stati[type(analizzatore).__name__] = stato
        riga["analizzatori"] = stati
        riga["persone_ferme"] = telecamera.ferme.per_il_diario()
    diario.fotogramma(riga)


def analizza(telecamera: Telecamera, letto: Letto, percezione, ora_inizio: datetime.datetime,
             registro: RegistroLocale, backend: Backend | None) -> Analizzato:
    """Percezione e analizzatori su un fotogramma letto."""
    stato_prima = copia_dello_stato(telecamera)
    fotogramma = letto.fotogramma
    ora = ora_del_letto(letto, ora_inizio)
    # il modo per il registro della modalità prova, deciso prima che l'analisi accenda la modalità veloce
    modo = "normal"
    if telecamera.ripassando:
        modo = "reanalysis"
    elif veloce(telecamera, ora):
        modo = "fast"
    elif notte_lenta(telecamera, ora):
        modo = "night"
    diagnostica.tempi.clear()
    partenza = time.perf_counter()
    immagine = immagine_di(fotogramma)
    diagnostica.tempi["lettura_ms"] = round((time.perf_counter() - partenza) * 1000, 1)
    osservazione = percezione.osserva(immagine, telecamera.tracker, telecamera.usa_oggetti, telecamera.id,
                                      telecamera.stanza, ora)
    # le persone mai mosse da quando sono comparse (un vestito appeso) non contano per cadute, inattività, pasti,
    # farmaci, bevute e i loro segni (coordinatore, 09/12; ferme.py)
    senza_ferme = telecamera.ferme.togli(osservazione)
    eventi = []
    for analizzatore in telecamera.analizzatori:
        partenza_analizzatore = time.perf_counter()
        vista = osservazione
        if isinstance(analizzatore, ANALIZZATORI_SENZA_PERSONE_FERME):
            vista = senza_ferme
        for evento in analizzatore.elabora(vista):
            eventi.append(evento)
        nome = type(analizzatore).__name__ + "_ms"
        diagnostica.tempi[nome] = round((time.perf_counter() - partenza_analizzatore) * 1000, 1)
    diagnostica.tempi["totale_ms"] = round((time.perf_counter() - partenza) * 1000, 1)
    scrivi_nel_diario(telecamera, letto, modo, osservazione)
    # l'inattività non torna indietro con la telecamera (non è nello stato copiato): i suoi eventi partono subito,
    # altrimenti un ripasso li butterebbe senza rifarli
    # anche la bottiglia è fuori dallo stato copiato: i suoi eventi partono subito
    if telecamera.bottiglia is not None:
        registra(telecamera.bottiglia.elabora(senza_ferme), registro, backend)
    if telecamera.inattivita is not None:
        if len(senza_ferme.persone) == 0 and telecamera.inattivita.scade(ora):
            controlla_le_telecamere_in_standby(telecamera.inattivita, ora, percezione, registro, backend)
        registra(telecamera.inattivita.elabora(senza_ferme), registro, backend)
    segno = telecamera.segni.c_e_un_segno(senza_ferme)
    if segno:
        telecamera.veloce_fino_a = ora + datetime.timedelta(seconds=SECONDI_DOPO_IL_SEGNO)
    telecamera.secondi_ultimo_analizzato = fotogramma.secondi
    telecamera.numero_ultimo_analizzato = letto.numero
    telecamera.viste_ultimo_analizzato = len(persone_viste(osservazione))
    telecamera.box_persone_ultimo_analizzato = []
    for persona in persone_viste(osservazione):
        telecamera.box_persone_ultimo_analizzato.append(persona.box)
    telecamera.tracciate_ultimo_analizzato = len(osservazione.persone)
    telecamera.passi.append(Passo(letto.numero, stato_prima, eventi))
    # un passo esce (e i suoi eventi partono) quando non ci si può più tornare: è più vecchio di PASSI_INDIETRO
    # analizzati o il suo fotogramma non è più in memoria (di notte i passi sono a 3 s l'uno dall'altro)
    while len(telecamera.passi) > PASSI_INDIETRO + 1 or telecamera.passi[0].numero < telecamera.letti[0].numero:
        uscito = telecamera.passi.popleft()
        registra(uscito.eventi, registro, backend)
    return Analizzato(osservazione, segno)


def ripassa(telecamera: Telecamera, da_numero: int, percezione, ora_inizio: datetime.datetime,
            registro: RegistroLocale, backend: Backend | None) -> None:
    """Rianalizza in ordine di tempo i fotogrammi in memoria da da_numero in poi, ognuno se è il suo turno (tutti
    dopo un segno). Senza altri ritorni indietro: tracker e analizzatori vedono i fotogrammi sempre in avanti."""
    da_ripassare = []
    for letto in telecamera.letti:
        if letto.numero >= da_numero:
            da_ripassare.append(letto)
    telecamera.secondi_ultimo_analizzato = None
    telecamera.ripassando = True
    for letto in da_ripassare:
        if e_il_turno(telecamera, letto, ora_del_letto(letto, ora_inizio)):
            analizza(telecamera, letto, percezione, ora_inizio, registro, backend)
    telecamera.ripassando = False


def torna_indietro(telecamera: Telecamera, percezione, ora_inizio: datetime.datetime, registro: RegistroLocale,
                   backend: Backend | None) -> None:
    """Primo segno di un evento: si riparte dallo stato del passo più vecchio (1 s fa, di notte l'analizzato prima)
    e si rianalizzano, in ordine di tempo, tutti i fotogrammi letti da lì. Gli eventi di quei passi si buttano: li
    rifà il ripasso."""
    primo = telecamera.passi[0]
    rimetti_lo_stato(telecamera, primo.stato)
    telecamera.passi.clear()
    ripassa(telecamera, primo.numero, percezione, ora_inizio, registro, backend)


def rifai_l_ultimo(telecamera: Telecamera, da_numero: int, percezione, ora_inizio: datetime.datetime,
                   registro: RegistroLocale, backend: Backend | None) -> None:
    """Di notte: si butta l'ultimo analizzato (il fotogramma di adesso), si riparte dallo stato che c'era dopo
    l'analizzato prima e si rianalizza a ritmo pieno da da_numero."""
    ultimo = telecamera.passi.pop()
    rimetti_lo_stato(telecamera, ultimo.stato)
    ripassa(telecamera, da_numero, percezione, ora_inizio, registro, backend)


def qualcuno_a_terra(telecamera: Telecamera, osservazione: Osservazione) -> bool:
    altezza = osservazione.immagine.shape[0]
    larghezza = osservazione.immagine.shape[1]
    persone = persone_viste(osservazione) + osservazione.persone
    for analizzatore in telecamera.analizzatori:
        if isinstance(analizzatore, AnalizzatoreCaduta):
            if analizzatore.a_terra_fuori_dal_letto(persone, larghezza, altezza):
                return True
    return False


def quanti_in_piedi(telecamera: Telecamera, osservazione: Osservazione) -> int:
    """Le persone in piedi, solo dove gira la regola delle cadute."""
    if not ha_la_regola_delle_cadute(telecamera):
        return 0
    altezza = osservazione.immagine.shape[0]
    larghezza = osservazione.immagine.shape[1]
    quanti = 0
    for persona in persone_viste(osservazione):
        if in_piedi(persona, larghezza, altezza):
            quanti = quanti + 1
    return quanti


def ha_la_regola_delle_cadute(telecamera: Telecamera) -> bool:
    for analizzatore in telecamera.analizzatori:
        if isinstance(analizzatore, AnalizzatoreCaduta):
            return True
    return False


def caduta_in_corso(telecamera: Telecamera) -> bool:
    for analizzatore in telecamera.analizzatori:
        if isinstance(analizzatore, AnalizzatoreCaduta) and analizzatore.in_corso():
            return True
    return False


def momento_del_cambiamento(telecamera: Telecamera, numero_prima: int, numero_adesso: int, viste_prima: int,
                            percezione) -> int:
    """Il primo fotogramma tra i due analizzati in cui la posa non vede più viste_prima persone, cercato per
    bisezione tra quelli a 5 al secondo (3-4 pose invece di 15). Il numero del fotogramma."""
    candidati = []
    ultimo_secondo = secondi_del_letto(telecamera, numero_prima)
    for letto in telecamera.letti:
        if letto.numero <= numero_prima or letto.numero >= numero_adesso:
            continue
        secondi = letto.fotogramma.secondi
        if secondi - ultimo_secondo >= SECONDI_TRA_ANALIZZATI:
            candidati.append(letto)
            ultimo_secondo = secondi
    # basso: l'ultimo candidato con le persone di prima (-1: l'analizzato prima); alto: il primo cambiato
    basso = -1
    alto = len(candidati)
    while alto - basso > 1:
        mezzo = (basso + alto) // 2
        viste = len(percezione.persone_senza_tracker(immagine_di(candidati[mezzo].fotogramma)))
        if viste == viste_prima:
            basso = mezzo
        else:
            alto = mezzo
    if alto == len(candidati):
        return numero_adesso
    return candidati[alto].numero


def secondi_del_letto(telecamera: Telecamera, numero: int) -> float:
    for letto in telecamera.letti:
        if letto.numero == numero:
            return letto.fotogramma.secondi
    return telecamera.letti[0].fotogramma.secondi - 1.0  # già uscito dalla memoria: vanno bene tutti


def primo_al_passo_dopo(telecamera: Telecamera, numero_prima: int) -> int:
    """Il primo fotogramma in memoria a un passo dei 5 al secondo dopo l'analizzato prima: il ripasso resta sulla
    stessa griglia degli analizzati (di giorno 0,0 0,2 0,4 ...)."""
    secondi_prima = secondi_del_letto(telecamera, numero_prima)
    for letto in telecamera.letti:
        if letto.fotogramma.secondi - secondi_prima >= SECONDI_TRA_ANALIZZATI:
            return letto.numero
    return telecamera.letti[-1].numero


def primo_del_secondo_prima(telecamera: Telecamera, numero: int, numero_prima: int) -> int:
    """Il primo fotogramma in memoria da un secondo prima del fotogramma `numero`, ma dopo l'analizzato prima."""
    secondi = None
    for letto in telecamera.letti:
        if letto.numero == numero:
            secondi = letto.fotogramma.secondi
    for letto in telecamera.letti:
        if letto.numero > numero_prima and letto.fotogramma.secondi >= secondi - 1.0:
            return letto.numero
    return numero


def controlla_la_notte(telecamera: Telecamera, letto: Letto, analizzato: Analizzato, era_lenta: bool,
                       numero_prima: int | None, viste_prima: int | None, tracciate_prima: int | None, percezione,
                       ora_inizio: datetime.datetime, registro: RegistroLocale, backend: Backend | None) -> None:
    """Dopo un fotogramma analizzato di notte: con un cambiamento si passa (o si resta) a ritmo pieno; se si era a un
    fotogramma ogni 3 s si rianalizza quello che è successo nel frattempo."""
    osservazione = analizzato.osservazione
    viste = len(persone_viste(osservazione))
    # solo chi è appena finito a terra: chi dorme sul divano (a terra per la geometria) non fa ripassare ogni 3 s
    a_terra = qualcuno_a_terra(telecamera, osservazione)
    appena_a_terra = a_terra and not telecamera.a_terra_ultimo_analizzato
    telecamera.a_terra_ultimo_analizzato = a_terra
    # una caduta comincia sempre in piedi: chi era in piedi all'analizzato prima e adesso non lo è più (a metà caduta,
    # o a terra ma non ancora per la geometria) fa ripassare anche lui l'intervallo. Con il solo "a terra" sul test
    # pubblico la posa s perdeva 6 cadute su 23: al fotogramma dopo la persona era a terra da più di 3 s dall'ultimo
    # "in piedi" e la caduta non era più rapida
    # (chi è uscito dalla vista non conta: per lui c'è la bisezione)
    persone_in_piedi = quanti_in_piedi(telecamera, osservazione)
    usciti = 0
    if viste_prima is not None and viste < viste_prima:
        usciti = viste_prima - viste
    meno_in_piedi = persone_in_piedi + usciti < telecamera.in_piedi_ultimo_analizzato
    telecamera.in_piedi_ultimo_analizzato = persone_in_piedi
    giu = appena_a_terra or meno_in_piedi
    cambiate = False
    if viste_prima is not None:
        cambiate = viste != viste_prima or len(osservazione.persone) != tracciate_prima
    if not giu and not cambiate and not caduta_in_corso(telecamera):
        return
    telecamera.pieno_fino_a = osservazione.ora + datetime.timedelta(seconds=SECONDI_A_RITMO_PIENO)
    if not era_lenta or numero_prima is None:
        return
    if giu:
        # tutto l'intervallo: la caduta può essere cominciata subito dopo l'analizzato prima
        da_numero = primo_al_passo_dopo(telecamera, numero_prima)
        rifai_l_ultimo(telecamera, da_numero, percezione, ora_inizio, registro, backend)
    elif viste != viste_prima:
        momento = momento_del_cambiamento(telecamera, numero_prima, letto.numero, viste_prima, percezione)
        da_numero = primo_del_secondo_prima(telecamera, momento, numero_prima)
        rifai_l_ultimo(telecamera, da_numero, percezione, ora_inizio, registro, backend)
    # cambiano solo le persone tracciate (il tracker ha perso chi si è mosso molto in 3 s): ritmo pieno da adesso


def bottiglia_da_leggere(telecamera: Telecamera) -> bool:
    """Dalle 21 finché non c'è la lettura della bottiglia la sua telecamera resta sveglia (bottiglia_giorno.py)."""
    return telecamera.bottiglia is not None and telecamera.bottiglia.vuole_leggere(telecamera.id)


def puo_andare_in_standby(telecamera: Telecamera, letto: Letto, ora: datetime.datetime) -> bool:
    if not telecamera.risparmio or not telecamera.pixel.ferma_da_abbastanza(letto.fotogramma.secondi):
        return False
    # gli analizzatori devono aver visto la scena ferma
    ultimo = telecamera.secondi_ultimo_analizzato
    if ultimo is None or ultimo < telecamera.pixel.ferma_da:
        return False
    if veloce(telecamera, ora) or bottiglia_da_leggere(telecamera):
        return False
    for analizzatore in telecamera.analizzatori:
        if analizzatore.in_corso():
            return False
    return True


def entra_in_standby(telecamera: Telecamera, registro: RegistroLocale, backend: Backend | None) -> None:
    """Gli eventi dei passi partono subito: dopo lo standby non si torna più a prima."""
    for passo in telecamera.passi:
        registra(passo.eventi, registro, backend)
    telecamera.passi.clear()
    telecamera.in_standby = True
    if ha_il_flusso_piccolo(telecamera):
        telecamera.sorgente.passa_alla_piccola(telecamera.letti[-1].fotogramma.secondi)
        telecamera.pixel.nuovo_riferimento()


def ha_il_flusso_piccolo(telecamera: Telecamera) -> bool:
    """In standby si legge la copia piccola del file (sorgente_piccola della configurazione)?"""
    return isinstance(telecamera.sorgente, VideoConCopiaPiccola)


def torna_al_flusso_grande(telecamera: Telecamera) -> None:
    """Risveglio con la copia piccola: i fotogrammi in memoria diventano quelli grandi degli stessi istanti, così il
    ritorno indietro lavora come senza copia piccola."""
    piccoli = []
    for letto in telecamera.letti:
        piccoli.append(letto.fotogramma)
    grandi = telecamera.sorgente.passa_alla_grande(piccoli)
    for indice in range(len(grandi)):
        telecamera.letti[indice].fotogramma = grandi[indice]


def tieni_in_memoria(telecamera: Telecamera, quanti: int) -> None:
    """I fotogrammi più vecchi escono dalla memoria: non ci si torna più, quindi il file su disco delle telecamere
    dal vivo non serve più (Marco, 08/12)."""
    while len(telecamera.letti) > quanti:
        uscito = telecamera.letti.popleft()
        if uscito.fotogramma.percorso is not None:
            telecamera.sorgente.lascia(uscito.fotogramma)


def controlla_lo_spostamento(telecamera: Telecamera, fotogramma: Fotogramma, registro: RegistroLocale,
                             backend: Backend | None) -> None:
    """La telecamera è dove erano state disegnate le zone? (spostamento.py) Se si è spostata poco le zone la seguono;
    se si è spostata molto gli analizzatori di zona si fermano finché non torna a posto o le zone si ridisegnano."""
    if telecamera.cartella_riferimenti is None:
        return
    prossimo = telecamera.secondi_prossimo_controllo
    if prossimo is not None and fotogramma.secondi < prossimo:
        return
    immagine = immagine_di(fotogramma)
    telecamera.secondi_prossimo_controllo = fotogramma.secondi + SECONDI_TRA_CONTROLLI_SPOSTAMENTO
    if telecamera.spostamento is None:
        # zone di prima di questa versione, senza foto: vale com'è adesso
        salva_riferimento(telecamera.cartella_riferimenti, telecamera.id, immagine)
        telecamera.spostamento = ControlloSpostamento(immagine)
        return
    esito = telecamera.spostamento.controlla(immagine, telecamera.box_persone_ultimo_analizzato)
    if esito is None:
        # da confermare (o buio, o qualcuno davanti): si riguarda presto
        telecamera.secondi_prossimo_controllo = fotogramma.secondi + SECONDI_PER_CONFERMARE_LO_SPOSTAMENTO
        return
    if esito.tipo == "ferma":
        if telecamera.zone_ferme:
            print(telecamera.locale.nome + ": the camera is back where its zones were drawn.")
        if telecamera.zone_ferme or telecamera.omografia_delle_zone is not None:
            rifai_gli_analizzatori(telecamera, telecamera.locale.zone, False, registro, backend)
        telecamera.omografia_delle_zone = None
        telecamera.zone_ferme = False
    elif esito.tipo == "poco":
        gia_cosi = telecamera.omografia_delle_zone is not None and not telecamera.zone_ferme
        if gia_cosi and differenza(esito.omografia, telecamera.omografia_delle_zone) <= SPOSTAMENTO_TRASCURABILE:
            return
        zone = zone_spostate(telecamera.locale.zone, esito.omografia)
        rifai_gli_analizzatori(telecamera, zone, False, registro, backend)
        telecamera.omografia_delle_zone = esito.omografia
        telecamera.zone_ferme = False
    elif not telecamera.zone_ferme:
        print(telecamera.locale.nome + ": The camera has moved. Draw the zones again: "
              + indirizzo_della_pagina(PORTA_PAGINA) + " " + aiuto("problem-moved"))
        rifai_gli_analizzatori(telecamera, telecamera.locale.zone, True, registro, backend)
        telecamera.omografia_delle_zone = None
        telecamera.zone_ferme = True


def rifai_gli_analizzatori(telecamera: Telecamera, zone: list, senza_quelli_di_zona: bool, registro: RegistroLocale,
                           backend: Backend | None) -> None:
    """Gli analizzatori con queste zone (come per le impostazioni nuove: chiudono quello che avevano in corso); senza
    quelli di zona e senza i segni delle zone se la telecamera si è spostata di molto."""
    chiudi_la_telecamera(telecamera, registro, backend)
    locale = telecamera.locale.model_copy(update={"zone": zone})
    analizzatori = crea_analizzatori(locale, telecamera.personalizzazione, telecamera.specialisti)
    rimasti = []
    for analizzatore in analizzatori:
        if senza_quelli_di_zona and isinstance(analizzatore, ANALIZZATORI_DI_ZONA):
            continue
        rimasti.append(analizzatore)
    telecamera.analizzatori = rimasti
    locale_dei_segni = locale
    if senza_quelli_di_zona:
        locale_dei_segni = telecamera.locale.model_copy(update={"zone": []})
    portone = telecamera.personalizzazione.regole.portone_zona_id
    telecamera.segni = RilevatoreSegni(locale_dei_segni, portone)


def fotogramma_in_standby(telecamera: Telecamera, cambiata: bool, ora: datetime.datetime, percezione,
                          ora_inizio: datetime.datetime, registro: RegistroLocale, backend: Backend | None) -> None:
    """Un fotogramma letto in standby: niente modelli. Se i pixel sono cambiati si torna normali e si rianalizza dal
    secondo prima (i fotogrammi in memoria)."""
    tieni_in_memoria(telecamera, FOTOGRAMMI_IN_MEMORIA)
    # alle 21 la telecamera della bottiglia si sveglia anche a scena ferma, per leggerne il livello
    if cambiata or bottiglia_da_leggere(telecamera):
        telecamera.in_standby = False
        if ha_il_flusso_piccolo(telecamera):
            torna_al_flusso_grande(telecamera)
        # qualcuno ha urtato la telecamera? si guarda prima di rianalizzare
        telecamera.secondi_prossimo_controllo = None
        controlla_lo_spostamento(telecamera, telecamera.letti[-1].fotogramma, registro, backend)
        ripassa(telecamera, telecamera.letti[0].numero, percezione, ora_inizio, registro, backend)
        return
    inattivita = telecamera.inattivita
    if inattivita is not None and inattivita.scade(ora):
        controlla_le_telecamere_in_standby(inattivita, ora, percezione, registro, backend)
        if inattivita.scade(ora):
            # nessuno nemmeno con la posa di controllo: l'allarme parte da qui
            immagine = immagine_di(telecamera.letti[-1].fotogramma)
            osservazione = Osservazione(telecamera.id, telecamera.stanza, ora, immagine, [], [])
            registra(inattivita.elabora(osservazione), registro, backend)


def nuovo_fotogramma(telecamera: Telecamera, fotogramma: Fotogramma, percezione, ora_inizio: datetime.datetime,
                     registro: RegistroLocale, backend: Backend | None) -> None:
    letto = Letto(telecamera.letti_finora, fotogramma)
    telecamera.letti_finora = telecamera.letti_finora + 1
    telecamera.letti.append(letto)
    ora = ora_del_letto(letto, ora_inizio)
    if telecamera.bottiglia is not None:
        registra(telecamera.bottiglia.passa_il_tempo(ora), registro, backend)
    cambiata = False
    if telecamera.risparmio and fotogramma.cambiata is not None:
        # dal vivo il confronto dei pixel l'ha già fatto il thread che salva i fotogrammi (sorgenti.py)
        cambiata = fotogramma.cambiata
        telecamera.pixel.segna(cambiata, fotogramma.secondi)
    elif telecamera.risparmio:
        cambiata = telecamera.pixel.guarda(immagine_di(fotogramma), fotogramma.secondi)
    if telecamera.in_standby:
        scrivi_nel_diario(telecamera, letto, "standby", None)
        fotogramma_in_standby(telecamera, cambiata, ora, percezione, ora_inizio, registro, backend)
        return
    if di_notte(telecamera, ora):
        tieni_in_memoria(telecamera, FOTOGRAMMI_IN_MEMORIA_DI_NOTTE)
    else:
        tieni_in_memoria(telecamera, FOTOGRAMMI_IN_MEMORIA)
    if not e_il_turno(telecamera, letto, ora):
        scrivi_nel_diario(telecamera, letto, "skipped", None)
    else:
        controlla_lo_spostamento(telecamera, letto.fotogramma, registro, backend)
        era_veloce = veloce(telecamera, ora)
        era_lenta = notte_lenta(telecamera, ora)
        numero_prima = telecamera.numero_ultimo_analizzato
        viste_prima = telecamera.viste_ultimo_analizzato
        tracciate_prima = telecamera.tracciate_ultimo_analizzato
        analizzato = analizza(telecamera, letto, percezione, ora_inizio, registro, backend)
        if analizzato.segno and not era_veloce:
            torna_indietro(telecamera, percezione, ora_inizio, registro, backend)
        elif di_notte(telecamera, ora):
            controlla_la_notte(telecamera, letto, analizzato, era_lenta, numero_prima, viste_prima, tracciate_prima,
                               percezione, ora_inizio, registro, backend)
    if puo_andare_in_standby(telecamera, letto, ora):
        entra_in_standby(telecamera, registro, backend)


def prossima_telecamera(telecamere: list, registro: RegistroLocale, backend: Backend | None) -> Telecamera | None:
    """La telecamera con il fotogramma in attesa più vecchio (Marco, 08/12): tutte avanzano insieme nel tempo, e gli
    analizzatori condivisi (inattività, bottiglia) vedono le ore in ordine anche quando l'analisi è indietro. None se
    nessuna ha un fotogramma pronto. Le sorgenti appena finite (fine del video) chiudono qui."""
    scelta = None
    secondi_scelta = None
    for telecamera in telecamere:
        if telecamera.sorgente.finita:
            continue
        secondi = telecamera.sorgente.prossimi_secondi()
        if secondi is None:
            if telecamera.sorgente.finita:
                fine_sorgente(telecamera, registro, backend)
            continue
        if scelta is None or secondi < secondi_scelta:
            scelta = telecamera
            secondi_scelta = secondi
    return scelta


def tutte_finite(telecamere: list) -> bool:
    for telecamera in telecamere:
        if not telecamera.sorgente.finita:
            return False
    return True


def telecamere_senza_video(telecamere: list) -> list[str]:
    """Gli id delle telecamere dal vivo che non mandano video (Marco, 10/12: la web app lo dice alla famiglia)."""
    adesso = time.monotonic()
    senza_video = []
    for telecamera in telecamere:
        if isinstance(telecamera.sorgente, FlussoDalVivo) and telecamera.sorgente.senza_video(adesso):
            senza_video.append(telecamera.id)
    return senza_video


def scrivi_la_cattura(telecamere: list) -> None:
    """Una riga di cattura.jsonl per ogni telecamera dal vivo (modalità prova e diagnostica)."""
    adesso = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    for telecamera in telecamere:
        if isinstance(telecamera.sorgente, FlussoDalVivo):
            riga = telecamera.sorgente.statistiche_del_minuto()
            riga["telecamera"] = telecamera.id
            riga["ora"] = adesso
            diagnostica.diario.cattura(riga)


def ritardo_del_fotogramma(telecamera: Telecamera, fotogramma: Fotogramma) -> float:
    """Quanto è indietro l'analisi: adesso meno l'ora di cattura del fotogramma (dal vivo; 0 per i file video)."""
    if isinstance(telecamera.sorgente, FlussoDalVivo):
        ritardo = telecamera.sorgente.ritardo(fotogramma)
        # L'ora presa dallo stream può superare di poco l'orologio (prova di Marco, 09/12: -0,3 s e il server rifiutava
        # il ritardo negativo, SAGE Home si chiudeva): vuol dire che non è indietro.
        if ritardo < 0:
            return 0.0
        return ritardo
    return 0.0


class Ricarica:
    """Impostazioni o telecamere cambiate mentre SAGE Home gira (coordinatore, 09/12; prova a casa: le zone salvate
    alle 10:09 sono arrivate alle 10:19, dopo l'arretrato, e il riavvio ha buttato 1124 fotogrammi mai analizzati).
    Niente riavvio e la cattura non si ferma: la coda si analizza con le impostazioni vecchie fino al primo fotogramma
    catturato dal momento del cambio; lì gli analizzatori chiudono quello che hanno in corso (fine) e si rifanno con
    le impostazioni nuove, sulla stessa coda. Si riapre solo una telecamera nuova o con l'indirizzo cambiato; i modelli
    già caricati restano (si carica solo quello che serve di nuovo)."""

    def __init__(self, scelte: argparse.Namespace, configurazione: ConfigurazioneCasa, specialisti: Specialisti,
                 controllo: ControlloImpostazioni, inizio: float):
        self.scelte = scelte
        self.configurazione = configurazione
        self.specialisti = specialisti
        self.controllo = controllo
        self.inizio = inizio   # time.monotonic() da cui contano i secondi delle telecamere dal vivo

    def cambiate(self) -> bool:
        return self.controllo.cambiate()

    def secondi_del_cambio(self) -> float:
        """Il momento del cambio (per le zone l'ora del salvataggio) sull'orologio dei fotogrammi dal vivo."""
        fa = time.time() - self.controllo.ora_del_cambio
        return time.monotonic() - self.inizio - fa

    def riga_del_diario(self, configurazione: ConfigurazioneCasa) -> dict:
        """Per la modalità prova: quando sono state salvate le impostazioni, quando si applicano (anche sull'orologio
        dei fotogrammi) e le zone nuove di ogni telecamera."""
        salvate = None
        if self.controllo.ora_del_cambio is not None:
            ora = datetime.datetime.fromtimestamp(self.controllo.ora_del_cambio).astimezone()
            salvate = ora.isoformat(timespec="milliseconds")
        zone = {}
        for telecamera in configurazione.telecamere:
            zone[telecamera.id] = []
            for zona in telecamera.zone:
                zone[telecamera.id].append(zona.model_dump(mode="json"))
        return {"ora_del_cambio": salvate,
                "ora_applicata": datetime.datetime.now().astimezone().isoformat(timespec="milliseconds"),
                "secondi": round(time.monotonic() - self.inizio, 3), "zone": zone}

    def applica(self, telecamere: list, percezione, cambio: CambioPosa | None, registro: RegistroLocale,
                backend: Backend | None) -> list:
        """Le telecamere con le impostazioni nuove."""
        chiudi_gli_analizzatori(telecamere, registro, backend)
        lascia_i_fotogrammi(telecamere)
        configurazione = leggi_configurazione(self.scelte.configurazione)
        aggiungi_zone(configurazione, self.scelte.zone)
        configurazione.personalizzazione = self.configurazione.personalizzazione
        if self.controllo.scaricata is not None:
            configurazione.personalizzazione = self.controllo.scaricata
        configurazione.cartella_foto_farmaci = self.configurazione.cartella_foto_farmaci
        stessi_farmaci = configurazione.personalizzazione.farmaci == self.configurazione.personalizzazione.farmaci
        if not stessi_farmaci and backend is not None:
            scarica_foto_farmaci(backend, configurazione.personalizzazione, configurazione.cartella_foto_farmaci)
        posa = "s"
        gia_caricati = copy.copy(self.specialisti)
        if cambio is not None:
            posa = cambio.posa
            # il classificatore delle cadute della posa in uso adesso
            gia_caricati.cadute = cambio.classificatori.get(cambio.posa)
        specialisti = carica_specialisti(configurazione, POSE[posa], gia_caricati, stessi_farmaci)
        if cambio is not None and cambio.classificatori.get(cambio.posa) is None:
            cambio.classificatori[cambio.posa] = specialisti.cadute
        aperte = {}
        for telecamera_locale in self.configurazione.telecamere:
            for telecamera in telecamere:
                if telecamera.id == telecamera_locale.id:
                    aperte[telecamera.id] = (telecamera_locale, telecamera)
        nuove = prepara_telecamere(configurazione, self.scelte.fps, specialisti, not self.scelte.senza_risparmio,
                                   self.inizio, aperte, Path(self.scelte.zone).parent)
        tenute = []
        for telecamera in nuove:
            tenute.append(telecamera.sorgente)
            if telecamera.tracker is None:
                telecamera.tracker = percezione.nuovo_tracker()
            if telecamera.usa_oggetti and percezione.rilevatore is None:
                percezione.carica_rilevatore(RILEVATORE_PREDEFINITO)
        for telecamera in telecamere:
            if telecamera.sorgente not in tenute:
                telecamera.sorgente.ferma()
        self.configurazione = configurazione
        self.specialisti = specialisti
        if diagnostica.diario is not None:
            diagnostica.diario.ricarica(self.riga_del_diario(configurazione))
        file_locali = [self.scelte.configurazione, self.scelte.zone]
        self.controllo = ControlloImpostazioni(self.controllo.backend, configurazione.personalizzazione, file_locali)
        print("New settings in use.")
        return nuove


def telecamera_della_sorgente(telecamere: list, sorgente) -> Telecamera | None:
    for telecamera in telecamere:
        if telecamera.sorgente is sorgente:
            return telecamera
    return None


def elabora(telecamere: list, percezione, registro: RegistroLocale, backend: Backend | None,
            ora_inizio: datetime.datetime, ricarica: Ricarica | None = None,
            cambio: CambioPosa | None = None) -> None:
    """Ciclo principale: a ogni giro il fotogramma in attesa più vecchio tra tutte le telecamere, finché tutte le
    sorgenti sono finite. Con ricarica (case dei clienti) le impostazioni cambiate nella web app o nella pagina delle
    telecamere valgono dal momento del cambio, senza riavvio (Ricarica). Con cambio la posa passa da s a n e ritorno
    secondo il ritardo (Marco, 08/12)."""
    for telecamera in telecamere:
        telecamera.tracker = percezione.nuovo_tracker()
    ultimo_lotto = time.monotonic()
    avviso = AvvisoRitardo()
    secondi_del_cambio = None   # impostazioni cambiate: valgono dal fotogramma catturato da questo secondo
    ultima_cattura = time.monotonic()
    while True:
        telecamera = prossima_telecamera(telecamere, registro, backend)
        if telecamera is None and tutte_finite(telecamere):
            break
        # il fotogramma preso è il più vecchio in attesa: il suo ritardo è quello dell'analisi; a code vuote è zero
        ritardo = 0.0
        fotogramma = None
        telecamera_id = None
        if telecamera is not None:
            fotogramma = telecamera.sorgente.leggi()
            ritardo = ritardo_del_fotogramma(telecamera, fotogramma)
            telecamera_id = telecamera.id
        if secondi_del_cambio is not None:
            # il primo fotogramma catturato dal cambio in poi, a code vuote, o da un file video (niente arretrato)
            arrivati = telecamera is None or fotogramma.percorso is None or fotogramma.secondi >= secondi_del_cambio
            if arrivati:
                vecchia = telecamera
                nuove = ricarica.applica(telecamere, percezione, cambio, registro, backend)
                # la stessa lista, cambiata dentro: chi ha chiamato elabora ferma le telecamere giuste (Ctrl+C)
                telecamere.clear()
                telecamere.extend(nuove)
                secondi_del_cambio = None
                if vecchia is not None:
                    # la stessa sorgente continua nella telecamera nuova; se è stata tolta il fotogramma non serve più
                    telecamera = telecamera_della_sorgente(telecamere, vecchia.sorgente)
                    if telecamera is None and fotogramma.percorso is not None:
                        vecchia.sorgente.lascia(fotogramma)
        # la posa si sceglie prima di analizzare: il fotogramma che ha superato i 30 s di ritardo è già della n
        if cambio is not None:
            controlla_la_posa(telecamere, percezione, cambio, ritardo, telecamera is None, registro, backend,
                              telecamera_id, fotogramma)
        if diagnostica.diario is not None:
            diagnostica.diario.ritardo = ritardo
            if cambio is not None:
                diagnostica.diario.posa = cambio.posa
            if time.monotonic() - ultima_cattura >= SECONDI_TRA_RIGHE_DI_CATTURA:
                scrivi_la_cattura(telecamere)
                ultima_cattura = time.monotonic()
        if telecamera is not None:
            nuovo_fotogramma(telecamera, fotogramma, percezione, ora_inizio, registro, backend)
        avviso.guarda(ritardo, time.monotonic())
        if backend is not None and time.monotonic() - ultimo_lotto >= SECONDI_TRA_LOTTI:
            invia_in_sospeso(registro, backend, False)
            backend.invia_stato(ritardo, telecamere_senza_video(telecamere))
            ultimo_lotto = time.monotonic()
        if secondi_del_cambio is None and ricarica is not None and ricarica.cambiate():
            print("Settings or cameras changed: SAGE Home uses the new ones from the moment they were saved.")
            secondi_del_cambio = ricarica.secondi_del_cambio()
        if telecamera is None:
            time.sleep(0.01)  # telecamere dal vivo: nessun fotogramma pronto, si aspetta un attimo
    # video finiti: le 24 ore della bottiglia che aspettavano la lettura delle 21 si chiudono con quello che c'è
    if len(telecamere) > 0 and telecamere[0].bottiglia is not None:
        registra(telecamere[0].bottiglia.fine(), registro, backend)
    if backend is not None:
        invia_in_sospeso(registro, backend, False)


def lascia_i_fotogrammi(telecamere: list) -> None:
    """Fine di un giro: i file dei fotogrammi ancora in memoria non servono più (dopo uno stop il disco resta
    vuoto)."""
    for telecamera in telecamere:
        for letto in telecamera.letti:
            if letto.fotogramma.percorso is not None:
                telecamera.sorgente.lascia(letto.fotogramma)
        telecamera.letti.clear()


def leggi_backend(percorso_env: str) -> Backend | None:
    """Backend dalle variabili d'ambiente (il file .env le aggiunge senza sovrascrivere quelle già impostate).
    None (niente rete, solo registro locale) se mancano indirizzo o token. Il token non si stampa mai."""
    load_dotenv(percorso_env)
    indirizzo = os.environ.get("INDIRIZZO_BACKEND")
    token = os.environ.get("TOKEN_CASA")
    if not indirizzo or not token:
        return None
    return Backend(indirizzo, token)


def ora_di_inizio(testo: str | None, fuso: ZoneInfo) -> datetime.datetime:
    """--ora-inizio (ISO 8601; senza fuso vale quello della casa), altrimenti adesso. Sempre nel fuso della casa,
    perché gli orari di notte si confrontano con l'ora locale."""
    if testo is None:
        return datetime.datetime.now(fuso)
    ora = datetime.datetime.fromisoformat(testo)
    if ora.tzinfo is None:
        ora = ora.replace(tzinfo=fuso)
    return ora.astimezone(fuso)


def main(argomenti: list | None = None) -> None:
    lettore = argparse.ArgumentParser(description="Programma di casa di SAGE")
    lettore.add_argument("--configurazione", required=True, help="file JSON nel formato ConfigurazioneCasa")
    lettore.add_argument("--ora-inizio", help="ora vera del primo fotogramma dei video, es. 2026-12-01T08:00+01:00")
    lettore.add_argument("--fps", type=float, default=FPS_LETTURA,
                         help="fotogrammi letti al secondo per telecamera (se ne analizzano 5, 10 durante gli eventi)")
    lettore.add_argument("--registro", default="data/registro_casa.sqlite3", help="registro locale degli eventi")
    lettore.add_argument("--env", default=".env", help="file con INDIRIZZO_BACKEND e TOKEN_CASA")
    lettore.add_argument("--posa", default="auto", choices=["auto", "s", "n"],
                         help="posa: auto (dal vivo s, n quando l'analisi resta indietro; video registrati s), "
                              "oppure sempre s o sempre n")
    lettore.add_argument("--senza-risparmio", action="store_true",
                         help="niente standby a scena ferma né un fotogramma ogni 3 s di notte (per confronto)")
    lettore.add_argument("--zone", default="zone.json", help="zone disegnate con casa.collega, se ci sono")
    lettore.add_argument("--prova", action="store_true",
                         help="modalità prova: tiene fotogrammi e registro in data/prova (o MODALITA_PROVA=1 in "
                              "sage.env); mai per tarare soglie o allenare")
    lettore.add_argument("--diagnostica", action="store_true",
                         help="lo stesso registro della modalità prova, senza tenere i fotogrammi")
    lettore.add_argument("--all-accensione", action="store_true",
                         help="avviato all'accensione del computer (avvio_automatico.py): non apre la web app")
    lettore.add_argument("--apri-pagina", action="store_true",
                         help="apre nel browser la pagina delle telecamere (doppio clic Connect cameras)")
    scelte = lettore.parse_args(argomenti)

    silenzia_avvisi()
    print("SAGE Home is starting.")
    # casa di un cliente: la chiave scaricata dal browser si prende anche dalla cartella Download (Marco, 07/12)
    if Path(scelte.env).name == "sage.env":
        trova_chiave(scelte.env)
    backend = leggi_backend(scelte.env)
    # la pagina delle telecamere sempre accesa su 127.0.0.1:48731 (coordinatore, 09/12), anche tra un riavvio e
    # l'altro. La sua porta è la serratura: una copia sola (Marco, 07/12: due SAGE Home manderebbero ogni evento due
    # volte e si contenderebbero la webcam)
    pagina = avvia_pagina(backend, scelte.configurazione, scelte.zone, PORTA_PAGINA, True)
    if pagina is None:
        # "Connect cameras" con SAGE Home già acceso (Marco, 09/12): basta aprire la sua pagina
        if scelte.apri_pagina and chi_ha_la_pagina(PORTA_PAGINA) == "sage-home":
            print("SAGE Home is already running: the camera page opens in the browser. You can close this window.")
            webbrowser.open(indirizzo_della_pagina(PORTA_PAGINA))
            return
        if chi_ha_la_pagina(PORTA_PAGINA) == "collega":
            print("The Connect cameras window is open: save the cameras there and close that window, then start "
                  "SAGE Home again. " + aiuto("problem-already"))
        else:
            print("SAGE Home is already running in another window: there is no need to start it again. "
                  + aiuto("problem-already"))
        return
    # "Connect cameras" con SAGE Home spento (Marco, 09/12): parte SAGE Home, che tiene la pagina, così le telecamere
    # salvate si guardano subito e non c'è una pagina da sola che blocca l'avvio. La prima volta la apre già avvia().
    if scelte.apri_pagina and Path(scelte.configurazione).exists():
        print("Leave this window open: SAGE Home watches the cameras while it is open.")
        mostra_la_pagina(pagina, True)
    # "Start SAGE Home" con le telecamere già collegate: si apre anche la web app, una volta (coordinatore, 09/12);
    # all'accensione del computer no, è a casa della persona seguita
    if not scelte.apri_pagina and not scelte.all_accensione and Path(scelte.configurazione).exists():
        apri_la_web_app()
    # avvio all'accensione e icona sul desktop (Marco, 10/12), non in modalità prova: registrerebbe a ogni accensione
    prova = scelte.prova or os.environ.get("MODALITA_PROVA", "") == "1"
    if Path(scelte.configurazione).exists() and not prova:
        metti_avvio_automatico(scelte.configurazione)
    try:
        avvia(scelte, backend, pagina)
    finally:
        chiudi_pagina(pagina)


def apri_la_web_app() -> None:
    """La web app nel browser, se sage.env ne ha l'indirizzo (INDIRIZZO_WEB_APP, lo scrive la web app)."""
    indirizzo = os.environ.get("INDIRIZZO_WEB_APP")
    if indirizzo:
        print("The SAGE web app opens in the browser.")
        webbrowser.open(indirizzo)


def avvia(scelte: argparse.Namespace, backend: Backend | None, pagina) -> None:
    if not Path(scelte.configurazione).exists():
        # prima volta: si collegano le telecamere nella pagina e poi si parte, senza un altro comando
        if backend is None:
            raise SystemExit(MESSAGGIO_SENZA_CHIAVE)
        print("No cameras connected yet: a page opens in the browser to connect them.")
        aspetta_il_salvataggio(pagina, True)
    print("To change the cameras or their zones: " + indirizzo_della_pagina(PORTA_PAGINA))
    tieni_sveglio()
    esegui(scelte, backend)


def esegui(scelte: argparse.Namespace, backend: Backend | None) -> None:
    """Il programma con la configurazione di adesso, finché le sorgenti finiscono (video) o Ctrl+C. Le impostazioni
    cambiate si applicano mentre gira (Ricarica)."""
    configurazione = leggi_configurazione(scelte.configurazione)
    aggiungi_zone(configurazione, scelte.zone)
    controllo = None
    if configurazione.personalizzazione is None:
        # casa di un cliente (Marco, 06/12): impostazioni e foto dei farmaci dal server
        if backend is None:
            raise SystemExit(MESSAGGIO_SENZA_CHIAVE)
        configurazione.personalizzazione = aspetta_personalizzazione(backend)
        configurazione.cartella_foto_farmaci = CARTELLA_FOTO_SCARICATE
        scarica_foto_farmaci(backend, configurazione.personalizzazione, CARTELLA_FOTO_SCARICATE)
        controllo = ControlloImpostazioni(backend, configurazione.personalizzazione,
                                          [scelte.configurazione, scelte.zone])
    elif backend is not None:
        # casa demo: le impostazioni sono nel file e si mandano al server
        backend.invia_personalizzazione(configurazione.personalizzazione)
    else:
        print("No key for the SAGE server: the events stay only on this computer.")
    if configurazione.cartella_foto_farmaci is None:
        configurazione.cartella_foto_farmaci = CARTELLA_FOTO_SCARICATE
    fuso = ZoneInfo(configurazione.personalizzazione.fuso_orario)
    # l'avviso serve solo ai video registrati: con le telecamere dal vivo l'ora è sempre quella vera
    video_registrati = False
    for telecamera in configurazione.telecamere:
        if not e_dal_vivo(telecamera.sorgente):
            video_registrati = True
    if scelte.ora_inizio is None and video_registrati:
        print("no --ora-inizio: recorded videos start at the current time")
    ora_inizio = ora_di_inizio(scelte.ora_inizio, fuso)
    # lo stesso istante sull'orologio del PC: i secondi delle telecamere dal vivo contano da qui, così l'ora degli
    # eventi resta quella vera anche se i modelli ci mettono un minuto a caricarsi
    inizio = time.monotonic()
    registro = RegistroLocale(scelte.registro)
    if backend is not None:
        invia_in_sospeso(registro, backend, False)  # quelli rimasti indietro dall'ultima volta

    print("Loading the recognition models for " + configurazione.personalizzazione.anziano.nome
          + "'s home (up to a minute)...")
    # posa (Marco, 08/12): dal vivo la s, e la n quando l'analisi resta indietro; i video registrati sempre la s
    posa = "s"
    if scelte.posa == "n":
        posa = "n"
    automatico = scelte.posa == "auto" and not video_registrati and Path(POSE["n"]).exists()
    specialisti = carica_specialisti(configurazione, POSE[posa])
    classificatori = {posa: specialisti.cadute}
    if automatico:
        # caricate tutte e due all'avvio: il cambio è immediato
        classificatori["n"] = None
        if specialisti.cadute is not None:
            classificatori["n"] = classificatore_cadute(POSE["n"])
    cambio = CambioPosa(posa, automatico, classificatori)
    cancella_avanzi()
    apri_il_diario(scelte, configurazione, ora_inizio, posa, automatico)
    telecamere = []
    try:
        telecamere = prepara_telecamere(configurazione, scelte.fps, specialisti, not scelte.senza_risparmio, inizio,
                                        None, Path(scelte.zone).parent)
        serve_rilevatore = False
        for telecamera in telecamere:
            if telecamera.usa_oggetti:
                serve_rilevatore = True
        percorso_rilevatore = None
        if serve_rilevatore:
            percorso_rilevatore = RILEVATORE_PREDEFINITO
        percezione = Percezione(POSE[posa], percorso_rilevatore)
        if automatico:
            percezione.carica_posa(POSE["n"])
        print("SAGE Home is running. Leave this window open and the computer on: events appear here and in the web "
              "app.")
        ricarica = None
        if controllo is not None:
            ricarica = Ricarica(scelte, configurazione, specialisti, controllo, inizio)
        elabora(telecamere, percezione, registro, backend, ora_inizio, ricarica, cambio)
    except KeyboardInterrupt:
        # Ctrl+C (Marco, 08/12): senza finire la coda, ma quello che è in corso si chiude. Gli eventi restano nel
        # registro e partono al prossimo avvio: niente rete mentre la finestra si chiude
        for telecamera in telecamere:
            telecamera.sorgente.ferma()
        chiudi_gli_analizzatori(telecamere, registro, None)
        raise
    finally:
        # anche con Ctrl+C o un errore: si fermano i thread di lettura, che chiudono file e telecamere
        for telecamera in telecamere:
            telecamera.sorgente.ferma()
        lascia_i_fotogrammi(telecamere)
        registro.chiudi()
        if diagnostica.diario is not None:
            diagnostica.diario.chiudi()
            diagnostica.diario = None


def apri_il_diario(scelte: argparse.Namespace, configurazione: ConfigurazioneCasa, ora_inizio: datetime.datetime,
                   posa: str, automatico: bool) -> None:
    """Modalità prova (MODALITA_PROVA=1 in sage.env, letto da leggi_backend, o --prova) o diagnostica: una cartella
    nuova in data/prova per ogni giro (diagnostica.py)."""
    prova = scelte.prova or os.environ.get("MODALITA_PROVA", "") == "1"
    if not prova and not scelte.diagnostica:
        return
    cartella = diagnostica.nuova_cartella(diagnostica.CARTELLA_PROVE)
    diagnostica.diario = diagnostica.Diario(cartella, prova)
    descrizione = diagnostica.descrizione_della_prova(configurazione, ora_inizio, posa, automatico, scelte.fps,
                                                      not scelte.senza_risparmio)
    diagnostica.diario.scrivi_prova(descrizione)
    diagnostica.diario.posa = posa
    if prova:
        print("Test mode: SAGE Home keeps the video and what it sees in " + str(cartella.resolve()) + " (about 7 GB "
              "per hour per camera; it stops keeping the video when less than "
              + str(diagnostica.GB_LIBERI_PER_TENERE) + " GB are free).")
    else:
        print("Diagnostics: SAGE Home writes what it sees in " + str(cartella.resolve()) + ".")
