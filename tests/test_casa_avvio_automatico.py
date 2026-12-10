"""Avvio all'accensione e icona sul desktop (Marco, 10/12): i file giusti per ogni sistema, solo dallo zip."""

from pathlib import Path

from casa import avvio_automatico


def cartella_zip(tmp_path: Path, lanciatore: str) -> Path:
    cartella = tmp_path / "sage home"
    cartella.mkdir()
    (cartella / lanciatore).write_text("")
    (cartella / "configurazione.json").write_text("{}")
    return cartella


def test_fuori_dallo_zip_niente(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "configurazione.json").write_text("{}")
    avvio_automatico.metti_avvio_automatico(str(tmp_path / "configurazione.json"))
    assert not (tmp_path / ".config").exists()


def test_linux_autostart_senza_web_app(tmp_path, monkeypatch, capsys):
    cartella = cartella_zip(tmp_path, "Start SAGE Home.desktop")
    monkeypatch.setattr(avvio_automatico.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    avvio_automatico.metti_avvio_automatico(str(cartella / "configurazione.json"))
    testo = (tmp_path / "config" / "autostart" / "sage-home.desktop").read_text()
    assert 'Exec=bash "' + str(cartella / "program" / "sage.sh") + '" casa' in testo
    assert "--all-accensione" in testo
    assert "Terminal=true" in testo
    assert "start by itself" in capsys.readouterr().out
    # la seconda volta il file è uguale: niente messaggio
    avvio_automatico.metti_avvio_automatico(str(cartella / "configurazione.json"))
    assert capsys.readouterr().out == ""


def test_windows_esecuzione_automatica_e_desktop(tmp_path, monkeypatch):
    cartella = cartella_zip(tmp_path, "Start SAGE Home.bat")
    casa = tmp_path / "utente"
    (casa / "Desktop").mkdir(parents=True)
    monkeypatch.setattr(avvio_automatico.sys, "platform", "win32")
    monkeypatch.setenv("HOME", str(casa))
    monkeypatch.setenv("APPDATA", str(casa / "AppData"))
    avvio_automatico.metti_avvio_automatico(str(cartella / "configurazione.json"))
    avvio = casa / "AppData/Microsoft/Windows/Start Menu/Programs/Startup/SAGE Home.bat"
    assert "--all-accensione" in avvio.read_text()
    assert "Connect cameras.bat" in (casa / "Desktop" / "SAGE Home.bat").read_text()


def test_mac_launch_agent_e_desktop(tmp_path, monkeypatch):
    cartella = cartella_zip(tmp_path, "Start SAGE Home.command")
    casa = tmp_path / "utente"
    (casa / "Desktop").mkdir(parents=True)
    monkeypatch.setattr(avvio_automatico.sys, "platform", "darwin")
    monkeypatch.setenv("HOME", str(casa))
    avvio_automatico.metti_avvio_automatico(str(cartella / "configurazione.json"))
    agente = (casa / "Library" / "LaunchAgents" / "com.sage.home.plist").read_text()
    assert "<string>/usr/bin/open</string>" in agente
    assert "SAGE Home at login.command" in agente
    script = cartella / "SAGE Home at login.command"
    assert "--all-accensione" in script.read_text()
    assert script.stat().st_mode & 0o111
    icona = casa / "Desktop" / "SAGE Home.command"
    assert "Connect cameras.command" in icona.read_text()
    assert icona.stat().st_mode & 0o111
