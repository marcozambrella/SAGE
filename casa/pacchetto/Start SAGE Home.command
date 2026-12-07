#!/usr/bin/env bash
# SAGE Home su macOS (doppio clic) e Linux (nel terminale: ./"Start SAGE Home.command"). La prima volta prepara tutto
# e apre la pagina per collegare le telecamere; poi legge le telecamere e manda gli eventi alla web app.
bash "$(dirname "$0")/program/sage.sh" casa --configurazione ../configurazione.json --zone ../zone.json --env ../sage.env
