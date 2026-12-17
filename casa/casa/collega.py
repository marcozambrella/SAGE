"""Pagina per collegare le telecamere (Marco, 07/12: "Pagina sul PC"). SAGE Home apre nel browser del PC di casa una
pagina locale: per ogni telecamera scelta nella web app la famiglia trova da dove arriva il video, lo vede dal vivo e
disegna le zone. Tutto resta sul PC (D21): la pagina scrive configurazione.json (con gli indirizzi) e zone.json, che il
programma di casa legge all'avvio. Dal server arrivano solo nomi, stanze e analizzatori delle telecamere.

Uso, nella cartella del programma di casa (sage.env scaricato dalla pagina Cameras della web app):
    uv run python -m casa.collega --env sage.env
La pagina è sempre su http://127.0.0.1:48731/ (coordinatore, 09/12: il pulsante "Edit cameras and zones" della web
app e la guida portano lì). Mentre SAGE Home gira la serve SAGE Home stesso (avvia_pagina in principale.py): la porta è
anche la serratura che tiene aperta una copia sola. La prima volta, senza configurazione.json, SAGE Home la apre nel
browser e parte al salvataggio (aspetta_il_salvataggio); dopo, quando la famiglia salva, SAGE Home vede i file nuovi e
riparte da solo. "Connect cameras" con SAGE Home già aperto apre solo il browser; senza SAGE Home serve la pagina lui.
Da dove può arrivare il video:
- telecamera IP: si cercano nella rete di casa gli apparecchi con la porta RTSP aperta; con utente e password della
  telecamera si provano gli indirizzi delle marche più diffuse, con il flusso piccolo per lo standby se c'è;
- telefono con un'app da telecamera IP (IP Webcam, DroidCam): si cerca nella rete anche quella;
- webcam del PC, o un indirizzo scritto a mano.
Il server della pagina ascolta solo su 127.0.0.1 e risponde solo a chi lo chiama con quell'indirizzo: gli indirizzi
delle telecamere contengono le password e non devono uscire dal PC, nemmeno verso un altro sito aperto nel browser.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser

import cv2
from dotenv import load_dotenv

from contratti.configurazione import ConfigurazioneCasa, Personalizzazione, TelecameraLocale, TelecameraPrevista, Zona

from casa.aiuto import PORTA_PAGINA, aiuto, esegui_con_aiuto, silenzia_avvisi, trova_chiave
from casa.configurazione import leggi_configurazione, leggi_zone, salva_zone
from casa.impostazioni import PERCORSO_PERSONALIZZAZIONE
from casa.invio import Backend
from casa.spostamento import percorso_riferimento, salva_riferimento

PAGINA = Path(__file__).with_name("collega.html")
# La zona che serve a ogni analizzatore, come nella web app (ModuloTelecamere.tsx).
# Niente zona del portapillole (Marco, 11/12: si sposta e spesso non c'è; la pillola si riconosce dal gesto)
ZONE_PER_ANALIZZATORE = {"pasto": "tavolo", "sonno": "letto", "uscita": "porta", "bagno": "bagno"}
PORTA_RTSP = 554
# App da telecamera IP per il telefono: nome, porta, percorso del video e una parola della loro pagina iniziale.
APP_TELEFONO = [("IP Webcam", 8080, "/video", "IP Webcam"), ("DroidCam", 4747, "/video", "DroidCam")]
# Indirizzi RTSP delle marche più diffuse: marche, flusso grande, flusso piccolo (per lo standby). Si provano in ordine.
PERCORSI_RTSP = [
    ("TP-Link Tapo", "/stream1", "/stream2"),
    ("Reolink", "/h264Preview_01_main", "/h264Preview_01_sub"),
    ("Hikvision, Ezviz", "/Streaming/Channels/101", "/Streaming/Channels/102"),
    ("Hikvision, Ezviz", "/h264/ch1/main/av_stream", "/h264/ch1/sub/av_stream"),
    ("Dahua, Imou, Amcrest", "/cam/realmonitor?channel=1&subtype=0", "/cam/realmonitor?channel=1&subtype=1"),
    ("generic", "/11", "/12"),
]
# Un indirizzo sbagliato non deve bloccare la pagina: FFmpeg aspetterebbe 30 s.
SECONDI_APERTURA = 8
SECONDI_PORTA = 0.5
FILI_RICERCA = 64
WEBCAM_DA_PROVARE = 3
# Le immagini per la pagina: più piccole del flusso, si mandano più veloci (le zone si salvano da 0 a 1).
LARGHEZZA_IMMAGINE = 960
# Un'anteprima che la pagina non chiede da tanto (pagina chiusa senza salvare) si chiude da sola: dentro SAGE Home la
# pagina resta accesa per giorni e una webcam aperta qui non la potrebbe usare SAGE Home
SECONDI_ANTEPRIMA_SENZA_PAGINA = 60.0
# Le richieste a /api/* che il browser dice partite dalla pagina stessa o scritte a mano (Sec-Fetch-Site)
SITI_CONSENTITI = ("same-origin", "none")
MESSAGGIO_SENZA_CHIAVE = ("Your home's key (sage.env) is missing: download it from the Cameras page of the web app. "
                          "SAGE Home finds it in the Downloads folder or in its own folder.")


def leggi_chiave(percorso_env: str) -> Backend | None:
    """Indirizzo del server e token della casa da sage.env, come leggi_backend in principale.py (che però carica i
    modelli: qui la pagina deve aprirsi subito). Il token non si stampa mai."""
    load_dotenv(percorso_env)
    indirizzo = os.environ.get("INDIRIZZO_BACKEND", "")
    token = os.environ.get("TOKEN_CASA", "")
    if indirizzo == "" or token == "":
        return None
    return Backend(indirizzo, token)


def apri(sorgente: str) -> cv2.VideoCapture:
    """Come nuova_cattura in sorgenti.py, ma con un tempo massimo per aprire e leggere."""
    if sorgente.isdigit():
        return cv2.VideoCapture(int(sorgente))
    millisecondi = SECONDI_APERTURA * 1000
    opzioni = [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, millisecondi, cv2.CAP_PROP_READ_TIMEOUT_MSEC, millisecondi]
    return cv2.VideoCapture(sorgente, cv2.CAP_FFMPEG, opzioni)


def da_un_video(sorgente: str) -> bool:
    """True se dall'indirizzo arriva almeno un'immagine."""
    cattura = apri(sorgente)
    riuscito = False
    if cattura.isOpened():
        riuscito, _ = cattura.read()
    cattura.release()
    return riuscito


class Anteprima:
    """Il video dal vivo di una telecamera mentre la pagina è aperta. Un thread legge di continuo e tiene l'ultima
    immagine, come FlussoDalVivo in sorgenti.py ma senza turni: la pagina vuole sempre l'ultima. Se il video cade si
    tiene l'ultima immagine e `persa` diventa True: la pagina chiede di ricollegare."""

    def __init__(self, sorgente: str, cattura: cv2.VideoCapture, prima_immagine):
        self.sorgente = sorgente
        self.cattura = cattura
        self.ultima = prima_immagine
        self.persa = False
        self.dimenticata = False      # chiusa da sola: la pagina non la chiedeva più
        self.ultima_richiesta = time.monotonic()
        self.serratura = threading.Lock()
        self.fermo = threading.Event()
        self.lettore = threading.Thread(target=self.ricevi, daemon=True)
        self.lettore.start()

    def ricevi(self) -> None:
        while not self.fermo.is_set():
            if time.monotonic() - self.ultima_richiesta > SECONDI_ANTEPRIMA_SENZA_PAGINA:
                self.dimenticata = True
                break
            riuscito, immagine = self.cattura.read()
            if not riuscito:
                self.persa = True
                break
            with self.serratura:
                self.ultima = immagine
        self.cattura.release()

    def jpeg(self) -> bytes:
        """L'ultima immagine in JPEG, al massimo LARGHEZZA_IMMAGINE pixel di larghezza."""
        self.ultima_richiesta = time.monotonic()
        with self.serratura:
            immagine = self.ultima
        altezza, larghezza = immagine.shape[:2]
        if larghezza > LARGHEZZA_IMMAGINE:
            nuova_altezza = round(altezza * LARGHEZZA_IMMAGINE / larghezza)
            immagine = cv2.resize(immagine, (LARGHEZZA_IMMAGINE, nuova_altezza), interpolation=cv2.INTER_AREA)
        _, codificata = cv2.imencode(".jpg", immagine, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return codificata.tobytes()

    def ferma(self) -> None:
        self.fermo.set()
        self.lettore.join(timeout=SECONDI_APERTURA + 2)


def indirizzo_nella_rete() -> str | None:
    """L'indirizzo di questo PC nella rete di casa: quello da cui uscirebbe verso internet (con UDP connect non parte
    nessun pacchetto). None senza rete."""
    presa = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        presa.connect(("8.8.8.8", 80))
        return presa.getsockname()[0]
    except OSError:
        return None
    finally:
        presa.close()


def indirizzo_del_router() -> str | None:
    """Il router di casa (l'uscita verso internet): alcuni, come la Freebox, hanno un server video per la TV e
    sembrerebbero telecamere. Si chiede al sistema; None se non si riesce a saperlo."""
    try:
        if sys.platform == "win32":
            # righe "0.0.0.0  0.0.0.0  <router>  <questo PC>  <metrica>": numeri, uguali in ogni lingua di Windows
            testo = subprocess.run(["route", "print", "-4", "0.0.0.0"], capture_output=True, text=True,
                                   timeout=5).stdout
            for riga in testo.splitlines():
                parti = riga.split()
                if len(parti) == 5 and parti[0] == "0.0.0.0" and parti[1] == "0.0.0.0":
                    return parti[2]
        elif sys.platform == "darwin":
            testo = subprocess.run(["route", "-n", "get", "default"], capture_output=True, text=True,
                                   timeout=5).stdout
            for riga in testo.splitlines():
                if riga.strip().startswith("gateway:"):
                    return riga.split(":", 1)[1].strip()
        else:
            # /proc/net/route: la riga con destinazione 00000000, router in esadecimale al contrario
            for riga in Path("/proc/net/route").read_text().splitlines()[1:]:
                parti = riga.split()
                if parti[1] == "00000000":
                    numeri = []
                    for posizione in [6, 4, 2, 0]:
                        numeri.append(str(int(parti[2][posizione:posizione + 2], 16)))
                    return ".".join(numeri)
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        return None
    return None


def porta_aperta(prova: tuple[str, int]) -> bool:
    """prova = (ip, porta): True se qualcuno risponde su quella porta."""
    try:
        with socket.create_connection(prova, timeout=SECONDI_PORTA):
            return True
    except OSError:
        return False


def risponde_rtsp(ip: str) -> bool:
    """True se l'apparecchio con la porta 554 aperta parla davvero RTSP (OPTIONS, senza utente né password): così un
    router con quella porta aperta non compare tra le telecamere."""
    domanda = "OPTIONS rtsp://" + ip + ":" + str(PORTA_RTSP) + "/ RTSP/1.0\r\nCSeq: 1\r\n\r\n"
    try:
        with socket.create_connection((ip, PORTA_RTSP), timeout=2) as presa:
            presa.sendall(domanda.encode("ascii"))
            risposta = presa.recv(2000).decode("latin-1")
    except OSError:
        return False
    return risposta.startswith("RTSP/1.0")


def pagina_contiene(ip: str, porta: int, parola: str) -> bool:
    """True se la pagina iniziale dell'apparecchio contiene la parola (per riconoscere un'app da telecamera)."""
    try:
        with urllib.request.urlopen("http://" + ip + ":" + str(porta) + "/", timeout=2) as risposta:
            testo = risposta.read(20000).decode("utf-8", errors="replace")
    except (OSError, ValueError):
        return False
    return parola in testo


def cerca_nella_rete() -> dict:
    """Telecamere IP (porta RTSP aperta e risposta RTSP, router escluso) e telefoni con un'app da telecamera, tra i
    254 indirizzi della rete di casa (si suppone una rete /24, quella dei router di casa)."""
    mio = indirizzo_nella_rete()
    if mio is None:
        return {"telecamere": [], "telefoni": []}
    base = mio.rsplit(".", 1)[0]
    router = indirizzo_del_router()
    prove = []
    for numero in range(1, 255):
        ip = base + "." + str(numero)
        prove.append((ip, PORTA_RTSP))
        for app in APP_TELEFONO:
            prove.append((ip, app[1]))
    with ThreadPoolExecutor(max_workers=FILI_RICERCA) as esecutore:
        aperte = list(esecutore.map(porta_aperta, prove))
    telecamere = []
    telefoni = []
    for indice in range(len(prove)):
        if not aperte[indice]:
            continue
        ip, porta = prove[indice]
        if porta == PORTA_RTSP:
            if ip != router and risponde_rtsp(ip):
                telecamere.append({"ip": ip})
            continue
        for nome, porta_app, percorso, parola in APP_TELEFONO:
            if porta == porta_app and pagina_contiene(ip, porta, parola):
                sorgente = "http://" + ip + ":" + str(porta) + percorso
                telefoni.append({"ip": ip, "app": nome, "sorgente": sorgente})
    return {"telecamere": telecamere, "telefoni": telefoni}


def con_credenziali(ip: str, utente: str, password: str, percorso: str) -> str:
    """rtsp://utente:password@ip:554/percorso. Utente e password codificati: una @ o una : nella password romperebbe
    l'indirizzo."""
    credenziali = ""
    if utente != "":
        credenziali = urllib.parse.quote(utente, safe="") + ":" + urllib.parse.quote(password, safe="") + "@"
    return "rtsp://" + credenziali + ip + ":" + str(PORTA_RTSP) + percorso


def trova_indirizzo(ip: str, utente: str, password: str) -> dict:
    """Il primo indirizzo delle marche più diffuse da cui arriva il video, con il suo flusso piccolo se c'è."""
    for marca, grande, piccolo in PERCORSI_RTSP:
        sorgente = con_credenziali(ip, utente, password, grande)
        if not da_un_video(sorgente):
            continue
        sorgente_piccola = con_credenziali(ip, utente, password, piccolo)
        if not da_un_video(sorgente_piccola):
            sorgente_piccola = None
        return {"sorgente": sorgente, "sorgente_piccola": sorgente_piccola, "marca": marca}
    return {"errore": "No video from this camera. Check the user name and password (the camera's own account, not "
                      "the app's), or write the address from the camera's manual.", "aiuto": "problem-camera"}


def zone_richieste(prevista: TelecameraPrevista) -> list[str]:
    richieste = []
    for analizzatore in prevista.analizzatori:
        if analizzatore in ZONE_PER_ANALIZZATORE:
            richieste.append(ZONE_PER_ANALIZZATORE[analizzatore])
    return richieste


class Stato:
    """Quello che la pagina condivide tra una richiesta e l'altra."""

    def __init__(self, backend: Backend | None, percorso_configurazione: str, percorso_zone: str,
                 prima_volta: bool = False, dentro_sage: bool = False):
        self.backend = backend
        # aperta dal programma di casa alla prima accensione: dopo il salvataggio il programma parte da solo
        self.prima_volta = prima_volta
        # servita da SAGE Home che gira (non da "Connect cameras" da solo): le sue webcam sono già in uso
        self.dentro_sage = dentro_sage
        self.salvato = threading.Event()
        self.percorso_configurazione = percorso_configurazione
        self.percorso_zone = percorso_zone
        self.previste: list[TelecameraPrevista] = []   # dal server, all'ultima apertura della pagina
        self.anteprime: dict[str, Anteprima] = {}        # id della telecamera → video dal vivo
        self.serratura = threading.Lock()

    def telecamere(self) -> dict:
        """Le telecamere della web app con quello che c'è già sul PC (indirizzi e zone), o il problema da mostrare."""
        if self.backend is None:
            # SAGE Home senza sage.env (casa demo con le impostazioni nel file): l'elenco viene dal server
            return {"errore": MESSAGGIO_SENZA_CHIAVE, "aiuto": "problem-key"}
        codice, contenuto = self.backend.scarica(PERCORSO_PERSONALIZZAZIONE)
        if codice == 401:
            return {"errore": "The key in sage.env is not valid any more: download sage.env again from the Cameras "
                              "page of the web app and start again.", "aiuto": "problem-key"}
        if codice == 404:
            return {"errore": "Your home is not set up yet: finish the setup in the web app, then try again.",
                    "aiuto": "problem-setup"}
        if codice != 200:
            return {"errore": "The SAGE server is not answering (it may be waking up, or the internet is down). "
                              "Try again in a minute.", "aiuto": "problem-server"}
        personalizzazione = Personalizzazione.model_validate_json(contenuto)
        self.previste = personalizzazione.telecamere
        locali = {}
        if Path(self.percorso_configurazione).exists():
            for telecamera in leggi_configurazione(self.percorso_configurazione).telecamere:
                locali[telecamera.id] = telecamera
        zone = leggi_zone(self.percorso_zone)
        lista = []
        for prevista in personalizzazione.telecamere:
            sorgente = ""
            sorgente_piccola = None
            zone_telecamera = []
            if prevista.id in locali:
                sorgente = locali[prevista.id].sorgente
                sorgente_piccola = locali[prevista.id].sorgente_piccola
            if prevista.id in zone:
                for zona in zone[prevista.id]:
                    zone_telecamera.append(zona.model_dump())
            lista.append({
                "id": prevista.id,
                "nome": prevista.nome,
                "stanza": prevista.stanza,
                "analizzatori": prevista.analizzatori,
                "zone_richieste": zone_richieste(prevista),
                "sorgente": sorgente,
                "sorgente_piccola": sorgente_piccola,
                "zone": zone_telecamera,
            })
        return {"errore": "", "nome": personalizzazione.anziano.nome, "telecamere": lista,
                "prima_volta": self.prima_volta}

    def cerca(self) -> dict:
        """Ricerca nella rete e webcam del PC. Una webcam già aperta dalla pagina non si riapre: si conta trovata."""
        trovate = cerca_nella_rete()
        aperte = []
        with self.serratura:
            for anteprima in self.anteprime.values():
                aperte.append(anteprima.sorgente)
        webcam = []
        # Su Mac niente webcam del PC (Marco, 17/12: contano le telecamere come le Tapo): macOS vuole il permesso
        # chiesto dal processo principale, da qui OpenCV non lo ottiene e scrive avvisi tecnici nella finestra
        if sys.platform != "darwin":
            for numero in range(WEBCAM_DA_PROVARE):
                if str(numero) in aperte or da_un_video(str(numero)):
                    webcam.append(str(numero))
        trovate["webcam"] = webcam
        return trovate

    def prova(self, telecamera_id: str, sorgente: str) -> dict:
        """Apre la sorgente e, se arriva un'immagine, la tiene aperta per la pagina."""
        # prima si chiude quella vecchia: una webcam aperta due volte non risponde
        with self.serratura:
            vecchia = None
            if telecamera_id in self.anteprime:
                vecchia = self.anteprime.pop(telecamera_id)
        if vecchia is not None:
            vecchia.ferma()
        cattura = apri(sorgente)
        riuscito = False
        immagine = None
        if cattura.isOpened():
            riuscito, immagine = cattura.read()
        if not riuscito:
            cattura.release()
            if sorgente.isdigit() and self.dentro_sage:
                # una webcam la può usare un programma alla volta, e questa pagina è dentro SAGE Home
                return {"ok": False, "errore": "SAGE Home is using this webcam, so this page cannot show it. To "
                                               "change its zones: close the SAGE Home window, double-click Connect "
                                               "cameras, save, then start SAGE Home again.",
                        "aiuto": "problem-webcam"}
            if sorgente.isdigit():
                # una webcam la può usare un programma alla volta
                return {"ok": False, "errore": "No picture from this webcam. If SAGE Home or another program "
                                               "(video calls, camera app) is using it, close it and try again.",
                        "aiuto": "problem-webcam"}
            return {"ok": False, "errore": "No video from this address. Check it, and check that the camera is on and "
                                           "on the same network as this computer.", "aiuto": "problem-camera"}
        with self.serratura:
            self.anteprime[telecamera_id] = Anteprima(sorgente, cattura, immagine)
        return {"ok": True}

    def immagine(self, telecamera_id: str) -> Anteprima | None:
        with self.serratura:
            if telecamera_id not in self.anteprime:
                return None
            if self.anteprime[telecamera_id].dimenticata:
                self.anteprime.pop(telecamera_id)
                return None
            return self.anteprime[telecamera_id]

    def salva(self, scelte: list) -> dict:
        """configurazione.json con le telecamere che hanno un indirizzo, zone.json con le zone di tutte."""
        per_id = {}
        for scelta in scelte:
            per_id[scelta["id"]] = scelta
        zone_prima = leggi_zone(self.percorso_zone)
        zone = leggi_zone(self.percorso_zone)
        telecamere = []
        senza_indirizzo = []
        for prevista in self.previste:
            if prevista.id not in per_id:
                continue
            scelta = per_id[prevista.id]
            zone_telecamera = []
            for zona in scelta["zone"]:
                zone_telecamera.append(Zona.model_validate(zona))
            zone[prevista.id] = zone_telecamera
            sorgente = scelta["sorgente"].strip()
            if sorgente == "":
                senza_indirizzo.append(prevista.nome)
                continue
            telecamere.append(TelecameraLocale(id=prevista.id, nome=prevista.nome, stanza=prevista.stanza,
                                               sorgente=sorgente, sorgente_piccola=scelta["sorgente_piccola"],
                                               analizzatori=prevista.analizzatori))
        if len(telecamere) == 0:
            return {"errore": "Connect at least one camera before saving."}
        configurazione = ConfigurazioneCasa(telecamere=telecamere)
        testo = configurazione.model_dump_json(indent=2, exclude_none=True)
        Path(self.percorso_configurazione).write_text(testo, encoding="utf-8")
        salva_zone(self.percorso_zone, zone)
        self.salva_le_foto(list(per_id), zone_prima, zone)
        if self.dentro_sage:
            # SAGE Home riparte con le telecamere salvate: le webcam aperte qui gli servono libere
            self.ferma()
        self.salvato.set()
        return {"errore": "", "salvate": len(telecamere), "senza_indirizzo": senza_indirizzo,
                "prima_volta": self.prima_volta}

    def salva_le_foto(self, telecamere_id: list, zone_prima: dict, zone: dict) -> None:
        """La foto di ogni telecamera con il video aperto, accanto a zone.json: SAGE Home la confronta con quello che
        vede per accorgersi se la telecamera è stata spostata (spostamento.py, coordinatore 09/12). Zone cambiate
        senza video: la foto vecchia non vale più (SAGE Home ne prende una nuova all'avvio)."""
        cartella = Path(self.percorso_zone).parent
        for telecamera_id in telecamere_id:
            with self.serratura:
                anteprima = self.anteprime.get(telecamera_id)
            if anteprima is not None:
                with anteprima.serratura:
                    immagine = anteprima.ultima
                salva_riferimento(cartella, telecamera_id, immagine)
                continue
            if stesse_zone(zone_prima.get(telecamera_id, []), zone.get(telecamera_id, [])):
                continue
            percorso_riferimento(cartella, telecamera_id).unlink(missing_ok=True)

    def ferma(self) -> None:
        with self.serratura:
            anteprime = list(self.anteprime.values())
            self.anteprime = {}
        for anteprima in anteprime:
            anteprima.ferma()


def stesse_zone(prima: list, dopo: list) -> bool:
    righe_prima = []
    for zona in prima:
        righe_prima.append(zona.model_dump())
    righe_dopo = []
    for zona in dopo:
        righe_dopo.append(zona.model_dump())
    return righe_prima == righe_dopo


class ServerPagina(ThreadingHTTPServer):
    stato: Stato
    # la porta è anche la serratura di SAGE Home: su Windows SO_REUSEADDR lascerebbe aprirla a due programmi
    allow_reuse_address = sys.platform != "win32"


class Richiesta(BaseHTTPRequestHandler):
    server: ServerPagina

    def log_message(self, format, *args) -> None:
        # niente riga per ogni richiesta: il terminale resta leggibile e gli indirizzi non ci finiscono
        return

    def chiamato_da_qui(self) -> bool:
        """Solo la pagina aperta su 127.0.0.1. Host diverso: un altro sito che si fa passare per questo indirizzo
        (DNS rebinding). Origin diversa: una richiesta mandata da un'altra pagina aperta nel browser."""
        porta = str(self.server.server_address[1])
        consentiti = ["127.0.0.1:" + porta, "localhost:" + porta]
        if self.headers.get("Host") not in consentiti:
            return False
        origine = self.headers.get("Origin")
        if origine is None:
            return True
        for consentito in consentiti:
            if origine == "http://" + consentito:
                return True
        return False

    def dalla_pagina(self) -> bool:
        """Per /api/*: con la porta fissa ogni sito sa dove trovare la pagina. Il browser dice da dove parte la
        richiesta (Sec-Fetch-Site): solo dalla pagina stessa o dall'indirizzo scritto a mano. Senza l'intestazione
        (browser vecchi, programmi) restano i controlli di Host e Origin."""
        sito = self.headers.get("Sec-Fetch-Site")
        return sito is None or sito in SITI_CONSENTITI

    def rispondi(self, codice: int, tipo: str, contenuto: bytes, intestazioni: dict | None = None) -> None:
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(contenuto)))
        self.send_header("Cache-Control", "no-store")
        # la pagina non si può mettere dentro un altro sito (clic nascosti)
        self.send_header("X-Frame-Options", "DENY")
        if intestazioni is not None:
            for nome in intestazioni:
                self.send_header(nome, intestazioni[nome])
        try:
            self.end_headers()
            self.wfile.write(contenuto)
        except (BrokenPipeError, ConnectionResetError):
            # la pagina è stata chiusa mentre la risposta partiva (di solito un'immagine): non è un errore
            return

    def rispondi_json(self, dati: dict) -> None:
        self.rispondi(200, "application/json", json.dumps(dati).encode("utf-8"))

    def corpo_json(self) -> dict:
        lunghezza = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(lunghezza))

    def do_GET(self) -> None:
        percorso = urllib.parse.urlsplit(self.path).path
        if not self.chiamato_da_qui() or (percorso.startswith("/api/") and not self.dalla_pagina()):
            self.rispondi(403, "text/plain", b"forbidden")
            return
        stato = self.server.stato
        if percorso == "/":
            self.rispondi(200, "text/html; charset=utf-8", PAGINA.read_bytes())
        elif percorso == "/api/programma":
            # chi tiene la porta: SAGE Home che parte lo chiede per spiegare perché non può partire
            programma = "collega"
            if stato.dentro_sage:
                programma = "sage-home"
            self.rispondi_json({"programma": programma})
        elif percorso == "/api/telecamere":
            self.rispondi_json(stato.telecamere())
        elif percorso == "/api/cerca":
            self.rispondi_json(stato.cerca())
        elif percorso.startswith("/api/immagine/"):
            telecamera_id = urllib.parse.unquote(percorso[len("/api/immagine/"):])
            anteprima = stato.immagine(telecamera_id)
            if anteprima is None:
                self.rispondi(404, "text/plain", b"not connected")
                return
            persa = "0"
            if anteprima.persa:
                persa = "1"
            self.rispondi(200, "image/jpeg", anteprima.jpeg(), {"X-Sage-Persa": persa})
        else:
            self.rispondi(404, "text/plain", b"not found")

    def do_POST(self) -> None:
        if not self.chiamato_da_qui() or not self.dalla_pagina():
            self.rispondi(403, "text/plain", b"forbidden")
            return
        stato = self.server.stato
        dati = self.corpo_json()
        if self.path == "/api/prova":
            self.rispondi_json(stato.prova(dati["id"], dati["sorgente"].strip()))
        elif self.path == "/api/trova":
            self.rispondi_json(trova_indirizzo(dati["ip"], dati["utente"].strip(), dati["password"]))
        elif self.path == "/api/salva":
            self.rispondi_json(stato.salva(dati["telecamere"]))
        else:
            self.rispondi(404, "text/plain", b"not found")


def avvia_pagina(backend: Backend | None, percorso_configurazione: str, percorso_zone: str, porta: int,
                 dentro_sage: bool) -> ServerPagina | None:
    """Il server della pagina in un thread, solo su 127.0.0.1 (dagli altri apparecchi della rete non si vede). None se
    la porta è già presa: SAGE Home o "Connect cameras" sono già aperti."""
    try:
        server = ServerPagina(("127.0.0.1", porta), Richiesta)
    except OSError:
        return None
    server.stato = Stato(backend, percorso_configurazione, percorso_zone, False, dentro_sage)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def indirizzo_della_pagina(porta: int) -> str:
    return "http://127.0.0.1:" + str(porta) + "/"


def mostra_la_pagina(server: ServerPagina, apri_browser: bool) -> None:
    indirizzo = indirizzo_della_pagina(server.server_address[1])
    print("Camera setup page: " + indirizzo)
    print("If the browser did not open by itself, copy that address into it.")
    if apri_browser:
        webbrowser.open(indirizzo)


def aspetta_il_salvataggio(server: ServerPagina, apri_browser: bool) -> None:
    """Prima accensione di SAGE Home: apre la pagina e torna al primo salvataggio riuscito, con le anteprime chiuse
    (le telecamere servono al programma). La pagina resta accesa."""
    server.stato.prima_volta = True
    server.stato.salvato.clear()
    mostra_la_pagina(server, apri_browser)
    server.stato.salvato.wait()
    server.stato.ferma()
    server.stato.prima_volta = False
    print("Cameras saved.")


def chiudi_pagina(server: ServerPagina) -> None:
    server.shutdown()
    server.stato.ferma()
    server.server_close()


def chi_ha_la_pagina(porta: int) -> str | None:
    """Chi tiene la porta della pagina: "sage-home", "collega", o None se non risponde come la pagina."""
    try:
        with urllib.request.urlopen(indirizzo_della_pagina(porta) + "api/programma", timeout=2) as risposta:
            return json.loads(risposta.read())["programma"]
    except (OSError, ValueError, KeyError):
        return None


def main(argomenti: list | None = None) -> None:
    lettore = argparse.ArgumentParser(description="Pagina per collegare le telecamere di SAGE")
    lettore.add_argument("--env", default="sage.env", help="file con INDIRIZZO_BACKEND e TOKEN_CASA")
    lettore.add_argument("--configurazione", default="configurazione.json", help="dove salvare le telecamere")
    lettore.add_argument("--zone", default="zone.json", help="dove salvare le zone")
    lettore.add_argument("--porta", type=int, default=PORTA_PAGINA, help="porta della pagina (di base 48731)")
    lettore.add_argument("--senza-browser", action="store_true", help="non aprire il browser (per le prove)")
    scelte = lettore.parse_args(argomenti)

    silenzia_avvisi()
    if Path(scelte.env).name == "sage.env":
        trova_chiave(scelte.env)
    backend = leggi_chiave(scelte.env)
    if backend is None:
        raise SystemExit(MESSAGGIO_SENZA_CHIAVE + " " + aiuto("problem-key"))
    server = avvia_pagina(backend, scelte.configurazione, scelte.zone, scelte.porta, False)
    if server is None:
        # SAGE Home sta girando e serve già la pagina (coordinatore, 09/12): basta aprirla nel browser
        indirizzo = indirizzo_della_pagina(scelte.porta)
        print("SAGE Home is running and already has the camera page: " + indirizzo + " (it opens in the browser). "
              "You can close this window.")
        if not scelte.senza_browser:
            webbrowser.open(indirizzo)
        return
    print("Connect the cameras: the page opens in the browser. Close this window when you are done.")
    mostra_la_pagina(server, not scelte.senza_browser)
    try:
        # finché si chiude la finestra (Ctrl+C)
        threading.Event().wait()
    finally:
        chiudi_pagina(server)


if __name__ == "__main__":
    esegui_con_aiuto(main)
