"""Avvio automatico all'accensione del computer e icona sul desktop (Marco, 10/12: "ogni volta il cliente deve toccare
Start SAGE Home?"; l'icona sul desktop su Windows e Mac).

Si rimettono a ogni avvio di SAGE Home installato dallo zip (accanto a configurazione.json c'è "Start SAGE Home"), così
seguono la cartella se viene spostata. All'accensione SAGE Home parte con --all-accensione: niente web app nel browser,
il computer è a casa della persona seguita.
- Windows: un .bat nella cartella Esecuzione automatica e uno sul desktop.
- macOS: un LaunchAgent (~/Library/LaunchAgents) che apre "Start SAGE Home.command" nel Terminale, e un .command sul
  desktop.
- Linux: un .desktop in ~/.config/autostart (sul desktop no: Marco ha chiesto Windows e Mac).
L'icona sul desktop fa come "Connect cameras": accende SAGE Home se è spento, se no apre la pagina delle telecamere.
Per toglierli (guida, "Removing SAGE Home") si cancellano questi file.
"""

import os
from pathlib import Path
import sys

NOME = "SAGE Home"
ETICHETTA_MAC = "com.sage.home"
OPZIONI = "--configurazione ../configurazione.json --zone ../zone.json --env ../sage.env"


def cartella_sage_home(configurazione: str) -> Path | None:
    """La cartella sage-home dello zip, o None se SAGE Home non gira dallo zip (sviluppo e prove)."""
    cartella = Path(configurazione).resolve().parent
    for nome in ("Start SAGE Home.bat", "Start SAGE Home.command", "Start SAGE Home.desktop"):
        if (cartella / nome).exists():
            return cartella
    return None


def scrivi_se_cambiato(percorso: Path, testo: str) -> bool:
    """Scrive il file solo se manca o è diverso. True se l'ha scritto."""
    if percorso.exists() and percorso.read_text(encoding="utf-8") == testo:
        return False
    percorso.parent.mkdir(parents=True, exist_ok=True)
    percorso.write_text(testo, encoding="utf-8")
    return True


def cartella_desktop() -> Path | None:
    desktop = Path.home() / "Desktop"
    if desktop.is_dir():
        return desktop
    # Windows con OneDrive: il desktop è dentro OneDrive
    desktop = Path.home() / "OneDrive" / "Desktop"
    if desktop.is_dir():
        return desktop
    return None


def file_windows(cartella: Path) -> list[tuple[Path, str]]:
    avvio = Path(os.environ.get("APPDATA", str(Path.home()))) / "Microsoft/Windows/Start Menu/Programs/Startup"
    programma = cartella / "program" / "sage.bat"
    testo_avvio = ("@echo off\r\nrem SAGE Home all'accensione del computer (Marco, 10/12)\r\n"
                   + 'call "' + str(programma) + '" casa ' + OPZIONI.replace("/", "\\") + " --all-accensione\r\n")
    testo_desktop = ("@echo off\r\nrem Icona di SAGE Home sul desktop: come Connect cameras\r\n"
                     + 'call "' + str(cartella / "Connect cameras.bat") + '"\r\n')
    file = [(avvio / (NOME + ".bat"), testo_avvio)]
    desktop = cartella_desktop()
    if desktop is not None:
        file.append((desktop / (NOME + ".bat"), testo_desktop))
    return file


def file_mac(cartella: Path) -> list[tuple[Path, str]]:
    # il LaunchAgent apre lo script nel Terminale, così la finestra di SAGE Home si vede come con il doppio clic
    script = cartella / (NOME + " at login.command")
    testo_script = ("#!/usr/bin/env bash\n# SAGE Home all'accensione del computer (Marco, 10/12)\n"
                    + 'bash "' + str(cartella / "program" / "sage.sh") + '" casa ' + OPZIONI + " --all-accensione\n")
    testo_agente = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                    '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                    '<plist version="1.0">\n<dict>\n'
                    "  <key>Label</key>\n  <string>" + ETICHETTA_MAC + "</string>\n"
                    "  <key>ProgramArguments</key>\n  <array>\n    <string>/usr/bin/open</string>\n"
                    "    <string>" + testo_xml(str(script)) + "</string>\n  </array>\n"
                    "  <key>RunAtLoad</key>\n  <true/>\n</dict>\n</plist>\n")
    testo_desktop = ("#!/usr/bin/env bash\n# Icona di SAGE Home sul desktop: come Connect cameras\n"
                     + 'bash "' + str(cartella / "Connect cameras.command") + '"\n')
    agente = Path.home() / "Library" / "LaunchAgents" / (ETICHETTA_MAC + ".plist")
    file = [(script, testo_script), (agente, testo_agente)]
    desktop = cartella_desktop()
    if desktop is not None:
        file.append((desktop / (NOME + ".command"), testo_desktop))
    return file


def testo_xml(testo: str) -> str:
    return testo.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def file_linux(cartella: Path) -> list[tuple[Path, str]]:
    programma = str(cartella / "program" / "sage.sh")
    # nei .desktop un argomento tra virgolette non può avere " ` $ \ senza regole speciali: in quel caso niente
    for carattere in ('"', "`", "$", "\\"):
        if carattere in programma:
            return []
    configurazione = os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    testo = ("[Desktop Entry]\n# SAGE Home all'accensione del computer (Marco, 10/12)\nType=Application\n"
             "Name=" + NOME + "\nComment=Starts SAGE Home: leave its window open\nIcon=media-playback-start\n"
             'Exec=bash "' + programma.replace("%", "%%") + '" casa ' + OPZIONI + " --all-accensione\n"
             "Terminal=true\n")
    return [(Path(configurazione) / "autostart" / "sage-home.desktop", testo)]


def metti_avvio_automatico(configurazione: str) -> None:
    """Avvio all'accensione e icona sul desktop. Mai un errore che ferma SAGE Home: al massimo un avviso."""
    cartella = cartella_sage_home(configurazione)
    if cartella is None:
        return
    if sys.platform == "win32":
        file = file_windows(cartella)
    elif sys.platform == "darwin":
        file = file_mac(cartella)
    else:
        file = file_linux(cartella)
    try:
        nuovi = False
        for percorso, testo in file:
            if scrivi_se_cambiato(percorso, testo):
                nuovi = True
                if percorso.suffix == ".command":
                    percorso.chmod(0o755)
        if nuovi:
            print("SAGE Home will start by itself when this computer is switched on.")
    except OSError:
        print("SAGE Home couldn't set itself to start when this computer is switched on: start it by double-clicking "
              "Start SAGE Home.")
