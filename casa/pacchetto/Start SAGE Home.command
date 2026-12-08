#!/usr/bin/env bash
# SAGE Home su macOS, a doppio clic (su Linux c'è il .desktop, su Windows il .bat). La prima volta prepara tutto
# e apre la pagina per collegare le telecamere; poi legge le telecamere e manda gli eventi alla web app.
bash "$(dirname "$0")/program/sage.sh" casa --configurazione ../configurazione.json --zone ../zone.json --env ../sage.env
