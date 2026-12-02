"""Sonno, regola di Marco (02/12): "se yolo pose vede la persona dentro la box oggetto di un letto la persona sta
dormendo". Quello che misura sono le ore a letto: chi sta seduto sveglio sul letto conta come sonno (va bene così).

Compito per finestra (2 s a 5 fps, una al secondo, come tara_sonno.py): "a letto" contro "fuori dal letto". Il letto
viene da rileva_letti.py (COCO "bed" di yolo26n a 640, un fotogramma al secondo); la persona è la più sicura della posa
s in ogni fotogramma, come in tara_sonno.py. Etichette (validazione e test di tara_sonno.py):
- Charades: a letto = c133 si sveglia nel letto, c134 sdraiato sul letto, c135 seduto nel letto; fuori = c059 seduto
  su una sedia, c122 sdraiato sul divano, c123 seduto sul divano (con anche i video che hanno solo queste);
- GMDCSA-24: Standing e Walking → fuori; Sitting e Sleeping → a letto se la descrizione del video dice "sul letto",
  fuori se dice sul pavimento, per terra o sulla sedia, altrimenti non si usano;
- UR Fall: non si usa (non si sa se la persona sdraiata è sul letto).
Scelte provate, tutte sulla validazione (richiamo medio delle due classi), numeri finali sul test:
- quale box del letto: il più sicuro di tutto il video (il letto non si muove: a casa si trova quando la stanza è
  libera) o il più sicuro visto fino a quel secondo (solo il passato);
- confidenza minima del letto;
- quanto si allarga il box del letto per lato, e quanto in più verso l'alto (chi è sdraiato sta sopra il materasso:
  con la telecamera di lato le sue anche finiscono sopra il bordo alto del box);
- quale parte della persona deve stare dentro: centro del box, anche, caviglie, o una quota dell'area del box.
Finestra a letto se la persona è dentro in almeno metà dei fotogrammi in cui c'è. Senza letto trovato: fuori.
Marco (2/12 sera), contro i falsi "a letto" di chi sta seduto accanto o in piedi davanti al letto: conta solo un box
interno, più piccolo del 25% (lato ×0,75, stesso centro), o del 35% se non basta; le anche devono starci dentro.
Si prova anche con il box interno allargato verso l'alto (metà dell'altezza del letto) e si sceglie sulla validazione.
I 3 minuti di fila dentro il box (sempre Marco) non si misurano qui: le clip durano 30 s.

Uso: python3 allenamento/tara_letto.py runs/sonno/letti.json
"""
import csv
import json
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tara_sonno import (AZIONI_LETTO, CARTELLA_GESTI, CARTELLA_GMDCSA, FINESTRA_SECONDI, FPS_CASA, FUORI,  # noqa: E402
                        QUOTA_MINIMA, VISIBILITA_MINIMA, carica_video, divisioni_charades, persona_per_istante)

A_LETTO = 0
FUORI_DAL_LETTO = 1
AZIONI_FUORI_DAL_LETTO = ["c059", "c122", "c123"]
SEDUTA_SUL_LETTO = r"(sitting|sleeping)( down| position)? (on|in|from) the bed"
SEDUTA_ALTROVE = r"(sitting|sleeping)( down| position)? (on|in|from) the (floor|ground|chair)"
NOMI = ["a letto", "fuori dal letto"]
MODI_DEL_BOX = ["tutto il video", "solo il passato"]
CONFIDENZE_LETTO = [0.05, 0.1, 0.25, 0.4]
MARGINI = [0.0, 0.1, 0.2]          # quota della larghezza e dell'altezza del letto aggiunta per lato
MARGINI_IN_ALTO = [0.0, 0.25, 0.5]  # quota dell'altezza del letto aggiunta in più sopra
# box interni di Marco: margine negativo per lato (lato ×0,75 → -0,125 per parte; ×0,65 → -0,175)
BOX_INTERNI = [("box interno ×0,75", -0.125), ("box interno ×0,65", -0.175)]
PARTI = ["centro", "anche", "caviglie", "area 0,3", "area 0,5", "area 0,7"]


def box_del_letto(rilevazioni: list, confidenza_minima: float, fino_al_secondo: float):
    """Il box del letto più sicuro con almeno quella confidenza visto fino a quel secondo (None se non c'è)."""
    migliore = None
    for rilevazione in rilevazioni:
        if rilevazione["classe"] != "bed" or rilevazione["confidenza"] < confidenza_minima:
            continue
        if rilevazione["secondo"] > fino_al_secondo:
            continue
        if migliore is None or rilevazione["confidenza"] > migliore["confidenza"]:
            migliore = rilevazione
    if migliore is None:
        return None
    return np.array(migliore["box"], dtype=np.float32)


def allarga(box: np.ndarray, margine: float, margine_in_alto: float) -> np.ndarray:
    larghezza = box[2] - box[0]
    altezza = box[3] - box[1]
    return np.array([box[0] - margine * larghezza, box[1] - (margine + margine_in_alto) * altezza,
                     box[2] + margine * larghezza, box[3] + margine * altezza], dtype=np.float32)


def dentro(x: float, y: float, box: np.ndarray) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def media_dei_punti(punti: np.ndarray, indici: list):
    visti = []
    for indice in indici:
        if punti[indice, 2] >= VISIBILITA_MINIMA:
            visti.append(punti[indice, :2])
    if len(visti) == 0:
        return None
    return np.mean(np.stack(visti), axis=0)


def persona_dentro(punti: np.ndarray, box_persona: np.ndarray, letto: np.ndarray, parte: str) -> bool:
    centro_x = float(box_persona[0] + box_persona[2]) / 2
    centro_y = float(box_persona[1] + box_persona[3]) / 2
    if parte == "centro":
        return dentro(centro_x, centro_y, letto)
    if parte == "anche" or parte == "caviglie":
        indici = [11, 12]
        if parte == "caviglie":
            indici = [15, 16]
        punto = media_dei_punti(punti, indici)
        # punti non visti (sotto le coperte): si usa il centro del box
        if punto is None:
            return dentro(centro_x, centro_y, letto)
        return dentro(float(punto[0]), float(punto[1]), letto)
    quota_minima = float(parte.split()[1].replace(",", "."))
    larghezza_comune = min(box_persona[2], letto[2]) - max(box_persona[0], letto[0])
    altezza_comune = min(box_persona[3], letto[3]) - max(box_persona[1], letto[1])
    area_persona = (box_persona[2] - box_persona[0]) * (box_persona[3] - box_persona[1])
    if larghezza_comune <= 0 or altezza_comune <= 0 or area_persona <= 0:
        return False
    return float(larghezza_comune * altezza_comune / area_persona) >= quota_minima


def letto_per_istante_charades(azioni: str, istanti: np.ndarray) -> np.ndarray:
    intervalli = []
    for pezzo in azioni.split(";"):
        parti = pezzo.split()
        if len(parti) == 3:
            intervalli.append((parti[0], float(parti[1]), float(parti[2])))
    etichette = np.full(len(istanti), -1, dtype=np.int64)
    for posizione in range(len(istanti)):
        nel_letto = False
        altrove = False
        for classe, inizio, fine in intervalli:
            if inizio <= istanti[posizione] <= fine:
                if classe in AZIONI_LETTO:
                    nel_letto = True
                if classe in AZIONI_FUORI_DAL_LETTO:
                    altrove = True
        if nel_letto:
            etichette[posizione] = A_LETTO
        elif altrove:
            etichette[posizione] = FUORI_DAL_LETTO
    return etichette


def descrizioni_gmdcsa() -> dict:
    """id del video ("gmdcsa24/Subject 3/ADL/01.mp4") → descrizione in minuscolo (quinta colonna dei csv)."""
    descrizioni = {}
    for percorso_csv in sorted(CARTELLA_GMDCSA.rglob("*.csv")):
        soggetto = percorso_csv.parent.name
        with open(percorso_csv, errors="replace") as file:
            righe = list(csv.reader(file))
        for riga in righe[1:]:
            if len(riga) >= 5:
                chiave = "gmdcsa24/" + soggetto + "/" + percorso_csv.stem + "/" + riga[0].strip()
                descrizioni[chiave] = riga[4].lower()
    return descrizioni


def carica_video_letto() -> dict:
    """divisione → lista di {id, persona, letto}: letto per istante = A_LETTO, FUORI_DAL_LETTO o -1 (non si sa)."""
    video = {"val": [], "test": []}
    scelti = json.loads((CARTELLA_GESTI / "video_scelti.json").read_text())
    divisioni = divisioni_charades()
    for percorso in sorted((CARTELLA_GESTI / "scheletri").rglob("*.npz")):
        identificativo = percorso.name.split(".")[0]
        if divisioni[identificativo] not in video:
            continue
        azioni = scelti[identificativo]["azioni"]
        utile = False
        for classe in AZIONI_LETTO + AZIONI_FUORI_DAL_LETTO:
            if classe in azioni:
                utile = True
        if not utile:
            continue
        persona = persona_per_istante(percorso)
        letto = letto_per_istante_charades(azioni, persona["istanti"])
        video[divisioni[identificativo]].append({"id": "charades/" + identificativo, "persona": persona,
                                                 "letto": letto})
    descrizioni = descrizioni_gmdcsa()
    divisioni_sonno = carica_video()
    for divisione in video:
        for voce in divisioni_sonno[divisione]:
            if not voce["id"].startswith("gmdcsa24"):
                continue
            descrizione = descrizioni.get(voce["id"], "")
            sul_letto = re.search(SEDUTA_SUL_LETTO, descrizione) is not None
            altrove = re.search(SEDUTA_ALTROVE, descrizione) is not None
            letto = np.full(len(voce["etichette"]), -1, dtype=np.int64)
            letto[voce["etichette"] == FUORI] = FUORI_DAL_LETTO
            seduta_o_sdraiata = (voce["etichette"] >= 0) & (voce["etichette"] != FUORI)
            if sul_letto and not altrove:
                letto[seduta_o_sdraiata] = A_LETTO
            if altrove and not sul_letto:
                letto[seduta_o_sdraiata] = FUORI_DAL_LETTO
            video[divisione].append({"id": voce["id"], "persona": voce["persona"], "letto": letto,
                                     "etichette": voce["etichette"]})
    return video


def finestre_a_letto(voce: dict) -> list:
    """(fine della finestra, classe vera) delle finestre con un'etichetta chiara e la persona presente."""
    lunghezza = int(round(FINESTRA_SECONDI * FPS_CASA))
    etichette = voce["letto"]
    risultato = []
    for fine in range(lunghezza - 1, len(etichette), FPS_CASA):
        pezzo = etichette[fine - lunghezza + 1:fine + 1]
        classe = None
        for candidata in [A_LETTO, FUORI_DAL_LETTO]:
            if np.mean(pezzo == candidata) >= QUOTA_MINIMA:
                classe = candidata
        if classe is None:
            continue
        if voce["persona"]["presente"][fine - lunghezza + 1:fine + 1].sum() < lunghezza / 2:
            continue
        risultato.append((fine, classe))
    return risultato


def classe_della_regola(voce: dict, letti: dict, fine: int, modo: str, confidenza: float, margine: float,
                        margine_in_alto: float, parte: str) -> int:
    lunghezza = int(round(FINESTRA_SECONDI * FPS_CASA))
    persona = voce["persona"]
    rilevazioni = letti[voce["id"]]["rilevazioni"]
    fino_al_secondo = float("inf")
    if modo == "solo il passato":
        fino_al_secondo = float(persona["istanti"][fine])
    letto = box_del_letto(rilevazioni, confidenza, fino_al_secondo)
    if letto is None:
        return FUORI_DAL_LETTO
    letto = allarga(letto, margine, margine_in_alto)
    presenti = 0
    dentro_il_letto = 0
    for posizione in range(fine - lunghezza + 1, fine + 1):
        if not persona["presente"][posizione]:
            continue
        presenti += 1
        if persona_dentro(persona["punti"][posizione], persona["box"][posizione], letto, parte):
            dentro_il_letto += 1
    if dentro_il_letto >= presenti / 2:
        return A_LETTO
    return FUORI_DAL_LETTO


def valuta(voci: list, letti: dict, modo: str, confidenza: float, margine: float, margine_in_alto: float,
           parte: str) -> dict:
    confusione = np.zeros((2, 2), dtype=np.int64)
    # i falsi "a letto" per tipo: seduto o sdraiato su sedia o divano (Charades), in piedi o cammina (GMDCSA),
    # seduto o sdraiato su pavimento o sedia (GMDCSA)
    falsi = {"sedia o divano": 0, "in piedi": 0, "pavimento o sedia": 0}
    for voce in voci:
        for fine, classe in finestre_a_letto(voce):
            predetta = classe_della_regola(voce, letti, fine, modo, confidenza, margine, margine_in_alto, parte)
            confusione[classe, predetta] += 1
            if classe == FUORI_DAL_LETTO and predetta == A_LETTO:
                if voce["id"].startswith("charades"):
                    falsi["sedia o divano"] += 1
                elif voce["etichette"][fine] == FUORI:
                    falsi["in piedi"] += 1
                else:
                    falsi["pavimento o sedia"] += 1
    richiami = []
    for classe in range(2):
        if confusione[classe].sum() > 0:
            richiami.append(confusione[classe, classe] / confusione[classe].sum())
    accuratezza = float(np.trace(confusione)) / max(int(confusione.sum()), 1)
    return {"accuratezza": round(accuratezza, 4), "richiamo_medio": round(float(np.mean(richiami)), 4),
            "confusione": confusione.tolist(), "falsi_a_letto": falsi}


if __name__ == "__main__":
    letti = json.loads(Path(sys.argv[1]).read_text())
    video = carica_video_letto()
    voci = {}
    for divisione in ["val", "test"]:
        voci[divisione] = []
        for voce in video[divisione]:
            if voce["id"] in letti:
                voci[divisione].append(voce)
        senza_letto = 0
        for voce in voci[divisione]:
            if box_del_letto(letti[voce["id"]]["rilevazioni"], 0.25, float("inf")) is None:
                senza_letto += 1
        print(f"{divisione}: {len(voci[divisione])} video con i letti cercati, {senza_letto} senza letto a 0,25",
              flush=True)
    migliore = None
    for modo in MODI_DEL_BOX:
        for confidenza in CONFIDENZE_LETTO:
            for margine in MARGINI:
                for margine_in_alto in MARGINI_IN_ALTO:
                    for parte in PARTI:
                        prova = valuta(voci["val"], letti, modo, confidenza, margine, margine_in_alto, parte)
                        if migliore is None or prova["richiamo_medio"] > migliore["richiamo_medio"]:
                            migliore = prova
                            migliore["scelte"] = (modo, confidenza, margine, margine_in_alto, parte)
    print("scelte sulla validazione (box, confidenza, margine, in alto, parte):", migliore, flush=True)
    modo, confidenza, margine, margine_in_alto, parte = migliore["scelte"]
    print("test:", valuta(voci["test"], letti, modo, confidenza, margine, margine_in_alto, parte), flush=True)
    # box interni di Marco: anche dentro, box del letto più sicuro del video; si sceglie confidenza e allargamento in
    # alto sulla validazione
    for nome, margine in BOX_INTERNI:
        migliore = None
        for confidenza in CONFIDENZE_LETTO:
            for margine_in_alto in [0.0, 0.5]:
                prova = valuta(voci["val"], letti, "tutto il video", confidenza, margine, margine_in_alto, "anche")
                if migliore is None or prova["richiamo_medio"] > migliore["richiamo_medio"]:
                    migliore = prova
                    migliore["scelte"] = (confidenza, margine_in_alto)
        print(f"{nome}, scelte sulla validazione (confidenza, in alto):", migliore, flush=True)
        confidenza, margine_in_alto = migliore["scelte"]
        risultato = valuta(voci["test"], letti, "tutto il video", confidenza, margine, margine_in_alto, "anche")
        print(f"{nome}, test:", risultato, flush=True)
    print("righe = vero, colonne = regola, nell'ordine", NOMI, flush=True)
