"""Test di account, sessioni, case dei clienti e token del programma di casa (D74, Marco 06/12), con il client di
test di FastAPI. Solo email e password (Marco, 13/12)."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.account import cifra_password, email_valida, normalizza_codice, password_giusta
from backend.app import app
from backend.archivio import ArchivioDatabase

TOKEN_DEMO = "token-demo"
FONTI = [{"telecamera_id": "cucina", "analizzatore": "prova", "confidenza": 0.9}]


@pytest.fixture
def client(tmp_path):
    app.state.archivio = ArchivioDatabase(str(tmp_path / "prova.sqlite3"))
    app.state.token_casa = TOKEN_DEMO
    app.state.token_cron = ""
    return TestClient(app)


def registra(client: TestClient, email: str, nome: str) -> dict:
    """Registra un utente e dà l'header con la sua sessione."""
    risposta = client.post("/account/registrati", json={"email": email, "password": "password-lunga", "nome": nome})
    assert risposta.status_code == 200
    return {"Authorization": "Bearer " + risposta.json()["token"]}


def caduta(id_evento: str) -> dict:
    return {"id": id_evento, "tipo": "caduta", "inizio": "2025-12-01T10:00:00+01:00", "stanza": "kitchen",
            "confidenza": 0.9, "fonti": FONTI, "valori": {}}


# --- password e codici ---

def test_password_cifrata():
    salvata = cifra_password("password-lunga")
    assert "password-lunga" not in salvata
    assert password_giusta("password-lunga", salvata)
    assert not password_giusta("password-sbagliata", salvata)
    # stesso testo, sale diverso
    assert cifra_password("password-lunga") != salvata


def test_codice_scritto_a_mano():
    assert normalizza_codice(" k7qx m3pa ") == "K7QX-M3PA"
    assert normalizza_codice("k7qx-m3pa") == "K7QX-M3PA"


# --- registrazione, accesso, uscita ---

def test_registrazione_e_accesso(client):
    sessione = registra(client, "Anna@Esempio.it ", "Anna")
    io = client.get("/account/io", headers=sessione).json()
    assert io["email"] == "anna@esempio.it"
    assert io["casa_id"] is None
    # stessa email, scritta diversa: c'è già
    doppia = client.post("/account/registrati", json={"email": "anna@esempio.it", "password": "altra-password",
                                                      "nome": "Anna"})
    assert doppia.status_code == 409
    accesso = client.post("/account/accedi", json={"email": "ANNA@esempio.it", "password": "password-lunga"})
    assert accesso.status_code == 200
    sbagliata = client.post("/account/accedi", json={"email": "anna@esempio.it", "password": "sbagliata"})
    assert sbagliata.status_code == 401
    nessuno = client.post("/account/accedi", json={"email": "nessuno@esempio.it", "password": "password-lunga"})
    assert nessuno.status_code == 401


def test_senza_sessione_rifiutato(client):
    assert client.get("/account/io").status_code == 401
    assert client.get("/account/io", headers={"Authorization": "Bearer inventato"}).status_code == 401
    assert client.post("/casa").status_code == 401
    assert client.get("/casa").status_code == 401


def test_uscita_chiude_la_sessione(client):
    sessione = registra(client, "anna@esempio.it", "Anna")
    assert client.post("/account/esci", headers=sessione).status_code == 204
    assert client.get("/account/io", headers=sessione).status_code == 401


# --- casa, familiari e codice di invito ---

def test_casa_con_familiari(client):
    anna = registra(client, "anna@esempio.it", "Anna")
    assert client.get("/casa", headers=anna).status_code == 404
    casa = client.post("/casa", headers=anna).json()
    assert casa["programma_collegato"] is False
    assert client.post("/casa", headers=anna).status_code == 409

    bruno = registra(client, "bruno@esempio.it", "Bruno")
    assert client.post("/casa/unisciti", json={"codice_invito": "SBAG-LIAT"}, headers=bruno).status_code == 404
    # scritto in minuscolo e senza trattino entra lo stesso
    codice = casa["codice_invito"].lower().replace("-", "")
    unita = client.post("/casa/unisciti", json={"codice_invito": codice}, headers=bruno)
    assert unita.status_code == 200
    assert unita.json()["id"] == casa["id"]
    nomi = []
    for membro in unita.json()["membri"]:
        nomi.append(membro["nome"])
    assert nomi == ["Anna", "Bruno"]

    # un codice nuovo blocca quello vecchio
    nuovo = client.post("/casa/codice-invito", headers=bruno).json()["codice_invito"]
    assert nuovo != casa["codice_invito"]
    carla = registra(client, "carla@esempio.it", "Carla")
    vecchio = client.post("/casa/unisciti", json={"codice_invito": casa["codice_invito"]}, headers=carla)
    assert vecchio.status_code == 404


def test_token_del_programma(client):
    anna = registra(client, "anna@esempio.it", "Anna")
    client.post("/casa", headers=anna)
    primo = client.post("/casa/token-programma", headers=anna).json()["token"]
    assert client.get("/casa", headers=anna).json()["programma_collegato"] is True
    con_primo = {"Authorization": "Bearer " + primo}
    risposta = client.post("/programma-casa/eventi", json=[caduta("c1")], headers=con_primo)
    assert risposta.json() == {"ricevuti": 1, "nuovi": 1}
    assert client.get("/casa", headers=anna).json()["ultimo_contatto"] is not None
    # la caduta è finita nella casa di Anna, non nella casa demo
    assert client.get("/demo/eventi").json() == []
    # un token nuovo blocca quello vecchio
    secondo = client.post("/casa/token-programma", headers=anna).json()["token"]
    assert client.post("/programma-casa/eventi", json=[], headers=con_primo).status_code == 401
    con_secondo = {"Authorization": "Bearer " + secondo}
    assert client.post("/programma-casa/eventi", json=[], headers=con_secondo).status_code == 200
    # il token demo resta quello della casa demo
    con_demo = {"Authorization": "Bearer " + TOKEN_DEMO}
    client.post("/programma-casa/eventi", json=[caduta("d1")], headers=con_demo)
    assert len(client.get("/demo/eventi").json()) == 1


def test_cancella_account(client):
    anna = registra(client, "anna@esempio.it", "Anna")
    casa_id = client.post("/casa", headers=anna).json()["id"]
    codice = client.get("/casa", headers=anna).json()["codice_invito"]
    bruno = registra(client, "bruno@esempio.it", "Bruno")
    client.post("/casa/unisciti", json={"codice_invito": codice}, headers=bruno)
    token = client.post("/casa/token-programma", headers=anna).json()["token"]

    # se ne va Anna: la casa resta per Bruno
    assert client.delete("/account", headers=anna).status_code == 204
    assert client.get("/account/io", headers=anna).status_code == 401
    assert client.get("/casa", headers=bruno).json()["id"] == casa_id
    # se ne va anche Bruno: la casa sparisce, e con lei il token del programma
    assert client.delete("/account", headers=bruno).status_code == 204
    assert app.state.archivio.casa(casa_id) is None
    con_token = {"Authorization": "Bearer " + token}
    assert client.post("/programma-casa/eventi", json=[], headers=con_token).status_code == 401


# --- email (Marco, 13/12: l'espressione ufficiale dello standard HTML) ---

def test_email_valida():
    assert email_valida("anna.rossi+sage@esempio.it")
    assert email_valida("bruno@gmail.com")
    assert not email_valida("anna")
    assert not email_valida("anna@")
    assert not email_valida("@esempio.it")
    assert not email_valida("anna rossi@esempio.it")
    assert not email_valida("anna@esempio..it")


def test_registrazione_con_email_sbagliata(client):
    risposta = client.post("/account/registrati", json={"email": "anna@", "password": "password-lunga", "nome": "Anna"})
    assert risposta.status_code == 422


def casa_con_token(client: TestClient) -> tuple[dict, dict]:
    """Un utente con la sua casa: l'header della sessione e quello del programma di casa."""
    sessione = registra(client, "anna@esempio.it", "Anna")
    client.post("/casa", headers=sessione)
    token = client.post("/casa/token-programma", headers=sessione).json()["token"]
    return sessione, {"Authorization": "Bearer " + token}


def test_ritardo_del_programma_nella_casa(client, tmp_path):
    sessione, programma = casa_con_token(client)
    casa = client.get("/casa", headers=sessione).json()
    assert casa["ritardo_secondi"] is None
    assert casa["ritardo_aggiornato"] is None
    risposta = client.post("/programma-casa/stato", json={"ritardo_secondi": 154.5}, headers=programma)
    assert risposta.status_code == 204
    casa = client.get("/casa", headers=sessione).json()
    assert casa["ritardo_secondi"] == 154.5
    assert casa["ritardo_aggiornato"] is not None
    assert casa["ultimo_contatto"] is not None
    assert casa["telecamere_senza_video"] == []
    # una telecamera che non manda video (Marco, 10/12), poi di nuovo tutte a posto
    stato = {"ritardo_secondi": 0, "telecamere_senza_video": ["telecamera-salotto"]}
    client.post("/programma-casa/stato", json=stato, headers=programma)
    assert client.get("/casa", headers=sessione).json()["telecamere_senza_video"] == ["telecamera-salotto"]
    client.post("/programma-casa/stato", json={"ritardo_secondi": 0}, headers=programma)
    assert client.get("/casa", headers=sessione).json()["telecamere_senza_video"] == []
    assert client.post("/programma-casa/stato", json={"ritardo_secondi": -1}, headers=programma).status_code == 422
    assert client.post("/programma-casa/stato", json={"ritardo_secondi": 1}).status_code == 401


def test_database_di_prima_del_ritardo(tmp_path):
    # un database creato prima del 08/12: le colonne del ritardo si aggiungono all'avvio, i dati restano
    percorso = str(tmp_path / "vecchio.sqlite3")
    connessione = sqlite3.connect(percorso)
    connessione.execute("CREATE TABLE abitazioni (id INTEGER PRIMARY KEY, codice_invito TEXT UNIQUE, "
                        "impronta_token TEXT UNIQUE, ultimo_contatto_utc TEXT)")
    connessione.execute("INSERT INTO abitazioni (id, codice_invito) VALUES (5, 'ABC')")
    connessione.commit()
    connessione.close()
    archivio = ArchivioDatabase(percorso)
    assert archivio.casa(5).codice_invito == "ABC"
    assert archivio.casa(5).ritardo_secondi is None
    ArchivioDatabase(percorso)  # la seconda volta le colonne ci sono già


def test_personalizzazione_dalla_web_app_al_programma(client):
    sessione, programma = casa_con_token(client)
    assert client.get("/casa/personalizzazione", headers=sessione).status_code == 404
    assert client.get("/programma-casa/personalizzazione", headers=programma).status_code == 404
    # anche senza impostazioni la richiesta dice che il programma è acceso
    assert client.get("/casa", headers=sessione).json()["ultimo_contatto"] is not None
    assert client.put("/casa/personalizzazione", json=PERSONALIZZAZIONE, headers=sessione).status_code == 200
    assert client.get("/casa/personalizzazione", headers=sessione).json()["anziano"]["nome"] == "Rosa"
    assert client.get("/programma-casa/personalizzazione", headers=programma).json()["anziano"]["nome"] == "Rosa"
    # la casa demo non cambia
    assert client.get("/demo/personalizzazione").status_code == 404


def test_senza_casa_niente_dati(client):
    sessione = registra(client, "anna@esempio.it", "Anna")
    assert client.get("/casa/personalizzazione", headers=sessione).status_code == 404
    assert client.get("/casa/eventi", headers=sessione).status_code == 404


def test_foto_dei_farmaci(client):
    sessione, programma = casa_con_token(client)
    assert client.put("/casa/foto-farmaci/foto-1", json={"immagine": FOTO_JPEG}, headers=sessione).status_code == 204
    assert client.get("/casa/foto-farmaci/foto-1", headers=sessione).json()["immagine"] == FOTO_JPEG
    jpeg = client.get("/programma-casa/foto-farmaci/foto-1", headers=programma)
    assert jpeg.headers["content-type"] == "image/jpeg"
    assert jpeg.content.startswith(b"\xff\xd8\xff")
    # non JPEG, o con un id che uscirebbe dalla cartella del programma: rifiutate
    png = {"immagine": "data:image/png;base64,iVBORw0K"}
    assert client.put("/casa/foto-farmaci/foto-2", json=png, headers=sessione).status_code == 422
    assert client.put("/casa/foto-farmaci/..%2Fx", json={"immagine": FOTO_JPEG}, headers=sessione).status_code in (
        404, 422)
    # una foto che nessun farmaco usa più si cancella quando si salva la personalizzazione
    client.put("/casa/foto-farmaci/foto-vecchia", json={"immagine": FOTO_JPEG}, headers=sessione)
    client.put("/casa/personalizzazione", json=PERSONALIZZAZIONE, headers=sessione)
    assert client.get("/casa/foto-farmaci/foto-vecchia", headers=sessione).status_code == 404
    assert client.get("/casa/foto-farmaci/foto-1", headers=sessione).status_code == 200


def test_inserimenti_a_mano(client):
    sessione, _ = casa_con_token(client)
    bevuta = {"id": "bevuta-1", "tipo": "bevuta", "giorno": "2025-12-01", "ora": "10:00", "ml": 200,
              "bicchieri": 1}
    assert client.put("/casa/inserimenti/bevuta-1", json=bevuta, headers=sessione).status_code == 200
    assert client.put("/casa/inserimenti/altro-id", json=bevuta, headers=sessione).status_code == 422
    letti = client.get("/casa/inserimenti", params={"dal": "2025-12-01", "al": "2025-12-01"}, headers=sessione)
    assert letti.json()[0]["ml"] == 200
    # un altro familiare della stessa casa li vede
    codice = client.get("/casa", headers=sessione).json()["codice_invito"]
    bruno = registra(client, "bruno@esempio.it", "Bruno")
    client.post("/casa/unisciti", json={"codice_invito": codice}, headers=bruno)
    assert len(client.get("/casa/inserimenti", params={"dal": "2025-12-01", "al": "2025-12-01"},
                          headers=bruno).json()) == 1
    assert client.delete("/casa/inserimenti/bevuta-1", headers=bruno).status_code == 204
    assert client.get("/casa/inserimenti", params={"dal": "2025-12-01", "al": "2025-12-01"},
                      headers=sessione).json() == []


def test_letture_della_casa_separate(client):
    sessione, programma = casa_con_token(client)
    client.put("/casa/personalizzazione", json=PERSONALIZZAZIONE, headers=sessione)
    con_foto = caduta("c1")
    con_foto["foto_prova"] = "/9j/4AAQ"
    client.post("/programma-casa/eventi", json=[con_foto], headers=programma)
    assert client.get("/casa/periodo", headers=sessione).json() == {"dal": "2025-12-01", "al": "2025-12-01"}
    eventi = client.get("/casa/eventi", params={"dal": "2025-12-01", "al": "2025-12-01"}, headers=sessione).json()
    assert len(eventi) == 1
    assert eventi[0]["ha_foto"] is True
    foto = client.get("/casa/eventi/c1/foto", headers=sessione)
    assert foto.status_code == 200
    avvisi = client.get("/casa/avvisi", params={"data": "2025-12-01"}, headers=sessione).json()
    assert avvisi[0]["tipo"] == "caduta"
    report = client.get("/casa/report/giornaliero", params={"data": "2025-12-01"}, headers=sessione)
    assert report.json()["cadute"] == 1
    assert client.get("/casa/report/settimanale", params={"dal": "2025-12-01"}, headers=sessione).status_code == 200
    assert client.get("/casa/report/mensile", params={"mese": "2025-12"}, headers=sessione).status_code == 200

    # un'altra famiglia non vede niente di Anna, nemmeno la foto chiedendola per id
    carla = registra(client, "carla@esempio.it", "Carla")
    client.post("/casa", headers=carla)
    assert client.get("/casa/periodo", headers=carla).json() == {"dal": None, "al": None}
    assert client.get("/casa/eventi/c1/foto", headers=carla).status_code == 404
    # e nemmeno la casa demo
    assert client.get("/demo/eventi").json() == []
    assert client.get("/demo/eventi/c1/foto").status_code == 404


# --- dati della casa del cliente (passo 4) ---

PERSONALIZZAZIONE = {
    "anziano": {"nome": "Rosa", "obiettivo_acqua_ml": 1500},
    "farmaci": [{"id": "f1", "nome": "Donepezil", "dose": "1 tablet", "orari": ["08:00"], "foto_ids": ["foto-1"]}],
}
FOTO_JPEG = "data:image/jpeg;base64,/9j/4GZpbnRvIGpwZWc="


def casa_con_token(client: TestClient) -> tuple[dict, dict]:
    """Un utente con la sua casa: l'header della sessione e quello del programma di casa."""
    sessione = registra(client, "anna@esempio.it", "Anna")
    client.post("/casa", headers=sessione)
    token = client.post("/casa/token-programma", headers=sessione).json()["token"]
    return sessione, {"Authorization": "Bearer " + token}


def test_ritardo_del_programma_nella_casa(client, tmp_path):
    sessione, programma = casa_con_token(client)
    casa = client.get("/casa", headers=sessione).json()
    assert casa["ritardo_secondi"] is None
    assert casa["ritardo_aggiornato"] is None
    risposta = client.post("/programma-casa/stato", json={"ritardo_secondi": 154.5}, headers=programma)
    assert risposta.status_code == 204
    casa = client.get("/casa", headers=sessione).json()
    assert casa["ritardo_secondi"] == 154.5
    assert casa["ritardo_aggiornato"] is not None
    assert casa["ultimo_contatto"] is not None
    assert casa["telecamere_senza_video"] == []
    # una telecamera che non manda video (Marco, 10/12), poi di nuovo tutte a posto
    stato = {"ritardo_secondi": 0, "telecamere_senza_video": ["telecamera-salotto"]}
    client.post("/programma-casa/stato", json=stato, headers=programma)
    assert client.get("/casa", headers=sessione).json()["telecamere_senza_video"] == ["telecamera-salotto"]
    client.post("/programma-casa/stato", json={"ritardo_secondi": 0}, headers=programma)
    assert client.get("/casa", headers=sessione).json()["telecamere_senza_video"] == []
    assert client.post("/programma-casa/stato", json={"ritardo_secondi": -1}, headers=programma).status_code == 422
    assert client.post("/programma-casa/stato", json={"ritardo_secondi": 1}).status_code == 401


def test_database_di_prima_del_ritardo(tmp_path):
    # un database creato prima del 08/12: le colonne del ritardo si aggiungono all'avvio, i dati restano
    percorso = str(tmp_path / "vecchio.sqlite3")
    connessione = sqlite3.connect(percorso)
    connessione.execute("CREATE TABLE abitazioni (id INTEGER PRIMARY KEY, codice_invito TEXT UNIQUE, "
                        "impronta_token TEXT UNIQUE, ultimo_contatto_utc TEXT)")
    connessione.execute("INSERT INTO abitazioni (id, codice_invito) VALUES (5, 'ABC')")
    connessione.commit()
    connessione.close()
    archivio = ArchivioDatabase(percorso)
    assert archivio.casa(5).codice_invito == "ABC"
    assert archivio.casa(5).ritardo_secondi is None
    ArchivioDatabase(percorso)  # la seconda volta le colonne ci sono già


def test_personalizzazione_dalla_web_app_al_programma(client):
    sessione, programma = casa_con_token(client)
    assert client.get("/casa/personalizzazione", headers=sessione).status_code == 404
    assert client.get("/programma-casa/personalizzazione", headers=programma).status_code == 404
    # anche senza impostazioni la richiesta dice che il programma è acceso
    assert client.get("/casa", headers=sessione).json()["ultimo_contatto"] is not None
    assert client.put("/casa/personalizzazione", json=PERSONALIZZAZIONE, headers=sessione).status_code == 200
    assert client.get("/casa/personalizzazione", headers=sessione).json()["anziano"]["nome"] == "Rosa"
    assert client.get("/programma-casa/personalizzazione", headers=programma).json()["anziano"]["nome"] == "Rosa"
    # la casa demo non cambia
    assert client.get("/demo/personalizzazione").status_code == 404


def test_senza_casa_niente_dati(client):
    sessione = registra(client, "anna@esempio.it", "Anna")
    assert client.get("/casa/personalizzazione", headers=sessione).status_code == 404
    assert client.get("/casa/eventi", headers=sessione).status_code == 404


def test_foto_dei_farmaci(client):
    sessione, programma = casa_con_token(client)
    assert client.put("/casa/foto-farmaci/foto-1", json={"immagine": FOTO_JPEG}, headers=sessione).status_code == 204
    assert client.get("/casa/foto-farmaci/foto-1", headers=sessione).json()["immagine"] == FOTO_JPEG
    jpeg = client.get("/programma-casa/foto-farmaci/foto-1", headers=programma)
    assert jpeg.headers["content-type"] == "image/jpeg"
    assert jpeg.content.startswith(b"\xff\xd8\xff")
    # non JPEG, o con un id che uscirebbe dalla cartella del programma: rifiutate
    png = {"immagine": "data:image/png;base64,iVBORw0K"}
    assert client.put("/casa/foto-farmaci/foto-2", json=png, headers=sessione).status_code == 422
    assert client.put("/casa/foto-farmaci/..%2Fx", json={"immagine": FOTO_JPEG}, headers=sessione).status_code in (
        404, 422)
    # una foto che nessun farmaco usa più si cancella quando si salva la personalizzazione
    client.put("/casa/foto-farmaci/foto-vecchia", json={"immagine": FOTO_JPEG}, headers=sessione)
    client.put("/casa/personalizzazione", json=PERSONALIZZAZIONE, headers=sessione)
    assert client.get("/casa/foto-farmaci/foto-vecchia", headers=sessione).status_code == 404
    assert client.get("/casa/foto-farmaci/foto-1", headers=sessione).status_code == 200


def test_inserimenti_a_mano(client):
    sessione, _ = casa_con_token(client)
    bevuta = {"id": "bevuta-1", "tipo": "bevuta", "giorno": "2025-12-01", "ora": "10:00", "ml": 200,
              "bicchieri": 1}
    assert client.put("/casa/inserimenti/bevuta-1", json=bevuta, headers=sessione).status_code == 200
    assert client.put("/casa/inserimenti/altro-id", json=bevuta, headers=sessione).status_code == 422
    letti = client.get("/casa/inserimenti", params={"dal": "2025-12-01", "al": "2025-12-01"}, headers=sessione)
    assert letti.json()[0]["ml"] == 200
    # un altro familiare della stessa casa li vede
    codice = client.get("/casa", headers=sessione).json()["codice_invito"]
    bruno = registra(client, "bruno@esempio.it", "Bruno")
    client.post("/casa/unisciti", json={"codice_invito": codice}, headers=bruno)
    assert len(client.get("/casa/inserimenti", params={"dal": "2025-12-01", "al": "2025-12-01"},
                          headers=bruno).json()) == 1
    assert client.delete("/casa/inserimenti/bevuta-1", headers=bruno).status_code == 204
    assert client.get("/casa/inserimenti", params={"dal": "2025-12-01", "al": "2025-12-01"},
                      headers=sessione).json() == []


def test_letture_della_casa_separate(client):
    sessione, programma = casa_con_token(client)
    client.put("/casa/personalizzazione", json=PERSONALIZZAZIONE, headers=sessione)
    con_foto = caduta("c1")
    con_foto["foto_prova"] = "/9j/4AAQ"
    client.post("/programma-casa/eventi", json=[con_foto], headers=programma)
    assert client.get("/casa/periodo", headers=sessione).json() == {"dal": "2025-12-01", "al": "2025-12-01"}
    eventi = client.get("/casa/eventi", params={"dal": "2025-12-01", "al": "2025-12-01"}, headers=sessione).json()
    assert len(eventi) == 1
    assert eventi[0]["ha_foto"] is True
    foto = client.get("/casa/eventi/c1/foto", headers=sessione)
    assert foto.status_code == 200
    avvisi = client.get("/casa/avvisi", params={"data": "2025-12-01"}, headers=sessione).json()
    assert avvisi[0]["tipo"] == "caduta"
    report = client.get("/casa/report/giornaliero", params={"data": "2025-12-01"}, headers=sessione)
    assert report.json()["cadute"] == 1
    assert client.get("/casa/report/settimanale", params={"dal": "2025-12-01"}, headers=sessione).status_code == 200
    assert client.get("/casa/report/mensile", params={"mese": "2025-12"}, headers=sessione).status_code == 200

    # un'altra famiglia non vede niente di Anna, nemmeno la foto chiedendola per id
    carla = registra(client, "carla@esempio.it", "Carla")
    client.post("/casa", headers=carla)
    assert client.get("/casa/periodo", headers=carla).json() == {"dal": None, "al": None}
    assert client.get("/casa/eventi/c1/foto", headers=carla).status_code == 404
    # e nemmeno la casa demo
    assert client.get("/demo/eventi").json() == []
    assert client.get("/demo/eventi/c1/foto").status_code == 404
