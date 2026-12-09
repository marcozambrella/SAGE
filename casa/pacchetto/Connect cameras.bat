@echo off
rem Pagina per collegare le telecamere e disegnare le zone (Windows, doppio clic). La tiene SAGE Home (Marco, 09/12):
rem se è spento parte, se sta già girando si apre solo la pagina.
call "%~dp0program\sage.bat" casa --apri-pagina --configurazione ..\configurazione.json --zone ..\zone.json --env ..\sage.env
