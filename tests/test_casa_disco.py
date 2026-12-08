"""Test dei fotogrammi su disco (Marco, 08/12: "la telecamera salva i fotogrammi su disco e i modelli li analizzano in
ordine, senza perderne nessuno"): telecamera dal vivo finta con il PTS e analisi lenta apposta; telecamere analizzate
in ordine di tempo."""

import datetime
import time

import numpy as np
import pytest

from contratti.configurazione import ConfigurazioneCasa

from casa import principale, sorgenti
from casa.percezione import Osservazione
from casa.principale import (FOTOGRAMMI_IN_MEMORIA, Specialisti, Telecamera, elabora, lascia_i_fotogrammi,
                             nuovo_fotogramma, prepara_telecamere, prossima_telecamera)
from casa.registro import RegistroLocale
from casa.segni import RilevatoreSegni
from casa.sorgenti import Fotogramma
from test_casa_sorgenti import AperturaFinta, CatturaFinta, attese_brevi  # noqa: F401 (fixture)
from test_casa_standby import GIORNO, SOGGIORNO


class PercezioneLenta:
    """Nessuna persona; ogni analisi dura `secondi_per_fotogramma` e si ricorda (telecamera, secondi)."""

    def __init__(self, inizio: datetime.datetime, secondi_per_fotogramma: float):
        self.inizio = inizio
        self.secondi_per_fotogramma = secondi_per_fotogramma
        self.analizzati = []

    def nuovo_tracker(self):
        return None

    def osserva(self, immagine, tracker, con_oggetti, telecamera_id, stanza, ora) -> Osservazione:
        time.sleep(self.secondi_per_fotogramma)
        self.analizzati.append((telecamera_id, round((ora - self.inizio).total_seconds(), 3)))
        return Osservazione(telecamera_id, stanza, ora, immagine, [], [])


def configurazione_dal_vivo() -> ConfigurazioneCasa:
    return ConfigurazioneCasa.model_validate({
        "telecamere": [{"id": "soggiorno", "nome": "Living room", "stanza": "living room",
                        "sorgente": "rtsp://telecamera-finta/stream1", "analizzatori": ["caduta"]}],
        "personalizzazione": {"anziano": {"nome": "Anna"}}, "cartella_foto_farmaci": "data/foto_farmaci"})


def test_analisi_lenta_non_perde_fotogrammi_e_cancella_i_file(monkeypatch, attese_brevi, tmp_path):  # noqa: F811
    # 2 s di video a 100 al secondo (arrivati a gruppi di 10): se ne salvano 20, a 0,1 s secondo il PTS. L'analisi
    # di un fotogramma dura 0,3 s, più del doppio del ritmo: resta indietro ma li prende tutti, in ordine
    catture = [CatturaFinta(0, 200, passo_ms=10, gruppo=10), CatturaFinta(0, 0, aperta=False)]
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta(catture).apri)
    cartella = tmp_path / "fotogrammi"
    monkeypatch.setattr(sorgenti, "CARTELLA_FOTOGRAMMI", cartella)
    telecamere = prepara_telecamere(configurazione_dal_vivo(), 10, Specialisti(), False)
    telecamera = telecamere[0]
    percezione = PercezioneLenta(GIORNO, 0.3)
    registro = RegistroLocale(str(tmp_path / "registro.sqlite3"))
    secondi_letti = []
    massimo_in_attesa = 0
    scadenza = time.monotonic() + 20
    while len(secondi_letti) < 20 and time.monotonic() < scadenza:
        scelta = prossima_telecamera(telecamere, registro, None)
        if scelta is None:
            time.sleep(0.01)
            continue
        massimo_in_attesa = max(massimo_in_attesa, len(scelta.sorgente.in_attesa))
        fotogramma = scelta.sorgente.leggi()
        secondi_letti.append(fotogramma.secondi)
        nuovo_fotogramma(scelta, fotogramma, percezione, GIORNO, registro, None)
        # su disco solo i fotogrammi in memoria e quelli che aspettano
        file_su_disco = len(list((cartella / "soggiorno").iterdir()))
        assert file_su_disco == len(telecamera.letti) + len(telecamera.sorgente.in_attesa)
    assert len(secondi_letti) == 20
    assert massimo_in_attesa >= 5      # l'analisi è rimasta indietro
    assert telecamera.letti_finora == 20
    for indice in range(1, 20):
        assert secondi_letti[indice] - secondi_letti[indice - 1] == pytest.approx(0.1, abs=0.0015)
    # analizzati 5 al secondo sull'ora di cattura: uno su due
    analizzati = []
    for telecamera_id, secondi in percezione.analizzati:
        analizzati.append(secondi)
    assert len(analizzati) == 10
    for indice in range(1, 10):
        assert analizzati[indice] - analizzati[indice - 1] == pytest.approx(0.2, abs=0.002)
    assert len(telecamera.letti) == FOTOGRAMMI_IN_MEMORIA
    # fine del giro: niente resta sul disco
    telecamera.sorgente.ferma()
    lascia_i_fotogrammi(telecamere)
    registro.chiudi()
    assert list((cartella / "soggiorno").iterdir()) == []


class SorgenteScritta:
    """Sorgente finta con i fotogrammi già pronti a questi secondi, poi finita."""

    def __init__(self, secondi: list):
        self.fotogrammi = []
        for valore in secondi:
            self.fotogrammi.append(Fotogramma(np.zeros((48, 64, 3), np.uint8), valore))
        self.finita = False

    def prossimi_secondi(self) -> float | None:
        if len(self.fotogrammi) == 0:
            self.finita = True
            return None
        return self.fotogrammi[0].secondi

    def leggi(self) -> Fotogramma:
        return self.fotogrammi.pop(0)

    def ferma(self) -> None:
        return


def telecamera_scritta(telecamera_id: str, secondi: list) -> Telecamera:
    return Telecamera(telecamera_id, "living room", SorgenteScritta(secondi), [], False,
                      RilevatoreSegni(SOGGIORNO, None))


def test_telecamere_analizzate_in_ordine_di_tempo(tmp_path):
    # la cucina ha già pronti molti fotogrammi, l'ingresso pochi: si analizza sempre il più vecchio dei due
    cucina = telecamera_scritta("cucina", [0.0, 0.4, 0.8, 1.2, 1.6, 2.0])
    ingresso = telecamera_scritta("ingresso", [0.2, 1.0, 1.8])
    percezione = PercezioneLenta(GIORNO, 0.0)
    registro = RegistroLocale(str(tmp_path / "registro.sqlite3"))
    elabora([cucina, ingresso], percezione, registro, None, GIORNO)
    registro.chiudi()
    assert percezione.analizzati == [("cucina", 0.0), ("ingresso", 0.2), ("cucina", 0.4), ("cucina", 0.8),
                                     ("ingresso", 1.0), ("cucina", 1.2), ("cucina", 1.6), ("ingresso", 1.8),
                                     ("cucina", 2.0)]


class SorgenteViva(SorgenteScritta):
    """Come una telecamera dal vivo: i fotogrammi hanno un file (finto: l'immagine è già in memoria), finiti quelli
    pronti non è finita ma aspetta; ricorda se è stata fermata."""

    def __init__(self, secondi: list):
        super().__init__(secondi)
        for fotogramma in self.fotogrammi:
            fotogramma.percorso = "finto_" + str(fotogramma.secondi) + ".jpg"
        self.fermata = False

    def prossimi_secondi(self) -> float | None:
        if len(self.fotogrammi) == 0:
            return None
        return self.fotogrammi[0].secondi

    def lascia(self, fotogramma: Fotogramma) -> None:
        return

    def ferma(self) -> None:
        self.fermata = True


class AnalizzatoreCheRicorda:
    """Ricorda le ore viste e se fine() è stata chiamata."""

    usa_oggetti = False

    def __init__(self):
        self.visti = []
        self.chiuso = False

    def elabora(self, osservazione) -> list:
        self.visti.append(osservazione.ora)
        return []

    def in_corso(self) -> bool:
        return True

    def fine(self) -> list:
        self.chiuso = True
        return []


class ControlloCambiato:
    """Al posto di ControlloImpostazioni: le impostazioni cambiano alla prima domanda."""

    def __init__(self):
        self.domande = 0

    def cambiate(self) -> bool:
        self.domande = self.domande + 1
        return True


def test_riavvio_finisce_la_coda_e_chiude_gli_analizzatori(tmp_path, capsys):
    analizzatore = AnalizzatoreCheRicorda()
    telecamera = Telecamera("cucina", "kitchen", SorgenteViva([0.0, 0.2, 0.4, 0.6, 0.8]), [analizzatore], False,
                            RilevatoreSegni(SOGGIORNO, None))
    registro = RegistroLocale(str(tmp_path / "registro.sqlite3"))
    controllo = ControlloCambiato()
    assert elabora([telecamera], PercezioneLenta(GIORNO, 0.0), registro, None, GIORNO, controllo)
    registro.chiudi()
    # le impostazioni sono cambiate al primo fotogramma, ma si analizzano tutti quelli in coda
    assert len(analizzatore.visti) == 5
    assert controllo.domande == 1
    assert telecamera.sorgente.fermata
    assert analizzatore.chiuso
    assert "restarts with the new ones as soon as it has caught up" in capsys.readouterr().out


def test_riavvio_non_aspetta_piu_del_massimo(tmp_path, monkeypatch):
    monkeypatch.setattr(principale, "SECONDI_MASSIMI_PER_FINIRE", 0.0)
    analizzatore = AnalizzatoreCheRicorda()
    telecamera = Telecamera("cucina", "kitchen", SorgenteViva([0.0, 0.2, 0.4]), [analizzatore], False,
                            RilevatoreSegni(SOGGIORNO, None))
    registro = RegistroLocale(str(tmp_path / "registro.sqlite3"))
    assert elabora([telecamera], PercezioneLenta(GIORNO, 0.0), registro, None, GIORNO, ControlloCambiato())
    registro.chiudi()
    assert len(analizzatore.visti) == 1
    assert telecamera.sorgente.fermata
    assert analizzatore.chiuso
