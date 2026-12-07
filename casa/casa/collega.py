"""Pagina per collegare le telecamere (Marco, 07/12: "Pagina sul PC"). SAGE Home apre nel browser del PC di casa una
pagina locale: per ogni telecamera scelta nella web app la famiglia trova da dove arriva il video, lo vede dal vivo e
disegna le zone. Tutto resta sul PC (D21): la pagina scrive configurazione.json (con gli indirizzi) e zone.json, che il
programma di casa legge all'avvio. Dal server arrivano solo nomi, stanze e analizzatori delle telecamere.

Uso, nella cartella del programma di casa (sage.env scaricato dalla pagina Cameras della web app):
    uv run python -m casa.collega --env sage.env
La prima volta la apre da solo anche il programma di casa, se non trova configurazione.json: dopo il salvataggio la
pagina si chiude e il programma parte (apri_pagina con fino_al_salvataggio).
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
import urllib.parse
import urllib.request
import webbrowser

import cv2
from dotenv import load_dotenv

from contratti.configurazione import ConfigurazioneCasa, Personalizzazione, TelecameraLocale, TelecameraPrevista, Zona

from casa.aiuto import aiuto, esegui_con_aiuto, silenzia_avvisi, trova_chiave
from casa.configurazione import leggi_configurazione, leggi_zone, salva_zone
from casa.impostazioni import PERCORSO_PERSONALIZZAZIONE
from casa.invio import Backend

PAGINA = Path(__file__).with_name("collega.html")
# La zona che serve a ogni analizzatore, come nella web app (ModuloTelecamere.tsx).
ZONE_PER_ANALIZZATORE = {"farmaco": "portapillole", "pasto": "tavolo", "sonno": "letto", "uscita": "porta",
                         "bagno": "bagno"}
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
        self.serratura = threading.Lock()
        self.fermo = threading.Event()
        self.lettore = threading.Thread(target=self.ricevi, daemon=True)
        self.lettore.start()

    def ricevi(self) -> None:
        while not self.fermo.is_set():
            riuscito, immagine = self.cattura.read()
            if not riuscito:
                self.persa = True
                break
            with self.serratura:
                self.ultima = immagine
        self.cattura.release()

    def jpeg(self) -> bytes:
        """L'ultima immagine in JPEG, al massimo LARGHEZZA_IMMAGINE pixel di larghezza."""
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

    def __init__(self, backend: Backend, percorso_configurazione: str, percorso_zone: str,
                 prima_volta: bool = False):
        self.backend = backend
        # aperta dal programma di casa alla prima accensione: dopo il salvataggio il programma parte da solo
        self.prima_volta = prima_volta
        self.salvato = threading.Event()
        self.percorso_configurazione = percorso_configurazione
        self.percorso_zone = percorso_zone
        self.previste: list[TelecameraPrevista] = []   # dal server, all'ultima apertura della pagina
        self.anteprime: dict[str, Anteprima] = {}        # id della telecamera → video dal vivo
        self.serratura = threading.Lock()

    def telecamere(self) -> dict:
        """Le telecamere della web app con quello che c'è già sul PC (indirizzi e zone), o il problema da mostrare."""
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
            if telecamera_id in self.anteprime:
                return self.anteprime[telecamera_id]
        return None

    def salva(self, scelte: list) -> dict:
        """configurazione.json con le telecamere che hanno un indirizzo, zone.json con le zone di tutte."""
        per_id = {}
        for scelta in scelte:
            per_id[scelta["id"]] = scelta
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
        self.salvato.set()
        return {"errore": "", "salvate": len(telecamere), "senza_indirizzo": senza_indirizzo,
                "prima_volta": self.prima_volta}

    def ferma(self) -> None:
        with self.serratura:
            anteprime = list(self.anteprime.values())
            self.anteprime = {}
        for anteprima in anteprime:
            anteprima.ferma()


class ServerPagina(ThreadingHTTPServer):
    stato: Stato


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
        if not self.chiamato_da_qui():
            self.rispondi(403, "text/plain", b"forbidden")
            return
        stato = self.server.stato
        percorso = urllib.parse.urlsplit(self.path).path
        if percorso == "/":
            self.rispondi(200, "text/html; charset=utf-8", PAGINA.read_bytes())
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
        if not self.chiamato_da_qui():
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


def apri_pagina(backend: Backend, percorso_configurazione: str, percorso_zone: str, porta: int, apri_browser: bool,
                fino_al_salvataggio: bool) -> None:
    """Serve la pagina su 127.0.0.1. Con fino_al_salvataggio (prima accensione del programma di casa) si ferma al
    primo salvataggio riuscito e chiude le telecamere, che servono al programma; altrimenti finché si chiude la
    finestra."""
    # solo 127.0.0.1: dagli altri apparecchi della rete la pagina non si vede
    server = ServerPagina(("127.0.0.1", porta), Richiesta)
    server.stato = Stato(backend, percorso_configurazione, percorso_zone, fino_al_salvataggio)
    indirizzo = "http://127.0.0.1:" + str(server.server_address[1]) + "/"
    print("Camera setup page: " + indirizzo)
    print("If the browser did not open by itself, copy that address into it.")
    if apri_browser:
        webbrowser.open(indirizzo)
    try:
        if fino_al_salvataggio:
            filo = threading.Thread(target=server.serve_forever, daemon=True)
            filo.start()
            server.stato.salvato.wait()
            server.shutdown()
            print("Cameras saved.")
        else:
            server.serve_forever()
    finally:
        server.stato.ferma()
        server.server_close()


def main(argomenti: list | None = None) -> None:
    lettore = argparse.ArgumentParser(description="Pagina per collegare le telecamere di SAGE")
    lettore.add_argument("--env", default="sage.env", help="file con INDIRIZZO_BACKEND e TOKEN_CASA")
    lettore.add_argument("--configurazione", default="configurazione.json", help="dove salvare le telecamere")
    lettore.add_argument("--zone", default="zone.json", help="dove salvare le zone")
    lettore.add_argument("--porta", type=int, default=0, help="porta della pagina (di base una libera)")
    lettore.add_argument("--senza-browser", action="store_true", help="non aprire il browser (per le prove)")
    scelte = lettore.parse_args(argomenti)

    silenzia_avvisi()
    if Path(scelte.env).name == "sage.env":
        trova_chiave(scelte.env)
    backend = leggi_chiave(scelte.env)
    if backend is None:
        raise SystemExit("Your home's key (sage.env) is missing: download it from the Cameras page of the web app. "
                         "SAGE Home finds it in the Downloads folder or in its own folder. " + aiuto("problem-key"))
    print("Connect the cameras: the page opens in the browser. Close this window when you are done.")
    apri_pagina(backend, scelte.configurazione, scelte.zone, scelte.porta, not scelte.senza_browser, False)


if __name__ == "__main__":
    esegui_con_aiuto(main)
