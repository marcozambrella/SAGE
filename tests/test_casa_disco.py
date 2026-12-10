"""Test dei fotogrammi su disco (Marco, 08/12: "la telecamera salva i fotogrammi su disco e i modelli li analizzano in
ordine, senza perderne nessuno"): telecamera dal vivo finta con il PTS e analisi lenta apposta; telecamere analizzate
in ordine di tempo."""

import argparse
import datetime
import json
import time

import numpy as np
import pytest

from contratti.configurazione import ConfigurazioneCasa, Personalizzazione

from casa import diagnostica, sorgenti
from casa.configurazione import aggiungi_zone, leggi_configurazione
from casa.impostazioni import ControlloImpostazioni
from casa.percezione import Osservazione
from casa.principale import (FOTOGRAMMI_IN_MEMORIA, Ricarica, Specialisti, Telecamera, chiudi_gli_analizzatori,
                             elabora, lascia_i_fotogrammi, nuovo_fotogramma, prepara_telecamere, prossima_telecamera)
from casa.registro import RegistroLocale
from casa.segni import RilevatoreSegni
from casa.sorgenti import Fotogramma
from test_casa_sorgenti import (AperturaFinta, CatturaFinta, OrologioFinto, aspetta_che_cada,  # noqa: F401
                                attese_brevi)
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
    # resta indietro di tutto il video (la cattura finisce prima che cominci, con l'orologio finto: il test non
    # dipende da quanto è veloce il PC) ma li prende tutti, in ordine
    orologio = OrologioFinto()
    monkeypatch.setattr(sorgenti, "time", orologio)
    catture = [CatturaFinta(0, 200, passo_ms=10, gruppo=10, orologio=orologio), CatturaFinta(0, 0, aperta=False)]
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta(catture).apri)
    cartella = tmp_path / "fotogrammi"
    monkeypatch.setattr(sorgenti, "CARTELLA_FOTOGRAMMI", cartella)
    telecamere = prepara_telecamere(configurazione_dal_vivo(), 10, Specialisti(), False, orologio.monotonic())
    telecamera = telecamere[0]
    aspetta_che_cada(telecamera.sorgente)
    percezione = PercezioneLenta(GIORNO, 0.0)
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
    """Come una telecamera dal vivo: i fotogrammi hanno un file (finto: l'immagine è già in memoria); ricorda se è
    stata fermata. Finiti i fotogrammi pronti finisce, così il giro del test si chiude."""

    def __init__(self, secondi: list):
        super().__init__(secondi)
        for fotogramma in self.fotogrammi:
            fotogramma.percorso = "finto_" + str(fotogramma.secondi) + ".jpg"
        self.fermata = False

    def lascia(self, fotogramma: Fotogramma) -> None:
        return

    def ferma(self) -> None:
        self.fermata = True


class AnalizzatoreCheRicorda:
    """Ricorda i secondi visti (dall'inizio del giorno di prova) e se fine() è stata chiamata."""

    usa_oggetti = False

    def __init__(self):
        self.visti = []
        self.chiuso = False

    def elabora(self, osservazione) -> list:
        self.visti.append(round((osservazione.ora - GIORNO).total_seconds(), 3))
        return []

    def in_corso(self) -> bool:
        return True

    def fine(self) -> list:
        self.chiuso = True
        return []


class RicaricaFinta:
    """Al posto di Ricarica: le impostazioni cambiano alla prima domanda, con il cambio al secondo `secondi`; applica
    chiude gli analizzatori e dà la stessa telecamera con un analizzatore nuovo."""

    def __init__(self, secondi: float):
        self.secondi = secondi
        self.domande = 0
        self.nuovo = AnalizzatoreCheRicorda()
        self.chiuso_prima = None   # il vecchio analizzatore era già chiuso quando si è applicato?

    def cambiate(self) -> bool:
        self.domande = self.domande + 1
        return self.domande == 1

    def secondi_del_cambio(self) -> float:
        return self.secondi

    def applica(self, telecamere: list, percezione, cambio, registro, backend) -> list:
        chiudi_gli_analizzatori(telecamere, registro, backend)
        vecchia = telecamere[0]
        self.chiuso_prima = vecchia.analizzatori[0].chiuso
        return [Telecamera(vecchia.id, vecchia.stanza, vecchia.sorgente, [self.nuovo], False, vecchia.segni,
                           vecchia.tracker)]


def test_impostazioni_nuove_dal_momento_del_salvataggio(tmp_path, capsys):
    # coordinatore, 09/12 (prova a casa: zone salvate alle 10:09 usate dalle 10:19, 1124 fotogrammi buttati): le
    # impostazioni cambiano mentre la coda è indietro; i fotogrammi catturati prima del cambio (0,5 s) restano con le
    # vecchie, quelli dopo vanno a quelle nuove, senza riavvio e senza perderne nessuno
    vecchio = AnalizzatoreCheRicorda()
    sorgente = SorgenteViva([0.0, 0.2, 0.4, 0.6, 0.8])
    telecamera = Telecamera("cucina", "kitchen", sorgente, [vecchio], False, RilevatoreSegni(SOGGIORNO, None))
    registro = RegistroLocale(str(tmp_path / "registro.sqlite3"))
    ricarica = RicaricaFinta(0.5)
    telecamere = [telecamera]
    elabora(telecamere, PercezioneLenta(GIORNO, 0.0), registro, None, GIORNO, ricarica)
    registro.chiudi()
    assert vecchio.visti == [0.0, 0.2, 0.4]
    assert ricarica.chiuso_prima
    assert ricarica.nuovo.visti == [0.6, 0.8]
    # la stessa coda, mai fermata; la lista di chi ha chiamato ha la telecamera nuova
    assert not sorgente.fermata
    assert telecamere[0].analizzatori == [ricarica.nuovo]
    uscita = capsys.readouterr().out
    assert "uses the new ones from the moment they were saved" in uscita


def test_impostazioni_nuove_subito_a_coda_vuota(tmp_path):
    # niente arretrato (code vuote) o un file video: le impostazioni nuove valgono dal fotogramma dopo
    vecchio = AnalizzatoreCheRicorda()
    telecamera = Telecamera("cucina", "kitchen", SorgenteScritta([0.0, 0.2, 0.4]), [vecchio], False,
                            RilevatoreSegni(SOGGIORNO, None))
    registro = RegistroLocale(str(tmp_path / "registro.sqlite3"))
    ricarica = RicaricaFinta(100.0)
    elabora([telecamera], PercezioneLenta(GIORNO, 0.0), registro, None, GIORNO, ricarica)
    registro.chiudi()
    assert vecchio.visti == [0.0]
    assert ricarica.nuovo.visti == [0.2, 0.4]


def scrivi_le_impostazioni(cartella, sorgente: str, zone: list) -> None:
    telecamera = {"id": "soggiorno", "nome": "Living room", "stanza": "living room", "sorgente": sorgente,
                  "analizzatori": ["caduta"]}
    (cartella / "configurazione.json").write_text(json.dumps({"telecamere": [telecamera]}))
    (cartella / "zone.json").write_text(json.dumps({"soggiorno": zone}))


def test_ricarica_vera_tiene_coda_e_tracker_e_cambia_le_zone(monkeypatch, attese_brevi, tmp_path,  # noqa: F811
                                                           capsys):
    catture = [CatturaFinta(0, 5000, passo_ms=20), CatturaFinta(0, 5000, passo_ms=20)]
    monkeypatch.setattr(sorgenti, "nuova_cattura", AperturaFinta(catture).apri)
    monkeypatch.setattr(sorgenti, "CARTELLA_FOTOGRAMMI", tmp_path / "fotogrammi")
    scrivi_le_impostazioni(tmp_path, "rtsp://telecamera-finta/stream1", [])
    scelte = argparse.Namespace(configurazione=str(tmp_path / "configurazione.json"), zone=str(tmp_path / "zone.json"),
                                fps=10, senza_risparmio=False)
    prima = leggi_configurazione(scelte.configurazione)
    aggiungi_zone(prima, scelte.zone)
    prima.personalizzazione = Personalizzazione.model_validate({"anziano": {"nome": "Anna"}})
    prima.cartella_foto_farmaci = str(tmp_path / "foto")
    inizio = time.monotonic()
    telecamere = prepara_telecamere(prima, 10, Specialisti(), True, inizio)
    telecamere[0].tracker = "tracker di prima"
    controllo = ControlloImpostazioni(None, prima.personalizzazione, [scelte.configurazione, scelte.zone])
    ricarica = Ricarica(scelte, prima, Specialisti(), controllo, inizio)
    registro = RegistroLocale(str(tmp_path / "registro.sqlite3"))
    nuove = []
    ancora = []
    diagnostica.diario = diagnostica.Diario(tmp_path / "prova", False)
    try:
        # la famiglia disegna il letto: stessa telecamera, stessa coda e stesso tracker, zone nuove
        letto = {"id": "letto", "tipo": "letto", "punti": [[0, 0.5], [1, 0.5], [1, 1], [0, 1]]}
        scrivi_le_impostazioni(tmp_path, "rtsp://telecamera-finta/stream1", [letto])
        controllo.ora_del_cambio = time.time() - 2
        assert abs(ricarica.secondi_del_cambio() - (time.monotonic() - inizio - 2)) < 0.1
        nuove = ricarica.applica(telecamere, PercezioneLenta(GIORNO, 0.0), None, registro, None)
        assert nuove[0].sorgente is telecamere[0].sorgente
        assert not nuove[0].sorgente.fermo.is_set()
        assert nuove[0].tracker == "tracker di prima"
        assert len(nuove[0].analizzatori[0].letti) == 1
        # modalità prova (coordinatore, 09/12): una riga con quando sono state salvate, quando applicate e le zone
        righe = (tmp_path / "prova" / "ricariche.jsonl").read_text().splitlines()
        assert len(righe) == 1
        riga = json.loads(righe[0])
        salvate = datetime.datetime.fromisoformat(riga["ora_del_cambio"])
        applicate = datetime.datetime.fromisoformat(riga["ora_applicata"])
        assert (applicate - salvate).total_seconds() == pytest.approx(2, abs=0.5)
        assert riga["secondi"] >= 0
        assert riga["zone"]["soggiorno"] == [letto]
        # indirizzo cambiato: la telecamera si riapre e la vecchia si ferma
        scrivi_le_impostazioni(tmp_path, "rtsp://telecamera-finta/stream2", [letto])
        ancora = ricarica.applica(nuove, PercezioneLenta(GIORNO, 0.0), None, registro, None)
        assert ancora[0].sorgente is not nuove[0].sorgente
        assert nuove[0].sorgente.fermo.is_set()
        assert ancora[0].tracker is None   # PercezioneLenta: tracker nuovo (None)
        assert "New settings in use." in capsys.readouterr().out
    finally:
        diagnostica.diario = None
        for telecamera in telecamere + nuove + ancora:
            telecamera.sorgente.ferma()
        registro.chiudi()
