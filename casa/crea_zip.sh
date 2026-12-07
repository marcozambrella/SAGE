#!/usr/bin/env bash
# Crea lo zip di SAGE Home per i clienti (Marco, 06/12): programma di casa, contratti, pesi di base e script di avvio.
# Lo zip va nelle Release di GitHub (non sui nostri server) e la guida sito/download.html lo scarica da lì.
#
# Uso:  casa/crea_zip.sh    →  runs/sage-home.zip (runs/ è fuori da git)
# Pubblicare la Release solo dopo l'ok di Marco (i pesi diventano pubblici):
#       gh release create home-v0.1.0 runs/sage-home.zip --title "SAGE Home 0.1.0" --notes "..."
set -euo pipefail

# I pesi che il programma usa di base (casa/casa/percezione.py e principale.py): posa s, oggetti n, cadute della
# posa s, porta, cibo, farmaci. Le altre varianti servono solo alle prove.
PESI=(yolo26s-pose.pt yolo26n.pt cadute_s_5fps_2s.pt porta_yolo26n.pt cibo_yolo26n.pt farmaci_yolo26n.pt)
# I file di casa/pacchetto/ che vanno alla radice dello zip.
FILE_DI_AVVIO=(pyproject.toml README.txt avvia.sh avvia.bat collega.sh collega.bat)

radice_repo="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
cartella_lavoro="$(mktemp -d)"
copia="$cartella_lavoro/sage-home"
trap 'rm -rf "$cartella_lavoro"' EXIT

# 1. il codice: solo i file di git, così non entrano cache, pesi o file locali (con la pagina collega.html)
mkdir -p "$copia"
for pacchetto in contratti casa; do
  for file in $(git -C "$radice_repo" ls-files "$pacchetto/pyproject.toml" "$pacchetto/$pacchetto/*.py" \
                "$pacchetto/$pacchetto/*.html"); do
    mkdir -p "$copia/$(dirname "$file")"
    cp "$radice_repo/$file" "$copia/$file"
  done
done
cp "$radice_repo/LICENSE" "$copia/"

# 2. gli script di avvio e il pyproject ridotto
for file in "${FILE_DI_AVVIO[@]}"; do
  cp "$radice_repo/casa/pacchetto/$file" "$copia/"
done

# 3. i pesi
mkdir -p "$copia/pesi"
for peso in "${PESI[@]}"; do
  if [ ! -f "$radice_repo/pesi/$peso" ]; then
    echo "ERRORE: manca pesi/$peso" >&2
    exit 1
  fi
  cp "$radice_repo/pesi/$peso" "$copia/pesi/"
done

# 4. le versioni esatte delle librerie e di Python, le stesse su ogni PC di casa
echo "3.12" > "$copia/.python-version"
(cd "$copia" && uv lock -q)

# 5. lo zip
mkdir -p "$radice_repo/runs"
rm -f "$radice_repo/runs/sage-home.zip"
(cd "$cartella_lavoro" && zip -qr "$radice_repo/runs/sage-home.zip" sage-home)
echo "creato runs/sage-home.zip ($(du -h "$radice_repo/runs/sage-home.zip" | cut -f1))"
