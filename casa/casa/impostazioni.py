"""Impostazioni delle case dei clienti (Marco, 06/12): la famiglia le fa nella web app e il programma di casa le
scarica dal server, con le foto dei farmaci. Nel file locale restano solo le telecamere con indirizzi e zone.

All'avvio si aspetta finché le impostazioni non ci sono; poi ogni 5 minuti si guarda se sono cambiate nella parte
che usa il programma (farmaci, notte, inattività, portone, fuso orario): se sì il programma riparte con quelle nuove.
Allo stesso modo riparte, entro pochi secondi, quando la pagina per collegare le telecamere salva i file locali.
Pausa e spegnimento dell'allarme uscita li usa solo il server, quindi non fanno ripartire niente.
"""

from pathlib import Path
import time

from contratti.configurazione import Personalizzazione

from casa.aiuto import aiuto
from casa.invio import Backend

PERCORSO_PERSONALIZZAZIONE = "/programma-casa/personalizzazione"
# dove finiscono le foto scaricate, una <foto_id>.jpg per foto
CARTELLA_FOTO_SCARICATE = "data/foto_farmaci"
SECONDI_TRA_CONTROLLI = 300
SECONDI_TRA_CONTROLLI_FILE = 5
SECONDI_TRA_TENTATIVI = 30


def aspetta_personalizzazione(backend: Backend) -> Personalizzazione:
    """Finché la famiglia non ha fatto le impostazioni nella web app (o il server non risponde) si riprova. Ogni
    problema si scrive una volta sola, con la voce della guida (Marco, 07/12)."""
    ultimo_problema = 200
    while True:
        codice, contenuto = backend.scarica(PERCORSO_PERSONALIZZAZIONE)
        if codice == 200:
            return Personalizzazione.model_validate_json(contenuto)
        if codice != ultimo_problema:
            if codice == 401:
                print("The SAGE server does not accept the key in sage.env: download sage.env again from the Cameras "
                      "page of the web app and start SAGE Home again. " + aiuto("problem-key"))
            elif codice == 404:
                print("Your home is not set up yet: finish the setup in the web app. SAGE Home waits and starts by "
                      "itself. " + aiuto("problem-setup"))
            elif codice != 0:
                # 0 (niente rete) l'ha già scritto backend.scarica
                print("The SAGE server is not answering (it may be waking up): SAGE Home tries again every "
                      + str(SECONDI_TRA_TENTATIVI) + " seconds. " + aiuto("problem-server"))
        ultimo_problema = codice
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
                print("A photo of " + farmaco.nome + " could not be downloaded: SAGE Home recognises the medication "
                      "from the gesture.")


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


def ora_di_modifica(percorso: str) -> float:
    """Quando il file è stato salvato l'ultima volta; 0 se non c'è."""
    if not Path(percorso).exists():
        return 0.0
    return Path(percorso).stat().st_mtime


class ControlloImpostazioni:
    def __init__(self, backend: Backend, attuale: Personalizzazione, file_locali: list[str] | None = None):
        self.backend = backend
        self.attuale = parte_per_il_programma(attuale)
        self.ultimo_controllo = time.monotonic()
        # configurazione.json e zone.json: la pagina per collegare le telecamere li salva mentre il programma gira
        # (Marco, 07/12), e il programma riparte da solo con le telecamere nuove
        self.file_locali = []
        if file_locali is not None:
            self.file_locali = file_locali
        self.ore_dei_file = self.ore_di_modifica()
        self.ultimo_controllo_file = time.monotonic()
        # dopo un cambio: quando (time.time(), per i file l'ora del salvataggio) e le impostazioni nuove del server
        self.ora_del_cambio = None
        self.scaricata = None

    def ore_di_modifica(self) -> list[float]:
        ore = []
        for percorso in self.file_locali:
            ore.append(ora_di_modifica(percorso))
        return ore

    def cambiate(self) -> bool:
        """True se la famiglia ha cambiato qualcosa che usa il programma: i file locali si guardano ogni
        SECONDI_TRA_CONTROLLI_FILE, le impostazioni del server ogni SECONDI_TRA_CONTROLLI. Senza rete si tiene quello
        che c'è."""
        if time.monotonic() - self.ultimo_controllo_file >= SECONDI_TRA_CONTROLLI_FILE:
            self.ultimo_controllo_file = time.monotonic()
            ore = self.ore_di_modifica()
            if ore != self.ore_dei_file:
                # le zone nuove valgono dal momento del salvataggio (coordinatore, 09/12)
                self.ora_del_cambio = max(ore)
                return True
        if time.monotonic() - self.ultimo_controllo < SECONDI_TRA_CONTROLLI:
            return False
        self.ultimo_controllo = time.monotonic()
        codice, contenuto = self.backend.scarica(PERCORSO_PERSONALIZZAZIONE)
        if codice != 200:
            return False
        nuova = Personalizzazione.model_validate_json(contenuto)
        if parte_per_il_programma(nuova) == self.attuale:
            return False
        self.ora_del_cambio = time.time()
        self.scaricata = nuova
        return True
