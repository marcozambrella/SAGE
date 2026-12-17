# SAGE — Workflow: dal video alla web app

Come un fotogramma della telecamera diventa un evento, un avviso e un numero nei report della web app. Ogni soglia
citata è quella **nel codice** al momento della scrittura (17/12/2026); dove un altro documento dice un numero diverso
è segnalato in [Incoerenze trovate](#10-incoerenze-trovate). I numeri di accuratezza e velocità vengono da
[BENCHMARKS.md](BENCHMARKS.md) (solo dataset pubblici, PC di riferimento AMD Ryzen 5 3500U, 4 core, niente GPU).

## Indice

1. [Visione d'insieme](#1-visione-dinsieme)
2. [Acquisizione: dalla telecamera al disco](#2-acquisizione-dalla-telecamera-al-disco)
3. [Percezione condivisa](#3-percezione-condivisa)
4. [Analizzatori: come si calcola ogni categoria](#4-analizzatori-come-si-calcola-ogni-categoria)
5. [Registro locale e invio al server](#5-registro-locale-e-invio-al-server)
6. [Backend: coordinamento, regole, avvisi, report](#6-backend-coordinamento-regole-avvisi-report)
7. [Web app](#7-web-app)
8. [Ottimizzazione per PC con poca CPU](#8-ottimizzazione-per-pc-con-poca-cpu)
9. [Numeri complessivi di velocità](#9-numeri-complessivi-di-velocità)
10. [Incoerenze trovate](#10-incoerenze-trovate)
11. [Riferimenti](#11-riferimenti)

---

## 1. Visione d'insieme

Tre programmi, un contratto comune (`contratti/`, modelli Pydantic):

| Parte | Dove gira | Cosa fa | Codice |
|---|---|---|---|
| **SAGE Home** | PC di casa, sempre acceso | legge le telecamere, fa girare i modelli, produce **eventi grezzi** | `casa/casa/` |
| **Backend** | server (FastAPI, SQLite in sviluppo / PostgreSQL online) | salva i grezzi, li **coordina**, applica le regole, calcola avvisi e report | `backend/backend/` |
| **Web app** | browser della famiglia (React + Vite) | mostra Today, History, Trends, Alerts, impostazioni | `webapp/src/` |

**Il video non lascia mai la casa**: al server arrivano solo eventi JSON con una piccola foto di prova (JPEG ≤ 640 px,
qualità 70) e, solo per la "pillola possibile", una clip di 25 foto da 320 px che il server cancella dopo 24 ore.
Indirizzi delle telecamere e zone restano nei file locali (`configurazione.json`, `zone.json`).

```mermaid
flowchart LR
    subgraph CASA["PC di casa — SAGE Home"]
        T["Telecamere<br/>RTSP / telefono / webcam / file"] --> C["Thread di cattura<br/>10 fps sulla griglia del tempo<br/>JPEG su disco + controllo pixel"]
        C --> Q[("Coda su disco<br/>data/fotogrammi")]
        Q --> L["Ciclo principale<br/>il fotogramma più vecchio<br/>tra tutte le telecamere"]
        L --> M{"Modo<br/>standby / normale /<br/>veloce / notte lenta"}
        M -->|analizza| P["Percezione condivisa<br/>YOLO26 pose s o n + tracker<br/>+ YOLO26n oggetti in parallelo"]
        P --> A["10 analizzatori<br/>regole + modelli specialisti<br/>solo quando servono"]
        A --> R[("Registro locale<br/>SQLite")]
    end
    R -->|"urgenti subito<br/>altri a lotti ogni 60 s"| B["Backend<br/>POST /programma-casa/eventi"]
    subgraph SERVER["Server"]
        B --> G[("Eventi grezzi<br/>idempotenti sull'id")]
        G --> K["Coordinatore<br/>stesso tipo, entro 10 s"]
        K --> RG["Regole<br/>dosi, uscita vietata, ml,<br/>bottiglia 21-21, sonno"]
        RG --> AV["Avvisi + report<br/>giornaliero / settimanale / mensile"]
    end
    AV -->|"GET ogni 10 s (avvisi)<br/>ogni 30 s (Today)"| W["Web app<br/>famiglia"]
    W -->|"impostazioni, foto farmaci,<br/>conferma pillola, inserimenti a mano"| SERVER
    SERVER -->|"GET personalizzazione<br/>ogni 5 minuti"| CASA
```

---

## 2. Acquisizione: dalla telecamera al disco

Codice: `casa/casa/sorgenti.py`.

### Telecamere dal vivo (`FlussoDalVivo`)

Un thread per telecamera:

1. legge **tutti** i fotogrammi con `grab()` (economico: non decodifica);
2. **decodifica solo** quelli che cadono sulla griglia di 1/10 s dell'ora di cattura (`retrieve()`): 10 fotogrammi al
   secondo, qualunque sia la frequenza della telecamera;
3. su ognuno fa il **controllo dei pixel dello standby** (§8.2) e salva il risultato (`cambiata`) insieme al fotogramma;
4. lo salva in JPEG qualità 85 (~7 ms per un 1080p, 100-250 KB, circa 7 GB/ora a 10 fps) in
   `data/fotogrammi/<telecamera>/` e lo mette in una **coda senza limiti**.

L'analisi prende sempre il fotogramma più vecchio: nei momenti affollati resta indietro ma **non perde niente**. Il file
si cancella quando il fotogramma esce dalla memoria dell'analisi (1 s di giorno, 4 s di notte).

Ora di cattura: dal PTS dello stream finché segue l'orologio (fino a 30 s indietro o 5 s avanti); ogni 10 s la mediana
dei passi del PTS si confronta con il tempo medio tra arrivi, e se differiscono di più del 30% vale l'orologio del PC
fino alla prossima riconnessione. Gli stream `http://` (app che trasformano il telefono in telecamera) usano sempre
l'orologio. Motivo: con una Tapo reale il PTS sbagliato faceva salvare 6 fotogrammi al secondo invece di 10.

Protezioni:

| Situazione | Comportamento |
|---|---|
| Telecamera caduta | riconnessione con attese 1, 2, 4 … fino a 60 s; tre soli messaggi (collegata, persa, tornata) |
| Nessun fotogramma da 30 s | la telecamera è "senza video": il backend lo riceve con lo stato e la web app lo mostra |
| Disco < 10 GB liberi o arretrato > 30 GB | smette di salvare (un buco nel video, detto una volta) finché lo spazio torna |

### File registrati (demo)

`VideoRegistrato` legge il file a 10 fps in un thread che prepara al massimo 2 fotogrammi in anticipo, decodifica con
**un filo solo** (vedi §8.6). `VideoConCopiaPiccola` alterna il file grande e una sua copia a 640 px per lo standby.

---

## 3. Percezione condivisa

Codice: `casa/casa/percezione.py`. Per ogni fotogramma analizzato **un solo passaggio** dei modelli, condiviso da tutti
gli analizzatori di quella telecamera. I modelli sono caricati una volta sola e servono tutte le telecamere (ognuna ha
il suo tracker).

| Passo | Modello | Uscita | Soglie |
|---|---|---|---|
| Posa | **YOLO26s-pose** (predefinito) o **YOLO26n-pose** (quando si è indietro, §8.4), ONNX Runtime, `imgsz=640` | box delle persone + 17 keypoint COCO | persone da 0,1 per il tracker; "persona vista" senza traccia da 0,6 |
| Tracking | TrackTrack di Ultralytics (`tracker_casa.yaml`), compensazione del movimento della telecamera **spenta** (telecamere fisse) | id stabile per persona | — |
| Oggetti | **YOLO26n** COCO, in un **secondo thread in parallelo** alla posa, solo se un analizzatore della telecamera lo chiede (bevuta, farmaco, pasto) | bottiglia, bicchiere, tazza, ciotola, tavolo, 10 cibi | 0,25; contenitori incerti 0,05-0,25 solo per il gesto |

Il risultato è un'`Osservazione` (persone tracciate, persone viste, oggetti, contenitori incerti, immagine, ora vera).

Due filtri prima degli analizzatori:

- **Persone mai mosse** (`ferme.py`): una traccia che dalla nascita non si è mai mossa per 10 minuti (box spostato o
  cambiato > 5% o un keypoint sicuro > 10% dell'altezza, per almeno 1 s) è ignorata da cadute, farmaci, pasti e bevute
  finché non si muove. Nasce da un caso reale: un vestito appeso visto come persona al 75% per 15 minuti.
- **Telecamera spostata** (`spostamento.py`): all'avvio, ogni minuto e all'uscita dallo standby la scena si confronta
  con la foto salvata insieme alle zone (punti ORB, rapporto di Lowe 0,75, omografia RANSAC, ≥ 40 punti). Spostamento
  ≤ 1%: niente; ≤ 10%: **le zone seguono la telecamera**; di più: gli analizzatori che vivono di zone (farmaco, pasto,
  bagno, uscita, alzata notturna) si fermano e la finestra chiede di ridisegnare le zone. Su 153 controlli di
  telecamere fisse pubbliche: 0 azioni sbagliate.

---

## 4. Analizzatori: come si calcola ogni categoria

Ogni analizzatore riceve le osservazioni e restituisce **eventi grezzi** (`contratti/eventi.py`). Lo schema è sempre
"rete ibrida": **regole geometriche sullo scheletro** che decidono, **modelli specialisti** che confermano o misurano.

### 4.0 La regola comune del gesto "mano alla bocca"

Usata da bevuta, farmaco e pasto (`scheletro.py`). Un polso è "alla bocca" se dista dal naso meno di
**0,25 altezze del box** della persona **oppure meno di 1 larghezza di spalle** (seduti dietro un tavolo il box è
tagliato e alto la metà). Il gesto deve durare **0,8 s** (5 fotogrammi di fila a 5 fps), tollerando un buco di 0,6 s in
cui la posa perde il polso. Cosa sta facendo lo decide l'**oggetto vicino alla testa** (entro 0,2 altezze del box, visto
da 2 s prima a 2 s dopo): bicchiere/bottiglia = bevuta, pillola/blister/scatola = farmaco, cibo = boccone.

Tarato su Charades (test ufficiale): 87% dei gesti presi, precisione dei tratti 0,54. **Risultato debole**, dichiarato
in BENCHMARKS: per 17 keypoint bere, mangiare e prendere una pillola sono quasi lo stesso movimento.

### 4.1 Caduta — urgente

Codice: `caduta.py`, `classificatore_cadute.py`.

```mermaid
flowchart TD
    A["Persona tracciata"] --> B{"A terra?<br/>busto ≥ 60° dalla verticale<br/>e box largo ≥ alto<br/>fuori dalla zona letto"}
    B -->|no| A
    B -->|sì| C{"In piedi meno di 3 s prima?<br/>(caduta rapida)"}
    C -->|sì| D{"A terra da ≥ 2 s<br/>e ST-GCN conferma?<br/>3 finestre di fila ≥ 0,94<br/>e busto ≥ 70°"}
    D -->|sì| E["ALLARME<br/>confidenza 0,91"]
    C -->|no| F
    D -->|no| F{"A terra da ≥ 15 s?"}
    F -->|sì| G["ALLARME<br/>confidenza 0,5"]
    H["ST-GCN molto sicuro<br/>≥ 0,995 per 6 finestre (s) / 2 (n)"] --> I["ALLARME anche senza geometria<br/>confidenza 0,94"]
```

- **Geometria**: angolo del busto (spalle-anche) e proporzioni del box; se il corpo è tagliato dal bordo conta solo il
  busto o, senza busto, la dispersione di ≥ 5 punti del corpo. Isteresi: si esce da "a terra" solo dopo 1 s chiaramente
  in piedi (busto ≤ 30°). Se nella caduta il tracker cambia id, la traccia nuova eredita il momento "in piedi".
- **Classificatore ST-GCN** (grafo spazio-temporale sullo scheletro): finestre di 2 s a 5 fps, una ogni 0,5 s per
  persona, 3,5 ms ciascuna. Uscita softmax [normale, caduta, a terra]: si usa p(caduta) + p(a terra).
- **Confidenze** dalla validazione pubblica con la regola di Laplace (giusti + 1)/(allarmi + 2): 29/31 → 0,91,
  29/30 → 0,94; percorso senza conferma 0,5 (nessuna prova pubblica). Allarmi della stessa persona entro 10 s = uno solo.
- Quando la persona si rialza parte un secondo evento grezzo con la durata a terra: il backend lo unisce al primo.

Risultati sul test pubblico (98 video, 39 cadute): posa s 23/39 prese, 8 falsi allarmi/ora, F1 0,72; posa n 22/39,
F1 0,70. Con almeno 4 s di video dopo la caduta: 17/20 e 18/20. I falsi allarmi per ora sono pessimistici (clip brevi
piene di cadute).

### 4.2 Uscita dal portone — urgente

Codice: `uscita.py`. Solo la zona porta scelta nell'app come portone.

1. persona con i piedi nella zona porta allargata di 1,5×;
2. quando sparisce il portone è **aperto** (controllato mentre era lì o nell'attesa dopo);
3. non si vede più per **8 s**.

"Porta aperta" la dice il detector **YOLO26n `porta_det` v2** (door_open / door_closed, confidenza 0,5) sul ritaglio
della zona, **solo quando qualcuno è alla porta o è appena sparito** e al massimo ogni 0,5 s. mAP50 0,969 sulla
validazione, 0,838 sulle viste dall'alto/infrarosso; 63 ms. Senza pesi: regola provvisoria "la zona ha cambiato
aspetto" (`aspetto_zona.py`). Se l'uscita è in orario vietato o in pausa lo decide il backend.

### 4.3 Bevuta (acqua, ml)

Codice: `bevuta.py`.

```
ml = livello_sceso_px / altezza_contenitore_px × capienza_ml
```

La percentuale si misura sul contenitore nello stesso fotogramma: non conta se è lontano o vicino. **Il livello si
legge solo con un controllo sui pixel**, nessun modello del liquido.

1. **Tracce dei contenitori**: ogni bottiglia/bicchiere ha una traccia (IoU ≥ 0,3; nasce da ≥ 0,25, resta da ≥ 0,1).
   Una "cup" alta almeno il doppio della larghezza è una bottiglia.
2. **Sorso**: gesto mano alla bocca + contenitore vicino alla testa, **oppure** contenitore preso dal suo posto (polso
   entro 0,3 larghezze di spalle) e ancora via durante il gesto. Ogni gesto mentre è via = un sorso.
3. **Livello prima/dopo**: righe del contenitore fermo prima che venga preso e dopo che è rimesso giù (mediana di 5
   fotogrammi), allineate entro ±4 righe; il calo è la fascia di righe cambiate (differenza Lab > 8), valida solo se era
   liquido prima e aria dopo e se fuori dalla fascia sono cambiate ≤ 3 righe.
4. Se fallisce: riga del liquido fotogramma per fotogramma; se fallisce anche quella, **stima dai sorsi: 25 ml a
   sorso, massimo 100 ml** (`stimato`, il backend non ricalcola).

Confidenza: **0,96** con il confronto prima/dopo (sbaglia solo se sbagliano sia il gesto sia il calo: 5 cali falsi su
85 confronti), **0,37** con riga del liquido o stima (precisione della regola su Charades). Contenitori dentro la zona
portapillole ignorati.

**Bottiglia dalle 21 alle 21** (`bottiglia_giorno.py`): alle 21 si legge il livello della bottiglia appoggiata (entro
21:30). Il backend, se nelle 24 ore c'era una sola persona e la bottiglia non è stata riempita, calcola i ml come
**60% calo del livello + 40% somma delle bevute** dalla bottiglia.

### 4.4 Farmaco

Codice: `farmaco.py`, `riconoscimento_farmaci.py`, `gesti.py`. Tre parti:

| Parte | Regola | Modello (solo quando serve) |
|---|---|---|
| **1. Presa** | punto della mano (polso + 0,4 avambraccio) o punto delle dita (polso + 0,42 larghezze di spalle, proporzioni di Drillis & Contini) nella zona portapillole allargata 1,5×, **per almeno 1 s** (un over-60 impiega ~2 s per prendere un oggetto piccolo, Purdue Pegboard) | `farmaci_det` YOLO26n v3 (pillola, blister, scatola, portapillole, scomparto) **solo durante una presa**, al massimo ogni 0,2 s, sulla zona e intorno al naso |
| **2. Gesto** | mano alla bocca entro 2 minuti dalla presa; un contenitore alla bocca senza farmaco visto è una bevuta | — |
| **3. Quale farmaco** | ritagli di scatola/blister (max 8) confrontati con le foto caricate nell'app, somiglianza del coseno ≥ 0,75 | **CLIP ViT-B/16 congelato**, solo **una volta alla fine dell'evento** |

Dopo il gesto l'evento aspetta fino a 90 s una bevuta della stessa persona. Confidenza: **0,5** base + 0,1 portapillole
aperto + fino a 0,15 farmaco visto (0,15 × confidenza del rilevatore) + 0,1 riconosciuto + 0,15 ha bevuto dopo (massimo 1). Pesi scelti a priori: non esistono
video pubblici di persone che prendono farmaci.

**Pillola senza portapillole**: un gesto alla bocca con un contenitore per meno di metà del gesto che il **modello dei
gesti** (regressione logistica su 10 misure dello scheletro, pochi numeri in JSON) chiama "pillola". Diventa solo
"pillola possibile" con una clip di 5 s (25 foto): **conta come dose solo se la famiglia risponde sì** nella web app.

### 4.5 Pasto

Codice: `pasto.py`.

1. **A tavola**: punto della mano o anca nella zona tavolo (fuori dal portapillole allargato).
2. **Si apre** dopo **3 gesti alla bocca in 3 minuti**. Motivo: nel Clemson Cafeteria Study un boccone ogni
   14,7 ± 5,6 s; al ritmo più lento plausibile (~2/min) e con il 79% dei gesti presi, 3 in 3 minuti apre un pasto lento
   circa 8 volte su 10 (Poisson).
3. **Conta** se dura almeno **2 minuti** e c'è **cibo nuovo** rispetto alla foto del tavolo vuoto (scattata quando
   nessuno è a tavola da 60 s, massimo ogni 10 minuti) **oppure** il cibo già presente scende almeno del 35%.
4. **Quanto ha mangiato**: segmentazione **YOLO26n-seg `cibo`** sul ritaglio del tavolo, **solo all'inizio e alla
   fine** del pasto (3 misure, mediana), coprendo il piatto solo con braccia, busto e testa dello scheletro:
   `mangiato % = 100 × (1 − area dopo / area prima)` → **< 35% "meno di metà", 35-75% "metà", > 75% "tutto"**.

Confidenza: 0,5 + 0,2 se anche il detector COCO ha visto il cibo nuovo + 0,3 se il cibo è sceso di un terzo. Limite
dichiarato: la percentuale mangiata non è mai stata misurata su piatti reali prima/dopo, solo le maschere (mAP50 0,667).

### 4.6 Alzata notturna

Codice: `alzata_notturna.py`. Solo negli `orari_notte` (predefinito 22:00-07:00).

- Con zona letto: un'alzata comincia quando a letto ci sono meno persone del solito (numero stabile per 5 s) **e**
  qualcuno è visto fuori dal letto per **≥ 30 s**; finisce quando torna a letto per 5 s. Chi sparisce sotto le coperte
  non è un'alzata.
- Senza zona letto: una presenza di ≥ 3 s nella stanza diventa un'alzata in quella stanza; il backend unisce le stanze.

### 4.7 Ore a letto ("in bed", mai "sleep")

Codice: `sonno.py`. Dalle telecamere non si può sapere se dorme: si misura il tempo a letto.

- Letto trovato dal detector COCO (classe `bed` ≥ 0,4) **al primo fotogramma e poi ogni 10 minuti**; se c'è una zona
  letto vale solo un letto che la tocca; senza detector vale la zona.
- Box interno: lati × 0,75, poi allargato in alto di metà altezza del letto. Dentro = punto medio delle anche nel box.
- "A letto" a maggioranza sugli ultimi 2 s; **entra dopo 3 minuti** di fila dentro, **esce dopo 3 minuti** fuori.
- Il backend somma i pezzi che iniziano tra 2 h prima e 4 h dopo la notte; le alzate sono i buchi tra un pezzo e l'altro.

### 4.8 Agitazione (pacing)

Codice: `agitazione.py`. Un campione al secondo della posizione dei piedi. In movimento se ≥ 0,2 altezze del box al
secondo; inversione = girata > 120°. Episodio interrotto da 20 s fermo o 20 s a tavola/letto. **Agitazione se dura
≥ 3 minuti con ≥ 6 inversioni**. Regole provvisorie: nessuna misura pubblica.

### 4.9 Inattività — urgente

Codice: `inattivita.py`. Una sola per tutta la casa. Di giorno, **nessuna persona vista da nessuna telecamera per
`ore_inattivita` ore** (predefinito 3). Le ore contano solo fuori dalla notte e non mentre è aperto un pezzo di sonno.
Prima dell'allarme fa una **posa di controllo** sull'ultimo fotogramma delle telecamere in standby (chi dorme fermo sul
divano non cambia i pixel). L'avviso urgente nasce solo se, quando arriva, la persona non si è già rivista.

### 4.10 Visite al bagno (spente di base)

Codice: `bagno.py`. La zona è la porta del bagno vista da fuori: una persona alla porta sparisce per 8 s (entra) e una
traccia nuova compare alla stessa porta nei suoi primi 2 s (esce). Conta se dura **30 s - 2 ore**.

### Riepilogo per categoria

| Categoria | Urgente | Regola principale | Modello specialista | Quando gira lo specialista |
|---|---|---|---|---|
| Caduta | sì | busto ≥ 60°, box largo, caduta in < 3 s, 2 s a terra | ST-GCN (PyTorch) | ogni 0,5 s per persona tracciata (3,5 ms) |
| Uscita | sì | piedi al portone, sparito 8 s con porta aperta | YOLO26n `porta_det` | solo con qualcuno alla porta, max ogni 0,5 s |
| Bevuta | no | gesto + contenitore, livello in pixel | — (solo COCO condiviso) | — |
| Farmaco | no | presa ≥ 1 s + gesto entro 2 min | `farmaci_det`, CLIP, modello gesti | farmaci_det durante la presa; CLIP a fine evento; gesti solo su un gesto senza portapillole |
| Pasto | no | 3 gesti in 3 min, ≥ 2 min, cibo nuovo | YOLO26n-seg `cibo` | inizio e fine pasto + foto del tavolo vuoto max ogni 10 min |
| Alzata notturna | no | fuori dal letto ≥ 30 s di notte | — | — |
| A letto | no | anche nel box interno 3 min | detector COCO `bed` | primo fotogramma e ogni 10 min |
| Agitazione | no | ≥ 3 min, ≥ 6 inversioni | — | — |
| Inattività | sì | nessuno per 3 h di giorno | posa di controllo | solo allo scadere delle ore |
| Bagno | no | sparito alla porta 30 s - 2 h | — | — |

---

## 5. Registro locale e invio al server

Codice: `registro.py`, `invio.py`.

1. Ogni evento si salva prima nel **registro SQLite locale** (sopravvive a rete assente e riavvii).
2. **Urgenti** (caduta, uscita, inattività): inviati **subito**. Gli altri a **lotti ogni 60 s**, 50 per richiesta,
   timeout 15 s. Gli eventi dell'ultimo secondo partono solo quando non si può più tornare indietro (§8.1).
3. Errori: rete o 5xx → si ritenta al giro dopo; 400/422 → "rifiutato", esce dalla coda; altri 4xx → si ritenta.
   Rimandare non crea doppioni: il backend ignora un `id` già visto.
4. Ogni minuto `POST /programma-casa/stato` con il **ritardo dell'analisi** e le telecamere senza video.
5. Ogni 5 minuti `GET /programma-casa/personalizzazione`: se la famiglia ha cambiato farmaci, notte, portone…, le
   impostazioni nuove valgono dal primo fotogramma catturato dopo il salvataggio, **senza riavvio e senza perdere la
   coda**.

---

## 6. Backend: coordinamento, regole, avvisi, report

Codice: `backend/backend/` — dettagli dell'API in [contratti/API.md](contratti/API.md).

**Archivio**: ogni evento grezzo si salva così com'è (niente si perde, tutto si può ricalcolare).

**Coordinatore** (`coordinatore.py`): a ogni lettura raggruppa i grezzi dello **stesso tipo** che si sovrappongono o
distano **≤ 10 s**, da qualunque telecamera, in un evento coordinato: inizio il più presto, fine la più tardi,
confidenza la più alta, valori e foto dal grezzo più sicuro (i ml di una bevuta vista da due telecamere non si
sommano). Eccezioni: due farmaci riconosciuti diversi restano due eventi; simulato e vero mai insieme.

**Regole** (`regole.py`), solo sugli eventi coordinati:

| Regola | Calcolo |
|---|---|
| Stato della dose | prima presa da 60 min prima a `tolleranza_minuti` (30) dopo → `in_orario`; fino a 120 min dopo → `in_ritardo`; finestra finita → `saltata` (+ promemoria); pillola possibile non confermata → `forse` |
| Uscita vietata | inizio dell'uscita dentro una fascia di `orari_uscita_vietati` |
| ml della bevuta | se il contenitore è nella personalizzazione: `percentuale / 100 × capienza_ml` |
| Bottiglia 21-21 | 60% calo del livello + 40% bevute, solo con una persona e nessun riempimento |
| Notte e letto | alzate negli `orari_notte`; pezzi di "a letto" da 2 h prima a 4 h dopo la notte |

**Avvisi** (`allarmi.py`): urgente per **caduta** (sempre), **uscita** (in orario vietato, allarme attivo e non in
pausa), **inattività** (se la persona non si è già rivista). Promemoria: **farmaco saltato**; **acqua poca** al massimo
uno al giorno tra le 16 e le 17 se ha bevuto meno di metà dell'obiettivo (predefinito 1500 ml) e la casa ha mandato
eventi nelle ultime 24 h.

**Report** (`report.py`): giornaliero, settimanale, mensile. I **cambi di routine** confrontano il periodo con le 4
settimane prima (servono ≥ 14 giorni prima e ≥ 3 nel periodo) e segnalano solo differenze tra le medie oltre soglia:
sveglia 60 min, a letto 40 min, acqua 300 ml e 25%, pasti 0,7/giorno, agitazione 10 min e 50%, bagno 1,75/giorno e
0,9/notte, uscite 1,25/giorno. Soglie **proposte**: poco sopra la differenza massima di 99 settimane normali su 100
nello storico simulato.

---

## 7. Web app

Codice: `webapp/src/`. Legge solo **eventi coordinati**, avvisi e report già calcolati: nessuna elaborazione video.

- **Avvisi** riletti ogni **10 s**; Today e Cameras ogni **30 s**. Gli urgenti compaiono in rosso e, se permesso,
  generano una notifica del browser anche con la scheda in secondo piano (non a browser chiuso).
- **Conferma della pillola possibile**: la clip di 25 foto scorre a 5 al secondo; sì → conta come dose, no → l'evento
  si toglie.
- **Inserimenti a mano** dei familiari (bevute, pasti, dosi) si sommano ai dati delle telecamere con l'etichetta
  "logged by family".
- Mostra il ritardo di SAGE Home e le telecamere senza video (dallo stato inviato ogni minuto).
- Unità metriche o USA: i dati restano in ml, si converte solo a video.
- Casa demo pubblica in sola lettura (`/demo/...`), case dei clienti con login (`/casa/...`).

---

## 8. Ottimizzazione per PC con poca CPU

Il PC di riferimento (Ryzen 5 3500U, nessuna GPU) **non regge** posa s + oggetti su ogni fotogramma a 10 fps
(~175-186 ms a fotogramma con ONNX = ~1,8 s di calcolo per secondo di video). SAGE Home lo gestisce con cinque
meccanismi che si combinano.

```mermaid
stateDiagram-v2
    [*] --> Normale
    Normale: Normale — 5 fps analizzati su 10 letti
    Veloce: Veloce — 10 fps per 5 s dopo l'ultimo segno
    Standby: Standby — solo controllo pixel, 0 modelli
    NotteLenta: Notte lenta — 1 fotogramma ogni 3 s
    NottePiena: Notte a ritmo pieno — 5 fps per 5 s

    Normale --> Veloce: primo segno (mano al portapillole,<br/>contenitore in mano, persona al portone)<br/>+ ritorno indietro di 1 s
    Veloce --> Normale: 5 s senza segni
    Normale --> Standby: pixel fermi da 3 s<br/>e nessun analizzatore in attesa
    Standby --> Normale: pixel cambiati<br/>+ rianalisi dell'ultimo secondo
    Normale --> NotteLenta: orari_notte
    NotteLenta --> NottePiena: qualcuno compare / sparisce / cade<br/>+ rianalisi dell'intervallo
    NottePiena --> NotteLenta: 5 s senza cambiamenti
    NotteLenta --> Standby: pixel fermi da 3 s
```

### 8.1 Ritmo variabile: 10 letti, 5 analizzati, 10 dopo un segno

Codice: `principale.py` (`FPS_LETTURA`, `FPS_NORMALI`, `SECONDI_DOPO_IL_SEGNO`), `segni.py`.

- Si **leggono 10** fotogrammi al secondo ma se ne **analizzano 5** (uno su due): metà del calcolo.
- Al **primo segno** di un evento veloce si passa a **tutti e 10** per 5 s dopo l'ultimo segno. I segni sono solo tre:
  mano nella zona portapillole (farmaco), contenitore in mano (bevuta), persona vicino al portone (uscita).
  Cadute, pasti, sonno e alzate **non** accelerano: chi è caduto resta a terra, pasti e alzate durano minuti.
- **Ritorno indietro senza perdere l'inizio**: si tengono in memoria gli ultimi 11 fotogrammi letti e, per gli ultimi 5
  analizzati, una copia dello stato (tracker + analizzatori). Al segno si rimette lo stato di 1 s fa e si rianalizzano
  in ordine tutti i fotogrammi da lì: il gesto ha 10 fps dall'inizio. Gli eventi partono solo quando il passo esce
  dall'ultimo secondo, perché un ritorno indietro li rifà.
- La copia dello stato non copia i modelli né le tracce già rimosse dal tracker: dopo ore di lavoro erano 1000 e la
  copia costava **26 ms** a fotogramma, ora **1 ms**.

### 8.2 Standby a scena ferma

Codice: `standby.py`, `principale.py` (`puo_andare_in_standby`, `fotogramma_in_standby`). Attivo sempre, disattivabile
con `--senza-risparmio`.

**Controllo dei pixel** su ogni fotogramma letto (a ritmo pieno, 10 fps):

1. riduzione a **64 px di larghezza** con `INTER_AREA` (fa la media dei blocchi e smorza il rumore) e conversione in grigi;
2. un pixel è cambiato se differisce di più di **15 livelli**;
3. il fotogramma è cambiato se lo sono più dello **0,3%** dei pixel;
4. il confronto è con **l'ultimo fotogramma cambiato**, non con quello subito prima: un movimento lento (chi si alza
   piano dal letto) cambia poco tra due fotogrammi ma si somma.

Costo: **~2,5 ms** per un 1080p, quasi tutto la riduzione. Dal vivo lo fa il thread di cattura, non il ciclo principale.

**Si entra in standby** se tutte le condizioni sono vere:

| Condizione | Perché |
|---|---|
| nessun pixel cambiato da **3 s** | la scena è ferma |
| gli analizzatori hanno già visto la scena ferma | non si perde l'ultimo stato |
| non si è in modalità veloce | un gesto è in corso |
| **nessun analizzatore `in_corso()`** (mai con una persona a terra, un pasto aperto, un farmaco in attesa…) | gli analizzatori che aspettano che passi il tempo devono continuare a vederlo |
| non si aspetta la lettura della bottiglia delle 21 | in standby non si misura niente |

In standby **zero modelli**: si fa solo il controllo dei pixel. Gli analizzatori restano come erano (chi non si vede
non è "sparito"). Per i file della demo si legge la copia piccola a 640 px.

**Al risveglio** (pixel cambiati): controllo di spostamento della telecamera, poi **rianalisi dell'ultimo secondo in
memoria**, così l'inizio del movimento non si perde. Eccezioni che svegliano o guardano comunque: posa di controllo
dell'inattività, lettura della bottiglia alle 21.

Soglie scelte su video pubblici (86 video di cadute e 6 Intel sample videos, scheletri della posa come verità):
**nessun movimento perso** in standby (solo 0,1 s in cui la posa già perdeva una persona ferma). Soglie più larghe
(25 livelli o 1% dei pixel) davano più standby ma perdevano movimenti veri.

| Video | Sempre acceso | Con standby | |
|---|---|---|---|
| Stanza ferma 1080p30 con rumore, 180 s | — | **0,10 s / 0,16 s di CPU** per secondo di video | stanza vuota: ~2% di un core invece di ~8 core-secondi |
| Giornata simulata 768×432, 379 s | 1,26 / 8,28 | **0,65 / 4,22** | metà dei fotogrammi analizzati |

Limite: una TV accesa, foglie al vento o una luce che lampeggia tengono la telecamera sveglia (non ci sono zone da
ignorare).

### 8.3 Notte lenta: un fotogramma ogni 3 s

Codice: `principale.py` (`notte_lenta`, `controlla_la_notte`, `momento_del_cambiamento`).

Negli `orari_notte`, a scena non ferma, si analizza **1 fotogramma ogni 3 s** e se ne tengono in memoria 41 (i 3 s
più il secondo prima). Dopo ogni analisi:

- **qualcuno compare o sparisce**: il momento esatto si trova per **bisezione** tra i fotogrammi in memoria (3-4 pose
  senza tracker invece di 15) e si rianalizza a ritmo pieno da 1 s prima;
- **qualcuno è appena a terra fuori dal letto, o ci sono meno persone in piedi di prima**: si rianalizza **tutto
  l'intervallo** a ritmo pieno, perché il classificatore delle cadute vuole la sequenza intera. Con il solo "a terra",
  sul test pubblico la posa s perdeva 6 cadute su 23;
- poi si resta a ritmo pieno 5 s dopo l'ultimo cambiamento.

Giornata simulata: **0,29 / 1,88** (404 fotogrammi analizzati) contro 1,26 / 8,28 sempre acceso.

### 8.4 Regola del ritardo: cambio della taglia di YOLO pose

Codice: `principale.py` (`CambioPosa`, `controlla_la_posa`, `AvvisoRitardo`).

**Ritardo** = adesso − ora di cattura del fotogramma più vecchio in coda. Siccome i fotogrammi aspettano su disco, il
ritardo misura quanto l'analisi è indietro rispetto alla realtà.

```mermaid
flowchart LR
    S["Posa s<br/>più accurata<br/>~120 ms"] -->|"ritardo > 30 s<br/>e nessuna caduta in corso"| N["Posa n<br/>~45 ms<br/>quasi metà del tempo"]
    N -->|"tutte le code vuote<br/>(ritardo = 0)<br/>e nessuna caduta in corso"| S
```

- **s → n** sopra **30 s** di ritardo; **n → s** solo quando **tutte le code sono vuote**. L'isteresi (30 s per
  scendere, 0 per risalire) evita di oscillare tra le due.
- **Mai a metà di una caduta**: il cambio aspetta che nessun analizzatore delle cadute sia in corso.
- Al cambio: partono gli eventi dell'ultimo secondo (non si torna indietro a prima del cambio), ogni analizzatore
  delle cadute passa al **classificatore ST-GCN allenato sugli scheletri della posa nuova** (soglia 0,94 per entrambe;
  "molto sicuro" 6 finestre con la s, 2 con la n). Tracker e stato "a terra / in piedi" restano.
- Le due pose e i due classificatori si **caricano all'avvio**: il cambio è immediato.
- Solo dal vivo e con `--posa auto`; i video registrati usano sempre la s.
- Messaggi alla famiglia, senza numeri tecnici: "X minutes behind" oltre **2 minuti** (ripetuto ogni 10 minuti),
  "caught up" sotto 10 s.

Costo dell'accuratezza persa: sul test pubblico delle cadute la n prende 22/39 contro 23/39 della s, con gli stessi
falsi allarmi per ora (F1 0,70 contro 0,72). Ultimo freno: oltre **30 GB di arretrato** su disco il thread di cattura
smette di salvare finché l'analisi non recupera.

### 8.5 Modelli specialisti solo quando servono

Codice: `principale.py` (`Specialisti`, `carica_specialisti`) e i singoli analizzatori.

Due livelli di risparmio:

1. **Caricamento**: un modello si carica solo se almeno una telecamera ha l'analizzatore che lo usa. Il detector degli
   oggetti COCO si carica solo se una telecamera ha bevuta, farmaco o pasto. Senza pesi, l'analizzatore ripiega su una
   regola (porta: "la zona ha cambiato aspetto"; cadute: solo geometria; pasto: quanto ha mangiato non misurato).
   Quando cambiano le impostazioni i modelli già caricati restano.
2. **Esecuzione**: anche caricati, girano solo quando il loro momento arriva.

| Modello | ms (Ryzen 5 3500U) | Gira su ogni fotogramma? | Quando gira davvero |
|---|---|---|---|
| YOLO26s-pose / n-pose | ~120 / ~45 (ONNX) | sì, se il fotogramma è da analizzare | mai in standby; 1 ogni 3 s nella notte lenta |
| YOLO26n oggetti (COCO) | ~36 (ONNX), in parallelo alla posa | solo su telecamere con bevuta/farmaco/pasto | come la posa |
| ST-GCN cadute | 3,5 per finestra | no | 1 finestra ogni 0,5 s per persona tracciata |
| `porta_det` | 63 (PyTorch; ora ONNX) | no | solo con qualcuno alla porta o appena sparito, max ogni 0,5 s |
| `farmaci_det` | 67 (PyTorch; ora ONNX) | no | solo durante una presa (mano sul portapillole), max ogni 0,2 s, max 8 ritagli |
| CLIP ViT-B/16 | — (non misurato in BENCHMARKS) | no | una volta per evento farmaco, sui ritagli raccolti |
| Modello gesti | trascurabile (regressione logistica, numpy) | no | solo su un gesto alla bocca senza portapillole |
| `cibo` YOLO26n-seg | 89 su 1080p intero (PyTorch), solo sul ritaglio del tavolo | no | inizio e fine pasto (3 misure), foto del tavolo vuoto max ogni 10 min, ogni 10 s a tavola senza cibo |
| COCO `bed` | come il detector oggetti | no | primo fotogramma e ogni 10 min |
| Posa di controllo | come la posa | no | solo quando l'inattività sta per scadere |

Nota: i millisecondi PyTorch di BENCHMARKS sono precedenti al passaggio a ONNX Runtime, che ha reso i detector YOLO
circa il 40% più veloci con uscite identiche (differenze < 0,001 px).

### 8.6 Altri accorgimenti

| Accorgimento | Guadagno misurato |
|---|---|
| **ONNX Runtime** invece di PyTorch per tutti i YOLO (`dynamic=True`, stesso ridimensionamento) | posa n 77-81 → 44-49 ms, posa s 165-184 → 117-125 ms, oggetti 64-68 → 35-37 ms; uscite e eventi identici |
| Oggetti in un **secondo thread** mentre gira la posa (ONNX Runtime rilascia il GIL) | posa n + oggetti 106-117 → 99-102 ms |
| Decodifica video con **un filo solo** | standby su 1080p30: da 0,26 a 0,10 s di CPU per secondo di video |
| `grab()` senza decodifica per i fotogrammi fuori griglia | si decodificano solo i 10 al secondo che servono |
| Compensazione del movimento del tracker spenta | ~11 ms a fotogramma risparmiati (misura del progetto ARGO) |
| Copia dello stato senza tracce rimosse | 26 → 1 ms a fotogramma dopo ore di lavoro |
| Thread di Torch = core fisici (4) | 162 ms contro 199 con 8 (provato 2-8) |

---

## 9. Numeri complessivi di velocità

Programma intero, una telecamera, tutti gli analizzatori, quattro zone, posa s, Ryzen 5 3500U, PyTorch (prima di ONNX).
Unità: **secondi di orologio / secondi di CPU (somma dei core) per secondo di video**. Sotto 1,0 di orologio tiene il
passo con il tempo reale.

| Video | Sempre acceso | Standby (giorno) | Notte lenta |
|---|---|---|---|
| Giornata simulata 768×432, 379 s | 1,26 / 8,28 | **0,65 / 4,22** | **0,29 / 1,88** |
| Movimento continuo 1080p60, 76 s | 1,44 / 9,57 | 1,46 / 9,49 (lo standby non scatta mai) | 1,13 / 7,01 |
| Stanza ferma 1080p30, 180 s | — | **0,10 / 0,16** | — |

Lettura onesta: con **movimento continuo** lo standby non aiuta e la posa s **non tiene il passo** su questo PC; è lì
che interviene il cambio a posa n (§8.4) e, se non basta, l'arretrato su disco, che si smaltisce quando la scena torna
ferma. Con ONNX (pose n) il programma intero su tre video pubblici è passato da 85,8 a 64,8 s.

---

## 10. Incoerenze trovate

Scrivendo questo documento ho confrontato codice e documenti; la regola è che **vale sempre il codice**. Sono state
corrette in BENCHMARKS.md e nei commenti del codice (17/12):

| Punto | Prima nei documenti | Codice (ora anche nei documenti) |
|---|---|---|
| Allarme caduta senza conferma | 30 s a terra (BENCHMARKS.md, commento di `ferme.py`) | `SECONDI_A_TERRA_SENZA_CONFERMA = 15.0`; i risultati delle cadute erano misurati con 30 s e non sono stati rimisurati |
| Acqua stimata per sorso | 20 ml (BENCHMARKS.md, commento di `bevuta.py`) | `ML_A_SORSO = 25` |
| Durata del gesto | "almeno 1,0 s" | `SECONDI_GESTO = 0.8`: sono gli stessi 5 fotogrammi a 5 fps contati dal primo all'ultimo, non una regola diversa |
| Modelli YOLO | "`.pt` più veloci di ONNX, il programma usa `.pt`" | tutti i YOLO girano in ONNX Runtime; le tabelle di velocità misurate con PyTorch sono segnate come tali e vanno rimisurate |

## 11. Riferimenti

Metodi e studi usati nelle regole (le misure del progetto sono in [BENCHMARKS.md](BENCHMARKS.md)):

- ST-GCN — Yan, Xiong, Lin, *Spatial Temporal Graph Convolutional Networks for Skeleton-Based Action Recognition*,
  AAAI 2018. [arXiv:1801.07455](https://arxiv.org/abs/1801.07455)
- CLIP — Radford et al., *Learning Transferable Visual Models From Natural Language Supervision*, ICML 2021.
  [arXiv:2103.00020](https://arxiv.org/abs/2103.00020)
- YOLO26 e tracker — documentazione Ultralytics. [docs.ultralytics.com](https://docs.ultralytics.com/)
- Keypoint COCO a 17 punti — Lin et al., *Microsoft COCO: Common Objects in Context*, ECCV 2014.
  [arXiv:1405.0312](https://arxiv.org/abs/1405.0312)
- ORB — Rublee et al., *ORB: an efficient alternative to SIFT or SURF*, ICCV 2011.
  [doi:10.1109/ICCV.2011.6126544](https://doi.org/10.1109/ICCV.2011.6126544)
- Rapporto di Lowe — Lowe, *Distinctive Image Features from Scale-Invariant Keypoints*, IJCV 2004.
  [doi:10.1023/B:VISI.0000029664.99615.94](https://doi.org/10.1023/B:VISI.0000029664.99615.94)
- RANSAC — Fischler, Bolles, *Random Sample Consensus*, Communications of the ACM 1981.
  [doi:10.1145/358669.358692](https://doi.org/10.1145/358669.358692)
- Proporzioni del corpo (mano 0,108, spalle 0,259 dell'altezza) — Drillis, Contini, *Body Segment Parameters*,
  New York University, 1966.
- Tempo di presa negli over 60 (Purdue Pegboard) — Desrosiers et al., 1995.
- Ritmo dei bocconi (Clemson Cafeteria Study, 271 persone, 24.088 bocconi) — Shen et al., IEEE Journal of Biomedical
  and Health Informatics, 2017.
- Dataset delle cadute: CAUCAFall, GMDCSA-24, UR Fall, Le2i; dei gesti: Charades. Licenze e split in BENCHMARKS.md.
