@echo off
rem SAGE Home su Windows (doppio clic). La prima volta prepara tutto e apre la pagina per collegare le telecamere; poi
rem legge le telecamere e manda gli eventi alla web app.
call "%~dp0program\sage.bat" casa --configurazione ..\configurazione.json --zone ..\zone.json --env ..\sage.env
