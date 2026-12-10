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

from casa import collega, principale
from casa.collega import (Richiesta, ServerPagina, Stato, aspetta_il_salvataggio, avvia_pagina, chi_ha_la_pagina,
                          chiudi_pagina, con_credenziali, risponde_rtsp,
                          trova_indirizzo, zone_richieste)
from casa.configurazione import leggi_configurazione, leggi_zone
from contratti.configurazione import TelecameraPrevista, Zona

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
    # la foto della telecamera accanto a zone.json, per accorgersi se viene spostata (coordinatore, 09/12)
    assert (tmp_path / "riferimenti" / "cucina.jpg").exists()
    assert not (tmp_path / "riferimenti" / "ingresso.jpg").exists()


def test_zone_cambiate_senza_video_la_foto_vecchia_si_toglie(tmp_path):
    stato = Stato(BackendFinto(200), str(tmp_path / "configurazione.json"), str(tmp_path / "zone.json"))
    (tmp_path / "riferimenti").mkdir()
    (tmp_path / "riferimenti" / "cucina.jpg").write_bytes(b"vecchia")
    (tmp_path / "riferimenti" / "ingresso.jpg").write_bytes(b"vecchia")
    tavolo = Zona(id="tavolo-1", tipo="tavolo", punti=[[0.1, 0.1], [0.5, 0.1], [0.5, 0.5]])
    altro_tavolo = Zona(id="tavolo-1", tipo="tavolo", punti=[[0.2, 0.1], [0.5, 0.1], [0.5, 0.5]])
    stato.salva_le_foto(["cucina", "ingresso"], {"cucina": [tavolo], "ingresso": []},
                        {"cucina": [altro_tavolo], "ingresso": []})
    assert not (tmp_path / "riferimenti" / "cucina.jpg").exists()
    assert (tmp_path / "riferimenti" / "ingresso.jpg").exists()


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


def test_prima_volta_si_parte_dopo_il_salvataggio_e_la_pagina_resta(tmp_path):
    # come la apre SAGE Home alla prima accensione: aspetta_il_salvataggio torna appena le telecamere sono salvate,
    # e la pagina resta accesa (coordinatore, 09/12)
    porta = porta_libera()
    server = avvia_pagina(BackendFinto(200), str(tmp_path / "configurazione.json"), str(tmp_path / "zone.json"),
                          porta, True)
    finito = threading.Event()

    def prima_accensione():
        aspetta_il_salvataggio(server, False)
        finito.set()

    threading.Thread(target=prima_accensione, daemon=True).start()
    indirizzo = "http://127.0.0.1:" + str(porta)
    risposta = None
    for _ in range(50):
        risposta = json.loads(chiedi(indirizzo + "/api/telecamere")[1])
        if risposta["prima_volta"]:
            break
        time.sleep(0.1)
    assert risposta["prima_volta"] is True
    assert not finito.is_set()
    scelte = [{"id": "cucina", "sorgente": "0", "sorgente_piccola": None, "zone": []}]
    codice, contenuto = chiedi(indirizzo + "/api/salva", {"telecamere": scelte})
    assert json.loads(contenuto)["prima_volta"] is True
    assert finito.wait(5)
    assert (tmp_path / "configurazione.json").exists()
    # la pagina c'è ancora, ora per cambiare telecamere e zone mentre SAGE Home gira
    assert json.loads(chiedi(indirizzo + "/api/telecamere")[1])["prima_volta"] is False
    assert json.loads(chiedi(indirizzo + "/api/programma")[1]) == {"programma": "sage-home"}
    chiudi_pagina(server)


def test_la_porta_della_pagina_e_la_serratura(tmp_path):
    # due copie: la seconda non prende la porta e sa chi la tiene
    porta = porta_libera()
    prima = avvia_pagina(None, str(tmp_path / "c.json"), str(tmp_path / "z.json"), porta, False)
    assert prima is not None
    assert avvia_pagina(None, str(tmp_path / "c.json"), str(tmp_path / "z.json"), porta, True) is None
    assert chi_ha_la_pagina(porta) == "collega"
    # senza chiave l'elenco non arriva: la pagina spiega cosa manca
    risposta = json.loads(chiedi("http://127.0.0.1:" + str(porta) + "/api/telecamere")[1])
    assert risposta["aiuto"] == "problem-key"
    chiudi_pagina(prima)
    assert chi_ha_la_pagina(porta) is None
    seconda = avvia_pagina(None, str(tmp_path / "c.json"), str(tmp_path / "z.json"), porta, True)
    assert seconda is not None
    chiudi_pagina(seconda)


def test_sec_fetch_site_solo_dalla_pagina(pagina):
    # con la porta fissa ogni sito sa dove trovarla: le API rispondono solo alla pagina stessa o all'indirizzo
    # scritto a mano; la pagina si può aprire da un link (la web app: "Edit cameras and zones")
    indirizzo, stato = pagina
    codice, contenuto = chiedi(indirizzo + "/api/telecamere", intestazioni={"Sec-Fetch-Site": "cross-site"})
    assert codice == 403
    codice, contenuto = chiedi(indirizzo + "/api/telecamere", intestazioni={"Sec-Fetch-Site": "same-site"})
    assert codice == 403
    scelte = [{"id": "cucina", "sorgente": "0", "sorgente_piccola": None, "zone": []}]
    codice, contenuto = chiedi(indirizzo + "/api/salva", {"telecamere": scelte}, {"Sec-Fetch-Site": "cross-site"})
    assert codice == 403
    assert chiedi(indirizzo + "/api/telecamere", intestazioni={"Sec-Fetch-Site": "same-origin"})[0] == 200
    assert chiedi(indirizzo + "/api/telecamere", intestazioni={"Sec-Fetch-Site": "none"})[0] == 200
    assert chiedi(indirizzo + "/", intestazioni={"Sec-Fetch-Site": "cross-site"})[0] == 200


class CatturaFinta:
    """Al posto di una webcam vera: chiusa (già presa da un altro programma) o un video che non finisce mai."""

    def __init__(self, aperta: bool):
        self.aperta = aperta

    def isOpened(self) -> bool:
        return self.aperta

    def read(self):
        time.sleep(0.01)
        return True, np.zeros((48, 64, 3), np.uint8)

    def release(self) -> None:
        self.aperta = False


def apertura_che_non_riesce(sorgente: str) -> CatturaFinta:
    return CatturaFinta(False)


def apertura_che_riesce(sorgente: str) -> CatturaFinta:
    return CatturaFinta(True)


def test_webcam_usata_da_sage_home(monkeypatch, tmp_path):
    # niente webcam vere nei test: l'apertura non riesce, come con la webcam già presa da SAGE Home
    monkeypatch.setattr(collega, "apri", apertura_che_non_riesce)
    dentro = Stato(BackendFinto(200), str(tmp_path / "c.json"), str(tmp_path / "z.json"), False, True)
    risposta = dentro.prova("cucina", "0")
    assert not risposta["ok"]
    assert risposta["errore"].startswith("SAGE Home is using this webcam")
    da_sola = Stato(BackendFinto(200), str(tmp_path / "c.json"), str(tmp_path / "z.json"))
    assert da_sola.prova("cucina", "0")["errore"].startswith("No picture from this webcam")


def test_anteprima_dimenticata_si_chiude(monkeypatch, pagina):
    # pagina chiusa senza salvare: dopo SECONDI_ANTEPRIMA_SENZA_PAGINA l'anteprima libera la telecamera
    monkeypatch.setattr(collega, "SECONDI_ANTEPRIMA_SENZA_PAGINA", 0.2)
    monkeypatch.setattr(collega, "apri", apertura_che_riesce)
    indirizzo, stato = pagina
    assert json.loads(chiedi(indirizzo + "/api/prova", {"id": "cucina", "sorgente": "rtsp://finta"})[1])["ok"]
    assert chiedi(indirizzo + "/api/immagine/cucina")[0] == 200
    scadenza = time.monotonic() + 5
    while stato.immagine("cucina") is not None and time.monotonic() < scadenza:
        time.sleep(0.1)
    assert stato.immagine("cucina") is None
    assert chiedi(indirizzo + "/api/immagine/cucina")[0] == 404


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


class Registra:
    """Ricorda le chiamate al posto di webbrowser.open e di avvia."""

    def __init__(self):
        self.chiamate = []

    def __call__(self, *argomenti):
        self.chiamate.append(argomenti)


def prepara_main(monkeypatch, tmp_path) -> tuple:
    porta = porta_libera()
    monkeypatch.setattr(principale, "PORTA_PAGINA", porta)
    monkeypatch.delenv("INDIRIZZO_BACKEND", raising=False)
    monkeypatch.delenv("TOKEN_CASA", raising=False)
    monkeypatch.delenv("INDIRIZZO_WEB_APP", raising=False)
    browser = Registra()
    monkeypatch.setattr(principale.webbrowser, "open", browser)
    monkeypatch.setattr(collega.webbrowser, "open", browser)
    avviato = Registra()
    monkeypatch.setattr(principale, "avvia", avviato)
    configurazione = tmp_path / "configurazione.json"
    configurazione.write_text("{}", encoding="utf-8")
    argomenti = ["--configurazione", str(configurazione), "--zone", str(tmp_path / "zone.json"),
                 "--env", str(tmp_path / "chiave.env"), "--apri-pagina"]
    return porta, browser, avviato, argomenti


def test_connect_cameras_con_sage_home_acceso_apre_solo_la_pagina(monkeypatch, tmp_path):
    # Marco, 09/12: la pagina aperta da sola bloccava SAGE Home; ora "Connect cameras" passa da SAGE Home
    porta, browser, avviato, argomenti = prepara_main(monkeypatch, tmp_path)
    acceso = avvia_pagina(None, str(tmp_path / "c.json"), str(tmp_path / "z.json"), porta, True)
    principale.main(argomenti)
    chiudi_pagina(acceso)
    assert browser.chiamate == [("http://127.0.0.1:" + str(porta) + "/",)]
    assert avviato.chiamate == []


def test_start_sage_home_apre_la_web_app(monkeypatch, tmp_path):
    # coordinatore, 09/12: avvio normale con le telecamere già collegate e l'indirizzo della web app in sage.env
    porta, browser, avviato, argomenti = prepara_main(monkeypatch, tmp_path)
    senza_pagina = argomenti[:-1]
    monkeypatch.setenv("INDIRIZZO_WEB_APP", "https://sage.example/")
    principale.main(senza_pagina)
    assert browser.chiamate == [("https://sage.example/",)]
    assert len(avviato.chiamate) == 1
    # "Connect cameras" apre solo la pagina delle telecamere
    browser.chiamate = []
    principale.main(argomenti)
    assert browser.chiamate == [("http://127.0.0.1:" + str(porta) + "/",)]
    # sage.env vecchio, senza l'indirizzo: niente browser
    monkeypatch.delenv("INDIRIZZO_WEB_APP")
    browser.chiamate = []
    principale.main(senza_pagina)
    assert browser.chiamate == []


def test_connect_cameras_con_sage_home_spento_lo_accende(monkeypatch, tmp_path):
    porta, browser, avviato, argomenti = prepara_main(monkeypatch, tmp_path)
    principale.main(argomenti)
    assert browser.chiamate == [("http://127.0.0.1:" + str(porta) + "/",)]
    assert len(avviato.chiamate) == 1
    # chiusa la finestra, la porta torna libera
    assert chi_ha_la_pagina(porta) is None
