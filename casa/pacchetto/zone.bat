@echo off
rem Strumento delle zone (Windows): porta, letto, tavolo, portapillole e porta del bagno a clic, salvate in zone.json.
cd /d "%~dp0"
if not exist configurazione.json (
  echo Missing configurazione.json: download it from the Cameras page of the SAGE web app and put it in this folder.
  pause
  exit /b 1
)
uv run python -m casa.zone_a_clic --configurazione configurazione.json --zone zone.json
pause
