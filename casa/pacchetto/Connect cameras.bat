@echo off
rem Pagina per collegare le telecamere e disegnare le zone (Windows, doppio clic). Se SAGE Home sta girando, riparte
rem da solo con le telecamere salvate.
call "%~dp0program\sage.bat" casa.collega --configurazione ..\configurazione.json --zone ..\zone.json --env ..\sage.env
