"""uv run python -m casa --configurazione ... (vedi casa/principale.py). Per la famiglia niente traceback: un errore
inatteso si spiega a parole e si salva in un file (casa/aiuto.py)."""

import os

# Ultralytics zitto (solo gli errori): con i modelli ONNX scriverebbe "Loading ... for ONNX Runtime inference" e
# "Using ONNX Runtime ..." nella finestra della famiglia. Va detto prima che Ultralytics si carichi.
os.environ["YOLO_VERBOSE"] = "False"

from casa.aiuto import esegui_con_aiuto  # noqa: E402
from casa.principale import main  # noqa: E402

esegui_con_aiuto(main)
