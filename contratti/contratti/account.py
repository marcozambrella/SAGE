"""Account dei familiari e case dei clienti (D74, Marco 06/12).

Ogni cliente entra con email e password oppure con Google; più familiari stanno nella stessa casa con un codice di
invito e sono tutti uguali. Ogni casa ha il suo token per il programma di casa. La casa demo resta pubblica.
"""

from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field

from contratti.configurazione import Ora


class Registrazione(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    # Almeno 8 caratteri: il server la salva solo cifrata.
    password: str = Field(min_length=8, max_length=200)
    nome: str = Field(min_length=1, max_length=100)


class Accesso(BaseModel):
    email: str
    password: str


class AccessoGoogle(BaseModel):
    # Il "credential" che Google Identity Services dà al browser: il server lo controlla con Google.
    id_token: str


class Utente(BaseModel):
    id: int
    email: str
    nome: str
    # None finché non crea una casa o non entra in una con il codice di invito.
    casa_id: int | None = None


class Sessione(BaseModel):
    # Va nell'header "Authorization: Bearer <token>" delle chiamate /account e /casa. Scade dopo 30 giorni.
    token: str
    utente: Utente


class Membro(BaseModel):
    nome: str
    email: str


class Casa(BaseModel):
    id: int
    # Lo si dà ai familiari per entrare nella casa; rigenerarlo blocca quello vecchio.
    codice_invito: str
    membri: list[Membro]
    # True se è già stato generato un token per il programma di casa.
    programma_collegato: bool
    # L'ultima volta che il programma di casa si è fatto sentire: eventi mandati o impostazioni chieste, che chiede
    # ogni 5 minuti (None: mai).
    ultimo_contatto: AwareDatetime | None = None
    # Quanto è indietro l'analisi del programma di casa (Marco, 08/12: i fotogrammi si salvano sul disco e si
    # analizzano in ordine, nei momenti affollati con un po' di ritardo). None: mai detto.
    ritardo_secondi: float | None = None
    ritardo_aggiornato: AwareDatetime | None = None
    # Le telecamere da cui SAGE Home non riceve video (id), all'ora di ritardo_aggiornato (Marco, 10/12: la web app
    # deve avvisare se la telecamera non è collegata).
    telecamere_senza_video: list[str] = []


class StatoProgramma(BaseModel):
    """Il programma di casa lo manda ogni minuto (POST /programma-casa/stato)."""

    ritardo_secondi: float = Field(ge=0)
    # id delle telecamere che non mandano video da almeno 30 s (spente, fuori dal Wi-Fi, password cambiata)
    telecamere_senza_video: list[str] = []


class UnisciCasa(BaseModel):
    codice_invito: str


class TokenProgramma(BaseModel):
    # Il token del programma di casa: si vede solo adesso, il server ne tiene solo l'impronta (sha256).
    token: str


# --- inserimenti a mano dei familiari (salvati sul server, Marco 06/12) ---
# Stessa forma di webapp/src/inserimenti.ts. "niente" vuol dire che il pasto è stato saltato.
QuantoMangiatoAMano = Literal["niente", "meno_di_meta", "meta", "tutto"]


class InserimentoBase(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    # Giorno "AAAA-MM-GG" e ora "HH:MM" nel fuso della casa.
    giorno: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    ora: Ora


class BevutaAMano(InserimentoBase):
    tipo: Literal["bevuta"]
    ml: float = Field(ge=0)
    # Se è stata segnata a bicchieri: quanti.
    bicchieri: float | None = None


class PastoAMano(InserimentoBase):
    tipo: Literal["pasto"]
    # Testo libero, può restare vuoto.
    cibi: str = ""
    quanto: QuantoMangiatoAMano


class DoseAMano(InserimentoBase):
    tipo: Literal["dose"]
    farmaco_id: str
    # Il nome del farmaco quel giorno: resta leggibile anche se poi il farmaco cambia nome.
    nome: str
    orario_previsto: Ora


InserimentoAMano = Annotated[BevutaAMano | PastoAMano | DoseAMano, Field(discriminator="tipo")]
