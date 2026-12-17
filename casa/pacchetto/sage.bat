@echo off
rem Preparazione comune degli script di SAGE Home su Windows (Marco, 07/12: niente passi tecnici per la famiglia).
rem Controlla il computer, installa uv la prima volta e scarica Python e librerie: tutto dentro la cartella program
rem (per togliere SAGE Home basta cancellare la cartella sage-home). Argomenti: il modulo da avviare e le sue opzioni.
rem Lo chiamano "Start SAGE Home.bat" e "Connect cameras.bat". Nei blocchi tra parentesi niente parentesi nei testi.
setlocal
cd /d "%~dp0"
title SAGE Home
set "GUIDA=https://marcozambrella.github.io/SAGE/download.html"
set "UV_INSTALL_DIR=%~dp0uv"
set "UV_CACHE_DIR=%~dp0uv\cache"
set "UV_PYTHON_INSTALL_DIR=%~dp0uv\python"
set "UV_PYTHON_PREFERENCE=only-managed"
set "UV_NO_MODIFY_PATH=1"
set "INSTALLER_NO_MODIFY_PATH=1"
set "HF_HOME=%~dp0uv\huggingface"
set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
set "YOLO_CONFIG_DIR=%~dp0uv\ultralytics"
rem niente avvisi tecnici di Python nella finestra
set "PYTHONWARNINGS=ignore"
rem e di OpenCV e FFmpeg (prova su Windows 17/12: senza webcam scrivevano "dshow"): impostati qui, prima di
rem Python, li vedono anche le sue librerie
set "OPENCV_LOG_LEVEL=SILENT"
set "OPENCV_FFMPEG_LOGLEVEL=-8"

rem torch e torchvision ci sono solo per Windows a 64 bit su processori Intel o AMD
set "ARCHITETTURA=%PROCESSOR_ARCHITECTURE%"
if defined PROCESSOR_ARCHITEW6432 set "ARCHITETTURA=%PROCESSOR_ARCHITEW6432%"
if /i not "%ARCHITETTURA%"=="AMD64" (
  echo This computer can't run SAGE Home: it needs a 64-bit Windows PC with an Intel or AMD processor.
  echo Help: %GUIDA%#problem-computer
  goto fine
)

rem uv la prima volta, con l'installatore ufficiale, dentro program\uv: a seconda della versione puo' finire in bin\
set "UV=%~dp0uv\uv.exe"
if not exist "%UV%" if not exist "%~dp0uv\bin\uv.exe" (
  echo Installing the tools SAGE Home needs. This happens only the first time.
  powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex" >nul 2>&1
)
if not exist "%UV%" set "UV=%~dp0uv\bin\uv.exe"
if not exist "%UV%" (
  echo Couldn't install the tools SAGE Home needs. Check the internet connection and try again.
  echo Help: %GUIDA%#problem-install
  goto fine
)

rem la prima volta si vede lo scaricamento, che dura minuti; poi niente
set "OPZIONI=--quiet"
if not exist .venv (
  echo Downloading what SAGE Home needs: about 1 GB, it takes 5 to 20 minutes. This happens only the first time.
  set "OPZIONI="
)
"%UV%" sync --frozen %OPZIONI%
if errorlevel 1 (
  echo.
  echo Couldn't download what SAGE Home needs. Check the internet connection and that there are 5 GB free, then try again.
  echo Help: %GUIDA%#problem-install
  goto fine
)
"%UV%" run --frozen --no-sync python -m %*

:fine
echo.
pause
