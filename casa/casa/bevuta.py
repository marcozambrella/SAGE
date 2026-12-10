"""Bevuta: ml dalla percentuale di altezza (D9, scelta di Marco), senza correzioni per la forma del contenitore.

    ml = livello_sceso_px / altezza_contenitore_px × capienza_ml

Esempio di Marco: scende 10 px su una bottiglia alta 100 px da 2 L → 10% → 200 ml.
Le percentuali si misurano sul contenitore nello stesso fotogramma, così non conta se è più lontano o più vicino
(Marco, 24/11). Se il contenitore è uno della personalizzazione si manda il suo contenitore_id e il backend ricalcola i
ml con la sua capienza. Il livello si trova SOLO con un controllo sui pixel: niente modelli del liquido (Marco, 24/11).

Ogni contenitore ha una sua traccia (coordinatore, 09/12: la prima cosa che non andava nella prova a casa), dal tavolo
alla bocca e ritorno:
- tracce dei contenitori: un box del rilevatore segue la traccia con IoU ≥ 0,3; una traccia nasce da un box sicuro
  (≥ 0,25) e si tiene anche con box incerti (da 0,1); i box ancora più incerti vicino alla testa servono solo al gesto;
- tipo dai voti (somma delle confidenze di ogni classe vista) e dalla forma: una "cup" alta e stretta è una bottiglia;
- livello solo sul contenitore appoggiato e fermo, non in mano: le righe del contenitore di prima (fermo prima che
  qualcuno lo prenda) e di dopo (di nuovo fermo dopo il sorso), allineate entro ±4 righe; il calo è la fascia di righe
  di fila che è cambiata, e non vale se sono cambiate anche righe fuori dalla fascia (contenitore girato, luce,
  qualcosa davanti). Se la fascia non si trova si prova la riga del liquido in ogni fotogramma (aria sopra, liquido
  sotto: frazione_piena_dai_pixel);
- gesto: la regola dei gesti (scheletro.py, Marco 25/11) con un polso vicino al naso, che tollera un fotogramma o due
  in cui la posa perde il polso, e un contenitore vicino alla testa intorno al gesto; oppure, senza vedere il
  contenitore alla bocca (seconda prova a casa, 09/12: una bottiglia trasparente inclinata e coperta dalla mano il
  rilevatore non la vede), un contenitore che la mano ha preso dal suo posto ed è ancora via, a portata della persona.
  Ogni gesto mentre il contenitore è via è un sorso;
- rimesso giù: la stessa traccia di nuovo ferma, o una traccia nata dopo il gesto, ferma e a portata (spostato il
  contenitore il rilevatore lo vede come una traccia nuova); tra più candidati quella di altezza più simile;
- se il livello non si misura, i ml si stimano dai sorsi (Marco, 08/12): 20 ml a sorso, al massimo 100 ml, con
  "stimato" (il backend non li ricalcola), senza dimezzare la confidenza (una stima bassa non è una bevuta meno sicura);
- confidenza dalle prove pubbliche (CONFIDENZA_SORSO).
"""

from dataclasses import dataclass, field
import datetime
import statistics
import uuid

import cv2
import numpy as np

from contratti.configurazione import Contenitore, Personalizzazione, TelecameraLocale
from contratti.eventi import EventoBevuta, Fonte, ValoriBevuta

from casa.ferme import sovrapposizione
from casa.percezione import Osservazione, Oggetto, Persona, foto_prova
from casa.scheletro import (SECONDI_BUCO_DEL_GESTO, SECONDI_INTORNO_AL_GESTO, Gesto, VistaOggetto, alza_la_massima,
                            distanza_dal_box, gesto_dopo, mano_alla_bocca, massime_delle_viste, misura,
                            oggetto_alla_testa, polsi, vicino_alla_persona, viste_recenti)
from casa.zone import dentro_zona, zone_del_tipo

# classe del rilevatore pre-allenato (COCO) → tipi di contenitore compatibili, nell'ordine in cui si cercano nella
# personalizzazione ("cup" in COCO comprende anche i bicchieri d'acqua)
TIPI_DA_CLASSE = {"bottle": ["bottiglia"], "wine glass": ["bicchiere"], "cup": ["tazza", "bicchiere"]}
# capienza se il contenitore non è nella personalizzazione (il backend tiene i ml del programma di casa)
CAPIENZA_PREDEFINITA = {"bottiglia": 1500, "bicchiere": 250, "tazza": 300}

FRAZIONE_SPALLE_CONTENITORE = 0.3  # mano a meno di così (× larghezza spalle) dal contenitore: lo tiene in mano
SECONDI_FINE_SORSO = 2.0           # contenitore lontano dalla bocca da tanto: sorso finito
SECONDI_ATTESA_DOPO = 60.0         # tempo massimo per misurare il livello dopo il sorso (si aspetta che lo appoggi)
MISURE_PER_LIVELLO = 5             # mediana di tante misure, prima e dopo

# Tracce dei contenitori (coordinatore, 09/12)
SOVRAPPOSIZIONE_STESSO_CONTENITORE = 0.3
# Se i box si sovrappongono poco (una bottiglia è stretta: 10 px di scarto bastano) vale anche la vicinanza: centro a
# meno di così (× altezza) dall'ultimo box o dal posto da fermo, e altezza simile. Prova a casa 10/12: senza, una sola
# bottiglia diventava 27 contenitori diversi e il livello non si confrontava mai.
DISTANZA_STESSO_CONTENITORE = 0.5
RAPPORTO_ALTEZZE_STESSO_CONTENITORE = 1.3
CONFIDENZA_PER_NASCERE = 0.25      # come CONFIDENZA_MINIMA_OGGETTI della percezione
CONFIDENZA_PER_RESTARE = 0.1
SPOSTAMENTO_FERMO = 0.05           # il box si è spostato meno di così (× la sua altezza) dal fotogramma prima: fermo
SECONDI_PER_DIMENTICARE = 120.0    # una traccia non vista da tanto (e senza sorsi) si dimentica
SECONDI_PRESO_PRIMA_DEL_SORSO = 30.0   # il contenitore lasciato dal suo posto al massimo tanto prima del sorso
# Forma: una "cup" con il box alto almeno due volte la larghezza è una bottiglia. Bottiglie d'acqua da 0,5 e 1,5 L
# sono alte da 3 a 4 volte la larghezza, bicchieri e tazze da 1 a 1,5 volte (i calici, "wine glass", restano calici)
ALTA_E_STRETTA = 2.0
# Confidenza dalle prove (coordinatore, 09/12), MAI dalla prova a casa:
# - mano alla bocca con un contenitore vicino alla testa: su Charades (test) il 37% dei tratti della regola era una
#   bevuta vera (BENCHMARKS.md, "Gestures");
# - calo trovato confrontando il contenitore fermo prima e dopo: su bottiglie ferme di un video pubblico 5 cali falsi
#   su 85 confronti (BENCHMARKS.md, "Drinks"). La bevuta è sbagliata solo se sbagliano tutti e due:
#   1 - 0,63 × 5/85 = 0,96.
# La riga del liquido in ogni fotogramma e la stima dai sorsi non hanno una misura dei falsi: restano a 0,37. Quanto
# bene il rilevatore vede la tazza non conta: alla bocca la vede a 0,05-0,16 anche quando è una bevuta vera. Nemmeno
# vederla alla bocca conta: su Charades (1064 video, analizzatore intero) i sorsi col contenitore visto alla testa
# erano giusti nel 45-46% dei casi, quelli col solo contenitore preso dalla mano nel 47% (BENCHMARKS.md, "Drinks").
CONFIDENZA_SORSO = 0.37
CALI_FALSI = 5 / 85
# Un contenitore preso: toccato da una mano (in_mano) al massimo SECONDI_INTORNO_AL_GESTO prima di lasciare il suo
# posto, così una persona che ci passa davanti e lo copre non lo "prende". Rimesso giù: mai una traccia alta più del
# doppio o meno della metà (un bicchiere è alto 10-12 cm, una bottiglia da 1,5 L 30-33 cm)
RAPPORTO_ALTEZZE_MASSIMO = 2.0
# Stima dai sorsi quando il livello non si misura (Marco, 08/12; 25 ml dal 10/12)
ML_A_SORSO = 25
ML_MASSIMI_STIMATI = 100
# Acqua dal livello (Marco, 10/12): da bottiglia piena fino all'ultimo livello visto, calcolato alla fine. Un livello
# per ogni volta che il contenitore resta fermo, con almeno MISURE_PER_LIVELLO misure; l'altezza è quella del box fermo
# più alto di quel momento (il rilevatore a volte taglia il collo della bottiglia).

# Controllo sui pixel del livello. Il ritaglio si porta sempre a 100 righe (una riga = 1% dell'altezza): soglie e
# margini valgono uguali da vicino e da lontano.
RIGHE_NORMALIZZATE = 100
STRISCE = 3                        # la riga del liquido deve attraversare tutta la larghezza del contenitore
ALTEZZA_MINIMA_PX = 16             # più piccolo di così, da lontano, una riga di pixel vale più del 6%
LARGHEZZA_MINIMA_PX = 6
# il tappo della bottiglia e il bordo di bicchiere e tazza non sono il liquido; in basso il fondo fa un bordo suo
MARGINE_ALTO = {"bottle": 0.12, "wine glass": 0.05, "cup": 0.05}
MARGINE_BASSO = 0.05
RIGHE_MINIME_PER_PARTE = 4         # aria e liquido alti almeno il 4%
SALTO_MINIMO_COLORE = 8.0          # differenza di colore (Lab) tra aria e liquido per dire che la riga si vede
QUOTA_SPIEGATA_MINIMA = 0.5        # "aria sopra, liquido sotto" deve spiegare almeno metà delle differenze tra righe
RIGHE_SALTO_VICINO = 8             # righe sopra e sotto la riga del liquido per misurare il salto vicino
RIGHE_SFOCATE = 2                  # righe vicinissime alla riga, sfocate (soprattutto da lontano): non si usano
SALTO_VICINO_MINIMO = 0.5          # salto vicino / salto tra le due parti: poco = sfumatura, tanto = una striscia
SALTO_VICINO_MASSIMO = 1.5
FRAZIONE_SALTO_STRISCIA = 0.5      # in ogni striscia il salto è almeno metà di quello su tutta la larghezza

# Confronto tra le righe di prima e di dopo (coordinatore, 09/12)
RIGHE_DI_ALLINEAMENTO = 4          # il box del rilevatore cambia di qualche pixel: si cerca lo scarto migliore
# una riga è cambiata se il suo colore (Lab) si sposta di più di così: lo stesso salto che fa vedere la riga del
# liquido (SALTO_MINIMO_COLORE)
DIFFERENZA_RIGA_CAMBIATA = 8.0
RIGHE_MINIME_DEL_CALO = 2          # sotto il 2% dell'altezza non si distingue dal rumore
RIGHE_CAMBIATE_FUORI_MASSIME = 3   # righe cambiate fuori dalla fascia: oltre, il confronto non vale


def valori_bevuta(contenitore: str, contenitore_id: str | None, capienza_ml: float, altezza_contenitore_px: float,
                  percentuale: float, livello_visibile: bool) -> ValoriBevuta:
    """Valori del contratto dalla percentuale scesa, con la formula di D9: i pixel scesi sono la percentuale
    dell'altezza del contenitore. Se il livello non era visibile la percentuale è 0 e vuol dire "non misurato"."""
    livello_sceso_px = percentuale / 100 * altezza_contenitore_px
    ml = percentuale / 100 * capienza_ml
    return ValoriBevuta(
        contenitore=contenitore,
        contenitore_id=contenitore_id,
        capienza_ml=capienza_ml,
        altezza_contenitore_px=altezza_contenitore_px,
        livello_sceso_px=livello_sceso_px,
        percentuale=percentuale,
        ml=ml,
        livello_visibile=livello_visibile,
    )


def percentuale_scesa(frazione_prima: float, frazione_dopo: float) -> float:
    """Percentuale dell'altezza del contenitore di cui è sceso il liquido (0 se non è sceso)."""
    return max(0.0, (frazione_prima - frazione_dopo) * 100)


def colori_delle_righe(immagine: np.ndarray, box: np.ndarray) -> np.ndarray | None:
    """Colore medio (Lab) di ogni riga del contenitore, in STRISCE strisce verticali della metà centrale (i lati sono
    sfondo o bordi del vetro), portato a RIGHE_NORMALIZZATE righe. None se il contenitore è troppo piccolo."""
    altezza_immagine = immagine.shape[0]
    larghezza_immagine = immagine.shape[1]
    x1 = max(int(round(float(box[0]))), 0)
    y1 = max(int(round(float(box[1]))), 0)
    x2 = min(int(round(float(box[2]))), larghezza_immagine)
    y2 = min(int(round(float(box[3]))), altezza_immagine)
    altezza = y2 - y1
    larghezza = x2 - x1
    if altezza < ALTEZZA_MINIMA_PX or larghezza < LARGHEZZA_MINIMA_PX:
        return None
    centrale = immagine[y1:y2, x1 + larghezza // 4:x2 - larghezza // 4]
    lab = cv2.cvtColor(centrale, cv2.COLOR_BGR2LAB).astype(np.float32)
    colori = []
    for striscia in np.array_split(lab, STRISCE, axis=1):
        colori.append(striscia.mean(axis=1))  # (altezza, 3): colore medio di ogni riga della striscia
    tutte = np.concatenate(colori, axis=1)
    # da vicino si rimpicciolisce facendo la media delle righe (meno rumore), da lontano si ingrandisce
    if altezza > RIGHE_NORMALIZZATE:
        metodo = cv2.INTER_AREA
    else:
        metodo = cv2.INTER_LINEAR
    normalizzate = cv2.resize(tutte, (tutte.shape[1], RIGHE_NORMALIZZATE), interpolation=metodo)
    return normalizzate.reshape(RIGHE_NORMALIZZATE, STRISCE, 3)


def differenza_di_colore(sopra: np.ndarray, sotto: np.ndarray) -> float:
    """Distanza tra il colore medio di due gruppi di righe."""
    return float(np.linalg.norm(sopra.mean(axis=0) - sotto.mean(axis=0)))


def frazione_piena_dai_pixel(immagine: np.ndarray, box: np.ndarray, classe: str) -> float | None:
    """Parte dell'altezza del contenitore piena di liquido in questo fotogramma (0-1), dai soli pixel: la riga del
    liquido divide il contenitore in due parti di colore uniforme, aria sopra e liquido sotto. Si prova ogni riga e
    si tiene quella che separa meglio le due parti (come la soglia di Otsu, ma sulle righe).
    None se la riga non si vede: tazza non trasparente, contenitore troppo lontano, disegni o etichette."""
    righe_colori = colori_delle_righe(immagine, box)
    if righe_colori is None:
        return None
    prima_riga = int(RIGHE_NORMALIZZATE * MARGINE_ALTO[classe])
    ultima_riga = int(RIGHE_NORMALIZZATE * (1 - MARGINE_BASSO))
    zona = righe_colori[prima_riga:ultima_riga]
    centro = zona.mean(axis=1)  # colore medio di ogni riga su tutta la larghezza
    righe = len(centro)
    media = centro.mean(axis=0)
    variazione_totale = float(((centro - media) ** 2).sum())
    riga_migliore = None
    spiegata_migliore = 0.0
    for riga in range(RIGHE_MINIME_PER_PARTE, righe - RIGHE_MINIME_PER_PARTE + 1):
        media_sopra = centro[:riga].mean(axis=0)
        media_sotto = centro[riga:].mean(axis=0)
        # quanto delle differenze tra le righe si spiega con "due parti uniformi" divise qui
        spiegata_sopra = riga * float(((media_sopra - media) ** 2).sum())
        spiegata_sotto = (righe - riga) * float(((media_sotto - media) ** 2).sum())
        if spiegata_sopra + spiegata_sotto > spiegata_migliore:
            spiegata_migliore = spiegata_sopra + spiegata_sotto
            riga_migliore = riga
    if riga_migliore is None:
        return None
    salto = differenza_di_colore(centro[:riga_migliore], centro[riga_migliore:])
    if salto < SALTO_MINIMO_COLORE:
        return None  # nessuna riga si vede (es. tazza non trasparente tutta di un colore)
    if spiegata_migliore / variazione_totale < QUOTA_SPIEGATA_MINIMA:
        return None  # non sono due parti uniformi (disegni, etichette, mano davanti)
    # il salto vicino alla riga deve essere quello tra le due parti: se è molto più piccolo è una sfumatura (luce
    # sulla tazza), se è molto più grande è una striscia
    vicino_sopra = centro[max(riga_migliore - RIGHE_SALTO_VICINO, 0):riga_migliore - RIGHE_SFOCATE]
    vicino_sotto = centro[riga_migliore + RIGHE_SFOCATE:riga_migliore + RIGHE_SALTO_VICINO]
    salto_vicino = differenza_di_colore(vicino_sopra, vicino_sotto) / salto
    if salto_vicino < SALTO_VICINO_MINIMO or salto_vicino > SALTO_VICINO_MASSIMO:
        return None
    for striscia in range(STRISCE):
        salto_striscia = differenza_di_colore(zona[:riga_migliore, striscia], zona[riga_migliore:, striscia])
        if salto_striscia < FRAZIONE_SALTO_STRISCIA * salto:
            return None  # la riga non attraversa tutto il contenitore (riflesso, disegno)
    riga_del_liquido = prima_riga + riga_migliore
    return (RIGHE_NORMALIZZATE - riga_del_liquido) / RIGHE_NORMALIZZATE


def calo_dal_confronto(prima: np.ndarray, dopo: np.ndarray, classe: str) -> float | None:
    """Percentuale dell'altezza di cui è sceso il liquido, dalle righe del contenitore fermo prima e dopo (colori di
    colori_delle_righe, mediane). Il calo è la fascia di righe di fila cambiate; fuori dalla fascia le righe devono
    restare uguali, e prima la fascia era come il liquido sotto di lei, dopo come l'aria sopra. None se il confronto
    non vale (contenitore girato, luce cambiata, qualcosa davanti, o il liquido è salito)."""
    profilo_prima = prima.mean(axis=1)
    profilo_dopo = dopo.mean(axis=1)
    prima_riga = int(RIGHE_NORMALIZZATE * MARGINE_ALTO[classe]) + RIGHE_DI_ALLINEAMENTO
    ultima_riga = int(RIGHE_NORMALIZZATE * (1 - MARGINE_BASSO)) - RIGHE_DI_ALLINEAMENTO
    # (righe cambiate fuori dalla fascia, differenza fuori dalla fascia, |scarto|, scarto, inizio, fine, differenze)
    migliore = None
    for scarto in range(-RIGHE_DI_ALLINEAMENTO, RIGHE_DI_ALLINEAMENTO + 1):
        differenze = np.linalg.norm(profilo_prima[prima_riga:ultima_riga]
                                    - profilo_dopo[prima_riga + scarto:ultima_riga + scarto], axis=1)
        cambiate = differenze > DIFFERENZA_RIGA_CAMBIATA
        inizio, fine = fascia_piu_lunga(cambiate)
        fuori = int(cambiate.sum()) - (fine - inizio)
        resto = float(differenze.sum() - differenze[inizio:fine].sum())
        # lo scarto giusto è quello con le righe fuori dalla fascia più uguali (bordi, etichetta); a parità il più
        # piccolo: un contenitore tutto liscio non dice di quanto si è spostato il box
        candidato = (fuori, round(resto, 1), abs(scarto), scarto, inizio + prima_riga, fine + prima_riga, differenze)
        if migliore is None or candidato[0:3] < migliore[0:3]:
            migliore = candidato
    fuori = migliore[0]
    scarto = migliore[3]
    inizio = migliore[4]
    fine = migliore[5]
    differenze = migliore[6]
    lunghezza = fine - inizio
    if fuori > RIGHE_CAMBIATE_FUORI_MASSIME:
        return None
    if lunghezza < RIGHE_MINIME_DEL_CALO:
        return 0.0
    if not e_un_calo(profilo_prima, profilo_dopo, prima_riga, ultima_riga, inizio, fine, scarto):
        return None
    # ai bordi della fascia le righe sono sfumate (il ritaglio è ingrandito o rimpicciolito a 100 righe): si contano
    # a pezzi, come quanta parte del salto pieno hanno fatto
    salto = float(np.median(differenze[inizio - prima_riga:fine - prima_riga]))
    da = max(inizio - prima_riga - RIGHE_SFOCATE, 0)
    a = min(fine - prima_riga + RIGHE_SFOCATE, len(differenze))
    righe = float(np.minimum(differenze[da:a], salto).sum()) / salto
    return righe / RIGHE_NORMALIZZATE * 100


def e_un_calo(profilo_prima: np.ndarray, profilo_dopo: np.ndarray, prima_riga: int, ultima_riga: int, inizio: int,
              fine: int, scarto: int) -> bool:
    """La fascia cambiata è liquido diventato aria: prima era come il liquido sotto di lei (e non come l'aria sopra),
    dopo è come l'aria sopra (e non come il liquido sotto). Su bottiglie ferme di un video pubblico, con un lato solo
    passavano per cali anche cambi di luce e di prospettiva (BENCHMARKS.md)."""
    fascia_prima = profilo_prima[inizio:fine].mean(axis=0)
    fascia_dopo = profilo_dopo[inizio + scarto:fine + scarto].mean(axis=0)
    sotto_prima = profilo_prima[fine:ultima_riga]
    sopra_prima = profilo_prima[prima_riga:inizio]
    sotto_dopo = profilo_dopo[fine + scarto:ultima_riga + scarto]
    sopra_dopo = profilo_dopo[prima_riga + scarto:inizio + scarto]
    if len(sotto_prima) == 0 and len(sopra_prima) == 0:
        return False
    if len(sotto_prima) > 0:
        liquido = sotto_prima.mean(axis=0)
        # prima la fascia era liquido, dopo non più
        if np.linalg.norm(fascia_prima - liquido) >= np.linalg.norm(fascia_dopo - sotto_dopo.mean(axis=0)):
            return False
        if len(sopra_prima) > 0 and np.linalg.norm(fascia_prima - liquido) >= np.linalg.norm(
                fascia_prima - sopra_prima.mean(axis=0)):
            return False
    if len(sopra_dopo) > 0:
        aria = sopra_dopo.mean(axis=0)
        # dopo la fascia è aria, prima no
        if np.linalg.norm(fascia_dopo - aria) >= np.linalg.norm(fascia_prima - sopra_prima.mean(axis=0)):
            return False
        if len(sotto_dopo) > 0 and np.linalg.norm(fascia_dopo - aria) >= np.linalg.norm(
                fascia_dopo - sotto_dopo.mean(axis=0)):
            return False
    return True


def fascia_piu_lunga(cambiate: np.ndarray) -> tuple[int, int]:
    """Inizio e fine (esclusa) della fila più lunga di righe cambiate; (0, 0) se nessuna."""
    migliore = (0, 0)
    inizio = None
    for riga in range(len(cambiate) + 1):
        dentro = riga < len(cambiate) and bool(cambiate[riga])
        if dentro and inizio is None:
            inizio = riga
        if not dentro and inizio is not None:
            if riga - inizio > migliore[1] - migliore[0]:
                migliore = (inizio, riga)
            inizio = None
    return migliore


def contenitore_della_personalizzazione(personalizzazione: Personalizzazione, classe: str) -> Contenitore | None:
    for tipo in TIPI_DA_CLASSE[classe]:
        for contenitore in personalizzazione.contenitori:
            if contenitore.tipo == tipo:
                return contenitore
    return None


@dataclass
class TracciaContenitore:
    numero: int
    box: np.ndarray                    # l'ultimo box visto
    voti: dict                         # classe COCO → somma delle confidenze viste
    confidenza: float                  # la più alta vista
    nata: datetime.datetime
    vista: datetime.datetime | None    # l'ultima volta vista (None: in questo fotogramma no)
    ultima_vista: datetime.datetime
    fermo_da: datetime.datetime | None   # appoggiato e fermo da quest'ora; None: in mano, si muove o non si vede
    profili: list                      # righe (colori_delle_righe) da fermo, le ultime MISURE_PER_LIVELLO
    frazioni: list                     # frazione_piena_dai_pixel da fermo, le ultime MISURE_PER_LIVELLO
    preso: datetime.datetime | None    # quando ha lasciato il suo posto da fermo
    posto: np.ndarray                  # il box dell'ultima volta che era fermo
    toccata: datetime.datetime | None  # l'ultima volta che una mano lo teneva
    livelli: list = field(default_factory=list)       # livello (0-1) di ogni volta che è rimasto fermo, in ordine
    misure_del_fermo: list = field(default_factory=list)  # altezza del liquido in px, da fermo, adesso
    altezza_del_fermo: float = 0.0                    # il box più alto da fermo, adesso

    def classe(self) -> str:
        """Il tipo dai voti; una "cup" alta e stretta è una bottiglia."""
        scelta = None
        for classe in self.voti:
            if scelta is None or self.voti[classe] > self.voti[scelta]:
                scelta = classe
        altezza = float(self.box[3] - self.box[1])
        larghezza = float(self.box[2] - self.box[0])
        if scelta == "cup" and larghezza > 0 and altezza / larghezza >= ALTA_E_STRETTA:
            return "bottle"
        return scelta


@dataclass
class Sorso:
    inizio: datetime.datetime
    ultima_alla_bocca: datetime.datetime
    classe: str
    confidenza: float
    altezza_px: float          # altezza del contenitore l'ultima volta che si è visto (se il livello non si misura)
    numero_contenitore: int | None   # la traccia del contenitore bevuto, se si sa
    profili_prima: list        # righe del contenitore fermo prima di prenderlo
    frazioni_prima: list
    box_persona: np.ndarray    # dove beveva: il contenitore rimesso giù è a portata di mano da qui
    finito: bool               # contenitore lontano dalla bocca: si aspettano le misure dopo
    sorsi: int
    immagine: np.ndarray


def in_mano(persona: Persona, contenitore: Oggetto) -> bool:
    vicino = FRAZIONE_SPALLE_CONTENITORE * misura(persona)
    for polso in polsi(persona):
        if distanza_dal_box(polso, contenitore.box) <= vicino:
            return True
    return False


def alla_bocca(persona: Persona, contenitore: Oggetto) -> bool:
    """La regola dei gesti in un fotogramma: un polso vicino al naso e il contenitore vicino alla testa."""
    return mano_alla_bocca(persona) and oggetto_alla_testa(persona, contenitore.box)


def a_portata(box_persona: np.ndarray, box: np.ndarray) -> bool:
    persona = Persona(-1, box_persona, 1.0, np.zeros((17, 3), np.float32))
    return vicino_alla_persona(persona, box)


def spostato(prima: np.ndarray, dopo: np.ndarray) -> bool:
    altezza = float(prima[3] - prima[1])
    centro_prima = (prima[0:2] + prima[2:4]) / 2
    centro_dopo = (dopo[0:2] + dopo[2:4]) / 2
    return float(np.abs(centro_dopo - centro_prima).max()) > SPOSTAMENTO_FERMO * altezza


class AnalizzatoreBevuta:
    usa_oggetti = True

    def __init__(self, telecamera: TelecameraLocale, personalizzazione: Personalizzazione):
        self.telecamera_id = telecamera.id
        self.stanza = telecamera.stanza
        self.personalizzazione = personalizzazione
        self.portapillole = zone_del_tipo(telecamera, "portapillole")
        self.contenitori = {}     # numero → TracciaContenitore
        self.contenitori_dimenticati = []  # TracciaContenitore non più seguite: servono all'acqua dal livello
        self.prossimo_numero = 1
        self.sorsi = {}           # id traccia della persona → Sorso in corso
        self.gesti = {}           # id traccia → Gesto (polso vicino al naso)
        self.contenitori_alla_testa = {}  # id traccia → ultima VistaOggetto di un contenitore vicino alla testa
        self.viste_vicine = {}    # id traccia → VistaOggetto dei contenitori vicini alla persona negli ultimi 2 s
        self.massime_al_gesto = {}  # id traccia → classe → confidenza più alta da 2 s prima del gesto in poi
        self.immagini_al_gesto = {}  # id traccia → primo fotogramma del gesto (foto di prova)

    def elabora(self, osservazione: Osservazione) -> list[EventoBevuta]:
        ora = osservazione.ora
        self.segui_i_contenitori(osservazione)
        for persona in osservazione.persone:
            self.segui_il_gesto(persona, osservazione)

        eventi = []
        chiusi = []
        for id_traccia in self.sorsi:
            sorso = self.sorsi[id_traccia]
            lontano_da = (ora - sorso.ultima_alla_bocca).total_seconds()
            if not sorso.finito and lontano_da >= SECONDI_FINE_SORSO:
                sorso.finito = True
            if not sorso.finito:
                continue
            dopo = self.contenitore_rimesso_giu(sorso)
            misurato = dopo is not None and len(dopo.profili) >= MISURE_PER_LIVELLO
            if misurato or lontano_da >= SECONDI_ATTESA_DOPO:
                eventi.append(self.evento(sorso, dopo))
                chiusi.append(id_traccia)
        for id_traccia in chiusi:
            self.sorsi.pop(id_traccia)
        self.dimentica_i_gesti_finiti(ora)
        return eventi

    def segui_i_contenitori(self, osservazione: Osservazione) -> None:
        """Ogni box di un contenitore va alla traccia con cui si sovrappone di più (IoU ≥ 0,3); i box sicuri senza
        traccia ne fanno nascere una. Il livello si misura sulle tracce ferme e non in mano."""
        ora = osservazione.ora
        for traccia in self.contenitori.values():
            traccia.vista = None
        candidati = []
        for oggetto in osservazione.oggetti + osservazione.contenitori_incerti:
            if oggetto.classe in TIPI_DA_CLASSE and oggetto.confidenza >= CONFIDENZA_PER_RESTARE:
                if not self.sul_portapillole(oggetto, osservazione.immagine):
                    candidati.append(oggetto)
        # prima i più sicuri
        candidati.sort(key=confidenza_di)
        candidati.reverse()
        for oggetto in candidati:
            traccia = self.traccia_del_box(oggetto.box)
            if traccia is None:
                if oggetto.confidenza < CONFIDENZA_PER_NASCERE:
                    continue
                traccia = TracciaContenitore(self.prossimo_numero, oggetto.box, {}, 0.0, ora, None, ora, None, [], [],
                                             None, oggetto.box, None)
                self.contenitori[traccia.numero] = traccia
                self.prossimo_numero = self.prossimo_numero + 1
            self.aggiorna_la_traccia(traccia, oggetto, osservazione)
        for traccia in self.contenitori.values():
            if traccia.vista is None and traccia.fermo_da is not None:
                # sparito dal suo posto: in mano, alla bocca o coperto
                chiudi_il_fermo(traccia)
                traccia.fermo_da = None
                traccia.preso = ora
        self.dimentica_i_contenitori(ora)

    def sul_portapillole(self, oggetto: Oggetto, immagine: np.ndarray) -> bool:
        """Il centro del box in una zona portapillole: il rilevatore vede a volte il portapillole come una tazza
        (seconda prova a casa, 09/12), e la mano che lo tocca prima di un boccone non è una bevuta."""
        x = float(oggetto.box[0] + oggetto.box[2]) / 2
        y = float(oggetto.box[1] + oggetto.box[3]) / 2
        for zona in self.portapillole:
            if dentro_zona(x, y, zona, immagine.shape[1], immagine.shape[0]):
                return True
        return False

    def traccia_del_box(self, box: np.ndarray) -> TracciaContenitore | None:
        scelta = None
        migliore = SOVRAPPOSIZIONE_STESSO_CONTENITORE
        for traccia in self.contenitori.values():
            if traccia.vista is not None:
                continue  # già presa da un box più sicuro in questo fotogramma
            valore = sovrapposizione(traccia.box, box)
            if valore >= migliore:
                migliore = valore
                scelta = traccia
        if scelta is not None:
            return scelta
        # niente sovrapposizione: la traccia più vicina di altezza simile
        distanza_scelta = None
        for traccia in self.contenitori.values():
            if traccia.vista is not None:
                continue
            if not altezze_simili(traccia.box, box):
                continue
            distanza = min(distanza_dei_centri(traccia.box, box), distanza_dei_centri(traccia.posto, box))
            if distanza > DISTANZA_STESSO_CONTENITORE * float(box[3] - box[1]):
                continue
            if distanza_scelta is None or distanza < distanza_scelta:
                distanza_scelta = distanza
                scelta = traccia
        return scelta

    def aggiorna_la_traccia(self, traccia: TracciaContenitore, oggetto: Oggetto, osservazione: Osservazione) -> None:
        ora = osservazione.ora
        fermo = not spostato(traccia.box, oggetto.box)
        for persona in osservazione.persone:
            if alla_bocca(persona, oggetto) or in_mano(persona, oggetto):
                fermo = False
                traccia.toccata = ora
        traccia.voti[oggetto.classe] = traccia.voti.get(oggetto.classe, 0.0) + oggetto.confidenza
        traccia.confidenza = max(traccia.confidenza, oggetto.confidenza)
        traccia.box = oggetto.box
        traccia.vista = ora
        traccia.ultima_vista = ora
        if not fermo:
            if traccia.fermo_da is not None:
                traccia.preso = ora
                chiudi_il_fermo(traccia)
            traccia.fermo_da = None
            return
        if traccia.fermo_da is None:
            # di nuovo fermo: le misure di prima erano di prima di prenderlo
            traccia.fermo_da = ora
            traccia.profili = []
            traccia.frazioni = []
        traccia.posto = oggetto.box
        profilo = colori_delle_righe(osservazione.immagine, oggetto.box)
        if profilo is not None:
            traccia.profili = (traccia.profili + [profilo])[-MISURE_PER_LIVELLO:]
        frazione = frazione_piena_dai_pixel(osservazione.immagine, oggetto.box, traccia.classe())
        if frazione is not None:
            traccia.frazioni = (traccia.frazioni + [frazione])[-MISURE_PER_LIVELLO:]
            altezza = float(oggetto.box[3] - oggetto.box[1])
            traccia.misure_del_fermo.append(frazione * altezza)
            traccia.altezza_del_fermo = max(traccia.altezza_del_fermo, altezza)

    def dimentica_i_contenitori(self, ora: datetime.datetime) -> None:
        bevuti = set()
        for sorso in self.sorsi.values():
            bevuti.add(sorso.numero_contenitore)
        vecchi = []
        for numero in self.contenitori:
            traccia = self.contenitori[numero]
            if numero not in bevuti and (ora - traccia.ultima_vista).total_seconds() > SECONDI_PER_DIMENTICARE:
                vecchi.append(numero)
        for numero in vecchi:
            # i suoi livelli restano per l'acqua dal livello: la bottiglia sparita tiene l'ultimo livello conosciuto
            traccia = self.contenitori.pop(numero)
            chiudi_il_fermo(traccia)
            self.contenitori_dimenticati.append(traccia)

    def contenitore_preso(self, persona: Persona, ora: datetime.datetime,
                          solo_con_la_mano: bool) -> TracciaContenitore | None:
        """Il contenitore portato alla bocca: tra quelli lasciati dal loro posto da poco (prima di `ora`) e a portata
        della persona, quello preso per ultimo. solo_con_la_mano: solo quelli che una mano teneva poco prima di
        sparire."""
        scelta = None
        for traccia in self.contenitori.values():
            if traccia.preso is None or traccia.fermo_da is not None:
                continue
            # preso dopo `ora` (l'ultimo fotogramma del gesto): la mano era alla bocca senza il contenitore (seconda
            # prova a casa, 09/12: un boccone, poi la bottiglia presa a gesto finito)
            if traccia.preso > ora:
                continue
            if (ora - traccia.preso).total_seconds() > SECONDI_PRESO_PRIMA_DEL_SORSO:
                continue
            if solo_con_la_mano:
                if traccia.toccata is None:
                    continue
                if (traccia.preso - traccia.toccata).total_seconds() > SECONDI_INTORNO_AL_GESTO:
                    continue
            if not vicino_alla_persona(persona, traccia.posto):
                continue
            if scelta is None or traccia.preso > scelta.preso:
                scelta = traccia
        return scelta

    def contenitore_rimesso_giu(self, sorso: Sorso) -> TracciaContenitore | None:
        """La traccia del contenitore bevuto se è di nuovo ferma; se è stato rimesso giù altrove (una traccia nuova)
        tra quelle nate dopo il sorso, ferme e a portata di dove beveva, quella di altezza più simile."""
        traccia = self.contenitori.get(sorso.numero_contenitore)
        if traccia is not None and traccia.fermo_da is not None and traccia.fermo_da > sorso.ultima_alla_bocca:
            return traccia
        scelta = None
        rapporto_scelto = RAPPORTO_ALTEZZE_MASSIMO
        for altra in self.contenitori.values():
            if altra.nata < sorso.inizio or altra.fermo_da is None or altra.fermo_da <= sorso.ultima_alla_bocca:
                continue
            if not a_portata(sorso.box_persona, altra.box):
                continue
            altezza = float(altra.box[3] - altra.box[1])
            if altezza <= 0 or sorso.altezza_px <= 0:
                continue
            rapporto = max(altezza / sorso.altezza_px, sorso.altezza_px / altezza)
            if rapporto <= rapporto_scelto:
                scelta = altra
                rapporto_scelto = rapporto
        return scelta

    def segui_il_gesto(self, persona: Persona, osservazione: Osservazione) -> None:
        """La regola dei gesti per una persona; quando il gesto e il contenitore ci sono tutti e due è un sorso."""
        ora = osservazione.ora
        id_traccia = persona.id_traccia
        vicini = []  # contenitori vicini alla persona adesso, anche appoggiati: per la confidenza
        for oggetto in osservazione.oggetti + osservazione.contenitori_incerti:
            if oggetto.classe not in TIPI_DA_CLASSE or not vicino_alla_persona(persona, oggetto.box):
                continue
            vicini.append(oggetto)
            if not oggetto_alla_testa(persona, oggetto.box):
                continue
            vista = self.contenitori_alla_testa.get(id_traccia)
            # nello stesso fotogramma si tiene il più sicuro
            if vista is None or vista.ora < ora or oggetto.confidenza > vista.oggetto.confidenza:
                self.contenitori_alla_testa[id_traccia] = VistaOggetto(ora, oggetto)
        recenti = viste_recenti(self.viste_vicine.get(id_traccia, []), vicini, ora)
        self.viste_vicine[id_traccia] = recenti

        prima = self.gesti.get(id_traccia)
        gesto = gesto_dopo(prima, mano_alla_bocca(persona), ora, SECONDI_BUCO_DEL_GESTO)
        if gesto is None:
            return
        self.gesti[id_traccia] = gesto
        if gesto is not prima:
            self.immagini_al_gesto[id_traccia] = osservazione.immagine
            self.massime_al_gesto[id_traccia] = massime_delle_viste(recenti)
        else:
            # fino a 2 s dopo la fine: poi il gesto si dimentica
            for oggetto in vicini:
                alza_la_massima(self.massime_al_gesto[id_traccia], oggetto)
        massime = self.massime_al_gesto[id_traccia]
        if gesto.confermato:
            sorso = self.sorsi.get(id_traccia)
            if sorso is None:
                return
            confidenza = min(persona.confidenza, massime.get(sorso.classe, 0.0))
            sorso.confidenza = max(sorso.confidenza, confidenza)
            if gesto.in_corso:
                sorso.ultima_alla_bocca = ora
                sorso.finito = False
            return
        if not gesto.abbastanza_lungo():
            return
        vista = self.contenitori_alla_testa.get(id_traccia)
        alla_testa = vista is not None and gesto.oggetto_visto_intorno(vista.ora)
        sorso = self.sorsi.get(id_traccia)
        via = sorso is not None and self.contenitore_rimesso_giu(sorso) is None
        preso = None
        if not alla_testa and not via:
            preso = self.contenitore_preso(persona, gesto.ultimo, True)
            if preso is None:
                return
        gesto.confermato = True
        oggetto = None
        contenitore = 0.0
        if alla_testa:
            oggetto = vista.oggetto
            contenitore = max(massime.get(vista.oggetto.classe, 0.0), vista.oggetto.confidenza)
        elif preso is not None:
            contenitore = preso.confidenza
        self.sorso_dal_gesto(persona, gesto, oggetto, preso, contenitore, ora)

    def sorso_dal_gesto(self, persona: Persona, gesto: Gesto, oggetto: Oggetto | None,
                        preso: TracciaContenitore | None, confidenza_contenitore: float,
                        ora: datetime.datetime) -> None:
        """Un sorso: il contenitore visto alla testa (oggetto) o quello preso dalla mano (preso)."""
        id_traccia = persona.id_traccia
        confidenza = min(persona.confidenza, confidenza_contenitore)
        sorso = self.sorsi.get(id_traccia)
        if sorso is not None:
            # un altro sorso prima di rimettere giù il contenitore: è la stessa bevuta
            sorso.ultima_alla_bocca = gesto.ultimo
            sorso.finito = False
            sorso.sorsi = sorso.sorsi + 1
            sorso.confidenza = max(sorso.confidenza, confidenza)
            return
        if preso is None:
            preso = self.contenitore_preso(persona, ora, False)
        classe = None
        altezza = 0.0
        if oggetto is not None:
            classe = oggetto.classe
            altezza = float(oggetto.box[3] - oggetto.box[1])
        numero = None
        profili = []
        frazioni = []
        if preso is not None:
            classe = preso.classe()
            altezza = float(preso.posto[3] - preso.posto[1])
            numero = preso.numero
            profili = list(preso.profili)
            frazioni = list(preso.frazioni)
        self.sorsi[id_traccia] = Sorso(gesto.inizio, gesto.ultimo, classe, confidenza, altezza, numero, profili,
                                       frazioni, persona.box.copy(), False, 1, self.immagini_al_gesto[id_traccia])

    def dimentica_i_gesti_finiti(self, ora: datetime.datetime) -> None:
        """Via i gesti finiti da più di 2 s e i contenitori visti da tanto da chi non ha un gesto."""
        finiti = []
        for id_traccia in self.gesti:
            if self.gesti[id_traccia].scaduto(ora):
                finiti.append(id_traccia)
        for id_traccia in finiti:
            self.gesti.pop(id_traccia)
            self.immagini_al_gesto.pop(id_traccia)
            self.massime_al_gesto.pop(id_traccia)
        senza_viste = []
        for id_traccia in self.viste_vicine:
            if id_traccia not in self.gesti and len(viste_recenti(self.viste_vicine[id_traccia], [], ora)) == 0:
                senza_viste.append(id_traccia)
        for id_traccia in senza_viste:
            self.viste_vicine.pop(id_traccia)
        vecchie = []
        for id_traccia in self.contenitori_alla_testa:
            secondi = (ora - self.contenitori_alla_testa[id_traccia].ora).total_seconds()
            if id_traccia not in self.gesti and secondi > SECONDI_INTORNO_AL_GESTO:
                vecchie.append(id_traccia)
        for id_traccia in vecchie:
            self.contenitori_alla_testa.pop(id_traccia)

    def in_corso(self) -> bool:
        """Un gesto o un sorso che aspetta le misure del livello: il contenitore appoggiato si misura proprio quando la
        stanza è ferma."""
        return len(self.sorsi) > 0 or len(self.gesti) > 0

    def stato_per_il_diario(self) -> dict:
        """Lo stato in breve per la modalità prova (diagnostica.py)."""
        contenitori = {}
        for numero in self.contenitori:
            traccia = self.contenitori[numero]
            contenitori[numero] = {"classe": traccia.classe(), "fermo": traccia.fermo_da is not None,
                                   "misure": len(traccia.profili), "preso": traccia.preso}
        return {"sorsi": self.sorsi, "gesti": self.gesti, "contenitori_alla_testa": self.contenitori_alla_testa,
                "contenitori": contenitori}

    def ml_dal_livello(self) -> float:
        """Acqua dal livello (Marco, 10/12): per ogni contenitore, dal primo livello visto (bottiglia piena)
        all'ultimo, per la capienza. Mai sotto zero (bottiglia riempita)."""
        totale = 0.0
        tracce = list(self.contenitori_dimenticati)
        for traccia in self.contenitori.values():
            chiudi_il_fermo(traccia)
            tracce.append(traccia)
        for traccia in tracce:
            if len(traccia.livelli) < 2:
                continue
            classe = traccia.classe()
            capienza = CAPIENZA_PREDEFINITA[TIPI_DA_CLASSE[classe][0]]
            contenitore = contenitore_della_personalizzazione(self.personalizzazione, classe)
            if contenitore is not None:
                capienza = contenitore.capienza_ml
            totale = totale + max(0.0, traccia.livelli[0] - traccia.livelli[-1]) * capienza
        return totale

    def fine(self) -> list[EventoBevuta]:
        eventi = []
        # i sorsi nascono solo da gesti abbastanza lunghi: valgono tutti
        for sorso in self.sorsi.values():
            eventi.append(self.evento(sorso, self.contenitore_rimesso_giu(sorso)))
        self.sorsi = {}
        return eventi

    def evento(self, sorso: Sorso, dopo: TracciaContenitore | None) -> EventoBevuta:
        percentuale = None
        if dopo is not None and len(sorso.profili_prima) > 0 and len(dopo.profili) > 0:
            profilo_prima = mediana_dei_profili(sorso.profili_prima)
            percentuale = calo_dal_confronto(profilo_prima, mediana_dei_profili(dopo.profili), sorso.classe)
        confidenza = CONFIDENZA_SORSO
        if percentuale is not None and percentuale > 0:
            confidenza = 1 - (1 - CONFIDENZA_SORSO) * CALI_FALSI
        if (percentuale is None or percentuale == 0) and dopo is not None:
            # la riga del liquido in ogni fotogramma, se si vede prima e dopo
            if len(sorso.frazioni_prima) > 0 and len(dopo.frazioni) > 0:
                percentuale = percentuale_scesa(statistics.median(sorso.frazioni_prima),
                                                statistics.median(dopo.frazioni))
        contenitore = contenitore_della_personalizzazione(self.personalizzazione, sorso.classe)
        tipo = TIPI_DA_CLASSE[sorso.classe][0]
        capienza = CAPIENZA_PREDEFINITA[tipo]
        contenitore_id = None
        if contenitore is not None:
            tipo = contenitore.tipo
            capienza = contenitore.capienza_ml
            contenitore_id = contenitore.id
        if percentuale is not None and percentuale > 0:
            valori = valori_bevuta(tipo, contenitore_id, capienza, sorso.altezza_px, percentuale, True)
        else:
            # livello non misurato (tazza opaca, contenitore lontano o sempre in mano, o nessun calo visibile): stima
            # dai sorsi, che il backend non ricalcola
            ml = min(ML_A_SORSO * sorso.sorsi, ML_MASSIMI_STIMATI)
            valori = valori_bevuta(tipo, contenitore_id, capienza, sorso.altezza_px, ml / capienza * 100, False)
            valori = valori.model_copy(update={"stimato": True})
            print("camera " + self.telecamera_id + ": drink seen, liquid level not visible: about " + str(ml)
                  + " ml from the sips")
        valori = valori.model_copy(update={"sorsi": sorso.sorsi})
        fonte = Fonte(telecamera_id=self.telecamera_id, analizzatore="bevuta", confidenza=confidenza)
        return EventoBevuta(
            id=str(uuid.uuid4()),
            tipo="bevuta",
            inizio=sorso.inizio,
            fine=sorso.ultima_alla_bocca,
            stanza=self.stanza,
            confidenza=confidenza,
            fonti=[fonte],
            foto_prova=foto_prova(sorso.immagine),
            valori=valori,
        )


def altezze_simili(box_a: np.ndarray, box_b: np.ndarray) -> bool:
    altezza_a = float(box_a[3] - box_a[1])
    altezza_b = float(box_b[3] - box_b[1])
    if altezza_a <= 0 or altezza_b <= 0:
        return False
    return max(altezza_a / altezza_b, altezza_b / altezza_a) <= RAPPORTO_ALTEZZE_STESSO_CONTENITORE


def distanza_dei_centri(box_a: np.ndarray, box_b: np.ndarray) -> float:
    centro_a = (box_a[0:2] + box_a[2:4]) / 2
    centro_b = (box_b[0:2] + box_b[2:4]) / 2
    return float(np.linalg.norm(centro_a - centro_b))


def chiudi_il_fermo(traccia: TracciaContenitore) -> None:
    """Il contenitore non è più fermo (preso, sparito, dimenticato o fine): il livello di quel fermo, se misurato
    abbastanza volte, va in traccia.livelli."""
    if len(traccia.misure_del_fermo) >= MISURE_PER_LIVELLO and traccia.altezza_del_fermo > 0:
        traccia.livelli.append(statistics.median(traccia.misure_del_fermo) / traccia.altezza_del_fermo)
    traccia.misure_del_fermo = []
    traccia.altezza_del_fermo = 0.0


def confidenza_di(oggetto: Oggetto) -> float:
    return oggetto.confidenza


def mediana_dei_profili(profili: list) -> np.ndarray:
    return np.median(np.stack(profili), axis=0)
