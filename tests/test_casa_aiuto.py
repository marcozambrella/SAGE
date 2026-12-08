"""Test di quello che rende SAGE Home facile per la famiglia (casa/aiuto.py e i messaggi, Marco 07/12): chiave presa
dalla cartella Download, un solo SAGE Home, errori spiegati, messaggi sul server scritti una volta sola, ripartenza
quando la pagina salva le telecamere."""

import os
import sys
import time

import pytest

import casa.aiuto
import casa.impostazioni
from casa.aiuto import esegui_con_aiuto, tieni_sveglio, trova_chiave, un_solo_sage
from casa.impostazioni import ControlloImpostazioni
from casa.invio import Backend
from contratti.configurazione import Personalizzazione

CHIAVE = "INDIRIZZO_BACKEND=https://sage.example\nTOKEN_CASA=prova\n"


def scrivi(percorso, testo: str, secondi_fa: float) -> None:
    percorso.write_text(testo, encoding="utf-8")
    ora = time.time() - secondi_fa
    os.utime(percorso, (ora, ora))


@pytest.fixture
def download(tmp_path, monkeypatch):
    # la cartella personale del test è tmp_path: Download è tmp_path/Downloads
    monkeypatch.setenv("HOME", str(tmp_path))
    cartella = tmp_path / "Downloads"
    cartella.mkdir()
    return cartella


def test_chiave_presa_da_download(tmp_path, download, capsys):
    casa_sage = tmp_path / "sage-home"
    casa_sage.mkdir()
    scrivi(download / "sage (1).env", CHIAVE.replace("prova", "nuova"), 10)
    scrivi(download / "sage.env", CHIAVE, 100)
    # un file che si chiama come la chiave ma non lo è
    scrivi(download / "sage.env.txt", "altro", 1)
    trova_chiave(str(casa_sage / "sage.env"))
    assert "TOKEN_CASA=nuova" in (casa_sage / "sage.env").read_text()
    assert "Found your home's key" in capsys.readouterr().out


def test_chiave_nella_cartella_download_tradotta_di_linux(tmp_path, monkeypatch):
    # su Linux in italiano la cartella è ~/Scaricati (scritta in ~/.config/user-dirs.dirs)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "linux")
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config" / "user-dirs.dirs").write_text('XDG_DOWNLOAD_DIR="$HOME/Scaricati"\n', encoding="utf-8")
    (tmp_path / "Scaricati").mkdir()
    scrivi(tmp_path / "Scaricati" / "sage.env", CHIAVE, 10)
    casa_sage = tmp_path / "sage-home"
    casa_sage.mkdir()
    trova_chiave(str(casa_sage / "sage.env"))
    assert "TOKEN_CASA=prova" in (casa_sage / "sage.env").read_text()


def test_chiave_nella_cartella_piu_nuova_resta(tmp_path, download):
    scrivi(tmp_path / "sage.env", CHIAVE.replace("prova", "attuale"), 10)
    scrivi(download / "sage.env", CHIAVE, 1000)
    trova_chiave(str(tmp_path / "sage.env"))
    assert "TOKEN_CASA=attuale" in (tmp_path / "sage.env").read_text()


def test_linux_tenuto_sveglio_finche_sage_gira(monkeypatch):
    # su Linux il blocco della sospensione dura quanto il processo di SAGE Home (tail --pid)
    lanciati = []

    def finto_popen(comando, **opzioni):
        lanciati.append(comando)

    def trova_programma(nome):
        return "/usr/bin/" + nome

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(casa.aiuto.shutil, "which", trova_programma)
    monkeypatch.setattr(casa.aiuto.subprocess, "Popen", finto_popen)
    tieni_sveglio()
    assert lanciati[0][0] == "systemd-inhibit"
    assert "--what=sleep" in lanciati[0]
    assert "--pid=" + str(os.getpid()) in lanciati[0]


def test_un_solo_sage():
    prima = un_solo_sage()
    assert prima is not None
    assert un_solo_sage() is None
    prima.close()
    seconda = un_solo_sage()
    assert seconda is not None
    seconda.close()


def test_errore_inatteso_spiegato_e_salvato(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)

    def si_rompe():
        raise ValueError("dettaglio tecnico")

    with pytest.raises(SystemExit):
        esegui_con_aiuto(si_rompe)
    uscita = capsys.readouterr().out
    assert "Something went wrong" in uscita
    assert "dettaglio tecnico" not in uscita
    assert "dettaglio tecnico" in (tmp_path / "sage-home-errors.txt").read_text()


def test_ctrl_c_senza_traceback(capsys):
    def interrotto():
        raise KeyboardInterrupt

    esegui_con_aiuto(interrotto)
    assert "SAGE Home stopped." in capsys.readouterr().out


def test_server_che_non_risponde_si_dice_una_volta(capsys):
    # niente in ascolto sulla porta 9: rete "assente"
    backend = Backend("http://127.0.0.1:9", "token")
    assert backend.scarica("/programma-casa/personalizzazione")[0] == 0
    assert backend.richiesta("POST", "/programma-casa/eventi", b"[]").esito == "da_ritentare"
    uscita = capsys.readouterr().out
    assert uscita.count("No connection to the SAGE server") == 1
    assert "127.0.0.1" not in uscita
    backend.risponde()
    assert "Connected to the SAGE server again." in capsys.readouterr().out


def test_riparte_quando_la_pagina_salva_le_telecamere(tmp_path, monkeypatch):
    monkeypatch.setattr(casa.impostazioni, "SECONDI_TRA_CONTROLLI_FILE", 0)
    configurazione = tmp_path / "configurazione.json"
    zone = tmp_path / "zone.json"
    scrivi(configurazione, "{}", 100)
    personalizzazione = Personalizzazione.model_validate({"anziano": {"nome": "Rosa"}})
    controllo = ControlloImpostazioni(Backend("http://127.0.0.1:9", "token"), personalizzazione,
                                      [str(configurazione), str(zone)])
    assert not controllo.cambiate()
    # la pagina salva zone.json (che prima non c'era)
    zone.write_text("{}", encoding="utf-8")
    assert controllo.cambiate()
