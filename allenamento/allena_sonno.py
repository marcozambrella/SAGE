"""Ore di sonno, modello (le regole di tara_sonno.py non arrivano al 99%): classificatore ST-GCN su finestre di
scheletri della posa s, come quello delle cadute. Due compiti: "etichette" (i tre stati di casa: dorme, sveglia a
letto, fuori dal letto) o "posture" (sdraiata, seduta, in piedi).

Modello e normalizzazione si importano da casa (casa/casa/casa/classificatore_cadute.py: StGcn, normalizza_finestra),
così a casa basta caricare i pesi. Stessi video, etichette e divisioni di tara_sonno.py; finestre di 2 s a 5 fps (10
istanti), una ogni secondo per validazione e test, una ogni 0,2 s per l'allenamento (più esempi). Gira sulla CPU del
PC in pochi minuti (i dati sono piccoli). Si tiene l'epoca con l'accuratezza migliore sulla validazione; i numeri
finali sono sul test.

Uso: python3 allenamento/allena_sonno.py ../casa runs/sonno etichette|posture
Uscita: <cartella>/sonno_<compito>_s.pt (pesi, classi, lunghezza, fps, secondi, posa) e risultati_<compito>.json.
"""
import copy
import json
import sys
from pathlib import Path

import numpy as np
import torch
from torch import nn

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(sys.argv[1]).resolve() / "casa"))
from casa.classificatore_cadute import StGcn, normalizza_finestra  # noqa: E402

from tara_sonno import FINESTRA_SECONDI, FPS_CASA, NOMI_POSTURE, NOMI_STATI, QUOTA_MINIMA, carica_video  # noqa: E402

CARTELLA_USCITA = Path(sys.argv[2])
COMPITO = sys.argv[3]
NOMI_CLASSI = NOMI_POSTURE
if COMPITO == "etichette":
    NOMI_CLASSI = NOMI_STATI
EPOCHE = 15                 # la migliore sulla validazione arriva presto (posture: epoca 16 di 30, 0,943 già alla 1)
LOTTO = 64
# coppie sinistra/destra dei 17 punti COCO, per lo specchio orizzontale
COPPIE_SPECCHIO = [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10), (11, 12), (13, 14), (15, 16)]


def finestre_del_video(voce: dict, passo: int) -> tuple:
    """Finestre normalizzate (N, T, 17, 3) e classi vere delle finestre con un'etichetta chiara."""
    lunghezza = int(round(FINESTRA_SECONDI * FPS_CASA))
    persona = voce["persona"]
    classi_vere = voce[COMPITO]
    finestre = []
    classi = []
    for fine in range(lunghezza - 1, len(classi_vere), passo):
        inizio = fine - lunghezza + 1
        pezzo = classi_vere[inizio:fine + 1]
        classe = None
        for candidata in range(3):
            if np.mean(pezzo == candidata) >= QUOTA_MINIMA:
                classe = candidata
        if classe is None:
            continue
        presente = persona["presente"][inizio:fine + 1]
        if presente.sum() < lunghezza / 2:
            continue
        box = persona["box"][inizio:fine + 1]
        altezze = box[:, 3] - box[:, 1]
        finestre.append(normalizza_finestra(persona["punti"][inizio:fine + 1].copy(), altezze, presente))
        classi.append(classe)
    return finestre, classi


def dati_della_divisione(video: list, passo: int) -> tuple:
    tutte = []
    classi = []
    for voce in video:
        finestre, classi_video = finestre_del_video(voce, passo)
        tutte.extend(finestre)
        classi.extend(classi_video)
    return torch.from_numpy(np.stack(tutte).astype(np.float32)), torch.tensor(classi)


def specchia(finestre: torch.Tensor) -> torch.Tensor:
    """Metà del lotto girata da sinistra a destra (x cambia segno, i punti sinistri diventano destri)."""
    uscita = finestre.clone()
    da_girare = torch.rand(len(finestre)) < 0.5
    girate = uscita[da_girare]
    girate[:, :, :, 0] = -girate[:, :, :, 0]
    for sinistro, destro in COPPIE_SPECCHIO:
        copia = girate[:, :, sinistro].clone()
        girate[:, :, sinistro] = girate[:, :, destro]
        girate[:, :, destro] = copia
    uscita[da_girare] = girate
    return uscita


def richiamo_medio(matrice: np.ndarray) -> float:
    """Media sulle classi della quota di finestre riconosciute: con pochi "dorme" l'accuratezza la darebbe vinta a chi
    risponde sempre "sveglia"."""
    richiami = []
    for classe in range(len(matrice)):
        totale = matrice[classe].sum()
        if totale > 0:
            richiami.append(matrice[classe, classe] / totale)
    return float(np.mean(richiami))


def punteggio(matrice: np.ndarray) -> float:
    """Per gli stati si sceglie sul richiamo medio, per le posture sull'accuratezza (come nella prima prova)."""
    if COMPITO == "etichette":
        return richiamo_medio(matrice)
    return float(np.trace(matrice)) / matrice.sum()


def confusione(modello: nn.Module, finestre: torch.Tensor, classi: torch.Tensor) -> np.ndarray:
    modello.eval()
    with torch.no_grad():
        predette = modello(finestre).argmax(dim=1)
    matrice = np.zeros((3, 3), dtype=np.int64)
    for vera, predetta in zip(classi.tolist(), predette.tolist()):
        matrice[vera, predetta] += 1
    return matrice


torch.manual_seed(0)
torch.set_num_threads(4)
video = carica_video()
finestre_train, classi_train = dati_della_divisione(video["train"], 1)
finestre_val, classi_val = dati_della_divisione(video["val"], FPS_CASA)
finestre_test, classi_test = dati_della_divisione(video["test"], FPS_CASA)
print("finestre: train", len(classi_train), "val", len(classi_val), "test", len(classi_test), flush=True)
# pesi delle classi contro lo sbilanciamento (pochi "in piedi" e pochi "dorme")
conteggi = torch.bincount(classi_train, minlength=3).float()
pesi_classi = conteggi.sum() / (3 * conteggi.clamp(min=1))
modello = StGcn(3)
ottimizzatore = torch.optim.Adam(modello.parameters(), lr=1e-3, weight_decay=1e-4)
funzione_errore = nn.CrossEntropyLoss(weight=pesi_classi)
migliore = None
for epoca in range(EPOCHE):
    modello.train()
    ordine = torch.randperm(len(classi_train))
    for inizio in range(0, len(ordine), LOTTO):
        indici = ordine[inizio:inizio + LOTTO]
        ottimizzatore.zero_grad()
        errore = funzione_errore(modello(specchia(finestre_train[indici])), classi_train[indici])
        errore.backward()
        ottimizzatore.step()
    matrice_val = confusione(modello, finestre_val, classi_val)
    punteggio_val = punteggio(matrice_val)
    print(f"epoca {epoca + 1}: punteggio val {punteggio_val:.4f}", matrice_val.tolist(), flush=True)
    if migliore is None or punteggio_val > migliore["punteggio_val"]:
        migliore = {"epoca": epoca + 1, "punteggio_val": punteggio_val,
                    "stato": copy.deepcopy(modello.state_dict())}
modello.load_state_dict(migliore["stato"])
matrice_val = confusione(modello, finestre_val, classi_val)
matrice_test = confusione(modello, finestre_test, classi_test)
risultati = {"epoca": migliore["epoca"], "classi": NOMI_CLASSI,
             "accuratezza_val": round(float(np.trace(matrice_val)) / matrice_val.sum(), 4),
             "accuratezza_test": round(float(np.trace(matrice_test)) / matrice_test.sum(), 4),
             "richiamo_medio_val": round(richiamo_medio(matrice_val), 4),
             "richiamo_medio_test": round(richiamo_medio(matrice_test), 4),
             "confusione_val": matrice_val.tolist(), "confusione_test": matrice_test.tolist()}
print(json.dumps(risultati), flush=True)
CARTELLA_USCITA.mkdir(parents=True, exist_ok=True)
lunghezza = int(round(FINESTRA_SECONDI * FPS_CASA))
torch.save({"stato": modello.state_dict(), "classi": NOMI_CLASSI, "lunghezza": lunghezza,
            "informazioni": {"fps": FPS_CASA, "secondi": FINESTRA_SECONDI, "posa": "yolo26s-pose"}},
           CARTELLA_USCITA / ("sonno_" + COMPITO + "_s.pt"))
(CARTELLA_USCITA / ("risultati_" + COMPITO + ".json")).write_text(json.dumps(risultati, indent=1))
