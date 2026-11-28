# Ball tracking: research, design, data and results

Branch `ball-tracker` (started 2026-11-09). Goal: a component whose only job is finding the ball, accurate enough that
the shown ball stops gliding to socks, line marks and specks of the turf and snapping back, and a tracker that says
honestly when the ball is hidden and predicts where it is going.

## 1. What was wrong (measured)

On the user's Veo match (`uploads/5333c76af787e77b.mp4`, 1920x1080, 29.97 fps, match run `20261106-040434-259d5b`):

- The final ball path showed a ball on 98.9% of frames but had *seen* it on only 31.3%; the rest was interpolation.
- The old detector (a general YOLOv8x player/ball model trained on broadcast footage) had the real ball among its
  candidates on **22%** of the frames where the ball was visible (hand-labelled test windows, second half).
- The shown ball was within 15 px of the real ball on **24%** of visible frames; median error **248 px**. It sat on
  false objects for whole windows (e.g. 700 px away while a dribbled ball was in plain view).
- The jumps users see are not one-frame teleports (3 jumps over 120 px in the whole match) but glides: the
  interpolation between a real sighting and a false one.

The old system is not bad everywhere: on the short Veo youth clip (ball alone on open grass, zoomed-in follow cam) it
was within 15 px on 88% of visible frames. It fails in crowds, at set pieces and kick-offs, on tiny far balls.

## 2. Research summary (2026-11-09; sources in the session notes, key ones below)

**Detector.** For balls of 4-12 px a heatmap network that sees several neighbouring frames beats box detectors by a
wide margin (shuttlecock: YOLOv7 F1 68 vs TrackNetV2 97; ice-hockey puck: YOLOv5 mAP 56 vs heatmap 80). WASB-SBDT
(BMVC 2023, MIT licence) reaches F1 88 at 4 px on fixed full-HD soccer; resolution matters most (stem stride 4 -> 2 -> 1:
F1 81.7 -> 86.4 -> 88.3). Veo's own patent (US20200404174A1) describes the same idea: a per-pixel ball probability from
11 neighbouring frames, then a particle filter with free-fall and bounce physics. Moving to a new venue costs 10-25 F1
points in published results, so data from many matches matters more than many frames of one.

**Tracking over time.** The best single-camera soccer trackers (Vorobev et al. 2025: within 1 m on 66% of frames;
Maksai et al. CVPR 2016) share four rules: an explicit "held by player j" state instead of a generic "hidden"; the ball
changes direction only near a player; it appears or disappears only at the borders or from a player; a ball in the air
is measured along the camera ray, not through the ground homography (a 3 m high ball 40 m from a 15 m camera projects
10 m too far). Players alone place the ball to ~2.7-3.7 m (BallRadar, KDD 2023): a prior for hidden stretches, not a
replacement for detections. Height from the ball's size in the image is useless; from physics over a whole flight ~1 m.

**Data.** No public dataset has Veo follow-cam footage with ball labels on consecutive frames and clean rights:
Roboflow sets cut from Veo exports (~6.7k images, single frames, footage ownership unverified); SoccerTrack v1 (fixed
8K fisheye, per-frame ball boxes, LGPL-3.0); SoccerTrack v2 (CC BY 4.0 panoramic amateur video, no per-frame ball);
SoccerNet-Tracking (broadcast, licence unclear); ISSIA-CNR (non-commercial). The roboflow/sports ball set comes from
DFL competition data whose rules forbid use after the competition. Veo itself exports only the follow-cam MP4 (the
panorama is online only; no API).

**Licences of what we use.** Nothing downloaded: the model is our own PyTorch code (not Ultralytics, which is AGPL-3.0)
trained only on the user's own footage, so the weights carry no third-party licence.

## 3. Design

### BallNet (`soccer/ballnet.py`)
- Input: 5 frames (offsets -4, -2, 0, +2, +4) around the frame of interest, each carried into its pixels with the camera
  motion the pipeline already estimates (registration `M` per frame). A still thing (spot, arc tip, speck, light) is then
  identical in every input frame; a ball in play is not.
- A U-Net: a full-resolution first layer (the ball's own pixels), an encoder to stride 16 (context: a player, the turf),
  a decoder back to stride 2. ~2M parameters. Output: one heatmap; the ball is a peak; its sigmoid is how sure the model
  is that the ball is visible there.
- Loss: CenterNet's penalty-reduced focal loss on a Gaussian target sized from the ball's diameter.
- Speed: 14 ms per 1080p frame on an RTX 5080 (`soccer/ballnet_runner.py`: frames read once in order, neighbours
  warped on the GPU), ~43 min for a 110 min match. Plain PyTorch, no compiled engines (portable to cloud GPUs).

### Tracker (`soccer/ball_track.py`)
- Viterbi over BallNet's peaks plus "not on the path": sure peaks are cheap, doubtful ones dear; a link between peaks
  up to MAX_GAP_S apart pays its camera-compensated speed ((v/25 m/s)^2), faster than 38 m/s is not the same ball;
  starting a stretch costs START so an isolated peak never pays for itself.
- Output per frame (same fields as before, so possession, game state and reports work unchanged): TRACKED (seen),
  MISSING (hidden between two sightings, interpolated with the camera motion; or carried on at its last velocity for at
  most 0.3 s), UNKNOWN (no position is invented). `uncertaintyPx` grows with the time since the ball was seen.

### Evaluation (`tools/ballnet_eval.py`, `tools/ballnet_track_eval.py`)
Per labelled frame: TP (visible, shown within 8 / 15 px), FP1 (visible, shown elsewhere), FN (visible, nothing shown),
FP2 (hidden, something shown), TN; error of what was shown; "snaps" (the shown ball leaves the real one by > 50 px and
comes back).

## 4. Data (all labelled by eye by Claude, 2026-11-09)

| Set | Video | Frames | Use |
|---|---|---|---|
| Test | Veo match, 2nd half: 8 random 4 s windows, every 4th frame | 240 (171 visible, 11 hidden, 58 unsure) | test only |
| Test | Veo youth clip (another match and pitch), every 12th frame | 75 (66 visible) | test only |
| Validation | Veo match, frames 68858-79452: 4 dense windows + 96 verified sightings | 216 (186 visible) | epoch choice, tracker tuning |
| Train | Veo match before frame 68858: old-path sightings verified on grids, kick-off still balls, 12 dense windows | 880 visible + 530 hard negatives | training |
| Train | CAN-ISL broadcast: old-path sightings verified on grids | 352 visible + 13 hard negatives | training |

Labelling tools: `tools/ballnet_label.py` (candidate pools, sheets of camera-aligned crops, zoom views with a pixel
grid, propagation of marks with the camera motion, verification grids) and `tools/ballnet_data.py` (proposals from the
old path or a model, grids, accepted labels, hard negatives, frame extraction). Labels live in
`tools/annotations/ball/`; frames and crops in `..\..\..\balldata` (outside git).

## 5. Results

### Final: old path vs BallNet v3 + soccer/ball_track.py (the default, `models/ballnet.pt`)

"Shown" = the one ball position the product shows per frame. Within 15 px = on the ball (it is 4-12 px across).

| Test set (labelled by eye, no model) | Old: on the ball | Old: shown elsewhere | **New: on the ball** | **New: shown elsewhere** | New: > 50 px off | New: snaps |
|---|---|---|---|---|---|---|
| Veo match, 2nd half, 8 windows (171 visible) | 24% | 107 | **91%** (156) | **2** | 0 | 0 |
| Veo match, 2nd half, 6 more windows (97 visible) | 35% | 63 | **86%** (83) | **7** | 0 | 0 |
| Veo youth clip, another match and pitch (66 visible) | 88% | 6 | **85%** (56) | **0** | 0 | 0 |

Median error of what is shown: old 248 / 483 / 1.1 px, new 1.3 / 2.4 / 1.2 px. While the ball was hidden the old path
showed a position on 6 of 11 labelled hidden frames, the new one on 1. The new path shows nothing (instead of something
wrong) on 13, 7 and 10 visible frames.

How honest these numbers are: the test windows were never trained on and no constant was fitted on them, but they
were looked at between versions and the failures seen there chose the next step (still balls -> copy-paste; several real
balls -> the far-from-players cost, whose thresholds come from the training and validation labels). The truly fresh
check is footage of another match.

### How it got there (versions)

| Version | What changed | Veo test 1: on the ball / elsewhere | Test 2 | Youth |
|---|---|---|---|---|
| v1 (epoch 15) | 723 verified balls, Veo first half | detector top-1 32% | - | 73% / 3 (first tracker) |
| v2 | + dense windows, kick-off balls, CAN-ISL broadcast (1232 balls) | 75% / 0 | 70% / 18 | 73% / 1 |
| v3 | + copy-paste of real balls (still and rolling) into 35% of crops | 91% / 2 * | 86% / 7 * | 85% / 0 * |
| v4 | v3 fine-tuned with 2770 mined "not the ball" places | 81% / 10 * | 79% / 16 * | 88% / 0 * |

\* with the final tracker (hidden stretches priced per second, the still-and-unattended rule, the far-from-players
cost). v4 was no better on validation and worse on two of three tests: v3 is the default.

What v3 fixed: still balls (the centre-spot wait before the 80:46 kick-off 30/30, a free kick 23/23 that v2 never
showed). What the tracker rules fixed: a sharp spare ball by a team tent and a ball at a sideline player's feet that
v2's path followed for 5-20 frames (they are real balls, just not the match ball), and specks of the turf at the
picture's bottom edge.

### End to end (the real pipeline with the setting on)

A fresh 180 s segment of the Veo match (4470-4650 s; `tools/run_segment.py --ball-model`, the user's keyframes only, so
its pitch calibration was weaker than the full match's) ran to completion with BallNet after the usual passes (118 s for
5394 frames, 22 ms a frame while another training job shared the GPU). On the test labels inside it (windows 2 and 3):
BallNet's path 20 shown within 15 px, 0 elsewhere, 24 not shown (the still free-kick ball), 0 of 5 hidden frames shown;
the old final path of the same run 0 within 15 px, 34 elsewhere. That run also showed that a forecast needs a trusted
pitch position: with confidence ~.47 the fitted speeds were impossible (70+ m/s), so velocities and forecasts are only
given where the ball's pitchConfidence is at least .5 and the fit is below 38 m/s.

## 5b. Round 2 (2026-11-10): the user's other matches, an honest multi-venue test, the ensemble

**Data.** Four more of the user's amateur matches (exports in Downloads, never uploaded): `AmateurMultipleLines.mp4`
(Veo, turf with many coloured lines), `recording.mp4` (a pole camera, fisheye), `video (1).mp4` (Veo, an American-football
field: yard lines and numbers), `video.mp4` (Veo, dry grass: kept back as an unseen venue). Each got a light run
(`tools/ballnet_motion.py`: the pipeline's detector for the people and the camera motion with the people masked;
without the mask the motion was worse on 88% of frames) over 60 random 6 s windows; the current model's path, its
doubtful peaks and its confident peaks off the path were put on numbered sheets (`tools/ballnet_mine.py`) and reviewed by
eye; where the model lost the ball, 2 s windows were marked by eye (`tools/ballnet_eye.py`) with the frames between two
marks filled where a bright blob lies on the line between them. Labels in `tools/annotations/ball/<key>.r2.*.json`:
whole-frame labels (the frame's ball), local balls and places verified NOT to be a ball (only the place supervised), and
places left out of the loss (another real ball, confident peaks nobody reviewed).

**Evaluation sets, labelled by eye without any model** (`tools/ballnet_eye.py`; windows outside match play - half-time,
after the final whistle, a warm-up - are not scored): VALIDATION (choices allowed): Veo match test 1 and test 2 of round 1
(7 test-2 labels were found 19-32 px beside the ball and re-marked), 4 windows each of the multi-line, football-field and
pole-camera matches. TEST (scored once, nothing chosen on it): 8 new windows of the Veo match's second half, 8 of the
unseen dry-grass match, the youth clip, 8 of the La Liga broadcast, 8 of CAN-ISL. `tools/ballnet_bench.py` decodes and
scores every set from cached peaks.

**Tracker rules found on the validation sets** (`soccer/ball_track.py`, each documented there): peaks on burned-in
overlays (a logo or clock: the same pixels a second apart while the ground panned) are dropped; things that lie still
are judged as objects over their whole life - one that lies mostly alone while a ball is clearly in play elsewhere is not
the match ball, and its peaks are taken out before decoding again; people who are not playing (young tracks, officials,
rejected) do not make a ball the match ball; the ball hidden at a player between two sure sightings at that player is
shown at the player (origin HELD); whether something moves is measured over 2 s spans (the chained camera motion
drifts by metres over 30 s). A bug made every person without a track id count as "nobody near".

**Models.** v5a = v3 fine-tuned on the new data (10 epochs), v5 = all data with a pan-error augmentation (14 epochs).
None of them alone beat the others everywhere; the mean of v3's and v5a's peak scores (`soccer/ballnet.fuse_peaks`,
one checkpoint holding both: `save_ensemble`) did on validation:

| On validation (358 visible frames) | on the ball | shown elsewhere |
|---|---|---|
| v3 (round 1) | 288 | 25 |
| v5a | 313 | 40 |
| v5 (last epoch) | 304 | 41 |
| **v3 + v5a (default `models/ballnet.pt`)** | **325** | **22** |

**Test (scored once, after every choice was made)**, the shown ball within 15 px of the by-eye mark:

| Test set | old path | v3 + v5a: on the ball | shown elsewhere | > 50 px off | snaps |
|---|---|---|---|---|---|
| Veo match, 8 new windows of the 2nd half (77 visible) | 34 (44%), 34 elsewhere | **57 (74%)** | 1 | 0 | 0 |
| Dry-grass match, never trained on (77) | - | **50 (65%)** | 2 | 0 | 0 |
| Youth clip, never trained on (66) | 58 (88%), 6 elsewhere | **61 (92%)** | 2 | 0 | 0 |
| La Liga broadcast, never trained on (78) | - | **75 (96%)** | 0 | 0 | 0 |
| CAN-ISL tactical wide, other windows (47) | 5 (11%), 38 elsewhere | **29 (62%)** | 9 | 6 | 0 |
| All (345) | | **272 (79%)** | 14 | 6 | 0 |

The rest of the visible frames are shown as unknown (59 of 345) rather than guessed. Speed: 19.8 ms a frame for the
ensemble at batch 1 (batch 6 was 21.3 ms and needed 5.4 GB of GPU memory instead of 1.1 GB).

Still weak: painted American-football markings (validation 14/33 on that venue, 19 elsewhere); a ball in the hands or
held against a white shirt; high balls against buildings and stands. Not done: the second training stage on the
dry-grass match and La Liga (half reviewed: La Liga fully, dry grass only its doubtful peaks).

## 5c. Round 3 (2026-11-17): professional broadcasts get a model of their own

**Data.** Two full professional matches the user uploaded: Barcelona v Real Madrid (`uploads/eb089e931cd2d6b4.mp4`,
1080p, a La Liga broadcast) and Barcelona v Feyenoord (`uploads/d218aa8032ca90cf.mp4`, 720p). The round 2 procedure,
on the first 45% of each match only (validation and test windows come from the last 45%): a light run over random 6 s
windows; the general model's path, its doubtful peaks and its confident peaks off the path reviewed by eye on numbered
sheets (`tools/annotations/ball/<key>.r3.{train,negatives,local,ignore}.json`: 1,113 + 1,256 frames with the ball,
358 + 332 places verified not to be a ball); 24 windows where the general model lost the ball or followed something
still, plus each match's opening kick-off, marked by eye (`<key>.r3.eye.json`: 550 + 546 frames). Spare balls lying
by the advertising boards were left out of both (real balls, but not the match ball). Spot checks before training: 48
random mined samples drawn on their frames, all on the ball, and two windows of each by-eye file, all centred.

**A labelling fix.** Filling the frames between two marks snaps to the nearest bright blob within 5 px of the straight
line between them; on broadcast footage the blobs 2-5 px off that line were mostly a boot, a white shirt patch, the
thrower's hands or a pitch line beside a ball at rest. `tools/ballnet_eye.py densify --shift 2` now leaves such a frame
out (opt-in: round 2's labels are unchanged); 155 frames were left out.

**Models.** v6a = v5a fine-tuned for 10 epochs on all the data (rounds 1-3, the by-eye windows counted twice); v6b =
the same from v3. Validation, labelled by eye without any model (6 windows per new match, and round 2's amateur sets):

| On validation: frames with the ball shown on it (shown elsewhere) | general (v3 + v5a) | v6a | v6b | v6a + v6b |
|---|---|---|---|---|
| Barcelona v Real Madrid (58 visible) | 32 (26) | 45 (13) | 45 (10) | 45 (12) |
| Barcelona v Feyenoord (56) | 54 (1) | 56 (0) | 56 (0) | 56 (0) |
| Round 2's five amateur sets (358) | **325** | 299 | 283 | 289 |

The professional fine-tune forgot some amateur footage (26 fewer frames on the ball over the amateur sets, worse on
three of the five), so it does not replace the general model: the footage switch gives it to TV broadcasts only
(`footage.BROADCAST_BALL_MODEL` = `models/ballnet_broadcast.pt`, v6a: as good as the ensembles on the professional
sets, better than them on the amateur ones, half the work of an ensemble), and Single camera keeps the general model.
This was decided on validation and written down before the test, with one condition: v6a must also be better on the
four broadcast test sets together, or broadcast stays on the general model.

**Test (scored once, after every choice was made)**, the shown ball within 15 px of the by-eye mark:

| Test set (visible frames) | general: on the ball | elsewhere | v6a: on the ball | elsewhere |
|---|---|---|---|---|
| Barcelona v Real Madrid, 8 windows (58) | 42 | 16 | **44** | 14 |
| Barcelona v Feyenoord, 8 windows (54) | 47 | 3 | **53** | 1 |
| La Liga broadcast, never trained on (78) | 75 | 0 | **78** | 0 |
| CAN-ISL tactical wide (47) | **29** | 9 | 20 | 21 |
| Broadcast sets together (237) | 193 | 28 | **195** | 36 |
| Veo match, 2nd half (77) | 57 | 1 | 57 | 3 |
| Dry-grass match, never trained on (77) | 50 | 2 | 58 | 1 |
| Youth clip, never trained on (66) | 61 | 2 | 63 | 1 |

The condition held, by two frames, so TV broadcasts now use v6a. The gain is on the two new matches and La Liga; CAN-ISL
lost 9 frames: during a corner, with the ball at rest in the arc and well found by the model, the path went to the
KSI crest burned into the corner of the picture (the camera hardly moved, so the overlay rule could not see it) and to
substitutes' white boots by the corner flag. On the amateur test sets v6a happened to do better than the general model
(178 against 168 of 220), against validation (299 against 325 of 358); Single camera stays with the general model, as
chosen on validation. Speed: 14.3 ms a frame for v6a in a 20 s run of the Real Madrid match (one model; the general
one runs two).

Window by window (2.4 s windows, counted from the same cached peaks; nothing re-run or chosen): on the two new matches
10 of the 24 validation and test windows with the ball in view got better and 1 got worse (the test windows alone: 5
better, 1 worse, 8 frames more, too few to show it by themselves). 13 of the 23 frames gained are one situation: the
ball lying still on the centre spot before a kick-off, which the general model did not see (it showed a spare ball
instead). On La Liga and CAN-ISL 11 of 14 windows came out the same, and CAN-ISL's whole loss is that one corner window
(10 of 10 frames to 0). So the broadcast sets together are a tie, not a gain: two frames is less than one window swings.

Still weak: spare balls by the advertising boards when the match ball is out of sight (the leftovers in Real Madrid's
validation windows: a corner being taken, a high clearance against the crowd). In the bench's light runs every
person is only 'detected' and a small false person box sits on each spare ball, so the spare-ball rules do not fire;
a full run rejects people outside the field and the rule did fire there (32 still things set aside in that 20 s run),
but whether the shown ball is then right was not measured. Also weak: crests burned into a still picture; high balls
against the crowd; a ball being picked up or placed among white kits. Next: a validation set in the CAN-ISL style
(tactical wide, an international friendly) so that a broadcast model is chosen on it too; a still ball outside the
lines with no player at it, judged with the pitch registration, as a spare ball.

## 6. How to use it

- In the page: the Analyze dock's Footage switch (`footage.py`, 2026-11-14) turns the ball model on for both choices
  (it replaced the "Ball model" checkbox): TV broadcast uses `models/ballnet_broadcast.pt` (since 2026-11-17, section
  5c), Single camera `models/ballnet.pt`. It needs the model file (copy a trained checkpoint there) and a CUDA GPU; a
  segment then runs BallNet after the usual passes (~15-20 ms a frame) and its path replaces the old final ball path
  (the old one stays in each frame's `ball.previous`). Settings without it (older runs, the command line without
  `--ball-model`) are unchanged, and a match resumes with the model it started with. The run's report names the model
  file and version (`summary.ball.ballnet.model`, `.version`).
- From the command line: `python tools/run_segment.py --video ... --out ... --ball-model models/ballnet.pt`.
- Train: `python tools/ballnet_train.py --data <balldata>/frames/<key> [--data ...] --val-data <balldata>/valframes/<key>
  --out models/ballnet/vN --epochs 60 [--paste .35]` (~45 min on an RTX 5080).
- Measure: `tools/ballnet_eval.py` (detector) and `tools/ballnet_track_eval.py` (shown ball, old vs new) on the test
  labels; `tools/ballnet_demo.py` renders an old-vs-new side-by-side clip.

## 7. What would make it better (in order of expected gain)

1. **More matches.** Every Veo match the user can export (different pitches, kits, light, weather) labelled with the
   tools above. Published results lose 10-25 F1 points on a new venue; the youth clip shows the same (the model is
   right when it speaks, but silent more often). 10-20 short labelled windows per match are enough per match.
2. **Still balls** (kick-off waits, free kicks, the ball placed or held): copy-paste of real balls as still objects
   (`--paste`, v3) and more labelled set pieces.
3. **Possession-aware gaps**: when the ball is hidden at a player's feet, put it at that player (the HELD state of the
   research: Vorobev et al. 2025, Maksai et al. 2016) instead of interpolating or showing nothing.
4. **Air balls**: a ball in the air projects onto the pitch metres away from where it is; fit a parabola over a flight
   between two ground contacts (Where Is The Ball, CVPRW 2025) before computing pitch positions and speeds.

