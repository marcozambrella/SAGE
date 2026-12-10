"""Video di Marco col telefono, un gesto per video (10/12, copione: bevute, pillole, bocconi, gesti finti): posa s e
oggetti a 5 fotogrammi al secondo come a casa, e la regola della bevuta di oggi su ogni video.
Salva per ogni video un JSON con persone (punti) e contenitori per fotogramma: i dati di allena_gesti_casa.py.
I video e i JSON stanno sul disco esterno (dati1tb/sage), mai nel repository.

Uso: python allenamento/estrai_gesti_casa.py <cartella dei video> <cartella dei JSON>
"""

import datetime
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import cv2

from contratti.configurazione import Personalizzazione, TelecameraLocale
from casa.percezione import Percezione, POSE, RILEVATORE_PREDEFINITO
from casa.bevuta import AnalizzatoreBevuta, TIPI_DA_CLASSE

cartella = Path(sys.argv[1])
uscita = Path(sys.argv[2])
uscita.mkdir(parents=True, exist_ok=True)
telecamera = TelecameraLocale.model_validate({"id": "telefono", "nome": "Phone", "stanza": "room", "sorgente": "x",
                                              "analizzatori": ["bevuta"], "zone": []})
pers = Personalizzazione.model_validate({"fuso_orario": "Europe/Rome", "anziano": {"nome": "Rosa"}})
percezione = Percezione(POSE["s"], RILEVATORE_PREDEFINITO)
inizio = datetime.datetime(2026, 12, 10, 19, 0, tzinfo=ZoneInfo("Europe/Rome"))
totale = 0
for numero, video in enumerate(sorted(cartella.glob("*.mp4"))):
    cattura = cv2.VideoCapture(str(video))
    fps = cattura.get(cv2.CAP_PROP_FPS)
    passo = fps / 5
    tracker = percezione.nuovo_tracker()
    an = AnalizzatoreBevuta(telecamera, pers)
    fotogrammi = []
    eventi = []
    indice = 0
    prossimo = 0.0
    while True:
        ok, immagine = cattura.read()
        if not ok:
            break
        if indice >= prossimo:
            prossimo = prossimo + passo
            secondi = indice / fps
            ora = inizio + datetime.timedelta(minutes=numero, seconds=secondi)
            oss = percezione.osserva(immagine, tracker, True, "telefono", "room", ora)
            persone = []
            for p in oss.persone:
                persone.append({"id": p.id_traccia, "box": p.box.tolist(), "punti": p.keypoint.tolist()})
            oggetti = []
            for o in oss.oggetti + oss.contenitori_incerti:
                if o.classe in TIPI_DA_CLASSE:
                    oggetti.append({"classe": o.classe, "box": o.box.tolist(), "punteggio": o.confidenza})
            fotogrammi.append({"secondi": round(secondi, 3), "persone": persone, "contenitori": oggetti})
            eventi += an.elabora(oss)
        indice = indice + 1
    eventi += an.fine()
    totale += len(eventi)
    (uscita / (video.stem + ".json")).write_text(json.dumps({"video": video.name, "etichetta": "bevuta",
                                                              "fotogrammi": fotogrammi}))
    print(video.name, "fotogrammi", len(fotogrammi), "bevute trovate", len(eventi),
          [round(e.valori.ml) for e in eventi])
print("TOTALE bevute trovate", totale, "su", numero + 1, "video")
