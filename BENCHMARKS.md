# SAGE benchmarks

Numbers measured on **public datasets only**. Marco's own recordings are used for the demo, never for choosing
thresholds or reporting results. Weights are not in this repository: they come from the Kaggle kernels in
`allenamento/kaggle/` (commands at the end).

How to read the tables:
- **Test** means videos or subjects never used for training or for choosing thresholds; thresholds were chosen on a
  separate validation split.
- For the object detectors (door, medication, plate), the public datasets only provide train and validation
  splits. The reported numbers are on validation, which is also where the best epoch was picked, so they are
  slightly optimistic.
- CPU times are on the target PC: AMD Ryzen 5 3500U (4 cores, 8 threads, no GPU), 1920×1080 frame, `imgsz=640`,
  Ultralytics 8.4.216 with PyTorch 2.15 on CPU, median of 20 calls after 3 warm-up calls, measured on 3 December
  2026 with the PC otherwise idle.

## Shared perception (no training)

| Model | Role | ms per frame (Ryzen 5 3500U) |
|---|---|---|
| `yolo26n-pose` (COCO) | people, 17 keypoints, real-time option | 75-83 (two runs) |
| `yolo26s-pose` (COCO) | people, 17 keypoints, used for the demo | 181 |
| `yolo26n` (COCO) | objects: cup, bottle, wine glass, bowl, dining table, foods (banana, pizza...) | 67 |

An early run found the `.pt` files faster than ONNX Runtime (pose n: 97.5 vs 124.4 ms, older versions and a square
640×640 export). Since 9 December 2026 the home program runs every YOLO model with ONNX Runtime, about 40% faster
with identical outputs (see below); the milliseconds in this table were measured with PyTorch.

## Falls

Datasets: CAUCAFall (CC BY 4.0, infrared, camera high in a corner), GMDCSA-24 (CC BY 4.0, three real homes, low
light), UR Fall camera 0 (CC BY-NC-SA 4.0) and Le2i (CC BY-NC-SA). Splits are by subject or room, never by window:

| Dataset | Validation | Test |
|---|---|---|
| CAUCAFall | subject 9 | subjects 8 and 10 |
| GMDCSA-24 | subject 3 | subject 4 |
| Le2i | Coffee_room_02 | Home_02 |
| UR Fall | falls 21-24, daily activities 30-34 | falls ≥ 25, daily activities ≥ 35 |

Test set: 98 videos, 39 falls, 15 minutes. A fall counts as caught if an alarm fires between 1 s before its start
and 5 s after its end. False alarms per hour are pessimistic, because public clips are short and full of falls
and people lying down.

**Full home system** (`casa/casa/caduta.py`, commit f9bc175). The pipeline is:
1. pose at 5 fps;
2. geometry: torso ≥ 60° from vertical, wide box, standing less than 3 s before, on the floor for 2 s;
3. an ST-GCN skeleton classifier confirms (3 windows ≥ 0.94 and torso ≥ 70°);
4. hysteresis on "on the floor";
5. the alarm also fires after 15 s on the floor without confirmation (30 s when the results below were measured), or from the classifier alone when it is very
   confident (pose s: 6 windows ≥ 0.995; pose n: 2 windows ≥ 0.995).

| Pose | Falls caught (test) | Caught, falls with ≥ 4 s of video after | False alarms per hour | F1 | Delay, median (max) |
|---|---|---|---|---|---|
| **s (demo)** | **23/39** | **17/20** | **8** | **0.72** | 2.5 s (5.3 s) |
| n (real time) | 22/39 | 18/20 | 8 | 0.70 | — |

On validation (84 videos, 42 falls, 17 minutes): pose s caught 28/42 falls with 7 false alarms per hour (F1 0.78);
pose n caught 30/42 with 3.5 per hour (F1 0.82). Most falls the system misses on the test set are clips that end
before the home rules can decide. Only 20 of the 39 test falls have at least 4 s of video after the fall starts;
at home the video keeps going.

**ST-GCN classifier alone** (2-second windows at 5 fps, threshold 0.94, F1 on 5-second pieces; 4-6 ms per window on
CPU):

| Pose | Validation | Test |
|---|---|---|
| s | 40/41 falls, 28 false alarms/h, F1 0.886 | 38/39, 71.6/h, F1 0.868 |
| n | 40/41, 35/h, F1 0.852 | 39/39, 107/h, F1 0.810 |

The classifier alone catches almost every fall, but raises too many false alarms. The geometry rules in the full
system cut false alarms by a factor of 9-13, at the cost of falls that are cut short in the clips.

## Door (leaving home)

YOLO26 detector, classes `door_open` (half-open counts as open) and `door_closed`, confidence threshold 0.5.
Validation set: 1,780 images from five Roboflow datasets, all CC BY 4.0: `123-dq7dq/open-door`, `ba-8hmzk/door`,
`biswajeet-panda/door-open-closed-relabel`, `olajos-kistg/doors-knobs-stairs-v3` and `test-hkoqb/fyp-door`.
Two more Roboflow datasets were excluded after visual inspection: one shows wardrobe doors, the other truck doors.

**v2** adds two datasets filmed from above, both CC BY 4.0:
- `object-detection-dd0tg/door-open-close-detection`: a CCTV camera high in a corner, open and closed doors;
- `khu-uwwss/cpfd-front-door`: a ceiling camera looking down at a front door, including infrared night frames. It is
  labelled "open" only, so we keep only the images with an open door.

Both versions were compared locally on the same images (mAP50 / mAP50-95):

| Model | Original validation (1,780 images) | Views from above / infrared (111 images) | ms per frame (Ryzen 5 3500U) |
|---|---|---|---|
| v1 n | 0.969 / 0.788 | 0.028 / 0.013 | same network as v2 n |
| **v2 n (in use)** | **0.969 / 0.789** | **0.838 / 0.680** | **63** |
| v1 s | 0.965 / 0.796 | 0.082 / 0.023 | same network as v2 s |
| v2 s | 0.970 / 0.793 | 0.822 / 0.698 | 161 |

v2 was kept because it does not lose anything on the original validation and goes from unusable to good on views
from above. Its weak spot: closed doors seen from above reach only 0.45 mAP50-95, because only one of the overhead
datasets has closed doors (45 validation images), against 0.91 for open doors.

## Medication

**Detector v3** (YOLO26 n), classes `pill`, `blister`, `medicine_box`, `pill_organizer`, `compartment`. Datasets:
- `perfect9015/pillsdetectiondataset` (CC0);
- `alexanderyyy/pills-detection-dataset` (CC BY-NC-SA), capped at 3,000 close-up images;
- `melikeklahc/yolocilin-medicine-box-detection` (CC BY 4.0);
- Roboflow: `andre-anrfr/pill-box`, `gary-ofgwc/pill-box`, `medai2/blister`, `yoloultra/tablet-blister`
  (CC BY 4.0) and `yolov11pills/pillbox` (public domain);
- for pills held in a hand: `s-workspace-stj6f/medication-administration-action` and
  `ppe-detection-djbfk/medication-intake` (CC BY 4.0).

30% of the training images get an extra copy degraded "like our camera": grey (infrared), low resolution, noise, and
a hand over the object.

| Model | Validation mAP50 | Validation mAP50-95 | Pills held in hand (74 images), mAP50 / mAP50-95 | ms per frame |
|---|---|---|---|---|
| **v3 n (in use)** | **0.961** | **0.773** | **0.975 / 0.691** | **67** |
| v3 s | 0.961 | 0.798 | — | 146 (Kaggle's 4-core CPU) |
| v2 n | 0.961 | 0.777 | 0.827 / 0.573 | — |

mAP50-95 per class for v3 n: pill 0.81, blister 0.87, box 0.81, pill organizer 0.60, compartment 0.77. Open versus
closed compartments do not exist in public data, so they are not distinguished. We found no public medication
dataset filmed by a home camera from above or in infrared (about 70 Roboflow projects and the Kaggle catalogue were
checked): all are close-up photos, which is why the camera-like copies above are there.

## Plate (how much was eaten)

YOLO26-seg n, a single class `food`, run on the crop of the plate before and after the meal: eaten % =
100 × (1 − area after / area before), rounded by the home program to less than half, half or all. Datasets:
- FoodSeg103 (Apache 2.0);
- UNIMIB2016 (trays seen from above; license not declared);
- Food Recognition 2022;
- Roboflow, all CC BY 4.0: `crab-robot-2025/leftover-foods`, `georges-workspace/food-tray-detection`,
  `hust-ajpvu/food`, `miyams-workspace/tray-segmentation` and `xuhong0987-gmail-com/hospital-meal`.

| Model | Validation mask mAP50 | Validation mask mAP50-95 | ms per frame |
|---|---|---|---|
| **n (in use)** | **0.667** | **0.501** | **89** (full 1080p frame; at home it only runs on the plate crop) |
| s | 0.674 | 0.508 | 292 (Kaggle's 4-core CPU) |

Honest limits:
- the eaten percentage itself has not been measured on real before/after plates, only the masks;
- about 600 of the 10,700 Roboflow images had swapped labels in this training run (a bug fixed afterwards).

## Gestures: hand to mouth (drinking, eating, medication)

There is no trained model here: skeleton classifiers (ST-GCN, 4 classes or binary) trained on Charades were no
better than a simple rule, so the home program uses the rule. Hand to mouth: the minimum wrist-to-nose distance is
below 0.25 of the person's box height for at least 0.8 s, at 5 fps (5 frames in a row, counted from the first to the last). Which action it is comes from the object
detected near the head: cup or bottle means drinking, pill or organizer means medication, food means eating.

Charades (non-commercial license), official test split; thresholds chosen on 15% of the training subjects:

| Rule (test) | Caught | Precision of detected segments | Segments without a gesture per hour | F1 |
|---|---|---|---|---|
| hand to mouth (any gesture) | 572/721 (79%) | — | 116 | — |
| drinking: hand to mouth + cup or bottle within 0.2 box heights of the nose, from 2 s before to 2 s after | 161/300 (54%) | 0.37 | 77 | 0.44 |

**Seated behind a table (second home test, 9 December 2026).** The person box ends at the table, so it is about half
as tall, and "0.25 box heights" shrinks with it: the pill taken with the head tilted back had the wrist 0.26-0.31 box
heights from the nose and was not a hand to the mouth (the bites after the first three were missed the same way).
Shoulders are not cut by the table. The rule is now "wrist within 0.25 box heights or within K shoulder widths of the
nose" (without both shoulders, a quarter of the box: the same as before). Same script and data as the table above
(`allenamento/tara_gesti.py`, wrist for 1 s), K chosen on validation up to the "at the mouth" limit of 1 shoulder width:

| Rule | Validation F1 | Test: caught | Test: precision of segments | Test: segments without a gesture per hour | Test F1 |
|---|---|---|---|---|---|
| 0.25 box heights (before) | 0.609 | 570/721 (79%) | 0.55 | 116 | 0.651 |
| ... or 0.7 shoulder widths | 0.621 | 601/721 (83%) | 0.56 | 119 | 0.671 |
| ... or 0.8 shoulder widths | 0.635 | 607/721 (84%) | 0.55 | 123 | 0.669 |
| **... or 1 shoulder width (now)** | **0.649** | **625/721 (87%)** | **0.54** | **134** | **0.668** |

More gestures are caught and about 15% more segments have no gesture nearby; drinks still need a container, medication
a grab from the pill box, meals new food or food that goes down.

**These results are weak.** Charades labels are wide: a whole "drinking" interval while the cup sits in front of the
person, not the moment it reaches the mouth. Drinking, eating and taking a pill are nearly the same movement for 17
keypoints, and COCO barely sees a cup covered by the hand (confidence 0.05-0.16). Datasets filmed by fixed home cameras
(Toyota Smarthome, ETRI-Activity3D) would fit better, but they require an access request.

## Home program speed

The whole home program (`casa/`) with one camera, all 10 analyzers and four zones (door, table, bed, bathroom), pose
s, on the Ryzen 5 3500U, measured on 3 December 2026 with the PC otherwise idle (home code at commit cd7cb5f). Units
are **seconds per second of video**: wall clock / CPU time summed over all cores. Below 1.0 wall clock means it keeps
up with real time.

Three modes:
- **always on**: every analyzed frame goes through the models;
- **standby** (day): when no pixel changes for 3 s and no analyzer is waiting for something, the camera only checks
  whether pixels change, at full frame rate. About 2.5 ms per 1080p frame, mostly the downscaling. As soon as
  something moves, it goes back to normal;
- **slow night**: at night, one frame every 3 s. If someone appears or disappears between two analyzed frames, the
  moment is found by bisection in the buffered frames and re-analyzed at full rate from one second before. If someone
  is on the floor outside the bed, the whole interval is re-analyzed at full rate, because the fall classifier needs
  the full sequence.

| Video | Always on | Standby (day) | Slow night |
|---|---|---|---|
| Simulated day: 768×432 at 10 fps, 379 s (50 s empty room, Intel `one-by-one-person-detection` 139 s, 190 s empty) | 1.26 / 8.28 (1,897 frames analyzed, 251 ms each, 247 of which in perception) | **0.65 / 4.22** (964 frames analyzed) | **0.29 / 1.88** (404 frames analyzed) |
| Continuous motion: Intel `worker-zone-detection`, 1080p at 60 fps, 76 s | 1.44 / 9.57 (380 frames analyzed, 287 ms each) | 1.46 / 9.49 (standby never triggers, the scene always moves) | 1.13 / 7.01 (268 frames analyzed) |
| Pure standby: a still 1080p30 scene with camera noise, 180 s | — | **0.10 / 0.16** (0.08 / 0.28 before the single-thread decoding fix) | — |

Where the CPU goes in pure standby, per second of video: decoding all 30 frames 0.083 s, converting the 10 used frames
to BGR 0.019 s, the pixel check 0.052 s, everything else 0.001 s. With standby, an empty room costs about 2% of one
core-second per second instead of 8 core-seconds when always on. With pose s and the camera always on, the program
does not keep up with real time on this PC: pose n is the real-time option.

The pose-n numbers were not re-measured with the new standby. The Intel sample videos are at
github.com/intel-iot-devkit/sample-videos and are not in this repository. The still scene was generated with
`ffmpeg -loop 1 -framerate 30 -i frame.png -t 180 -vf "noise=alls=4:allf=t,format=yuv420p" -c:v libx264 -preset veryfast -crf 23 -g 60 still.mp4`.

### Where the time goes per analyzed frame (9 December 2026)

Public clip `cq6iFxy0G0M` (CCTV, from the ARGO project's public videos) scaled to 1920×1080 at 15 fps, one camera
with caduta, bevuta, farmaco, pasto, inattività, agitazione, alzata notturna and sonno, table, pill box and bed
zones, pose n and the object detector, PC not idle (another SAGE window open). 300 analyzed frames in 46.5 s, so
155 ms per frame:

| Part | ms per frame |
|---|---|
| pose n + object detector, one after the other | 155 (pose 83, objects 69) |
| pose n + object detector, objects in a second thread (now) | 141, same outputs |
| reading the JPEG from disk | 9 |
| tracker | 0.3 |
| all analyzers together | about 3 (falls 1.5, of which one fall-classifier window 3.5 ms every 0.5 s per person) |
| copy of the state for going back one second, fresh tracker | 6 |
| copy of the state with 1000 removed tracks (after hours of work), before / now | 26 / 1 |
| Python garbage collector | 0.7 |

Torch thread count (4 by default, one per physical core): 2 threads 192 ms, 3 threads 170 ms, 4 threads 162 ms,
6 threads 166 ms, 8 threads 199 ms, with the capture thread decoding and saving at the same time. The default stays.

The fall classifier is not worth running less often: it costs 3.5 ms per window. The 30 ms per frame of the fall
analyzer seen in the 9 December home test could not be reproduced on public video (1.5 ms).

What would cut more, for the owner to decide (none of these is in the code):
- **ONNX Runtime with the same weights**: pose n 74 → 43 ms, objects 65 → 36 ms (input shape left free, so every
  camera shape gives the same input as now), the same boxes, keypoints and confidences on 60 frames (largest
  difference 0.001 pixels). The earlier "ONNX is slower" result above used a square 640×640 export. Needs
  `onnxruntime` in the home package and the `.onnx` files made by `casa/crea_zip.sh`. Does not change accuracy.
- **Fewer frames after a sign** (10 per second for 5 s now): with about 150-230 ms per frame this PC cannot keep up
  with 10 per second (1.5-2.3 s of work per second of video) and lags while someone is at the table. 5 per second
  would keep up but halves the frames seen by the hand-to-mouth and fall rules: changes accuracy.
- **Object detector every other frame**: saves about 35 ms per frame on average, but containers and food are seen
  half as often: changes accuracy.

### Capture: frames saved per second (9 December 2026)

Home test: camera at 14.9 fps, 0 frames skipped, but 6.4 frames saved per second instead of 10. The 0.1 s grid takes
the first frame at or after each line, so with frames 67 ms apart every line gets one frame (10 per second) as long
as the capture times are right. They were not: the capture time comes from the stream clock (PTS) only while it stays
within 2 s of the PC clock, otherwise from the moment the frame arrives. When the PC is busy the capture thread falls
behind, frames arrive in bursts, and with arrival times one frame per burst survived; MJPEG over HTTP (phone camera
apps) has no PTS at all and FFmpeg assumes 25 fps, which at 15 fps gives a clock 40% slow and 6 frames per second.
Now the PTS is kept while it lags the PC clock by up to 30 s (only a PTS that runs ahead of the clock by more than 5 s
re-anchors), and `http://` cameras use the arrival time. In a test with a 2.5 s stall of the capture thread, the old
rule kept 28 frames of 40, the new one 40. The test-mode capture log now also has frames saved per second and the
share of capture times taken from the PTS.

### ONNX Runtime instead of PyTorch (9 December 2026)

The YOLO models (pose s and n, objects n, door, food, medication) now run as ONNX files with ONNX Runtime 1.32 on the
CPU. They are the same weights exported by Ultralytics 8.4 (`export(format="onnx", imgsz=640, dynamic=True)`):
with `dynamic=True` the image is resized exactly as before (long side 640, short side to a multiple of 32, no
square padding). The fall classifier (ST-GCN) stays PyTorch.

Same outputs, on 160 frames from four public videos (`cq6iFxy0G0M` at 1080p and the Intel `one-by-one-person-detection`,
`bottle-detection` and `store-aisle-detection`), each detection of one paired with the other (same class, box overlap
above 0.5), largest differences:

| Model | Pairs | Box | Keypoints | Confidence | Detections in only one |
|---|---|---|---|---|---|
| pose s | 236 | 0.0004 px | 0.0011 px | < 0.0001 | 0 |
| pose n | 232 | 0.0009 px | 0.0015 px | < 0.0001 | 0 |
| objects n | 1,524 | 0.0008 px | — | < 0.0001 | 0 |
| door (on the frame centre) | 12 | 0.0001 px | — | < 0.0001 | 0 |
| medication (on the frame centre) | 5,603 | 0.0009 px | — | < 0.0001 | 0 |
| food segmentation (on the frame centre) | 433 | 0.0004 px | — | < 0.0001 | 0; masks differ in at most 0.01% of the pixels |

The whole home program (all analyzers, table, pill box, door and bed zones) on three public videos (Le2i
`Coffee_room_01` video 1, `cq6iFxy0G0M` at 1080p, Intel `bottle-detection`), with pose n and with pose s: the same
565 analyzed frames, the same track ids in every frame, tracked boxes within 0.0006 px, keypoints within 0.0032 px,
person confidence within 0.000003, objects within 0.0011 px, and the same events (a fall and a medication event in the
Le2i video, with the same times and values; the medication confidence differs by 0.0000001).

Milliseconds per 1080p frame (median, 55 frames, two rounds; this PC was not idle and the PyTorch times moved by up
to ±20% between rounds):

| Model | PyTorch | ONNX Runtime |
|---|---|---|
| pose s | 165-184 | 117-125 |
| pose n | 77-81 | 44-49 |
| objects n | 64-68 | 35-37 |
| home perception, pose s + tracker + objects in parallel | 234-327 | 175-186 |
| home perception, pose n + tracker + objects in parallel | 130-203 | 99-102 |

Whole program, wall clock for the three videos above: pose n 85.8 s → 64.8 s, pose s 146.6 s → 123.1 s. Running the
objects after the pose instead of in parallel was not faster with ONNX Runtime either (pose n 106-117 ms in a row,
99-102 in parallel), so the parallel thread stays. The ONNX files are bigger than the .pt files (pose s 42 MB
instead of 23 MB), so the home zip goes from 52 MB to 82 MB.

## Frames saved from a Tapo camera (second home test, 9 December 2026)

With a real Tapo at 15 frames per second SAGE Home saved 6.1-6.5 frames per second instead of 10. Not the cost of
saving (16-24 ms to encode, nothing waiting or skipped, all 15 frames read every second) and not the stall fixed
before: the times in the saved file names show a hole of 0.37-0.45 s every second, and inside the second steps of
about 40 ms. The stream time (PTS) moved 40 ms per frame instead of 67 (what ffmpeg assumes without timing, 25 frames
per second) and jumped back to the right time once per group of pictures; its average step was right (the spread of
the steps, 92 ms, was the hint). On a 0.1 s grid that leaves about 6 frames per second, and gestures looked a third
shorter than they were. A fake camera doing the same reproduces it (6.1 per second, spread 99 ms).

Now, every 10 s, the typical PTS step (median) is compared with the average time between two frames that arrived; if
they differ by more than 30% the computer clock is used until the next reconnection (30% still lets the reading thread
stop for 3 s out of 10 when the computer is busy). The grid also catches up to 0.3 s of missed points, keeping frames
in a row when they arrive in groups. Fake camera like the Tapo: 10.0 per second after the first 10 s (9.1 over the first
30 s). Frames arriving three at a time every 0.2 s with the clock: 10 per second instead of 5.

## Never-moving people (9 December 2026)

In the home test a dress hanging on the wall was a "person" at about 75% for more than 15 minutes. A track that has
not moved since it appeared, for 10 minutes, is now ignored by the fall, inactivity, meal, medication and drink rules
(and their signs) until it moves; a re-created track on the same spot (IoU ≥ 0.7) stays ignored. Someone who moved
and then stays still is never ignored.

Movement thresholds from the jitter of really still people: the Ultralytics sample photos `bus.jpg` and `zidane.jpg`
repeated for 30 s at 10 fps with camera noise (σ 4) and the capture JPEG (quality 85), pose n and s with the tracker.

| Jitter relative to the first box height | single frame, worst | held for a whole second, worst |
|---|---|---|
| box centre | 4.4% | 0.4% |
| box size | 4.6% | 1.0% |
| any confident keypoint (visibility ≥ 0.5) | 10.2% | 3.2% |

"Moved" means: for at least 1 s, box centre or size off by more than 5%, or a confident keypoint off by more than 10%
of the first box height (5× and 3× the held jitter). A wrist going to the mouth moves by a third of the box height
or more.

The 10 minutes are an **owner decision**: they come after the fall alarm (15 s) and the medication window (2 minutes)
and before the 15 minutes of the dress. The risk is a real person who stays completely still for 10 minutes on a
track that was born while they were already still (SAGE Home started while they slept on the sofa, or someone walked
in front of them and the tracker lost them): from then on the five rules ignore them until they move, so for example
the inactivity alarm (3 hours by day) could come while they sleep in view. A shorter time hides false people sooner
but catches more real still people.

## Drinks: one level per container (9 December 2026)

Each container now has its own track (box overlap IoU ≥ 0.3; born from detections ≥ 0.25, kept down to 0.1; the
weaker detections near the head only help the hand-to-mouth rule). The type is the class with the highest summed
confidence, and a "cup" whose box is at least twice as tall as wide is a bottle (water bottles are 3-4 times as tall
as wide, glasses and mugs 1-1.5 times). The level is read only on the container standing still on the table and not
in a hand: the rows of the container before it was picked up and after it was put down (median of 5 frames each) are
aligned within ±4 rows, and the drop is the longest run of changed rows (Lab difference above 8, the same contrast
that makes the liquid line visible); it is rejected if more than 3 rows outside the run changed, or if the run was
not liquid before and air after. If that fails, the old per-frame liquid line is tried; if that fails too, the amount
is estimated from the sips (25 ml per sip, at most 100 ml, `stimato`, full confidence instead of halved), and the
backend no longer recomputes estimated amounts with the container capacity. The hand-to-mouth rule now tolerates the
pose losing the wrist for 0.6 s (two frames at 5 per second).

Check on the public Intel video `bottle-detection.mp4` (three water bottles on a table, nobody drinking, handheld
camera, bottles moved around): comparing the 5-frame median of each bottle with the one a second later, 85
comparisons gave 42 "no drop", 38 "not valid" and 5 false drops (4.9%, 6.1%, 17.5%, 21%, 54.9%, the last a bottle
swapped). Before the two-sided "liquid before, air after" check there were 8. With a fixed camera the comparison is
also only made around a real sip. There is no public video with measured sips, so the amounts themselves are only
checked on drawn test bottles (`tests/test_casa_bevuta.py`).

## Drinks without seeing the bottle at the mouth (second home test, 9 December 2026)

In the second home test a 1.5 L clear bottle was never seen at the mouth (tilted, covered by the hand), so no sip was
counted. A sip now also counts when a container that stood still on the table was touched by a hand (a wrist within
0.3 shoulder widths, at most 2 s before it left its place) and is still away, within reach, during the hand-to-mouth
gesture; every gesture while it is away is one more sip. When it comes back as a new track (moved), the one standing
still within reach with the most similar pixel height is taken (never more than twice as tall or half as tall), and
the level is compared as before. Containers whose centre is inside the pill box zone are ignored: the detector
sometimes sees the pill box as a cup, and the hand touching it before a bite looked like a drink.

The whole drink analyzer on the Charades skeletons (pose n) and objects (yolo26n from 0.05) of 1,064 videos, 8.6 hours,
440 drinking actions; an event is right if it overlaps a drinking action within 2 s:

| Rule | Drinking actions caught | Events | Right | Wrong per hour |
|---|---|---|---|---|
| before (container seen at the head) | 253 | 531 | 243 (46%) | 33.6 |
| now (also: picked up and still away) | 265 | 561 | 255 (45%) | 35.7 |
| only the new path (picked up, never seen at the head) | | 36 | 17 (47%) | 2.2 |
| final (also: wrist within 1 shoulder width, container picked up before the hand left the mouth) | 290 (66%) | 608 | 276 (45%) | 38.8 |

The last row adds two later changes. A hand to the mouth now also counts within one shoulder width of the nose (see
"Seated behind a table" in the gestures section). And a container counts as picked up only if it left its place
before the last frame of the gesture: in the home test the bottle was picked up right after a bite with the fingers,
and the bite became the first sip. Same data and script as the other rows; more drinks are caught (60% to 66%) and
precision stays at 45%. In the replay of the home test (used only as a pass/fail check) both real drinks are now
found: one at 17:19:59 (opening the cap at the chin, then drinking) and one at 17:20:22. The bite at 17:19:56 is no
longer a drink.

Seeing the container at the head did not make a sip more likely to be right (45-46% with it, 47% without), so it does
not raise the confidence. In Charades the level cannot be measured (no images stored), so only the timing is checked
here; the public Intel `bottle-detection` video has nobody drinking, so no sip can start there.

## Medication: pill box next to the plate (second home test, 9 December 2026)

In the second home test the pill box stood right next to the plate. The real pill was missed because no grab was
recorded: the hand went into the open top of the box, above the drawn zone (the zone covered the lower half of the
box), and with the forearm pointing at the camera the hand point (wrist + 0.4 forearm) stayed 45-60 px above even the
zone enlarged 1.5 times. The waiting event did not block it (grabs and waiting events are separate). The false
medication was a bite: the hand passed over the enlarged zone for one frame and then went to the mouth.

Now the fingers count too: points from the wrist along the forearm for the length of a hand, 0.42 shoulder widths
(hand 0.108 and shoulders 0.259 of body height, Drillis and Contini 1966), because shoulders are not shortened when the
arm points at the camera. And the hand has to stay on the pill box for at least 1 s (with pose gaps up to 0.6 s):
taking a small item out of a tray takes people over 60 about 2 s each, between reaching, taking, carrying and
releasing (Purdue Pegboard, 12-14 pins in 30 s, Desrosiers et al. 1995); a hand on its way to the plate stays over the
box for a frame or two. Replaying the recording only as a pass/fail check: the bite is no longer a grab, and the real
grab is found (hand on the box from 17:20:19 for more than 1 s, box seen opened).

## Meals: at the table, bites, new food (9 December 2026)

"At the table" is now a hand point or a hip inside the table zone, outside the pill box zone enlarged 1.5 times (the
whole person box over the table no longer counts). A meal opens only after 3 hand-to-mouth gestures within 3 minutes,
with the same gesture rule as drinks, and still needs 2 minutes at the table and food that is new compared with a
photo of the empty table (taken when nobody has been at the table for 60 s, at most every 10 minutes). The plate is
hidden only by arms, torso and head drawn from the pose, not by the whole person box.

Why 3 in 3 minutes: in the Clemson Cafeteria study (Shen et al., IEEE JBHI 2017, 271 people, 24,088 bites) a bite
came every 14.7 ± 5.6 s in the cafeteria and 19.1 ± 6.4 s in the lab. The slowest plausible pace (32 s, two
standard deviations slower than the lab) is about 2 bites a minute; the rule catches 79% of hand-to-mouth gestures on
Charades, so about 1.5 a minute, 4.5 in 3 minutes, and 3 in 3 minutes opens a slow meal in the first window about 8
times out of 10 (Poisson). Asking for more would not help. On Charades (all splits, 5 frames per second as at home),
the rule sees 5.7 gestures a minute while people eat (25,558 s of "eating" labels) and 3.3 a minute while they sit
or work at a table without eating, drinking or taking medicine (5,800 s). Bites alone barely separate a meal from
sitting at the table; the new food on the table does. Not checked on a real meal video: there is no public video of
a whole meal filmed by a fixed camera with labels.

Owner decision after the second home test: food that was already on the table also counts if it goes down during
the bites (the plate was in the photo of the empty table, and changing the zones had restarted that photo). Without
new food, from the first bite the plate model measures all the food on the table (visible food pixels over the whole
zone, so a person in front of the food makes it look smaller, never bigger); at the end it must have gone down at
least as much as the "half" category (35%). A pill box or a bottle that stays does not go down, so it does not count.
In that test the meal still would not count: from the first bite (17:19:56) to leaving the table (17:21:40) it lasted
1 minute 44 seconds, and a meal needs 2 minutes.

## Camera moved (9 December 2026)

In the home test the camera had been moved after the zones were drawn: the "table" was on the window and the "pill
box" on the glass door, which gave a false meal (93%) and a false medication (60%). Now the Connect cameras page saves
a photo of each camera next to `zone.json` (`riferimenti/<id>.jpg`) when the zones are saved, and SAGE Home compares
what it sees with it at start-up, every minute and when a camera leaves standby: ORB points (1000, FAST threshold 7,
people masked out), Lowe ratio 0.75, homography with RANSAC (3 pixels at 640 wide), at least 40 matching points. Corners
moved by at most 1%: nothing to do; at most 10% with the frame area within 0.8-1.25×: the zones follow the camera;
more, or a scene with detail that is not recognised for 3 checks in a row: the zone analyzers (medication, meal,
bathroom, door, night bed) stop and the window says once "The camera has moved. Draw the zones again". A move counts
only when two checks in a row agree (corners within 2%); after a doubtful check the next one comes after 10 s.

Public fixed-camera videos from Intel (github.com/intel-iot-devkit/sample-videos: one-by-one-person-detection,
people-detection, store-aisle-detection, face-demographics-walking-and-pause, classroom,
head-pose-face-detection-female-and-male), one check every 3.3 s against the first frame, people walking by:

| | result |
|---|---|
| fixed cameras, 153 checks | **0** wrong actions (with 25 matching points instead of 40: 1, the zones of a white corridor moved by 8%) |
| small moves (1%, 3%, 5%, 8%, 2°, zoom 5%) with darker light, 36 cases, two checks | 20 zones moved, corner error at most 2.2%; 1 "nothing to do" (the 1% move); 15 not decided yet |
| big moves (15%, 30%, 10° + 10%), 18 cases, two checks | 10 analyzers stopped; 8 not decided yet; never taken as a small move |

"Not decided yet" happens in the two scenes with little detail (a white corridor, a plain wall behind two people): the
camera keeps being checked every 10 s, and a big move there stops the zone analyzers after 3 checks only if the new
view has detail. A small move in a scene with no detail can go unnoticed. Two of the Intel videos
(worker-zone-detection, bottle-detection) are filmed by a moving camera: there the zones followed it every time.

What stays for the owner: fall detection keeps running with the old bed zone when the camera has moved a lot (a fall
next to the bed could be ignored, lying in bed could alarm after 30 s); at night with infrared the scene may not be
recognised (only "not decided", it never stops anything unless the infrared view has detail and differs for 3 checks).

## Confidence of each event (9 December 2026)

The confidence an event carries now comes from what the rule saw and from public measurements, not from how sure
the person detector was. The weights never come from the home test.

| Analyzer | Confidence | Source |
|---|---|---|
| Fall, fast fall confirmed by the classifier | 0.91 | public validation, pose n and s together: 29 of 31 alarms of this kind were right, (29 + 1) / (31 + 2) |
| Fall, classifier very sure on its own | 0.94 | same: 29 of 30, (29 + 1) / (30 + 2) |
| Fall, 15 s on the floor without confirmation, or no classifier | 0.5 | no alarm of this kind in the public clips (too short): no evidence |
| Drink, level drop found by the before/after comparison | 0.96 | wrong only if both the gesture (63% wrong on Charades) and the drop (5 false drops in 85 still-bottle comparisons) are wrong |
| Drink, level from the per-frame liquid line, or estimated from sips | 0.37 | precision of the drinking rule on the Charades test split |
| Medication | 0.5 + evidence, up to 1 | weights chosen beforehand (no public medication-taking videos), unchanged |
| Meal | 0.5, + 0.2 if the object detector saw the new food, + 0.3 if the food went down by a third or more | weights chosen beforehand: there is no public video of whole meals from a fixed camera |

Per path on the public splits (fall alarms, right / total; validation was used for the numbers above):

| Pose | Validation | Test |
|---|---|---|
| n | confirmed 3/3, classifier alone 27/28 | confirmed 10/11, classifier alone 12/13 |
| s | confirmed 26/28, classifier alone 2/2 | confirmed 22/24, classifier alone 1/1 |

Public clips are full of falls, so at home, where falls are rare, the real share of right alarms is lower than
these numbers. Other analyzers (door, bathroom, night, sleep, agitation, inactivity) keep the detector's confidence
for the person: there is no public measurement for their rules yet.

## Reproducing the numbers

Kernels run on Kaggle (`allenamento/kaggle/lancia.sh <name>`, then `allenamento/kaggle/segui.sh <name>` downloads the
output into `runs/kaggle/<name>/`). GPU kernels need `GPU_APPROVATA=si` in front of the command.

| Numbers | How |
|---|---|
| Fall skeletons and labels | kernels `cadute_scheletri` (CPU) and `etichette_cadute` (CPU) |
| ST-GCN fall classifier | kernels `cadute_stgcn` and `cadute_stgcn_s` (CPU) |
| Full home fall system | `python allenamento/valuta_cadute_casa.py <casa folder> runs/kaggle/etichette_cadute/etichette_cadute.json --solo-casa`, run with the home program's environment |
| Door, medication, plate detectors | GPU kernels `porta_det`, `farmaci_det` and `cibo_seg` (the Roboflow datasets are downloaded with `allenamento/scarica_roboflow.py` and uploaded as private Kaggle datasets) |
| Gesture rule | kernels `gesti_scheletri` (pose) and `oggetti_charades_1`/`_2` (objects), then `python allenamento/tara_gesti.py runs/dataset_gesti_n runs/kaggle/oggetti_charades_1 runs/kaggle/oggetti_charades_2` |
| Home program speed | from the `casa/` folder, with the weights in `pesi/`: `uv run python -m casa.velocita --configurazione conf.json --giri 1 --cartella <logs folder>`. Default is day standby (start time 10:00); add `--ora-inizio 2` for the slow night, `--senza-risparmio` for always on. `conf.json` is one camera with all analyzers, the four zones and the video as source |
| Model speed alone | `uv run python -m casa.velocita --video <video> --fotogrammi 60 --giri 2` (pose n, pose s, and with the object detector) |
