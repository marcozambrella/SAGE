@echo off
rem SAGE Home su Windows: legge le telecamere di configurazione.json (salvato da collega.bat) e manda gli eventi con la
rem chiave di sage.env (scaricato dalla pagina Cameras della web app). La prima volta uv installa tutto da solo.
cd /d "%~dp0"
if not exist sage.env (
  echo Missing sage.env: download it from the Cameras page of the SAGE web app and put it in this folder.
  pause
  exit /b 1
)
if not exist configurazione.json (
  echo No cameras yet: connect them first by double-clicking collega.bat
  pause
  exit /b 1
)
uv run python -m casa --configurazione configurazione.json --env sage.env
pause
