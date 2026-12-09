"""Test della modalità prova (Marco, 08/12): fotogrammi tenuti, registri, niente password in prova.json, e
casa.rivedi che sugli stessi fotogrammi rifà gli stessi eventi del vivo."""

import datetime
import json
import time

import numpy as np
import pytest

from contratti.configurazione import ConfigurazioneCasa

from casa import diagnostica, sorgenti
from casa.percezione import Osservazione
from casa.principale import (CambioPosa, Specialisti, chiudi_gli_analizzatori, elabora, lascia_i_fotogrammi,
                             prepara_telecamere)
from casa.registro import RegistroLocale
from casa.rivedi import eventi_per_tipo, rivedi
from test_casa_caduta import A_TERRA, IN_PIEDI
from test_casa_sorgenti import AperturaFinta, CatturaFinta, attese_brevi  # noqa: F401 (fixture)
from test_casa_standby import GIORNO

SORGENTE_CON_PASSWORD = "rtsp://utente:segretissima@telecamera-finta:554/stream1"


class PercezioneDellaCaduta:
    """In piedi fino a 0,8 s, poi a terra (tracker finto: sempre la persona 1)."""

    def nuovo_tracker(self):
        return None

    def osserva(self, immagine, tracker, con_oggetti, telecamera_id, stanza, ora) -> Osservazione:
        secondi = (ora - GIORNO).total_seconds()
        persona = IN_PIEDI
        if secondi >= 0.8:
            persona = A_TERRA
        immagine_piccola = np.zeros((200, 200, 3), np.uint8)
        return Osservazione(telecamera_id, stanza, ora, immagine_piccola, [persona], [])


class FineQuandoCade:
    """Al posto di Ricarica: quando la telecamera finta ha dato tutti i suoi fotogrammi le impostazioni "cambiano" e
    applica chiude il giro (analizzatori chiusi, sorgente finita), così il ciclo dal vivo finisce."""

    def __init__(self, telecamere: list):
        self.telecamere = telecamere

    def cambiate(self) -> bool:
        sorgente = self.telecamere[0].sorgente
        return sorgente.persa and sorgente.prossimi_secondi() is None

    def secondi_del_cambio(self) -> float:
        return 0.0

    def applica(self, telecamere: list, percezione, cambio, registro, backend) -> list:
        chiudi_gli_analizzatori(telecamere, registro, backend)
        for telecamera in telecamere:
            telecamera.sorgente.ferma()
            telecamera.sorgente.finita = True
        return list(telecamere)


def configurazione() -> ConfigurazioneCasa:
    return ConfigurazioneCasa.model_validate({
        "telecamere": [{"id": "soggiorno", "nome": "Living room", "stanza": "living room",
                        "sorgente": SORGENTE_CON_PASSWORD, "analizzatori": ["caduta"]}],
        "personalizzazione": {"anziano": {"nome": "Anna"}}, "cartella_foto_farmaci": "data/foto_farmaci"})


@pytest.fixture
def giro_in_prova(monkeypatch, attese_brevi, tmp_path):  # noqa: F811
    """Un giro dal vivo in modalità prova: 3,5 s di telecamera finta a 50 al secondo, una caduta a 0,8 s."""
    catture = [CatturaFinta(0, 175, passo_ms=20, gruppo=5), CatturaFinta(0, 0, aperta=False)]
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta(catture).apri)
    monkeypatch.setattr(sorgenti, "CARTELLA_FOTOGRAMMI", tmp_path / "fotogrammi")
    monkeypatch.setattr(diagnostica, "GB_LIBERI_PER_TENERE", 0)
    cartella = tmp_path / "prova" / "giro"
    diagnostica.diario = diagnostica.Diario(cartella, True)
    configurazione_dal_vivo = configurazione()
    descrizione = diagnostica.descrizione_della_prova(configurazione_dal_vivo, GIORNO, "s", False, 10, True)
    diagnostica.diario.scrivi_prova(descrizione)
    telecamere = prepara_telecamere(configurazione_dal_vivo, 10, Specialisti(), True, time.monotonic())
    registro = RegistroLocale(str(tmp_path / "registro.sqlite3"))
    try:
        elabora(telecamere, PercezioneDellaCaduta(), registro, None, GIORNO, FineQuandoCade(telecamere),
                CambioPosa("s", False, {"s": None}))
    finally:
        lascia_i_fotogrammi(telecamere)
        registro.chiudi()
        diagnostica.diario.chiudi()
        diagnostica.diario = None
    return cartella


def leggi_righe(percorso) -> list:
    righe = []
    with open(percorso, encoding="utf-8") as file:
        for riga in file:
            righe.append(json.loads(riga))
    return righe


def test_la_prova_tiene_fotogrammi_e_registri(giro_in_prova, tmp_path):
    cartella = giro_in_prova
    # i fotogrammi sono stati spostati nella prova, nessuno resta nel buffer
    tenuti = sorted((cartella / "fotogrammi" / "soggiorno").glob("*.jpg"))
    assert len(tenuti) >= 30
    assert list((tmp_path / "fotogrammi" / "soggiorno").iterdir()) == []
    righe = leggi_righe(cartella / "fotogrammi.jsonl")
    presi = []
    for riga in righe:
        if riga["modo"] != "reanalysis":
            presi.append(riga["file"])
    # una riga per ogni fotogramma preso dalla coda, in ordine
    assert presi == [percorso.name for percorso in tenuti]
    modi = set()
    for riga in righe:
        modi.add(riga["modo"])
    assert "normal" in modi and "skipped" in modi
    analizzata = None
    for riga in righe:
        if riga["modo"] == "normal":
            analizzata = riga
    assert analizzata["posa"] == "s"
    assert "totale_ms" in analizzata["ms"]
    assert analizzata["persone"][0]["id"] == 1
    assert "AnalizzatoreCaduta" in analizzata["analizzatori"]
    # la caduta con la sua foto
    eventi = leggi_righe(cartella / "eventi.jsonl")
    assert eventi[0]["tipo"] == "caduta"
    assert "foto_prova" not in eventi[0]
    assert (cartella / "eventi" / (eventi[0]["id"] + ".jpg")).exists()
    assert "never use it to choose thresholds" in (cartella / "README.txt").read_text()


def test_niente_password_in_prova_json(giro_in_prova):
    testo = (giro_in_prova / "prova.json").read_text()
    assert "segretissima" not in testo
    assert "utente" not in testo
    assert json.loads(testo)["telecamere"][0]["sorgente"] == "rtsp://telecamera-finta:554/stream1"
    assert diagnostica.senza_credenziali("rtsp://192.168.1.5:554/stream1") == "rtsp://192.168.1.5:554/stream1"
    assert diagnostica.senza_credenziali("0") == "0"


def test_rivedi_rifa_gli_stessi_eventi(giro_in_prova):
    cartella = giro_in_prova
    uscita = rivedi(cartella, "registrata", PercezioneDellaCaduta(), Specialisti())
    dal_vivo = leggi_righe(cartella / "eventi.jsonl")
    rivisti = leggi_righe(uscita / "eventi.jsonl")
    assert len(dal_vivo) > 0
    assert len(rivisti) == len(dal_vivo)
    for indice in range(len(dal_vivo)):
        assert rivisti[indice]["tipo"] == dal_vivo[indice]["tipo"]
        assert rivisti[indice]["inizio"] == dal_vivo[indice]["inizio"]
        assert rivisti[indice]["fine"] == dal_vivo[indice]["fine"]
    assert eventi_per_tipo(uscita / "eventi.jsonl") == eventi_per_tipo(cartella / "eventi.jsonl")
    # i fotogrammi della prova restano dove sono
    assert len(list((cartella / "fotogrammi" / "soggiorno").glob("*.jpg"))) >= 30


def test_diagnostica_senza_fotogrammi(tmp_path):
    diario = diagnostica.Diario(tmp_path / "diagnostica", False)
    fotogramma = tmp_path / "00000001_100.jpg"
    fotogramma.write_bytes(b"jpeg")
    diagnostica.diario = diario
    try:
        diagnostica.lascia_fotogramma(fotogramma)
    finally:
        diario.chiudi()
        diagnostica.diario = None
    assert not fotogramma.exists()
    assert not (tmp_path / "diagnostica" / "fotogrammi").exists()


def test_la_prova_smette_di_tenere_i_fotogrammi_con_poco_spazio(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(diagnostica, "GB_LIBERI_PER_TENERE", 10 ** 9)
    diario = diagnostica.Diario(tmp_path / "prova", True)
    fotogrammi = []
    for numero in range(3):
        fotogramma = tmp_path / (str(numero) + "_0.jpg")
        fotogramma.write_bytes(b"jpeg")
        fotogrammi.append(fotogramma)
    diagnostica.diario = diario
    try:
        for fotogramma in fotogrammi:
            diagnostica.lascia_fotogramma(fotogramma)
    finally:
        diario.chiudi()
        diagnostica.diario = None
    for fotogramma in fotogrammi:
        assert not fotogramma.exists()
    assert capsys.readouterr().out.count("stops keeping the video") == 1


def test_riassunto_dello_stato_piccolo():
    stato = {"ora": datetime.datetime(2026, 12, 9, 10, 0), "immagine": np.zeros((100, 100, 3), np.uint8),
             "box": np.array([1.26, 2.0, 3.0, 4.0], np.float32), "probabilita": [np.float32(0.91234)] * 20}
    riassunto = diagnostica.riassunto(stato)
    assert riassunto["ora"] == "2026-12-09T10:00:00"
    assert riassunto["immagine"] is None
    assert riassunto["box"] == [1.3, 2.0, 3.0, 4.0]
    assert len(riassunto["probabilita"]) == 10
    assert riassunto["probabilita"][0] == pytest.approx(0.912)
