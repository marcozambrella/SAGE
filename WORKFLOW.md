# SAGE — Workflow: from the video to the web app

How a camera frame becomes an event, an alert and a number in the web app reports. Every threshold quoted here is the
one **in the code** at the time of writing (17 December 2026); where another document gave a different number it is
listed in [Inconsistencies found](#10-inconsistencies-found). Accuracy and speed figures come from
[BENCHMARKS.md](BENCHMARKS.md) (public datasets only, reference PC AMD Ryzen 5 3500U, 4 cores, no GPU).

## Contents

1. [Overview](#1-overview)
2. [Capture: from the camera to the disk](#2-capture-from-the-camera-to-the-disk)
3. [Shared perception](#3-shared-perception)
4. [Analyzers: how each category is computed](#4-analyzers-how-each-category-is-computed)
5. [Local log and upload to the server](#5-local-log-and-upload-to-the-server)
6. [Backend: coordination, rules, alerts, reports](#6-backend-coordination-rules-alerts-reports)
7. [Web app](#7-web-app)
8. [Optimization for low-CPU PCs](#8-optimization-for-low-cpu-pcs)
9. [Overall speed figures](#9-overall-speed-figures)
10. [Inconsistencies found](#10-inconsistencies-found)
11. [References](#11-references)

---

## 1. Overview

Three programs, one shared contract (`contratti/`, Pydantic models):

| Part | Where it runs | What it does | Code |
|---|---|---|---|
| **SAGE Home** | home PC, always on | reads the cameras, runs the models, produces **raw events** | `casa/casa/` |
| **Backend** | server (FastAPI, SQLite in development / PostgreSQL online) | stores raw events, **coordinates** them, applies the rules, computes alerts and reports | `backend/backend/` |
| **Web app** | the family's browser (React + Vite) | shows Today, History, Trends, Alerts, settings | `webapp/src/` |

**The video never leaves the home**: the server only receives JSON events with a small evidence photo (JPEG ≤ 640 px,
quality 70) and, only for a "possible pill", a clip of 25 photos at 320 px that the server deletes after 24 hours.
Camera addresses and zones stay in local files (`configurazione.json`, `zone.json`).

```mermaid
flowchart LR
    subgraph CASA["Home PC — SAGE Home"]
        T["Cameras<br/>RTSP / phone / webcam / file"] --> C["Capture thread<br/>10 fps on the time grid<br/>JPEG to disk + pixel check"]
        C --> Q[("Disk queue<br/>data/fotogrammi")]
        Q --> L["Main loop<br/>oldest frame<br/>across all cameras"]
        L --> M{"Mode<br/>standby / normal /<br/>fast / slow night"}
        M -->|analyze| P["Shared perception<br/>YOLO26 pose s or n + tracker<br/>+ YOLO26n objects in parallel"]
        P --> A["10 analyzers<br/>rules + specialist models<br/>only when needed"]
        A --> R[("Local log<br/>SQLite")]
    end
    R -->|"urgent at once<br/>others in batches every 60 s"| B["Backend<br/>POST /programma-casa/eventi"]
    subgraph SERVER["Server"]
        B --> G[("Raw events<br/>idempotent on id")]
        G --> K["Coordinator<br/>same type, within 10 s"]
        K --> RG["Rules<br/>doses, forbidden exit, ml,<br/>9 pm bottle, sleep"]
        RG --> AV["Alerts + reports<br/>daily / weekly / monthly"]
    end
    AV -->|"GET every 10 s (alerts)<br/>every 30 s (Today)"| W["Web app<br/>family"]
    W -->|"settings, medication photos,<br/>pill confirmation, manual entries"| SERVER
    SERVER -->|"GET settings<br/>every 5 minutes"| CASA
```

---

## 2. Capture: from the camera to the disk

Code: `casa/casa/sorgenti.py`.

### Live cameras (`FlussoDalVivo`)

One thread per camera:

1. reads **every** frame with `grab()` (cheap: no decoding);
2. **decodes only** the frames that fall on the 1/10 s grid of the capture time (`retrieve()`): 10 frames per second,
   whatever the camera's frame rate;
3. runs the **standby pixel check** (§8.2) on each one and stores the result (`cambiata`) with the frame;
4. saves it as JPEG quality 85 (~7 ms for 1080p, 100-250 KB, about 7 GB/hour at 10 fps) in
   `data/fotogrammi/<camera>/` and puts it in an **unbounded queue**.

The analysis always takes the oldest frame: at busy moments it falls behind but **loses nothing**. The file is deleted
when the frame leaves the analysis memory (1 s by day, 4 s at night).

Capture time: from the stream PTS while it follows the clock (up to 30 s behind or 5 s ahead); every 10 s the median
PTS step is compared with the mean time between arrivals, and if they differ by more than 30% the PC clock is used
until the next reconnection. `http://` streams (apps that turn a phone into a camera) always use the clock. Reason:
with a real Tapo camera the wrong PTS made it save 6 frames per second instead of 10.

Safeguards:

| Situation | Behavior |
|---|---|
| Camera drops | reconnects with waits of 1, 2, 4 … up to 60 s; only three messages (connected, lost, back) |
| No frame for 30 s | the camera is "without video": the backend receives it with the status and the web app shows it |
| Disk < 10 GB free or backlog > 30 GB | stops saving (a gap in the video, reported once) until there is room again |

### Recorded files (demo)

`VideoRegistrato` reads the file at 10 fps in a thread that prepares at most 2 frames ahead and decodes with **a single
thread** (see §8.6). `VideoConCopiaPiccola` alternates the large file and a 640 px copy of it for standby.

---

## 3. Shared perception

Code: `casa/casa/percezione.py`. For each analyzed frame **a single pass** of the models, shared by all the analyzers of
that camera. The models are loaded once and serve every camera (each one has its own tracker).

| Step | Model | Output | Thresholds |
|---|---|---|---|
| Pose | **YOLO26s-pose** (default) or **YOLO26n-pose** (when behind, §8.4), ONNX Runtime, `imgsz=640` | person boxes + 17 COCO keypoints | people from 0.1 for the tracker; "person seen" without a track from 0.6 |
| Tracking | Ultralytics TrackTrack (`tracker_casa.yaml`), camera motion compensation **off** (fixed cameras) | stable id per person | — |
| Objects | **YOLO26n** COCO, in a **second thread in parallel** with the pose, only if an analyzer of the camera asks for it (drink, medication, meal) | bottle, glass, cup, bowl, table, 10 foods | 0.25; uncertain containers 0.05-0.25 only for the gesture |

The result is an `Osservazione` (tracked people, people seen, objects, uncertain containers, image, real time).

Two filters before the analyzers:

- **People who never moved** (`ferme.py`): a track that has never moved since it appeared for 10 minutes (box moved or
  changed > 5% or a confident keypoint > 10% of the height, for at least 1 s) is ignored by falls, medication, meals
  and drinks until it moves. It comes from a real case: a hanging dress seen as a person at 75% for 15 minutes.
- **Camera moved** (`spostamento.py`): at startup, every minute and when leaving standby the scene is compared with the
  photo saved with the zones (ORB keypoints, Lowe's ratio 0.75, RANSAC homography, ≥ 40 points). Shift ≤ 1%: nothing;
  ≤ 10%: **the zones follow the camera**; more: the analyzers that depend on zones (medication, meal, bathroom, exit,
  night wandering) stop and the window asks to redraw the zones. On 153 checks of fixed public cameras: 0 wrong
  actions.

---

## 4. Analyzers: how each category is computed

Each analyzer receives the observations and returns **raw events** (`contratti/eventi.py`). The pattern is always a
"hybrid network": **geometric rules on the skeleton** decide, **specialist models** confirm or measure.

### 4.0 The shared "hand to mouth" gesture rule

Used by drink, medication and meal (`scheletro.py`). A wrist is "at the mouth" if it is closer to the nose than
**0.25 box heights** of the person **or less than 1 shoulder width** (sitting behind a table the box is cut and half as
tall). The gesture must last **0.8 s** (5 frames in a row at 5 fps), tolerating a 0.6 s gap in which the pose loses the
wrist. What the person is doing is decided by the **object near the head** (within 0.2 box heights, seen from 2 s
before to 2 s after): glass/bottle = drink, pill/blister/box = medication, food = bite.

Tuned on Charades (official test): 87% of gestures caught, segment precision 0.54. **A weak result**, stated in
BENCHMARKS: for 17 keypoints drinking, eating and taking a pill are almost the same movement.

### 4.1 Fall — urgent

Code: `caduta.py`, `classificatore_cadute.py`.

```mermaid
flowchart TD
    A["Tracked person"] --> B{"On the floor?<br/>torso ≥ 60° from vertical<br/>and box wider than tall<br/>outside the bed zone"}
    B -->|no| A
    B -->|yes| C{"Standing less than 3 s before?<br/>(fast fall)"}
    C -->|yes| D{"On the floor for ≥ 2 s<br/>and ST-GCN confirms?<br/>3 windows in a row ≥ 0.94<br/>and torso ≥ 70°"}
    D -->|yes| E["ALARM<br/>confidence 0.91"]
    C -->|no| F
    D -->|no| F{"On the floor for ≥ 15 s?"}
    F -->|yes| G["ALARM<br/>confidence 0.5"]
    H["ST-GCN very sure<br/>≥ 0.995 for 6 windows (s) / 2 (n)"] --> I["ALARM even without geometry<br/>confidence 0.94"]
```

- **Geometry**: torso angle (shoulders-hips) and box proportions; if the body is cut by the frame edge only the torso
  counts or, without a torso, the spread of ≥ 5 body points. Hysteresis: "on the floor" ends only after 1 s clearly
  standing (torso ≤ 30°). If the tracker changes id during the fall, the new track inherits the "standing" moment.
- **ST-GCN classifier** (spatio-temporal graph on the skeleton): 2 s windows at 5 fps, one every 0.5 s per person,
  3.5 ms each. Softmax output [normal, falling, on the floor]: p(falling) + p(on the floor) is used.
- **Confidences** from the public validation with Laplace's rule (right + 1)/(alarms + 2): 29/31 → 0.91,
  29/30 → 0.94; path without confirmation 0.5 (no public evidence). Alarms for the same person within 10 s = one.
- When the person gets up a second raw event is sent with the time on the floor: the backend merges it with the first.

Results on the public test (98 videos, 39 falls): pose s 23/39 caught, 8 false alarms/hour, F1 0.72; pose n 22/39,
F1 0.70. With at least 4 s of video after the fall: 17/20 and 18/20. The false alarms per hour are pessimistic (short
clips full of falls).

### 4.2 Leaving through the front door — urgent

Code: `uscita.py`. Only the door zone chosen in the app as the front door.

1. a person with their feet in the door zone enlarged 1.5×;
2. when they disappear the door is **open** (checked while they were there or in the wait after);
3. they are not seen for **8 s**.

"Door open" is decided by the **YOLO26n `porta_det` v2** detector (door_open / door_closed, confidence 0.5) on the
crop of the zone, **only when someone is at the door or has just disappeared**, at most every 0.5 s. mAP50 0.969 on
validation, 0.838 on top-down/infrared views; 63 ms. Without weights: a provisional "the zone changed appearance" rule
(`aspetto_zona.py`). Whether the exit is at a forbidden time or paused is decided by the backend.

### 4.3 Drink (water, ml)

Code: `bevuta.py`.

```
ml = level_drop_px / container_height_px × capacity_ml
```

The percentage is measured on the container in the same frame: distance from the camera does not matter. **The level is
read only with a pixel check**, no liquid model.

1. **Container tracks**: every bottle/glass has a track (IoU ≥ 0.3; born from ≥ 0.25, kept from ≥ 0.1). A "cup" at
   least twice as tall as it is wide is a bottle.
2. **Sip**: hand-to-mouth gesture + container near the head, **or** container taken from its place (wrist within 0.3
   shoulder widths) and still away during the gesture. Every gesture while it is away = one sip.
3. **Level before/after**: rows of the still container before it is picked up and after it is put down (median of 5
   frames), aligned within ±4 rows; the drop is the band of changed rows (Lab difference > 8), valid only if it was
   liquid before and air after and if ≤ 3 rows changed outside the band.
4. If that fails: the liquid line frame by frame; if that fails too, **estimate from the sips: 25 ml per sip, at most
   100 ml** (`stimato`, the backend does not recompute it).

Confidence: **0.96** with the before/after comparison (wrong only if both the gesture and the drop are wrong: 5 false
drops in 85 comparisons), **0.37** with the liquid line or the estimate (precision of the rule on Charades). Containers
inside the pill organizer zone are ignored.

**9 pm to 9 pm bottle** (`bottiglia_giorno.py`): at 9 pm the level of the bottle standing on the table is read (by
9:30 pm). If only one person was there in the 24 hours and the bottle was not refilled, the backend computes the ml as
**60% level drop + 40% sum of the drinks** from the bottle.

### 4.4 Medication

Code: `farmaco.py`, `riconoscimento_farmaci.py`, `gesti.py`. Three parts:

| Part | Rule | Model (only when needed) |
|---|---|---|
| **1. Taking it** | hand point (wrist + 0.4 forearm) or finger point (wrist + 0.42 shoulder widths, Drillis & Contini proportions) in the pill organizer zone enlarged 1.5×, **for at least 1 s** (a person over 60 takes ~2 s to pick up a small object, Purdue Pegboard) | `farmaci_det` YOLO26n v3 (pill, blister, box, pill organizer, compartment) **only while taking**, at most every 0.2 s, on the zone and around the nose |
| **2. Gesture** | hand to mouth within 2 minutes of taking it; a container at the mouth without a medication seen is a drink | — |
| **3. Which medication** | crops of box/blister (max 8) compared with the photos uploaded in the app, cosine similarity ≥ 0.75 | **frozen CLIP ViT-B/16**, only **once at the end of the event** |

After the gesture the event waits up to 90 s for a drink by the same person. Confidence: **0.5** base + 0.1 organizer
open + up to 0.15 medication seen (0.15 × detector confidence) + 0.1 recognized + 0.15 drank afterwards (max 1).
Weights chosen a priori: there are no public videos of people taking medication.

**Pill without a pill organizer**: a gesture to the mouth with a container for less than half of the gesture that the
**gesture model** (logistic regression on 10 skeleton measurements, a few numbers in JSON) calls "pill". It only becomes
a "possible pill" with a 5 s clip (25 photos): **it counts as a dose only if the family answers yes** in the web app.

### 4.5 Meal

Code: `pasto.py`.

1. **At the table**: hand point or hip in the table zone (outside the enlarged pill organizer).
2. **Opens** after **3 hand-to-mouth gestures in 3 minutes**. Reason: in the Clemson Cafeteria Study one bite every
   14.7 ± 5.6 s; at the slowest plausible pace (~2/min) and with 79% of gestures caught, 3 in 3 minutes opens a slow
   meal about 8 times out of 10 (Poisson).
3. **Counts** if it lasts at least **2 minutes** and there is **new food** compared with the photo of the empty table
   (taken when nobody has been at the table for 60 s, at most every 10 minutes) **or** the food already there goes down
   by at least 35%.
4. **How much was eaten**: **YOLO26n-seg `cibo`** segmentation on the table crop, **only at the start and the end** of
   the meal (3 measurements, median), covering the plate only with the arms, torso and head of the skeleton:
   `eaten % = 100 × (1 − area after / area before)` → **< 35% "less than half", 35-75% "half", > 75% "all"**.

Confidence: 0.5 + 0.2 if the COCO detector also saw the new food + 0.3 if the food went down by a third. Stated limit:
the eaten percentage has never been measured on real before/after plates, only the masks (mAP50 0.667).

### 4.6 Night wandering

Code: `alzata_notturna.py`. Only within `orari_notte` (default 22:00-07:00).

- With a bed zone: a wandering episode starts when there are fewer people in bed than usual (stable count for 5 s)
  **and** someone is seen out of bed for **≥ 30 s**; it ends when they are back in bed for 5 s. Someone disappearing
  under the covers is not getting up.
- Without a bed zone: a presence of ≥ 3 s in the room becomes a wandering episode in that room; the backend merges the
  rooms.

### 4.7 Hours in bed ("in bed", never "sleep")

Code: `sonno.py`. The cameras cannot tell whether the person is asleep: the time in bed is measured.

- Bed found by the COCO detector (class `bed` ≥ 0.4) **on the first frame and then every 10 minutes**; with a bed zone
  only a bed touching it counts; without the detector the zone is used.
- Inner box: sides × 0.75, then extended upwards by half the bed height. Inside = midpoint of the hips in the box.
- "In bed" by majority over the last 2 s; **enters after 3 minutes** in a row inside, **leaves after 3 minutes**
  outside.
- The backend adds up the pieces that start between 2 h before and 4 h after the night; the wandering episodes are the
  gaps between pieces.

### 4.8 Agitation (pacing)

Code: `agitazione.py`. One sample per second of the feet position. Moving if ≥ 0.2 box heights per second; turn = a
change of direction > 120°. An episode ends after 20 s still or 20 s at the table/in bed. **Agitation if it lasts
≥ 3 minutes with ≥ 6 turns**. Provisional rules: no public measurement.

### 4.9 Inactivity — urgent

Code: `inattivita.py`. One for the whole home. By day, **nobody seen by any camera for `ore_inattivita` hours**
(default 3). The hours only count outside the night and not while a sleep piece is open. Before the alarm a **check
pose** runs on the last frame of the cameras in standby (someone asleep and still on the sofa does not change the
pixels). The urgent alert is created only if, when it arrives, the person has not been seen again.

### 4.10 Bathroom visits (off by default)

Code: `bagno.py`. The zone is the bathroom door seen from outside: a person at the door disappears for 8 s (goes in)
and a new track appears at the same door within its first 2 s (comes out). It counts if it lasts **30 s - 2 hours**.

### Summary by category

| Category | Urgent | Main rule | Specialist model | When the specialist runs |
|---|---|---|---|---|
| Fall | yes | torso ≥ 60°, wide box, fall in < 3 s, 2 s on the floor | ST-GCN (PyTorch) | every 0.5 s per tracked person (3.5 ms) |
| Exit | yes | feet at the front door, gone for 8 s with the door open | YOLO26n `porta_det` | only with someone at the door, max every 0.5 s |
| Drink | no | gesture + container, level in pixels | — (shared COCO only) | — |
| Medication | no | taking ≥ 1 s + gesture within 2 min | `farmaci_det`, CLIP, gesture model | farmaci_det while taking; CLIP at the end of the event; gestures only on a gesture without pill organizer |
| Meal | no | 3 gestures in 3 min, ≥ 2 min, new food | YOLO26n-seg `cibo` | start and end of the meal + empty table photo max every 10 min |
| Night wandering | no | out of bed ≥ 30 s at night | — | — |
| In bed | no | hips in the inner box 3 min | COCO `bed` detector | first frame and every 10 min |
| Agitation | no | ≥ 3 min, ≥ 6 turns | — | — |
| Inactivity | yes | nobody for 3 h by day | check pose | only when the hours run out |
| Bathroom | no | gone at the door 30 s - 2 h | — | — |

---

## 5. Local log and upload to the server

Code: `registro.py`, `invio.py`.

1. Every event is first saved in the **local SQLite log** (it survives network outages and restarts).
2. **Urgent** (fall, exit, inactivity): sent **at once**. The others in **batches every 60 s**, 50 per request,
   15 s timeout. Events from the last second are sent only when the program can no longer go back (§8.1).
3. Errors: network or 5xx → retried on the next round; 400/422 → "rejected", leaves the queue; other 4xx → retried.
   Resending creates no duplicates: the backend ignores an `id` it has already seen.
4. Every minute `POST /programma-casa/stato` with the **analysis delay** and the cameras without video.
5. Every 5 minutes `GET /programma-casa/personalizzazione`: if the family changed medications, night hours, front
   door…, the new settings apply from the first frame captured after saving, **without a restart and without losing
   the queue**.

---

## 6. Backend: coordination, rules, alerts, reports

Code: `backend/backend/` — API details in [contratti/API.md](contratti/API.md).

**Archive**: every raw event is stored as it is (nothing is lost, everything can be recomputed).

**Coordinator** (`coordinatore.py`): on every read it groups the raw events of the **same type** that overlap or are
**≤ 10 s** apart, from any camera, into one coordinated event: earliest start, latest end, highest confidence, values
and photo from the most confident raw event (the ml of a drink seen by two cameras are not added up). Exceptions: two
different recognized medications stay two events; simulated and real are never merged.

**Rules** (`regole.py`), only on coordinated events:

| Rule | Computation |
|---|---|
| Dose status | first intake from 60 min before to `tolleranza_minuti` (30) after → `in_orario`; up to 120 min after → `in_ritardo`; window over → `saltata` (+ reminder); possible pill not confirmed → `forse` |
| Forbidden exit | the exit starts inside a range of `orari_uscita_vietati` |
| Drink ml | if the container is in the settings: `percentage / 100 × capienza_ml` |
| 9 pm bottle | 60% level drop + 40% drinks, only with one person and no refill |
| Night and bed | wandering within `orari_notte`; "in bed" pieces from 2 h before to 4 h after the night |

**Alerts** (`allarmi.py`): urgent for a **fall** (always), an **exit** (at a forbidden time, alarm on and not paused),
**inactivity** (if the person has not been seen again). Reminders: **missed medication**; **low water** at most once
a day between 4 and 5 pm if they drank less than half the goal (default 1500 ml) and the home sent events in the last
24 h.

**Reports** (`report.py`): daily, weekly, monthly. The **routine changes** compare the period with the 4 weeks before
(they need ≥ 14 days before and ≥ 3 in the period) and only report differences between averages above a threshold:
wake-up 60 min, in bed 40 min, water 300 ml and 25%, meals 0.7/day, agitation 10 min and 50%, bathroom 1.75/day and
0.9/night, exits 1.25/day. **Proposed** thresholds: just above the largest difference of 99 normal weeks out of 100 in
the simulated history.

---

## 7. Web app

Code: `webapp/src/`. It only reads **coordinated events**, alerts and reports already computed: no video processing.

- **Alerts** reloaded every **10 s**; Today and Cameras every **30 s**. Urgent ones appear in red and, if allowed,
  trigger a browser notification even with the tab in the background (not with the browser closed).
- **Possible pill confirmation**: the 25-photo clip plays at 5 per second; yes → counts as a dose, no → the event is
  removed.
- **Manual entries** by family members (drinks, meals, doses) are added to the camera data with the label
  "logged by family".
- Shows the SAGE Home delay and the cameras without video (from the status sent every minute).
- Metric or US units: data stays in ml, it is converted only on screen.
- Public read-only demo home (`/demo/...`), customer homes with login (`/casa/...`).

---

## 8. Optimization for low-CPU PCs

The reference PC (Ryzen 5 3500U, no GPU) **cannot keep up** with pose s + objects on every frame at 10 fps
(~175-186 ms per frame with ONNX = ~1.8 s of computation per second of video). SAGE Home handles it with five
mechanisms that combine.

```mermaid
stateDiagram-v2
    [*] --> Normal
    Normal: Normal — 5 fps analyzed out of 10 read
    Fast: Fast — 10 fps for 5 s after the last cue
    Standby: Standby — pixel check only, 0 models
    SlowNight: Slow night — 1 frame every 3 s
    FullNight: Night at full pace — 5 fps for 5 s

    Normal --> Fast: first cue (hand on the pill organizer,<br/>container in hand, person at the front door)<br/>+ go back 1 s
    Fast --> Normal: 5 s without cues
    Normal --> Standby: pixels still for 3 s<br/>and no analyzer waiting
    Standby --> Normal: pixels changed<br/>+ reanalysis of the last second
    Normal --> SlowNight: orari_notte
    SlowNight --> FullNight: someone appears / disappears / falls<br/>+ reanalysis of the interval
    FullNight --> SlowNight: 5 s without changes
    SlowNight --> Standby: pixels still for 3 s
```

### 8.1 Variable pace: 10 read, 5 analyzed, 10 after a cue

Code: `principale.py` (`FPS_LETTURA`, `FPS_NORMALI`, `SECONDI_DOPO_IL_SEGNO`), `segni.py`.

- **10** frames per second are **read** but only **5 are analyzed** (one in two): half the computation.
- At the **first cue** of a fast event it switches to **all 10** until 5 s after the last cue. There are only three
  cues: hand in the pill organizer zone (medication), container in hand (drink), person near the front door (exit).
  Falls, meals, sleep and night wandering do **not** speed up: someone who fell stays on the floor, meals and night
  wandering last minutes.
- **Going back without losing the start**: the last 11 frames read are kept in memory and, for the last 5 analyzed,
  a copy of the state (tracker + analyzers). At a cue the state from 1 s earlier is restored and every frame from there
  is reanalyzed in order: the gesture has 10 fps from the start. Events are sent only when the step leaves the last
  second, because going back redoes them.
- The state copy does not copy the models or the tracks already removed by the tracker: after hours of work there were
  1000 and the copy cost **26 ms** per frame, now **1 ms**.

### 8.2 Standby when the scene is still

Code: `standby.py`, `principale.py` (`puo_andare_in_standby`, `fotogramma_in_standby`). Always on, can be turned off
with `--senza-risparmio`.

**Pixel check** on every frame read (at full pace, 10 fps):

1. resize to **64 px wide** with `INTER_AREA` (averages the blocks and smooths the noise) and convert to grayscale;
2. a pixel has changed if it differs by more than **15 levels**;
3. the frame has changed if more than **0.3%** of the pixels have;
4. the comparison is with **the last changed frame**, not the one just before: a slow movement (someone getting out of
   bed slowly) changes little between two frames but adds up.

Cost: **~2.5 ms** for 1080p, almost all of it the resize. Live, the capture thread does it, not the main loop.

**Standby starts** if all the conditions are true:

| Condition | Why |
|---|---|
| no pixel changed for **3 s** | the scene is still |
| the analyzers have already seen the still scene | the last state is not lost |
| not in fast mode | a gesture is in progress |
| **no analyzer `in_corso()`** (never with a person on the floor, a meal open, a medication waiting…) | analyzers waiting for time to pass must keep seeing it |
| not waiting for the 9 pm bottle reading | nothing is measured in standby |

In standby **zero models**: only the pixel check runs. The analyzers stay as they were (someone not seen has not
"disappeared"). For the demo files the small copy at 640 px is read.

**On waking** (pixels changed): camera-moved check, then **reanalysis of the last second in memory**, so the start of
the movement is not lost. Exceptions that wake up or look anyway: the inactivity check pose, the 9 pm bottle reading.

Thresholds chosen on public videos (86 fall videos and 6 Intel sample videos, pose skeletons as ground truth):
**no movement lost** in standby (only 0.1 s in which the pose was already losing a still person). Looser thresholds
(25 levels or 1% of the pixels) gave more standby but lost real movements.

| Video | Always on | With standby | |
|---|---|---|---|
| Still room 1080p30 with noise, 180 s | — | **0.10 s / 0.16 s of CPU** per second of video | empty room: ~2% of a core instead of ~8 core-seconds |
| Simulated day 768×432, 379 s | 1.26 / 8.28 | **0.65 / 4.22** | half the frames analyzed |

Limit: a TV on, leaves in the wind or a blinking light keep the camera awake (there are no zones to ignore).

### 8.3 Slow night: one frame every 3 s

Code: `principale.py` (`notte_lenta`, `controlla_la_notte`, `momento_del_cambiamento`).

Within `orari_notte`, when the scene is not still, **1 frame every 3 s** is analyzed and 41 are kept in memory (the
3 s plus the second before). After each analysis:

- **someone appears or disappears**: the exact moment is found by **bisection** among the frames in memory (3-4 poses
  without the tracker instead of 15) and analysis restarts at full pace from 1 s before;
- **someone has just ended up on the floor outside the bed, or fewer people are standing than before**: **the whole
  interval** is reanalyzed at full pace, because the fall classifier needs the whole sequence. With "on the floor"
  alone, pose s missed 6 falls out of 23 on the public test;
- then it stays at full pace until 5 s after the last change.

Simulated day: **0.29 / 1.88** (404 frames analyzed) against 1.26 / 8.28 always on.

### 8.4 Delay rule: switching the YOLO pose size

Code: `principale.py` (`CambioPosa`, `controlla_la_posa`, `AvvisoRitardo`).

**Delay** = now − capture time of the oldest frame in the queue. Since frames wait on disk, the delay measures how far
the analysis is behind reality.

```mermaid
flowchart LR
    S["Pose s<br/>more accurate<br/>~120 ms"] -->|"delay > 30 s<br/>and no fall in progress"| N["Pose n<br/>~45 ms<br/>almost half the time"]
    N -->|"all queues empty<br/>(delay = 0)<br/>and no fall in progress"| S
```

- **s → n** above **30 s** of delay; **n → s** only when **all the queues are empty**. The hysteresis (30 s to go
  down, 0 to go back up) avoids flipping between the two.
- **Never in the middle of a fall**: the switch waits until no fall analyzer is in progress.
- On the switch: the events of the last second are sent (no going back to before the switch), every fall analyzer
  moves to the **ST-GCN classifier trained on the skeletons of the new pose** (threshold 0.94 for both; "very sure"
  6 windows with s, 2 with n). Tracker and "on the floor / standing" state stay.
- Both poses and both classifiers are **loaded at startup**: the switch is immediate.
- Live only and with `--posa auto`; recorded videos always use s.
- Messages to the family, without technical numbers: "X minutes behind" beyond **2 minutes** (repeated every
  10 minutes), "caught up" below 10 s.

Cost in lost accuracy: on the public fall test n catches 22/39 against 23/39 for s, with the same false alarms per
hour (F1 0.70 against 0.72). Last brake: beyond **30 GB of backlog** on disk the capture thread stops saving until the
analysis catches up.

### 8.5 Specialist models only when needed

Code: `principale.py` (`Specialisti`, `carica_specialisti`) and the individual analyzers.

Two levels of saving:

1. **Loading**: a model is loaded only if at least one camera has the analyzer that uses it. The COCO object detector
   is loaded only if a camera has drink, medication or meal. Without weights, the analyzer falls back on a rule (door:
   "the zone changed appearance"; falls: geometry only; meal: amount eaten not measured). When the settings change the
   models already loaded stay.
2. **Running**: even when loaded, they run only when their moment comes.

| Model | ms (Ryzen 5 3500U) | Runs on every frame? | When it actually runs |
|---|---|---|---|
| YOLO26s-pose / n-pose | ~120 / ~45 (ONNX) | yes, if the frame is to be analyzed | never in standby; 1 every 3 s in the slow night |
| YOLO26n objects (COCO) | ~36 (ONNX), in parallel with the pose | only on cameras with drink/medication/meal | like the pose |
| ST-GCN falls | 3.5 per window | no | 1 window every 0.5 s per tracked person |
| `porta_det` | 63 (PyTorch; now ONNX) | no | only with someone at the door or just gone, max every 0.5 s |
| `farmaci_det` | 67 (PyTorch; now ONNX) | no | only while taking (hand on the pill organizer), max every 0.2 s, max 8 crops |
| CLIP ViT-B/16 | — (not measured in BENCHMARKS) | no | once per medication event, on the collected crops |
| Gesture model | negligible (logistic regression, numpy) | no | only on a hand-to-mouth gesture without pill organizer |
| `cibo` YOLO26n-seg | 89 on a full 1080p frame (PyTorch), only on the table crop | no | start and end of the meal (3 measurements), empty table photo max every 10 min, every 10 s at the table without food |
| COCO `bed` | like the object detector | no | first frame and every 10 min |
| Check pose | like the pose | no | only when inactivity is about to run out |

Note: the PyTorch milliseconds in BENCHMARKS predate the move to ONNX Runtime, which made the YOLO detectors about 40%
faster with identical outputs (differences < 0.001 px).

### 8.6 Other measures

| Measure | Measured gain |
|---|---|
| **ONNX Runtime** instead of PyTorch for every YOLO (`dynamic=True`, same resizing) | pose n 77-81 → 44-49 ms, pose s 165-184 → 117-125 ms, objects 64-68 → 35-37 ms; identical outputs and events |
| Objects in a **second thread** while the pose runs (ONNX Runtime releases the GIL) | pose n + objects 106-117 → 99-102 ms |
| Video decoding with **a single thread** | standby on 1080p30: from 0.26 to 0.10 s of CPU per second of video |
| `grab()` without decoding for frames off the grid | only the 10 per second that are needed are decoded |
| Tracker motion compensation off | ~11 ms per frame saved (measured in the ARGO project) |
| State copy without removed tracks | 26 → 1 ms per frame after hours of work |
| Torch threads = physical cores (4) | 162 ms against 199 with 8 (tried 2-8) |

---

## 9. Overall speed figures

Whole program, one camera, every analyzer, four zones, pose s, Ryzen 5 3500U, PyTorch (before ONNX).
Unit: **wall-clock seconds / CPU seconds (sum of the cores) per second of video**. Below 1.0 of wall clock it keeps up
with real time.

| Video | Always on | Standby (day) | Slow night |
|---|---|---|---|
| Simulated day 768×432, 379 s | 1.26 / 8.28 | **0.65 / 4.22** | **0.29 / 1.88** |
| Continuous movement 1080p60, 76 s | 1.44 / 9.57 | 1.46 / 9.49 (standby never kicks in) | 1.13 / 7.01 |
| Still room 1080p30, 180 s | — | **0.10 / 0.16** | — |

Honest reading: with **continuous movement** standby does not help and pose s **does not keep up** on this PC; that is
where the switch to pose n (§8.4) steps in and, if that is not enough, the backlog on disk, which is cleared when the
scene goes still again. With ONNX (pose n) the whole program on three public videos went from 85.8 to 64.8 s.

---

## 10. Inconsistencies found

While writing this document code and documents were compared; the rule is that **the code always wins**. They were
corrected in BENCHMARKS.md and in the code comments (17 December):

| Point | Before, in the documents | Code (now also in the documents) |
|---|---|---|
| Fall alarm without confirmation | 30 s on the floor (BENCHMARKS.md, comment in `ferme.py`) | `SECONDI_A_TERRA_SENZA_CONFERMA = 15.0`; the fall results were measured with 30 s and have not been measured again |
| Water estimated per sip | 20 ml (BENCHMARKS.md, comment in `bevuta.py`) | `ML_A_SORSO = 25` |
| Gesture duration | "at least 1.0 s" | `SECONDI_GESTO = 0.8`: the same 5 frames at 5 fps counted from the first to the last, not a different rule |
| YOLO models | "`.pt` faster than ONNX, the program uses `.pt`" | every YOLO runs in ONNX Runtime; the speed tables measured with PyTorch are marked as such and should be measured again |

## 11. References

Methods and studies used in the rules (the project's measurements are in [BENCHMARKS.md](BENCHMARKS.md)):

- ST-GCN — Yan, Xiong, Lin, *Spatial Temporal Graph Convolutional Networks for Skeleton-Based Action Recognition*,
  AAAI 2018. [arXiv:1801.07455](https://arxiv.org/abs/1801.07455)
- CLIP — Radford et al., *Learning Transferable Visual Models From Natural Language Supervision*, ICML 2021.
  [arXiv:2103.00020](https://arxiv.org/abs/2103.00020)
- YOLO26 and tracker — Ultralytics documentation. [docs.ultralytics.com](https://docs.ultralytics.com/)
- 17-point COCO keypoints — Lin et al., *Microsoft COCO: Common Objects in Context*, ECCV 2014.
  [arXiv:1405.0312](https://arxiv.org/abs/1405.0312)
- ORB — Rublee et al., *ORB: an efficient alternative to SIFT or SURF*, ICCV 2011.
  [doi:10.1109/ICCV.2011.6126544](https://doi.org/10.1109/ICCV.2011.6126544)
- Lowe's ratio — Lowe, *Distinctive Image Features from Scale-Invariant Keypoints*, IJCV 2004.
  [doi:10.1023/B:VISI.0000029664.99615.94](https://doi.org/10.1023/B:VISI.0000029664.99615.94)
- RANSAC — Fischler, Bolles, *Random Sample Consensus*, Communications of the ACM 1981.
  [doi:10.1145/358669.358692](https://doi.org/10.1145/358669.358692)
- Body proportions (hand 0.108, shoulders 0.259 of the height) — Drillis, Contini, *Body Segment Parameters*,
  New York University, 1966.
- Time to pick up objects in people over 60 (Purdue Pegboard) — Desrosiers et al., 1995.
- Bite rate (Clemson Cafeteria Study, 271 people, 24,088 bites) — Shen et al., IEEE Journal of Biomedical and Health
  Informatics, 2017.
- Fall datasets: CAUCAFall, GMDCSA-24, UR Fall, Le2i; gestures: Charades. Licenses and splits in BENCHMARKS.md.
