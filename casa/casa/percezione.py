"""Percezione condivisa (D1, D14): per ogni fotogramma di una telecamera un solo passaggio con posa (persone +
scheletro), tracking e, se serve, rilevatore di oggetti. Gli analizzatori leggono solo questa uscita.

Idee riprese dall'Estrattore di ARGO (sicurezza_NN/src/sicurezza/visione.py): il tracker si chiama a mano
fotogramma per fotogramma come fa `.track` di Ultralytics, così i modelli si caricano una volta sola e servono
tutte le telecamere (ogni telecamera ha il suo tracker). La compensazione del movimento della telecamera (GMC) è
spenta: le telecamere di casa sono fisse e in ARGO costava ~11 ms a fotogramma.
"""

import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import datetime
from pathlib import Path
import time

import cv2
import numpy as np

from casa import diagnostica

# posa media (s), scelta di Marco (25/11): con le regole delle cadute ne prende di più (sul test pubblico 21 su 39
# contro 15 della n, stessi falsi allarmi). La n, quasi metà del tempo, quando l'analisi resta indietro (Marco, 08/12:
# cambio automatico in principale.py)
# I modelli YOLO sono esportati in ONNX (Marco, 09/12): con ONNX Runtime sulla CPU di casa circa il 40% più veloci di
# torch, stesse uscite (BENCHMARKS.md). Esportati con dynamic=True: stesso ridimensionamento dell'immagine di prima.
POSE = {"s": "pesi/yolo26s-pose.onnx", "n": "pesi/yolo26n-pose.onnx"}
POSA_PREDEFINITA = POSE["s"]
RILEVATORE_PREDEFINITO = "pesi/yolo26n.onnx"
# TrackTrack (il default di `.track` in Ultralytics 8.4, come in ARGO) con le tracce che nascono e restano più
# facilmente, per non cambiare id nelle cadute: i valori e il perché sono nel file (coordinatore, 09/12)
TRACKER_PREDEFINITO = str(Path(__file__).parent / "tracker_casa.yaml")

# cibi che il rilevatore pre-allenato (COCO) conosce: i nomi sono già in inglese come vuole la web app (D13)
CIBI_COCO = ("banana", "apple", "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake")
# Oggetti del rilevatore pre-allenato (COCO) che servono a bevuta, farmaco e pasto; gli altri si scartano.
CLASSI_OGGETTI = ("bottle", "wine glass", "cup", "bowl", "dining table") + CIBI_COCO

# 0,1 come il default di `.track` (ARGO, D3): il tracker usa anche le persone poco sicure nel secondo passaggio.
CONFIDENZA_MINIMA_PERSONE = 0.1
# Persone viste dalla posa anche senza una traccia confermata (il tracker vuole 3 fotogrammi per confermarla): di
# notte, con un fotogramma ogni 3 s, dicono se qualcuno è comparso o sparito; servono anche alla posa di controllo
# dell'inattività. 0,6 come track_high_thresh di TrackTrack: le persone sicure per il tracker.
CONFIDENZA_PERSONA_VISTA = 0.6
CONFIDENZA_MINIMA_OGGETTI = 0.25
# Contenitori anche poco sicuri, solo per cercarli vicino alla testa intorno al gesto della bevuta: alla bocca la mano
# li copre e il rilevatore li vede con confidenza 0,05-0,16 (agente di allenamento su Charades, 25/11)
CLASSI_CONTENITORI = ("bottle", "wine glass", "cup")
CONFIDENZA_MINIMA_CONTENITORI = 0.05

# Foto di prova degli eventi: JPEG piccolo (va nel JSON dell'evento, negli avvisi e in History della web app).
LATO_MASSIMO_FOTO = 640
QUALITA_FOTO = 70


@dataclass
class Persona:
    id_traccia: int
    box: np.ndarray        # x1, y1, x2, y2 in pixel
    confidenza: float
    keypoint: np.ndarray   # (17, 3): x, y in pixel e visibilità, ordine COCO


@dataclass
class Oggetto:
    classe: str            # nome COCO, es. "bottle"
    box: np.ndarray        # x1, y1, x2, y2 in pixel
    confidenza: float


@dataclass
class Osservazione:
    """Quello che la percezione ha visto in un fotogramma di una telecamera."""

    telecamera_id: str
    stanza: str
    ora: datetime.datetime  # ora vera della casa, con fuso orario
    immagine: np.ndarray    # BGR: per le foto di prova e per i controlli in pixel (es. livello della bevuta)
    persone: list[Persona]
    oggetti: list[Oggetto]
    # contenitori con confidenza da 0,05 a 0,25 (sotto la soglia di `oggetti`): solo per la regola dei gesti
    contenitori_incerti: list[Oggetto] = field(default_factory=list)
    # tutte le persone della posa da CONFIDENZA_PERSONA_VISTA in su, anche senza traccia (id_traccia -1); None se la
    # percezione non le dà (quelle finte dei test): allora contano le persone tracciate
    persone_rilevate: list[Persona] | None = None


class Percezione:
    """Tiene caricati i modelli. Il rilevatore di oggetti si carica solo se qualche telecamera ne ha bisogno. Si
    possono caricare più pose (carica_posa) e passare dall'una all'altra (usa_posa) senza ricaricarle."""

    def __init__(self, percorso_posa: str = POSA_PREDEFINITA, percorso_rilevatore: str | None = None,
                 tracker: str = TRACKER_PREDEFINITO, lato_immagine: int = 640):
        from ultralytics import YOLO  # lento da importare: solo quando serve davvero

        self.posa = YOLO(percorso_posa, task="pose")
        self.percorso_posa = percorso_posa   # la posa in uso
        self.pose = {percorso_posa: self.posa}
        self.rilevatore = None
        if percorso_rilevatore is not None:
            self.rilevatore = YOLO(percorso_rilevatore, task="detect")
        self.percorso_tracker = tracker
        self.lato_immagine = lato_immagine
        # il rilevatore di oggetti gira qui mentre la posa gira nel thread principale (osserva)
        self.thread_oggetti = ThreadPoolExecutor(max_workers=1)

    def carica_posa(self, percorso_posa: str) -> None:
        from ultralytics import YOLO

        self.pose[percorso_posa] = YOLO(percorso_posa, task="pose")

    def carica_rilevatore(self, percorso_rilevatore: str) -> None:
        """Impostazioni cambiate mentre gira: una telecamera nuova vuole gli oggetti e prima nessuna li voleva."""
        from ultralytics import YOLO

        self.rilevatore = YOLO(percorso_rilevatore, task="detect")

    def usa_posa(self, percorso_posa: str) -> None:
        self.posa = self.pose[percorso_posa]
        self.percorso_posa = percorso_posa

    def nuovo_tracker(self):
        """Un tracker nuovo per ogni telecamera, come `.track` al primo fotogramma di un video."""
        from ultralytics.trackers.track import TRACKER_MAP
        from ultralytics.utils import YAML, IterableSimpleNamespace
        from ultralytics.utils.checks import check_yaml

        impostazioni = IterableSimpleNamespace(**YAML.load(check_yaml(self.percorso_tracker)))
        impostazioni.device = "cpu"
        if hasattr(impostazioni, "gmc_method"):
            impostazioni.gmc_method = "none"  # telecamere fisse
        return TRACKER_MAP[impostazioni.tracker_type](args=impostazioni)

    def posa_del_fotogramma(self, immagine: np.ndarray):
        return self.posa.predict(immagine, conf=CONFIDENZA_MINIMA_PERSONE, imgsz=self.lato_immagine, device="cpu",
                                 verbose=False)[0]

    def persone(self, immagine: np.ndarray, tracker) -> list[Persona]:
        """Posa + tracking: solo le persone con una traccia confermata."""
        return self.persone_tracciate(self.posa_del_fotogramma(immagine), tracker, immagine)

    def persone_senza_tracker(self, immagine: np.ndarray) -> list[Persona]:
        """Solo la posa, senza toccare il tracker: per la posa di controllo dell'inattività e per cercare di notte il
        momento in cui qualcuno è comparso o sparito (principale.py)."""
        return persone_rilevate(self.posa_del_fotogramma(immagine))

    def persone_tracciate(self, risultato, tracker, immagine: np.ndarray) -> list[Persona]:
        # stessa logica di ultralytics.trackers.track.on_predict_postprocess_end
        tracce = tracker.update(risultato.boxes.cpu().numpy(), risultato.orig_img)
        persone = []
        if len(tracce) == 0:
            return persone
        # ultima colonna: indice della persona nel risultato della posa; prime 4: box del tracker
        indici = tracce[:, -1].astype(int)
        keypoint = risultato.keypoints.data.cpu().numpy()
        # il box previsto dal tracker può uscire dall'immagine: si ritaglia come fa `.track` (Results.update)
        altezza = immagine.shape[0]
        larghezza = immagine.shape[1]
        box = tracce[:, 0:4].astype(np.float32)
        box[:, [0, 2]] = np.clip(box[:, [0, 2]], 0, larghezza)
        box[:, [1, 3]] = np.clip(box[:, [1, 3]], 0, altezza)
        for riga in range(len(tracce)):
            indice = indici[riga]
            persona = Persona(
                id_traccia=int(tracce[riga, 4]),
                box=box[riga],
                confidenza=float(tracce[riga, 5]),
                keypoint=keypoint[indice],
            )
            persone.append(persona)
        return persone

    def oggetti(self, immagine: np.ndarray) -> list[Oggetto]:
        """Contenitori, ciotole e tavoli del rilevatore pre-allenato (D14): da 0,25 in su, i contenitori da 0,05."""
        risultato = self.rilevatore.predict(immagine, conf=CONFIDENZA_MINIMA_CONTENITORI, imgsz=self.lato_immagine,
                                            device="cpu", verbose=False)[0]
        box = risultato.boxes.xyxy.cpu().numpy()
        classi = risultato.boxes.cls.int().cpu().numpy()
        confidenze = risultato.boxes.conf.cpu().numpy()
        oggetti = []
        for indice in range(len(box)):
            nome = risultato.names[int(classi[indice])]
            confidenza = float(confidenze[indice])
            sicuro = nome in CLASSI_OGGETTI and confidenza >= CONFIDENZA_MINIMA_OGGETTI
            if sicuro or nome in CLASSI_CONTENITORI:
                oggetti.append(Oggetto(nome, box[indice], confidenza))
        return oggetti

    def osserva(self, immagine: np.ndarray, tracker, con_oggetti: bool, telecamera_id: str, stanza: str,
                ora: datetime.datetime) -> Osservazione:
        # i tempi di ogni modello per la modalità prova (diagnostica.py)
        partenza = time.perf_counter()
        # gli oggetti in un altro thread mentre gira la posa: torch e ONNX Runtime lasciano il GIL e i 4 core si usano
        # meglio. Posa n e oggetti su un video pubblico 1080p: con torch 155 ms a fotogramma uno dopo l'altro, 141
        # insieme; con ONNX Runtime 106-117 in fila, 99-102 insieme (profili del 09/12)
        futuro_oggetti = None
        if con_oggetti:
            futuro_oggetti = self.thread_oggetti.submit(self.oggetti, immagine)
        risultato = self.posa_del_fotogramma(immagine)
        dopo_la_posa = time.perf_counter()
        persone = self.persone_tracciate(risultato, tracker, immagine)
        dopo_il_tracker = time.perf_counter()
        diagnostica.tempi["posa_ms"] = round((dopo_la_posa - partenza) * 1000, 1)
        diagnostica.tempi["tracker_ms"] = round((dopo_il_tracker - dopo_la_posa) * 1000, 1)
        oggetti = []
        contenitori_incerti = []
        if futuro_oggetti is not None:
            for oggetto in futuro_oggetti.result():
                if oggetto.confidenza >= CONFIDENZA_MINIMA_OGGETTI:
                    oggetti.append(oggetto)
                else:
                    contenitori_incerti.append(oggetto)
            # quanto si è aspettato il rilevatore dopo la posa e il tracker
            diagnostica.tempi["attesa_oggetti_ms"] = round((time.perf_counter() - dopo_il_tracker) * 1000, 1)
        return Osservazione(telecamera_id, stanza, ora, immagine, persone, oggetti, contenitori_incerti,
                            persone_rilevate(risultato))


def persone_rilevate(risultato) -> list[Persona]:
    """Le persone del risultato della posa da CONFIDENZA_PERSONA_VISTA in su, senza traccia (id_traccia -1)."""
    box = risultato.boxes.xyxy.cpu().numpy()
    confidenze = risultato.boxes.conf.cpu().numpy()
    persone = []
    if len(box) == 0:
        return persone
    keypoint = risultato.keypoints.data.cpu().numpy()
    for indice in range(len(box)):
        confidenza = float(confidenze[indice])
        if confidenza >= CONFIDENZA_PERSONA_VISTA:
            persone.append(Persona(-1, box[indice].astype(np.float32), confidenza, keypoint[indice]))
    return persone


def foto_prova(immagine: np.ndarray, lato_massimo: int = LATO_MASSIMO_FOTO) -> str:
    """JPEG piccolo in base64 per il campo foto_prova degli eventi (e, più piccolo, per le foto della clip)."""
    altezza = immagine.shape[0]
    larghezza = immagine.shape[1]
    lato = max(altezza, larghezza)
    if lato > lato_massimo:
        scala = lato_massimo / lato
        nuova_dimensione = (round(larghezza * scala), round(altezza * scala))
        immagine = cv2.resize(immagine, nuova_dimensione, interpolation=cv2.INTER_AREA)
    riuscito, dati_jpeg = cv2.imencode(".jpg", immagine, [cv2.IMWRITE_JPEG_QUALITY, QUALITA_FOTO])
    if not riuscito:
        raise RuntimeError("evidence photo could not be encoded as JPEG")
    return base64.b64encode(dati_jpeg.tobytes()).decode("ascii")
