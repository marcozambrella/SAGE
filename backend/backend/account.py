"""Password e token per gli account dei familiari (D74, Marco 06/12). Solo email e password (Marco, 13/12: niente
accesso con Google).

Niente librerie nuove: scrypt, secrets e re sono nella libreria standard.
"""

import hashlib
import re
import secrets

# scrypt con i parametri consigliati per le password di accesso (16 MB di memoria per prova: lento per chi prova a
# indovinarle, veloce abbastanza per un accesso)
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
LUNGHEZZA_IMPRONTA = 32

# lettere e cifre che non si confondono tra loro (niente 0/O, 1/I/L): il codice di invito si detta a voce
CARATTERI_CODICE = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
LUNGHEZZA_CODICE = 8

# L'espressione ufficiale dello standard HTML per un indirizzo email valido (Marco, 13/12), la stessa dei moduli
# <input type="email"> dei browser: https://html.spec.whatwg.org/multipage/input.html#valid-e-mail-address
EMAIL_VALIDA = re.compile(r"[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
                          r"(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*")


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


def email_valida(email: str) -> bool:
    return EMAIL_VALIDA.fullmatch(email) is not None
