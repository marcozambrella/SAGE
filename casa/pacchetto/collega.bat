@echo off
rem Pagina per collegare le telecamere (Windows): si apre nel browser; per ogni telecamera si trova il video, si guarda
rem dal vivo e si disegnano le zone. Salva configurazione.json e zone.json, che avvia.bat legge da solo.
cd /d "%~dp0"
if not exist sage.env (
  echo Missing sage.env: download it from the Cameras page of the SAGE web app and put it in this folder.
  pause
  exit /b 1
)
uv run python -m casa.collega --env sage.env --configurazione configurazione.json --zone zone.json
pause
