"""uv run python -m casa --configurazione ... (vedi casa/principale.py). Per la famiglia niente traceback: un errore
inatteso si spiega a parole e si salva in un file (casa/aiuto.py)."""

from casa.aiuto import esegui_con_aiuto
from casa.principale import main

esegui_con_aiuto(main)
