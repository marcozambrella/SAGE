#!/usr/bin/env bash
# Crea gli zip di SAGE Home per i clienti (Marco, 06/12): programma di casa, contratti, pesi di base e script di avvio.
# Gli zip vanno nelle Release di GitHub (non sui nostri server) e la guida sito/download.html li scarica da lì.
# Uno zip per sistema (Marco, 08/12: doppio clic anche su Linux): in cima solo i due doppi clic di quel sistema, così
# nessuno vede file che sul suo computer non si aprono (Windows nasconde le estensioni). program/ è uguale nei tre.
#
# Uso:  casa/crea_zip.sh    →  runs/sage-home-windows.zip, runs/sage-home-mac.zip, runs/sage-home-linux.zip
# Pubblicare la Release solo dopo l'ok di Marco (i pesi diventano pubblici):
#       gh release create home-v0.1.0 runs/sage-home-*.zip --title "SAGE Home 0.1.0" --notes "..."
set -euo pipefail

# I pesi che il programma usa di base (casa/casa/percezione.py e principale.py): posa s e n (Marco, 08/12: la n quando
# l'analisi resta indietro), oggetti n, cadute delle due pose, porta, cibo, farmaci. I modelli YOLO in ONNX (Marco,
# 09/12: i .pt non servono più a casa), i classificatori delle cadute restano torch. Le altre varianti servono solo
# alle prove.
PESI=(yolo26s-pose.onnx yolo26n-pose.onnx yolo26n.onnx cadute_s_5fps_2s.pt cadute_n_5fps_2s.pt porta_yolo26n.onnx
      cibo_yolo26n.onnx farmaci_yolo26n.onnx gesti_casa.json)
# Nella cartella sage-home (Marco, 07/12: semplice per la famiglia) ci sono solo i due doppi clic, il README e la
# licenza; il resto sta in program/ (codice, pesi, librerie e, dopo la prima volta, uv e Python).
DOPPI_CLIC=("Start SAGE Home" "Connect cameras")
FILE_IN_PROGRAM=(pyproject.toml sage.bat sage.sh)

radice_repo="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
cartella_lavoro="$(mktemp -d)"
copia="$cartella_lavoro/sage-home"
programma="$copia/program"
trap 'rm -rf "$cartella_lavoro"' EXIT

# 1. il codice: solo i file di git, così non entrano cache, pesi o file locali (con la pagina collega.html)
mkdir -p "$programma"
for pacchetto in contratti casa; do
  for file in $(git -C "$radice_repo" ls-files "$pacchetto/pyproject.toml" "$pacchetto/$pacchetto/*.py" \
                "$pacchetto/$pacchetto/*.html" "$pacchetto/$pacchetto/*.yaml"); do
    mkdir -p "$programma/$(dirname "$file")"
    cp "$radice_repo/$file" "$programma/$file"
  done
done
cp "$radice_repo/LICENSE" "$copia/"

# 2. il README, il pyproject ridotto e la preparazione comune (i permessi di esecuzione restano)
cp "$radice_repo/casa/pacchetto/README.txt" "$copia/"
for file in "${FILE_IN_PROGRAM[@]}"; do
  cp -p "$radice_repo/casa/pacchetto/$file" "$programma/"
done

# 3. i pesi
mkdir -p "$programma/pesi"
for peso in "${PESI[@]}"; do
  if [ ! -f "$radice_repo/pesi/$peso" ]; then
    echo "ERRORE: manca pesi/$peso" >&2
    exit 1
  fi
  cp "$radice_repo/pesi/$peso" "$programma/pesi/"
done

# 4. le versioni esatte delle librerie e di Python, le stesse su ogni PC di casa
echo "3.12" > "$programma/.python-version"
(cd "$programma" && uv lock -q)

# 5. uno zip per sistema, con i suoi due doppi clic: .bat su Windows, .command su Mac, .desktop su Linux
mkdir -p "$radice_repo/runs"
rm -f "$radice_repo/runs/sage-home.zip"
for sistema in windows mac linux; do
  estensione="bat"
  if [ "$sistema" = "mac" ]; then
    estensione="command"
  fi
  if [ "$sistema" = "linux" ]; then
    estensione="desktop"
  fi
  for nome in "${DOPPI_CLIC[@]}"; do
    cp -p "$radice_repo/casa/pacchetto/$nome.$estensione" "$copia/"
  done
  zip_sistema="$radice_repo/runs/sage-home-$sistema.zip"
  rm -f "$zip_sistema"
  (cd "$cartella_lavoro" && zip -qr "$zip_sistema" sage-home)
  for nome in "${DOPPI_CLIC[@]}"; do
    rm "$copia/$nome.$estensione"
  done
  echo "creato runs/sage-home-$sistema.zip ($(du -h "$zip_sistema" | cut -f1))"
done
