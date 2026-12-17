"""Prova degli zip di SAGE Home su un Windows e un Mac veri (GitHub Actions, Marco 17/12), come farebbe una famiglia:
scarica lo zip dell'ultima Release, accende il server in locale con un account di prova, fa il doppio clic di
"Start SAGE Home", collega dalla pagina un finto telefono col video pubblico di una caduta (dataset UR Fall) e
controlla che il server riceva lo stato del programma. Poi prova "Connect cameras" con SAGE Home acceso.
Solo libreria standard. Uso dalla radice del repo:  python .github/prova_zip.py"""

import datetime
import json
import os
import platform
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

SERVER = "http://127.0.0.1:8765"
PAGINA = "http://127.0.0.1:48731"
TELEFONO = "http://127.0.0.1:8090/video"
VIDEO_PUBBLICO = "http://fenix.ur.edu.pl/~mkepski/ds/data/fall-01-cam0.mp4"
SERVER_ONLINE = "https://sage-api-q3ak.onrender.com"
WINDOWS = platform.system() == "Windows"
# la prima volta lo zip scarica circa 1 GB (uv, Python, torch): fino a 20 minuti su una connessione di casa
MINUTI_PER_LA_PAGINA = 40
MINUTI_PER_LO_STATO = 15

cartella_lavoro = Path(os.environ.get("RUNNER_TEMP", ".")) / "prova-zip"
cartella_lavoro.mkdir(parents=True, exist_ok=True)
problemi = []


def chiama(metodo: str, indirizzo: str, dati: dict | None = None, token: str | None = None) -> tuple[int, object]:
    """Una richiesta JSON: (codice, risposta). Codice 0 se non risponde nessuno."""
    corpo = None
    if dati is not None:
        corpo = json.dumps(dati).encode("utf-8")
    richiesta = urllib.request.Request(indirizzo, data=corpo, method=metodo)
    richiesta.add_header("Content-Type", "application/json")
    if token is not None:
        richiesta.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(richiesta, timeout=30) as risposta:
            testo = risposta.read()
            codice = risposta.status
    except urllib.error.HTTPError as errore:
        return errore.code, None
    except (urllib.error.URLError, ConnectionError, TimeoutError):
        return 0, None
    try:
        return codice, json.loads(testo)
    except ValueError:
        # vuota o non JSON (la pagina del finto telefono)
        return codice, None


def aspetta(indirizzo: str, minuti: float, processo: subprocess.Popen | None = None) -> bool:
    """Finché l'indirizzo risponde 200; False se passa il tempo o se il processo che lo deve accendere si chiude."""
    fine = time.time() + minuti * 60
    while time.time() < fine:
        codice, _ = chiama("GET", indirizzo)
        if codice == 200:
            return True
        if processo is not None and processo.poll() is not None:
            return False
        time.sleep(5)
    return False


def avvia_in_fondo(comando: list, cartella: Path, registro: Path, ambiente: dict | None = None) -> subprocess.Popen:
    """Un processo che resta acceso, con la sua uscita in un file. Su Mac in un gruppo suo per spegnerlo tutto."""
    uscita = open(registro, "w", encoding="utf-8", errors="replace")
    if WINDOWS:
        return subprocess.Popen(comando, cwd=cartella, stdin=subprocess.DEVNULL, stdout=uscita,
                                stderr=subprocess.STDOUT, env=ambiente,
                                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    return subprocess.Popen(comando, cwd=cartella, stdin=subprocess.DEVNULL, stdout=uscita, stderr=subprocess.STDOUT,
                            env=ambiente, start_new_session=True)


def spegni(processo: subprocess.Popen) -> None:
    if processo.poll() is not None:
        return
    if WINDOWS:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(processo.pid)], capture_output=True)
    else:
        os.killpg(processo.pid, signal.SIGTERM)
    try:
        processo.wait(timeout=30)
    except subprocess.TimeoutExpired:
        processo.kill()


def doppio_clic(nome: str) -> list:
    """Il comando che parte col doppio clic: il .bat su Windows, il .command (bash) su Mac."""
    if WINDOWS:
        return ["cmd", "/c", str(sage_home / (nome + ".bat"))]
    return ["bash", str(sage_home / (nome + ".command"))]


def controlla(condizione: bool, descrizione: str) -> None:
    if condizione:
        print("OK   " + descrizione, flush=True)
    else:
        print("NO   " + descrizione, flush=True)
        problemi.append(descrizione)


# 1. il video pubblico e il finto telefono; il server in locale (SQLite) con i suoi pacchetti, senza PyTorch
radice_repo = Path(__file__).resolve().parent.parent
video = cartella_lavoro / "caduta.mp4"
urllib.request.urlretrieve(VIDEO_PUBBLICO, video)
telefono = avvia_in_fondo(["uv", "run", "--no-project", "--with", "opencv-python-headless", "python",
                           str(radice_repo / ".github" / "telefono_finto.py"), str(video)],
                          cartella_lavoro, cartella_lavoro / "telefono.txt")
server = avvia_in_fondo(["uv", "run", "--package", "backend", "uvicorn", "backend.app:app", "--port", "8765"],
                        radice_repo, cartella_lavoro / "server.txt")
controlla(aspetta(SERVER + "/demo/periodo", 10), "server locale acceso")
controlla(aspetta("http://127.0.0.1:8090/", 10), "finto telefono acceso")

# 2. la famiglia: account, casa, impostazioni (quelle della casa demo, con la sola cucina) e chiave del programma
_, sessione = chiama("POST", SERVER + "/account/registrati",
                     {"email": "prova@example.com", "password": "provaprova", "nome": "Prova"})
token = sessione["token"]
chiama("POST", SERVER + "/casa", {}, token)
_, personalizzazione = chiama("GET", SERVER_ONLINE + "/demo/personalizzazione")
cucina = []
for telecamera in personalizzazione["telecamere"]:
    if telecamera["id"] == "cucina":
        cucina.append(telecamera)
personalizzazione["telecamere"] = cucina
codice, _ = chiama("PUT", SERVER + "/casa/personalizzazione", personalizzazione, token)
controlla(codice == 200, "impostazioni della casa salvate")
_, chiave = chiama("POST", SERVER + "/casa/token-programma", {}, token)

# 3. lo zip dell'ultima Release, aperto come fa il sistema (ditto su Mac tiene i permessi come il Finder)
sistema = "windows"
if not WINDOWS:
    sistema = "mac"
percorso_zip = cartella_lavoro / ("sage-home-" + sistema + ".zip")
# di base l'ultima Release; ETICHETTA prova una Release non ancora pubblicata come ultima (es. home-v0.2.2)
indirizzo_release = "https://github.com/marcozambrella/SAGE/releases/latest/download/"
if os.environ.get("ETICHETTA", "") != "":
    indirizzo_release = "https://github.com/marcozambrella/SAGE/releases/download/" + os.environ["ETICHETTA"] + "/"
print("zip da " + indirizzo_release, flush=True)
urllib.request.urlretrieve(indirizzo_release + "sage-home-" + sistema + ".zip", percorso_zip)
if WINDOWS:
    with zipfile.ZipFile(percorso_zip) as archivio:
        archivio.extractall(cartella_lavoro)
else:
    subprocess.run(["ditto", "-x", "-k", str(percorso_zip), str(cartella_lavoro)], check=True)
sage_home = cartella_lavoro / "sage-home"
testo_chiave = "INDIRIZZO_BACKEND=" + SERVER + "\nTOKEN_CASA=" + chiave["token"] + "\n"
(sage_home / "sage.env").write_text(testo_chiave, encoding="utf-8")

# l'ambiente di un PC di casa: niente uv né Python del computer della prova
ambiente = {}
for nome in os.environ:
    if not nome.startswith("UV_") and nome != "VIRTUAL_ENV":
        ambiente[nome] = os.environ[nome]
# solo per la prova: senza, Python tiene i messaggi in memoria e spegnendo SAGE Home si perdono
ambiente["PYTHONUNBUFFERED"] = "1"

# 4. primo doppio clic su "Start SAGE Home": prepara tutto e apre la pagina per collegare le telecamere
registro_sage = cartella_lavoro / "sage-home.txt"
sage = avvia_in_fondo(doppio_clic("Start SAGE Home"), sage_home, registro_sage, ambiente)
inizio = time.time()
pagina_accesa = aspetta(PAGINA + "/api/telecamere", MINUTI_PER_LA_PAGINA, sage)
print("pagina dopo " + str(round((time.time() - inizio) / 60, 1)) + " minuti", flush=True)
controlla(pagina_accesa, "pagina per collegare le telecamere accesa")

# 5. la telecamera collegata e salvata dalla pagina, come col pulsante Save
if pagina_accesa:
    _, prova = chiama("POST", PAGINA + "/api/prova", {"id": "cucina", "sorgente": TELEFONO})
    print("prova della telecamera: " + json.dumps(prova)[:300], flush=True)
    scelta = {"id": "cucina", "sorgente": TELEFONO, "sorgente_piccola": None, "zone": []}
    _, salvate = chiama("POST", PAGINA + "/api/salva", {"telecamere": [scelta]})
    controlla(salvate is not None and salvate.get("salvate") == 1, "telecamera salvata dalla pagina")

    # 6. SAGE Home riparte con la telecamera: lo stato di ogni minuto arriva al server con il video
    fine = time.time() + MINUTI_PER_LO_STATO * 60
    casa = None
    while time.time() < fine:
        time.sleep(30)
        _, casa = chiama("GET", SERVER + "/casa", None, token)
        if casa is not None and casa.get("ritardo_aggiornato") is not None and casa["telecamere_senza_video"] == []:
            break
    print("casa sul server: " + json.dumps(casa), flush=True)
    stato_arrivato = casa is not None and casa.get("ritardo_aggiornato") is not None
    controlla(stato_arrivato, "stato del programma arrivato al server")
    controlla(stato_arrivato and casa["telecamere_senza_video"] == [], "video della telecamera ricevuto")

    # 7. "Connect cameras" con SAGE Home acceso: deve solo aprire la pagina, senza una seconda copia
    connetti = subprocess.run(doppio_clic("Connect cameras"), cwd=sage_home, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, errors="replace", env=ambiente, timeout=600)
    print(connetti.stdout[-2000:], flush=True)
    controlla("SAGE Home is already running" in connetti.stdout, "Connect cameras con SAGE Home acceso")

    # gli eventi visti nel video (solo da leggere: la caduta del video dura poco)
    oggi = datetime.date.today()
    dal = (oggi - datetime.timedelta(days=1)).isoformat()
    al = (oggi + datetime.timedelta(days=1)).isoformat()
    _, eventi = chiama("GET", SERVER + "/casa/eventi?dal=" + dal + "&al=" + al, None, token)
    if eventi is not None:
        for evento in eventi:
            print("evento: " + evento["tipo"] + " " + evento["inizio"], flush=True)

# 8. spegnere tutto e far vedere cosa ha scritto SAGE Home
spegni(sage)
spegni(server)
spegni(telefono)
for nome in ["telefono.txt", "server.txt"]:
    print("\n----- " + nome + " -----")
    print((cartella_lavoro / nome).read_text(encoding="utf-8", errors="replace")[-3000:])
print("\n----- finestra di SAGE Home -----")
print(registro_sage.read_text(encoding="utf-8", errors="replace")[-15000:])
errori = sage_home / "program" / "sage-home-errors.txt"
if errori.exists():
    print("----- sage-home-errors.txt -----")
    print(errori.read_text(encoding="utf-8", errors="replace"))
controlla(not errori.exists(), "nessun errore inatteso (sage-home-errors.txt)")
testo_finestra = registro_sage.read_text(encoding="utf-8", errors="replace")
controlla("Traceback" not in testo_finestra, "nessun Traceback nella finestra")
controlla("Kitchen: connected." in testo_finestra, "la finestra dice che la cucina è collegata")
avvisi_tecnici = []
for segno in ["OpenCV:", "[ WARN", "dshow @", "[h264 @", "[mjpeg @"]:
    if segno in testo_finestra:
        avvisi_tecnici.append(segno)
controlla(len(avvisi_tecnici) == 0, "nessun avviso tecnico nella finestra " + str(avvisi_tecnici))

if len(problemi) > 0:
    print("\nPROBLEMI: " + "; ".join(problemi))
    sys.exit(1)
print("\nTutto ok su " + sistema)
