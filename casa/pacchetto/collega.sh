#!/usr/bin/env bash
# Pagina per collegare le telecamere (Linux e macOS): si apre nel browser; per ogni telecamera si trova il video, si
# guarda dal vivo e si disegnano le zone. Salva configurazione.json e zone.json, che avvia.sh legge da solo.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -f sage.env ]; then
  echo "Missing sage.env: download it from the Cameras page of the SAGE web app and put it in this folder."
  exit 1
fi
uv run python -m casa.collega --env sage.env --configurazione configurazione.json --zone zone.json
