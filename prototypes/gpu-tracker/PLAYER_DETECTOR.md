# Amateur player detector (2026-11-12)

## Why

Audit of the user's Veo match (full match 20261110-164334-cb8ea1) against the CAN-ISL broadcast match:

| | Veo (amateur) | CAN-ISL (broadcast) |
|---|---|---|
| Player detections with a confirmed identity | 28% | 76% |
| ... with no team | 25% | 6% |
| Median track length (detection-weighted) | 18 s | 76 s |
| Track ends in 12 minutes | 4,907 | 847 |
| Detections scoring >= .70 | 69% | 89% |

Amateur players are bigger on screen (median box 58 px vs 44 px), so resolution is not the cause. The pipeline's detector
(`models/football-yolov8x.pt`, trained on broadcast views) misses large, close players of amateur cameras, boxes some of
them from the waist up, and misses most players on some venues (the multi-line match).

## What was built

- **Training data** (`tools/players_data.py`, data in `balldata/r2/players`, 4,401 train / 489 val images from the
  Veo match's first half, the pole-camera, multi-line and American-football-field matches and CAN-ISL): the current
  detector's boxes followed through each window with the stored camera motion (confident boxes, weak boxes of clearly
  tracked people, short gaps filled), then a second opinion from a general person detector (`tools/players_teacher.py`:
  the official YOLOX-Tiny COCO model the web app already ships, Apache 2.0, over 640 px tiles): people on grass no label
  covered were added (20,552 boxes, most of them real players the detector had missed) and partial boxes replaced by full
  ones (1,563). Ball boxes from the ball model's path.
- **Model** `models/players.pt` (`tools/players_train.py`: Ultralytics fine-tune of the pipeline's detector, backbone
  frozen, 12 epochs, 35 minutes; same classes). Offline: the trainer's self-test download is skipped.
- **Setting** `playerModel` (runs without it are unchanged): pipeline, server, Full Match segments,
  `tools/match_run.py`, `tools/run_segment.py --player-model`. Tests: `tests/test_player_model.py`.
- **Footage switch** (2026-11-14, `footage.py`): the page no longer shows model checkboxes; the Analyze dock's source row
  asks how the video was filmed - **TV broadcast** (the ball model, the default broadcast-trained detector) or **Single
  camera** (Veo, phone, tripod: the ball model and this detector) - and a segment run or a full match waits for the
  choice. The choice is saved with the run's settings (`footage`) next to what it turned on (`ballModel`,
  `playerModel`); a full match's settings fingerprint follows the models, so the choice itself changes none. Settings
  files with `footage` work for `tools/match_run.py` and `tools/run_segment.py` too. Tests: `tests/test_footage.py`.
- **Truth** (`tools/players_eye.py`, `tools/annotations` not touched; files in `balldata/r2/ptruth`): every person on the
  field marked by eye in pairs of frames 3 s apart, and who is who between them, on footage the detector never trained
  on: the dry-grass match (6 frames), Video Project 3 (4 frames), the Veo match's second half (4 frames), the youth clip.
  `tools/players_eval.py` scores a detector (`detect`) or pipeline runs (`track`) against it.

## Results (footage never trained on)

**Detector alone** - share of marked people found (a box over their feet):

| Truth | score >= .40 (starts a track): current -> new | >= .30 | >= .10 |
|---|---|---|---|
| Dry-grass match, 102 people | 33% -> **78%** | 34% -> 82% | 42% -> 94% |
| Video Project 3, 88 people | 74% -> **92%** | 77% -> 93% | 90% -> 97% |
| Veo match 2nd half, 59 people | 70% -> **88%** | 76% -> 95% | 81% -> 97% |
| Youth clip, 31 people | 65% -> **74%** | 65% -> 84% | 71% -> 90% |
| All 280 | 57% -> **84%** | 60% -> 89% | 69% -> 95% |

Boxes scoring .40 or more on the field area that match no marked person: 15 -> 28 (mostly spectators and bench people
behind the far touchline, which the pipeline's field filter removes; one tree beside a building).

**Full pipeline**, 25 s windows around the truth pairs (`balldata/r2/peval/{old,new}`), current -> new detector:

| Window | identified | no team | track ends / min |
|---|---|---|---|
| Dry grass a / b / c | 48 / 49 / 74% -> 67 / 70 / 81% | 39 / 32 / 18% -> 25 / 19 / 11% | 163 / 204 / 161 -> 153 / 187 / 110 |
| Youth clip | 39% -> 60% | 22% -> 13% | 322 -> 190 |
| Veo b | 37% -> 51% | 63% -> 33% | 334 -> 315 |
| Video Project 3 a / b | 83 / 78% -> 87 / 65% | 13 / 11% -> 10 / 16% | 120 / 230 -> 82 / 180 |
| CAN-ISL (broadcast) | 92% -> 92% | 8% -> 8% | 74 -> 48 |
| La Liga (broadcast) | 98% -> 97% | 2% -> 3% | 41 -> 60 |

(Veo a: 0% identified with either detector: a 25 s segment run has no team kits for that match.)

Against the truth (people present in the run's output; of the 66 links - the same person 3 s later - kept on the same
local track / the same identity), current -> new:

| Truth | present | same track | same identity |
|---|---|---|---|
| Dry grass (28 links) | 40% -> 57% | 25% -> 32% | 18% -> 25% |
| Video Project 3 (23) | 92% -> 95% | 87% -> 96% | 70% -> 74% |
| Veo 2nd half (11) | 85% -> 92% | 45% -> 73% | 18% -> 27% |
| Youth clip (4) | 74% -> 94% | 0% -> 75% | 0% -> 50% |
| All 66 links | | 48% -> 64% | 35% -> 44% |

No identity switches (two different identities on one person) with either detector.

## The whole Veo match with the footage switch on Single camera (2026-11-14)

Match `20261114-043617-f7d431` (runs/5333c76af787e77b/matches): the same periods, settings, calibration keyframes and
kits as `20261110-164334-cb8ea1` (ball model only), so the difference is the player detector. 3 h 36 min with 3
workers (segments 1,232 s on average against 1,023 s: about 20% slower, more people to track); 0 errors. From what the
page plays (assembly views, intel), Nov 10 -> new:

| | Nov 10 | New |
|---|---|---|
| Players on the pitch per frame | 12.6 | 15.0 |
| ... with a confirmed identity | 36.2% (4.6 a frame) | 41.3% (6.2 a frame) |
| Identity pieces: median length / longer than 5 min | 24.6 s / 2 | 27.6 s / 5 |
| Identity pieces in all (more people tracked) | 565 | 714 |
| Ball seen / unknown | 61.6% / 21.0% | 65.7% / 16.6% |
| Goals found (truth 16:40, 69:25, 76:39, 78:29) | 16:51, 69:26, 76:46 | 16:51, 69:26, 76:37 |
| In play / possible stoppage | 45.8% / 24.2% | 49.9% / 18.9% |
| Possession v2 coverage / unknown share of live | .425 / 57.5% | .465 / 53.5% |

The by-eye truth of the second half (above) in this match: people found 52 -> 54 of 59, links kept on the same track
5 -> 8 of 11, same identity 1 -> 2, no switches.

**Kick-off rule (fullmatch/gamestate.py, VERSION 6).** With the new detector the first state found 1 goal, not 3: after
the goals at 16:40 and 69:25 the kick-off layouts were recognised but the "burst" (a sample of the visible players'
median speed at 2.6 m/s within 12 s) never came - with more of the slower players in view the median peaked at 2.1 and
1.9 m/s (on Nov 10 a single 6-player sample reached 4.0). A kick-off is now also taken when play resumes as the
module's restart rule says (the median speed over RESTART_S rising RESTART_RISE above the layout's, to KICK_STILL_MS at
least). Checked in memory on every full match with cached data (nothing written): the two goals come back on the new
match; Nov 5, Nov 6 and Nov 10 Veo and both CAN-ISL matches keep exactly their goals and kick-offs (CAN-ISL 4 of 4).
Tests: tests/test_intel_state.py KickOffBurst. The 78:29 goal is still missed: the picture is not placed on the pitch
from 79:26 to 80:45.

## Found on the way

On the dry-grass match the pipeline itself rejects 41 of the 102 marked players as **audience** ("foot beyond the grass
edge (stands)"): its grass-edge test does not recognise dry, faded grass as grass. That, not the detector, is now the
largest loss on that venue (the new detector finds 78% of the people; 57% reach the run's output). Fixing it touches every
run, so it must leave green-grass (broadcast) results byte-identical.

## Limits

The truth is small (16 frames, 280 people, 66 links); the markers left many look-alike teammates unlinked, so the
identity check covers the clearer cases. A few marks are uncertain (in the youth clip a small figure at the far
touchline that may be off the field and a blurred player of unclear team; overlapping players in the Veo goal mouths).
The val split measures agreement with the pseudo-labels only. No full match
has been run with the new detector. La Liga shows slightly more track breaks with it.
