"""Sonno, regola di Marco (02/12): "se yolo pose vede la persona dentro la box oggetto di un letto la persona sta
dormendo". Qui si trovano i letti (COCO "bed", e "couch" per confronto) nei video di validazione e test di
tara_letto.py, con lo stesso rilevatore di oggetti di casa (yolo26n a 640), su un fotogramma al secondo: il letto non si
muove, quindi non serve guardarlo più spesso.

Fonti, un video alla volta, cancellato subito dopo (resta solo il json):
- Charades: dallo zip ufficiale con remotezip (legge solo il video che serve);
- GMDCSA24: da Kaggle (`ambatipallisahasra/gmdcsa24`), un file alla volta.

Uso: PYTHONPATH=<cartella con remotezip> python3 allenamento/rileva_letti.py <yolo26n.pt> runs/sonno/letti.json
"""
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import cv2
from remotezip import RemoteZip
from ultralytics import YOLO

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tara_letto import carica_video_letto  # noqa: E402

ZIP_CHARADES = "https://ai2-public-datasets.s3-us-west-2.amazonaws.com/charades/Charades_v1_480.zip"
KAGGLE_GMDCSA = "ambatipallisahasra/gmdcsa24"
CARTELLA_GMDCSA_KAGGLE = "ekramalam-GMDCSA24-A-Dataset-for-Human-Fall-Detection-in-Videos-d3edb5d"
CLASSI_LETTO = {59: "bed", 57: "couch"}
CONFIDENZA_SALVATA = 0.05
CARTELLA_TEMPORANEA = Path("runs/sonno/temporanei")


def scarica_da_kaggle(dataset: str, file_nel_dataset: str) -> Path:
    """Un file di un dataset Kaggle nella cartella temporanea. La CLI lo mette nelle sue sottocartelle, a volte
    zippato."""
    subprocess.run(["kaggle", "datasets", "download", dataset, "-f", file_nel_dataset, "-p",
                    str(CARTELLA_TEMPORANEA), "--force"], check=True, capture_output=True, timeout=600)
    scaricato = CARTELLA_TEMPORANEA / file_nel_dataset
    if not scaricato.exists():
        scaricato = CARTELLA_TEMPORANEA / Path(file_nel_dataset).name
    compresso = scaricato.parent / (scaricato.name + ".zip")
    if compresso.exists():
        with zipfile.ZipFile(compresso) as archivio:
            archivio.extractall(scaricato.parent)
        compresso.unlink()
    return scaricato


def fotogrammi_del_video(percorso: Path) -> list:
    """(secondo, immagine) di un fotogramma al secondo, letti in ordine."""
    lettore = cv2.VideoCapture(str(percorso))
    fps = lettore.get(cv2.CAP_PROP_FPS)
    if fps <= 0:
        fps = 30.0
    passo = max(int(round(fps)), 1)
    risultato = []
    numero = 0
    while True:
        # grab legge senza convertire l'immagine: si converte solo il fotogramma che serve (più veloce)
        if not lettore.grab():
            break
        if numero % passo == 0:
            letto, immagine = lettore.retrieve()
            if letto:
                risultato.append((numero / fps, immagine))
        numero += 1
    lettore.release()
    return risultato


def letti_nei_fotogrammi(rilevatore: YOLO, fotogrammi: list) -> list:
    rilevazioni = []
    for secondo, immagine in fotogrammi:
        risultato = rilevatore.predict(immagine, imgsz=640, conf=CONFIDENZA_SALVATA, device="cpu", verbose=False)[0]
        for indice in range(len(risultato.boxes)):
            classe = int(risultato.boxes.cls[indice])
            if classe not in CLASSI_LETTO:
                continue
            box = []
            for valore in risultato.boxes.xyxy[indice].tolist():
                box.append(round(valore, 1))
            rilevazioni.append({"secondo": round(secondo, 2), "classe": CLASSI_LETTO[classe], "box": box,
                                "confidenza": round(float(risultato.boxes.conf[indice]), 3)})
    return rilevazioni


rilevatore = YOLO(sys.argv[1])
uscita = Path(sys.argv[2])
CARTELLA_TEMPORANEA.mkdir(parents=True, exist_ok=True)
(uscita.parent / "anteprime").mkdir(parents=True, exist_ok=True)
letti = {}
if uscita.exists():
    letti = json.loads(uscita.read_text())
video = carica_video_letto()
voci = video["val"] + video["test"]
with RemoteZip(ZIP_CHARADES) as zip_charades:
    for voce in voci:
        identificativo = voce["id"]
        if identificativo in letti:
            continue
        fonte = identificativo.split("/")[0]
        if fonte == "charades":
            nome = identificativo.split("/")[1] + ".mp4"
            percorso = CARTELLA_TEMPORANEA / nome
            percorso.write_bytes(zip_charades.read("Charades_v1_480/" + nome))
            fotogrammi = fotogrammi_del_video(percorso)
            percorso.unlink()
        else:
            relativo = identificativo[len("gmdcsa24/"):]
            percorso = scarica_da_kaggle(KAGGLE_GMDCSA, CARTELLA_GMDCSA_KAGGLE + "/" + relativo)
            fotogrammi = fotogrammi_del_video(percorso)
            percorso.unlink()
        if len(fotogrammi) == 0:
            print(identificativo, "nessun fotogramma letto", flush=True)
            continue
        altezza, larghezza = fotogrammi[0][1].shape[:2]
        # un fotogramma per video, per guardare a occhio dove sono i letti
        anteprima = uscita.parent / "anteprime" / (identificativo.replace("/", "__") + ".jpg")
        cv2.imwrite(str(anteprima), fotogrammi[len(fotogrammi) // 2][1])
        letti[identificativo] = {"larghezza": larghezza, "altezza": altezza, "secondi": len(fotogrammi),
                                 "rilevazioni": letti_nei_fotogrammi(rilevatore, fotogrammi)}
        uscita.write_text(json.dumps(letti))
        trovati = 0
        for rilevazione in letti[identificativo]["rilevazioni"]:
            if rilevazione["classe"] == "bed" and rilevazione["confidenza"] >= 0.25:
                trovati += 1
        print(identificativo, f"{len(fotogrammi)} fotogrammi, letto (≥0,25) in {trovati}", flush=True)
