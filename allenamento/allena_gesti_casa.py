"""Modello dei gesti sui video di Marco (10/12: "alleniamo sui video fatti in casa"): dato un gesto mano alla bocca
trovato dalla regola (scheletro.py), dice se è una bevuta, una pillola, un boccone o niente (gesto finto).

Dati: le cartelle di estrai_gesti_casa.py, una per tipo di gesto (bevute_*, pillole_*, bocconi_*, finti_*): ogni video ha un
solo tipo di gesto, come da copione, quindi ogni gesto del video prende quell'etichetta, tranne quelli con un
contenitore alla bocca, che sono bevute (la pillola si prende con l'acqua).
Ingresso del modello: dieci misure del gesto (casa/gesti.py, le stesse di SAGE Home) dallo scheletro da 1 s prima a 1 s dopo, centrato tra
le spalle e diviso per la larghezza delle spalle. Modello: regressione logistica (pochi esempi: niente di più grande). Prova: lascia fuori un video alla volta
(i video lunghi a pezzi da 20 s).

Uso: python allenamento/allena_gesti_casa.py <cartella con le sottocartelle> pesi/gesti_casa.json
"""

import json
import sys
from pathlib import Path

import numpy as np
import torch

from casa.gesti import SECONDI_INTORNO, misure_del_gesto, scheletro_normalizzato
from casa.percezione import Persona
from casa.scheletro import mano_alla_bocca, oggetto_alla_testa

TIPI = {"bevute": "bevuta", "pillole": "pillola", "bocconi": "boccone", "finti": "niente"}
SECONDI_GESTO = 0.8
SECONDI_PER_PEZZO = 20.0
QUOTA_BEVUTA = 0.5       # quota di fotogrammi del gesto con un contenitore alla testa per chiamarlo bevuta


def persona_di(p: dict) -> Persona:
    return Persona(p["id"], np.array(p["box"], np.float32), 1.0, np.array(p["punti"], np.float32))


def persona_principale(fotogramma: dict) -> dict | None:
    """La persona con il box più grande: nei video del copione c'è solo Marco."""
    scelta = None
    area_scelta = 0.0
    for p in fotogramma["persone"]:
        box = p["box"]
        area = (box[2] - box[0]) * (box[3] - box[1])
        if area > area_scelta:
            scelta = p
            area_scelta = area
    return scelta


def gesti_del_video(fotogrammi: list) -> list:
    """(indice di inizio, indice di fine) dei gesti mano alla bocca lunghi almeno SECONDI_GESTO."""
    gesti = []
    inizio = None
    fine = None
    for indice in range(len(fotogrammi)):
        p = persona_principale(fotogrammi[indice])
        alla_bocca = p is not None and mano_alla_bocca(persona_di(p))
        if alla_bocca:
            if inizio is None:
                inizio = indice
            fine = indice
        elif inizio is not None:
            gesti.append((inizio, fine))
            inizio = None
    if inizio is not None:
        gesti.append((inizio, fine))
    lunghi = []
    for inizio, fine in gesti:
        if fotogrammi[fine]["secondi"] - fotogrammi[inizio]["secondi"] >= SECONDI_GESTO:
            lunghi.append((inizio, fine))
    return lunghi


def caratteristiche(fotogrammi: list, inizio: int, fine: int) -> np.ndarray | None:
    """Le dieci misure del gesto (casa/gesti.py) da 1 s prima a 1 s dopo."""
    t0 = fotogrammi[inizio]["secondi"] - SECONDI_INTORNO
    t1 = fotogrammi[fine]["secondi"] + SECONDI_INTORNO
    scheletri = []
    con_contenitore = 0
    nel_gesto = 0
    for indice in range(len(fotogrammi)):
        fotogramma = fotogrammi[indice]
        if fotogramma["secondi"] < t0 or fotogramma["secondi"] > t1:
            continue
        p = persona_principale(fotogramma)
        if p is None:
            continue
        scheletro = scheletro_normalizzato(np.array(p["punti"], np.float32))
        if scheletro is not None:
            scheletri.append(scheletro)
        if inizio <= indice <= fine:
            nel_gesto = nel_gesto + 1
            for o in fotogramma["contenitori"]:
                if oggetto_alla_testa(persona_di(p), np.array(o["box"], np.float32)):
                    con_contenitore = con_contenitore + 1
                    break
    durata = fotogrammi[fine]["secondi"] - fotogrammi[inizio]["secondi"]
    quota_contenitore = con_contenitore / max(nel_gesto, 1)
    return misure_del_gesto(scheletri, durata, quota_contenitore)


def leggi_dati(cartella: Path) -> tuple[list, list, list]:
    esempi = []
    etichette = []
    video = []
    for sottocartella in sorted(cartella.iterdir()):
        tipo = None
        for prefisso in TIPI:
            if sottocartella.name.startswith(prefisso):
                tipo = TIPI[prefisso]
        if tipo is None:
            continue
        for file in sorted(sottocartella.glob("*.json")):
            fotogrammi = json.loads(file.read_text())["fotogrammi"]
            for inizio, fine in gesti_del_video(fotogrammi):
                esempio = caratteristiche(fotogrammi, inizio, fine)
                if esempio is None:
                    continue
                esempi.append(esempio)
                # un contenitore alla bocca è una bevuta anche nei video delle pillole (la pillola si prende con
                # l'acqua) e dei pasti: l'ultima caratteristica è la quota di fotogrammi con il contenitore alla testa.
                # Non basta un fotogramma: nei bocconi e nei gesti finti il rilevatore vede per un attimo una "cup"
                if esempio[-1] >= QUOTA_BEVUTA:
                    etichette.append("bevuta")
                else:
                    etichette.append(tipo)
                # i video lunghi (un pasto, i gesti finti) contano come pezzi da SECONDI_PER_PEZZO: lasciando fuori un
                # video intero non resterebbe nessun esempio di quel tipo
                pezzo = int(fotogrammi[inizio]["secondi"] // SECONDI_PER_PEZZO)
                video.append(sottocartella.name + "/" + file.stem + "/" + str(pezzo))
    return esempi, etichette, video


def allena(x: np.ndarray, y: np.ndarray, classi: int) -> tuple:
    media = x.mean(axis=0)
    scarto = x.std(axis=0) + 1e-6
    ingresso = torch.tensor((x - media) / scarto)
    obiettivo = torch.tensor(y)
    modello = torch.nn.Linear(x.shape[1], classi)
    ottimizzatore = torch.optim.Adam(modello.parameters(), lr=0.01, weight_decay=1e-2)
    # più peso ai tipi con meno esempi (le pillole sono meno delle bevute)
    conteggi = np.bincount(y, minlength=classi).astype(np.float32)
    pesi_classi = torch.tensor(conteggi.sum() / (classi * np.maximum(conteggi, 1)))
    perdita = torch.nn.CrossEntropyLoss(weight=pesi_classi)
    for passo in range(500):
        ottimizzatore.zero_grad()
        valore = perdita(modello(ingresso), obiettivo)
        valore.backward()
        ottimizzatore.step()
    return modello, media, scarto


def predici(modello, media: np.ndarray, scarto: np.ndarray, x: np.ndarray) -> np.ndarray:
    with torch.no_grad():
        return modello(torch.tensor((x - media) / scarto)).argmax(dim=1).numpy()


def main() -> None:
    cartella = Path(sys.argv[1])
    uscita = Path(sys.argv[2])
    esempi, etichette, video = leggi_dati(cartella)
    nomi = sorted(set(etichette))
    print("gesti per tipo:", {nome: etichette.count(nome) for nome in nomi})
    if len(nomi) < 2:
        print("servono almeno due tipi di gesto: per ora ci sono solo", nomi)
        return
    x = np.stack(esempi)
    y = np.array([nomi.index(e) for e in etichette])
    # prova: lascia fuori un video alla volta (i gesti dello stesso video si somigliano)
    giusti = 0
    confusione = np.zeros((len(nomi), len(nomi)), int)
    for escluso in sorted(set(video)):
        dentro = np.array([v != escluso for v in video])
        modello, media, scarto = allena(x[dentro], y[dentro], len(nomi))
        previsti = predici(modello, media, scarto, x[~dentro])
        for vero, previsto in zip(y[~dentro], previsti):
            confusione[vero, previsto] += 1
            giusti += int(vero == previsto)
    print("giusti lasciando fuori un video alla volta:", giusti, "su", len(y))
    print("righe = vero, colonne = previsto:", nomi)
    print(confusione)
    modello, media, scarto = allena(x, y, len(nomi))
    # JSON per SAGE Home (casa/gesti.py, ModelloGesti): bastano numpy e pochi numeri
    dati = {"classi": nomi, "pesi": modello.weight.detach().numpy().tolist(),
            "bias": modello.bias.detach().numpy().tolist(), "media": media.tolist(), "scarto": scarto.tolist()}
    uscita.write_text(json.dumps(dati))
    print("pesi salvati in", uscita)


if __name__ == "__main__":
    main()
