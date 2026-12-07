"""Test della pagina per collegare le telecamere (casa/collega.py, Marco 07/12): indirizzi RTSP, telecamere della web
app unite a quelle del PC, video dal vivo, salvataggio e richieste che non vengono da 127.0.0.1. Il server di SAGE è
finto e il "video dal vivo" è un file: niente rete né telecamere vere."""

import json
from pathlib import Path
import socket
import threading
import time
import urllib.error
import urllib.request

import cv2
import numpy as np
import pytest

from casa import collega
from casa.collega import (Richiesta, ServerPagina, Stato, apri_pagina, con_credenziali, risponde_rtsp,
                          trova_indirizzo, zone_richieste)
from casa.configurazione import leggi_configurazione, leggi_zone
from contratti.configurazione import TelecameraPrevista

PERSONALIZZAZIONE = {
    "anziano": {"nome": "Anna"},
    "telecamere": [
        {"id": "cucina", "nome": "Kitchen camera", "stanza": "Kitchen", "analizzatori": ["caduta", "pasto"]},
        {"id": "ingresso", "nome": "Hall camera", "stanza": "Hall", "analizzatori": ["uscita"]},
    ],
}


class BackendFinto:
    """Risponde come il server di SAGE a GET /programma-casa/personalizzazione."""

    def __init__(self, codice: int):
        self.codice = codice

    def scarica(self, percorso: str) -> tuple[int, bytes]:
        if self.codice != 200:
            return self.codice, b""
        return 200, json.dumps(PERSONALIZZAZIONE).encode("utf-8")


def scrivi_video(percorso: Path) -> None:
    scrittore = cv2.VideoWriter(str(percorso), cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 48))
    for indice in range(20):
        scrittore.write(np.full((48, 64, 3), indice * 10, np.uint8))
    scrittore.release()


@pytest.fixture
def pagina(tmp_path):
    """Il server della pagina su una porta libera di 127.0.0.1; dà l'indirizzo e lo stato."""
    stato = Stato(BackendFinto(200), str(tmp_path / "configurazione.json"), str(tmp_path / "zone.json"))
    server = ServerPagina(("127.0.0.1", 0), Richiesta)
    server.stato = stato
    filo = threading.Thread(target=server.serve_forever, daemon=True)
    filo.start()
    yield "http://127.0.0.1:" + str(server.server_address[1]), stato
    server.shutdown()
    stato.ferma()
    server.server_close()


def chiedi(indirizzo: str, corpo: dict | None = None, intestazioni: dict | None = None):
    """GET o POST JSON: (codice, contenuto)."""
    dati = None
    tutte = {}
    if corpo is not None:
        dati = json.dumps(corpo).encode("utf-8")
        tutte["Content-Type"] = "application/json"
    if intestazioni is not None:
        for nome in intestazioni:
            tutte[nome] = intestazioni[nome]
    richiesta = urllib.request.Request(indirizzo, data=dati, headers=tutte)
    try:
        with urllib.request.urlopen(richiesta, timeout=20) as risposta:
            return risposta.status, risposta.read()
    except urllib.error.HTTPError as errore:
        return errore.code, errore.read()


def test_indirizzo_rtsp_con_utente_e_password_codificati():
    indirizzo = con_credenziali("192.168.1.20", "admin", "p@ss:1", "/stream1")
    assert indirizzo == "rtsp://admin:p%40ss%3A1@192.168.1.20:554/stream1"
    assert con_credenziali("192.168.1.20", "", "", "/11") == "rtsp://192.168.1.20:554/11"


def test_trova_indirizzo_prova_le_marche_in_ordine(monkeypatch):
    provati = []

    def finto(sorgente: str) -> bool:
        provati.append(sorgente)
        return sorgente.endswith("/h264Preview_01_main")

    monkeypatch.setattr(collega, "da_un_video", finto)
    trovato = trova_indirizzo("192.168.1.20", "admin", "segreta")
    assert trovato["marca"] == "Reolink"
    assert trovato["sorgente"] == "rtsp://admin:segreta@192.168.1.20:554/h264Preview_01_main"
    # il flusso piccolo non risponde: lo standby leggerà quello grande
    assert trovato["sorgente_piccola"] is None
    assert provati[0].endswith("/stream1")


def test_trova_indirizzo_senza_video_spiega_cosa_controllare(monkeypatch):
    def nessun_video(sorgente: str) -> bool:
        return False

    monkeypatch.setattr(collega, "da_un_video", nessun_video)
    assert "user name and password" in trova_indirizzo("192.168.1.20", "admin", "sbagliata")["errore"]


def test_zone_richieste_dagli_analizzatori():
    prevista = TelecameraPrevista(id="c", nome="C", stanza="S", analizzatori=["caduta", "pasto", "sonno"])
    assert zone_richieste(prevista) == ["tavolo", "letto"]


def test_telecamere_unite_a_indirizzi_e_zone_del_pc(pagina, tmp_path):
    indirizzo, stato = pagina
    configurazione = {"telecamere": [{"id": "cucina", "nome": "Old", "stanza": "Old", "sorgente": "0",
                                      "analizzatori": ["caduta"]}]}
    (tmp_path / "configurazione.json").write_text(json.dumps(configurazione), encoding="utf-8")
    zone = {"cucina": [{"id": "tavolo-1", "tipo": "tavolo", "punti": [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5]]}]}
    (tmp_path / "zone.json").write_text(json.dumps(zone), encoding="utf-8")

    codice, contenuto = chiedi(indirizzo + "/api/telecamere")
    assert codice == 200
    risposta = json.loads(contenuto)
    assert risposta["nome"] == "Anna"
    cucina = risposta["telecamere"][0]
    # nome e analizzatori dalla web app, indirizzo e zone dal PC
    assert cucina["nome"] == "Kitchen camera"
    assert cucina["sorgente"] == "0"
    assert cucina["zone_richieste"] == ["tavolo"]
    assert cucina["zone"][0]["id"] == "tavolo-1"
    assert risposta["telecamere"][1]["sorgente"] == ""


def test_chiave_non_valida_spiega_cosa_fare(tmp_path):
    stato = Stato(BackendFinto(401), str(tmp_path / "c.json"), str(tmp_path / "z.json"))
    assert "sage.env" in stato.telecamere()["errore"]


def test_video_dal_vivo_e_salvataggio(pagina, tmp_path):
    indirizzo, stato = pagina
    video = tmp_path / "video.mp4"
    scrivi_video(video)
    chiedi(indirizzo + "/api/telecamere")

    codice, contenuto = chiedi(indirizzo + "/api/prova", {"id": "cucina", "sorgente": str(video)})
    assert json.loads(contenuto) == {"ok": True}
    codice, jpeg = chiedi(indirizzo + "/api/immagine/cucina")
    assert codice == 200
    assert jpeg[:2] == b"\xff\xd8"
    codice, contenuto = chiedi(indirizzo + "/api/prova", {"id": "ingresso", "sorgente": str(tmp_path / "manca.mp4")})
    assert json.loads(contenuto)["ok"] is False

    tavolo = {"id": "tavolo-1", "tipo": "tavolo", "punti": [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5]]}
    scelte = [
        {"id": "cucina", "sorgente": str(video), "sorgente_piccola": None, "zone": [tavolo]},
        {"id": "ingresso", "sorgente": "  ", "sorgente_piccola": None, "zone": []},
    ]
    codice, contenuto = chiedi(indirizzo + "/api/salva", {"telecamere": scelte})
    risposta = json.loads(contenuto)
    assert risposta["salvate"] == 1
    assert risposta["senza_indirizzo"] == ["Hall camera"]
    configurazione = leggi_configurazione(str(tmp_path / "configurazione.json"))
    assert configurazione.personalizzazione is None
    assert configurazione.telecamere[0].analizzatori == ["caduta", "pasto"]
    assert configurazione.telecamere[0].sorgente == str(video)
    assert leggi_zone(str(tmp_path / "zone.json"))["cucina"][0].tipo == "tavolo"


def test_salvare_senza_telecamere_collegate_non_scrive_niente(pagina, tmp_path):
    indirizzo, stato = pagina
    chiedi(indirizzo + "/api/telecamere")
    scelte = [{"id": "cucina", "sorgente": "", "sorgente_piccola": None, "zone": []}]
    codice, contenuto = chiedi(indirizzo + "/api/salva", {"telecamere": scelte})
    assert json.loads(contenuto)["errore"] != ""
    assert not (tmp_path / "configurazione.json").exists()


def test_richieste_da_altri_siti_rifiutate(pagina, tmp_path):
    indirizzo, stato = pagina
    porta = indirizzo.rsplit(":", 1)[1]
    # un altro nome che punta a 127.0.0.1 (DNS rebinding)
    codice, contenuto = chiedi(indirizzo + "/api/telecamere", intestazioni={"Host": "attacco.example:" + porta})
    assert codice == 403
    # una richiesta mandata da un'altra pagina aperta nel browser
    scelte = [{"id": "cucina", "sorgente": "0", "sorgente_piccola": None, "zone": []}]
    codice, contenuto = chiedi(indirizzo + "/api/salva", {"telecamere": scelte},
                               {"Origin": "https://attacco.example"})
    assert codice == 403
    assert not (tmp_path / "configurazione.json").exists()
    # la pagina stessa sì
    codice, contenuto = chiedi(indirizzo + "/", intestazioni={"Origin": indirizzo})
    assert codice == 200
    assert b"Connect the cameras" in contenuto


def porta_libera() -> int:
    presa = socket.socket()
    presa.bind(("127.0.0.1", 0))
    porta = presa.getsockname()[1]
    presa.close()
    return porta


def test_prima_volta_la_pagina_si_chiude_dopo_il_salvataggio(tmp_path):
    # come la apre il programma di casa alla prima accensione: apri_pagina torna appena le telecamere sono salvate
    porta = porta_libera()
    finito = threading.Event()

    def pagina_della_prima_volta():
        apri_pagina(BackendFinto(200), str(tmp_path / "configurazione.json"), str(tmp_path / "zone.json"), porta,
                    False, True)
        finito.set()

    threading.Thread(target=pagina_della_prima_volta, daemon=True).start()
    indirizzo = "http://127.0.0.1:" + str(porta)
    risposta = None
    for _ in range(50):
        try:
            risposta = json.loads(chiedi(indirizzo + "/api/telecamere")[1])
            break
        except OSError:
            time.sleep(0.1)
    assert risposta["prima_volta"] is True
    assert not finito.is_set()
    scelte = [{"id": "cucina", "sorgente": "0", "sorgente_piccola": None, "zone": []}]
    codice, contenuto = chiedi(indirizzo + "/api/salva", {"telecamere": scelte})
    assert json.loads(contenuto)["prima_volta"] is True
    assert finito.wait(5)
    assert (tmp_path / "configurazione.json").exists()


def rispondi_una_volta(presa: socket.socket, risposta: bytes) -> None:
    connessione, _ = presa.accept()
    connessione.recv(1000)
    connessione.sendall(risposta)
    connessione.close()


@pytest.mark.parametrize("risposta, telecamera", [(b"RTSP/1.0 200 OK\r\nCSeq: 1\r\n\r\n", True),
                                                   (b"HTTP/1.1 400 Bad Request\r\n\r\n", False)])
def test_solo_chi_risponde_rtsp_e_una_telecamera(monkeypatch, risposta, telecamera):
    presa = socket.socket()
    presa.bind(("127.0.0.1", 0))
    presa.listen(1)
    monkeypatch.setattr(collega, "PORTA_RTSP", presa.getsockname()[1])
    threading.Thread(target=rispondi_una_volta, args=(presa, risposta), daemon=True).start()
    assert risponde_rtsp("127.0.0.1") is telecamera
    presa.close()
