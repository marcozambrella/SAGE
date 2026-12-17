#!/usr/bin/env bash
# Preparazione comune degli script di SAGE Home su macOS e Linux (Marco, 07/12: niente passi tecnici per la famiglia).
# Controlla che il computer sia tra quelli per cui ci sono le librerie, installa uv la prima volta e scarica Python e
# librerie: tutto dentro la cartella program (per togliere SAGE Home basta cancellare la cartella sage-home).
# Argomenti: il modulo da avviare e le sue opzioni. Lo chiamano i doppi clic "Start SAGE Home" e "Connect cameras"
# (.command su macOS, .desktop su Linux).
set -u
cd "$(dirname "$0")"
GUIDA="https://marcozambrella.github.io/SAGE/download.html"
export UV_INSTALL_DIR="$PWD/uv"
export UV_CACHE_DIR="$PWD/uv/cache"
export UV_PYTHON_INSTALL_DIR="$PWD/uv/python"
export UV_PYTHON_PREFERENCE=only-managed
export UV_NO_MODIFY_PATH=1
export INSTALLER_NO_MODIFY_PATH=1
export HF_HOME="$PWD/uv/huggingface"
export YOLO_CONFIG_DIR="$PWD/uv/ultralytics"
# niente avvisi tecnici di Python nella finestra
export PYTHONWARNINGS=ignore
# e di OpenCV e FFmpeg: impostati qui, prima di Python, li vedono anche le sue librerie (aiuto.silenzia_avvisi)
export OPENCV_LOG_LEVEL=SILENT
export OPENCV_FFMPEG_LOGLEVEL=-8

# torch c'è solo per i Mac con chip Apple e macOS 14+, OpenCV 5 chiede macOS 15+; su Linux PC a 64 bit
if [ "$(uname -s)" = "Darwin" ]; then
  versione="$(sw_vers -productVersion)"
  if [ "$(uname -m)" != "arm64" ] || [ "${versione%%.*}" -lt 15 ]; then
    echo "This Mac can't run SAGE Home: it needs a Mac with an Apple chip (M1 or later) and macOS 15 or later."
    echo "Help: $GUIDA#problem-computer"
    exit 1
  fi
else
  case "$(uname -m)" in
    x86_64 | aarch64) ;;
    *)
      echo "This computer can't run SAGE Home: it needs a 64-bit computer."
      echo "Help: $GUIDA#problem-computer"
      exit 1
      ;;
  esac
fi

# OpenCV su Linux ha bisogno di libGL, che c'è in quasi tutti i desktop: senza, Python si fermerebbe con un errore
# tecnico. Si controlla solo se ldconfig risponde, per non bloccare chi ce l'ha in un posto diverso.
if [ "$(uname -s)" = "Linux" ]; then
  librerie="$(ldconfig -p 2> /dev/null || /sbin/ldconfig -p 2> /dev/null)"
  if [ -n "$librerie" ] && ! echo "$librerie" | grep -q "libGL.so.1"; then
    echo "SAGE Home needs a graphics library that is missing on this computer."
    echo "Ubuntu or Debian: sudo apt install libgl1    Fedora: sudo dnf install mesa-libGL"
    echo "Help: $GUIDA#problem-linux"
    exit 1
  fi
fi

# uv la prima volta, con l'installatore ufficiale, dentro program/uv (a seconda della versione può finire in bin/)
UV="$PWD/uv/uv"
if [ ! -x "$UV" ] && [ ! -x "$PWD/uv/bin/uv" ]; then
  echo "Installing the tools SAGE Home needs. This happens only the first time."
  if command -v curl > /dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | sh > /dev/null 2>&1
  else
    wget -qO- https://astral.sh/uv/install.sh | sh > /dev/null 2>&1
  fi
fi
if [ ! -x "$UV" ]; then
  UV="$PWD/uv/bin/uv"
fi
if [ ! -x "$UV" ]; then
  echo "Couldn't install the tools SAGE Home needs. Check the internet connection and try again."
  echo "Help: $GUIDA#problem-install"
  exit 1
fi

# la prima volta si vede lo scaricamento (dura minuti), poi niente
opzioni="--quiet"
if [ ! -d .venv ]; then
  echo "Downloading what SAGE Home needs: about 1 GB, it takes 5 to 20 minutes. This happens only the first time."
  opzioni=""
fi
if ! "$UV" sync --frozen $opzioni; then
  echo
  echo "Couldn't download what SAGE Home needs. Check the internet connection and that there are 5 GB free, then try again."
  echo "Help: $GUIDA#problem-install"
  exit 1
fi
exec "$UV" run --frozen --no-sync python -m "$@"
