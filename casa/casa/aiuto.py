"""Quello che serve alla famiglia per usare SAGE Home senza conoscere il computer (Marco, 07/12: "se mi dai avvisi
tecnici non capisco"):
- ogni problema ha un messaggio semplice con il link alla sua voce della guida (sito/download.html, sezione problemi);
- niente avvisi tecnici di OpenCV e FFmpeg;
- la chiave sage.env si trova anche nella cartella Download, dove la mette il browser;
- il PC non va in sospensione mentre SAGE Home gira, e SAGE Home non parte due volte;
- un errore inatteso non mostra il traceback: lo salva in un file da mandare a chi aiuta la famiglia.
"""

import ctypes
import datetime
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import traceback

import cv2

GUIDA = "https://marcozambrella.github.io/SAGE/download.html"
# Porta di 127.0.0.1 usata come serratura: se è già presa, un altro SAGE Home sta girando.
PORTA_UN_SOLO_SAGE = 48731
FILE_ERRORI = "sage-home-errors.txt"
# Per SetThreadExecutionState di Windows: resta valido finché il programma gira, il PC non va in sospensione.
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def aiuto(voce: str) -> str:
    """Il link alla voce della guida, da mettere in fondo ai messaggi."""
    return "Help: " + GUIDA + "#" + voce


def silenzia_avvisi() -> None:
    """I problemi delle telecamere li spiegano i messaggi di SAGE Home. FFmpeg legge la variabile quando si apre la
    prima telecamera, quindi va chiamata prima."""
    os.environ["OPENCV_FFMPEG_LOGLEVEL"] = "-8"
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_SILENT)


def cartella_download() -> Path:
    """Windows e Mac la chiamano sempre Downloads sul disco (tradotta solo a video). Su Linux il nome cambia con la
    lingua (su quello di Marco è ~/Scaricati) e sta in ~/.config/user-dirs.dirs."""
    casa = Path.home()
    impostazioni = casa / ".config" / "user-dirs.dirs"
    if sys.platform.startswith("linux") and impostazioni.exists():
        for riga in impostazioni.read_text(encoding="utf-8", errors="replace").splitlines():
            if riga.startswith("XDG_DOWNLOAD_DIR="):
                valore = riga.split("=", 1)[1].strip().strip('"')
                return Path(valore.replace("$HOME", str(casa)))
    return casa / "Downloads"


def e_una_chiave(percorso: Path) -> bool:
    try:
        return "TOKEN_CASA=" in percorso.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def trova_chiave(percorso_env: str) -> None:
    """Se nella cartella di SAGE Home o in Download c'è una chiave più nuova di sage.env (il browser la salva in
    Download, a volte come "sage (1).env" o "sage.env.txt"), la copia in sage.env. La più nuova è quella giusta:
    scaricarne una nuova spegne le vecchie."""
    destinazione = Path(percorso_env)
    candidati = []
    for cartella in [destinazione.parent, cartella_download()]:
        try:
            for percorso in cartella.glob("sage*.env*"):
                if percorso.resolve() != destinazione.resolve() and percorso.is_file() and e_una_chiave(percorso):
                    candidati.append(percorso)
        except OSError:
            # cartella che non c'è, o che il sistema non lascia leggere (macOS chiede il permesso per Download)
            continue
    piu_nuova = None
    for percorso in candidati:
        if piu_nuova is None or percorso.stat().st_mtime > piu_nuova.stat().st_mtime:
            piu_nuova = percorso
    if piu_nuova is None:
        return
    if destinazione.exists() and destinazione.stat().st_mtime >= piu_nuova.stat().st_mtime:
        return
    shutil.copyfile(piu_nuova, destinazione)
    print("Found your home's key (" + piu_nuova.name + " in " + piu_nuova.parent.name + "): SAGE Home uses it.")


def tieni_sveglio() -> None:
    """Il PC non va in sospensione finché SAGE Home gira (lo schermo può spegnersi). Windows: SetThreadExecutionState
    dal thread principale, che resta vivo; macOS: caffeinate finché c'è questo processo; Linux (Marco, 08/12):
    systemd-inhibit tiene il blocco finché tail aspetta la fine di questo processo. Senza systemd non si fa niente."""
    pid = str(os.getpid())
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
    elif sys.platform == "darwin":
        subprocess.Popen(["caffeinate", "-i", "-w", pid])
    elif shutil.which("systemd-inhibit") is not None:
        comando = ["systemd-inhibit", "--what=sleep", "--who=SAGE Home", "--why=Watching the cameras", "--mode=block",
                   "tail", "--pid=" + pid, "-f", "/dev/null"]
        subprocess.Popen(comando, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def un_solo_sage() -> socket.socket | None:
    """La serratura: None se un altro SAGE Home è già aperto. La presa va tenuta aperta finché il programma gira."""
    presa = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        presa.bind(("127.0.0.1", PORTA_UN_SOLO_SAGE))
    except OSError:
        presa.close()
        return None
    return presa


def esegui_con_aiuto(principale) -> None:
    """Fa girare la funzione principale di un comando per la famiglia: Ctrl+C chiude senza traceback, un errore
    inatteso finisce in FILE_ERRORI con un messaggio semplice. SystemExit (i problemi già spiegati) passa com'è."""
    try:
        principale()
    except KeyboardInterrupt:
        print()
        print("SAGE Home stopped.")
    except Exception:
        percorso = Path(FILE_ERRORI).resolve()
        with open(percorso, "a", encoding="utf-8") as file:
            file.write(datetime.datetime.now().isoformat(timespec="seconds") + "\n")
            file.write(traceback.format_exc() + "\n")
        print()
        print("Something went wrong and SAGE Home stopped. Start it again. If it happens again, send this file to "
              "whoever helps you with SAGE: " + str(percorso))
        print(aiuto("problem-stopped"))
        sys.exit(1)
