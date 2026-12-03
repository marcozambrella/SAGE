# API del backend SAGE

Contratto tra backend, web app e programma di casa. I modelli dei dati sono in `contratti/contratti/`
(`eventi.py`, `configurazione.py`, `report.py`); FastAPI li usa direttamente e pubblica la documentazione su `/docs`.
Tutto in JSON, date e ore con fuso orario (ISO 8601). I giorni dei report si contano nel `fuso_orario` della casa.

## Come è fatta la demo (D21-D23, D27-D29)
- **Niente login.** La web app salva la personalizzazione dell'utente solo nel suo browser: il backend non la vede.
  Flusso: apertura → personalizzazione → "Coming soon" (prossime funzioni) → dashboard vuota con
  "Waiting for camera setup" e il pulsante "Open demo home".
- **Il backend gestisce una sola casa: la casa demo.** I dati arrivano dal programma di casa, che elabora sul PC di
  Marco (o su Kaggle) i video registrati; la web app li legge in sola lettura, senza autenticazione.
- La web app non elabora video e non si collega alle telecamere.

## Casa demo (lettura pubblica, per la web app)
Risultati veri dei modelli sui video registrati più lo storico simulato (`simulato: true`).

| Metodo | Percorso | Risposta |
|---|---|---|
| GET | `/demo/personalizzazione` | `Personalizzazione` della casa demo (farmaci, contenitori, telecamere previste, regole) |
| GET | `/demo/periodo` | `{dal, al}`: primo e ultimo giorno (AAAA-MM-GG) con eventi nella casa demo, `null` se non ce ne sono |
| GET | `/demo/eventi?dal=&al=&tipo=` | `list[Evento]` **coordinati** (vedi sotto) in ordine di `inizio`; `dal` e `al` sono date AAAA-MM-GG comprese, nel fuso della casa; `foto_prova` sempre `null` qui, `ha_foto` dice se c'è |
| GET | `/demo/eventi/{id}/foto` | JPEG della foto di prova (404 se non c'è) |
| GET | `/demo/report/giornaliero?data=AAAA-MM-GG` | `ReportGiornaliero` |
| GET | `/demo/avvisi?data=AAAA-MM-GG` | `list[Avviso]` del giorno (di base oggi, nel fuso della casa) in ordine di `ora` |
| GET | `/demo/report/settimanale?dal=AAAA-MM-GG` | `ReportPeriodo` dei 7 giorni da `dal` |
| GET | `/demo/report/mensile?mese=AAAA-MM` | `ReportPeriodo` del mese |

I trend si disegnano con `ReportPeriodo.giorni` (una riga per giorno). Le foto di prova della casa demo sono
pubbliche: vengono dai video che Marco registra apposta per la demo.

## Programma di casa (header `Authorization: Bearer <token casa>`)
Il token è la variabile `TOKEN_CASA`: sta nel file `.env` del programma di casa e in `backend/.env`, mai nel repo.

| Metodo | Percorso | Corpo → risposta |
|---|---|---|
| PUT | `/programma-casa/personalizzazione` | `Personalizzazione` (dal file locale `ConfigurazioneCasa`, senza sorgenti né zone) → `Personalizzazione`; serve al backend per orari dei farmaci, orari vietati e notte |
| POST | `/programma-casa/eventi` | `list[Evento]` **grezzi** (una telecamera e un analizzatore ciascuno) → `{ricevuti, nuovi}`; un `id` già visto viene ignorato; gli urgenti creano subito un avviso |

## Coordinamento degli eventi (Marco, 24/11)
Lo stesso fatto può arrivare più volte: da telecamere diverse, dalla stessa telecamera in pezzi vicini, o rimandato
dopo un errore di rete. Il backend non deve né duplicarlo né perderlo:
- **Ogni evento grezzo ricevuto si salva così com'è** (idempotente sull'`id`): niente si perde, e si può sempre
  ricalcolare.
- **Il coordinatore** del backend raggruppa gli eventi grezzi dello stesso `tipo` che si sovrappongono nel tempo o
  sono vicini (stessa finestra dell'unione del programma di casa), da qualunque telecamera, in un **evento
  coordinato**: `id` del primo grezzo, `inizio` il più presto, `fine` la più tardi, `fonti` tutte, `confidenza` la
  più alta, `valori` e foto dal grezzo più sicuro (i ml di una bevuta vista da due telecamere non si sommano),
  `stanze` dell'alzata notturna unite.
- Web app, report e avvisi usano **solo gli eventi coordinati**. Un avviso urgente nasce una volta per evento
  coordinato: i doppioni che arrivano dopo lo aggiornano ma non ne creano un altro.
- Il programma di casa manda gli eventi grezzi senza fonderli (tiene il suo registro locale per quando manca la rete).

## Avvisi nella web app (D60, Marco 02/12: Telegram tolto)
Niente più bot Telegram: il backend scrive allarmi e promemoria come `Avviso` (`report.py`) e la web app li legge.
- **Urgenti** (`urgente: true`), uno per evento coordinato, con `evento_id` per aprire la foto in History:
  - **caduta**: sempre;
  - **uscita**: se è in un orario vietato, l'allarme è attivo e non in pausa;
  - **inattività**: solo se, quando arriva, la persona non si è ancora rivista (Marco, 26/11); altrimenti l'evento
    resta solo nel registro e nei report.
- **Promemoria** (`urgente: false`):
  - **farmaco_saltato**: quando finisce la finestra di una dose senza presa;
  - **acqua_poca**: al massimo uno al giorno, tra le 16:00 e le 17:00 della casa, se ha bevuto meno di metà
    dell'obiettivo, `regole.promemoria_acqua_attivo` è vero e la casa ha mandato eventi veri nelle ultime 24 ore.
- L'`id` di un avviso è stabile (lo stesso a ogni lettura).
- La web app legge gli avvisi ogni 10 s mentre è aperta. Gli urgenti compaiono in rosso in Today ("Needs your
  attention") e in Alerts e, se la famiglia l'ha permesso, fanno partire una notifica del browser anche con la scheda
  in secondo piano (non con il browser chiuso). I promemoria compaiono come avvisi in Today. La web app ricorda nel
  browser gli `id` già notificati.
- Pausa e spegnimento dell'allarme uscita si decidono nella web app (`regole.pausa_fino_a`,
  `regole.allarme_uscita_attivo`).

## Regole che calcola il backend (non il programma di casa)
- **Stato delle dosi**: per ogni farmaco e orario previsto, la prima presa con quel `farmaco_id` (o non riconosciuta)
  vicino all'orario (D38): da 1 ora prima fino a `tolleranza_minuti` dopo → `in_orario`; fino a 2 ore dopo →
  `in_ritardo` con `minuti_ritardo`; finita la finestra senza presa → `saltata` (avviso `farmaco_saltato`); finestra non
  ancora finita → `in_attesa`.
- **Uscita in orario vietato**: `inizio` dell'uscita dentro una fascia di `orari_uscita_vietati`; il backend lo
  scrive in `valori.in_orario_vietato`.
- **ml della bevuta** (Marco, 24/11): la `percentuale` viene dal programma di casa, misurata in ogni fotogramma come
  rapporto tra pixel scesi e altezza del contenitore nello stesso fotogramma, quindi vale anche se il contenitore
  è più lontano o più vicino. Se `contenitore_id` è nella personalizzazione, il backend ricalcola
  `ml = percentuale / 100 × capienza_ml` di quel contenitore; altrimenti tiene i ml del programma di casa.
- **Livello della bottiglia dalle 21 alle 21** (Marco, 04/12): alle 21 il programma di casa legge il livello della
  bottiglia appoggiata e manda un evento `bottiglia_giorno` per le 24 ore appena finite (`inizio` le 21 del giorno
  prima, `fine` le 21 di oggi), con i due livelli, `piu_persone` e `riempita`. Il backend applica la regola solo se
  in quelle 24 ore c'era una persona sola (nessun fotogramma con due o più persone), la bottiglia non è mai stata
  riempita o cambiata e i due livelli sono letti. In quel caso i ml bevuti dalla bottiglia diventano una media
  pesata: 60% `(livello_inizio − livello_fine) / 100 × capienza_ml` e 40% la somma delle bevute coordinate dalla
  bottiglia nelle stesse 24 ore. La differenza rispetto alla somma va in `correzione_bottiglia_ml` del giorno in cui
  finiscono le 24 ore ed è già compresa in `acqua_ml`. Bicchieri e tazze si sommano come prima. Altrimenti
  `correzione_bottiglia_ml` è `null` e resta la regola di sempre. Gli eventi `bottiglia_giorno` servono ai report e
  non compaiono in `GET /demo/eventi` senza `tipo`.
- **Aderenza ai farmaci**: `null` se nel periodo non c'è ancora nessuna dose valutata.
- **Quanto ha mangiato** (Marco, 25/11): niente percentuale, tre categorie. Il programma di casa arrotonda la
  percentuale del piatto: sotto il 35% `meno_di_meta`, dal 35 al 75% `meta`, oltre il 75% `tutto`; `null` se non
  misurata. Nei riassunti dei giorni: `pasti` visti e `pasti_meno_di_meta`.
- **Notte**: le alzate contano negli `orari_notte`.
- **Ore a letto** (Marco, 25/11; nella web app e nei testi "in bed", mai "sleep": dalle telecamere non si
  può sapere se dorme, Marco 02/12): il programma di casa manda eventi `sonno` (pezzi di sonno nella zona letto); il
  backend somma i pezzi che iniziano tra 2 ore prima di `orari_notte.dalle` e 4 ore dopo `orari_notte.alle`, e li
  conta nel giorno in cui finisce la notte. `addormentato_alle` = inizio del primo pezzo, `sveglio_alle` = fine
  dell'ultimo. Le alzate notturne sono i buchi tra un pezzo e l'altro.

## Funzioni dalla ricerca su Alzheimer e demenza (Marco, 25/11)
- **Agitazione**: il programma di casa manda un evento `agitazione` quando una persona cammina avanti e indietro a
  lungo senza meta. Il backend somma i minuti per giorno; la web app mostra quando succede nelle ore del giorno
  (sundowning: tardo pomeriggio e sera).
- **Inattività**: di giorno (fuori da `orari_notte`) nessuna persona vista da nessuna telecamera per
  `regole.ore_inattivita` ore → evento urgente `inattivita` e avviso con l'ultima volta vista. Quando la
  persona ricompare arriva un secondo evento grezzo con la fine.
- **Visite al bagno**: evento `visita_bagno` dalla zona `bagno` (la porta vista da fuori). Spente di base: la web
  app mostra la sezione solo se `regole.visite_bagno_attive` è vero; il programma di casa le conta solo sulle
  telecamere con l'analizzatore `bagno`.
- **Cambi di routine**: nel report del periodo il backend confronta con le 4 settimane prima (ora del risveglio,
  acqua, pasti con meno di metà, sonno, agitazione, visite al bagno se attive, uscite) e scrive in `cambiamenti` solo
  quello che è cambiato davvero.
- **Promemoria acqua**: avviso `acqua_poca` nella web app (vedi "Avvisi nella web app").

## Inserimenti a mano dei familiari (web app, Marco 25/11)
- Nella web app un familiare può segnare a mano se e quanto ha mangiato e bevuto l'anziano. Come la
  personalizzazione (D29), questi inserimenti restano nel browser e non vanno al backend.
- Bevuta: ora, ml oppure numero di bicchieri (ml = bicchieri × capienza del contenitore scelto, 200 ml se nessuno).
- Pasto: ora, cibi (testo libero, facoltativo), quanto: `niente` | `meno_di_meta` | `meta` | `tutto`.
- La web app li mostra con la scritta "logged by family" e li somma ai dati delle telecamere nei totali del giorno.
