#!/usr/bin/env bash
# Pubblica il sito vetrina su GitHub Pages (ramo gh-pages), come per ARGO (Marco, 03/12).
# Il sito è statico (niente build): gh-pages contiene esattamente ciò che si vede online, senza il codice del repo.
#
# Cosa fa:
#   1. copia le due pagine (index.html e la guida download.html), stile.css, la mascotte (mascotte.css e mascotte.js),
#      favicon.svg e logo.svg di questa cartella;
#   2. aggiunge le schermate citate dalle pagine da runs/sito-immagini/ (anche guida/; fuori da git: nel repo solo codice);
#   3. mette l'indirizzo della web app su Render al posto di __WEB_APP__; se non c'è ancora, toglie i collegamenti
#      alla web app (righe con data-web-app) e lascia la frase "in arrivo" (righe con data-senza-web-app);
#   4. controlla che ogni file citato dalle pagine esista;
#   5. sostituisce il contenuto di gh-pages con la copia e fa un commit normale sopra l'ultimo (niente force push).
#
# Uso:  sito/pubblica.sh --prova    prepara tutto in runs/sito-anteprima/ e mostra cosa cambierebbe, senza pubblicare
#       sito/pubblica.sh            pubblica
#       INDIRIZZO_WEB_APP=https://... sito/pubblica.sh    con i collegamenti alla web app
set -euo pipefail

FILE_DEL_SITO=(index.html download.html stile.css favicon.svg logo.svg mascotte.css mascotte.js)
PAGINE=(index.html download.html)
solo_prova=false
if [ "${1:-}" = "--prova" ]; then
  solo_prova=true
fi
indirizzo_web_app="${INDIRIZZO_WEB_APP:-}"
# senza la "/" finale: nella pagina i collegamenti sono __WEB_APP__/ e __WEB_APP__/#/demo/today
indirizzo_web_app="${indirizzo_web_app%/}"

cartella_sito="$(cd "$(dirname "$0")" && pwd)"
radice_repo="$(git -C "$cartella_sito" rev-parse --show-toplevel)"
cartella_immagini="$radice_repo/runs/sito-immagini"
cartella_lavoro="$(mktemp -d)"
copia_sito="$cartella_lavoro/sito"
cartella_pagine="$cartella_lavoro/gh-pages"
pulisci() {
  git -C "$radice_repo" worktree remove --force "$cartella_pagine" 2>/dev/null || true
  rm -rf "$cartella_lavoro"
}
trap pulisci EXIT

# 1. i file del sito
mkdir -p "$copia_sito/immagini"
for file in "${FILE_DEL_SITO[@]}"; do
  cp "$cartella_sito/$file" "$copia_sito/"
done

# 2. le schermate citate dalle due pagine, anche nelle sottocartelle (la guida usa immagini/guida/, Marco 08/12);
#    quelle che mancano le segnala il controllo del punto 4
for immagine in $(grep -ohE 'immagini/[A-Za-z0-9_./-]+\.jpg' "$copia_sito/index.html" "$copia_sito/download.html" | sort -u); do
  percorso="${immagine#immagini/}"
  if [ -f "$cartella_immagini/$percorso" ]; then
    mkdir -p "$copia_sito/$(dirname "$immagine")"
    cp "$cartella_immagini/$percorso" "$copia_sito/$immagine"
  fi
done

# 3. la web app su Render, in tutte e due le pagine
if [ -z "$indirizzo_web_app" ]; then
  echo "manca INDIRIZZO_WEB_APP: niente collegamenti alla web app, resta la frase \"in arrivo\""
fi
for pagina in "${PAGINE[@]}"; do
  if [ -n "$indirizzo_web_app" ]; then
    sed -i "s|__WEB_APP__|$indirizzo_web_app|g" "$copia_sito/$pagina"
    sed -i '/data-senza-web-app>/d' "$copia_sito/$pagina"
  else
    sed -i '/data-web-app href=/d' "$copia_sito/$pagina"
  fi
  if grep -q '__WEB_APP__' "$copia_sito/$pagina"; then
    echo "ERRORE: in $pagina resta __WEB_APP__ su una riga senza data-web-app, niente pubblicato" >&2
    exit 1
  fi
done

# 4. ogni file locale citato deve esserci
mancanti=0
citati=$(grep -ohE '(href|src)="[A-Za-z0-9_./-]+\.(css|svg|jpg|html|js)"' "$copia_sito/index.html" "$copia_sito/download.html" | cut -d'"' -f2 | sort -u)
for percorso in $citati; do
  if [ ! -f "$copia_sito/$percorso" ]; then
    echo "ERRORE: manca $percorso" >&2
    mancanti=1
  fi
done
if [ "$mancanti" != 0 ]; then
  exit 1
fi

if $solo_prova; then
  rm -rf "$radice_repo/runs/sito-anteprima"
  cp -a "$copia_sito" "$radice_repo/runs/sito-anteprima"
  echo "anteprima in runs/sito-anteprima/"
fi

# 5. gh-pages: stesso contenuto della copia, commit sopra l'ultimo
if git -C "$radice_repo" ls-remote --exit-code --heads origin gh-pages >/dev/null; then
  git -C "$radice_repo" fetch -q origin gh-pages
  git -C "$radice_repo" worktree add -q --detach "$cartella_pagine" origin/gh-pages
else
  # prima pubblicazione: un ramo senza storia, che non contiene il codice del repo
  git -C "$radice_repo" worktree add -q --detach "$cartella_pagine"
  git -C "$cartella_pagine" checkout -q --orphan gh-pages
  git -C "$cartella_pagine" rm -rfq --cached .
fi
find "$cartella_pagine" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
cp -a "$copia_sito"/. "$cartella_pagine"/
# niente Jekyll: GitHub Pages serve i file così come sono
touch "$cartella_pagine/.nojekyll"
git -C "$cartella_pagine" add -A -f .     # -f: *.jpg è ignorato nel repo, ma le schermate vanno online
if git -C "$cartella_pagine" diff --cached --quiet; then
  echo "niente da pubblicare: gh-pages è già uguale al sito locale"
  exit 0
fi
echo "cambi rispetto a quello che è online:"
git -C "$cartella_pagine" diff --cached --stat | cat
if $solo_prova; then
  echo "(prova: niente pubblicato)"
  exit 0
fi

git -C "$cartella_pagine" commit -q -m "Sito pubblicato il $(date '+%d/%m %H:%M')

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_012gytsxrWGJP75xAbYiYQg5"
git -C "$cartella_pagine" push -q origin HEAD:refs/heads/gh-pages
echo "pubblicato: https://marcozambrella.github.io/SAGE/"
