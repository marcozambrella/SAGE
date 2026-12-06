"""Password, token e accesso con Google per gli account dei familiari (D74, Marco 06/12).

Niente librerie nuove: scrypt e secrets sono nella libreria standard; l'id_token di Google si controlla chiedendolo a
Google (tokeninfo), che risponde solo se la firma è valida e il token non è scaduto.
"""

from dataclasses import dataclass
import hashlib
import secrets

import httpx2

# scrypt con i parametri consigliati per le password di accesso (16 MB di memoria per prova: lento per chi prova a
# indovinarle, veloce abbastanza per un accesso)
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
LUNGHEZZA_IMPRONTA = 32

# lettere e cifre che non si confondono tra loro (niente 0/O, 1/I/L): il codice di invito si detta a voce
CARATTERI_CODICE = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
LUNGHEZZA_CODICE = 8

INDIRIZZO_TOKENINFO = "https://oauth2.googleapis.com/tokeninfo"
EMITTENTI_GOOGLE = ["accounts.google.com", "https://accounts.google.com"]
SECONDI_ATTESA_GOOGLE = 10


def cifra_password(password: str) -> str:
    """"sale$impronta" in esadecimale: si salva questo, mai la password."""
    sale = secrets.token_bytes(16)
    impronta = hashlib.scrypt(password.encode(), salt=sale, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
                              dklen=LUNGHEZZA_IMPRONTA)
    return sale.hex() + "$" + impronta.hex()


def password_giusta(password: str, salvata: str) -> bool:
    sale_esadecimale, impronta_esadecimale = salvata.split("$")
    sale = bytes.fromhex(sale_esadecimale)
    impronta = hashlib.scrypt(password.encode(), salt=sale, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
                              dklen=LUNGHEZZA_IMPRONTA)
    # confronto a tempo costante
    return secrets.compare_digest(impronta.hex(), impronta_esadecimale)


def nuovo_token() -> str:
    """Token lungo e casuale per sessioni e programma di casa."""
    return secrets.token_urlsafe(32)


def nuovo_codice_invito() -> str:
    """Es. "K7QX-M3PA"."""
    lettere = []
    for _ in range(LUNGHEZZA_CODICE):
        lettere.append(secrets.choice(CARATTERI_CODICE))
    codice = "".join(lettere)
    return codice[0:4] + "-" + codice[4:8]


def normalizza_codice(codice: str) -> str:
    """Il codice come lo scrive il familiare: maiuscole o minuscole, con o senza trattino e spazi."""
    pulito = codice.strip().upper().replace(" ", "").replace("-", "")
    if len(pulito) != LUNGHEZZA_CODICE:
        return pulito
    return pulito[0:4] + "-" + pulito[4:8]


def normalizza_email(email: str) -> str:
    return email.strip().lower()


@dataclass
class UtenteGoogle:
    # l'id dell'utente per Google: non cambia anche se cambia l'email
    sub: str
    email: str
    nome: str


def controlla_token_google(id_token: str, client_id: str) -> UtenteGoogle | None:
    """None se il token non è valido, non è per la nostra web app (aud) o l'email non è verificata."""
    if client_id == "":
        return None
    try:
        risposta = httpx2.get(INDIRIZZO_TOKENINFO, params={"id_token": id_token}, timeout=SECONDI_ATTESA_GOOGLE)
    except httpx2.HTTPError:
        return None
    if risposta.status_code != 200:
        return None
    dati = risposta.json()
    return utente_dai_dati_google(dati, client_id)


def utente_dai_dati_google(dati: dict, client_id: str) -> UtenteGoogle | None:
    """I controlli sulla risposta di tokeninfo (separati per poterli provare senza rete)."""
    if dati.get("aud") != client_id:
        return None
    if dati.get("iss") not in EMITTENTI_GOOGLE:
        return None
    # tokeninfo dà "true" come testo
    if str(dati.get("email_verified")).lower() != "true":
        return None
    sub = dati.get("sub")
    email = dati.get("email")
    if not sub or not email:
        return None
    nome = dati.get("name")
    if not nome:
        nome = email.split("@")[0]
    return UtenteGoogle(sub=sub, email=normalizza_email(email), nome=nome)
