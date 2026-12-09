"""Rianalisi offline di una registrazione della modalità prova (diagnostica.py, Marco 08/12): gli stessi fotogrammi
passano di nuovo da prepara_telecamere ed elabora, con il codice di adesso, e si confrontano gli eventi con quelli
del vivo. Serve a trovare i difetti e a controllare le correzioni, mai a scegliere soglie o allenare.

Uso, nella cartella del programma di casa (dove c'è data/):
    uv run python -m casa.rivedi data/prova/2026-12-09_10-30 [--posa registrata|s|n]
--posa registrata (di base) usa per ogni fotogramma la posa usata dal vivo; s o n la stessa per tutti. Il controllo
dei pixel dello standby si rifà con la stessa funzione sui JPEG. Le telecamere si analizzano in ordine di tempo come
dal vivo, ma qui tutti i fotogrammi sono già pronti: tra telecamere diverse l'ordine può cambiare di un fotogramma.
Il risultato va in <cartella>/rivedi_<data_ora>/ (fotogrammi.jsonl, eventi.jsonl, eventi/); i fotogrammi non si
toccano.
"""

import argparse
from collections import Counter
import datetime
import json
from pathlib import Path

from contratti.configurazione import ConfigurazioneCasa

from casa import diagnostica
from casa.aiuto import silenzia_avvisi
from casa.impostazioni import CARTELLA_FOTO_SCARICATE
from casa.percezione import POSE, RILEVATORE_PREDEFINITO, Percezione
from casa.principale import (NOMI_DEGLI_EVENTI, CambioPosa, Specialisti, carica_specialisti, classificatore_cadute,
                             elabora, prepara_telecamere)
from casa.registro import RegistroLocale


def leggi_pose_registrate(cartella: Path) -> dict:
    """(id telecamera, nome del file) → la posa con cui il vivo ha preso quel fotogramma dalla coda."""
    pose = {}
    with open(cartella / "fotogrammi.jsonl", encoding="utf-8") as file:
        for riga in file:
            dati = json.loads(riga)
            if dati["modo"] == "reanalysis" or dati["file"] is None:
                continue
            pose[(dati["telecamera"], dati["file"])] = dati["posa"]
    return pose


def configurazione_della_prova(cartella: Path, descrizione: dict) -> ConfigurazioneCasa:
    """Le telecamere della prova con la cartella dei loro fotogrammi al posto dell'indirizzo."""
    telecamere = []
    for dati in descrizione["telecamere"]:
        fotogrammi = cartella / "fotogrammi" / dati["id"]
        if not fotogrammi.is_dir():
            print(dati["nome"] + ": no frames kept in this recording, skipped")
            continue
        telecamera = dict(dati)
        telecamera["sorgente"] = str(fotogrammi)
        telecamera["sorgente_piccola"] = None
        telecamere.append(telecamera)
    return ConfigurazioneCasa.model_validate({"telecamere": telecamere,
                                              "personalizzazione": descrizione["personalizzazione"],
                                              "cartella_foto_farmaci": CARTELLA_FOTO_SCARICATE})


def rivedi(cartella: Path, scelta_posa: str, percezione=None, specialisti: Specialisti | None = None) -> Path:
    """Rifà l'analisi; ridà la cartella con il risultato. percezione e specialisti si possono dare (le prove)."""
    descrizione = json.loads((cartella / "prova.json").read_text(encoding="utf-8"))
    configurazione = configurazione_della_prova(cartella, descrizione)
    ora_inizio = datetime.datetime.fromisoformat(descrizione["ora_inizio"])
    registrata = None
    posa = scelta_posa
    if scelta_posa == "registrata":
        registrata = leggi_pose_registrate(cartella)
        posa = descrizione["posa"]
    if specialisti is None:
        specialisti = carica_specialisti(configurazione, POSE[posa])
    classificatori = {posa: specialisti.cadute}
    if registrata is not None:
        # tutte e due le pose, come dal vivo
        for nome in POSE:
            if nome not in classificatori:
                classificatori[nome] = None
                if specialisti.cadute is not None:
                    classificatori[nome] = classificatore_cadute(POSE[nome])
    cambio = CambioPosa(posa, False, classificatori, registrata)
    uscita = cartella / ("rivedi_" + datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S"))
    telecamere = prepara_telecamere(configurazione, descrizione["fps"], specialisti, descrizione["risparmio"])
    if percezione is None:
        percorso_rilevatore = None
        for telecamera in telecamere:
            if telecamera.usa_oggetti:
                percorso_rilevatore = RILEVATORE_PREDEFINITO
        percezione = Percezione(POSE[posa], percorso_rilevatore)
        if registrata is not None:
            for nome in POSE:
                if POSE[nome] not in percezione.pose:
                    percezione.carica_posa(POSE[nome])
    diagnostica.diario = diagnostica.Diario(uscita, False)
    diagnostica.diario.posa = posa
    registro = RegistroLocale(str(uscita / "registro.sqlite3"))
    try:
        elabora(telecamere, percezione, registro, None, ora_inizio, None, cambio)
    finally:
        registro.chiudi()
        diagnostica.diario.chiudi()
        diagnostica.diario = None
    return uscita


def eventi_per_tipo(percorso: Path) -> Counter:
    tipi = Counter()
    if not percorso.exists():
        return tipi
    with open(percorso, encoding="utf-8") as file:
        for riga in file:
            tipi[json.loads(riga)["tipo"]] += 1
    return tipi


def stampa_il_confronto(dal_vivo: Counter, rivisti: Counter) -> None:
    print("event".ljust(24) + "live".rjust(6) + "replay".rjust(8))
    for tipo in NOMI_DEGLI_EVENTI:
        if dal_vivo[tipo] == 0 and rivisti[tipo] == 0:
            continue
        print(NOMI_DEGLI_EVENTI[tipo].ljust(24) + str(dal_vivo[tipo]).rjust(6) + str(rivisti[tipo]).rjust(8))


def main(argomenti: list | None = None) -> None:
    lettore = argparse.ArgumentParser(description="Rianalisi di una registrazione della modalità prova")
    lettore.add_argument("cartella", help="data/prova/<data_ora>")
    lettore.add_argument("--posa", default="registrata", choices=["registrata", "s", "n"],
                         help="la posa usata dal vivo per ogni fotogramma, o sempre s, o sempre n")
    scelte = lettore.parse_args(argomenti)
    silenzia_avvisi()
    cartella = Path(scelte.cartella)
    uscita = rivedi(cartella, scelte.posa)
    print("Replay written in " + str(uscita))
    stampa_il_confronto(eventi_per_tipo(cartella / "eventi.jsonl"), eventi_per_tipo(uscita / "eventi.jsonl"))


if __name__ == "__main__":
    main()
