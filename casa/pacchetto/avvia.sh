#!/usr/bin/env bash
# SAGE Home su Linux e macOS: legge le telecamere di configurazione.json e manda gli eventi con la chiave di
# sage.env (i due file scaricati dalla pagina Cameras della web app). La prima volta uv installa tutto da solo.
set -euo pipefail
cd "$(dirname "$0")"
for file in configurazione.json sage.env; do
  if [ ! -f "$file" ]; then
    echo "Missing $file: download it from the Cameras page of the SAGE web app and put it in this folder."
    exit 1
  fi
done
uv run python -m casa.principale --configurazione configurazione.json --env sage.env
