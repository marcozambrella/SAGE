"""Modalità prova e diagnostica (Marco, 08/12): per trovare i difetti e controllare le correzioni, mai per scegliere
soglie o allenare modelli (quelle vengono solo dai dati pubblici, BENCHMARKS.md).

- Modalità prova (MODALITA_PROVA=1 in sage.env, o --prova): in data/prova/<data_ora>/ restano i fotogrammi (spostati,
  identici byte per byte, invece di cancellarli), prova.json (telecamere senza password, zone, impostazioni, posa),
  fotogrammi.jsonl (una riga per fotogramma preso dalla coda e per ogni rianalisi: posa, modo, tempi, ritardo, persone,
  oggetti, stato degli analizzatori), cattura.jsonl (ogni minuto per telecamera), eventi.jsonl con le foto in eventi/,
  scartati.jsonl (eventi iniziati e non mandati, con il perché), ricariche.jsonl (impostazioni o zone nuove mentre
  gira: quando salvate, quando applicate, le zone nuove), README.txt. Sotto GB_LIBERI_PER_TENERE si smette di tenere i
  fotogrammi (il registro continua).
- --diagnostica: lo stesso registro, senza fotogrammi.
Con `python -m casa.rivedi <cartella>` si rifà l'analisi offline sugli stessi fotogrammi (rivedi.py).
"""

import base64
import dataclasses
import datetime
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import shutil
import time
import urllib.parse

import numpy as np

from contratti.configurazione import ConfigurazioneCasa

CARTELLA_PROVE = Path("data/prova")
GB_LIBERI_PER_TENERE = 15
SECONDI_TRA_CONTROLLI_DISCO = 10.0
GB = 1024 ** 3
README = """SAGE Home test recording

This folder was written by SAGE Home in test mode. It is for finding bugs and for pass/fail checks of the fixes
only: never use it to choose thresholds or to train models (those come only from public datasets).

prova.json        the cameras (without passwords), zones, settings and pose setting of this run
fotogrammi/       the video frames that were analysed (JPEG, one file per frame: <number>_<milliseconds>.jpg)
fotogrammi.jsonl  one line per frame taken from the queue, and one per re-analysis: pose, mode, times, delay,
                  people, objects and the state of the analysers
cattura.jsonl     every minute, for each camera: frames saved (and per second) and skipped, encode and write times,
                  reconnections, share of capture times from the stream clock (PTS)
eventi.jsonl      the events, with their photos in eventi/
scartati.jsonl    what SAGE Home started to see but did not report, and why (e.g. a pill box opened but no hand
                  to the mouth within 2 minutes)
ricariche.jsonl   each time new settings or zones were used while running: when they were saved, when they were
                  applied (on the clock of the frames, "secondi"), and the new zones of every camera

Replay with the same or newer code:  python -m casa.rivedi <this folder> [--posa registrata|s|n]
"""

# Millisecondi di ogni passo e di ogni modello del fotogramma che si sta analizzando (li scrive chi misura:
# percezione.py e principale.py); si azzera a ogni analisi.
tempi = {}
# Il diario aperto (modalità prova o diagnostica), None quando è spento (di solito).
diario = None


def lascia_fotogramma(percorso: Path) -> None:
    """Un fotogramma uscito dalla memoria dell'analisi: in modalità prova si tiene, altrimenti si cancella."""
    if diario is not None and diario.tiene(percorso):
        return
    percorso.unlink(missing_ok=True)


def senza_credenziali(sorgente: str) -> str:
    """L'indirizzo senza utente e password (rtsp://utente:password@ip/... → rtsp://ip/...)."""
    parti = urllib.parse.urlsplit(sorgente)
    if parti.username is None and parti.password is None:
        return sorgente
    host = parti.hostname
    if parti.port is not None:
        host = host + ":" + str(parti.port)
    return urllib.parse.urlunsplit((parti.scheme, host, parti.path, parti.query, parti.fragment))


def descrizione_della_prova(configurazione: ConfigurazioneCasa, ora_inizio: datetime.datetime, posa: str,
                            automatico: bool, fps: float, risparmio: bool) -> dict:
    telecamere = []
    for telecamera in configurazione.telecamere:
        dati = telecamera.model_dump()
        dati["sorgente"] = senza_credenziali(telecamera.sorgente)
        if telecamera.sorgente_piccola is not None:
            dati["sorgente_piccola"] = senza_credenziali(telecamera.sorgente_piccola)
        telecamere.append(dati)
    personalizzazione = None
    if configurazione.personalizzazione is not None:
        personalizzazione = configurazione.personalizzazione.model_dump(mode="json")
    return {
        "ora_inizio": ora_inizio.isoformat(),
        "telecamere": telecamere,
        "personalizzazione": personalizzazione,
        "posa": posa,
        "posa_automatica": automatico,
        "fps": fps,
        "risparmio": risparmio,
        "versione": versione(),
    }


def versione() -> str:
    try:
        return version("casa")
    except PackageNotFoundError:
        return "?"


def riassunto(valore, profondita: int = 0):
    """Un valore dello stato di un analizzatore in una forma piccola per il JSON: ore in ISO, numeri arrotondati,
    niente immagini (gli array grandi diventano None)."""
    if profondita > 4:
        return None
    if valore is None or isinstance(valore, (bool, int, str)):
        return valore
    if isinstance(valore, float):
        return round(valore, 3)
    if isinstance(valore, np.generic):
        return riassunto(valore.item(), profondita)
    if isinstance(valore, datetime.datetime):
        return valore.isoformat()
    if isinstance(valore, np.ndarray):
        if valore.size > 8:
            return None
        return np.round(valore.astype(float), 1).tolist()
    if isinstance(valore, dict):
        uscita = {}
        for chiave in valore:
            uscita[str(chiave)] = riassunto(valore[chiave], profondita + 1)
        return uscita
    if isinstance(valore, (list, tuple)):
        uscita = []
        for elemento in valore[-10:]:
            uscita.append(riassunto(elemento, profondita + 1))
        return uscita
    if dataclasses.is_dataclass(valore):
        uscita = {}
        for campo in dataclasses.fields(valore):
            uscita[campo.name] = riassunto(getattr(valore, campo.name), profondita + 1)
        return uscita
    return type(valore).__name__


def persone_per_il_diario(persone: list) -> list:
    uscita = []
    for persona in persone:
        punti = []
        for punto in persona.keypoint:
            punti.append([round(float(punto[0])), round(float(punto[1])), round(float(punto[2]), 2)])
        box = []
        for numero in persona.box:
            box.append(round(float(numero)))
        uscita.append({"id": persona.id_traccia, "punteggio": round(persona.confidenza, 3), "box": box,
                       "punti": punti})
    return uscita


def oggetti_per_il_diario(oggetti: list) -> list:
    uscita = []
    for oggetto in oggetti:
        box = []
        for numero in oggetto.box:
            box.append(round(float(numero)))
        uscita.append({"classe": oggetto.classe, "punteggio": round(oggetto.confidenza, 3), "box": box})
    return uscita


class Diario:
    """I file della modalità prova (tieni_fotogrammi) o della diagnostica in una cartella."""

    def __init__(self, cartella: Path, tieni_fotogrammi: bool):
        self.cartella = cartella
        self.tieni_fotogrammi = tieni_fotogrammi
        cartella.mkdir(parents=True, exist_ok=True)
        (cartella / "eventi").mkdir(exist_ok=True)
        (cartella / "README.txt").write_text(README, encoding="utf-8")
        self.file_fotogrammi = open(cartella / "fotogrammi.jsonl", "a", encoding="utf-8")
        self.file_cattura = open(cartella / "cattura.jsonl", "a", encoding="utf-8")
        self.file_eventi = open(cartella / "eventi.jsonl", "a", encoding="utf-8")
        self.file_scartati = open(cartella / "scartati.jsonl", "a", encoding="utf-8")
        self.file_ricariche = open(cartella / "ricariche.jsonl", "a", encoding="utf-8")
        self.ultimo_controllo_disco = None
        self.spazio_finito = False
        # il contesto del fotogramma che si sta analizzando (lo aggiorna principale.py)
        self.ritardo = 0.0
        self.posa = "s"

    def scrivi_prova(self, descrizione: dict) -> None:
        testo = json.dumps(descrizione, indent=2, ensure_ascii=False)
        (self.cartella / "prova.json").write_text(testo, encoding="utf-8")

    def scrivi_riga(self, file, dati: dict) -> None:
        # una riga alla volta e subito sul disco: se il programma si ferma male il registro resta
        file.write(json.dumps(dati, ensure_ascii=False) + "\n")
        file.flush()

    def fotogramma(self, dati: dict) -> None:
        self.scrivi_riga(self.file_fotogrammi, dati)

    def cattura(self, dati: dict) -> None:
        self.scrivi_riga(self.file_cattura, dati)

    def evento(self, evento) -> None:
        """L'evento senza la foto (base64), che va in eventi/<id>.jpg."""
        dati = evento.model_dump(mode="json")
        foto = dati.pop("foto_prova", None)
        if foto is not None:
            (self.cartella / "eventi" / (evento.id + ".jpg")).write_bytes(base64.b64decode(foto))
        self.scrivi_riga(self.file_eventi, dati)

    def scartato(self, dati: dict) -> None:
        """Un evento iniziato e non mandato, con il perché (es. presa dal portapillole senza la mano alla bocca)."""
        self.scrivi_riga(self.file_scartati, dati)

    def ricarica(self, dati: dict) -> None:
        """Impostazioni o zone nuove applicate mentre gira (coordinatore, 09/12)."""
        self.scrivi_riga(self.file_ricariche, dati)

    def tiene(self, percorso: Path) -> bool:
        """Sposta il fotogramma nella cartella della prova (stesso disco: identico byte per byte). False se non lo
        tiene (diagnostica, o meno di GB_LIBERI_PER_TENERE liberi: detto una volta sola)."""
        if not self.tieni_fotogrammi or not self.c_e_spazio():
            return False
        destinazione = self.cartella / "fotogrammi" / percorso.parent.name
        destinazione.mkdir(parents=True, exist_ok=True)
        try:
            os.replace(percorso, destinazione / percorso.name)
        except OSError:
            # dischi diversi o file già sparito: si copia se c'è
            if not percorso.exists():
                return True
            shutil.move(str(percorso), str(destinazione / percorso.name))
        return True

    def c_e_spazio(self) -> bool:
        adesso = time.monotonic()
        if self.ultimo_controllo_disco is not None:
            if adesso - self.ultimo_controllo_disco < SECONDI_TRA_CONTROLLI_DISCO:
                return not self.spazio_finito
        self.ultimo_controllo_disco = adesso
        liberi = shutil.disk_usage(self.cartella).free
        finito = liberi < GB_LIBERI_PER_TENERE * GB
        if finito and not self.spazio_finito:
            print("Test mode: less than " + str(GB_LIBERI_PER_TENERE) + " GB free on this computer, so SAGE Home stops "
                  "keeping the video. It still writes what it sees.")
        self.spazio_finito = finito
        return not finito

    def chiudi(self) -> None:
        self.file_fotogrammi.close()
        self.file_cattura.close()
        self.file_eventi.close()
        self.file_scartati.close()
        self.file_ricariche.close()


def nuova_cartella(base: Path) -> Path:
    """data/prova/<AAAA-MM-GG_HH-MM>, con _2, _3 ... se c'è già (riavvio nello stesso minuto)."""
    nome = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M")
    cartella = base / nome
    numero = 2
    while cartella.exists():
        cartella = base / (nome + "_" + str(numero))
        numero = numero + 1
    return cartella
