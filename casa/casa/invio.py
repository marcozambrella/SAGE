"""Invio al backend secondo contratti/API.md, con l'header `Authorization: Bearer <token casa>`:
- PUT /programma-casa/personalizzazione: la Personalizzazione del file locale (senza sorgenti né zone, D21);
- GET (scarica): impostazioni e foto dei farmaci delle case dei clienti (impostazioni.py);
- POST /programma-casa/eventi: lista di eventi → {ricevuti, nuovi};
- POST /programma-casa/stato: ogni minuto quanto è indietro l'analisi (Marco, 08/12) → 204.
Gli urgenti partono subito, gli altri a lotti ogni SECONDI_TRA_LOTTI. Se il backend non risponde (rete, tempo
scaduto, errore 5xx) gli eventi restano nel registro locale e si rimandano al giro dopo. Se li rifiuta perché
l'evento è sbagliato (400, 422) rimandarli uguali non serve: diventano "rifiutati" nel registro, con il messaggio,
ed escono dalla coda. Gli altri 4xx (token sbagliato, indirizzo sbagliato, troppe richieste) non sono colpa
dell'evento: si ritentano, scrivendolo nel log (Marco, 24/11).
Messaggi per la famiglia (Marco, 07/12): uno quando il server non risponde e uno quando torna, non uno a tentativo;
la chiave rifiutata si dice una volta sola. Il token sta nel file .env, mai nel repo.
"""

from dataclasses import dataclass
import json
import urllib.error
import urllib.request

from pydantic import TypeAdapter

from contratti.account import StatoProgramma
from contratti.configurazione import Personalizzazione
from contratti.eventi import Evento

from casa.aiuto import aiuto
from casa.registro import RegistroLocale

LETTORE_LISTA_EVENTI = TypeAdapter(list[Evento])
SECONDI_TRA_LOTTI = 60
# con le foto di prova (decine di KB l'una) una richiesta resta di pochi MB
EVENTI_PER_RICHIESTA = 50
SECONDI_ATTESA_RISPOSTA = 15
# il messaggio d'errore del backend si tiene nel registro, accorciato
LUNGHEZZA_MASSIMA_ERRORE = 1000
# errori per cui l'evento stesso è sbagliato: inutile rimandarlo
CODICI_EVENTO_SBAGLIATO = (400, 422)


@dataclass
class Risposta:
    esito: str                      # "ok", "rifiutata" (400, 422) o "da_ritentare" (rete, altri errori)
    dati: dict | list | None = None
    errore: str = ""


class Backend:
    def __init__(self, indirizzo: str, token: str):
        self.indirizzo = indirizzo.rstrip("/")
        self.token = token
        self.raggiungibile = True       # per scrivere una volta sola che il server non risponde, e quando torna
        self.chiave_rifiutata = False   # per scrivere una volta sola che la chiave non vale più

    def non_risponde(self) -> None:
        if self.raggiungibile:
            print("No connection to the SAGE server: SAGE Home keeps the events on this computer and sends them when "
                  "the connection is back. " + aiuto("problem-server"))
        self.raggiungibile = False

    def risponde(self) -> None:
        if not self.raggiungibile:
            print("Connected to the SAGE server again.")
        self.raggiungibile = True
        self.chiave_rifiutata = False

    def rifiuta_la_chiave(self) -> None:
        if not self.chiave_rifiutata:
            print("The SAGE server does not accept the key in sage.env (a newer one was downloaded?): download "
                  "sage.env again from the Cameras page of the web app and start SAGE Home again. "
                  + aiuto("problem-key"))
        self.chiave_rifiutata = True

    def richiesta(self, metodo: str, percorso: str, corpo: bytes) -> Risposta:
        intestazioni = {"Authorization": "Bearer " + self.token, "Content-Type": "application/json"}
        richiesta = urllib.request.Request(self.indirizzo + percorso, data=corpo, headers=intestazioni,
                                           method=metodo)
        try:
            with urllib.request.urlopen(richiesta, timeout=SECONDI_ATTESA_RISPOSTA) as risposta:
                contenuto = risposta.read()
            # 204 (stato del programma): nessun contenuto
            dati = None
            if len(contenuto) > 0:
                dati = json.loads(contenuto)
            self.risponde()
            return Risposta("ok", dati)
        except urllib.error.HTTPError as errore:
            # il backend ha risposto con un errore: si tiene il codice e il suo messaggio
            testo = errore.read().decode("utf-8", errors="replace")
            messaggio = str(errore.code) + " " + testo
            messaggio = messaggio[:LUNGHEZZA_MASSIMA_ERRORE]
            if errore.code in CODICI_EVENTO_SBAGLIATO:
                return Risposta("rifiutata", None, messaggio)
            if errore.code == 401:
                self.rifiuta_la_chiave()
            else:
                # 5xx: il server si sta svegliando o ha un problema; gli altri 4xx si ritentano allo stesso modo
                self.non_risponde()
            return Risposta("da_ritentare", None, messaggio)
        except (OSError, ValueError) as errore:
            # OSError: rete assente o tempo scaduto; ValueError: risposta che non è JSON
            self.non_risponde()
            return Risposta("da_ritentare", None, str(errore))

    def scarica(self, percorso: str) -> tuple[int, bytes]:
        """GET con il token: codice della risposta (0 se il server non risponde) e contenuto. I messaggi sul codice
        li scrive chi chiama (impostazioni.py), qui solo quello sulla rete."""
        intestazioni = {"Authorization": "Bearer " + self.token}
        richiesta = urllib.request.Request(self.indirizzo + percorso, headers=intestazioni)
        try:
            with urllib.request.urlopen(richiesta, timeout=SECONDI_ATTESA_RISPOSTA) as risposta:
                codice = risposta.status
                contenuto = risposta.read()
            self.risponde()
            return codice, contenuto
        except urllib.error.HTTPError as errore:
            return errore.code, b""
        except OSError:
            self.non_risponde()
            return 0, b""

    def invia_personalizzazione(self, personalizzazione: Personalizzazione) -> bool:
        corpo = personalizzazione.model_dump_json().encode("utf-8")
        risposta = self.richiesta("PUT", "/programma-casa/personalizzazione", corpo)
        return risposta.esito == "ok"

    def invia_eventi(self, eventi: list) -> Risposta:
        corpo = LETTORE_LISTA_EVENTI.dump_json(eventi)
        return self.richiesta("POST", "/programma-casa/eventi", corpo)

    def invia_stato(self, ritardo_secondi: float, telecamere_senza_video: list[str]) -> bool:
        """Quanto è indietro l'analisi (Marco, 08/12): la web app lo mostra alla famiglia. Non solleva mai errori: è
        solo un'informazione, e un ritardo strano (negativo, prova del 09/12) fermava SAGE Home."""
        ritardo = round(ritardo_secondi, 1)
        # "not >= 0" vale anche per NaN
        if not ritardo >= 0:
            ritardo = 0.0
        stato = StatoProgramma(ritardo_secondi=ritardo, telecamere_senza_video=telecamere_senza_video)
        corpo = stato.model_dump_json().encode("utf-8")
        risposta = self.richiesta("POST", "/programma-casa/stato", corpo)
        return risposta.esito == "ok"


def invia_in_sospeso(registro: RegistroLocale, backend: Backend, solo_urgenti: bool) -> int:
    """Manda gli eventi del registro non ancora inviati. Restituisce quanti sono arrivati al backend."""
    eventi = registro.da_inviare(solo_urgenti)
    inviati = 0
    for primo in range(0, len(eventi), EVENTI_PER_RICHIESTA):
        lotto = eventi[primo:primo + EVENTI_PER_RICHIESTA]
        risposta = backend.invia_eventi(lotto)
        if risposta.esito == "da_ritentare":
            break  # backend non raggiungibile: il resto aspetta il prossimo giro
        if risposta.esito == "ok":
            registro.segna_inviati(lotto)
            inviati = inviati + len(lotto)
            continue
        # lotto rifiutato: può bastare un solo evento sbagliato (il backend controlla la lista intera), quindi si
        # rimandano uno alla volta e diventano "rifiutati" solo quelli che il backend rifiuta anche da soli
        raggiungibile = True
        for evento in lotto:
            singola = risposta
            if len(lotto) > 1:
                singola = backend.invia_eventi([evento])
            if singola.esito == "da_ritentare":
                raggiungibile = False
                break
            if singola.esito == "ok":
                registro.segna_inviati([evento])
                inviati = inviati + 1
            else:
                registro.segna_rifiutato(evento, singola.errore)
                print("event " + evento.id + " (" + evento.tipo + ") rejected by the server: removed from the queue")
        if not raggiungibile:
            break
    return inviati
