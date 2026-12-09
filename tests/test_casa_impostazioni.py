"""Test della casa di un cliente (Marco, 06/12): impostazioni e foto dei farmaci scaricate dal server, ripartenza
quando la famiglia le cambia, zone in un file a parte. Server e percezione sono finti."""

import argparse
import json
import socket

import pytest

import casa.impostazioni
import casa.principale
from contratti.configurazione import ConfigurazioneCasa, Personalizzazione, Zona

from casa.configurazione import aggiungi_zone, leggi_zone, salva_zone
from casa.impostazioni import ControlloImpostazioni, aspetta_personalizzazione, scarica_foto_farmaci
from casa.invio import Risposta
from casa.percezione import Osservazione
from casa.principale import esegui, main
from test_casa_sorgenti import scrivi_video

PERSONALIZZAZIONE = {
    "anziano": {"nome": "Rosa"},
    "farmaci": [{"id": "f1", "nome": "Donepezil", "dose": "1 tablet", "orari": ["08:00"],
                 "foto_ids": ["foto-1", "foto-2"]}],
}
JPEG = b"\xff\xd8\xff\xe0finto jpeg"


def come_json(personalizzazione: dict) -> bytes:
    return json.dumps(personalizzazione).encode()


class ServerFinto:
    """Al posto di Backend: per ogni percorso una lista di risposte (codice, contenuto) date una dopo l'altra;
    l'ultima si ripete."""

    def __init__(self, risposte: dict):
        self.risposte = risposte
        self.chiesti = []
        self.eventi = []

    def scarica(self, percorso: str) -> tuple[int, bytes]:
        self.chiesti.append(percorso)
        if percorso not in self.risposte:
            return 404, b""
        lista = self.risposte[percorso]
        if len(lista) > 1:
            return lista.pop(0)
        return lista[0]

    def invia_eventi(self, eventi: list) -> Risposta:
        self.eventi.extend(eventi)
        return Risposta("ok", {"ricevuti": len(eventi), "nuovi": len(eventi)})

    def invia_personalizzazione(self, personalizzazione: Personalizzazione) -> bool:
        raise AssertionError("la casa di un cliente non manda le impostazioni: le scarica")


class PercezioneVuota:
    """Nessuna persona: basta per far girare il programma senza pesi."""

    def __init__(self, posa: str, rilevatore: str | None):
        pass

    def nuovo_tracker(self):
        return None

    def osserva(self, immagine, tracker, con_oggetti, telecamera_id, stanza, ora) -> Osservazione:
        return Osservazione(telecamera_id, stanza, ora, immagine, [], [])


def niente_attesa(secondi: float) -> None:
    pass


def test_aspetta_finche_le_impostazioni_ci_sono(monkeypatch):
    monkeypatch.setattr(casa.impostazioni.time, "sleep", niente_attesa)
    server = ServerFinto({"/programma-casa/personalizzazione": [(0, b""), (404, b""),
                                                                (200, come_json(PERSONALIZZAZIONE))]})
    personalizzazione = aspetta_personalizzazione(server)
    assert personalizzazione.anziano.nome == "Rosa"
    assert len(server.chiesti) == 3


def test_foto_dei_farmaci_scaricate_una_volta(tmp_path):
    server = ServerFinto({"/programma-casa/foto-farmaci/foto-1": [(200, JPEG)]})
    personalizzazione = Personalizzazione.model_validate(PERSONALIZZAZIONE)
    scarica_foto_farmaci(server, personalizzazione, str(tmp_path / "foto"))
    assert (tmp_path / "foto" / "foto-1.jpg").read_bytes() == JPEG
    # foto-2 non c'è sul server: niente file, il farmaco si riconosce dal gesto
    assert not (tmp_path / "foto" / "foto-2.jpg").exists()
    scarica_foto_farmaci(server, personalizzazione, str(tmp_path / "foto"))
    assert server.chiesti.count("/programma-casa/foto-farmaci/foto-1") == 1


def test_controllo_solo_su_quello_che_usa_il_programma(monkeypatch):
    monkeypatch.setattr(casa.impostazioni, "SECONDI_TRA_CONTROLLI", 0)
    attuale = Personalizzazione.model_validate(PERSONALIZZAZIONE)
    # la pausa dell'allarme uscita e il nome li usa solo il server o la web app: non si riparte
    in_pausa = dict(PERSONALIZZAZIONE)
    in_pausa["anziano"] = {"nome": "Rosa Bianchi"}
    in_pausa["regole"] = {"pausa_fino_a": "2026-12-06T20:00:00+01:00", "allarme_uscita_attivo": False}
    altro_orario = dict(PERSONALIZZAZIONE)
    altro_orario["regole"] = {"orari_notte": {"dalle": "21:00", "alle": "07:00"}}
    server = ServerFinto({"/programma-casa/personalizzazione": [(0, b""), (200, come_json(in_pausa)),
                                                                (200, come_json(altro_orario))]})
    controllo = ControlloImpostazioni(server, attuale)
    assert not controllo.cambiate()   # server che non risponde
    assert not controllo.cambiate()   # pausa e nome
    assert controllo.cambiate()       # orari della notte


def test_controllo_ogni_cinque_minuti():
    server = ServerFinto({})
    controllo = ControlloImpostazioni(server, Personalizzazione.model_validate(PERSONALIZZAZIONE))
    assert not controllo.cambiate()
    assert server.chiesti == []


def test_zone_in_un_file_a_parte(tmp_path):
    configurazione = ConfigurazioneCasa.model_validate({"telecamere": [
        {"id": "cucina", "nome": "Kitchen", "stanza": "kitchen", "sorgente": "0", "analizzatori": ["farmaco"]},
        {"id": "ingresso", "nome": "Hall", "stanza": "hall", "sorgente": "1", "analizzatori": ["uscita"]},
    ]})
    percorso = str(tmp_path / "zone.json")
    # senza file non cambia niente
    aggiungi_zone(configurazione, percorso)
    assert configurazione.telecamere[0].zone == []
    portapillole = Zona(id="portapillole-1", tipo="portapillole", punti=[[0, 0], [0.5, 0], [0.5, 0.5]])
    salva_zone(percorso, {"cucina": [portapillole]})
    assert leggi_zone(percorso) == {"cucina": [portapillole]}
    aggiungi_zone(configurazione, percorso)
    assert configurazione.telecamere[0].zone == [portapillole]
    assert configurazione.telecamere[1].zone == []


def configurazione_cliente(cartella) -> str:
    """configurazione.json come lo salva la pagina per collegare le telecamere: solo le telecamere."""
    scrivi_video(cartella / "camera.mp4", 60 * 5, 5)
    dati = {"telecamere": [{"id": "cucina", "nome": "Kitchen", "stanza": "kitchen",
                            "sorgente": str(cartella / "camera.mp4"), "analizzatori": ["caduta"]}]}
    percorso = cartella / "configurazione.json"
    percorso.write_text(json.dumps(dati))
    return str(percorso)


def scelte_di_prova(cartella, configurazione: str) -> argparse.Namespace:
    # le stesse opzioni di main, senza leggere la riga di comando
    return argparse.Namespace(configurazione=configurazione, ora_inizio="2026-12-06T10:00:00+01:00", fps=5,
                              registro=str(cartella / "registro.sqlite3"), env=str(cartella / "sage.env"),
                              posa="auto", senza_risparmio=True, zone=str(cartella / "zone.json"),
                              prova=False, diagnostica=False)


def test_casa_del_cliente_cambia_le_impostazioni_senza_ripartire(tmp_path, monkeypatch, capsys):
    # coordinatore, 09/12: impostazioni nuove mentre gira, senza riavvio (un file video non ha arretrato: valgono
    # dal fotogramma dopo) e il video va avanti fino alla fine
    monkeypatch.setattr(casa.principale, "Percezione", PercezioneVuota)
    monkeypatch.setattr(casa.impostazioni, "SECONDI_TRA_CONTROLLI", 0)
    cambiata = dict(PERSONALIZZAZIONE)
    cambiata["farmaci"] = []
    server = ServerFinto({"/programma-casa/personalizzazione": [(200, come_json(PERSONALIZZAZIONE)),
                                                                (200, come_json(cambiata))]})
    scelte = scelte_di_prova(tmp_path, configurazione_cliente(tmp_path))
    assert esegui(scelte, server) is None
    uscita = capsys.readouterr().out
    assert "uses the new ones from the moment they were saved" in uscita
    assert uscita.count("New settings in use.") == 1
    assert "restarts" not in uscita


def test_casa_del_cliente_senza_sage_env(tmp_path, monkeypatch):
    # una porta libera per la pagina: la 48731 può essere presa da un SAGE Home vero acceso su questo PC
    presa = socket.socket()
    presa.bind(("127.0.0.1", 0))
    monkeypatch.setattr(casa.principale, "PORTA_PAGINA", presa.getsockname()[1])
    presa.close()
    monkeypatch.delenv("INDIRIZZO_BACKEND", raising=False)
    monkeypatch.delenv("TOKEN_CASA", raising=False)
    configurazione = configurazione_cliente(tmp_path)
    with pytest.raises(SystemExit, match="sage.env"):
        main(["--configurazione", configurazione, "--env", str(tmp_path / "manca.env")])
