"""Test del cambio di posa (Marco, 08/12): s finché l'analisi sta al passo, n sopra 30 s di ritardo se nessuna caduta
è in corso, di nuovo s solo a code vuote; al cambio le finestre del classificatore delle cadute ricominciano."""

import datetime

import numpy as np

from casa.caduta import AnalizzatoreCaduta
from casa.percezione import POSE, Osservazione
from casa.principale import (SECONDI_PER_PASSARE_A_N, AvvisoRitardo, CambioPosa, Passo, Telecamera, controlla_la_posa,
                             copia_dello_stato, ritardo_del_fotogramma)
from casa.sorgenti import FlussoDalVivo
from casa.registro import RegistroLocale
from casa.segni import RilevatoreSegni
from test_casa_caduta import IN_PIEDI, INIZIO, SOGGIORNO, ClassificatoreFinto


class PercezioneConPose:
    """Ricorda la posa in uso."""

    def __init__(self):
        self.percorso_posa = POSE["s"]

    def usa_posa(self, percorso_posa: str) -> None:
        self.percorso_posa = percorso_posa


def test_regole_del_cambio():
    cambio = CambioPosa("s", True, {"s": None, "n": None})
    assert cambio.da_cambiare(SECONDI_PER_PASSARE_A_N + 1, False, False) == "n"
    assert cambio.da_cambiare(SECONDI_PER_PASSARE_A_N - 1, False, False) is None
    # mai a metà di una caduta
    assert cambio.da_cambiare(SECONDI_PER_PASSARE_A_N + 100, False, True) is None
    cambio.posa = "n"
    # ritardo basso ma ancora fotogrammi in coda: si resta sulla n
    assert cambio.da_cambiare(2.0, False, False) is None
    assert cambio.da_cambiare(0.0, True, False) == "s"
    assert cambio.da_cambiare(0.0, True, True) is None
    # --posa s o n, o video registrati: mai
    fisso = CambioPosa("s", False, {"s": None})
    assert fisso.da_cambiare(1000.0, False, False) is None


def test_il_cambio_azzera_le_finestre_e_torna_a_s_solo_a_ritardo_zero(tmp_path):
    classificatore_s = ClassificatoreFinto(False, 5, 2)
    classificatore_n = ClassificatoreFinto(False, 5, 2)
    analizzatore = AnalizzatoreCaduta(SOGGIORNO, classificatore_s)
    telecamera = Telecamera(SOGGIORNO.id, SOGGIORNO.stanza, None, [analizzatore], False,
                            RilevatoreSegni(SOGGIORNO, None))
    immagine = np.zeros((200, 200, 3), np.uint8)
    for indice in range(10):
        ora = INIZIO + datetime.timedelta(seconds=indice * 0.2)
        analizzatore.elabora(Osservazione(SOGGIORNO.id, SOGGIORNO.stanza, ora, immagine, [IN_PIEDI], []))
    stato = analizzatore.persone[1]
    assert len(analizzatore.fotogrammi) > 0
    assert len(stato.probabilita_recenti) > 0
    in_piedi_prima = stato.in_piedi
    # un passo dell'ultimo secondo con un evento: al cambio parte subito (niente ritorni a prima del cambio)
    telecamera.passi.append(Passo(0, copia_dello_stato(telecamera), []))
    registro = RegistroLocale(str(tmp_path / "registro.sqlite3"))
    percezione = PercezioneConPose()
    cambio = CambioPosa("s", True, {"s": classificatore_s, "n": classificatore_n})

    controlla_la_posa([telecamera], percezione, cambio, 5.0, False, registro, None)
    assert cambio.posa == "s"
    controlla_la_posa([telecamera], percezione, cambio, SECONDI_PER_PASSARE_A_N + 5, False, registro, None)
    assert cambio.posa == "n"
    assert percezione.percorso_posa == POSE["n"]
    assert analizzatore.classificatore is classificatore_n
    assert analizzatore.fotogrammi == []
    assert stato.probabilita_recenti == []
    assert stato.probabilita_sicure == []
    assert stato.valutata is None
    # lo stato della persona resta
    assert analizzatore.persone[1] is stato
    assert stato.in_piedi == in_piedi_prima
    assert len(telecamera.passi) == 0

    # ritardo sceso ma la coda non è vuota: si resta sulla n; a coda vuota si torna alla s
    controlla_la_posa([telecamera], percezione, cambio, 1.0, False, registro, None)
    assert cambio.posa == "n"
    controlla_la_posa([telecamera], percezione, cambio, 0.0, True, registro, None)
    assert cambio.posa == "s"
    assert percezione.percorso_posa == POSE["s"]
    assert analizzatore.classificatore is classificatore_s
    registro.chiudi()


def test_niente_cambio_con_una_persona_a_terra(tmp_path):
    analizzatore = AnalizzatoreCaduta(SOGGIORNO, ClassificatoreFinto(False, 5, 2))
    telecamera = Telecamera(SOGGIORNO.id, SOGGIORNO.stanza, None, [analizzatore], False,
                            RilevatoreSegni(SOGGIORNO, None))
    analizzatore.elabora(Osservazione(SOGGIORNO.id, SOGGIORNO.stanza, INIZIO, np.zeros((200, 200, 3), np.uint8),
                                      [IN_PIEDI], []))
    analizzatore.persone[1].a_terra_da = INIZIO
    cambio = CambioPosa("s", True, {"s": None, "n": None})
    registro = RegistroLocale(str(tmp_path / "registro.sqlite3"))
    controlla_la_posa([telecamera], PercezioneConPose(), cambio, 500.0, False, registro, None)
    registro.chiudi()
    assert cambio.posa == "s"


def test_messaggi_del_ritardo(capsys):
    avviso = AvvisoRitardo()
    avviso.guarda(30.0, 0.0)
    avviso.guarda(119.0, 10.0)
    assert capsys.readouterr().out == ""
    # oltre 2 minuti: una volta, poi ogni 10 minuti finché dura
    avviso.guarda(185.0, 20.0)
    avviso.guarda(400.0, 300.0)
    righe = capsys.readouterr().out.splitlines()
    assert righe == ["SAGE Home is 3 minutes behind (a busy moment). Nothing is lost: events will appear a little late. "
                     "Help: https://marcozambrella.github.io/SAGE/download.html#problem-behind"]
    avviso.guarda(700.0, 620.0)
    assert "12 minutes behind" in capsys.readouterr().out
    # recuperato: sotto 10 s, una volta sola
    avviso.guarda(30.0, 700.0)
    assert capsys.readouterr().out == ""
    avviso.guarda(4.0, 710.0)
    avviso.guarda(0.0, 720.0)
    assert capsys.readouterr().out.splitlines() == ["SAGE Home has caught up."]


class FlussoCheAnticipa(FlussoDalVivo):
    # Ora di cattura un po' avanti rispetto all'orologio, come nella prova di Marco del 09/12.
    def __init__(self):
        pass

    def ritardo(self, fotogramma) -> float:
        return -0.3


class TelecameraFinta:
    def __init__(self, sorgente):
        self.sorgente = sorgente


def test_ritardo_mai_sotto_zero():
    # Un ritardo negativo il server lo rifiuta e SAGE Home si chiudeva: vale zero.
    telecamera = TelecameraFinta(FlussoCheAnticipa())
    assert ritardo_del_fotogramma(telecamera, None) == 0.0
