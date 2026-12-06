"""Impostazioni delle case dei clienti (Marco, 06/12): la famiglia le fa nella web app e il programma di casa le
scarica dal server, con le foto dei farmaci. Nel file locale restano solo le telecamere con indirizzi e zone.

All'avvio si aspetta finché le impostazioni non ci sono; poi ogni 5 minuti si guarda se sono cambiate nella parte
che usa il programma (farmaci, notte, inattività, portone, fuso orario): se sì il programma riparte con quelle nuove.
Pausa e spegnimento dell'allarme uscita li usa solo il server, quindi non fanno ripartire niente.
"""

from pathlib import Path
import time

from contratti.configurazione import Personalizzazione

from casa.invio import Backend

PERCORSO_PERSONALIZZAZIONE = "/programma-casa/personalizzazione"
# dove finiscono le foto scaricate, una <foto_id>.jpg per foto
CARTELLA_FOTO_SCARICATE = "data/foto_farmaci"
SECONDI_TRA_CONTROLLI = 300
SECONDI_TRA_TENTATIVI = 30


def aspetta_personalizzazione(backend: Backend) -> Personalizzazione:
    """Finché la famiglia non ha fatto le impostazioni nella web app (o il server non risponde) si riprova."""
    while True:
        codice, contenuto = backend.scarica(PERCORSO_PERSONALIZZAZIONE)
        if codice == 200:
            return Personalizzazione.model_validate_json(contenuto)
        if codice == 401:
            print("the server does not recognise the key in sage.env: download it again from the web app (Cameras)")
        elif codice == 404:
            print("the home is not set up yet: finish the setup in the web app")
        else:
            print("the server is not answering (it may be waking up, or the network is down)")
        print("trying again in " + str(SECONDI_TRA_TENTATIVI) + " s")
        time.sleep(SECONDI_TRA_TENTATIVI)


def scarica_foto_farmaci(backend: Backend, personalizzazione: Personalizzazione, cartella: str) -> None:
    """Le foto che mancano nella cartella. Una foto non cambia mai: la web app dà un id nuovo a ogni foto."""
    Path(cartella).mkdir(parents=True, exist_ok=True)
    for farmaco in personalizzazione.farmaci:
        for foto_id in farmaco.foto_ids:
            percorso = Path(cartella) / (foto_id + ".jpg")
            if percorso.exists():
                continue
            codice, jpeg = backend.scarica("/programma-casa/foto-farmaci/" + foto_id)
            if codice == 200:
                percorso.write_bytes(jpeg)
            else:
                print("photo " + foto_id + " of " + farmaco.nome + " not downloaded: "
                      "the medication is recognised from the gesture")


def parte_per_il_programma(personalizzazione: Personalizzazione) -> dict:
    """Quello che il programma di casa usa davvero: se cambia altro (nome, pausa dell'allarme...) non serve ripartire."""
    completa = personalizzazione.model_dump()
    return {
        "farmaci": completa["farmaci"],
        "contenitori": completa["contenitori"],
        "fuso_orario": completa["fuso_orario"],
        "orari_notte": completa["regole"]["orari_notte"],
        "ore_inattivita": completa["regole"]["ore_inattivita"],
        "portone_zona_id": completa["regole"]["portone_zona_id"],
    }


class ControlloImpostazioni:
    def __init__(self, backend: Backend, attuale: Personalizzazione):
        self.backend = backend
        self.attuale = parte_per_il_programma(attuale)
        self.ultimo_controllo = time.monotonic()

    def cambiate(self) -> bool:
        """Ogni SECONDI_TRA_CONTROLLI: True se la famiglia ha cambiato qualcosa che usa il programma. Senza rete si
        tiene quello che c'è."""
        if time.monotonic() - self.ultimo_controllo < SECONDI_TRA_CONTROLLI:
            return False
        self.ultimo_controllo = time.monotonic()
        codice, contenuto = self.backend.scarica(PERCORSO_PERSONALIZZAZIONE)
        if codice != 200:
            return False
        nuova = Personalizzazione.model_validate_json(contenuto)
        return parte_per_il_programma(nuova) != self.attuale
