#!/usr/bin/env bash
# Strumento delle zone (Linux e macOS): si disegnano a clic porta, letto, tavolo, portapillole e porta del bagno
# sull'immagine di ogni telecamera; finiscono in zone.json, che avvia.sh legge da solo.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -f configurazione.json ]; then
  echo "Missing configurazione.json: download it from the Cameras page of the SAGE web app and put it in this folder."
  exit 1
fi
uv run python -m casa.zone_a_clic --configurazione configurazione.json --zone zone.json
