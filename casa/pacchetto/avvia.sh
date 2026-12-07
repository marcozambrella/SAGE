#!/usr/bin/env bash
# SAGE Home su Linux e macOS: legge le telecamere di configurazione.json (salvato da collega.sh) e manda gli eventi con
# la chiave di sage.env (scaricato dalla pagina Cameras della web app). La prima volta uv installa tutto da solo.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -f sage.env ]; then
  echo "Missing sage.env: download it from the Cameras page of the SAGE web app and put it in this folder."
  exit 1
fi
if [ ! -f configurazione.json ]; then
  echo "No cameras yet: connect them first with ./collega.sh"
  exit 1
fi
uv run python -m casa --configurazione configurazione.json --env sage.env
