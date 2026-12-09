#!/usr/bin/env bash
# Pagina per collegare le telecamere e disegnare le zone, su macOS a doppio clic (su Linux c'è il .desktop). La tiene
# SAGE Home (Marco, 09/12): se è spento parte, se sta già girando si apre solo la pagina.
bash "$(dirname "$0")/program/sage.sh" casa --apri-pagina --configurazione ../configurazione.json --zone ../zone.json --env ../sage.env
