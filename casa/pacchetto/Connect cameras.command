#!/usr/bin/env bash
# Pagina per collegare le telecamere e disegnare le zone, su macOS a doppio clic (su Linux c'è il .desktop). Se SAGE
# Home sta girando, riparte da solo con le telecamere salvate.
bash "$(dirname "$0")/program/sage.sh" casa.collega --configurazione ../configurazione.json --zone ../zone.json --env ../sage.env
