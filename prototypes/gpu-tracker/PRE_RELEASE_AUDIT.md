# PitchIQ — Pre-Release Audit & Development Roadmap

*Audit date: 24 November 2026. Code state: branch `ball-tracker` at `9cce009` plus the uncommitted working tree of that day. Application audited: the local GPU app in `prototypes/gpu-tracker` (server, pipeline, full-match mode, Analytics, Coaching report).*

## About this audit

**What was examined.** The two fully analysed matches that are on this computer, end to end:

| | Professional match | Amateur match |
|---|---|---|
| Match | Barcelona v Real Madrid (La Liga), RMA won 2-1 | Youth match (U14 settings), white team B won 4-0 |
| Saved analysis | `runs/eb089e931cd2d6b4/matches/20261123-024638-ca3fa4` | `runs/5333c76af787e77b/matches/20261122-224809-a666a8` |
| Video | 100.1 min, 1920x1080, 25 fps, H.264 | 110.1 min, 1920x1080, 29.97 fps, H.264 |
| Processing | "broadcast" footage, 34 segments, 3.07 h | "single camera" footage, 30 segments, 3.89 h |
| Real goals (video clock) | 40:58 (RMA), 63:09 (BAR), 89:29 (RMA) | 16:41, 69:25, 76:38 (penalty), 78:29 (all B) |

**How.** Ten investigations ran in parallel, each on its own slice:

- tracking and identity;
- calibration and 2D;
- ball, events and possession;
- analytics;
- the coaching engine;
- the coaching report against the footage, once for each match;
- reliability, packaging and licensing;
- a walk through every screen in a view-only copy of the app;
- outside research.

They read the code, recomputed numbers from the saved results with the app's own functions, and rendered video frames and **looked at them** before making any claim about the picture. The most serious claims were then checked again against the evidence images: label pooling, the referee carrying player labels, invented 2D positions, and ball-path switches. All four held.

Nothing in `runs/`, `uploads/` or the code was changed, no GPU jobs were run, and no match was re-processed. The scripts and every image cited here are in `prototypes/gpu-tracker/audit-evidence-2026-11-24/`. That folder ignores itself in Git and holds broadcast frames and images of youth players, so do not publish it.

Evidence paths in the issue entries are relative to that folder:
- `audit/cvp/table.md` is `audit-evidence-2026-11-24/cvp/table.md`.
- `img/...` in tracking entries is `trk/img/...`.
- Script names such as `dups.py` or `jumps.py` are in the folder of the investigation that cited them: `trk/`, `cal/`, `bal/`, `ana/`, `coa/`, `cvp/`, `cva/`, `rel/`.

`parts/` and `assemble.py` rebuild this document.

**Times.** All times are video times (mm:ss). On BAR-RMA the scoreboard reads video − 0:16 in the first half and video − 2:36 in the second.

**What this audit cannot tell you — read this first.**
1. **The target camera was never tested.** Neither recording comes from a stationary tactical camera, so every accuracy statement here is about moving-camera footage. Both cameras stand in one place and turn:
   - BAR-RMA pans −35° to +31° and zooms 1.87x from 27.7 m up.
   - The Veo video is Veo's virtual follow-cam, panning −83° to +57° and zooming 2.12x from 5 m up.
   - Not one of the 307,367 frames shows all four corners of the pitch.
2. **There is almost no ground truth.** The only position truth is six hand-clicked keyframes on the amateur match. Identity, event, possession and coaching judgements were made by eye on samples, by one reviewer. That is not a coach panel.
3. **Two numbers are optimistic.** The ball models were trained on parts of both matches, and the coaching thresholds were tuned on the amateur match. Both flatter the results.
4. **Licensing remarks are not legal advice.** They state what the licences say and what must be decided.

**Tags used in this document.**

| Tag | Meaning |
|---|---|
| **Confirmed defect** | Reproduced, measured, or seen on the footage |
| **Suspected issue** | From code reading or indirect evidence, not reproduced |
| **Missing feature** | Something a release needs that does not exist |
| **Future enhancement** | Useful later, should not delay the release |
| **P0** | Release blocker |
| **P1** | Must fix before release |
| **P2** | Important |
| **P3** | Optional |

All proposed accuracy targets are proposals for PitchIQ, not established industry standards.

---

## 1. Executive Summary — Current release readiness

**Verdict: PitchIQ is not ready for a commercial release, and it is not yet a fixed-camera product.**

The pipeline runs a whole match end to end without failing: 100% of frames calibrated, all 7 goals found with the right team, zero segment retries. Many of its parts are well engineered, and its design is honest about uncertainty. But three kinds of problem stand between it and paying customers.

**1. It has never been built or tested for the camera it is meant for.**
- Calibration fits four camera parameters five times a second and carries the view by optical flow. That is machinery for a camera that moves.
- There is no fixed-camera mode, no lens-distortion model, no way to enter the pitch size, and no fixed-camera footage to validate on (XC-01, CAL-02, CAL-03, CAL-04, VAL-01).
- A fixed camera would remove several problems found here and make others harder: smaller far-side players, smaller balls, wide-angle lens bending. Only real fixed-camera footage can show which.

**2. The foundation layers make errors that a coach sees within minutes.** Each of them flows into the analytics and the coaching report.
- **Player labels are not people.** A label is a "place" chained across 6–17 people (pro) or 20–34 (amateur). This includes, at times, the referee, opponents and spectators.
  - The same label is drawn on two players at once in 24% (pro) and 32% (amateur) of all frames.
  - The referee wears player labels for at least 330 s on BAR-RMA.
  - The amateur keepers are labelled for only 18 s and 170 s of the match.
  - See TRK-01 to TRK-05.
- **The ball path jumps to other objects about twice a minute on BAR-RMA.** These are spare balls, boots and warm-up balls: 214 away-and-back excursions (BAL-01).
  - An airborne ball is projected up to 22 m off (BAL-02).
- **Restarts are mostly missed.**
  - Throw-ins: 5 detected in the whole pro match, 3 in the amateur match.
  - Corners: at most 3 of 9 typed on BAR-RMA, none on the amateur match.
  - The live/dead timeline errs both ways: a substitution counts as "in play", while 165 s of open play counts as a "possible stoppage" (BAL-03/04/05, CVP-10).
- **Goal times are 5–9 s late on 4 of 7 goals.** So those goal breakdowns analyse the celebrations rather than the build-up (BAL-07).

**3. The coaching report is not yet trustworthy.**
- Of the featured moments — the ones the report puts first — 12 of 24 are correct or plausible on BAR-RMA and 8 of 20 are fully correct on the amateur match.
- Of the featured *improvements*, the points a coach would act on, only 1 of 12 (pro, plus 5 plausible) and 2 of 8 (amateur) are confirmed correct. The main cause is ball and possession inference, not the camera (CVP-03, CVA-04).
- A team that lost 0-4 is rated 94–100, "Excellent", in every category (COA-03).
- Both teams get near-identical summaries and drills (COA-07, COA-09).
- No shots, chances, saves or set pieces are recognised. In sampled windows, 10 of 15 meaningful pro actions were missing from the report (COA-18).

**Beyond accuracy, the release itself is blocked:**
- the detector, framework and tracker are AGPL-3.0 (REL-01);
- the shipped models were trained partly on La Liga broadcast footage with no documented rights (REL-02);
- there is no installer, and a fresh install silently runs without the fine-tuned models (REL-06, REL-07);
- about two weeks of core work is uncommitted, in a public repository (REL-16).

**The size of the list.**

| Total issues | P0 | P1 | P2 | P3 | Phases |
|---|---|---|---|---|---|
| 165 (each traceable to evidence) | 17 | 70 | 52 | 26 | 9 (section 12) |

Many items are small. Sections 12.2 and 12.3 list the quick wins and the order that unblocks the most.

### Readiness by area

| Area | Today | Main blockers |
|---|---|---|
| Fixed-camera support | **Not started** | XC-01, CAL-02, CAL-03, CAL-04, VAL-01 |
| Pitch calibration (moving cameras) | **Good** on these recordings; its confidence is not honest | CAL-05, CAL-06 |
| Player detection | **Good** on pro (every visible on-pitch player boxed in the frames counted); amateur recall 84% on held-out frames | AGPL (REL-01); far-side recall on fixed views unmeasured |
| Player identity | **Not usable as "players"** | TRK-01, TRK-02, TRK-07 |
| Teams, keepers, officials | **Pro mostly fine; amateur poor** | TRK-03, TRK-04, TRK-05, TRK-15 |
| Ball | **Pro coverage good (86% observed in play); amateur 68%**; object switching; no height | BAL-01, BAL-02, BAL-08 |
| Match events | **Goals found 7/7**, but timing late; restarts poor; live/dead unreliable | BAL-03 to BAL-07, CVP-10 |
| Possession | **Accurate where it names a team (pro)**; amateur coverage low and biased | BAL-10, ANA-11, ANA-13 |
| 2D replay | **Sync good** (1–25 ms); draws invented positions by default | CAL-11, TRK-02 |
| Analytics | **Arithmetic mostly right; inputs not** (mixed people, noisy distance, contradictions with Coaching) | ANA-01, ANA-03, ANA-10 |
| Coaching report | **Not trustworthy yet** | CVP-03, BAL-07, COA-03, COA-18 |
| User interface | **Solid core**, many visible defects | TRK-02, UIX-02, UIX-03, UIX-08 |
| Reliability and processing | **Robust bookkeeping**; no watchdog, no installer, 22–23 GB RAM peaks | REL-07, REL-10, REL-31, REL-09 |
| Legal, licensing, IP | **Blocked** | REL-01, REL-02, REL-16, REL-30 |

### If you do only ten things next

1. **Commit and protect the work, and decide the licensing route.**
   - Put the code in a private repository and tag it (REL-16).
   - Decide between buying an Ultralytics licence and replacing the detector and tracker (REL-01).
   - Register training-data provenance (REL-02).
   - Take the broadcast clip off the public demo (REL-30).
2. **Write down the supported camera setups (XC-01).** Then record 3–5 fixed-camera matches with measured pitches and rights (VAL-01), and label them (VAL-02). Nothing else can be accepted objectively without this.
3. **Ship the cheap, visible fixes now:**
   - one label per player per frame (TRK-02);
   - goal times from the line crossing (BAL-07);
   - hide the numeric ratings and thin-evidence grades (COA-03, COA-26);
   - stop drawing invented positions (CAL-11);
   - no internal ids in coach text (UIX-03);
   - remove the broken old report (UIX-08).
4. **Build the fixed-camera mode** (CAL-02 to CAL-04, CAL-13, CAL-16). Calibrate once with lens and pitch size, check for drift, and let the user confirm the calibration before a 3-hour job.
5. **Make identity honest.**
   - Stitch tracks rather than identities across segments (TRK-07).
   - Add a line-up input (TRK-11).
   - Present unproven labels as positions, not people (TRK-01, ANA-01).
   - Make the "Same player?" review work (UIX-02).
6. **Fix the ball path's object switching and add an airborne flag** (BAL-01, BAL-02).
7. **Rebuild the live/dead timeline and restart typing** from where the ball crossed a line (BAL-03, BAL-04, BAL-05, CVP-10).
8. **Make the coaching event-first.**
   - Add shots, chances and set pieces (COA-18).
   - Use one goal model (COA-02).
   - Derive outcomes from the tracked ball, not the possession estimate (CVP-03, CVA-04).
   - Feature only moments with proven consequences (CVP-06).
9. **Have coaches validate the output** (VAL-03). Ship only the moment kinds whose measured precision meets the target.
10. **Package the product.**
    - An installer, models shipped and verified, and viewing without a GPU (REL-06, REL-07, REL-08).
    - A watchdog and keep-awake (REL-10).
    - Single-instance protection (REL-31).
    - Storage deletion (REL-17).

---

## 2. Current Strengths — systems to preserve

These parts work, were checked, and should be kept through the changes this roadmap proposes.

**Design principles worth defending**

- **Honesty about uncertainty, built in.**
  - Local tracks are separate from global identities.
  - "Unknown" is preferred to a guess: BALL UNKNOWN, possession "neither", "insufficient" instead of a guessed formation.
  - Analytics never use estimated positions (only observed, confirmed, MEDIUM-or-better, unclipped samples; `soccer/analytics.py:17-22`).
  - The ball is interpolated over at most 1 s and held at a player for at most 5 s. Gaps of 2–5 s stay 84–90% unknown, and gaps over 5 s stay 95–97% unknown.
  - Every identity link records its kind, confidence and conflicts, so corrections re-solve without re-tracking.
- **Coaching text that states its limits.** For example "shows where players went, not why" and "the contact can't be seen", plus a "Not assessed" list. It names no scorer or assist, and keeps decisions separate from outcomes.

**Pitch calibration on these (moving) cameras**

- Every owned frame is calibrated in both matches, with no keyframes needed on BAR-RMA.
- On the clean-paint score the fits reach a median of .71 (BAR-RMA) and .72 (amateur).
- Fits sit on the painted lines in every sampled frame checked: start, middle and end of both halves, extreme pans and kick-offs.
- Segment cuts agree to 0.02–0.03 m (median).
- The amateur kick-off spot is within about 0.2–0.5 m of the ball at rest. Corner balls land 1.2–1.4 m from the corner.
- Attacking directions are right in both halves of both matches, and the kick-off cross-checks agree 3/3 and 6/6.
- The camera-place model (fixed place, four free parameters) is the same idea as the published BroadTrack approach. The GPU-free calibration tools — paint caches, segment simulator, `score_run.py` — should become product features (CAL-14).

**Detection and pro-match tracking**

- On BAR-RMA every visible on-pitch player was boxed at the frames counted (01:00, 40:55, 73:20), and officials are ignored correctly.
- The amateur-fine-tuned detector raised found players from 57% to 84% on held-out amateur frames.
- Overlap stitching works when identities exist: a median 17 of about 21 people per boundary on BAR-RMA.
- BAR-RMA's GK-A is one consistent keeper across 32 crops.
- The shirt-number reader was 31 right and 0 wrong on the Veo match. It needs an exclusivity check (TRK-09).

**Ball and events**

- **BallNet** is a multi-frame, motion-compensated heatmap network written as the project's own PyTorch code, with no AGPL dependency. This matches current research (WASB, TrackNet) and gets simpler on a fixed camera.
- **Goals:** 7 of 7 found with the right team, using kick-off logic.
- **Restart typing where it fires:** corners 3/3 and goal kicks 5/5 on BAR-RMA.
- **Coach event corrections** exist: confirm, retype, move, remove, add, set state.

**Possession**

- The possession v2 model publishes its coverage.
- Where it names a team on BAR-RMA, 15 of 17 sampled frames agree and none contradict.
- The possession dashboard is well structured: periods including stoppage time, thirds, field tilt, spells.

**2D replay**

- The 2D board follows the video within 1–25 ms on these files.
- Halftime is handled cleanly: the ends swap and the break shows "Halftime · not analysed".
- The display stabilizer cuts impossible steps (over 10 m/s) from 2.33% to 0.01% (pro) and from 16.15% to 0.24% (amateur), while staying close to the raw positions.

**Analytics**

- The whole-match dataset is continuous and fast: samples load in 0.7–0.9 s, a player report in 0.07–0.13 s.
- The 80%-area heatmap fixed the "whole pitch is hot" problem.
- Formation by phase comes with a confidence and a runner-up.

**Coaching**

- The ball-first action layer (`soccer/moments/actions.py`) is the right foundation.
- Every moment carries an evidence record: window, key frame, annotation tier.
- The goal-review correction workflow persists across rebuilds. It is the model for the rest of the report (COA-19).
- Suggestions state their physical constraints.
- Builds are deterministic and cached by code and inputs (a level change takes about 15 s).
- The writing check exists.
- The goal-review replay (layer 2) was right in shape on 3 of 4 amateur goals.
- The moment player opens 4 s early, pauses on the key frame, and ANALYZE GOAL auto-pauses on each key moment.

**Full-match infrastructure and security basics**

- Manifests are written atomically (fsync, Windows retries).
- Artifacts are compressed and verified by read-back (10.8x smaller).
- Resume works after a restart, and 16 fake-worker fault-injection tests exist.
- Recent full matches had 0 retries, and the suite has 3,060 tests.
- The server binds to loopback with Host-header (DNS-rebinding), Origin and content-type checks.
- There is no telemetry, the page uses no CDN, and downloaded models are pinned by checksum.
- The PDF writer uses base-14 fonts, so no fonts need licensing.

---

## 3. Critical Problems — release blockers (P0)

The 17 P0 issues fall into three groups. The full entries are in section 11.

### 3.1 The product cannot be shipped legally or practically

- **REL-01 — AGPL-3.0 detector, framework and tracker.**
  - Covers Ultralytics 8.3.203, the `football-yolov8x.pt` checkpoint, the `players.pt` fine-tune of it, and Ultralytics' BoT-SORT (`soccer/local.py:27-28`).
  - Either buy an Enterprise licence and get written terms from the checkpoint's author, or replace them with permissively licensed models and a tracker.
- **REL-02 — Model training data without documented rights.**
  - `ballnet_broadcast.pt` was trained on BAR-RMA and BAR-FEY broadcast frames, and `players.pt` on recordings of amateur players.
  - `BALL_TRACKING.md:45-46` wrongly says "trained only on the user's own footage".
- **REL-16 — About two weeks of core work uncommitted, in a public repo.**
  - 65 modified files (+9,533 lines) and 106 untracked entries since 2026-11-09.
  - The repository is a public fork with no licence file.
- **REL-07 — No installer.** OSNet loads from the parent web app, data is written next to the code, the console must stay open, and the environment is 7.9 GB.
- **REL-06 — Fresh installs silently degrade.**
  - Fresh installs lack `players.pt` and both BallNet models, and fall back silently to weaker paths.
  - PARSeq weights download at runtime.

Not P0, but act now: **REL-30** — the public demo site hosts a La Liga broadcast clip and identifiable amateur players.

### 3.2 Not built or tested for the target camera

- **XC-01 — No defined camera support matrix.** The pipeline is moving-camera machinery. Decide what is supported at launch.
- **VAL-01 / VAL-02 — Nothing to measure against.**
  - No fixed-camera footage, no ground truth, no automatic scorer.
  - Every acceptance criterion in this document depends on these two.
- **CAL-02 — No fixed-camera calibration mode.** It should calibrate once, share the result across segments, detect drift, and drop the per-frame refitting.
- **CAL-03 — No lens-distortion model.** The amateur run's estimate is stuck at the edge of its search range (k = 0.6). Wide fixed lenses bend lines, and the line search needs straight lines.
- **CAL-04 — The pitch is always 105x68 m.** Every metre-based number — distance, width, line height, heatmap cells, coaching thresholds — scales with this assumption. Youth pitches are 25–50% smaller.

### 3.3 Visible correctness failures a coach meets in the first minutes

- **TRK-02 — The same label is drawn on two players at once.**
  - This happens in 36,433 of 149,634 frames (pro) and 50,395 of 157,733 (amateur).
  - The page's relabelling creates it: the saved views have only 16 and 147 such frames.
- **TRK-01 / ANA-01 — Player labels pool several people.**
  - Places are chained by low-confidence estimates (median link confidence about .3 on the amateur) and by 2,399 adopted anonymous tracks.
  - The A-02 crops show at least three different Real Madrid players and the referee. Amateur B-01 includes blue-kit opponents.
  - Every per-player heatmap, average, trail and "Player N" reference inherits this.
- **BAL-07 — Goal times 5–9 s late on 4 of 7 goals.**
  - The goal breakdowns of BAR-RMA goals 2 and 3 describe the celebrations.
  - BAR's equaliser is reported as "a 29 m strike from outside the box"; it was a scramble in the box.
- **COA-03 — Ratings saturate.**
  - 23 of 27 ratings are 85 or more.
  - The team that lost 0-4 averages 97.8.
  - The chosen level moves a rating by up to 78 points.
- **CVP-03 — Featured coaching moments rest on wrong inference.**
  - Possession is inverted, intercepted passes are counted as "not played", and pressure is ignored.
  - About a third of featured improvements are wrong, and the featuring step picks errors more often than a random sample does.

---

## 4. Professional Match Findings (BAR-RMA)

### 4.1 What the recording is

- **Camera.** A broadcast-style main camera with a score overlay, placed high in the main stand: 27.7 m up at (55.9, 111.6) m.
  - It pans −34.6° to +26.3° (1st–99th percentile) and zooms 1.87x, with a 31–55° field of view.
  - It shows a median 56% of the pitch, never all four corners, and less than half the pitch in 24.7% of frames.
  - It pans faster than 1°/s for 32% of seconds.
- **Processing.**
  - Processed as "broadcast" footage with `models/ballnet_broadcast.pt` and the default detector, with `debug: true` set.
  - 34 segments, 3.07 h (1.84x the match length), peak RAM 23.3 GB, peak GPU memory 7.31 GB.
- **What does not carry over.** This camera is not representative of a fixed tactical camera:
  - The high mount gives small position uncertainty: a median 0.2–0.4 m against 1.0–1.3 m at the far side of the 5 m amateur camera.
  - The pan/zoom drives the per-segment "small scene" switching (CAL-09).
  - Players are 40–140 px tall, which suits shirt-number reading poorly (only 4 fragments read) but suits detection well.

### 4.2 What worked

| Area | Result |
|---|---|
| Calibration | 100% of owned frames calibrated, 5,986/5,986 seconds fitted on clean paint (median .71) |
| Directions | Attacking directions and both halves correct |
| Detection | Every visible on-pitch player boxed at sampled frames |
| Goalkeeper A | One consistent keeper |
| Goals | 3/3 found with the right team |
| Corners and goal kicks | Typed correctly where detected |
| Possession | Accurate where named: 15/17 sampled frames agree, 0 contradicted |
| 2D sync | 1–25 ms |
| Coaching | The goal-review replay was "partly right" on all three goals, with time and place right on goal 2 |

### 4.3 What failed (selected; full evidence in section 11)

**Identity**
- Places are chains of 6–17 holders (TRK-01).
- "A-02" shows a dark-haired defender (00:15–26:33), a light-haired long-haired player (57:00, 64:12), the referee (73:31.7) and others (`trk/img/crops_rma_A-02.jpg`). The audit re-checked this image directly.
- The referee carries player labels:
  - A-07 07:01–09:09;
  - A-02 62:27–63:00, then A-08 63:01–64:40, right through the 63:09 goal;
  - A-02 again 72:33–73:51.
  - At least 330 s in total (TRK-03).
- Same label shown twice in 24.3% of frames (TRK-02).
- About 1 in 5 player boxes is unlabelled, because anonymous adoption only runs on the single-camera path (TRK-16).
- Two simultaneous players carry the same "confirmed" shirt number (#4, #15 and others; TRK-09).
- 19 of 20 labels cross halftime on low-confidence guesses (TRK-10).

**Ball**
- 214 away-and-back excursions (146 s of them in play) onto warm-up balls, boots and still balls at the goal line, e.g. 70:39.36, 26:51.16, 92:18.16 (BAL-01).
- This produced a false throw-in at 46:41.0 (a ball among photographers).

**Events**

| Event type | Result |
|---|---|
| Throw-ins | 5 detected in 100 minutes; 105 out-of-line spells, of which only 38 have a restart within 40 s (BAL-03) |
| Corners | At most 3 of 9 typed; the corner before Barça's goal (63:01) was missed (BAL-04) |
| Goal kick at 15:12 | Rejected by a "≤ 4 players in the box" rule that conflicts with Law 16 |
| In play | 72.6% of the match (BAL-05); the substitution at 87:24–87:36 counted as in play |
| Open play | 165 s of open play (56:25–59:11) is a "possible stoppage", with no coaching moments (CVP-10) |
| Substitutions | All 3 events false; the real one (board up at 87:28) missed (BAL-06) |
| Goal times | 63:18 and 89:37, against 63:09 and 89:29 (BAL-07) |

**Analytics**
- Distance observed is a median 138–148 m/min against 108–121 when smoothed, an inflation of about 1.2–1.26x (ANA-03).
- Analytics and Coaching disagree:
  - RMA back line 32.5 m vs 25.9 m;
  - Barça 4-3-3 vs "3-4-3 33%";
  - possession 34% / 33% / 32% / 17% for the same team on different screens (ANA-10).
- 119 of 158 changes of possession are "uncertain" but counted as facts (ANA-11).
- Real starters are hidden from the player list, e.g. A-P008, RMA's left-back for 81% of the first half (ANA-02).

**Coaching**

| Measure | Result |
|---|---|
| Featured moments | 7 correct, 5 plausible, 7 partly, 5 wrong (of 24) |
| Featured improvements | 1 correct, 5 plausible, 3 partly, 3 wrong |
| Causes of the 8 wrong moments | 6 ball/possession inference, 1 value gate, 1 pressure on the passer ignored; none from players out of view |
| Goal breakdowns | 2 of 3 wrong (post-goal); they contradict the goal review in the same card (COA-02) |
| Ratings | 13 of 16 at 84 or above; Barça pressing & cover 95 "Excellent" on 2.4% coverage while its first training topic is "Pressing without cover" |
| Summaries | Identical for both teams (COA-07) |
| Missed actions | 10 of 15 meaningful actions in four sampled windows absent, incl. the Barça chance at 80:05–80:12 and Madrid counters at 57:15 and 58:05 |
| Names | "Player 50" and "Player 27" in the text |

### 4.4 Generalization

- **Carries over to fixed cameras:** the identity architecture, the ball decoder's switching, restart typing, the live/dead logic, goal timing, the analytics definitions and the coaching inference. They do not depend on camera motion.
- **Specific to this recording:** the per-segment small-scene switching, coverage-driven formation fragmentation (ANA-16) and camera-view selection bias (ANA-23). These come from the pan and zoom.
- **Optimistic, not representative:** the high mount (better positions, larger players) and in-sample ball-model training (BAL-09).

---

## 5. Amateur Match Findings (Veo)

### 5.1 What the recording is

- **Camera.** Veo's exported follow-cam: a virtual camera cut from a stitched panorama.
  - The fixed place is (52.4, 71.5) m: 5 m up and 3.5 m behind the near touchline.
  - It pans −72.9° to +54.0° and zooms 2.12x, with a 42–78° field of view.
  - It shows a median 33% of the pitch, less than half the pitch in 89% of frames, and never all four corners.
  - It pans faster than 5°/s for 11.7% of seconds.
  - Veo's downloads are follow-cam only (RES), so the raw panorama, which would be close to the target camera, was not available.
- **The match.**
  - Youth match, set up as U14 / level 3 / 11v11; 1080p at 29.97 fps; 110.1 min, including a 12-minute halftime in the recording.
  - Dry, faded turf pitch marked for several sizes (red lines of other pitches).
  - White team B against a darker blue team A; a yellow-kit keeper.
- **Processing.**
  - Processed as "single camera" footage (amateur-fine-tuned detector `players.pt` and `ballnet.pt`).
  - 30 segments, 3.89 h (2.12x the match length), peak RAM 21.7 GB, peak GPU memory 14.12 GB.
- **Relevance to the target.** This is the closer of the two to the target market (a low, wide view of an amateur venue), but it is still a moving view.

### 5.2 What worked

- **Calibration:**
  - 100% of owned frames calibrated (clean-paint median .72).
  - Directions correct in both halves.
  - Kick-off spots within 0.2–0.5 m of the ball.
  - Red lines of other pitches correctly ignored.
- **Goals:** 4/4 found with the right team, including recognising the penalty.
- **Goal review:** the goal-review replay was right in shape on 3 of 4 goals.
- **Detection:** the fine-tuned detector made a visible difference over the broadcast checkpoint (57% → 84% recall on held-out amateur frames).
- **Coaching wording:** the tone suits U14 / level 3 (CVA).

### 5.3 What failed (selected)

**Identity**
- Places are chains of 20–34 holders, built from 502 estimated links (median confidence about .24) and 2,399 adopted anonymous tracks (TRK-01).
- Segment stitching accepts a median of only 2 of 19 people per boundary, so 472 of 627 identity fragments begin at a segment start (TRK-07).
- 14.4% of the links inside labels are physically impossible (e.g. A-06 moves 23.8 m in 0.2 s at 67:49.5; TRK-06).
- Same label twice in 31.9% of frames (TRK-02).

**Teams, keepers and officials**
- Keepers labelled 18 s (A) and 170 s (B) for the whole match.
- The yellow keeper is shown as an official at 06:22 and 99:10 (TRK-04).
- Spectators beyond the far touchline carry team labels at 76:36 and 99:10 (TRK-05).
- A white player is shown as "A-01" at 16:38 (TRK-15).

**Calibration**
- Confidence stays HIGH while the near touchline is 1–4 m off (65:54–66:25; CAL-05, CAL-06).
- The near touchline is off by about 1 m in views along it (CAL-07).
- Segment starts wait up to 22.8 s for a calibration (76:32, 79:26.5, 88:08.5), and the penalty at 76:38 falls inside one of them (CAL-08).
- The lens estimate saturates at k = 0.6 (CAL-03).
- The pitch size could not be learned from six keyframes (CAL-04).
- Position uncertainty at the far side is 1.0–1.3 m (CAL-15/16).

**Ball**
- 68% observed and 12% unknown during play, with 9 blind spells of 10–30 s (longest 27.3 s) (BAL-08).
- A ball in the air at 65:26.89 is placed 22 m off (BAL-02).
- 116 excursions to other objects, e.g. a boot at 88:05 and spare balls by the subs' tent (BAL-01).

**Events and possession**

| Area | Result |
|---|---|
| Corners | 0 of 4 recognised (BAL-04) |
| Goal kicks | Credited to both teams at 73:55/74:03, with the ball at the same goal |
| Possible stoppage | 17.4% of the match; covers goal 1's live attack (16:08–16:48) and two spells of sustained B pressure in A's box (CVP-10) |
| Possession named | Only 46% of live time; 16% in the coaching report |
| Possession share | 64.8–67% for the team that lost 0-4. When B attacked, the estimate named a team on only 5–23% of samples, almost always A (BAL-10) |

**Analytics**
- Distance is inflated about 1.5–1.8x (a median 157–172 m/min drawn against 86–104 smoothed); p99 speed is 13.2 m/s (ANA-03).
- Team-shape averages come from about 12 s of data (ANA-09).
- No 9v9 or 7v7 support (ANA-06).
- Team A's keeper is missing from the player list (ANA-02).

**Coaching**

| Measure | Result |
|---|---|
| Featured moments | 8 correct, 7 partly, 3 wrong, 2 can't tell (of 20) |
| Featured improvements | 2 of 8 correct |
| "Lost it with a team-mate free" | 0 of 5 right (CVA-04) |
| Goal breakdowns | Fully right on 0 of 4 goals (BAL-07) |
| Penalty story | Wrong foul time, wrong restart team, line-up time used as the kick time (COA-12) |
| Ratings | 94–100 "Excellent" for the 0-4 loser, whose defending is "not rated" |
| Drills | Every drill is a 9v9 drill for an 11v11 team (COA-09) |
| Names | "Player 117", "B-185", "A-?" (UIX-03) |
| Suggested position | The one checked would have freed the attacker the defender was marking (CVA-18) |
| Unrecognised | A set piece with a six-yard-box scramble, three box entries by B and the losing team's rare box entries |

### 5.4 Generalization

- **Directly relevant to fixed amateur cameras:**
  - the low camera height (far-side uncertainty of about 1 m);
  - airborne-ball projection (worse for low poles);
  - multi-line pitches;
  - non-standard pitch sizes;
  - spectators close to the touchline;
  - keeper and official kit confusion;
  - small far-side players.
- **Would ease with a fixed full-pitch view:**
  - partial coverage (34% median);
  - zoomed close-ups (82:10–82:28 shows 1–3 players and no ball);
  - most team-shape gating problems.
- **Optimistic:** BallNet trained on the first half of this match; coaching thresholds tuned on it (BAL-09, COA-24).

---

## 6. Tracking and 2D Replay Audit

### 6.1 How it works today, and where it breaks

The pipeline chains these stages:

1. Detection (YOLOv8x, two passes).
2. Field filter.
3. Local BoT-SORT tracks.
4. A per-segment identity manager, using OSNet appearance, kits and roles.
5. 180-s segments processed independently and stitched at 3-s overlaps.
6. Match-level "persons" solved with estimated joins.
7. "One player per place" display slots.

The 2D view comes from a per-frame homography fitted from the camera's known place, smoothed by a display-only stabilizer.

Main weaknesses, in order of impact:

1. **Labels are positions masquerading as people.**
   - The places solver joins fragments by low-confidence estimates and adopts anonymous tracks with no physical reach check.
   - The result fills slots but mixes humans, and the page's relabelling then shows one label on two players (TRK-01, TRK-02, TRK-06).
   - **Fix direction:** keep two separate concepts.
     - *Positions/slots*, which are useful, honest and good for team analytics.
     - *Proven players*: spans joined by track continuity, overlap stitching, confirmed numbers or coach confirmation.
   - Show per-player analytics only for proven spans; show the rest as position analytics.
2. **Segment resets destroy continuity.** On the amateur match only 2 of 19 people stitch across a boundary, because stitching needs named identities on both sides. Both runs see identical detections in the 3-s overlap, so stitch at track level (TRK-07). On a fixed camera, carrying tracker state or running long segments removes most boundaries.
3. **Roles and kits.**
   - Keepers and officials are confused on the amateur match.
   - The referee inherits a player's track on the pro match.
   - **Fix:** a setup step confirming five kit classes (two teams, two keepers, officials) from swatches, a spatial keeper prior, and within-fragment identity-change detection (TRK-03, TRK-04, TRK-15).
4. **Off-pitch people.** Spectators beyond the far touchline get team labels (TRK-05). A fixed camera allows a static spectator-zone mask and a size prior per pitch position.
5. **No line-up.** The solver has no squad, no shirt-number constraint and no substitution times (TRK-11). The same input feeds names, analytics and coaching.

### 6.2 Calibration and the 2D view

- **Moving cameras:** the camera-place model is accurate on these recordings, but its confidence is not.
  - It reports HIGH on 98–100% of frames.
  - Its rank correlation with an independent paint score is 0.41 (pro) and −0.03 (amateur).
  - Wrong stretches of 1–4 m therefore flow into analytics and coaching at full weight (CAL-05, CAL-06, CAL-18).
- **Fixed cameras need a different mode** (CAL-02):
  1. Solve once, from all visible markings, with a lens model and the real pitch size (CAL-03, CAL-04).
  2. Let the user confirm it on a preview (CAL-13).
  3. Register against a reference background every few seconds and recalibrate only when the camera moves.
  4. Store it per venue.
  5. Report drift and paint quality per match (CAL-14).

  The automatic search currently assumes many varied views and a near-level horizon (CAL-20), so a fixed corner or tilted mount may refuse.
- **The 2D board invents positions by default.** It draws "estimated" markers — 4% (pro) and 17% (amateur) of drawn markers, lasting up to 12 s — and half of them sit inside the camera's view where the video shows nobody (CAL-11). Turn estimates off by default and never draw one inside the visible area.
- **Two paths for one player.** Analytics read raw positions while the board draws the stabilized ones, so a player's path differs between tabs and distances are inflated (ANA-03). Use one smoothed path.
- **Sync** is good on constant-frame-rate files (1–25 ms). Variable-frame-rate and edit-listed files are not normalized, and the overlay is driven by `requestAnimationFrame` with a floor lookup (CAL-17, REL-18).
- **Ball height.** The ball has no height, so 2D ball positions of lofted balls are wrong by metres to tens of metres (BAL-02).

### 6.3 What a fixed camera changes

| Problem | With a fixed full-pitch camera |
|---|---|
| Per-frame calibration, drift between fits, segment-start gaps (CAL-02, CAL-06, CAL-08, CAL-18) | **Removed**: one calibration with drift detection |
| Partial coverage, view-selection bias, formation fragmentation (ANA-09, ANA-16, ANA-23) | **Largely removed**: everyone in view |
| Identity breaks at re-entry into the view | **Reduced**: players rarely leave the view |
| Spare balls, logos, flags, painted spots (BAL-01, TRK-19) | **Easier**: static masks from a background model |
| Spectator zones (TRK-05) | **Easier**: fixed masks |
| Far-side player size, ball size, shirt numbers (TRK-09, BAL-08) | **Harder**: everything is small at the far side, and a resolution requirement is needed (CAL-16) |
| Lens distortion (CAL-03) | **New**: wide lenses bend lines |
| Identity across crossings and occlusions (TRK-01) | **Unchanged**: needs the identity work |
| Ball height (BAL-02) | **Unchanged**, and worse for low mounts |
| All event, possession and coaching logic | **Unchanged**: none of it depends on the camera |

### 6.4 Recommended order

1. Quick fixes:
   - one label per player per frame (TRK-02);
   - adoption reach veto (TRK-06);
   - estimates off by default (CAL-11);
   - one constant profile per match (CAL-09).
2. Fixed-camera mode: CAL-04, then CAL-03, CAL-02, CAL-13, CAL-16, CAL-14.
3. Confidence honesty: CAL-05, CAL-18.
4. Licensed detector and tracker with small-player recall measured by distance band (REL-01), then track-level stitching (TRK-07).
5. Line-up and kit confirmation: TRK-11, TRK-04, TRK-03.
6. Identity architecture: proven players vs positions (TRK-01), identity correction that works (UIX-02, TRK-14), visible confidence (TRK-13).
7. Measure against VAL-02 truth at each step.

---

## 7. Analytics Audit

### 7.1 Verdict per metric

| Metric | Calculated correctly? | Reliable on these matches? | Useful to a coach? | Decision |
|---|---|---|---|---|
| Player heatmap (by half) | Arithmetic yes | No: labels mix people (ANA-01) | Yes | Show per position slot or per proven player |
| Player average position | Yes | No (ANA-01); follow-cam bias on the amateur (ANA-23) | Yes | Same as heatmap |
| Team average map | Yes | No: 16–18 markers per team (ANA-02) | Yes | One marker per slot per half |
| Movement trail | Yes | No (ANA-01) | Low | Secondary view |
| Distance observed | **No**: inflated 1.2–1.8x (ANA-03) | No | Yes | Hide until smoothed and GPS-validated |
| Coverage % / reliable time | **Wrong denominator** (ANA-04) | Understated by 8–27% | Yes | Fix |
| Zones / thirds | Yes | Pro yes; amateur biased | Yes | Keep, with a coverage mask (ANA-20) |
| Halftime change | Yes | Pro yes; amateur low coverage; labels cross halftime on guesses (TRK-10) | Yes | Gate on proven links |
| Possession share and estimate | Consistent | Pro accurate where named; amateur biased; unvalidated (BAL-10, ANA-13) | Yes | One headline, with coverage; hide below ~50% coverage |
| Possession by period, territory, field tilt | Yes | Pro solid; amateur rough | Yes | Keep, with coverage |
| Turnovers by third | Counts uncertain changes as facts (ANA-11) | No: 119/158 uncertain | Yes | Count confident changes only |
| Spells / sequences | Two definitions disagree (ANA-14) | — | Medium | Unify |
| Width / depth | Yes | Pro 38% of the match measured; amateur 0.2% | Yes | Gate by time; split by phase (ANA-09, ANA-17) |
| Defensive line | Plausible (RMA 31.5 m, BAR 46.5 m) | Pro 62% measured | Yes | Split by phase; drop the trend line |
| Formation over time | Sound | Fragmented: 45–56 periods per half (ANA-16) | Low | Secondary view |
| Formation with / without the ball | Sound | Pro plausible (no truth); amateur rough; contradicts Coaching (ANA-10) | High | Primary view; one shared engine |
| Minutes played, substitutions | — | — | High | Missing (ANA-21, needs TRK-11) |
| Transitions | — | — | High | Missing (ANA-25) |
| Sprints, top speed | — | p99 speeds are noise (9.3–13.2 m/s) | Medium | Future (ANA-26), after GPS validation |

### 7.2 Cross-cutting problems

- **Inputs, not formulas, are the problem.** The arithmetic is mostly right, but it runs on mixed identities, noisy positions and an over-generous "in play" mask.
- **One quantity, two answers.** Analytics and Coaching compute width, line height, formation and possession separately, and disagree on every one (ANA-10). Build one metrics service that both tabs call, with one coverage gate.
- **Youth formats and venues are unsupported.**
  - 11-a-side is hard-coded, with formation templates only for 10 and 9 outfield players (ANA-06).
  - The pitch is always 105x68 m (CAL-04).
  - The coach's line-up and formation settings are ignored in a full match (ANA-07).
- **Shown with more certainty than they have.** The "Solid estimate" badge, turnover counts and seconds-based averages (ANA-09, ANA-11, ANA-13).

### 7.3 Essential vs. optional for release

- **Essential:**
  - possession share with coverage;
  - formation with and without the ball;
  - width, depth and defensive line by phase;
  - territory and field tilt;
  - heatmap and average position per position slot (and per proven player where the line-up and identity allow);
  - minutes played from the line-up;
  - one shared definition per metric, with coverage beside every number;
  - CSV export.
- **Optional, after validation:**
  - distance and speed (only after GPS/LPS validation);
  - transitions (regains within 5 and 10 s);
  - pressing intensity;
  - pitch control and expected-threat style valuation;
  - sprints.

  The research warns that even professional optical systems are off by more than 40% on high-speed distance, and that broadcast-based providers range from −21.8% to +24.3% on total distance (RES §10). Physical metrics should not ship unvalidated.

### 7.4 Fixed-camera note

With a fixed full-pitch view, team-level metrics (width, depth, line, compactness, formation, territory) become far more reliable, because all 20 outfield players are in view instead of 34–58% of the pitch. Spatial accuracy then depends on calibration accuracy at the far side (CAL-15) and on pitch size (CAL-04).

---

## 8. Coaching Intelligence Audit

### 8.1 What the video checks found

The checks covered every featured moment, a random sample of other moments, every goal analysis, and four 2-minute windows per match stepped at 1 frame per second.

| | BAR-RMA (adult, level 7) | Amateur (U14, level 3) |
|---|---|---|
| Featured moments checked | 24: 7 correct, 5 plausible, 7 partly, 5 wrong | 20: 8 correct, 7 partly, 3 wrong, 2 can't tell |
| Featured improvements | 12: 1 correct, 5 plausible, 3 partly, 3 wrong | 8: 2 correct, 2 partly, 2 wrong, 2 can't tell |
| Random other moments | 24: 11 correct, 2 plausible, 5 partly, 3 wrong, 3 can't tell | 21: 9 correct, 5 partly, 6 wrong, 1 can't tell |
| Coach value of featured items | 13 useful, 4 trivial, 7 misleading | Strengths (12): 2 important, 4 useful, 1 minor, 4 trivial, 1 misleading. Improvements (8): 3 useful, 3 misleading, 1 debatable, 1 can't tell |
| Goal breakdown layer | 2 of 3 wrong (post-goal) | 0 of 4 fully right; penalty wrong |
| Goal review replay layer | Partly right on 3 of 3 | Right in shape on 3 of 4 |
| Meaningful actions in sampled windows | 15 found; 3 in report (not featured), 1 partial, 10 missing | Most of B's sustained pressure, a set piece with a scramble and both teams' box entries missing |
| Cause of wrong calls | 6 of 8 ball/possession inference; none from players out of view | All 9 from logic (outcome inference, thresholds, suggestion rule) |

The earlier internal check (Nov 23) found 10 of 12 team-A featured moments "consistent". Denser, clean-frame checking here finds 5 of 12 correct or plausible. The difference is the method: earlier checks looked at the key frame, while these followed the ball through the consequence.

### 8.2 Root causes, ranked by impact

1. **Outcome inference trusts the possession estimate instead of the tracked ball.**
   - "Won", "kept", "lost with a team-mate free" and "pass not played" are frequently backwards.
   - The featuring step selects these errors: the random sample was more accurate than the featured set (CVP-03, CVA-04, CVP-12).
   - **Fix:** derive every outcome from the tracked ball and the nearest player over 3–5 s, require the ball to be seen at the key instant, and keep one match-level event list that both teams' reports derive from.
2. **The goal layer is mistimed and duplicated.**
   - Goal times are late (BAL-07).
   - Two goal engines contradict each other inside one card (COA-02).
   - The penalty story is wrong (COA-12).
   - **Fix:** use one goal model built on the review sequence engine, timed from the line crossing.
3. **The live/dead timeline drops the most important play.** Crowded attacking spells near a box are classed as possible stoppages and never reviewed (CVP-10). This also biases possession and leaves the loser's defending "not rated".
4. **There is no chance, shot or set-piece layer.** The events a coach cares most about are absent (COA-18, BAL-13). Dead ball is 30–38% of the match and is not assessed at all.
5. **The ratings have no reference and no consequence.** They are the share of situations passing lenient thresholds. The level setting swings them by up to 78 points. Goals do not change them. They saturate at 85–100 and contradict the moments (COA-03, COA-04, COA-05, COA-26).
6. **Selection and wording are template-driven.**
   - At most 2 moments per kind, with summaries built from the most common kinds, so every team "did best at pressing together to win the ball back" (COA-07).
   - The value gate passes 146 of 149 candidates (CVP-06).
   - "In space" is claimed with a defender 1–2 m away (CVP-07).
   - Role names are wrong (CVP-08).
7. **Training advice is thin.**
   - 14 drills; 5 used across four reports; one drill used 15 times.
   - 9v9 drills given to an 11v11 team.
   - Topics rest on single unverified moments (COA-08, COA-09, CVP-15).
8. **Identity flows into the prose.** "Player 117", "A-P240" and "A-?s0t260" appear in coach-facing text (UIX-03).

### 8.3 Would a knowledgeable coach use it on Monday?

**Today:**
- **Usable with care:**
  - the goal-review replays (layer 2), with their key moments and auto-pause;
  - a minority of correct moment clips;
  - the possession dashboard on the pro match.
- **Not usable:**
  - the ratings;
  - the summaries;
  - the training plan;
  - the featured improvements (about two thirds are wrong or only partly right).
- **Missing entirely:** a coach would also miss chances created and conceded, set pieces, and a per-player page.

**What a coach expects from an automated tool on fixed-camera footage** (consistent with the commercial products surveyed in RES §13, which keep a human in the loop):
- reliable event logging: goals, shots, set pieces, turnovers;
- clips of each;
- simple team-shape facts;
- a short list of high-confidence, well-chosen moments they can confirm or reject before sharing.

PitchIQ's ambition of automatic tactical diagnosis goes beyond that. It needs the validation protocol in section 13 before it can be marketed.

### 8.4 Recommended coaching architecture changes

1. **Event-first.** Build one match event list: goals, shots, chances, set pieces with outcomes, turnovers with location and consequence, pressing sequences. Attach moments to events, ranked by consequence.
2. **Evidence gates per claim.**
   - The ball is seen at the key instant.
   - Possession is settled.
   - The players the claim depends on are in view (and, on partial views, the lane or line region too).
   - Otherwise the claim is not made.
3. **One goal model, timed from the line crossing.**
4. **Ratings replaced by rates per 10 live minutes against the opponent,** with coverage, until a calibrated rating validated by coaches exists.
5. **Coach confirm/reject on every moment,** persisted across rebuilds (COA-19); rejected items never reach the export.
6. **Training from the costliest recurring problems** (goals, then chances, then patterns), with a drill library filtered by age, format and objective.
7. **Ship only moment kinds that meet a measured precision target** on held-out fixed-camera matches judged by coaches (VAL-03).

---

## 9. Performance and Reliability

### 9.1 Measured resource profile

Measured on this PC: RTX 5080 16 GB, 16 threads, 31 GB RAM.

| | BAR-RMA | Amateur |
|---|---|---|
| Wall time (3 workers) | 3.07 h (1.84x match length) | 3.89 h (2.12x) |
| Stages | Calibration discovery 212 s; tracking 10,134 s; assembly 708 s | Discovery 159 s; tracking 13,104 s; assembly 752 s |
| Aggregate speed | 15.24 fps | 12.42 fps |
| Time per segment | 633–1,026 s | 1,050–1,659 s |
| Peak system RAM | 23.3 GB (an earlier BAR-RMA run used all 31 GB) | 21.7 GB |
| Peak GPU memory (all processes) | 7.31 GB | 14.12 GB |
| CPU peak | 99.5% of 16 threads | 99.5% |
| Bottleneck | Main-thread tracking ~135 ms/frame (OSNet embeddings on the CPU) | same |
| Match folder | 835 MB (views about 355 MB) | 753 MB |
| Video copy in `uploads/` | 1.6 GiB | 3.6 GiB |
| First open after "complete" | Possession v2 61–72 s, key moments 10–33 s per team, team shape 1–9 s (identity evidence about 7 min of GPU if missing) | same |
| Page payload | 9.6–11.7 MiB compressed (about 102 MiB JSON) per 3-minute segment; 1.1–1.7 s per segment switch; browser heap peak 1.35 GB | same |

**Implications.**
- **Hardware.** A top-end desktop GPU needs about twice the match length. Mainstream customer hardware (12 GB GPU, 16 GB RAM, 6–8 cores) is unmeasured.
  - The worker VRAM constant (1.5 GB) under-states the measured footprint.
  - Peak RAM exceeds 16 GB.
  - A hardware matrix and published minimum specs are a release requirement (REL-09).
  - A fixed-camera mode should cut CPU time by dropping per-frame camera estimation (CAL-02). Profile it first.
- **Footage formats.** Only 1080p H.264 at 25–30 fps has been processed. Fixed tactical cameras typically record 4K and/or 50–60 fps; phones record VFR and H.265.
  - The pixel constants are not resolution-relative.
  - Nothing checks codec, VFR or playability (REL-18).
  - A 60 fps match at today's speed would need about 5.9 h of tracking (extrapolated).

### 9.2 Reliability: strengths and gaps

**Strengths:**
- atomic, checksummed artifacts;
- resume after a restart;
- worker supervision with out-of-memory handling;
- 16 fault-injection tests;
- 0 retries on both full matches.

**Gaps that can lose time or data:**

| Gap | Issue |
|---|---|
| No hang watchdog; the PC can sleep during a 3–4 h run | REL-10 |
| A second launch marks the running match "stopped" and can put two schedulers on one manifest | REL-31 |
| Workers retired under memory pressure are never re-added | REL-12 |
| The ETA never learns the machine's speed (the throughput file is never written) | REL-11 |
| Caches are keyed partly by hand-bumped VERSION constants, with no app version or model hash in results | REL-13, REL-14 |
| Re-processing discards the coach's corrections | REL-21 |
| Disk-full is not monitored after start | REL-22 |
| Errors are shown as raw exception text, with no log file or diagnostics bundle | REL-23 |
| One global "open video" is shared by all tabs | REL-20 |

**Product gaps:**

| Gap | Issue |
|---|---|
| No installer | REL-07 |
| Results cannot be viewed without CUDA | REL-08 |
| Storage only grows: no delete; every video is copied | REL-17 |
| Dependencies not reproducible: no lock file; a junction to another environment based on a developer tool's Python | REL-05 |
| No CI and no accuracy gate | REL-15 |

**Cloud plan.** The later cloud move (memory: no TensorRT engines, no machine-specific caches) is compatible with every recommendation here. A hosted service additionally needs the REL-34 architecture: auth, tenancy, a job queue, stateless routes.

---

## 10. Missing Release Features

Essential capabilities that do not exist yet, grouped by the customer journey. Each links to its issue.

1. **Install and run.**
   - A signed installer with the models included and verified (REL-06, REL-07).
   - Viewing without a GPU (REL-08).
   - Single instance (REL-31).
   - Keep-awake and watchdog (REL-10).
   - An update channel for the app and models (XC-04).
   - Published hardware requirements (REL-09).
2. **Record and import.**
   - A recording guide for fixed tactical cameras, plus an automatic import check: camera stillness, pitch coverage, far-side player height, resolution, fps, codec and VFR (CAL-16, REL-18).
   - Split-file matches (REL-19).
3. **Set up a match** (XC-02): a guided wizard covering:
   - venue: saved pitch size, lens and calibration (CAL-04, CAL-03);
   - a calibration preview to accept (CAL-13);
   - team names and colours;
   - kit swatches for both teams, both keepers and the officials (TRK-04);
   - line-ups and substitutes (TRK-11);
   - periods detected and confirmed (BAL-14);
   - an ETA for this computer.
4. **Fixed-camera processing mode** (CAL-02) with a per-match quality report (CAL-14).
5. **Trustworthy identity tools.**
   - Tag a player once and propagate.
   - Working "Same player?" questions.
   - Visible verified-vs-estimated state (TRK-13, TRK-14, UIX-02).
6. **Events coaches expect:** shots, saves, chances, set pieces with outcomes (BAL-13, COA-18); the match clock instead of the video clock (UIX-17).
7. **Coaching workflow.**
   - Confirm/reject every moment.
   - Per-player pages.
   - An export of the real report as PDF and HTML (COA-10, COA-19).
8. **Analytics.** One shared metrics service (ANA-10), youth formats (ANA-06), minutes played (ANA-21), coverage masks (ANA-20), CSV and PNG export (REL-25).
9. **Data management.**
   - Delete or rename matches and videos.
   - Retention defaults.
   - Reference originals instead of copying (REL-17).
   - Corrections that survive re-processing (REL-21).
10. **Trust and legal.**
    - EULA, privacy notice and consent guidance for youth footage (XC-03).
    - A cleared licence inventory and third-party notices (REL-01 to REL-04, REL-26).
    - A diagnostics bundle for support (REL-23).

## 11. Master Issue List

Each issue below can be handed to Claude Code on its own ("work on CAL-04"). IDs keep the prefix of the investigation that found them; where two investigations found the same problem, one ID carries it and the other is listed in the merge table at the end of this section. Types: **Confirmed defect** (reproduced, measured or seen on the footage), **Suspected issue** (code reading or indirect evidence, not reproduced), **Missing feature**, **Future enhancement**. Priorities: **P0** release blocker, **P1** must fix before release, **P2** important, **P3** optional. Phases refer to section 12. Proposed acceptance thresholds are proposals for PitchIQ, not industry standards.

**165 issues** — P0: 17 · P1: 70 · P2: 52 · P3: 26. By type — confirmed defects: 115 · suspected issues: 16 · missing features: 30 · future enhancements: 4.

### 11.1 Index (sorted by priority, then phase)

| ID | Issue | Type | Priority | Difficulty | Phase |
|---|---|---|---|---|---|
| [REL-01](#rel-01) | AGPL-3.0 detector, framework and tracker block a closed-source commercial release | Confirmed defect | P0 | High | 0 |
| [REL-02](#rel-02) | Shipped models trained on footage with undocumented rights; the docs contradict the data | Confirmed defect | P0 | Medium–High | 0 |
| [REL-16](#rel-16) | About two weeks of core work is uncommitted, in a public repository | Confirmed defect | P0 | Low | 0 |
| [VAL-01](#val-01) | No fixed-camera evaluation footage: nothing measured so far says how PitchIQ performs on the target camera | Missing feature | P0 | Medium | 0 |
| [VAL-02](#val-02) | No ground truth or automatic scorer for the release metrics | Missing feature | P0 | High | 0 |
| [XC-01](#xc-01) | The product's supported camera setups are not defined, and the pipeline is built for moving cameras | Missing feature | P0 | Low (decision) / High (consequences) | 0 |
| [CAL-02](#cal-02) | No fixed-camera calibration mode (and no fixed-camera fast path) | Missing feature | P0 | High | 1 |
| [CAL-03](#cal-03) | Lens distortion is not modelled: only measured, and the measurement saturates | Confirmed defect | P0 | High | 1 |
| [CAL-04](#cal-04) | The pitch is always assumed to be 105x68 m, with no way to enter its real size or format | Confirmed defect | P0 | Medium | 1 |
| [TRK-01](#trk-01) | A player label is a "place" chained across many different people | Confirmed defect | P0 | Research-heavy | 2 |
| [TRK-02](#trk-02) | The same label is drawn on two players at the same time | Confirmed defect | P0 | Low–Medium | 2 |
| [BAL-07](#bal-07) | Goal times are 5-9 s late on 4 of 7 goals, so goal breakdowns describe play after the goal | Confirmed defect | P0 | Low–Medium | 3 |
| [ANA-01](#ana-01) | Per-player analytics are shown as one player's although labels pool several people | Confirmed defect | P0 | Medium (display) / High (identity) | 4 |
| [COA-03](#coa-03) | The 0-100 ratings saturate and do not separate good from poor play | Confirmed defect | P0 | Research-heavy (hiding: Low) | 5 |
| [CVP-03](#cvp-03) | Ball, possession and pass inference errors produce wrong featured coaching moments (both matches) | Confirmed defect | P0 | High | 5 |
| [REL-06](#rel-06) | A fresh install lacks the default models, and runs fall back silently | Confirmed defect | P0 | Medium | 6 |
| [REL-07](#rel-07) | No installer or desktop packaging | Missing feature | P0 | High | 6 |
| [BAL-09](#bal-09) | Ball-model quality on the audit matches is partly in-sample | Confirmed defect | P1 | Medium | 0 |
| [CAL-15](#cal-15) | Position accuracy is unvalidated beyond a few user clicks | Missing feature | P1 | Medium | 0 |
| [COA-24](#coa-24) | Coaching thresholds were tuned on the evaluation matches; nothing held out | Confirmed defect | P1 | High | 0 |
| [REL-03](#rel-03) | Third-party weights and tuning data with unverified terms | Suspected issue | P1 | Medium | 0 |
| [REL-04](#rel-04) | An unused dependency would ship a GPL-3.0 FFmpeg binary | Confirmed defect | P1 | Low | 0 |
| [REL-15](#rel-15) | No CI and no automated accuracy gate | Missing feature | P1 | Medium | 0 |
| [REL-30](#rel-30) | The public demo hosts broadcast and amateur footage | Confirmed defect | P1 | Low | 0 |
| [CAL-05](#cal-05) | Calibration confidence does not reflect actual error (HIGH while visibly wrong) | Confirmed defect | P1 | Medium | 1 |
| [CAL-06](#cal-06) | Residual wrong-calibration stretches in both matches (keep as a regression set) | Confirmed defect | P1 | Medium | 1 |
| [CAL-11](#cal-11) | The 2D board draws estimated (invented) positions by default, often where the video shows nobody | Confirmed defect | P1 | Low | 1 |
| [CAL-13](#cal-13) | No calibration check step in the full-match workflow | Missing feature | P1 | Medium | 1 |
| [CAL-16](#cal-16) | No recording requirements or import checks for the camera setup | Missing feature | P1 | Low | 1 |
| [CAL-20](#cal-20) | Automatic calibration assumes a moving stadium-style camera | Suspected issue | P1 | Medium | 1 |
| [REL-18](#rel-18) | Video compatibility is untested beyond 1080p H.264 at 25-30 fps | Suspected issue | P1 | High | 1 |
| [CAL-09](#cal-09) | The "small scene" rules switch on per segment, including on the professional match | Confirmed defect | P1 | Medium | 2 |
| [TRK-03](#trk-03) | The referee carries a player's label for minutes (BAR-RMA) | Confirmed defect | P1 | Medium | 2 |
| [TRK-04](#trk-04) | Goalkeepers are almost never identified on the amateur match | Confirmed defect | P1 | Medium | 2 |
| [TRK-05](#trk-05) | Spectators and bench people beyond the far touchline get team labels (amateur) | Confirmed defect | P1 | Medium | 2 |
| [TRK-06](#trk-06) | Adopted anonymous tracks make physically impossible label jumps | Confirmed defect | P1 | Low | 2 |
| [TRK-07](#trk-07) | Identity stitching between the 3-minute segments fails when the previous run had no named identity | Confirmed defect | P1 | Medium | 2 |
| [TRK-10](#trk-10) | Every label crosses halftime on a low-confidence guess | Suspected issue | P1 | Low (gating) – Medium | 2 |
| [TRK-11](#trk-11) | No line-up / roster input (names, numbers, starters, substitutes) | Missing feature | P1 | Medium | 2 |
| [TRK-13](#trk-13) | Identity confidence is invisible to the user | Missing feature | P1 | Low | 2 |
| [UIX-02](#uix-02) | The "Same player?" identity review cannot be answered | Confirmed defect | P1 | Medium | 2 |
| [UIX-04](#uix-04) | One player has several names across the app | Confirmed defect | P1 | Medium | 2 |
| [BAL-01](#bal-01) | The shown ball path jumps to other objects (spare balls, boots, warm-up balls) during play | Confirmed defect | P1 | Medium | 3 |
| [BAL-02](#bal-02) | No ball height: an airborne ball is projected far off on the ground | Confirmed defect | P1 | Medium / Research-heavy | 3 |
| [BAL-03](#bal-03) | Throw-ins are almost never recognised | Confirmed defect | P1 | Medium–High | 3 |
| [BAL-04](#bal-04) | Corners and goal kicks are mostly missed or typed UNKNOWN_RESTART | Confirmed defect | P1 | Medium | 3 |
| [BAL-05](#bal-05) | Dead ball is labelled IN_PLAY whenever no dead-ball cue is seen | Confirmed defect | P1 | Medium | 3 |
| [BAL-08](#bal-08) | Amateur ball coverage is low, with long blind spells at the far goal | Confirmed defect | P1 | High | 3 |
| [BAL-10](#bal-10) | Possession is accurate where it names a team on the pro match, but amateur coverage is low and the amateur share is biased toward the losing team | Confirmed defect | P1 | Medium | 3 |
| [CVP-10](#cvp-10) | Live play (often attacking play near a box) is classed as POSSIBLE_STOPPAGE or OUT_OF_PLAY and excluded from coaching review | Confirmed defect | P1 | Medium | 3 |
| [ANA-02](#ana-02) | Real players missing from the player list; one player's match split across entries; cluttered team maps | Confirmed defect | P1 | Medium | 4 |
| [ANA-03](#ana-03) | "Distance observed" and speeds are inflated by unfiltered position noise | Confirmed defect | P1 | Medium | 4 |
| [ANA-06](#ana-06) | Team shape and formations assume 11-a-side | Confirmed defect | P1 | Medium | 4 |
| [ANA-10](#ana-10) | Analytics and Coaching compute the same quantities differently and contradict each other | Confirmed defect | P1 | Medium | 4 |
| [ANA-11](#ana-11) | Turnover counts are shown as facts although most are uncertain | Confirmed defect | P1 | Low (display) / Research-heavy (accuracy) | 4 |
| [UIX-10](#uix-10) | The team-shape board names the wrong goals in the second half | Confirmed defect | P1 | Low | 4 |
| [COA-02](#coa-02) | One goal card holds two goal engines that contradict each other | Confirmed defect | P1 | Medium | 5 |
| [COA-04](#coa-04) | The coaching level moves ratings by up to 78 points while the moments stay the same; age and format change nothing | Confirmed defect | P1 | Medium | 5 |
| [COA-05](#coa-05) | Ratings contradict the featured moments and training in the same report | Confirmed defect | P1 | Medium | 5 |
| [COA-06](#coa-06) | "Good attacking option" runs are claimed when the engine's own data says the pass was never on | Confirmed defect | P1 | Medium | 5 |
| [COA-07](#coa-07) | Reports are template-shaped and nearly identical for both teams and both matches | Confirmed defect | P1 | Medium | 5 |
| [COA-08](#coa-08) | Training priorities ignore the goals the team conceded or scored | Confirmed defect | P1 | Medium | 5 |
| [COA-09](#coa-09) | The drill library is too thin, and drills are reused for unrelated problems | Confirmed defect | P1 | Medium | 5 |
| [COA-10](#coa-10) | The main coaching report cannot be exported; "Export PDF" saves the older v2 report | Confirmed defect | P1 | Medium | 5 |
| [COA-14](#coa-14) | "Technical error" labels claim more than the data can show | Suspected issue | P1 | Medium | 5 |
| [COA-15](#coa-15) | "In space", "lane open" and "behind the defence" consider only the opponents that are seen | Suspected issue | P1 | Medium | 5 |
| [COA-18](#coa-18) | No analysis of shots, chances or set pieces | Missing feature | P1 | Medium | 5 |
| [COA-19](#coa-19) | Coaches cannot verify or correct key moments; no per-player pages | Missing feature | P1 | Medium | 5 |
| [COA-26](#coa-26) | Ratings stay "Excellent" on very thin evidence and lead the overview | Confirmed defect | P1 | Low | 5 |
| [CVA-04](#cva-04) | The "lost the ball with a team-mate free" detector (support_unused) usually has the outcome backwards | Confirmed defect | P1 | Medium | 5 |
| [CVP-04](#cvp-04) | Positive cards for the conceding team inside the goal sequence | Confirmed defect | P1 | Low | 5 |
| [CVP-05](#cvp-05) | The moment reliability badge does not predict correctness | Confirmed defect | P1 | Medium | 5 |
| [CVP-06](#cvp-06) | The value gate features trivial or no-threat moments | Confirmed defect | P1 | Low–Medium | 5 |
| [CVP-07](#cvp-07) | "In space", consequence and detail claims contradicted by the frames | Confirmed defect | P1 | Low | 5 |
| [CVP-08](#cvp-08) | Role names in the coaching text are wrong and inconsistent | Confirmed defect | P1 | Medium | 5 |
| [UIX-03](#uix-03) | Internal ids appear in coach-facing text | Confirmed defect | P1 | Low | 5 |
| [UIX-08](#uix-08) | "Previous report (team-shape checks)" fails with a raw schema error; Export PDF stays disabled | Confirmed defect | P1 | Low (hide) / Medium (fix) | 5 |
| [VAL-03](#val-03) | No coach validation of the coaching output | Missing feature | P1 | High | 5 |
| [REL-05](#rel-05) | Dependencies are not reproducible | Confirmed defect | P1 | Low–Medium | 6 |
| [REL-08](#rel-08) | The server will not start without CUDA, even to view finished results | Confirmed defect | P1 | Medium | 6 |
| [REL-10](#rel-10) | No hang watchdog, and the PC may sleep during 3-4 h runs | Confirmed defect | P1 | Low | 6 |
| [REL-13](#rel-13) | No single cache/version policy; no app version or model hash in results | Confirmed defect | P1 | Medium | 6 |
| [REL-17](#rel-17) | Storage only grows: no deletion, full video copies, no retention controls | Missing feature | P1 | Medium | 6 |
| [REL-31](#rel-31) | A second launch is not prevented and marks the running match stopped | Confirmed defect | P1 | Low | 6 |
| [XC-02](#xc-02) | No guided match and venue setup flow | Missing feature | P1 | Medium | 6 |
| [XC-03](#xc-03) | Privacy, consent and legal documents for a product that processes video of (often minor) players | Missing feature | P1 | Medium | 6 |
| [REL-09](#rel-09) | Hardware support is undefined; VRAM sizing under-estimates single-camera footage | Confirmed defect | P1 | Medium | 7 |
| [CAL-07](#cal-07) | Near touchline misplaced in views along it (low camera close to the touchline) | Confirmed defect | P2 | Medium | 1 |
| [CAL-08](#cal-08) | Every segment restarts its camera chain from nothing | Confirmed defect | P2 | Low | 1 |
| [CAL-14](#cal-14) | No per-match calibration quality report | Missing feature | P2 | Low | 1 |
| [CAL-18](#cal-18) | Carried and interpolated camera views are not checked against the camera model | Confirmed defect | P2 | Low | 1 |
| [CAL-19](#cal-19) | The marking model is one full-size white layout | Suspected issue | P2 | Medium | 1 |
| [TRK-09](#trk-09) | "Confirmed" shirt numbers contradict each other (BAR-RMA) | Confirmed defect | P2 | Medium | 2 |
| [TRK-12](#trk-12) | Slot labels look like shirt numbers but are not | Confirmed defect | P2 | Low | 2 |
| [TRK-14](#trk-14) | The correction workload is unrealistic for a coach | Confirmed defect | P2 | Medium | 2 |
| [TRK-15](#trk-15) | Team errors on individual tracks (amateur) | Confirmed defect | P2 | Medium | 2 |
| [TRK-16](#trk-16) | Broadcast-path matches leave about 1 in 5 player boxes unlabelled | Confirmed defect | P2 | Medium | 2 |
| [TRK-18](#trk-18) | The appearance model is a general pedestrian re-ID on the CPU | Future enhancement | P2 | Research-heavy | 2 |
| [BAL-06](#bal-06) | Substitution events are unreliable | Confirmed defect | P2 | Medium | 3 |
| [BAL-12](#bal-12) | Goals are inferred only from a following kick-off | Suspected issue | P2 | Medium | 3 |
| [BAL-13](#bal-13) | No shot, save, offside, foul or card events | Missing feature | P2 | Medium / Research-heavy (offside) | 3 |
| [BAL-14](#bal-14) | Periods, halftime and attacking direction depend on settings, not detection | Missing feature | P2 | Medium | 3 |
| [ANA-04](#ana-04) | Coverage and "reliable time" divide by time that is never analysed | Confirmed defect | P2 | Low | 4 |
| [ANA-07](#ana-07) | The coach's team-shape settings are ignored in a full match | Confirmed defect | P2 | Low | 4 |
| [ANA-09](#ana-09) | Width/depth averages are shown from seconds of data | Confirmed defect | P2 | Low | 4 |
| [ANA-13](#ana-13) | The possession estimate is unvalidated, labelled "solid", and shown beside a second headline number | Suspected issue | P2 | Medium (truth data research-heavy) | 4 |
| [ANA-17](#ana-17) | Width, depth and defensive line are not split by phase; "possession not available" is hard-coded | Confirmed defect | P2 | Medium | 4 |
| [ANA-20](#ana-20) | No camera-coverage mask on the maps | Missing feature | P2 | Low | 4 |
| [ANA-21](#ana-21) | No minutes played or substitutions per player | Missing feature | P2 | Medium | 4 |
| [UIX-14](#uix-14) | Team shape says "0 of 10 observed" during stoppages | Confirmed defect | P2 | Low | 4 |
| [UIX-24](#uix-24) | Attacking direction is shown as "set by you" when the coach never set it | Confirmed defect | P2 | Low | 4 |
| [COA-11](#coa-11) | Two coaching engines with different methods are both live | Confirmed defect | P2 | High | 5 |
| [COA-12](#coa-12) | The penalty's "play that won it" is placed at the wrong time | Confirmed defect | P2 | Medium | 5 |
| [COA-13](#coa-13) | One goal review gives opposite advice for the same action | Confirmed defect | P2 | Low | 5 |
| [COA-20](#coa-20) | Featured moments miss the decisive phase of the match | Confirmed defect | P2 | Low | 5 |
| [COA-23](#coa-23) | Metre and pixel thresholds ignore pitch size, format and camera | Suspected issue | P2 | Medium | 5 |
| [COA-25](#coa-25) | Context metrics coaches expect are missing from the report | Missing feature | P2 | Medium | 5 |
| [CVA-14](#cva-14) | Win/loss coaching moments are generated during dead balls | Confirmed defect | P2 | Low | 5 |
| [CVA-18](#cva-18) | Suggested positions are almost absent, and the one checked would free the attacker being marked | Confirmed defect | P2 | Medium | 5 |
| [CVP-12](#cvp-12) | One play becomes several cards, and the two teams' reports contradict each other | Confirmed defect | P2 | Medium | 5 |
| [CVP-15](#cvp-15) | Training topics rest on single, unverified moments | Confirmed defect | P2 | Medium | 5 |
| [CAL-17](#cal-17) | Video/2D sync uses the animation loop with a floor lookup; variable-frame-rate inputs are not normalized | Suspected issue | P2 | Low | 6 |
| [REL-11](#rel-11) | The ETA never learns this computer's speed | Confirmed defect | P2 | Low | 6 |
| [REL-12](#rel-12) | Workers retired under memory pressure are never re-added | Confirmed defect | P2 | Low | 6 |
| [REL-14](#rel-14) | A resumed match can mix code and model versions | Confirmed defect | P2 | Low | 6 |
| [REL-19](#rel-19) | A match must be one video file | Missing feature | P2 | Medium | 6 |
| [REL-20](#rel-20) | One global open video shared by all tabs | Suspected issue | P2 | Medium | 6 |
| [REL-21](#rel-21) | Re-processing discards the coach's corrections | Confirmed defect | P2 | Medium–High | 6 |
| [REL-23](#rel-23) | Raw exception errors; no server log file; no diagnostics export | Missing feature | P2 | Low–Medium | 6 |
| [REL-25](#rel-25) | Full matches cannot be exported except as the (older) coaching PDF | Missing feature | P2 | Medium | 6 |
| [REL-26](#rel-26) | Stale and incomplete documentation | Confirmed defect | P2 | Low | 6 |
| [REL-27](#rel-27) | Layers are built lazily after "complete"; one bad sample crashed a report | Confirmed defect | P2 | Low–Medium | 6 |
| [REL-28](#rel-28) | Heavy page payloads | Suspected issue | P2 | Medium | 6 |
| [UIX-13](#uix-13) | Debug text shows in the coach's view | Confirmed defect | P2 | Low | 6 |
| [UIX-17](#uix-17) | Times are shown on the video clock, not the match clock | Missing feature | P2 | Medium | 6 |
| [UIX-18](#uix-18) | The 2D board and diagrams are too small | Confirmed defect | P2 | Medium | 6 |
| [UIX-19](#uix-19) | Labels collide in key frames and goal replays | Confirmed defect | P2 | Low | 6 |
| [UIX-22](#uix-22) | Match setup asks for typed times and exposes engineering knobs | Confirmed defect | P2 | Low–Medium | 6 |
| [XC-04](#xc-04) | No update channel for app versions and models | Missing feature | P2 | Medium | 6 |
| [REL-35](#rel-35) | Personal paths committed in the public repository | Confirmed defect | P3 | Low | 0 |
| [TRK-19](#trk-19) | False "people" on painted lines; spectator clutter | Confirmed defect | P3 | Low | 2 |
| [BAL-15](#bal-15) | After amateur goal 1, a 101 s RESTART_PREPARATION includes apparent play | Suspected issue | P3 | Low | 3 |
| [BAL-16](#bal-16) | Kick-off event times are 1-2 s late | Confirmed defect | P3 | Low | 3 |
| [ANA-05](#ana-05) | "Samples excluded" on a player panel is a match-wide count | Confirmed defect | P3 | Low | 4 |
| [ANA-08](#ana-08) | "Observed + estimated" mode offered in a full match always fails | Confirmed defect | P3 | Low | 4 |
| [ANA-14](#ana-14) | "Possession sequences" and "possession spells" are near-duplicate counts that disagree | Confirmed defect | P3 | Low | 4 |
| [ANA-15](#ana-15) | One player listed in two roles | Confirmed defect | P3 | Low | 4 |
| [ANA-16](#ana-16) | The "Over time" formation strip is fragmented | Confirmed defect | P3 | Low | 4 |
| [ANA-23](#ana-23) | Camera-view selection bias in observed averages (follow-cam footage) | Suspected issue | P3 | Medium | 4 |
| [ANA-24](#ana-24) | Custom ranges in raw seconds; no half presets on Team shape | Confirmed defect | P3 | Low | 4 |
| [ANA-25](#ana-25) | No transitions analytics | Missing feature | P3 | Medium | 4 |
| [COA-21](#coa-21) | Rating examples come from the first minutes of the match | Confirmed defect | P3 | Low | 5 |
| [COA-27](#coa-27) | The key-moments timeline repeats the strength/improvement lists | Future enhancement | P3 | Low | 5 |
| [REL-22](#rel-22) | Disk-full and I/O failures are not monitored | Suspected issue | P3 | Low | 6 |
| [REL-24](#rel-24) | Models loaded without integrity checks, partly via pickle | Confirmed defect | P3 | Low | 6 |
| [REL-29](#rel-29) | Stopping a segment run replaces the shown result | Confirmed defect | P3 | Low | 6 |
| [REL-32](#rel-32) | Coarse pause and stop | Confirmed defect | P3 | Medium | 6 |
| [UIX-25](#uix-25) | Goal markers overlap; most score labels are hidden | Confirmed defect | P3 | Low | 6 |
| [UIX-26](#uix-26) | Redraws while paused; constant status polling | Confirmed defect | P3 | Low | 6 |
| [UIX-27](#uix-27) | Team shape says "appears here after a run" while it is computing | Confirmed defect | P3 | Low | 6 |
| [UIX-28](#uix-28) | The moment player jumps back at the end of a moment | Confirmed defect | P3 | Low | 6 |
| [UIX-29](#uix-29) | No skip over the halftime break | Missing feature | P3 | Low | 6 |
| [UIX-30](#uix-30) | Accessibility basics missing | Confirmed defect | P3 | Low | 6 |
| [ANA-26](#ana-26) | Physical metrics (sprints, top speed) | Future enhancement | P3 | Medium | 8 |
| [REL-34](#rel-34) | Not ready for hosted or multi-user use | Future enhancement | P3 | High | 8 |

### 11.2 Validation data and product scope (VAL, XC)

<a id="val-01"></a>
#### VAL-01 — No fixed-camera evaluation footage: nothing measured so far says how PitchIQ performs on the target camera
`Missing feature · P0 · Medium · Phase 0 · both · fixed cameras: yes — this is the gap itself` (merges CAL-01)
- **Location:** evaluation data; `tools/*_bench.py`, `tools/holdout.py`, `tools/*_eval.py`.
- **Evidence:** CAL measured both recordings from their per-frame camera fits: BAR-RMA pans -34.6° to +26.3° and zooms 1.87x from a place 27.7 m up (median 56% of the pitch in view); the Veo video pans -72.9° to +54.0° and zooms 2.12x from 5 m up (median 33% in view, under half the pitch in 89% of frames); all four corners are visible in 0 of 307,367 frames. The only position truth is the user's 6 amateur keyframes (one has a mislabelled point 14.55 m off at 4930.99 s). No GPS/LPS. The ball models trained on parts of both audit matches (BAL-09) and the coaching thresholds were tuned on the amateur match (COA-24). RES: no public dataset covers amateur venues filmed by fixed wide cameras; SoccerTrack v2 (fixed panoramic 4K, 10 full matches, positions/IDs/numbers/teams/roles/ball actions; data CC BY 4.0 per its project page — verify) is the closest public set; DFL Sportec open data (CC BY 4.0) has tracking + events without video.
- **Impact:** no accuracy, reliability or coaching-quality claim can be made for the camera the product is built for; every P0-P2 fix in this list lacks an objective acceptance test until this exists.
- **Recommended fix:** record and license a frozen evaluation library before tuning anything further: (1) three full matches from a fixed wide camera on a 6-10 m pole/stand at halfway at three venues (natural grass, multi-line turf, floodlit), 4K if possible; (2) one raw panoramic export plus the follow-cam of the same match; (3) a 9v9 and a 7v7 youth match on measured pitches; (4) one low tripod phone recording (1080p, VFR); (5) one session with GPS/LPS vests; (6) a deliberate camera-bump test; plus SoccerTrack v2 if its licence allows. Tape-measure each pitch and survey 10-20 marking points per venue. Get written consent/rights for every recording (REL-02). Split venues into development and held-out sets and never tune on the held-out ones.
- **Dependencies:** REL-02 (rights and consent).
- **Acceptance criteria:** >= 5 fixed-camera matches from >= 3 venues with measured pitches and documented rights, >= 2 venues marked held-out, stored outside the code repository with a manifest.

<a id="val-02"></a>
#### VAL-02 — No ground truth or automatic scorer for the release metrics
`Missing feature · P0 · High · Phase 0 · both · fixed cameras: yes`
- **Location:** `tools/` (manual benches), `tests/` (synthetic and unit tests only); REL-15 (no CI accuracy gate).
- **Evidence:** identity: the only by-eye truth is 180 pairs on the Veo match (49 same / 131 different); positions: 6 keyframes; ball: hand marks on short clips; events: none for either full match (the audit counted restarts by hand in sample windows); possession: none (BAL-10 judged 24 frames per match by eye); coaching: no coach-labelled moments (COA-24). Every fork had to build its own scripts (`audit/*/*.py`) to measure anything.
- **Impact:** regressions cannot be caught; improvements cannot be proven; release gates cannot be defined.
- **Recommended fix:** on the VAL-01 library label: feet positions and IDs every 2 s on 10 x 60 s clips per match (incl. cross-halftime and cross-boundary links), team/role/keeper/official per box on sampled frames, ball position and visibility (+ airborne) on sampled frames, a complete event log (restarts, goals, shots, substitutions, stoppages) for at least one half per match, possession per second on labelled windows. Turn the audit scripts (`audit/trk/dups.py`, `jumps.py`, `kit_check.py`; `audit/bal/excursions.py`; `audit/cal/motion.py`; `audit/ana/players.py`, `eligible.py`) and the existing benches into one GPU-free scorer that writes a per-release accuracy report (HOTA/IDF1, label purity, duplicate-label frames, impossible links, foot error by distance band, ball on-target/unknown/excursions, event precision/recall/timing, possession accuracy at coverage, distance vs GPS).
- **Dependencies:** VAL-01; REL-15 (CI gate).
- **Acceptance criteria:** one command produces the accuracy report for every evaluation match; it runs in CI on saved results and in a nightly GPU job on fresh runs; release targets are written next to each metric.

<a id="val-03"></a>
#### VAL-03 — No coach validation of the coaching output
`Missing feature · P1 · High · Phase 5 · both · fixed cameras: yes`
- **Location:** coaching engine (all of `soccer/moments/*`); COA-24.
- **Evidence:** thresholds were tuned on CAN-ISL and the amateur match with nothing held out (`COACHING_V5.md:268`); `performance.py` calls its constants "PitchIQ proposals, not validated"; the video checks in this audit (CVP, CVA) are one reviewer's judgement on two matches.
- **Impact:** coaching claims have no measured precision; level adaptation has never been read by a coach for levels other than 3 and 7.
- **Recommended fix:** the protocol in section 13 (two coaches list moments/goal causes/priorities/grades independently; two more rate every generated item blind; kappa before use; precision by moment kind with Wilson intervals; recall vs the coaches' lists; level suitability on the same match at 3 levels); feature only moment kinds whose held-out precision meets the agreed target. Seed the benchmark with this audit's judged items: `audit/cvp/table.md` (48 BAR-RMA moments), the CVA table, the goal items and the window action lists (merged CVP-16).
- **Dependencies:** VAL-01, COA-24.
- **Acceptance criteria:** a published validation table per release; only kinds meeting target are featured; others hidden or marked "for review".

<a id="xc-01"></a>
#### XC-01 — The product's supported camera setups are not defined, and the pipeline is built for moving cameras
`Missing feature (product decision) · P0 · Low (decision) / High (consequences) · Phase 0 · both · fixed cameras: yes`
- **Location:** `footage.py` (only `broadcast` and `singleCamera`, which only switch models — verified); `soccer/camera.py`, `camera_fit.py`, `registration.py`, `fullmatch/calibration.py` (moving-camera machinery); README.
- **Evidence:** the brief defines the target as a stationary tactical camera, but the whole calibration chain fits 4 camera parameters 5 times a second and carries views by optical flow (CAL-02); the only test footage pans and zooms (VAL-01); several thresholds are tuned per scene size per segment (CAL-09); Veo's downloadable output is the follow-cam, not the panorama (RES, Veo support docs).
- **Impact:** without a decision, effort is split between three camera types (broadcast, virtual follow-cam, fixed wide), each with different calibration, detection-scale and coverage behaviour; customers are not told what to record.
- **Recommended fix:** decide the launch matrix explicitly — recommended: (1) fixed wide single camera (primary, all features); (2) fixed panoramic rig exports where available (primary if licence/format allow); (3) moving footage (broadcast, follow-cam) as "best effort, limited analytics" or not supported at launch. Encode it as footage types with their own processing path (CAL-02), recording requirements (CAL-16) and feature gating (analytics that need full-pitch coverage hidden on partial views).
- **Dependencies:** none.
- **Acceptance criteria:** a written support matrix in the docs and the setup UI; each type maps to a processing profile and a validated accuracy table (VAL-02).

<a id="xc-02"></a>
#### XC-02 — No guided match and venue setup flow
`Missing feature · P1 · Medium · Phase 6 · both · fixed cameras: yes`
- **Location:** home setup (`home.py`, `home.js`), the Analyze dock (`index.html`), `match.js` plan screen.
- **Evidence:** setup asks for typed mm:ss periods with halftime unticked by default and exposes engineering knobs (UIX-22); pitch size cannot be entered (CAL-04); kits are chosen but goalkeeper and official kits are not confirmed (TRK-04); no line-up (TRK-11); no calibration check before a 3-4 h job (CAL-13); no recording-quality check (CAL-16); teams cannot be named (TRK-11).
- **Impact:** most of the accuracy problems in this audit are cheaper to prevent with 2-3 minutes of user input than to infer.
- **Recommended fix:** one wizard: (1) footage type and venue (saved venue reuses pitch size, lens and calibration for a fixed camera); (2) automatic import check (resolution, fps, codec, stillness, pitch coverage, far-side player height) with warnings; (3) calibration preview to accept/fix; (4) teams: names, colours, kit swatches for both teams, both keepers and officials; (5) line-ups and substitutes (optional, reusable squads); (6) periods proposed from detection, confirmed with "use current video time"; (7) start, with a time estimate for this computer.
- **Dependencies:** CAL-02, CAL-04, CAL-13, CAL-16, TRK-04, TRK-11, BAL-14, REL-11.
- **Acceptance criteria:** a first-time coach completes setup for a fixed-camera match in under 5 minutes in a usability test, and every value entered is used by the pipeline (no orphan settings like ANA-07).

<a id="xc-03"></a>
#### XC-03 — Privacy, consent and legal documents for a product that processes video of (often minor) players
`Missing feature · P1 · Medium · Phase 6 · both`
- **Location:** product/legal; data handling in `server.py`, `runs/`, `uploads/`; the public demo (REL-30).
- **Evidence:** the target market is amateur and youth football; the app builds per-player profiles (heatmaps, ratings, named "technical errors") from video of identifiable players; there is no EULA, privacy notice, retention policy or deletion feature (REL-17); the public demo already shows identifiable amateur players (REL-30); shipped models were trained on such footage without documented consent (REL-02). Local-only processing with no telemetry (REL strengths) is a good basis.
- **Impact:** clubs (and parents) need to know what is stored, where, for how long, and how to delete it; blaming named youth players for errors (COA-14) adds a safeguarding dimension.
- **Recommended fix (with counsel; not legal advice):** EULA and privacy notice; a club-facing consent template for recording; retention defaults and one-click deletion (REL-17); no player names stored unless entered by the club; a "do not name players in errors" option for youth levels; documented policy for any footage used to train models.
- **Dependencies:** REL-02, REL-17, COA-14.
- **Acceptance criteria:** documents reviewed by counsel; deletion verified; youth-level reports do not attribute technical errors to named players unless a coach confirms.

<a id="xc-04"></a>
#### XC-04 — No update channel for app versions and models
`Missing feature · P2 · Medium · Phase 6 · both`
- **Location:** packaging (REL-07); cache/version policy (REL-13); model distribution (REL-06).
- **Evidence:** models are copied by hand; caches rebuild silently on code changes; no app version exists in results.
- **Impact:** fixes cannot reach customers safely; old analyses can silently change or break after an update.
- **Recommended fix:** versioned releases with signed installers/patches, model packs with checksums, release notes that state which analyses will be rebuilt, and an opt-in "re-analyse with the new version" per match (keeping the old one until the new one completes).
- **Dependencies:** REL-07, REL-13, REL-06.
- **Acceptance criteria:** an upgrade test from release N to N+1 (REL validation plan item 5) passes with visible, resumable rebuilds.

### 11.3 Pitch calibration, camera model and 2D replay (CAL)

<a id="cal-02"></a>
#### CAL-02 — No fixed-camera calibration mode (and no fixed-camera fast path)
`Missing feature · P0 · High · Phase 1 · both · fixed cameras: yes — the target case` (merges REL-33)
- **Location:** `soccer/tracker.py:56-61` (camera-fit cadence) and `:718-774` (`_camera_fit` on every evidence tick); `soccer/camera.py` (optical-flow carry); `soccer/registration.py:137-201` (forward/backward chains); `fullmatch/calibration.py` (discovery); `footage.py` (the footage choice only selects models).
- **Evidence:** no fixed-camera handling anywhere in `soccer/`, `fullmatch/`, `pipeline.py`, `footage.py`. Per-frame camera views: BAR-RMA 80.2% blended between neighbouring fits, 19.8% straight from a fit; amateur 85.5% / 13.1% / 1.5% carried. Challenge searches cost 25-63 s per 180-s segment; each segment restarts its camera chain (CAL-08). REL: main-thread tracking ~135 ms/frame is the bottleneck and processing takes 1.84-2.12x the match length.
- **Impact:** wasted CPU for a fixed camera, and a risk: a challenge "win" or a drifting chain can move a correct fixed view (CAL-05/06 show both failure types); cannot exploit one calibration per match/venue, a fixed pitch mask, a background model for small players and the ball, constant metres-per-pixel.
- **Recommended fix:** a camera mode chosen in setup or detected from near-zero frame-to-frame motion. Fixed mode: (1) calibrate once from a few frames with a lens model (CAL-03), the real pitch size (CAL-04) and the user's confirmation (CAL-13); (2) every N seconds register the frame against a reference background (people masked) and recalibrate only on detected movement; (3) share the calibration with every segment; (4) store it per venue; (5) report drift as a quality metric; (6) skip per-frame motion estimation and refitting.
- **Dependencies:** CAL-03, CAL-04, CAL-13; validated with VAL-01 data.
- **Acceptance criteria:** on fixed-camera evaluation matches the camera view is identical across segments except at detected moves; a synthetic 0.5-2° bump is detected and recalibrated within 2 s; marking error stays on target for the whole match; CPU time per frame drops (measured before/after).

<a id="cal-03"></a>
#### CAL-03 — Lens distortion is not modelled: only measured, and the measurement saturates
`Confirmed defect · P0 (for fixed wide-angle cameras) · High · Phase 1 · both (untested) · fixed cameras: yes`
- **Location:** `soccer/camera_fit.py:13-14` ("no lens distortion"); `soccer/lens.py:1-11` ("It only measures"), `K_RANGE` (-0.6, 0.6) at :15; `pipeline.py:880` (summary only); `README.md:3795-3803`.
- **Evidence:** the camera model is a pure pinhole. The amateur run's lens value is k = 0.6 — the edge of the search range — in all sampled segments (s000 over 33 frames, s010 over 15, s020 over 81; gain .21-.26), so not a usable measurement. BAR-RMA records nothing in 3 of 4 sampled segments and -0.07 from one frame in s030 (`summary.pitch.registration.lens`).
- **Impact:** fixed full-pitch cameras need wide lenses (often 100-180°) or stitched panoramas, so straight lines bend; the automatic search needs straight lines (`camera_fit.detect_lines`) and may fail outright; positions near the image edges would be off by metres. Invisible on the two rectilinear test recordings.
- **Recommended fix:** calibrate a distortion model once per camera/venue together with the pose, from the markings (Brown-Conrady or the division model in `lens.py`, plus fisheye/cylindrical for panoramas); undistort foot and ball points (not whole frames) before the homography; camera-type profiles in setup.
- **Dependencies:** VAL-01, CAL-02.
- **Acceptance criteria:** on wide-lens footage the longest markings straight within 1 px RMS at 1080p after undistortion; marking error on target at image edges as well as centre; lens value stable within ±10% across a fixed camera's frames.

<a id="cal-04"></a>
#### CAL-04 — The pitch is always assumed to be 105x68 m, with no way to enter its real size or format
`Confirmed defect · P0 · Medium · Phase 1 · both · fixed cameras: yes` (merges ANA-18)
- **Location:** `soccer/field.py:46-72` (`PitchSize`, default "standard") and `:75-107` (one full-size marking layout); `soccer/calibration.py:109-133` (`learn_size`); `fullmatch/scheduler.py:410` (size only from user keyframes); `fullmatch/assemble.py:297-361` (`pitchSize`); `teamshape.js:737` (notes the 105x68 assumption); the coaching setup's own field size (`soccer/coaching/schema.py:195-200`, `coaching.js:300`), never used by calibration, the 2D board or analytics.
- **Evidence:** both matches record 105x68 "standard". The amateur had 6 keyframes, yet `learn_size` and `fit_keyframes` return nothing (`audit/cal/keyframe_check.py`); per-keyframe fit errors prefer none of 8 sizes tried (105x68 0.24-0.68 m; 100x64 0.09-1.19 m). The amateur venue is a turf pitch marked for several sizes (red lines of other pitches at 00:59.99 and 21:40.00).
- **Impact:** every metre-based number (distance, speed, width, depth, line height, "m from own goal", heatmap cells, coaching distance thresholds) is scaled to a pitch that may not exist; youth pitches can be 25-50% smaller; the fit uses the standard layout, so a wrong size distorts the calibration itself; two sources of truth can disagree silently.
- **Recommended fix:** pitch length and width as a required setup input with format templates (11v11, 9v9, 7v7, incl. box sizes), stored per venue; one value used by calibration, 2D, analytics and coaching; with a fixed camera seeing all four lines, also estimate the size and warn on > 3% disagreement.
- **Acceptance criteria:** an entered 90x55 m pitch bounds all positions and the drawn pitch and the coaching scale uses the same numbers; on a labelled small-pitch match the entered size meets the accuracy target and 105x68 fails it.

<a id="cal-05"></a>
#### CAL-05 — Calibration confidence does not reflect actual error (HIGH while visibly wrong)
`Confirmed defect · P1 · Medium · Phase 1 · both · fixed cameras: yes (incl. after a bump)`
- **Location:** `soccer/pitch_model.py:23-27` (HIGH = 0.7; carried confidence decays only 0.03/s), `:49-52`; `soccer/tracker.py:749-752` (a paint-refused fit only logs an event), `:767` (each fit anchors at observability ~0.98 whatever its quality); `camera_fit.py:62` (fit kept at paint precision .45 / recall .25); `registration.py:38` (forward/backward disagreement reduces confidence slowly, 8 m scale).
- **Evidence:** BAR-RMA HIGH on 100% of frames (confidence 0.942 even at the 1st percentile); amateur HIGH on 98.2%. Rank correlation with the independent paint score 0.41 (BAR-RMA) and -0.03 (amateur). Of the amateur's 120 doubtful seconds (paint precision .30-.45), 89% are HIGH and 77% have confidence >= 0.9; all 17 doubtful BAR-RMA seconds are HIGH. Frames looked at: amateur 65:54.98-66:10.00 HIGH 0.82-0.92 with the near touchline 165 px (1.1 m) to ~620 px (~4 m) from the paint (`ama_6606.jpg`, `ama_lost_zoom.jpg`); amateur 01:27.99 / 01:30.99 HIGH 0.84 / 0.76 with the right penalty box 15-25 px off (`ama_0126.jpg`); BAR-RMA 60:06.00 / 92:41.00 HIGH 0.71 / 0.96 with the centre circle 15-20 px off (`rma_lowclean.jpg`); amateur 79:30.00 LOW 0.35 while the overlay is correct (the opposite error, `ama_lost.jpg`). 66:09.9-66:24.5: no camera fit succeeded (last anchor up to 9.4 s old) yet HIGH until 66:17, repeating the stale "precision 0.546, recall 0.251". Frames whose forward and backward estimates disagree by > 2 m stay HIGH (0.63-0.72). Online rating and offline confidence disagree (66:29.99: HIGH with 0.45).
- **Impact:** every downstream filter trusts this number (analytics floor MEDIUM 0.35, estimates, the coaching 0.40 floor, the solid vs dashed boundary), so wrong frames feed heatmaps, team shape and coaching at full weight; nothing tells the user which minutes are unreliable.
- **Recommended fix:** score each tick's carried view against the painted lines and drop confidence quickly when the paint stops confirming it; weight each anchor by its paint precision x recall relative to the match's own distribution; the plausibility check of CAL-18; one confidence value; calibrate it on labelled frames so HIGH means e.g. < 1 m error 95% of the time.
- **Dependencies:** CAL-15, CAL-18.
- **Acceptance criteria:** rank correlation between confidence and measured error of -0.6 or stronger; >= 95% of HIGH frames with marking error < 1 m; the CAL-06 stretches rated below MEDIUM or corrected.

<a id="cal-06"></a>
#### CAL-06 — Residual wrong-calibration stretches in both matches (keep as a regression set)
`Confirmed defect · P1 · Medium · Phase 1 · both · fixed cameras: partly (same logic needed after a bump)`
- **Location:** camera-fit snap and challenge logic (`tracker.py:718-774`); single camera place (`fullmatch/calibration.match_camera`).
- **Evidence (frames rendered with the run's own view):** amateur 01:23.98-01:34.99 right penalty box 15-25 px off, paint score .28-.34 per second 01:26-01:37 while confidence .75-.89 HIGH; amateur 65:54.98-66:25 near touchline 1.1 m off at 65:55 and ~4 m at 66:10 (painted line maps to y = 69.1 and 72.1 m instead of 68), box ~160 px off at 66:06-66:10, implied focal length 716 px at 66:12.7-66:24.4 (real fits never below 1171 px); BAR-RMA 60:06.00 and 92:40-92:45 centre circle 15-20 px (~1.5-2 m) toward the far touchline. Paint-score seconds < .45: 17 of 5,986 (BAR-RMA), 128 of 5,259 (amateur).
- **Impact:** positions 1-4 m off during these stretches; amateur 66:xx is an attack in front of the left goal.
- **Recommended fix:** keep them as regression windows; for moving cameras relocalize when the carried view's paint score collapses (at 66:08 the search found the right view but rejected it on recall .29-.35 < SEARCH .40); fixed cameras: CAL-02.
- **Dependencies:** CAL-05, CAL-02.
- **Acceptance criteria:** markings within 5 px of the paint at 1080p on these windows, or the frames rated below MEDIUM and excluded.

<a id="cal-07"></a>
#### CAL-07 — Near touchline misplaced in views along it (low camera close to the touchline)
`Confirmed defect · P2 · Medium · Phase 1 · amateur · fixed cameras: partly (low, close mounts)`
- **Location:** `fullmatch/calibration.match_camera` (one camera place per match); the four-parameter snap.
- **Evidence:** amateur 06:56.92 and 90:20.11 (views along the near touchline) drawn line 40-60 px beside the paint (`ama_extremes.jpg`); 65:54.98 165 px at the bottom row (1.1 m); memory `camera-fit-known-place` records the same (a free per-frame place moved the camera 3-4 m and was not shipped); BAR-RMA no such error in 18 frames checked.
- **Impact:** wide players, throw-ins and the bench side placed ~0.5-1 m off.
- **Recommended fix:** refine the camera place per group of similar views or add lens terms; for fixed cameras the mounting guidance (CAL-16) and lens model (CAL-03).
- **Acceptance criteria:** near touchline within 10 px of the paint in such views; positions on it within 0.5 m of truth.

<a id="cal-08"></a>
#### CAL-08 — Every segment restarts its camera chain from nothing
`Confirmed defect · P2 · Low · Phase 1 · amateur observed, structural for both · fixed cameras: yes (solved by CAL-02)`
- **Location:** `fullmatch/scheduler.py` and `worker.py` (independent 180-s segments with a 3-s pad); the tracker's camera-fit state starts empty.
- **Evidence:** the three longest amateur stretches without a fresh fit begin exactly at segment starts — 76:32.0 (segment 22, 16.0 s), 79:26.5 (segment 23, 22.8 s), 88:08.5 (segment 26, 9.2 s) — carried backwards from a later fit with confidence 0.25-0.65 (LOW); cut agreement worst at 76:32 (median 0.76 m) and 73:38 (0.70 m), all other cuts 0.02-0.03 m; BAR-RMA never has a fit older than 0.8 s. The amateur penalty (76:38) is inside one of these stretches.
- **Recommended fix:** seed each segment with the previous segment's last fit (the pad overlaps it), or use the match calibration in fixed mode; log the delay to the first fit.
- **Acceptance criteria:** no segment goes > 1 s without a fit when the previous ended with one; every cut agrees < 0.2 m median.

<a id="cal-09"></a>
#### CAL-09 — The "small scene" rules switch on per segment, including on the professional match
`Confirmed defect · P1 · Medium · Phase 2 · both · fixed cameras: yes (a fixed camera always takes this path)` (merges TRK-17)
- **Location:** `soccer/tracker.py:63-64` (comment: broadcast footage never opens the gate); `:233-254` (opens when the far band is active for half of a 2-s window, then stays open for the rest of the segment); used in 15 modules (ball, ball path, identity, imputation, labels, possession, roster, tracklets, trajectory, assemble, coaching, worker, ...).
- **Evidence:** per-segment share of frames with the gate open (`match.json` segment quality): BAR-RMA open on > half the frames in 20 of 34 segments, values 0-0.99 (segment 6: .99, segment 10: 0, segment 25: 0); amateur 21 of 30. TRK: identity rules (`soccer/identity.py`) and slot ranking (`soccer/labels.py`) therefore differ by segment within one match.
- **Impact:** identity, ball and tiny-person rules change between 3-minute segments of the same match and camera; the premise that pro footage is unaffected is false for a high wide camera; results depend on where segment boundaries fall.
- **Recommended fix:** decide the profile once per match from geometry (expected player height in pixels at the far touchline) or the setup; pass it to every segment and record it in the manifest; re-validate the gated rules on pro footage.
- **Acceptance criteria:** every segment of a match runs with one profile; BAR-RMA with a single profile is no worse on the identity and ball benchmarks.

<a id="cal-11"></a>
#### CAL-11 — The 2D board draws estimated (invented) positions by default, often where the video shows nobody
`Confirmed defect · P1 · Low · Phase 1 · both · fixed cameras: yes`
- **Location:** `soccer/imputation.py:10-16`, `:45-47` (estimates follow the team's movement for up to 25 s or until uncertainty reaches 15 m); `tactical.js:33-45`, `:547-548` (drawn when uncertainty <= 8 m), `:565-572` (translucent, dashed); `soccer/visibility.py` docstring ("nothing is removed or invented because of it"); `README.md:3789-3794` (claims off-screen players are not placed).
- **Evidence:** estimated markers are 4.1% (BAR-RMA) and 17.3% (amateur) of named markers drawn by default (`kinds.py`), lasting up to 12.2 s and 11.1 s; 52.7% and 49.5% of them are "should be visible" (inside the camera view by more than their uncertainty, `pvis.py`). Frames (`rma_pcheck.jpg`, `ama_pcheck.jpg`): BAR-RMA 36:03.00 A-30 (1.8 m) on empty grass; 37:47.00 B-40 (2.3 m) on empty grass; 37:11.00 A-26 where an unidentified "A-?" player stands; 37:43.00 A-17 on a team B player; amateur 26:35.96 B-93 (0.4 m) on an unconfirmed candidate; 26:54.31, 27:39.36, 28:21.07 crowded/ambiguous. Analytics already exclude estimates (`analytics.py:21`).
- **Impact:** the board shows players where the video shows nobody, or two markers for one person — invented coordinates.
- **Recommended fix:** by default draw observed positions plus short interpolation only; estimates behind a "Show estimated positions" toggle with a distinct symbol; never draw an estimate inside the visible area or within ~2 m of an unidentified detection; fix the README.
- **Acceptance criteria:** no estimate drawn by default; with the toggle on, none drawn inside the visible area.

<a id="cal-13"></a>
#### CAL-13 — No calibration check step in the full-match workflow
`Missing feature · P1 · Medium · Phase 1 · both · fixed cameras: yes`
- **Location:** `match.js:575-584` (calibration status: chunk counts and a note), `:417-420` (keyframe count and tool link).
- **Evidence:** plan/progress screens show discovery progress and a note ("The camera's place was found (55.9, 111.6 m, 27.7 m high)..."); no frame with the fitted pitch, no accept step before a 3.07 h (BAR-RMA) / 3.9 h (amateur) job; the CAL-06 stretches are only found by scrubbing the result.
- **Impact:** a wrong pitch size, lens or keyframe (like the one at 4930.99 s) costs a full run before anyone sees it.
- **Recommended fix:** after discovery show 6-12 frames across both halves with the fitted markings, worst-scoring first, with "looks right" / "fix" (keyframe tool on that frame); one frame suffices in fixed mode; after processing list the worst stretches and re-run only affected segments.
- **Dependencies:** CAL-04, CAL-14.
- **Acceptance criteria:** the user accepts the calibration before tracking starts; a deliberately wrong keyframe is visibly wrong there; acceptance recorded in the manifest.

<a id="cal-14"></a>
#### CAL-14 — No per-match calibration quality report
`Missing feature · P2 · Low · Phase 1 · both · fixed cameras: yes (also detects drift)`
- **Location:** the paint scorer exists only in scratch tooling (`fieldfix/score_run.py`, `paintcache.py`), not in `fullmatch/assemble.py` (segment quality = mean confidence and calibrated share only).
- **Evidence:** the app's own numbers look near-perfect (BAR-RMA mean confidence .970-.980 in every segment, calibrated share 1.0; amateur .912-.964) while the paint score finds 17 s / 128 s of doubtful seconds and the visible errors of CAL-06.
- **Recommended fix:** per-second paint score as an assembly output: share of in-play time with a verified fit, worst stretches with times, lens and size status; on the match card and in the CAL-13 check; fail loudly below a threshold.
- **Acceptance criteria:** the report lists the CAL-06 stretches among the worst intervals of the two reference matches.

<a id="cal-15"></a>
#### CAL-15 — Position accuracy is unvalidated beyond a few user clicks
`Missing feature · P1 · Medium · Phase 0 · both · fixed cameras: yes`
- **Location:** evaluation (no ground truth); `soccer/registration.position` (per-position uncertainty).
- **Evidence (`keyframe_check.py`, `sigma_check.py`, first 5 amateur keyframes, 33 landmarks; clicks approximate):** the run's mapping is off by a median 0.57 m, worst 3.50 m (halfway-far at 01:20.01: all 7 landmarks 10-13 px off together); per-keyframe medians 0.45-1.20 m; the attached uncertainty is roughly honest (median 0.60 m; 12% beyond 2x, 6% beyond 3x). Uncertainty grows with distance: amateur median 0.2 m under 30 m, 1.0 m at 60-75 m, 1.3 m at 75-90 m; BAR-RMA 0.2-0.4 m. BAR-RMA has no truth.
- **Impact:** no accuracy number can be published; analytics/coaching distance thresholds ("4 m not pressed", "defender 2-4 m away") are not tied to measured error.
- **Recommended fix:** label feet and markings on >= 200 frames per evaluation match (+ GPS where possible); report error by distance band and confidence; gate analytics thresholds on measured error.
- **Dependencies:** VAL-01, VAL-02.
- **Acceptance criteria:** a per-match accuracy table (median and p95 error by distance band) regenerated by one command.

<a id="cal-16"></a>
#### CAL-16 — No recording requirements or import checks for the camera setup
`Missing feature · P1 · Low · Phase 1 · both · fixed cameras: yes`
- **Location:** product documentation and import (`server.py` upload, home setup), `footage.py`.
- **Evidence:** position uncertainty by distance: the 5 m Veo gives a median 0.7 m at 45-60 m and 1.0 m at 60-75 m, the 27.7 m camera 0.2 m; the Veo's near touchline sits under the camera (CAL-07); the app accepts any video and states no requirements.
- **Impact:** customers will mount cameras that cannot see the far side well and blame the analysis.
- **Recommended fix:** publish requirements and check them at import from the first calibration (expected far-corner player height in pixels, visible share of the pitch, camera stillness), with a clear warning. Proposed: camera at the halfway line, >= 6-8 m high and >= 5 m back; whole pitch in view; >= 1080p for 7v7 and 4K or a panorama for 11v11; >= 25 fps; fixed exposure; no auto-follow/digital zoom.
- **Dependencies:** CAL-02, CAL-03.
- **Acceptance criteria:** the import screen reports these measures and warns below the documented minimum.

<a id="cal-17"></a>
#### CAL-17 — Video/2D sync uses the animation loop with a floor lookup; variable-frame-rate inputs are not normalized
`Suspected issue · P2 · Low · Phase 6 · both · fixed cameras: yes`
- **Location:** `index.html:350` (render loop on `requestAnimationFrame`), `index.html:272` `frameIndex` (last frame at or before the current time), `tactical.js` `frameAt`; no `requestVideoFrameCallback` anywhere.
- **Evidence:** code only; both test videos are constant frame rate from 0 (ffmpeg header, OpenCV timestamps = frame/fps, saved times = frame/fps within 0.000018 s), so no offset can show on them; UIX measured 2D following the video within 1-25 ms on these files. Memory records a file whose timestamps are not frame/fps (CAN-ISL frame 10896 = 435.828111 s).
- **Impact:** overlay can be one frame early/late during playback; VFR phone/action-camera files could show boxes from the wrong frame.
- **Recommended fix:** drive the overlay from `requestVideoFrameCallback` media time where supported; nearest-frame lookup; convert VFR/edit-listed uploads to CFR from 0 or store per-frame timestamps (REL-18).
- **Acceptance criteria:** with a burned-in frame-counter video (CFR and VFR versions) the drawn frame matches the displayed one on >= 99.5% of frames during playback and 100% when paused.

<a id="cal-18"></a>
#### CAL-18 — Carried and interpolated camera views are not checked against the camera model
`Confirmed defect · P2 · Low · Phase 1 · both · fixed cameras: yes (simpler: the view must stay constant)`
- **Location:** `soccer/registration.py:181-192` (straight-line blend of normalized homographies), `:38` (a 4 m disagreement only multiplies confidence by 0.61); `camera._sane_homography` checks frame-to-frame motion only.
- **Evidence (`motion.py`):** the focal length implied by the frame's view falls > 15% outside the match's own fitted range on 928 amateur frames (31 s), longest 66:12.7-66:24.4 (down to 716 px vs fits >= 1171 px) and 79:35.3-79:46.6; BAR-RMA 383 frames (15 s) of short blips; these frames are HIGH on 100% (BAR-RMA) and 32% (amateur). The known camera place is never used to reject a carried view.
- **Impact:** physically impossible views are kept — how 66:xx reached ~4 m of error unflagged.
- **Recommended fix:** check every frame's view against the match camera (implied focal length within the fitted range, implied camera place within ~1 m of the known place, small roll); down-rate or drop failures; tighten the disagreement scale to 1-2 m.
- **Acceptance criteria:** no implausible frame rated MEDIUM or better; 66:12.7-66:24.4 flagged.

<a id="cal-19"></a>
#### CAL-19 — The marking model is one full-size white layout
`Suspected issue · P2 · Medium · Phase 1 · amateur (target market) · fixed cameras: yes`
- **Location:** `soccer/field.py:75-107` (11v11 layout only), the camera-fit markings, `soccer/pitch.py` (white line masks).
- **Evidence:** code only; the amateur venue has red lines of other pitches (00:59.99, 21:40.00), ignored by the white-only mask (those fits were correct); no field with overlapping white layouts, no 9v9/7v7 boxes, no coloured main lines in the test set.
- **Impact:** on youth and shared fields the fit may lock onto the wrong layout or refuse.
- **Recommended fix:** marking templates per format (from CAL-04); an "ignore these lines" mask in the calibration check; line colour selection.
- **Acceptance criteria:** calibration meets target on 9v9 and 7v7 evaluation matches and on a field with overlapping white layouts.

<a id="cal-20"></a>
#### CAL-20 — Automatic calibration assumes a moving stadium-style camera
`Suspected issue · P1 · Medium · Phase 1 · both · fixed cameras: yes`
- **Location:** `fullmatch/calibration.py:100-125` (0.6 minimum quality for midfield anchors; consensus over many sampled views); `camera_fit.py:79-80` (horizon tilt <= 8°; focal 500-12,000 px at 1080p); the level-horizon line search.
- **Evidence:** code only; discovery found the camera place from centre-circle views at many angles (1,221 anchors over 2,993 sampled frames on BAR-RMA, 523 over 2,632 on the amateur). A fixed camera gives one view; a corner or behind-goal mount, a far centre circle, or tilt > 8° gives the vote nothing.
- **Impact:** automatic calibration may refuse on fixed mounts, leaving only the manual keyframe tool.
- **Recommended fix:** in fixed mode solve the one view from all visible markings at once (lines, arcs, lens), any tilt, with a guided 4-point click fallback.
- **Dependencies:** CAL-02, CAL-03.
- **Acceptance criteria (proposed):** automatic calibration without keyframes succeeds on >= 90% of fixed-camera evaluation matches, incl. one tilted >= 10° and one corner mount.

### 11.4 Player detection, tracking and identity (TRK)

<a id="trk-01"></a>
#### TRK-01 — A player label is a "place" chained across many different people
`Confirmed defect · P0 · Research-heavy · Phase 2 · both · fixed cameras: yes (chaining is footage-independent; segment resets still create links)` (root cause of ANA-01)
- **Location:** `fullmatch/persons.py` — `ESTIMATE_JOINS` :131, `ANON_ADOPT` :139, place chaining in `resolve()`, `adopt_anonymous` :719. Every per-player analytic and coaching reference reads it.
- **Evidence:** each team place is a chain of 6-17 holders on BAR-RMA and 20-34 on the amateur (scratch `audit/trk/people_stats.py`); median confidence of a place's estimated links .37-1.0 (BAR-RMA) and .11-.58 (amateur); 177 (BAR-RMA) and 502 (amateur) links are estimated joins, while the automatic rule joined only 2 and 1; on the amateur 2,399 anonymous tracks (46,472 s) are also adopted into places. Prior by-eye truth on the Veo match: 49 same player / 131 different inside one label (`PLAYER_IDENTITY_V2.md:489`). Crops: BAR-RMA A-02 (`img/crops_rma_A-02.jpg`) is a dark-skinned short-haired player 00:15-26:33 and 45:47-53:12, a light-skinned long-haired player at 57:00.9 and 64:12.8, and the referee at 73:31.7; ANA's sheet (`audit/ana/frag_rma_A02.jpg`) shows shirts #20 (38:39), #24 (74:35), #10 (92:13) and a referee crop (47:35) under A-02. Amateur B-01 (`img/crops_ama_B-01.jpg`, `audit/ana/frag_ama_B01.jpg`) includes blue-kit team-A players (03:47.8; fragments at 02:56 and 89:24) and white players of visibly different hair and build. ANA: analysable persons 44 (BAR-RMA) / 31 (amateur), of which 27 / 25 "estimated from its place"; fragments per person median 6 / 21, max 25 / 34.
- **Impact:** heatmaps, averages, trails, distances, by-half comparisons, ratings and "Player N" coaching references describe mixtures of people — on the amateur even opponents, the referee and spectators.
- **Recommended fix:** compute per-player analytics only over spans joined by real evidence (same track, overlap stitch, confirmed number, coach confirmation) and present the rest as position/"place" analytics, labelled as such (ANA-01); raise the evidence — track-level continuity (TRK-07), line-up constraints (TRK-11), tracklet-level re-ID with reach gating, legible numbers; never pool fragments of different teams or kits; on a fixed camera run one global association per half over all tracklets (pitch-space motion + appearance + team + numbers, <= 11 per team, no time overlap).
- **Dependencies:** TRK-07, TRK-11, identity truth (VAL-02).
- **Acceptance criteria:** on fixed-camera identity truth report label purity, humans per label, labels per human, IDF1/HOTA on clips; per-player analytics shown only where measured purity meets the target (proposal: >= 95% of a label's observed time is one human).

<a id="trk-02"></a>
#### TRK-02 — The same label is drawn on two players at the same time
`Confirmed defect · P0 (visible on every screen; cheap) · Low–Medium · Phase 2 · both · fixed cameras: yes` (merges UIX-01)
- **Location:** `fullmatch/persons.py` `resolve()` :1413-1420 gives a person the display of its first place for its whole span; no uniqueness check in `match.js` `renameView` or `index.html` `labels()` :281.
- **Evidence:** at 1 Hz (`dups.py`) 1,503 of 6,178 seconds (24.3%) on BAR-RMA and 1,731 of 5,432 (31.9%) on the amateur show a label twice; at 5 Hz (`frame_stats.py`) 7,520 of 30,902 and 8,690 of 27,135 sampled frames. Two different persons sharing a display cause 1,871 of 1,989 (pro) and 1,869 of 1,891 (amateur); persons whose fragments sit in two places: BAR-RMA A-P027 (A-08), A-P035 (A-09), B-P015 (B-04); amateur A-P001 (A-04), A-P003 (A-06). Examples: BAR-RMA 03:29-03:36 A-08 on A-P010 and A-P027; amateur 35:17.8 A-04 on fragments A-116 and A-120. (The earlier live check "0 shown twice" looked at one moment only.) UIX, counting every frame of the page's relabelled views: 36,433 of 149,634 frames (BAR-RMA; A-08 twice through 03:12-12:04 in 88-98% of those frames, A-09 and B-04 twice 73:49-82:34, A-09 twice 85:29-100:04) and 50,395 of 157,733 (amateur; A-04 twice 35:20 to ~82:20, A-06 twice 76:31-99:45), while the raw saved views have only 16 and 147 such frames — the page's one-player-per-place relabelling creates them. Confirmed on the canvas text calls: "A-08" twice per redraw at 05:00 (A-P010 and A-P027), "A-04" twice at 58:21 (A-P001 and A-P243); coaching diagrams list "A-09" or "A-06" twice; Analytics lists "A-08 · 00:15-59:34" and "A-08 · 03:29-100:04".
- **Impact:** a visible overlay, 2D, coaching-diagram and analytics-list bug in a quarter to a third of every match; undermines trust immediately.
- **Recommended fix:** make the display a function of time (the place held at t) or refuse joins that overlap another holder of the same place; add an invariant test.
- **Acceptance criteria:** 0 duplicate-display frames on both saved matches (replay script).

<a id="trk-03"></a>
#### TRK-03 — The referee carries a player's label for minutes (BAR-RMA)
`Confirmed defect · P1 · Medium · Phase 2 · pro seen · fixed cameras: yes`
- **Location:** `soccer/identity.py:25` ("a confirmed player never becomes non-target from a role reading"); the track-switch test `SWITCH_COSINE` :105; `persons.py` `flag_kits` :352 and `mixed()` judge whole fragments only.
- **Evidence (`img/ref_sheet.jpg`):** A-07 07:01-09:09 (local track 6 switched from a Real Madrid player seen at 06:40.5 to the referee; evidence "observed", fragment A-05); A-02 62:27.8-63:00.8 then A-08 63:01.8-64:40.8 (through the 63:09 goal); A-02 again 72:33.7-73:51.7 (`img/rmaz_4400.0.jpg`). Teal-torso scan (`kit_check.py`, `kit_rma.txt`, `teal_runs.py`): A-02 97 s, A-07 129 s, A-08 101 s; the officials' own boxes test teal only 78% of the time, so the true total is above ~330 s.
- **Impact:** player analytics and coaching moments include the referee's movement.
- **Recommended fix:** detect identity changes within a fragment (split where clean crops match the officials' look or the other kit for N ticks); a sustained referee reading ends the identity on that track; keep officials as their own persistent tracks.
- **Acceptance criteria:** 0 official-kit seconds under player labels on BAR-RMA and on fixed-camera truth.

<a id="trk-04"></a>
#### TRK-04 — Goalkeepers are almost never identified on the amateur match
`Confirmed defect · P1 (P0 for amateur/fixed-camera use) · Medium · Phase 2 · amateur · fixed cameras: yes`
- **Location:** `soccer/roles.py` referee routes; `persons.py` `keeper_teams` :377; `adopt_anonymous` puts goal-area tracks into outfield places; `flag_kits` excludes a keeper it did not recognise.
- **Evidence:** GK-A labelled 18 s and GK-B 170 s in the whole amateur match (BAR-RMA: 2,617 s and 1,617 s). Team A's keeper shown as outfield "A-09" (adopted track) at 16:41 (`img/ama_gk_1001.0.jpg`) and unknown at the 76:36 penalty (`img/ama_pen_l_4596.0.jpg`); team B's yellow-kit keeper shown as an official at 06:22.5 (`img/ama_ntgk_z_382.5.jpg`) and 99:10 (`img/ama_gkoff_5950.0.jpg`). Boxes read as officials stand inside a penalty area for 709 s on the amateur, many 3-9 m from the goal line (BAR-RMA 267 s, nearly all at the box edge where the referee stands; `nontarget_goal.py`). A blue team-A player read as referee-like at 95:08.8. BAR-RMA GK-A is one consistent keeper across 32 crops. ANA: amateur team A has no analysable goalkeeper.
- **Impact:** keepers vanish from 2D and analytics and pollute outfield labels; feeds kick-off and game-state errors.
- **Recommended fix:** match setup confirms five kit classes from swatch crops (team A, team B, keeper A, keeper B, officials); a spatial keeper prior (per half, the person with the most goal-area time is that end's keeper); officials separated by behaviour; never adopt goal-area tracks into outfield places.
- **Acceptance criteria:** keeper-labelled share of keeper-visible seconds measured on >= 3 fixed-camera matches; 0 official boxes deeper than 6 m in a box while a keeper is labelled.

<a id="trk-05"></a>
#### TRK-05 — Spectators and bench people beyond the far touchline get team labels (amateur)
`Confirmed defect · P1 · Medium · Phase 2 · amateur · fixed cameras: yes (likely worse)`
- **Location:** `soccer/relevance.py` `assess()`; `persons.py` `flag_non_players` (`OFFPITCH_MARGIN_M` 1.0, `OFFPITCH_SHARE` .5); `anonymous_tracks` (`ANON_OFFPITCH_SHARE` .5).
- **Evidence:** at 76:36 (`img/ama_pen_r_4596.0.jpg`) "B-09" is a person in green beyond the far touchline (named fragment B-227, confirmed), "A-08" is crouched at the fence, a team-A box sits on a seated spectator; at 99:10 "B-03" and "B-02" are standing spectators (`img/ama_far_5950.0.jpg`); >= 27 adopted tracks (224 s) start and end on/beyond a touchline and barely move (`anon_edges.py`, lower bound); 5.4 unknown-role boxes per frame on the amateur vs 0.6 on BAR-RMA. (Memory: goal 4's kick-off was once missed because far-touchline spectators were tagged B.)
- **Impact:** wrong 2D positions and analytics; wrong team counts in game-state rules.
- **Recommended fix:** on a fixed camera mask a static spectator zone; feet inside the pitch by a margin scaled to the far-side metric error; never start or adopt a track whose whole span sits on/beyond a touchline.
- **Dependencies:** CAL fixed-camera calibration.
- **Acceptance criteria:** 0 labelled spectators for > 2 s on sampled frames of >= 3 amateur fixed-camera matches.

<a id="trk-06"></a>
#### TRK-06 — Adopted anonymous tracks make physically impossible label jumps
`Confirmed defect · P1 · Low · Phase 2 · amateur (single-camera path) · fixed cameras: yes`
- **Location:** `persons.py` `adopt_anonymous` :719-756 and `fill_free_places`; their `fit()` (:736, :783) only subtracts 0.1 log-odds per metre, no reach veto.
- **Evidence (`jumps.py`):** 421 of 2,932 member links inside amateur labels (14.4%) need more than 9 m/s + 6 m (BAR-RMA 2 of 239, one the halftime cut). A-06 moves 23.8 m in 0.2 s at 67:49.5, 30.4 m in 0.2 s at 73:06.5, 34 m in 2.7 s at 77:55.8. A-08 at 07:50.3: track 701 ends at (85.9, 51.4), track 774 starts 0.17 s later at (97.8, 39.1); both show A-08 in the frame at 470.37 s.
- **Impact:** teleporting labels, inflated distances, wrong heatmaps.
- **Recommended fix:** apply the place links' REACH rule to adoption and fill-free; leave a track unlabelled rather than violate physics.
- **Acceptance criteria:** `jumps.py` reports 0 (regression test).

<a id="trk-07"></a>
#### TRK-07 — Identity stitching between the 3-minute segments fails when the previous run had no named identity
`Confirmed defect · P1 · Medium · Phase 2 · both (amateur worst) · fixed cameras: yes`
- **Location:** `fullmatch/identities.py` `digest()` :115-125 keeps overlap rows only for boxes with an identity or a dominant track identity; `boundary_votes` :183-203.
- **Evidence:** amateur median 2 accepted pairs per boundary (range 0-8) while the next run sees a median 19 people and run A has a named identity on a median of 2; 472 of 627 amateur fragments begin within 1 s of a segment start; median fragment 32.7 s. BAR-RMA: median 17 accepted per boundary; 182 of 295 fragments begin at a segment start; median 203.8 s. Identified share per segment: amateur .17-.56, BAR-RMA .59-.99.
- **Impact:** amateur players restart every 3 minutes, which drives TRK-01 and the substitution artefacts (BAL-06).
- **Recommended fix:** stitch local tracks (anonymous too) by IoU in the overlap (both runs saw identical detections); carry anonymous keys across boundaries; on a fixed camera hand tracker state from segment to segment (or run long segments).
- **Acceptance criteria:** >= 80% of people present in an overlap stitched on the amateur; median fragment length reported before/after.

<a id="trk-09"></a>
#### TRK-09 — "Confirmed" shirt numbers contradict each other (BAR-RMA)
`Confirmed defect · P2 · Medium · Phase 2 · pro · fixed cameras: likely worse (smaller players)`
- **Location:** `fullmatch/reid/numbers.py`, `jersey.py`; used by `persons.py` `NUMBER_LINK` :120 and `number_joins` :901.
- **Evidence:** 7 same-team fragment pairs carry the same confirmed number while both are seen > 10 s: A #4 on fragments A-02 and A-04 overlapping 1,092 s; A #15 on A-07 (A-P005) and A-06 (A-P006) for the whole match; also B #12, B #10 (twice), A #25, A #24. Fragment A-04 shows "4" on the back at 19:37.5 and 20:11.5; fragment A-02 is a different, light-haired player (`img/num4_sheet.jpg`). 15 number joins were made on BAR-RMA (on the Veo match the reader was 31 right / 0 wrong).
- **Recommended fix:** at most one confirmed number per team at any time (resolve by reading count/quality); a minimum digit height; constrain readings to the line-up's numbers (TRK-11).
- **Acceptance criteria:** 0 simultaneous duplicate confirmed numbers; precision measured at 30-60 px player height.

<a id="trk-10"></a>
#### TRK-10 — Every label crosses halftime on a low-confidence guess
`Suspected issue · P1 · Low (gating) – Medium · Phase 2 · both · fixed cameras: yes`
- **Location:** `persons.py` place solving at the halftime gap; the by-half heatmap/average/trail views and `halftimeChange` read it.
- **Evidence (`halftime_links.py`):** BAR-RMA 19 of 20 places cross on an "estimate" link (confidence .08-1.0, median ~.31; B-10 .084, B-02 .142); amateur 18 of 20 (median ~.24). By eye 3 BAR-RMA labels look plausibly the same across the break, not provable at this resolution (`img/halftime_sheet.jpg`).
- **Impact:** by-half comparisons (added Nov 24) may compare two different players.
- **Recommended fix:** show by-half player comparisons only for sure links; one review card per place at halftime; use the second-half kick-off line-up and shirt numbers.
- **Acceptance criteria:** cross-half identity truth; gate by measured precision.

<a id="trk-11"></a>
#### TRK-11 — No line-up / roster input (names, numbers, starters, substitutes)
`Missing feature · P1 · Medium · Phase 2 · both · fixed cameras: yes` (merges ANA-19)
- **Location:** `server.py:536-581` — "lineup" is only an outfield count of 7-10; everything shows "Team A" / "A-02". UIX-05: home cards offer only "See analysis"; no rename route anywhere; reports say "Team A (white)", "Player 5"; a squad field exists in the older coaching setup but is not used for display.
- **Impact:** no names, no number constraints, no known substitutions; unusable for a real squad.
- **Recommended fix:** squad entry and CSV import (team names, number, name, starter/sub, sub times), reusable across matches, used as hard constraints by the places solver (<= 11 on the pitch, numbers from the squad); reports and analytics use names.
- **Acceptance criteria:** names shown on confirmed players; numbers outside the squad rejected; entered substitutions split labels.

<a id="trk-12"></a>
#### TRK-12 — Slot labels look like shirt numbers but are not
`Confirmed defect (UX) · P2 · Low · Phase 2 · both`
- **Location:** `persons.py` `number_places` numbers slots by line, defence first.
- **Evidence:** BAR-RMA "A-04" is the player confirmed as #25 (crops show "25" at 45:44.8 and 47:08.8); A-01 and A-03 carry confirmed #4.
- **Recommended fix:** show the read/line-up number or name; otherwise a neutral slot name that cannot be mistaken for a shirt number.

<a id="trk-13"></a>
#### TRK-13 — Identity confidence is invisible to the user
`Missing feature · P1 · Low · Phase 2 · both`
- **Location:** `index.html` `labels()` :281 shows the name only; "estimate" appears only in the review panel (`match.js:3162`).
- **Evidence:** 30 of 55 BAR-RMA people are provisional; the amateur shows 7.3 adopted boxes per frame.
- **Recommended fix:** a verified-vs-estimate visual state on labels; "based on N% verified time" in analytics; an option to show only verified labels.

<a id="trk-14"></a>
#### TRK-14 — The correction workload is unrealistic for a coach
`Confirmed defect (product) · P2 · Medium · Phase 2 · both`
- **Location:** `fullmatch/review.py` (`LIMIT` 12 :17).
- **Evidence:** 177 / 502 estimated links plus 2,399 adopted tracks on the amateur that cannot be reviewed as such; the review shows 12 cards at a time. UIX-20: Edit tracking lists 44 of 59 (BAR-RMA) and 29 of 39 (amateur) events to review, empty fragments ("B-P293 · 00:00-00:00 · 0 s observed"), a self-substitution ("B-10 → B-10 · B-P011 → B-P011"), one person (B-P082) incoming for two slots; the amateur report tells the coach "the camera split identities into 980 labels ... merge them in the roster". See also UIX-02 (the review's questions cannot be answered).
- **Recommended fix:** tag a player once (number/name) and propagate; ask only the highest-impact questions; measure the answers needed to reach a target purity.

<a id="trk-15"></a>
#### TRK-15 — Team errors on individual tracks (amateur)
`Confirmed defect (rate unmeasured) · P2 · Medium · Phase 2 · amateur`
- **Location:** segment kit votes (`soccer/teams.py`, `fullmatch/kits.py`); adoption takes the run's per-frame team.
- **Evidence:** "A-01" is a white team-B player at 16:38 (`img/amaz2_998.0.jpg`); a blue team-A player labelled B-01 at 03:47.8; an automatic scan failed because the white kit's navy panels read as blue (`kit_check_ama.py`).
- **Recommended fix:** kit swatches confirmed at setup (TRK-04); split a track where its kit vote flips.
- **Acceptance criteria:** team accuracy on >= 500 hand-labelled boxes per match.

<a id="trk-16"></a>
#### TRK-16 — Broadcast-path matches leave about 1 in 5 player boxes unlabelled
`Confirmed defect · P2 · Medium · Phase 2 · pro · fixed cameras: partly (a fixed camera takes the single-camera path)`
- **Location:** `soccer/moments/data.py` creates anonymous per-track people only for single-camera matches with locked kits.
- **Evidence:** 16.6 of 20.4 boxes per frame labelled on BAR-RMA; 13 of 21 team boxes unlabelled at 73:20 (`img/rma_4400.0.jpg`); BAR-RMA has 0 anonymous tracks. ANA: real players hidden from the analytics list, e.g. A-P008 (2,295 s, 81% of the first half, RMA's left-back by role output) — see ANA-02.
- **Recommended fix:** one code path for all footage, adopting only with the TRK-05/TRK-06 safeguards and better continuity (TRK-07).

<a id="trk-18"></a>
#### TRK-18 — The appearance model is a general pedestrian re-ID on the CPU
`Future enhancement (research) · P2 · Research-heavy · Phase 2 · both`
- **Location:** `vision.py:11-14` (OSNet x0.25 ONNX, CPU only, loaded from `public/models` outside the prototype); `soccer/local.py:31-33` (BoT-SORT appearance gate .85); the per-match `fullmatch/reid` model used only at match level.
- **Recommended fix:** evaluate a sports-trained or match-trained re-ID inside the local tracker and at tracklet level (part-based / number-aware, e.g. PRTreID-style, check licence); benchmark IDF1/HOTA on fixed-camera clips first. Also addresses REL-03 (MSMT17 training data terms).

<a id="trk-19"></a>
#### TRK-19 — False "people" on painted lines; spectator clutter
`Confirmed defect (minor) · P3 · Low · Phase 2 · amateur · fixed cameras: yes on multi-line pitches`
- **Evidence:** official-role boxes on a red line / small object at 16:41 and 26:36; 5.4 unknown-role boxes per frame on the amateur.
- **Recommended fix:** a static-object mask (fixed camera) and a plausible-size check per pitch position (calibration gives expected person height in pixels everywhere).

### 11.5 Ball, match events and possession (BAL)

<a id="bal-01"></a>
#### BAL-01 — The shown ball path jumps to other objects (spare balls, boots, warm-up balls) during play
`Confirmed defect · P1 · Medium · Phase 3 · both · fixed cameras: yes (a static mask makes the fix easy)`
- **Location:** `soccer/ball_track.py` `decode()`: lines 185-193 let a stretch start on any peak right after another ends; the switch costs END+START = 2.5 (`START, END = 2.0, .5` at line 45, verified) with no distance term; line 156 emission is `-logit(p) - VISIBLE_PRIOR`, so a p≈.9 peak earns -3.2 and pays for a one-frame switch; `spare_things` / `still_unattended` miss short, repeated flips. Every frame's `ball` feeds the 2D replay, MatchData, possession and gamestate.
- **Evidence:** a jump = observed→observed, > 10 m, > 45 m/s, within 1 s (scratch `audit/bal/jumps.py`, `excursions.py`). BAR-RMA: 645 jumps, 252 episodes (170 in play), 214 away-and-back excursions, 249 s of excursion (146 s in play), median 0.72 s / max 5.9 s. Amateur: 446 jumps, 213 episodes (130 in play), 116 excursions, 117 s (50 s in play), median 0.60 s / max 5.6 s. Frames looked at: BAR-RMA 70:39.36 (path leaves the ball at a midfield player for a still ball at the right goal line, `j_rma_4239.jpg`); 26:51.16 → 26:51.44 (a ball beyond the far touchline by the boards, `j_rma_1611.jpg`); 4 random in-play excursions (70:38.08, 74:26.76, 89:18.04, 92:18.16) all on other objects (`exs_rma.jpg`); warm-up balls at 61:49, 67:22, 71:09. Amateur 88:05.75 and 88:06.28-88:06.41 on blue #12's boot during a duel (`j_ama_5285.jpg`); spare balls by the subs' tent 90:01-90:27. Knock-on events: THROW_IN at 46:41.0 "placed" on a ball among photographers (no throw happened); GOAL_KICK at 59:26.2 placed on a ball behind the goal line (the goal kick itself was real). 1,945 (BAR-RMA) and 6,444 (amateur) consecutive-frame ball speeds > 40 m/s.
- **Impact:** the 2D ball teleports about twice a minute on BAR-RMA; possession evidence and changes land in the wrong place; false out-of-play cues and restarts; ball speed/distance figures distorted.
- **Recommended fix:** (1) switch cost >= max(START, c·distance/MAX_SPEED), or require a gap >= distance/MAX_SPEED between stretches; (2) penalise off-pitch peaks near non-players; (3) a whole-match set of still ball-like things removed before decoding — for a fixed camera a per-pixel static mask; (4) add the timestamps above to `tools/ballnet_bench.py` as regressions.
- **Dependencies:** none (BAL-02 handles airborne balls).
- **Acceptance criteria:** in-play excursions down >= 90% on both matches; none of the listed timestamps shows the ball on the wrong object; BallNet test/validation scores drop <= 1%.

<a id="bal-02"></a>
#### BAL-02 — No ball height: an airborne ball is projected far off on the ground
`Confirmed defect (design limit, measured effect) · P1 for an airborne flag, P3 for 3D · Medium / Research-heavy · Phase 3 · both, worst on low cameras · fixed cameras: yes (low poles make it worse)`
- **Location:** `soccer/ball_track.py` `velocities()`/`forecast` ("a ball in the air is not modelled"); the ground homography position is used by possession reach, `possession.py` `excursions()` and `gamestate.classify_restart`.
- **Evidence:** amateur 65:26.89: ball in the air above a white player at the far touchline placed at (46,-9) m; 0.3 s later (47,13) at her feet — a 22 m error (`exs_ama.jpg`). Projection factor Hc/(Hc-h): Veo (~5 m) a ball 2.5 m up doubles its distance; BAR-RMA (27.7 m) x1.1 at 2.5 m, x2.2 at 15 m. In play, positions > 1.5 m off the pitch: BAR-RMA 1.9% (1.5% observed), amateur 3.2% (2.1% observed); > 5 m off: 34 s and 45 s (mix of airborne and BAL-01). CAL (merged CAL-12): no height handling anywhere in `soccer/registration.py` `remap_frames`, `ball_path.py`, `ball_track.py`; amateur 5.0 m camera: a ball 2 m up at 30 m lands 20 m too far and above 5 m has no ground point at all; BAR-RMA: 3 m up at 70 m lands 8.5 m too far; ball speeds > 40 m/s over 0.2 s on 2.61% (146 s, BAR-RMA) and 4.50% (190 s, amateur) of placed-ball frames.
- **Impact:** false out-of-play cues; wrong possession reach; throw-ins unrecognisable (BAL-03); wrong pass/shot lengths; 2D ball drawn off the pitch.
- **Recommended fix:** flag airborne stretches (impossible ground speed/acceleration, image parabola, ball rising from a foot); exclude flagged positions from reach/out-of-play/restart logic and draw them as "in the air"; later fit 3D ballistic arcs between ground contacts with the known camera.
- **Dependencies:** BAL-01.
- **Acceptance criteria:** >= 90% of 50+ hand-labelled lofted balls flagged with < 5% false flags; off-pitch in-play observed positions down >= 70% with no real out-of-play spell lost.

<a id="bal-03"></a>
#### BAL-03 — Throw-ins are almost never recognised
`Confirmed defect · P1 · Medium–High · Phase 3 · both · fixed cameras: yes`
- **Location:** `fullmatch/gamestate.py` `classify_restart` 304-322 (verified): a throw-in needs a still ball (0.6 s) within `PLACE_SLACK_M` (2.5 m) of a touchline.
- **Evidence:** whole-match THROW_IN: BAR-RMA 5, amateur 3 (matches normally have dozens — external expectation, not measured here). BAR-RMA 11:13.6, 11:20.8, 98:54.8, 99:53.2 plausible; 46:41.0 false (ball among photographers, `det_rma_a.jpg`). `outs.py` found 105 spells in BAR-RMA with the ball beyond a line >= 0.4 s (63 at touchlines); only 38 had any restart event within 40 s. A ball held overhead at 2.2 m projects ~9.6 m beyond BAR-RMA's far touchline and 3.8 m inside the near one (outside the slack); tens of metres on the Veo. BAR-RMA 21:23-21:30: a Barça player at the near touchline after the ball went out; state POSSIBLE_STOPPAGE, no restart (probable throw-in, `ti_rma.jpg`).
- **Impact:** set-piece counts, possession sequences, out-of-play time and coaching restarts are wrong.
- **Recommended fix:** type each restart from where the ball crossed the line on the ground (airborne points ignored) and who touched it last; confirm with the layout (a player on/behind the line, others waiting, first touch inside); optionally pose (arms up); drop the still-ball requirement.
- **Dependencies:** BAL-01, BAL-02.
- **Acceptance criteria (proposed):** recall >= 80%, precision >= 90% within ±3 s on hand logs.

<a id="bal-04"></a>
#### BAL-04 — Corners and goal kicks are mostly missed or typed UNKNOWN_RESTART
`Confirmed defect · P1 · Medium · Phase 3 · both · fixed cameras: yes (far-corner calibration stays the limit)`
- **Location:** `classify_restart` 311-320 (verified): a corner needs the ball within `CORNER_M` (4 m) of a corner with no calibration slack; a goal kick is refused when more than `GOAL_KICK_BOX` (4) players are in the box — Law 16 (2019) allows the kicking team inside; a moving ball at the restart gives UNKNOWN.
- **Evidence (`setpieces.py` + frames):** BAR-RMA corners: 3 detected (34:25.4, 56:22.8, 81:49.5, all correct); missed 18:06-18:26, 25:56, 63:01 (the corner before Barça's goal), 83:03, 85:18; 51:20 → UNKNOWN ("placed at (-2,19)"): at most 3 of 9 typed (`corners_rma_a/b.jpg`). Amateur corners: 0 detected; 42:08 → UNKNOWN ("placed at (99,8)", 6-8 m from the corner); 75:50, 81:27, 98:31 missed (`corners_ama_a/b.jpg`). BAR-RMA goal kicks: 5 detected, all correct; missed 22:14, 75:59, probably 26:40; 15:12 → UNKNOWN "5 players in that penalty area (not a goal kick)" (`gk_rma.jpg`). Amateur 21:05.86: ball on the goal-area line, nobody near, blue player kicks at ~21:08 — no event, IN_PLAY with team A possession (`st_ama_1265.jpg`). UNKNOWN_RESTART totals 8 (BAR-RMA), 13 (amateur), mostly "the ball moving". Team attribution (CVA): the amateur state has GOAL_KICK A at 73:55 and GOAL_KICK B at 74:03, both with the ball at x = 6 m — team A's goal in the second half — so one is credited to the wrong team; the penalty review then cites "a Team B goal kick at 74:03".
- **Impact:** set-piece analytics, coaching set-piece moments and possession restarts are wrong.
- **Recommended fix:** type from the line crossed + last touch; confirm with the layout (crowd in the box + taker at the arc; keeper at the 6-yard box with opponents outside); scale tolerances by local calibration uncertainty; replace "<= 4 in the box" by "no opponent inside the box".
- **Dependencies:** BAL-01, BAL-03, last touch from possession.
- **Acceptance criteria (proposed):** recall >= 85%, precision >= 90% (±3 s), <= 10% of restarts UNKNOWN.

<a id="bal-05"></a>
#### BAL-05 — Dead ball is labelled IN_PLAY whenever no dead-ball cue is seen
`Confirmed defect (rate roughly measured) · P1 · Medium · Phase 3 · both · fixed cameras: yes (a better cue exists there)`
- **Location:** `fullmatch/gamestate.py` `_timeline` 713-781: IN_PLAY is the default unless a possession dead spell, walking < 1 m/s for >= 10 s, or a blind picture.
- **Evidence:** BAR-RMA 87:24-87:36 substitution (board up at 87:28.00, players standing) is IN_PLAY until 87:36.2 (`st_rma_5250.jpg`); missed corners 63:01, 83:03, 85:18 inside IN_PLAY; amateur goal kick 21:05.86 IN_PLAY. Random 24-frame IN_PLAY samples: 1 dead-ball frame in each match. Whole-match shares: BAR-RMA IN_PLAY 72.6%, POSSIBLE_STOPPAGE 16%, stoppage 11.5% (professional matches typically have the ball in play well under 70% of the time — external expectation); amateur IN_PLAY 55.2%, possible 17.4%, stoppage 15.4%, halftime 12.1%. The A/contested/B estimate gives the substitution stoppage as "B 85%" at 87:30.44.
- **Impact:** possession shares and time-in-play distorted; open-play masks include dead balls; coaching moments cut from set-piece waits.
- **Recommended fix:** ball-independent cues (collective deceleration, set-piece layouts, referee position, players walking to a touchline); walking thresholds per age/level; on fixed full-pitch views the collective speed of all players as the main cue; keep suspected stoppages "unknown" instead of assigning them to a team.
- **Dependencies:** BAL-03, BAL-04.
- **Acceptance criteria (proposed):** live/dead frame accuracy >= 90%; recall of dead spells > 5 s >= 85% on a hand-labelled timeline.

<a id="bal-06"></a>
#### BAL-06 — Substitution events are unreliable
`Confirmed defect · P2 · Medium · Phase 3 · both · fixed cameras: yes (fixed view removes panning false triggers)`
- **Location:** `fullmatch/gamestate.py` 476-512: pairs a fragment ending within 15 m of halfway and 8 m of a touchline with a new one starting there in the same stoppage; the incoming fragment may start up to 30 s before the outgoing one ends.
- **Evidence:** BAR-RMA's three SUBSTITUTION events are all false (`sub_rma.jpg`): 29:47.6 and 29:48.8 during a crowd incident at the touchline; 32:55.2 during live play. The real substitution (board up 87:28.00) gave no event. Amateur team-B events at 26:30.9-26:31.3 plausible (about five white players run on at 26:32, `sub_ama.jpg`); 79:33 and 82:20 not checked.
- **Impact:** minutes played, roster, identity joins and per-player coaching are wrong.
- **Recommended fix:** decide at person level (a team's person never seen again + a new person of that team appears on the bench side and plays > N min); check the count stays <= 11; ask the coach to confirm (line-up/sub entry, see TRK).
- **Dependencies:** stable identities (Phase 2).
- **Acceptance criteria (proposed):** recall >= 80%, precision >= 90% (±60 s) against team sheets; no events during live play.

<a id="bal-07"></a>
#### BAL-07 — Goal times are 5-9 s late on 4 of 7 goals, so goal breakdowns describe play after the goal
`Confirmed defect · P0 (headline feature visibly wrong) · Low–Medium · Phase 3 · both · fixed cameras: yes` (merges COA-01)
- **Location:** `fullmatch/gamestate.py` `_goal_time` 607-631: starts from the LAST sighting of the ball in the goal mouth, walks back only over gaps <= 0.3 s; strike back-dating needs sightings <= 0.45 s apart. Used by `soccer/moments/goals.py`, `goal_story.py` (phases, strike) and the card header / "Watch ... paused on the goal" button (`coaching.js` `kmGoalCaption`, `kmGoalWatch` use `g.t`).
- **Evidence:** detected vs hand-found: BAR-RMA 40:58.6 vs 40:58 (+0.6 s); 63:18.2 vs 63:09 (+9.2); 89:37.4 vs 89:29 (+8.4); amateur 16:48.7 vs 16:41 (+7.7); 69:32.1 vs 69:25 (+7.1); 76:37.9 vs 76:38 (-0.1, penalty); 78:34.5 vs 78:29 (+5.5). All 7 goals found with the right team. Frames (COA): keeper down at 63:10.2, scoreboard already 1-1 at 63:17.4 with players walking out of the box; keeper down 89:29.2, bench running on 89:31, scoreboard 1-2 at 89:37.4 during celebrations; amateur keeper on the ground 16:42.5, players walking back 16:44-16:48. So BAR-RMA goal 2's breakdown says "struck from outside the box at 63:17" (it was a scramble in the box) and goal 3's "By 89:37, Team B had no outfield player behind the ball" describes the celebrations. The Goal Analysis 2.0 review's own sequence engine already ends goal 2 at 63:08.6 and amateur goal 1 at 16:41.5. UI (UIX-07): card header "Conceded 63:18 · 0 s attack" vs text "scored at 63:08"; "Scored 89:37 · 0 s attack" whose text says the attack "started when Team B lost the ball around 89:37 ... line-breaking pass (89:20)"; amateur header vs text 16:49 vs 16:41, 69:32 vs 69:24, 76:38 vs 76:31, 78:34 vs 78:30; timeline goal-marker clicks land at 16:48.7, 69:32.1, 76:37.9, 78:34.5 — after the goal. Video checks: CVP rated the BAR-RMA goal_story breakdowns of goals 2 and 3 wrong (they are 0.4-0.5 s long and say "struck from outside the box ~29 m", "won it and scored a second later", "8 / 0 behind the ball", "credit the attack"); CVA rated the amateur breakdown layer fully right on 0 of 4 goals — goal 2's breakdown is built from 2 post-goal samples (69:30.6-69:31.1, quality.samples = 2) yet printed in full with an improvement aimed at A-07, and goal 4 claims "28 m from goal at 78:30, nearest 9 m" (giving A the point "strike not closed down") while the ball was in the goal mouth at 78:26.5. The review layer's ball-in times (16:42.5, 69:25.5, 78:31.6) are within ~1-3 s.
- **Impact:** on 4 of 7 goals the card time, paused frame, strike location and part of the blame are wrong; goal markers elsewhere are mistimed; ANALYZE GOAL replays the wrong seconds.
- **Recommended fix:** walk back over that end's mouth sightings until the ball is seen in play elsewhere (a run >= 1 s, > 8 m from the line), then take the strike as the last fast move toward goal before the first entry (line crossing); give the breakdown the review sequence engine's strike time; bump the gamestate VERSION (or fix REL-13 first); show goal time uncertainty.
- **Dependencies:** BAL-01 (ball near the mouth).
  UI side: one goal-time field for header, text and marker; markers seek to goal − 10 s; never print "0 s attack" alongside earlier events. Breakdown side: compute nothing after ball-in; with < 5 s of pre-goal data say "build-up not seen" instead of printing phases and improvement points.
- **Acceptance criteria:** all 11 hand-timed goals (CAN-ISL 4, BAR-RMA 3, amateur 4) within 1.5 s; breakdown strike time = review strike time = card header = marker; every marker click shows the ball before it crosses the line; the paused frame shows the ball going in; none lost.

<a id="bal-08"></a>
#### BAL-08 — Amateur ball coverage is low, with long blind spells at the far goal
`Confirmed defect (measured) · P1 · High · Phase 3 · mainly amateur · fixed cameras: yes, harder on full fixed views (fewer ball pixels)`
- **Evidence (share of in-play frames):** BAR-RMA observed 86.2%, interpolated 8.9%, held at a player 1.0%, extrapolated 0.7%, unknown 3.2%; amateur 68.3 / 16.9 / 1.6 / 1.1 / 12.2%. Amateur blind spells: 37 of 5-10 s (249 s), 9 of 10-30 s (147 s), longest 27.3 s from 23:19.3; BAR-RMA longest 8.1 s. Amateur 24:05.2-24:17.9: a scramble at the far goal then players walking back — the ball never found and the whole spell IN_PLAY (`gap_ama_1445.jpg`).
- **Impact:** possession, far-end events, the replay all suffer.
- **Recommended fix:** full-resolution far-half tiles on fixed views; background-difference candidates (static camera); fine-tune on fixed-camera footage; show coaches the "ball seen in play" figure.
- **Dependencies:** fixed-camera data (VAL-01).
- **Acceptance criteria (proposed):** on held-out fixed-camera venues the ball found within 15 px on >= 85% of visible-ball frames and unknown <= 8% of in-play frames.

<a id="bal-09"></a>
#### BAL-09 — Ball-model quality on the audit matches is partly in-sample
`Confirmed (validation gap) · P1 · Medium · Phase 0 · both`
- **Evidence (project notes):** the single-camera model trained on the first half of this Veo match; the broadcast model v6a on the first 45% of BAR-RMA; the only held-out new venue scored 50/77 on the ball; CAN-ISL dropped 29/47 → 20/47 with the broadcast model (burned-in crest, substitutes' boots).
- **Impact:** the numbers above overstate what a new venue will get.
- **Recommended fix:** freeze a fixed-camera test set of >= 3 venues never trained on; report per venue; retrain on licensed fixed-camera data (REL-02).
- **Acceptance criteria:** a per-venue table on held-out fixed-camera footage with documented training data.

<a id="bal-10"></a>
#### BAL-10 — Possession is accurate where it names a team on the pro match, but amateur coverage is low and the amateur share is biased toward the losing team
`Confirmed defect (coverage and amateur bias; pro accuracy is a strength) · P1 · Medium · Phase 3 · both · fixed cameras: yes` (merges CVA-12)
- **Location:** `soccer/possession_v2.py` (an HMM fitted on Metrica game 3 through a simulated camera).
- **Evidence:** BAR-RMA coverage .767, A/B 33.1/66.9, 158 changes (119 uncertain); estimate A 33 / B 61 / neither 6, "solid". Amateur coverage .462 (53.8% of live time unknown), A/B 64.8/35.2, 94 changes (76 uncertain). By eye on 24 random in-play frames per match: BAR-RMA 15 of 17 named frames agree, 2 can't be judged, 0 contradicted; of 5 unknown, 4 loose balls and 1 the dead ball at 87:30. Amateur 6 of 9 named agree, 2 can't be judged, 1 doubtful (83:41.95); one "free" at 27:07.86 should be B; 6 of 14 unknown frames show a clear team on the ball. 8 sampled BAR-RMA changes: 5 plausible, 3 can't be judged, none clearly wrong. The amateur 65/35 for the team that lost 0-4 matches raw nearest-player counts (A 3,919 vs B 1,737; `teamnear.py`) — but CVA found it biased: the coaching report gives A 67% from 923 s and 502 s of 3,286 s live (named on 16%); in B's attacking windows a team is named on only 5-23% of samples and almost always A (22% vs 1%, 11% vs 1%, 5% vs 0%); when a B player had the ball on video (14:06-14:13, 25:56, 26:04-26:06, 26:19, 26:38) the estimate says "dead" or "unknown" (the live play near A's box is classed as a possible stoppage, CVP-10); the tracked ball was in B's attacking half 75% of the first half and 65% of the second.
- **Impact:** amateur possession figures rest on less than half of live time; constants never checked on real fixed-camera footage.
- **Recommended fix:** hide the share (or show it as "not enough data") below ~50% coverage and always show coverage beside it; fix the live/dead classification in attacking spells (CVP-10); raise coverage via BAL-01 and BAL-08; validate/re-fit on hand-labelled fixed-camera windows (and DFL open data); raise the coverage floor for per-period shares (30 s minimum is too low).
- **Acceptance criteria (proposed):** >= .93 team accuracy at >= .70 coverage; change F1 >= .70 at ±2 s.

<a id="bal-12"></a>
#### BAL-12 — Goals are inferred only from a following kick-off
`Suspected issue (code; not seen in these matches) · P2 · Medium · Phase 3 · both`
- **Location:** `fullmatch/gamestate.py` 41-44, 437-451.
- **Evidence:** a goal just before the end of a period or a recording cut has no kick-off after it and would be lost.
- **Recommended fix:** a second path: ball in the mouth → long stoppage → end of period or kick-off; send to the coach to confirm.
- **Acceptance criteria:** a synthetic and a real end-of-period goal are found.

<a id="bal-13"></a>
#### BAL-13 — No shot, save, offside, foul or card events
`Missing feature · P2 (shots/saves), P3 (rest) · Medium / Research-heavy (offside) · Phase 3 · both` (feeds COA-18)
- **Location:** gamestate EVENTS; the 13 FOUL_OR_WHISTLE_STOPPAGE events in BAR-RMA all say "the foul is not seen".
- **Recommended fix:** shots = fast ball toward a goal mouth from <= 35 m after a touch; saves = keeper at the ball after a shot; offside later.
- **Acceptance criteria (proposed):** shot recall >= 80%, precision >= 85% (±2 s).

<a id="bal-14"></a>
#### BAL-14 — Periods, halftime and attacking direction depend on settings, not detection
`Missing feature · P2 · Medium · Phase 3 · both`
- **Location:** `fullmatch/halftime.py`.
- **Evidence:** the direction cross-check passes (3/3 and 6/6 kick-offs agree) but period starts/ends are never detected; they come from the coach or the plan.
- **Recommended fix:** propose periods from kick-off layouts and players leaving the pitch >= 5 min; ask the coach to confirm.
- **Acceptance criteria:** proposed period boundaries within ±30 s on >= 5 full recordings with warm-ups and breaks.

<a id="bal-15"></a>
#### BAL-15 — After amateur goal 1, a 101 s RESTART_PREPARATION includes apparent play
`Suspected issue · P3 · Low · Phase 3 · amateur`
- **Evidence:** kick-off layout 17:08.4-18:49.8; 17:09-17:16 ball at the centre spot; 17:22-17:55 ball away from the spot, players spread out; 18:01-18:47 ball at the spot again; cannot tell from frames what happened in between (`ko_ama_1.jpg`).
- **Recommended fix:** cap a layout at ~60 s unless players stay still.

<a id="bal-16"></a>
#### BAL-16 — Kick-off event times are 1-2 s late
`Confirmed defect (minor) · P3 · Low · Phase 3 · both`
- **Location:** `fullmatch/gamestate.py` kick-off detection (`kick_offs`).
- **Evidence (CAL fork, frames):** BAR-RMA kick-offs at 16.2, 2856.2 and 3860.2 s — the ball is already 9-17 m from the centre spot at the event time; amateur 1129.8 s — the ball was still on the spot at 1127.49 s and moving at 1128.99 s.
- **Impact:** possession and coaching sequences starting at a kick-off begin late; goal-to-kick-off logic margins shrink.
- **Recommended fix:** back-date the kick-off to the first ball movement from the spot.
- **Acceptance criteria:** kick-off times within 0.5 s of the first touch on all kick-offs of the test matches.

### 11.6 Analytics tab (ANA)

<a id="ana-01"></a>
#### ANA-01 — Per-player analytics are shown as one player's although labels pool several people
`Confirmed defect · P0 (ship only relabelled as positions/fragments) · Medium (display) / High (identity) · Phase 4 · both · fixed cameras: yes`
- **Location:** `fullmatch/intel.aliases_of` → `MatchSamples` (`fullmatch/analytics.py:95-99`) merges all of a person's fragments; `analytics.js:377-382` mentions this only in an "Identity" row. Root cause: TRK-01.
- **Evidence:** see TRK-01 (amateur B-01 = 30 fragments incl. blue-kit opponents at 02:56 and 89:24; BAR-RMA A-02 = shirts #20, #24, #10 and a referee crop; persons "estimated from its place" 27 of 44 and 25 of 31).
- **Impact:** heatmaps, averages, trails, distances and halftime changes mix other players' positions — on the amateur even opponents'.
- **Recommended fix:** until TRK-01 is fixed, present per-player views as position-slot or fragment analytics ("Left-back position", role-based by default — `phase_formations` already estimates roles); a join confirm/split review reachable from the analytics panel; never pool fragments whose team or kit differs; mark labels that fail purity as "mixed/unconfirmed".
- **Dependencies:** TRK-01, TRK-11.
- **Acceptance criteria:** on hand-labelled fragment truth each player label covers one human >= 95% of its observed time (proposal); no label pools both teams.

<a id="ana-02"></a>
#### ANA-02 — Real players missing from the player list; one player's match split across entries; cluttered team maps
`Confirmed defect · P1 · Medium · Phase 4 · both`
- **Location:** `match.js:1092-1100` (a person with display '' is `confirmed: false` and left out of the list); `match.js:1156-1177` (one label held by several people listed several times with spans); `drawn_averages` draws every analysable person on team maps.
- **Evidence:** BAR-RMA hidden unlabelled people: A-P008 (2,295 s, 81% of the first half, never co-present with A-P099 the second-half "A-01", RMA's left-back in the role output), A-P121 (67% of the second half), B-P169 (46%), B-P017 (35% of the first half). Labels held by several people: "A-01" = P002 + P099; "A-10" = P009 + P116 + P285; A-03, A-04, A-08, A-09, B-04, B-06, B-08 each have two holders. Team average maps BAR-RMA first half: 16 markers for A, 17 for B. Amateur: team A has no analysable goalkeeper; GK-B seen 52 s and 104 s. UIX-15 in the page: BAR-RMA team A has 18 list entries for 11 places (A-01 x2, A-08 x2 overlapping, A-09 x2, A-10 x3); the default selection "A-01 · 00:15-41:11" shows "Not seen in this half" for the second half; the amateur list has no GK-A entry.
- **Impact:** a coach cannot get one player's match; some starters are invisible; team maps are cluttered.
- **Recommended fix:** after TRK-01 one entry per player; until then list unplaced high-coverage people as "Unnamed Team A player (seen 38 min)" with name/merge actions; at most one marker per slot per half on team maps.
- **Dependencies:** ANA-01, TRK-11.
- **Acceptance criteria:** every person with >= 10% coverage of a half is selectable; team maps show no more markers than players used; each starter has one entry.

<a id="ana-03"></a>
#### ANA-03 — "Distance observed" and speeds are inflated by unfiltered position noise
`Confirmed defect · P1 · Medium · Phase 4 · both · fixed cameras: yes (likely worse for far-side players)`
- **Location:** `soccer/analytics.py:57` (`SMOOTH_WINDOW` 0.14 s); `:376-398` (trail metres = length of that path); `analytics.js:372-374` (shown with no caveat).
- **Evidence (merges CAL-10):** the analytics read the raw positions (`soccer/analytics.py:17-22` states the stabilized stream is not used; `fullmatch/analytics.SampleStore.add` stores raw x/y) while the 2D board draws the stabilized stream (`tactical.js:9-13`). CAL (`audit/cal/jitter.py`, `distance.py`, `stab.py`): raw frame-to-frame steps > 10 m/s 2.66% (BAR-RMA) / 14.96% (amateur); wobble p99 0.58 / 2.04 m; median metres per observed minute — app rule 138 / 157, same paths sampled once a second 108 / 86 (1.26x / 1.83x), stabilized stream 116 / 124, raw 175 / 426; the stabilized stream has only 0.01% / 0.24% of steps > 10 m/s. ANA (`audit/ana/players.py`, outfield players > 300 s joined): median drawn path m/min — pro 148 / 143 (1st/2nd half), amateur 172 / 166; after 1 s smoothing 121 / 115 and 104 / 99; drawn ÷ 1 Hz-resampled 1.19 / 1.24 (pro), 1.52 / 1.53 (amateur); p99 speed (median over players) 9.3-9.6 m/s (pro) and 13.2 m/s (amateur); ~3% of amateur joined time faster than 9 m/s. BAR-RMA keepers: GK-B 143/129 m/min drawn vs 78/75 smoothed; GK-A 82/74 vs 56/44. `jitter.py`: position noise against a 1 s average 0.19 m (pro), 0.35 m (amateur); the 0.14 s smoothing barely reduces it. A-02 "5,307 m first half" = 155 m/min of observed time. RES: published optical tracking errors on distance vary widely; high-speed distance is > 40% off even for professional systems.
- **Impact:** coaches will read it as distance covered; any sprint/top-speed metric built on these samples would be wrong.
- **Recommended fix:** build the analytics samples from the stabilizer's observed points (one path for board and analytics) or a dedicated smoother (constant-acceleration Kalman + RTS backward pass, bounded acceleration, noise from the registration sigma); speeds over windows >= 0.5 s; hide the metres or label them "approximate" until validated against GPS/LPS.
- **Dependencies:** ANA-01; GPS/LPS truth or Metrica with a noise model.
- **Acceptance criteria (proposed):** distance within ±5% of GPS per half at >= 90% coverage; peak speed within ±0.5 m/s.

<a id="ana-04"></a>
#### ANA-04 — Coverage and "reliable time" divide by time that is never analysed
`Confirmed defect · P2 · Low · Phase 4 · both`
- **Location:** `soccer/analytics.py:228-236` divides by t1-t0 while `fullmatch/analytics.py:107-110` keeps only countable samples (`gamestate.py:802-807`); `team_shape._aggregate` (`team_shape.py:584-610`) divides by the whole range incl. dead ball, shown as "Reliable time" / "Measured time" (`teamshape.js:660,691`); `analytics.py:236` returns `low = False` for zero samples.
- **Evidence (`eligible.py`):** countable (movement) share: BAR-RMA 92% / 85% of each half; amateur 86% / 79%; amateur full range incl. a 12-min halftime 73% — so a player seen in every countable frame shows 73%. BAR-RMA team A "Reliable time 38%" over the whole match.
- **Impact:** coverage understated; "low coverage" warnings fire too often; empty halves not flagged.
- **Recommended fix:** divide by countable (or open-play) time inside the range, shown as "seen 31 of 44 min of play"; flag empty halves.
- **Dependencies:** BAL-05.
- **Acceptance criteria:** synthetic full visibility gives 100%; unit tests for both paths.

<a id="ana-05"></a>
#### ANA-05 — "Samples excluded" on a player panel is a match-wide count
`Confirmed defect · P3 · Low · Phase 4 · both`
- **Location:** `analytics.js:335,375` ← `analytics.py:497` ← `fullmatch/analytics.py:88`.
- **Evidence:** every player shows 1,341 on BAR-RMA (1,155 off-pitch + 186 clipped) and 21,145 on the amateur.
- **Recommended fix:** count per person and range, or remove the row.

<a id="ana-06"></a>
#### ANA-06 — Team shape and formations assume 11-a-side
`Confirmed defect · P1 (youth product) · Medium · Phase 4 · youth/amateur · fixed cameras: yes`
- **Location:** `expected: {A: 11, B: 11}` hard-coded in `fullmatch/routes.py:896` and `match.js:1117`; `team_shape.py:170` (outfield default 10); `:666-667, 716-721` (templates only for 10 and 9 outfield); `team_shape.py:1625-1631` and `server.py:546-547` (lineup 7-10 only); the match format in `coaching_settings.json` is never read.
- **Evidence:** for 7v7 or 9v9 `candidates()` returns nothing, so every window is "lineup" (no formation); "complete" width needs 10 outfield observed; 6 or 8 outfield cannot be entered.
- **Impact:** the common youth formats get no formations and unreachable reliability thresholds.
- **Recommended fix:** outfield count per team from the match setup (4-10); composed templates for 6 and 8 outfield (e.g. 2-3-1, 3-2-1, 2-1-2-1; 3-3-2, 3-2-3, 2-3-2-1); scale `reliable_min` with the lineup.
- **Dependencies:** ANA-18; small-sided fixed-camera footage with formation labels.
- **Acceptance criteria:** a synthetic 9v9 (8 + GK on 70x50 m) is classified and reaches "complete" with 8 observed.

<a id="ana-07"></a>
#### ANA-07 — The coach's team-shape settings are ignored in a full match
`Confirmed defect (code) · P2 · Low · Phase 4 · both`
- **Location:** lineup/label/direction forms (`teamshape.js:696,699,725-731`) post to `server.py:534-607` (writes the video-level `team_shape.json`); `fullmatch/routes.py:903-904` builds the team shape with `clean_settings({'direction': direction})` only; its cache key (:873) ignores settings.
- **Impact:** a red-card lineup change or a formation correction is silently lost.
- **Recommended fix:** a match-scoped settings file read by `match_shape` and part of its cache key, or hide the forms in a full match.
- **Acceptance criteria:** "B: 9 outfield from 60:00" applied after a reload.

<a id="ana-08"></a>
#### ANA-08 — "Observed + estimated" mode offered in a full match always fails
`Confirmed defect · P3 · Low · Phase 4 · both`
- **Location:** `teamshape.js:128` hides the selector only on the Formation tab; `fullmatch/routes.py:863-864` raises "A full match has observed team shapes only" (404).
- **Recommended fix:** hide it in match mode or implement it.

<a id="ana-09"></a>
#### ANA-09 — Width/depth averages are shown from seconds of data
`Confirmed defect · P2 · Low · Phase 4 · mostly amateur · fixed cameras: partial views would still hit this`
- **Location:** `teamshape.js:647-660`; `team_shape.py:584-605`.
- **Evidence:** amateur team A "Average width 32.4 m · depth 29.9 m" from a reliable share of .002 (~12 s), second half none; team B 27.6 / 25.3 m from .003.
- **Recommended fix:** show an average only with >= 5 min of reliable time and >= 10% of open play (proposal); otherwise "Not enough of the team in view".
- **Dependencies:** ANA-04.
- **Acceptance criteria:** the amateur shows no average; BAR-RMA still does.

<a id="ana-10"></a>
#### ANA-10 — Analytics and Coaching compute the same quantities differently and contradict each other
`Confirmed defect · P1 · Medium · Phase 4 · both`
- **Location:** `soccer/team_shape.py` (width/line tabs and phase numbers) vs a separate role engine in `soccer/moments/report.py:507-545`; the Ball possession tab vs `report.coverage`.
- **Evidence:** RMA back line with/without the ball 32.5 / 32.9 m (Analytics) vs 25.9 / 30.7 m (Coaching); BAR back line without the ball 46.0 vs 51.4 m; BAR formation 4-3-3 with the ball (clear), 4-2-3-1 without (likely), "over time" 4-3-3 for 2,235 s (Analytics) vs "3-4-3 33%, 4-3-3 15%, 5-2-3 10%" (Coaching); Coaching gives RMA "4-5-1", not a template in Analytics; amateur team A Analytics declines ("insufficient" for 5,940 of 5,985 s) while Coaching says "3-4-3 29%"; share of play with known possession 46% (amateur) / 77% (BAR-RMA) in Analytics vs "named on 16%" / 62% in Coaching. UIX-06, possession for BAR-RMA team A in one match: 34% (2D tab, "coverage 82% · limited"), 33% / contested 6% / 61% "Solid estimate" and resolved-only 33/67 (Analytics), "Contested 0%" a few lines lower (coverage table), "32% ... (62% of the live play)" and "Team A 17:26 (17%) · Team B 35:18 (35%)" (Coaching); amateur team A 63% (2D, coverage 48%), 57% (Analytics estimate), 65% (resolved-only, coverage 46%), 67% (Coaching, "16% of the live play").
- **Impact:** contradictory claims about the same team in the same match destroy trust.
- **Recommended fix:** one team-shape and possession service with one definition per metric; Coaching cites Analytics numbers and their confidence; one formation vocabulary and the same coverage gates.
- **Acceptance criteria:** a fixture test asserts the shared metrics are identical on both tabs; possession equal to ±0.5 pp in the 2D tab, Analytics and Coaching for the full match, each half and a custom range (one headline definition and one coverage definition; the second "contested" renamed or dropped).

<a id="ana-11"></a>
#### ANA-11 — Turnover counts are shown as facts although most are uncertain
`Confirmed defect · P1 · Low (display) / Research-heavy (accuracy) · Phase 4 · both`
- **Location:** `possession_stats.js:696-715` shows totals by third; `won.high` is sent (`possession_v2.py:1447-1471`) but never displayed.
- **Evidence:** BAR-RMA 158 changes, 39 high and 119 uncertain ("Ball won 81" for team A, 20 high); amateur 94 changes, 18 high, 76 uncertain; README: possession-change F1 .59-.69 on held-out Metrica games.
- **Recommended fix:** count only confident changes or show "81 (20 confirmed)"; hide the table when under half are confident; validate before showing counts by third.
- **Dependencies:** BAL-10.
- **Acceptance criteria:** shown changes reach precision >= 0.85 on truth (proposal).

<a id="ana-13"></a>
#### ANA-13 — The possession estimate is unvalidated, labelled "solid", and shown beside a second headline number
`Suspected issue · P2 · Medium (truth data research-heavy) · Phase 4 · both`
- **Location:** `possession_v2.py:1258-1588` (estimate and its levels); `possession_stats.js:592-625` (estimate beside the main card).
- **Evidence:** BAR-RMA estimate 33 / 6 / 61 "solid" because .767 of in-play time is "resolved" — yet only .371 is observed (.358 inferred); main card 33.1 / 66.9. Amateur estimate 57 / 8 / 35 beside a main card of 64.8 / 35.2. Validation so far: a masking self-consistency test and held-out accuracy .962 at much lower coverage (.338); no possession truth for either match.
- **Recommended fix:** validate against event truth; set the level thresholds from measured error (e.g. "±4 pp"); one headline.
- **Dependencies:** BAL-05, BAL-10.
- **Acceptance criteria:** within ±5 pp per half on >= 3 truth matches (proposal); one headline.

<a id="ana-14"></a>
#### ANA-14 — "Possession sequences" and "possession spells" are near-duplicate counts that disagree
`Confirmed defect · P3 · Low · Phase 4 · both`
- **Location:** `possession_stats.js:944-945` and `:717-724`.
- **Evidence:** BAR-RMA team A 126 sequences vs 141 spells (both ~8.2 s), team B 137 vs 158; amateur A 130 vs 172, B 118 vs 138.
- **Recommended fix:** one definition.

<a id="ana-15"></a>
#### ANA-15 — One player listed in two roles
`Confirmed defect · P3 · Low · Phase 4 · both`
- **Location:** `teamshape.js:802-804`; role holders chosen independently per role.
- **Evidence:** BAR-RMA Barcelona with the ball (clear): "LB B-03 (.35), LCB B-03 (.38)".
- **Recommended fix:** one-to-one role assignment (Hungarian matching); unit test.

<a id="ana-16"></a>
#### ANA-16 — The "Over time" formation strip is fragmented
`Confirmed defect · P3 · Low · Phase 4 · both (mostly a panning-coverage effect)`
- **Location:** `team_shape.stabilize` — `MIN_SEGMENT_SECONDS` applies only between two evidence periods (`:686`, `:892-956`).
- **Evidence:** BAR-RMA 45-56 periods per half per team, 21-27 "insufficient"; named periods 5-235 s; team A shows 8 different labels.
- **Recommended fix:** merge across short gaps, a minimum duration everywhere, per-15-minute blocks.
- **Acceptance criteria:** no named period under 30 s.

<a id="ana-17"></a>
#### ANA-17 — Width, depth and defensive line are not split by phase; "possession not available" is hard-coded
`Confirmed defect + missing feature · P2 · Medium · Phase 4 · both`
- **Location:** `teamshape.js:692` always shows "Context: Positional (possession not available)"; no phase split in `width_depth_series` or `defensive_line`; trend in `line_summary` (`:1566-1601`).
- **Evidence:** possession exists for BAR-RMA and the formations already use it; RMA width 41.9 m overall but 50.2 m with the ball and 36.2 m without; the trend row reads "retreating -9.5 m" (A) and "advancing +9.9 m" (B) over 95 minutes.
- **Recommended fix:** split by phase with the same estimate; remove the hard-coded row; per-half / per-15-minute values instead of a trend line.
- **Dependencies:** ANA-10, BAL-05, ANA-13.
- **Acceptance criteria:** values equal the Formation tab's phase numbers.

<a id="ana-20"></a>
#### ANA-20 — No camera-coverage mask on the maps
`Missing feature · P2 · Low · Phase 4 · both · fixed cameras: yes (especially partial fixed views)`
- **Location:** `analytics.js` drawing; the per-frame view polygon already exists in `frames.json.gz`.
- **Evidence:** median view is 58% of the pitch (pro) and 34% (amateur).
- **Impact:** "never went there" cannot be told from "never seen there".
- **Recommended fix:** shade cells by how often they were in view (for a fixed camera this is almost constant per venue).

<a id="ana-21"></a>
#### ANA-21 — No minutes played or substitutions per player
`Missing feature · P2 · Medium · Phase 4 · both`
- **Location:** `analytics.js:344-383` shows "Observed duration" only.
- **Evidence:** the game state has 3 (pro) and 6 (amateur) substitution events (unreliable, BAL-06) but no per-player minutes.
- **Recommended fix:** on-pitch spans per confirmed player from line-up/substitution data (TRK-11, BAL-06).
- **Dependencies:** ANA-01, TRK-11, BAL-06.
- **Acceptance criteria:** within ±1 minute of truth.

<a id="ana-23"></a>
#### ANA-23 — Camera-view selection bias in observed averages (follow-cam footage)
`Suspected issue · P3 · Medium · Phase 4 · follow-cam only · fixed cameras: no (does not apply to fixed full views)`
- **Location:** `analytics.average`, `heatmap`.
- **Evidence (`bias.py`, re-weighting each player's average x by how often the camera looked at each half):** BAR-RMA median shift -0.1 m, 2 of 33 players move >= 3 m; amateur median +0.5 m, 9 of 23 move >= 3 m; worst A-06 (P003) seen 19% with the view on its own half vs 43% on the other — average 50.4 → 42.5 m.
- **Recommended fix:** show coverage by view and warn when lopsided; for fixed cameras use the ANA-20 mask.

<a id="ana-24"></a>
#### ANA-24 — Custom ranges in raw seconds; no half presets on Team shape
`Confirmed defect (UX) · P3 · Low · Phase 4 · both`
- **Location:** `index.html:202` ("From (seconds)"); possession tab accepts mm:ss; "Current 5 minutes" aligned to video time (`analytics.py:409-412`).
- **Evidence:** to see BAR-RMA's second half a coach must type 2851-6004.
- **Recommended fix:** mm:ss or match-clock input; presets for each half and each 15 minutes; one shared range across tabs.

<a id="ana-25"></a>
#### ANA-25 — No transitions analytics
`Missing feature · P3 · Medium · Phase 4 · both`
- **Recommended fix:** regains within 5/10 s, time to regain, where regains happen — on confident changes only.
- **Dependencies:** ANA-11, BAL-05, ANA-13.

<a id="ana-26"></a>
#### ANA-26 — Physical metrics (sprints, top speed)
`Future enhancement · P3 · Medium · Phase 8 · both · fixed cameras: yes (continuity helps)`
- **Evidence:** p99 speeds today 9.3-9.6 m/s (pro), 13.2 m/s (amateur) — noise.
- **Recommended fix:** after ANA-03, age-banded speed zones, sprints, peak speed, validated against GPS.
- **Acceptance criteria (proposed):** peak speed ±0.5 m/s; high-speed distance ±10%.

### 11.7 Coaching engine and reports (COA)

<a id="coa-02"></a>
#### COA-02 — One goal card holds two goal engines that contradict each other
`Confirmed defect · P1 · Medium · Phase 5 · both · fixed cameras: yes`
- **Location:** `coaching.js:4620-4637` (`kmGoalCardV2`) renders the review (`grCard`) and the breakdown timeline in one card; `soccer/moments/report.py:703-714` attaches both.
- **Evidence (BAR-RMA conceded goal 2, report A):** the breakdown says the ball was struck "from outside the box at 63:17" (header 63:18), finding `organised_beaten` — "the defence was in place ... no clear defensive mistake, credit to Team B's attack", pointer "Structure held: review the last action"; the review on the same card says "Team B scored at 63:08" with a "finish from inside the box", key moments "Beaten with no cover behind (62:50)" (tactical organisation error) and "Run not tracked (63:07)". CVP (merged CVP-02): on goal 3 the review summary says the attack "started when Team B lost the ball around 89:37" while its own key moments run 89:17-89:27; CVP rated the goal_review replays "partly right" on all three goals (times and places right on goal 2) and the goal_story breakdowns wrong on goals 2 and 3.
- **Impact:** the coach reads opposite verdicts on the same goal.
- **Recommended fix:** one goal model — the review's sequence engine supplies window, strike, phases and verdicts; the timeline is derived from it; a consistency test across the card's parts.
- **Dependencies:** BAL-07.
- **Acceptance criteria:** one strike time and one verdict per goal across card, timeline, details and export; automated check finds 0 mismatches.

<a id="coa-03"></a>
#### COA-03 — The 0-100 ratings saturate and do not separate good from poor play
`Confirmed defect · P0 (hide the numbers now) · Research-heavy (hiding: Low) · Phase 5 · both · fixed cameras: yes`
- **Location:** `soccer/moments/performance.py` (module doc 1-43: score = share of decided situations that pass a threshold; `T` 81-94; `LABELS` 74).
- **Evidence:** 23 of the 27 numeric ratings across the four reports are >= 85. The amateur team that lost 0-4 averages 97.8 (team shape 99 "Excellent", positional coordination 99); the 4-0 winner 95.6. BAR-RMA: both teams team balance 100; Real Madrid transitions 100 with 0 concerns; Real Madrid's headline "Strongest: team balance (100)" rests on 46 situations = 4% of live time. Ratings swing between re-runs of the same match: BAR-RMA positional coordination A 69→85, B 47→63; amateur team A 28→99 (that run also at a different level). CVP (merged CVP-14): 13 of 16 BAR-RMA category scores >= 84; Madrid's defensive organisation 94 despite the review's errors on the goal it conceded. CVA (merged CVA-07): the 0-4 loser scores 94-100 in 6 categories with "No rated part ... stood out as a clear weakness"; its defending is not rated at all ("too few clear Team B attacks on Team A's goal") although B scored 4 and attacked A's box for > 2 minutes before the penalty; positive examples include "...then lost it in their own half" (00:57, 02:07, 03:54); the report states "Goals ... do not change a rating".
- **Impact:** destroys trust; no reference to opponent, level or result.
- **Recommended fix:** short term hide grades and labels — show concern rates per 10 live minutes with examples and coverage; real fix: per-level/per-format reference distributions, comparison with the opponent, danger weighting (goals, shots and box entries count), always rate defending for a team that conceded, treat a loss in the own half as a concern, validation against coaches.
- **Dependencies:** COA-24.
- **Acceptance criteria:** rank correlation with coach grades meets an agreed target; ratings use the whole scale; no category "Excellent" where coaches attribute conceded goals to it.

<a id="coa-04"></a>
#### COA-04 — The coaching level moves ratings by up to 78 points while the moments stay the same; age and format change nothing
`Confirmed defect · P1 · Medium · Phase 5 · both · fixed cameras: yes`
- **Location:** `performance.py:81-94` (thresholds by band only); `language.py:45` `BANDS` (levels 1-3, 4-5, 6-7 → three bands); `value.py` `BAND_WEIGHTS`; `report.py:470-504` `_drill` ignores the drill's `age`; `report.py:602` `ageGroup` only a cache key.
- **Evidence (amateur A rebuilt in memory at levels 1/3/5/7, 0 files written):** positional coordination 99/99/37/21; team shape 99/99/94/80; team balance and attacking support 100 at levels 1-3 and "not enough data" at 5-7; the 10 featured moments identical at every level (only wording and drills change); levels 1 and 3 identical; age (U14) changes no content; format scales no threshold.
- **Impact:** the level silently decides between "Excellent" and "Needs work"; youth and small-sided teams are judged on 11v11 distances.
- **Recommended fix:** let level change what is detected and selected; scale thresholds by pitch size and format; use age in drill choice; show the yardstick next to every rating.
- **Dependencies:** COA-03, COA-23, ANA-18.
- **Acceptance criteria:** a documented level matrix; unit tests for format scaling; a coach panel agrees the selections suit each of 3 levels of one match.

<a id="coa-05"></a>
#### COA-05 — Ratings contradict the featured moments and training in the same report
`Confirmed defect · P1 · Medium · Phase 5 · both · fixed cameras: yes`
- **Location:** V2 rules in `performance.py` and V5 detectors + `report.py:926-943` define the same concepts independently.
- **Evidence (Barcelona report):** "Pressing and cover 95: almost always backed up their pressing with cover" while training priority 1 is "Pressing without cover" (from the 35:15 `press_exposed` moment) and the summary says "Worth a look: covering behind the player who presses"; "Transitions 96: almost always reacted well" while training priority 3 is "Slow reactions after losing the ball" (10:18 moment). UIX-11 (Real Madrid report): "Transitions 100 — pressed the ball straight after losing it (07:27)" while the improvement list has "07:29 Slow to get back after losing the ball".
- **Impact:** the same thing is presented as a strength and as the top training need.
- **Recommended fix:** define each concept once; ratings built from the same events as the moments; a contradiction rule in the writing check.
- **Dependencies:** COA-03.
- **Acceptance criteria:** 0 contradictions flagged on the test reports.

<a id="coa-06"></a>
#### COA-06 — "Good attacking option" runs are claimed when the engine's own data says the pass was never on
`Confirmed defect · P1 · Medium · Phase 5 · both · fixed cameras: yes (a full view helps, the logic flaw remains)`
- **Location:** `soccer/moments/detectors/offball.py:287` (a run is "good" if it went behind, between two defenders, opened an option, or between the lines with space); `offball.py:365-366` (the run's "consequence" is a relabel of its geometry with fixed strength .6/.75, so it always clears `value.py:47` `CONSEQUENCE_MIN` = .5).
- **Evidence:** BAR-RMA episodes: 106 unrewarded runs — lane never open (0 s) 78, runner lost separation 59, an opponent within 3 m at the end 33; they qualified by going between two defenders (59), behind the line (30), opening an option (11), between the lines with space (6). Report moments saying "good attacking option": A 26 (lane never open 20, separation lost 15); B 41 (27, 22). Featured 27:30 run: lane open 0.6 s, separation -2.1 m, nearest opponent 2.3 m (`rev_rma/02_*.jpg`) — plausible against Barcelona's high line but borderline.
- **Impact:** positives inflated; text contradicted by the data; the gate cannot filter runs.
- **Recommended fix:** require a measured consequence (lane open long enough while the carrier was unpressed, a defender dragged out, space opened for a team-mate); only say "option" when the lane was actually open; give run rates against the opponent's.
- **Dependencies:** COA-24; ball and possession accuracy (Phase 3).
- **Acceptance criteria:** no "option" text when the lane was open 0 s; precision meets target on 50 coach-labelled runs.

<a id="coa-07"></a>
#### COA-07 — Reports are template-shaped and nearly identical for both teams and both matches
`Confirmed defect · P1 · Medium · Phase 5 · both · fixed cameras: yes`
- **Location:** `value.py:181` `select` (<= 2 moments per kind); `report.py:575-597` `_summary` ("did best" = the `most_common(2)` kinds among strengths, shaped by the per-kind cap); the `coach_words` templates.
- **Evidence:** all four summaries open "what Team X did best was pressing together to win the ball back"; amateur A (lost 0-4) and B (won 4-0) get the same featured mix (press_won x2, interception, support_found, quick_attack, run_unrewarded as strengths; lost_again x2, support_unused x2 as improvements); "pressing won the ball back" is a strength for both teams (14 vs 19 at BAR-RMA, 12 vs 17 amateur); BAR-RMA B 113 moments with 14 distinct pointers (most used 41 times), A 116 with 18 (27 times). CVA (merged CVA-17): both amateur summaries read "what Team X did best was pressing together to win the ball back and reading passes and cutting them out"; both get the same 3 training items; the report's own writingCheck flags 52 of 534 (A) and 69 of 647 (B) sentences as generic and they ship anyway (e.g. "Getting close quickly gave the player on the ball no time." repeated). CVP (merged CVP-13): both BAR-RMA teams get the same summary "did best was pressing together ... making runs into space ... No problem kept coming back" while each report still lists 3 training topics; Barça had 68% of the named possession and Madrid won 2-1.
- **Impact:** the report does not say what distinguished the team or decided the match.
- **Recommended fix:** per-90 comparison against the opponent and a level baseline; rank by effect on the match; situation-specific pointers; summary written from what differed between the teams.
- **Dependencies:** COA-03, COA-06, COA-25.
- **Acceptance criteria:** coaches tell the winner's report from the loser's in a blind test; the two summaries differ; featured pointers repeat <= 3 times.

<a id="coa-08"></a>
#### COA-08 — Training priorities ignore the goals the team conceded or scored
`Confirmed defect · P1 · Medium · Phase 5 · both · fixed cameras: yes`
- **Location:** `report.py:926-943` (training from improvement patterns → improvement moments → positive patterns).
- **Evidence:** the 0-4 loser conceded 4 goals; three of the four breakdowns name second balls not won/cleared (`loose_ball_lost`), the fourth is a penalty; its training is "Giving the ball straight back", "Ball lost with support available" and "Pressing that won the ball back" (a strength).
- **Impact:** the costliest events of the match do not shape the session plan.
- **Recommended fix:** rank training topics by cost (goals → big chances → patterns); group causes across goals.
- **Dependencies:** BAL-07, COA-02, COA-18.
- **Acceptance criteria:** coaches agree the first priority addresses the costliest recurring problem.

<a id="coa-09"></a>
#### COA-09 — The drill library is too thin, and drills are reused for unrelated problems
`Confirmed defect · P1 · Medium · Phase 5 · both · fixed cameras: yes`
- **Location:** `soccer/coaching/drills.json`; `report.py:470-504` and `SKILLS` 65-95.
- **Evidence:** 14 drills (3 at level 7) over 6 skills (pressure-and-cover 5, someone back 3, spread 2, wide-defender support 2, far side 1, back line 1). Only 5 drills used across the four reports: Block Compactness: Shadow to 8v8 x15, 9v9 Wide and Deep Shape x14, 5v4 Defensive Recovery x12, 9v9 Rest-Defence Structure x2, 4v4 Someone Stays Back x2. "Block Compactness" is prescribed for pressing without cover, loose second balls, a goal where the "structure held", tracking runners and a positive pressing pattern; a 9v9-only drill is prescribed to an 11v11 U14 team; "No exercise at level 7" for runs in behind; most goal-review pointers have "no exercise yet"; nothing for finishing, passing/receiving, 1v1, attacking transitions, counter-pressing, set pieces, goalkeeping; the drill `age` field is unused. UIX-12 in the page: BAR-RMA training priorities 1 and 2 are both "Block Compactness: Shadow to 8v8" with identical set-up and points; the amateur (U14 · level 3 · 11v11) priorities 1 and 2 are both "9v9 Wide and Deep Shape", telling the coach to use "the team's normal 9v9 pitch" (source: a U.S. Soccer U11-U12 9v9 document) with points (width, depth, height) that do not address its objective "pass it to a free team-mate". CVA (merged CVA-08): every amateur drill is a 9v9 drill for an 11v11 profile; "5v4 Defensive Recovery" is prescribed for the strength "pressing that won the ball back"; both teams get the same 3 drills; goal 1's pointer says "The drill library has no exercise for this yet."
- **Impact:** training advice is repetitive, sometimes off-topic, and missing for the most common points.
- **Recommended fix:** >= 3 drills per skill per band filtered by age and format; new skills; explicit pointer-kind → skill map; <= 2 problem kinds per drill per report; review the licensing of adapted federation material.
- **Dependencies:** COA-08.
- **Acceptance criteria:** every priority has a drill fitting level, age and format; coaches rate >= 80% of prescriptions relevant (proposed).

<a id="coa-10"></a>
#### COA-10 — The main coaching report cannot be exported; "Export PDF" saves the older v2 report
`Confirmed defect · P1 · Medium · Phase 5 · both` (see REL-25 for analytics export)
- **Location:** `coaching.js:4190-4194` `chrome()` hides the options bar (and the PDF button) while key moments are shown; `fullmatch/routes.py:483-500` `coaching_pdf` renders `mc.report_state` = the v2 report; no export for key moments.
- **Impact:** coaches cannot share the main report; the only export is a different engine's report.
- **Recommended fix:** export the key-moments report (PDF + HTML) with key frames, goal reviews, ratings with coverage and training, using the on-screen text.
- **Dependencies:** COA-02, COA-19.
- **Acceptance criteria:** every on-screen section appears in the export with identical times and labels (snapshot test).

<a id="coa-11"></a>
#### COA-11 — Two coaching engines with different methods are both live
`Confirmed defect · P2 · High · Phase 5 · both`
- **Location:** `soccer/coaching/*` (35,088 lines: segment runs, "Previous report", the PDF) and `soccer/moments/*` (19,095 lines: key moments); `coaching.js` (6,289 lines) serves both (its lines 5 and 82 describe "Two report engines"); the v2 engine judges against professional medians (`coaching.js:94-96`); ~1,680 coaching unit tests across both.
- **Impact:** two answers to "how did we play", an export that differs from the screen, double maintenance.
- **Recommended fix:** one engine for segment and full-match runs.
- **Dependencies:** COA-10.
- **Acceptance criteria:** one report model and one export.

<a id="coa-12"></a>
#### COA-12 — The penalty's "play that won it" is placed at the wrong time
`Confirmed defect (real foul time not established) · P2 · Medium · Phase 5 · amateur · fixed cameras: yes`
- **Location:** penalty path in `goal_review.py`, `goal_story.py`, the penalty layout in `goals.py`.
- **Evidence:** review window 74:00.7-74:08.1 (starting at a goal kick), "Penalty conceded (74:06)", "Team B scored at 76:31". Frames: 74:00.7-74:20 open play with nobody near the ball in the box (`ama_pen_foul`); 74:26-74:43 players packed in the box, a set piece (`ama_pen_box`); 75:00-76:20 a long stoppage (`ama_pen_between`); players lined up on the box edge at 76:31 and 76:38, moving in at 76:41 (`ama_pen_kick`).
  CVA (merged CVA-03): play continues around A's box until at least 75:31 and the state's dead-ball spell starts at 75:31.3, so the foul is after 75:31, not at 74:06; the review cites "a Team B goal kick at 74:03" while the state has goal kicks for both teams (73:55 A, 74:03 B) with the ball at x = 6 m (A's goal in the second half); the kick is at ~76:37.5.
- **Impact:** ANALYZE GOAL plays and blames the wrong seconds; the kick time is ~7 s early.
- **Recommended fix:** the foul = start of the stoppage that ends in the penalty layout (search the 10 s before it); the kick = the moment the ball leaves the spot.
- **Dependencies:** BAL-07.
- **Acceptance criteria:** the foul window contains the incident; kick time within 1 s; more penalties needed to test.

<a id="coa-13"></a>
#### COA-13 — One goal review gives opposite advice for the same action
`Confirmed defect · P2 · Low · Phase 5 · amateur`
- **Location:** `goal_review.py` execution-error text and its pointer mapping (doc 21-25).
- **Evidence:** amateur review of the 69:24 goal: "Pass not kept (69:08): A softer pass, or a first touch that kills the ball..." with the pointer "Pass firmly to your team-mate's feet."
- **Recommended fix:** choose the pointer by error subtype (overhit vs underhit).
- **Acceptance criteria:** a consistency test over all generated reviews passes.

<a id="coa-14"></a>
#### COA-14 — "Technical error" labels claim more than the data can show
`Suspected issue · P1 · Medium · Phase 5 · both · fixed cameras: yes`
- **Location:** `goal_review.py:21-28` (categories), `goal_actions.py`.
- **Evidence:** the ball has no height (BAL-02); the amateur ball is placed in only 66% of frames; the review itself states that pass weight, contact and touch quality are not measured. Not verified per moment by COA (CVP/CVA video checks).
- **Impact:** named (possibly youth) players blamed wrongly — a safeguarding and trust risk.
- **Recommended fix:** require the ball tracked through the whole action, else "undetermined"; require coach confirmation before naming a player in an error.
- **Dependencies:** BAL-01, BAL-02, COA-19.
- **Acceptance criteria:** technical-error label precision meets target on coach-labelled sequences.

<a id="coa-15"></a>
#### COA-15 — "In space", "lane open" and "behind the defence" consider only the opponents that are seen
`Suspected issue · P1 · Medium · Phase 5 · both · fixed cameras: partly (a full view removes off-camera defenders, not missed far players)`
- **Location:** `soccer/moments/v5base.py:84-96` `structure()` (>= 3 opponents in view); `v5base.py:48-71` `lane()` and `74-81` `nearest_opponent()` (only seen opponents); `offball.py:69` (only an 8 m disc at the run's end must be in view).
- **Evidence:** the rules are in the code; the camera showed a median 58% (pro) and 34% (amateur) of the pitch; tracking split players into 53 (pro) and 980 (amateur) labels. Not measured per moment.
- **Impact:** these claims are false whenever a defender is off camera or undetected.
- **Recommended fix:** require the lane corridor and the defensive-line region in view and a complete opponent set, else lower confidence or drop.
- **Dependencies:** Phase 2 identity and coverage.
- **Acceptance criteria:** false "space"/"lane" rate on fixed-camera footage meets target.

<a id="coa-18"></a>
#### COA-18 — No analysis of shots, chances or set pieces
`Missing feature · P1 · Medium · Phase 5 · both · fixed cameras: yes (helps)`
- **Location:** shots exist only inside goal analyses (`goal_actions.py:438`, `goal_sequence.py:852`); the report says "set pieces are not assessed" (`report.py:564-565`).
- **Evidence:** the match state already detects 14 free kicks, 3 corners, 5 throw-ins, 5 goal kicks in BAR-RMA (with poor recall, BAL-03/04); dead ball is 30% (pro) and 38% (amateur) of frames; non-goal shots and saves are never reported. CVP (merged CVP-11): the Barça chance at 80:05-80:12 (keeper down) is absent; the 81:12 attempt appears only through peripheral cards; goal 1's cut-back is not named; goal 3's save and rebound (89:27.8-89:29.3) are not described. CVA (merged CVA-11): none of the 104 amateur moments is a shot, chance, save, cross or set piece; B 21:32 support_found ends with the ball in A's goal mouth at 21:36.6 and the chance is never mentioned; B 69:22 is the build-up to goal 2 three seconds later but says the ball was "played elsewhere"; unrecognised in four amateur windows: a B set piece with a six-yard-box scramble (13:57.5-14:03), B circulation around A's box (14:05-14:21), sustained B pressure with box entries 25:55-26:00, 26:16-26:21, 27:00-27:04 (no moments for either team 24:55-28:46), a B long ball (71:40-71:47), a B chase into A's box (72:15-72:36), an A dribble into B's box (72:50-72:59), an A attack (81:03-81:12), a B run at A's box (81:51-81:54). In four 2-minute BAR-RMA windows stepped at 1 fps CVP found 15 actions a coach would flag: 3 in the report (non-featured), 1 partial, 1 unclassifiable, 10 missing (Madrid's block 13:26-14:59, Barça's box entry 14:54, Madrid's high press 30:04, Madrid counters 57:15 and 58:05, Barça attack 58:39, Madrid attack 58:54, the Barça chance 80:05-80:12, Barça's press 80:24, the corner 81:49).
- **Impact:** chances and set pieces are core coaching topics.
- **Recommended fix:** shot detection (BAL-13); chance quality from distance, angle, pressure; per-set-piece outcome over the following 10 s.
- **Dependencies:** BAL-13, BAL-03/04.
- **Acceptance criteria:** shot recall/precision against hand labels on >= 3 matches; set-piece outcomes match the video on >= 90% of restarts (proposed).

<a id="coa-19"></a>
#### COA-19 — Coaches cannot verify or correct key moments; no per-player pages
`Missing feature · P1 (verification), P2 (player pages) · Medium · Phase 5 · both`
- **Location:** `coaching.js:5565-5603` `kmCard` offers only Watch and Details (goal reviews already have confirm/incorrect/reclassify/retime).
- **Impact:** wrong moments cannot be removed before sharing; no individual feedback.
- **Recommended fix:** confirm/reject/edit on every moment, persisted across rebuilds; rejected moments left out of the summary and export; a per-player page with their moments, clips and heatmap.
- **Dependencies:** COA-16.
- **Acceptance criteria:** a rejected moment stays rejected after a rebuild and never appears in the export.

<a id="coa-20"></a>
#### COA-20 — Featured moments miss the decisive phase of the match
`Confirmed defect · P2 · Low · Phase 5 · amateur (generalizes)`
- **Location:** selection by score only, no time coverage (`value.select`, `report.assemble`).
- **Evidence:** the amateur 0-4 loser's featured moments by 15-minute bin: 5/1/2/0/0/1/1 (four between 10:18 and 10:59); only one positive/improvement episode of any kind in minutes 60-75, when it conceded at 69:25, 76:38 and 78:29; no note of too little data there.
- **Recommended fix:** coverage per period; at least one moment or a note per period; tie improvements to conceded goals.
- **Acceptance criteria:** every period has a moment or a coverage note.

<a id="coa-21"></a>
#### COA-21 — Rating examples come from the first minutes of the match
`Confirmed defect · P3 · Low · Phase 5 · both`
- **Location:** `performance.py:1406-1414` `_examples` (sort key saturates; ties stay in time order).
- **Evidence:** Real Madrid examples: team shape 00:18, 01:26, 02:26; positional coordination 00:19, 01:23, 05:16; ball control 03:09, 04:28, 06:53.
- **Recommended fix:** break ties by margin from the threshold; spread across both halves.
- **Acceptance criteria:** examples come from both halves.

<a id="coa-23"></a>
#### COA-23 — Metre and pixel thresholds ignore pitch size, format and camera
`Suspected issue · P2 · Medium · Phase 5 · both · fixed cameras: a fixed-camera-specific risk`
- **Location:** `performance.py:81-94`, `offball.py:52-69`, `value.py:48` (`MIN_BOX_PX` = 24).
- **Evidence:** both matches assume 105x68 m (also the amateur field); `T` indexed by band only; featured players are 45-142 px tall on these zooming recordings; no fixed-camera footage exists to test.
- **Impact:** small pitches misjudged; on a stationary wide camera far-side players may fall under 24 px and be filtered out of coaching entirely.
- **Recommended fix:** rules relative to pitch size and format; visibility gate based on pixels per metre at that spot.
- **Dependencies:** ANA-18 (pitch size).
- **Acceptance criteria:** moment sets from 1080p and 4K versions of the same match agree within tolerance; unit tests for format scaling.

<a id="coa-24"></a>
#### COA-24 — Coaching thresholds were tuned on the evaluation matches; nothing held out
`Confirmed defect · P1 · High · Phase 0/5 · both · fixed cameras: required`
- **Location:** `COACHING_V5.md:268` ("Thresholds were tuned on the two matches ... (CAN-ISL and Veo; nothing held out)"); `performance.py` doc ("PitchIQ proposals, not validated").
- **Evidence:** this audit's amateur match is that same Veo match; an earlier video check found 13 of 15 moments "consistent ... but not provable"; ~1,680 unit tests, all synthetic.
- **Impact:** no claim in the report has a measured precision.
- **Recommended fix:** a coach-labelled set (>= 6 full fixed-camera matches across levels and formats); freeze thresholds before testing; hold out >= 2 matches; report precision/recall by moment kind with confidence intervals.
- **Dependencies:** footage (VAL-01), coach time.
- **Acceptance criteria:** a published validation table; only kinds meeting target are featured.

<a id="coa-25"></a>
#### COA-25 — Context metrics coaches expect are missing from the report
`Missing feature · P2 · Medium · Phase 5 · both`
- **Location:** report metrics are team-shape medians and possession seconds only (`report.py:507-543`); the possession estimate already holds territory, turnovers and spells.
- **Missing:** chances created/conceded, turnovers by zone, field tilt, pressing intensity, counter-attacks, momentum.
- **Recommended fix:** a "Match summary" from existing layers, each number with definition, coverage and confidence (shared with Analytics, ANA-10).
- **Dependencies:** COA-18, BAL-10.
- **Acceptance criteria:** numbers agree with hand counts on 2 matches within tolerance.

<a id="coa-26"></a>
#### COA-26 — Ratings stay "Excellent" on very thin evidence and lead the overview
`Confirmed defect · P1 · Low · Phase 5 · both`
- **Location:** `performance.py` doc 15-19 (a rating is "scored" at >= 30 decided situations whatever the coverage).
- **Evidence:** BAR-RMA A team balance 100 at 4% coverage heads the overview; pressing and cover rated at 5.4% coverage; amateur A team balance 100 at 1.2% and attacking support 100 at 1.1% shown with the "Excellent" band (status "low confidence"); amateur possession named for only 16% of live play (5% settled). UIX-11 in the page: the amateur team that lost 0-4 shows 99, 99, 94, 100, 100 and 95, all "Excellent" (three marked "Low confidence"), and the summary says "No rated part of Team A's game stood out as a clear weakness".
- **Recommended fix:** a minimum share of live time; keep low-coverage categories out of the headline; show "n situations, x% of the match" next to each rating.
- **Dependencies:** COA-03.
- **Acceptance criteria:** no numeric rating at <= 10% coverage (proposed).

<a id="coa-27"></a>
#### COA-27 — The key-moments timeline repeats the strength/improvement lists
`Future enhancement · P3 · Low · Phase 5 · both`
- **Location:** `report.py:944` (`key_moments` = strengths + improvements).
- **Recommended fix:** a timeline of goals, chances, set pieces and the featured moments.
- **Dependencies:** COA-18.
- **Acceptance criteria:** every goal and chance appears on the timeline.

### 11.8 Coaching vs. the footage: professional match (CVP)

<a id="cvp-03"></a>
#### CVP-03 — Ball, possession and pass inference errors produce wrong featured coaching moments (both matches)
`Confirmed defect · P0 · High · Phase 5 · both · fixed cameras: yes (inference, not camera)` (merges CVA-05; see CVA-04)
- **Location:** `soccer/moments` detectors (offball, pressing), `soccer/moments/actions.py` ball-at-feet layer, the possession estimate.
- **Evidence (frames at 1 s / 0.4 s with the named players boxed; `audit/cvp/strip2.py`, images in `s_featA/`, `s_featB/`, `s_follow/`; full table `audit/cvp/table.md`):** intercepted passes treated as "not played" — A 27:30 (the ball passes A-08 at 27:31.4, the keeper gathers), B 35:11 (the ball reaches B-06 at 35:12.8 and is won by A-07/A-09); possession inverted — A 98:02 (A-02 was the carrier and B-10 slid in and won it), A 54:26 "won" but Barça kept it, B 94:55 run credited while A-111 had the ball (A's own 94:58 card says so), B 40:56 "press won" on Madrid's goal build-up; pressure on the passer ignored — A 86:13 says "nobody close" but B-02 won it at 86:14. Tally on all 24 featured moments (both teams): 7 correct, 5 plausible, 7 partly, 5 wrong (useful 13 / trivial 4 / misleading 7); featured improvements: 1 correct, 5 plausible, 3 partly, 3 wrong; a random sample of 24 non-featured moments scored better (11 correct, 2 plausible, 5 partly, 3 wrong, 3 can't tell) — the featuring gate selects errors. Causes of the 8 wrong moments: 6 ball/possession inference, 1 value gate, 1 pressure on the passer ignored; none from players out of view. (The Nov 23 check had found 10 of 12 team-A featured moments consistent; with dense clean frames 5 of 12 are correct or plausible.) In 9 sampled run_unrewarded cards, 2 wrong and 1 doubtful — pattern counts are inflated. Amateur (CVA, `audit/cva/verdicts.md`, 41 moments: 17 correct, 12 partly, 9 wrong, 3 cannot tell; featured 20: 8 correct, 7 partly, 3 wrong, 2 cannot tell; featured improvements 8: 2 correct, 2 partly, 2 wrong, 2 cannot tell; all 9 wrong calls from the logic — outcomes taken from the possession estimate, thresholds, the suggestion rule — none from players out of view): A 10:29 press_won credited to A-02 who stood 3-4 m off while the ball squirted to B-09 who ran on; B 19:21 "came away with it" false (a blue player runs with the ball at 19:25.3); "kept the ball" contradicted at A 00:32 (back at B-10 by 00:36.2), B 89:04 (back with blue players by 89:08.3), B 11:58; "A had the ball again" false at B 62:37; support_unused 0 of 5 right (CVA-04).
- **Impact:** about a third of featured improvements — the items a coach acts on — are wrong; trust in the report collapses on the first wrong clip.
- **Recommended fix:** require the ball to be seen at the key moment and at the receiver or interceptor; add a "pass played, intercepted" outcome; derive "won" and "kept" from the tracked ball plus the nearest player over 3-5 s with a confidence, and drop the consequence sentence when the ball is untracked; credit a presser only if they came within ~2 m; feature only moments in settled possession (possession confidence above a threshold); a cross-report possession consistency check (the two teams' reports must agree who had the ball).
- **Dependencies:** BAL-01, BAL-02, BAL-10; VAL-03.
- **Acceptance criteria (proposed):** on a labelled set of >= 100 moments, featured moments >= 85% correct-or-plausible and <= 5% wrong.

<a id="cvp-04"></a>
#### CVP-04 — Positive cards for the conceding team inside the goal sequence
`Confirmed defect · P1 · Low · Phase 5 · pro · fixed cameras: yes`
- **Location:** `goal_review` technical findings; the pressing detector.
- **Evidence:** the review says "Team B's goalkeeper won the ball from Team A's left winger" at 40:57, 1.5 s before Madrid scored; B's report has a press_won card at 40:56 on the same play.
- **Impact:** absurd advice on the most-watched clips.
- **Recommended fix:** veto "won the ball" for the conceding team in the last 5 s before a goal unless the ball is seen leaving.
- **Dependencies:** BAL-07.
- **Acceptance criteria:** zero such cards across all goals in the test matches.

<a id="cvp-05"></a>
#### CVP-05 — The moment reliability badge does not predict correctness
`Confirmed defect · P1 · Medium · Phase 5 · pro · fixed cameras: yes`
- **Location:** moment reliability (`soccer/moments/report.py`, `value.py`).
- **Evidence:** 5 of the 8 wrong BAR-RMA moments are labelled "Everyone involved was clearly visible ... clear"; moments with ball-track jumps are still rated high/clear — A 93:32 (the ball jumps to the box at 93:34 and back at 93:36), B 36:27 (the ball jumps to the bottom of the view at 36:30). Amateur (merged CVA-13): all 20 featured moments say "Everyone involved was clearly visible", incl. A 10:59 (ball untracked 10:58-10:59.5) and B 35:51 (a dead ball); two moments say "Seen for 0.0 s".
- **Impact:** false confidence on wrong moments.
- **Recommended fix:** add possession confidence, ball seen at the key moment, ball-path plausibility (no BAL-01 excursion in the window) and identity confidence to the reliability score; calibrate it on labelled moments.
- **Dependencies:** CVP-03, VAL-03.
- **Acceptance criteria:** >= 90% of moments labelled "clear" are correct on the labelled set.

<a id="cvp-06"></a>
#### CVP-06 — The value gate features trivial or no-threat moments
`Confirmed defect · P1 · Low–Medium · Phase 5 · both · fixed cameras: yes` (merges COA-17, COA-22)
- **Location:** `soccer/moments/value.py` (`CONSEQUENCE_MIN` line 47), featuring; `transition.py:4-9`.
- **Evidence:** A 73:12 recovery_sprint featured with its own measure closestToGoalM 83.9 and 18 m in 4.2 s (4.4 m/s, not a sprint) while Barça's keeper held the ball (COA-22: "attack got within 83.9 m of goal", "1 other players got back"; amateur 15:32 "1 other open options"); A 08:07 run_found featured with measured separation -2.4 m; A 94:42 and A 21:09 have no consequence. 4 of 24 featured moments trivial, 7 misleading. Amateur (merged CVA-10): A 06:07 a 7.4 m jog with the nearest opponent 1.8 m away; A 56:28 a 9 m jog 15 s after kick-off with the "two defenders" 14.2 m apart; B 84:22 contradicts its own measures (lane open 0.2 s, separation -0.8 m, marker 1.9 m); 4 of 6 quick_attacks are a single 20-24 m pass; 14 moments shown to the coach (6 A, 8 B) failed the report's own value gate and are displayed anyway. COA-17: action candidates passing the gate 146/149, 140/145, 42/50, 57/62 — rejections almost all older static situations; runs pass by construction (COA-06).
- **Impact:** "featured" means top score after a per-kind cap; up to 80 extra "more moments" per team are noise.
- **Recommended fix:** threat and consequence thresholds (an attack within ~35 m of goal; sprints >= 5.5 m/s; runs >= 10 m at >= 4 m/s with the lane open >= 1 s and positive separation; a quick attack must reach the final third or a shot within 10 s); never show moments that failed the value gate; rank by match impact (change in danger/territory, chance created); calibrate the minimum score on coach labels; shorten the extra list; fix plurals and keep raw measures out of coach-facing rows.
- **Dependencies:** COA-18, VAL-03.
- **Acceptance criteria:** no featured moment below the thresholds; a coach panel rates >= 80% of featured moments worth showing.

<a id="cvp-07"></a>
#### CVP-07 — "In space", consequence and detail claims contradicted by the frames
`Confirmed defect · P1 · Low · Phase 5 · pro · fixed cameras: yes` (see COA-15 for the seen-opponents cause)
- **Location:** language templates; measures taken at the wrong instant.
- **Evidence:** "in space" with a defender close at reception — A 08:07 (B-05 ~1 m), B 60:24 (A-01 ~2 m), B 47:16 (A-02/A-05 1-2 m), the goal 2 review (A-50 ~1 m); A 55:36 "Player 7 did get into that space" but he pressed instead; B 23:45 "0 passes" (there were 2); B 86:14 "Player 2 came away with it" (B-104 did).
- **Recommended fix:** measure separation at reception using the ball track; claim "space" only at >= 3 m; state a consequence only when observed.
- **Acceptance criteria:** >= 90% of "space" claims verified by eye on the labelled set.

<a id="cvp-08"></a>
#### CVP-08 — Role names in the coaching text are wrong and inconsistent
`Confirmed defect · P1 · Medium · Phase 5 · pro · fixed cameras: yes`
- **Location:** role inference for places in the moments text.
- **Evidence:** B-P013 is called "right centre-back" while attacking near Madrid's box or on Barça's left touchline (60:24, 66:01, 75:21, 76:54) and "left centre-back" in A's 94:42; at 60:24 passer and runner are both "Team B's right centre-back"; across the findings "right centre-back" appears 23 times vs 9 for "left centre-back"; A-P001 gets 3 different roles.
- **Impact:** the coach looks at the wrong player.
- **Recommended fix:** derive the role per moment from the player's average place in the surrounding 5-10 minutes, in the attacking frame; never use the same role phrase for two players in one sentence.
- **Dependencies:** TRK-01.
- **Acceptance criteria:** >= 90% of role phrases match by eye.

<a id="cvp-10"></a>
#### CVP-10 — Live play (often attacking play near a box) is classed as POSSIBLE_STOPPAGE or OUT_OF_PLAY and excluded from coaching review
`Confirmed defect · P1 · Medium · Phase 3 · both · fixed cameras: unknown (a full view may help; crowding near goal happens on any camera)` (merges CVA-16; the opposite error of BAL-05)
- **Location:** `fullmatch/gamestate.py` ("a dead ball, no restart seen").
- **Evidence:** 56:25-59:11 (165.6 s) is continuous open play in all 120 one-second frames of window W3 and has 0 moments in either report; 18:43-20:21 contains open play at 19:20 and 19:50; POSSIBLE_STOPPAGE covers 957 s (16%) of BAR-RMA; conversely 29:36-29:47 is IN_PLAY while players stood at the touchline with staff (`windows/w2_crowd.jpg`). Amateur (CVA): POSSIBLE_STOPPAGE 16:08.6-16:48.2 covers goal 1's live attack (the review itself says "the match state was unsure whether the ball was in play"); 25:03.7-26:01.6 and 26:15.6-26:51.1 cover live B pressure in A's box; OUT_OF_PLAY (high) 14:04.0-14:43.7 while the ball was moving in A's box 14:05-14:21; 81:00.6-82:20.4 covers A's attack at 81:03-81:12; POSSIBLE_STOPPAGE totals 17.4% of the amateur match (1,039.7 s) and the report skips "dead-ball time (38%)".
- **Impact:** whole attacks — the crowded attacking spells that matter most — go unreviewed; this drives missed chances (COA-18), "too few attacks" in the ratings (COA-03) and the amateur possession bias (BAL-10).
- **Recommended fix:** declare a dead ball only on positive evidence (ball out or still, players stopping, a restart layout); return to IN_PLAY on in-play motion signals (ball moving between players, collective speed); cap POSSIBLE_STOPPAGE spells that show in-play features; give possibly-dead play a lower-confidence review instead of excluding it; validate the live/dead timeline on labelled minutes together with BAL-05.
- **Acceptance criteria:** >= 95% in-play recall on 20 hand-labelled minutes per match (with BAL-05's precision target); >= 90% of seconds that are live on video in the CVA windows and goal build-ups labelled IN_PLAY.

<a id="cvp-12"></a>
#### CVP-12 — One play becomes several cards, and the two teams' reports contradict each other
`Confirmed defect · P2 · Medium · Phase 5 · pro · fixed cameras: yes`
- **Location:** moment selection across reports.
- **Evidence:** 49 pairs of cards <= 3 s apart, 35 of them across the two reports; B-07's dribble at 52:48-52:55 produces 3 cards; contradictions A 94:58 vs B 94:55 and A 86:13 vs B 86:14. Amateur (merged CVA-06, CVA-15): at 10:29 A says "press won" while B says "Team A won it" (B kept the ball on video); at 38:59 A "tackle won" vs B "B-02 slowed the attack"; duplicates A 15:32 x2, B 01:11 and 01:12 (same player), B 89:41 and 89:42, A 56:28 x2.
- **Recommended fix:** cluster cards into plays; enforce cross-report consistency (one play, one account of who had the ball).
- **Dependencies:** CVP-03.
- **Acceptance criteria:** no two featured cards per play; zero cross-report possession contradictions.

<a id="cvp-15"></a>
#### CVP-15 — Training topics rest on single, unverified moments
`Confirmed defect · P2 · Medium · Phase 5 · pro · fixed cameras: yes` (see COA-08, COA-09)
- **Location:** training selection (`soccer/moments/report.py:926-943`); drill library.
- **Evidence:** all 6 BAR-RMA training topics have `pattern: null`, so each rests on one moment; Barça's "Forward runs not found" rests on 35:11, which is wrong (CVP-03); "Block Compactness: Shadow to 8v8" is prescribed for 3 different problems; no level-7 drill for "Forward runs not found"; goal pointers repeatedly say "no exercise yet".
- **Recommended fix:** require >= 3 verified instances (or a goal/chance) before a training topic; topic-specific drills; fill the level 6-7 gaps.
- **Dependencies:** CVP-03, COA-09.
- **Acceptance criteria:** every topic has >= 3 instances with >= 80% verified and its drill matches the topic.

### 11.9 Coaching vs. the footage: amateur match (CVA)

<a id="cva-04"></a>
#### CVA-04 — The "lost the ball with a team-mate free" detector (support_unused) usually has the outcome backwards
`Confirmed defect · P1 · Medium · Phase 5 · amateur (BAR-RMA similar, CVP-03) · fixed cameras: yes (logic, not camera)`
- **Location:** `soccer/moments/detectors/offball.py` `support_unused`, which reads the possession estimate.
- **Evidence (`audit/cva/verdicts.md`, strips in `featA/`, `featB/`, `sampB/`):** 0 of 5 checked are right — in 3 the supposedly unused team-mate got the ball (A 10:18: the "free" A-04 has it at her feet at 10:20.1; B 10:29: B-09 collected the loose ball and ran on, and B kept it, so "Team A won the ball" is false; B 09:17: the "unused" B-01 has the ball at 09:21.1); in 2 the "free" player was the previous passer (A 10:43, 7 m behind; B 35:17, ~14 m behind). 2 of the 8 amateur featured improvements are of this kind and wrong.
- **Impact:** players (U14 in this match) are blamed for decisions that did not happen.
- **Recommended fix:** confirm the loss from the tracked ball (an opponent within ~1.5 m moving with it for >= 1.5 s); reject the moment if the free team-mate touches the ball within 3 s; exclude the previous passer; never feature an improvement whose outcome is only estimated.
- **Dependencies:** CVP-03 (ball-carrier attribution).
- **Acceptance criteria:** >= 85% right outcome on >= 30 hand-labelled situations; no featured improvement wrong on a by-eye check.

<a id="cva-14"></a>
#### CVA-14 — Win/loss coaching moments are generated during dead balls
`Confirmed defect · P2 · Low · Phase 5 · amateur · fixed cameras: yes`
- **Location:** ballwin/transition detectors.
- **Evidence:** B 35:51 lost_again (featured improvement): nearly everyone stands still 35:48.5-35:55.2 — likely a dead ball (`featB/B_3551_lost_again_1222.jpg`).
- **Impact:** a featured "gave it straight back" point about a dead ball.
- **Recommended fix:** require in-play evidence across the whole window.
- **Dependencies:** BAL-05.
- **Acceptance criteria:** no moment with a median player speed < 1 m/s or overlapping a detected stoppage.

<a id="cva-18"></a>
#### CVA-18 — Suggested positions are almost absent, and the one checked would free the attacker being marked
`Confirmed defect · P2 · Medium · Phase 5 · amateur · fixed cameras: yes`
- **Location:** suggestion generation (`soccer/moments/suggest.py`; dropped_off, stepped_out).
- **Evidence:** only 2 of 104 amateur moments carry a suggestion (A 00:18, B 80:58), both from moments that failed every value-gate check; at B 80:58 (dropped_off) B-01 stays 1-2 m from A-03 throughout — she is marking her — and the advice to step up to a line ~25 m away would free A-03 (`sampB/B_8058_dropped_off_11b1.jpg`).
- **Impact:** misleading positional coaching.
- **Recommended fix:** respect marking (no move away from a direct opponent within ~3 m); simulate the consequence; show nothing from moments that failed the value gate.
- **Acceptance criteria:** on >= 20 checked suggestions none leaves a marked attacker free.

### 11.10 User interface and experience (UIX)

<a id="uix-02"></a>
#### UIX-02 — The "Same player?" identity review cannot be answered
`Confirmed defect · P1 · Medium · Phase 2 · both`
- **Location:** Edit tracking → Same player? (`POST /api/match/correction`; `fullmatch/review.py`, `fullmatch/corrections.py`).
- **Evidence (view-only test copy):** BAR-RMA's first question reads "Before: A-07 · A-P005 ... After: A-07 · A-P005" — the same person on both sides; "Same player" returns 400 "Cannot merge A-05 into A-05: they are already the same person."; the second question "Cannot merge A-10 into A-10..."; "Different player" returns "different needs two different known players (target, other)."; Corrections then still read "No match corrections yet." Amateur: all 6 questions show identical before/after ids (not clicked).
- **Impact:** the coach cannot fix identities at all from the review, the only identity-correction path besides the roster.
- **Recommended fix:** ask only about two different persons; use the coach-facing label; hide pairs already joined; map refusals to plain language.
- **Acceptance criteria:** on both matches Same, Different and Undo all return 200 and update every view.

<a id="uix-03"></a>
#### UIX-03 — Internal ids appear in coach-facing text
`Confirmed defect · P1 · Low · Phase 5 · both` (merges COA-16)
- **Location:** coaching report prose and diagrams (`soccer/moments/report.py:188-193` keeps the assembly label when the slot display is empty), Analytics Insights, roster.
- **Evidence:** BAR-RMA report "with A-P008, Player 1 · against Team B · Player 7", "against B-P169", "with A-P121 (left centre-back)"; diagram labels B-P017, A-P265, B-P240; BAR-RMA reviews name "Player 50" 27 and 29 times and "Player 27" 10 times (CVP: 16 of 229 findings name "Player 27/34/50/65/72/111" in an 11-a-side match; the label map renders 2-3 place ids as one display, e.g. A-08 = A-P008, A-P010 and A-P027, for 10 displays in A's report). Amateur "Team A · A-P240 · with Player 2 · against Team B · unidentified player", "Team A's Player 117 gave it straight back" (featured moment 35:23; CVA: also "B-185" at A 66:00 and "A-?"/"B-?" in 6 moments); diagram labels "A-?s0t260", "B-?s12t42", "A-?s3t938". Analytics Insights "A-01 A-P002"; roster "A-01 · A-P002 ... fragment A-02".
- **Recommended fix:** every person reference through one formatter (name / shirt number / slot); unnamed people read "an unidentified Team A player"; no number above the squad size.
- **Acceptance criteria:** 0 matches of `[AB]-P\d+`, `\?s\d+t\d+` or `Player \d{3}` in either report, any diagram, Insights or the roster; prose label = overlay label.

<a id="uix-04"></a>
#### UIX-04 — One player has several names across the app
`Confirmed defect · P1 · Medium · Phase 2 · both`
- **Evidence:** BAR-RMA B-01 shows "Shirt number #7", is B-P014, and the roster shows fragment B-04; coaching "Player 5" is the overlay's A-05; the correction error names A-05 for the slot A-07 question; Insights "Identity: 10 fragments, one fragment · an estimate".
- **Recommended fix:** one display identity everywhere (coach-entered name or shirt number, slot as fallback); internal ids only in tooltips/diagnostics.
- **Dependencies:** TRK-11, TRK-12.
- **Acceptance criteria:** 10 sampled players carry the same name in overlay, 2D, Analytics, report and roster.

<a id="uix-08"></a>
#### UIX-08 — "Previous report (team-shape checks)" fails with a raw schema error; Export PDF stays disabled
`Confirmed defect · P1 · Low (hide) / Medium (fix) · Phase 5 · both`
- **Location:** `fullmatch/coaching.py` → `soccer/coaching/schema.py:1635`.
- **Evidence:** Generate report shows "...obs does not follow the coaching schema: obs.opportunities[0].actors.primary[0]: 'A-P002' does not match [AB]-\d{1,3}|GK-\d{1,3}..."; Export PDF stays disabled; the static demo hides this button for exactly this reason.
- **Impact:** a raw developer error in the coach's view; the only PDF path is broken for full matches (see COA-10).
- **Recommended fix:** remove the old report from full matches (COA-11) or accept match person ids.
- **Acceptance criteria:** no control in the full-match coaching tab produces a schema error.

<a id="uix-10"></a>
#### UIX-10 — The team-shape board names the wrong goals in the second half
`Confirmed defect · P1 · Low · Phase 4 · both`
- **Location:** `teamshape.js` board; goal ends drawn from `tactical.js:484-488`.
- **Evidence:** BAR-RMA snapshot 47:38: the board shows "Team B goal" on the left, while the snapshot API for t=2858 returns `side: 'left'` for team A and the 2D tab shows "Team A goal" on the left; at 30:00 (first half) everything agrees.
- **Recommended fix:** take the goal ends from the direction period of the snapshot time, or draw in the attacking frame.
- **Acceptance criteria:** board labels match the 2D tab in both halves on both matches.

<a id="uix-13"></a>
#### UIX-13 — Debug text shows in the coach's view
`Confirmed defect · P2 · Low · Phase 6 · both`
- **Evidence (with "Identity details" off):** ball tagged "BALL LOCKED / identity 0.25 · visual 0.25" (BAR-RMA 30:00) and "BALL OCCLUDED / identity 0.76 · hidden 0.20 s" (amateur); coaching "In numbers" "focus player 51 px tall on the video; decision: good success"; 2D footer "94894 observed and 2673 estimated samples..."; Insights "Samples excluded 1,341 ... untrusted registration", "Snapshot confidence registration 95%", "Reliable time 38%"; "SEGMENT 11 OF 34"; tab title "PitchIQ · GPU lab"; console logs "match view swap: ... ms" on every segment change.
- **Recommended fix:** everything technical behind debug/Advanced; the ball as a plain ring; technical counts in a "Data quality" disclosure.
- **Acceptance criteria:** with debug off, a scan of page text and canvas labels finds none of these strings.

<a id="uix-14"></a>
#### UIX-14 — Team shape says "0 of 10 observed" during stoppages
`Confirmed defect · P2 · Low · Phase 4 · both`
- **Location:** `teamshape.js:392`.
- **Evidence:** BAR-RMA 30:00 "Not enough outfield players observed at 30:00.0 (0 of 10)" while the 2D tab says "Ball out of play" with 10 team A players on the board; the snapshot API reports 0 observed at 1790 and 1800 s and 10 at 1805 s; defensive line at 60:00 "0 of 5 defenders measured"; on a 30-s grid 31-34% of snapshots unavailable.
- **Recommended fix:** say the moment is a stoppage and offer to jump to the next open play.
- **Acceptance criteria:** never "0 of N" when N players are tracked.

<a id="uix-17"></a>
#### UIX-17 — Times are shown on the video clock, not the match clock
`Missing feature · P2 · Medium · Phase 6 · both`
- **Evidence:** the moment "05:17" shows the scoreboard at 05:02; in the second half the BAR-RMA video runs 2:36 ahead, so "61:20" is 58:44 of play (CVP: report moments "98:02", "94:42" are video time); the amateur second half starts at 56:13 after a 12-minute break; possession by period uses match minutes ("0'-15'") while everything else uses video time.
- **Recommended fix:** show the match clock (minute from each half's kick-off) for every event, moment and goal, with the video time secondary.
- **Dependencies:** BAL-14 (periods).
- **Acceptance criteria:** every time shown to the coach is on the match clock and consistent across tabs.

<a id="uix-18"></a>
#### UIX-18 — The 2D board and diagrams are too small
`Confirmed defect · P2 · Medium · Phase 6 · both`
- **Evidence:** at 1440x900 the board is 373x252 inside a 1376-wide stage (291x197 during goal analysis); at 375x812 it is 248x167 and diagram labels are unreadable; the tab label "Coaching report" is cut to "Coaching"; no horizontal overflow at 375 px.
- **Recommended fix:** board >= 60% of the stage width; fewer, larger labels in diagrams.

<a id="uix-19"></a>
#### UIX-19 — Labels collide in key frames and goal replays
`Confirmed defect · P2 · Low · Phase 6 · both`
- **Evidence:** at the 05:17 key frame "A-05" overlaps "B-07" and the ball tag; in the 40:45 goal replay "run start", "A-06" and "PASS" stack.
- **Recommended fix:** reuse the non-overlapping label placement already used for the average-position maps.

<a id="uix-22"></a>
#### UIX-22 — Match setup asks for typed times and exposes engineering knobs
`Confirmed defect · P2 · Low–Medium · Phase 6 · both`
- **Evidence:** match start, end and halftime break are free-text mm:ss fields with no "use current video time"; the halftime checkbox is unticked by default; an analysed match's periods are not pre-filled; exposed knobs: detection detail 960/1280/1536, touchline tolerance 35%, expected identities per team.
- **Recommended fix:** set-to-current-time buttons, or detected kick-off/halftime to confirm (BAL-14); knobs into Advanced.

<a id="uix-24"></a>
#### UIX-24 — Attacking direction is shown as "set by you" when the coach never set it
`Confirmed defect · P2 · Low · Phase 4 · both`
- **Location:** `teamshape.js:671`.
- **Evidence:** defensive line Insights "Defends ... · set by you" while Edit tracking says "(from the goal ends, not confirmed)" and there are no corrections or direction settings on disk.
- **Recommended fix:** state the real source of the direction.

<a id="uix-25"></a>
#### UIX-25 — Goal markers overlap; most score labels are hidden
`Confirmed defect · P3 · Low · Phase 6 · both`
- **Evidence:** amateur markers at x=888 and x=902 are each 18 px wide; only "0-1" (amateur) or "2-1" (BAR-RMA at 1024 px) is labelled.

<a id="uix-26"></a>
#### UIX-26 — Redraws while paused; constant status polling
`Confirmed defect · P3 · Low · Phase 6 · both`
- **Evidence:** ~20 overlay redraws per second while paused (39 in ~2 s); ~271 status requests within a few minutes on an idle, completed match.

<a id="uix-27"></a>
#### UIX-27 — Team shape says "appears here after a run" while it is computing
`Confirmed defect · P3 · Low · Phase 6 · both`
- **Evidence:** on first open of an analysed match the text shows at the same time as "Computing team shape...".

<a id="uix-28"></a>
#### UIX-28 — The moment player jumps back at the end of a moment
`Confirmed defect · P3 · Low · Phase 6 · both`
- **Evidence:** after Continue, playback runs to 320.91 s, then the video seeks back to 320.70 s at "End of the moment".

<a id="uix-29"></a>
#### UIX-29 — No skip over the halftime break
`Missing feature · P3 · Low · Phase 6 · both (most relevant to fixed cameras that record the break)`
- **Evidence:** the amateur's 12-minute break (44:11-56:13) plays through under "Halftime · not analysed".

<a id="uix-30"></a>
#### UIX-30 — Accessibility basics missing
`Confirmed defect · P3 · Low · Phase 6 · both`
- **Evidence:** overlay, 2D board, analytics and diagram canvases have no text alternative; 6 of 135 inputs unlabelled; team shown by colour alone; diagram labels ~7-9 px.
- **Recommended fix:** aria-labels and canvas summaries, labelled inputs, a shape/pattern cue per team; target axe-core 0 serious issues.

### 11.11 Reliability, packaging, security and licensing (REL)

<a id="rel-01"></a>
#### REL-01 — AGPL-3.0 detector, framework and tracker block a closed-source commercial release
`Confirmed defect · P0 · High · Phase 0 · both · fixed cameras: yes`
- **Location:** `requirements.txt:2` (ultralytics 8.3.203); `pipeline.py:23` (`from ultralytics import YOLO`); `soccer/local.py:27-28` (Ultralytics `BOTSORT`, `Boxes`); `model.json:7` (`"license": "AGPL-3.0"`); `models/football-yolov8x.pt`, `models/players.pt`.
- **Evidence:** the installed `ultralytics-8.3.203.dist-info` says `License: AGPL-3.0`; `model.json` declares the gianpaj checkpoint AGPL-3.0; `PLAYER_DETECTOR.md:27-28` calls `players.pt` an "Ultralytics fine-tune of the pipeline's detector"; `README.md:3851-3853` already warns the prototype is not a clearance for closed-source distribution. Verified in this audit: `soccer/local.py:28` imports `ultralytics.trackers.bot_sort.BOTSORT`.
- **Impact:** AGPL obliges offering the complete corresponding source to recipients, and (section 13) to network users, which also hits the cloud plan. Every box and every track depends on these components.
- **Recommended fix:** decide between (a) an Ultralytics Enterprise licence plus written terms from the checkpoint's author (an Ultralytics licence does not relicense third-party weights), then retrain `players.pt` from cleared weights; or (b) replace the detector with a permissively licensed architecture and weights trained on rights-cleared data (candidates from RES: D-FINE, RT-DETRv2, YOLOX, Apache-licensed RF-DETR sizes; verify each) and the tracker with an in-house or MIT/Apache ByteTrack/BoT-SORT/OC-SORT-style association (`local.py` is already a thin adapter). Keep the four classes (player, goalkeeper, referee, ball).
- **Dependencies:** REL-02; a frozen evaluation set (VAL-02).
- **Acceptance criteria:** no AGPL/GPL component in the shipped bundle (licence scan); signed-off inventory; the replacement within an agreed tolerance of today's recall, ID switches and track length on the frozen fixed-camera set.

<a id="rel-02"></a>
#### REL-02 — Shipped models trained on footage with undocumented rights; the docs contradict the data
`Confirmed defect · P0 · Medium–High · Phase 0 · both · fixed cameras: yes`
- **Location:** `BALL_TRACKING.md:45-46` and `:194-205`; `PLAYER_DETECTOR.md:21-26`; `footage.py:20-22`; `models/ballnet.pt`, `models/ballnet_broadcast.pt`, `models/players.pt`.
- **Evidence:** `BALL_TRACKING.md:45-46` says BallNet was "trained only on the user's own footage" (verified in this audit), but round 3 trained `ballnet_broadcast.pt` on BAR-RMA ("a La Liga broadcast") and BAR-FEY; `players.pt` was trained on the Veo, pole-camera, multi-line, American-football-field matches and CAN-ISL; `footage.py` makes these the defaults. The ball models also trained on parts of both audit matches (BAL-09).
- **Impact:** copyright exposure (broadcast content), consent and privacy exposure (identifiable amateur players, possibly minors), wrong provenance statements.
- **Recommended fix:** a provenance register per model (source, owner, rights/consent, use); legal review; clear the rights or retrain on cleared/consented footage; correct the docs.
- **Dependencies:** none (blocks REL-01's retraining path).
- **Acceptance criteria:** a data card per shipped model; legal sign-off; docs match the cards.

<a id="rel-03"></a>
#### REL-03 — Third-party weights and tuning data with unverified terms
`Suspected issue · P1 · Medium · Phase 0 · both · fixed cameras: yes`
- **Location:** `public/models/OSNET-MODEL.md:3` (OSNet trained on MSMT17); `fullmatch/reid/parseq.py:25,38-44`; `README.md:3842-3845` (Roboflow dataset of the detector); `soccer/team_shape.py:621-624` (SoccerCPD `role_records`); `soccer/possession_v2.py:162` (Metrica game 3).
- **Evidence:** code/export licences are recorded (OSNet MIT; PARSeq Apache-2.0 in `PARSEQ_LICENSE`) but no dataset terms are recorded anywhere. RES found no licence for the Metrica sample-data repo or for SoccerCPD, and MSMT17 is distributed on request. Not verified online by REL (offline audit). Third-party content too: the drill library (`soccer/coaching/drills.json`) cites and adapts named federation material ("England Football", "U.S. Soccer" — UIX, COA-09), which needs a copyright/trademark check.
- **Impact:** a permissive code licence does not settle dataset terms; weights or constants derived from non-commercial data may be unusable in a paid product.
- **Recommended fix:** verify each dataset's terms; retrain restricted weights (e.g. train the appearance model on cleared football crops, which would also fit the domain better, see TRK); re-derive formation and possession constants on cleared data (DFL Sportec open data is CC BY 4.0 per RES) if needed.
- **Dependencies:** REL-02.
- **Acceptance criteria:** the inventory lists data terms for every weight file and constant set, each marked cleared or replaced.

<a id="rel-04"></a>
#### REL-04 — An unused dependency would ship a GPL-3.0 FFmpeg binary
`Confirmed defect · P1 · Low · Phase 0 · n/a`
- **Location:** `requirements.txt:10` (`imageio-ffmpeg`).
- **Evidence:** the bundled `ffmpeg-win-x86_64-v7.1.exe` reports `--enable-gpl --enable-version3 --enable-libx264` (GPL v3). No app module imports `imageio_ffmpeg`; verified in this audit: only `tools/demo_static.py` and `tests/test_tactical.py` mention ffmpeg.
- **Impact:** a GPL binary would be distributed for no functional reason.
- **Recommended fix:** move it to dev-only requirements; keep OpenCV's LGPL-2.1 FFmpeg DLL with its notices.
- **Dependencies:** REL-05.
- **Acceptance criteria:** no `imageio_ffmpeg` in the bundle; tests pass; a licence scan finds no GPL binaries.

<a id="rel-05"></a>
#### REL-05 — Dependencies are not reproducible
`Confirmed defect · P1 · Low–Medium · Phase 6 · n/a`
- **Location:** `requirements.txt`; `setup.ps1:14-17,22`; psutil imports `fullmatch/scheduler.py:47`, `fullmatch/system.py:16`, `fullmatch/worker.py:258`; matplotlib imports `soccer/moments/data.py:538`, `geometry.py:63`.
- **Evidence:** psutil and matplotlib arrive only through ultralytics' unpinned requirements; no lock file; torch pinned only in `setup.ps1`; the `.venv` is a junction to another checkout's environment whose base interpreter is Codex's bundled Python; undeclared extras are installed (timm, scikit-learn, huggingface_hub).
- **Impact:** a fresh install can resolve untested versions; removing ultralytics (REL-01) would break the scheduler's imports; the build depends on a developer tool's runtime.
- **Recommended fix:** declare every direct dependency; a hashed lock (pip-tools or uv) including the torch/CUDA wheels; build only from the lock; drop the Codex fallback.
- **Dependencies:** REL-07.
- **Acceptance criteria:** a clean machine's `pip freeze` equals the lock and the suite passes there; the scheduler imports without ultralytics.

<a id="rel-06"></a>
#### REL-06 — A fresh install lacks the default models, and runs fall back silently
`Confirmed defect · P0 · Medium · Phase 6 · both · fixed cameras: yes`
- **Location:** `.gitignore` (`models/`); `setup.ps1:26`; `pipeline.py:581-583,957-981`; `footage.py:20-22`; `fullmatch/reid/parseq.py:295-320`; `fullmatch/reid/numbers.py:200-207`; `fullmatch/manifest.py:45-46,68-70`.
- **Evidence:** setup downloads only `football-yolov8x.pt`; `players.pt` and both BallNet models exist only on this PC. Verified in this audit: `pipeline.py:582-583` only posts a progress line ("Player model is on but its file is missing ...; the default detector is used") and carries on. A missing BallNet model falls back to the older ball path with no message. The settings fingerprint hashes the setting's value (the path string), not the file. PARSeq weights (95 MB) are downloaded from GitHub at runtime.
- **Impact:** every installation other than this PC silently produces worse tracking and ball results (the amateur detector raised players found from 57% to 84%); results are not reproducible; the app makes network calls during analysis.
- **Recommended fix:** ship every model with a checksum manifest verified at startup; refuse (or clearly flag) a run whose selected model is missing; put model hashes into the fingerprint, each result and `segment.json`; download only at install time, with consent.
- **Dependencies:** REL-07, REL-01, REL-02.
- **Acceptance criteria:** a clean offline install runs the default flows with the intended models; a missing model is reported; resume refuses when a model hash changed.

<a id="rel-07"></a>
#### REL-07 — No installer or desktop packaging
`Missing feature · P0 · High · Phase 6 · n/a`
- **Location:** setup scripts, `start.cmd`, `vision.py:12`, `server.py:144,160`, `pipeline.py:16-18`, `README.md:31-51,3763-3777`.
- **Evidence:** no packaging configuration in the repository; OSNet is loaded from the parent web app's `public/models`; uploads, runs and settings are written under the code folder and `pipeline` creates `settings/` at import (fails in a read-only install location); the server runs in a console window, nothing opens the browser, closing the console interrupts a running match; the environment is 7.9 GB (torch 7.0 GB) plus ~0.39 GB of models; the README contains this machine's paths.
- **Impact:** there is no way to deliver the app to a customer.
- **Recommended fix:** a signed installer with an embedded, locked environment; a per-user data folder; a launcher with an exclusive free-port bind that opens the UI, tray status and a clean stop; an uninstaller; consider ONNX/TensorRT-free inference to shrink the torch footprint (keep portability for the cloud plan).
- **Dependencies:** REL-01, REL-05, REL-06.
- **Acceptance criteria:** on a clean Windows VM with an NVIDIA GPU and no Python, the installer alone yields an app that analyses offline, stores data outside the install folder, survives a reboot and uninstalls cleanly.

<a id="rel-08"></a>
#### REL-08 — The server will not start without CUDA, even to view finished results
`Confirmed defect · P1 · Medium · Phase 6 · both · fixed cameras: yes`
- **Location:** `server.py:23,253`; `pipeline.py:20-26,75-84`.
- **Evidence:** verified in this audit: `server.py:253` calls `gpu_info()` before the `--demo` branch; it raises "CUDA is not available ... CPU fallback is intentionally disabled"; torch and ultralytics are imported when the server loads.
- **Impact:** coaches cannot review analyses on a laptop without an NVIDIA GPU (or a Mac); a driver problem locks the user out of every saved result.
- **Recommended fix:** lazy imports; check CUDA only when processing starts; a view-only mode anywhere; a clear message when processing is unavailable.
- **Dependencies:** REL-07.
- **Acceptance criteria:** with `CUDA_VISIBLE_DEVICES=""` every tab of a finished match works and starting an analysis gives a clear message.

<a id="rel-09"></a>
#### REL-09 — Hardware support is undefined; VRAM sizing under-estimates single-camera footage
`Confirmed (constants vs measurements), impact suspected · P1 · Medium · Phase 7 · both · fixed cameras: yes (4K fixed footage is heavier)`
- **Location:** `fullmatch/system.py:4-10,18-26,80-89`; `vision.py:10-15`; `pipeline.py:106,124`.
- **Evidence:** constants measured on the RTX 5080 with CAN-ISL; `WORKER_VRAM_GB` = 1.5. GPU memory in use with 3 workers peaked at 7.31 GB (BAR-RMA) vs 14.12 GB (amateur; 11.9-13.77 GB on earlier amateur runs) while torch-allocated peaks per segment were only 1.22-1.87 GB. OSNet runs on the CPU; CPU peaked at 99.5% of 16 threads; main-thread tracking ~135 ms/frame is the bottleneck. FP16 inference; no AMD/Intel/Apple path. Processing already takes 1.8-2.1x the match length on this top-end PC.
- **Impact:** AUTO can over-commit a 12 GB card (an OOM loses up to ~28 min of segment work); processing time on mainstream hardware is unknown.
- **Recommended fix:** measure per-process GPU memory (nvidia-smi) per footage type and resolution; publish minimum/recommended specs from a hardware matrix; measure whether batching or moving the OSNet embedder helps.
- **Dependencies:** REL-18, VAL-01.
- **Acceptance criteria:** a spec sheet backed by >= 3 GPU tiers and 2 CPU tiers; AUTO never OOMs on a tested tier; time per 90-min match recorded per tier.

<a id="rel-10"></a>
#### REL-10 — No hang watchdog, and the PC may sleep during 3-4 h runs
`Confirmed (absence), impact suspected · P1 · Low · Phase 6 · both`
- **Location:** `fullmatch/scheduler.py:56,352-357,262-309`; the only keep-awake call is in `tools/demo_gateway.py:259-265`.
- **Evidence:** the only timeout is `READY_TIMEOUT_S` (worker start-up); a busy worker that stops reporting is waited for forever; the overnight driver needed its own 45-min stall exit. Wall time 3.07 h (BAR-RMA), 3.89 h (amateur).
- **Impact:** sleep suspends unattended runs; a decoder or CUDA hang blocks a match forever.
- **Recommended fix:** hold the system-required execution state while a match runs; a per-job heartbeat timeout that kills and retries the segment; re-check workers after wake.
- **Dependencies:** none.
- **Acceptance criteria:** a fake worker that goes silent is retried within the timeout; a run with a 15-min sleep timer completes.

<a id="rel-11"></a>
#### REL-11 — The ETA never learns this computer's speed
`Confirmed defect · P2 · Low · Phase 6 · both`
- **Location:** `fullmatch/scheduler.py:225,932-968`; `fullmatch/routes.py:43,56-62,315-318`.
- **Evidence:** `_finish_tracking` calls `after_stop()` (line 945) while the state is still 'running' and only then sets 'assembling' (verified in this audit); `after_match` records throughput only for 'complete'/'assembling'; `runs/_match_throughput.json` does not exist despite 11 completed matches (verified); every recorded estimate has basis 'benchmark'; keyed by worker count only; no test.
- **Impact:** other PCs keep the RTX 5080 benchmark forever; broadcast and amateur footage (15.2 vs 12.4 fps) share one rate.
- **Recommended fix:** record throughput after tracking regardless of state; key it by (workers, footage, resolution, fps); add a test.
- **Dependencies:** none.
- **Acceptance criteria:** after one match the file exists and the next plan says "this computer".

<a id="rel-12"></a>
#### REL-12 — Workers retired under memory pressure are never re-added
`Confirmed defect · P2 · Low · Phase 6 · both`
- **Location:** `fullmatch/scheduler.py:773-788`.
- **Evidence:** the worker target only decreases; on Nov 10 a test-suite run during a match dropped it from 3 to 1 for the rest of the match.
- **Impact:** a short spike can double or triple the remaining time.
- **Recommended fix:** scale back up with hysteresis.
- **Dependencies:** REL-09.
- **Acceptance criteria:** a fake-worker test returns to the planned count after recovery.

<a id="rel-13"></a>
#### REL-13 — No single cache/version policy; no app version or model hash in results
`Confirmed defect · P1 · Medium · Phase 6 · both` (merges BAL-11)
- **Location:** `fullmatch/coaching.py:272`; `fullmatch/gamestate.py:66` and `fingerprint()` 968-978; `fullmatch/persons.py:67`; `fullmatch/intel.py:149-161`; `soccer/possession_v2.py:60`; `fullmatch/manifest.py:35,262-266,363-375`.
- **Evidence:** the coaching cache is keyed by a hash of its own code; the match-state and people caches by hand-bumped VERSION constants (6 and 5) plus inputs, so a constant changed without a VERSION bump keeps serving stale events (BAL-11); no app version or model hash is stored anywhere; an unknown manifest version raises and `find()` silently skips unreadable manifests; a moments code change rebuilds every match's key moments on first open; a missing identity layer costs ~7 min of GPU on first open.
- **Impact:** after an update either stale layers are served or every match recomputes; a format change can make old matches vanish.
- **Recommended fix:** stamp the app version and model hashes into every artifact; one cache-key rule (inputs + code/build hash) with a test that fails when code changes without a key change; a visible, resumable background upgrade step; never hide old matches.
- **Dependencies:** REL-06.
- **Acceptance criteria:** in an upgrade test no stale cache is served, no match disappears, and the rebuild is visible and resumable.

<a id="rel-14"></a>
#### REL-14 — A resumed match can mix code and model versions
`Confirmed defect · P2 · Low · Phase 6 · both`
- **Location:** `fullmatch/manifest.py:45-46,68-70,108-117,307-316`.
- **Evidence:** `compatible()` compares only the source, frames/fps and setting values; `segment.json` stores no version.
- **Impact:** halves of one match can come from different algorithms without any trace.
- **Recommended fix:** version and model hashes in the fingerprint and `segment.json`; re-run or flag mismatched segments.
- **Dependencies:** REL-13.
- **Acceptance criteria:** a unit test re-queues earlier segments after a version change.

<a id="rel-15"></a>
#### REL-15 — No CI and no automated accuracy gate
`Missing feature · P1 · Medium · Phase 0 · both · fixed cameras: only once the evaluation set has fixed-camera footage (it has none today)`
- **Location:** repository; `tests/`; `tools/*_bench.py`, `tools/holdout.py`, `tools/*_eval.py`.
- **Evidence:** no CI configuration; 3,060 tests (117 modules, 808 s, 6 skipped) run by hand; accuracy only by manual tools; tests needing the real Veo upload, PARSeq weights or CUDA skip silently when those are absent (`test_coaching_frames.py:126`, `test_shirt_numbers.py:140`, `test_ballnet.py:102`); past flakiness under load; the last suite printed an unclosed-socket warning.
- **Impact:** a change can lower quality while every test stays green.
- **Recommended fix:** the CPU suite in CI on every change; a nightly/pre-release GPU job on the frozen, licensed fixed-camera evaluation set with thresholds (VAL-02); gate releases on it; quarantine flaky tests.
- **Dependencies:** REL-05, REL-02, VAL-01/VAL-02.
- **Acceptance criteria:** every commit runs the suite; a release tag requires a passing GPU evaluation on that commit.

<a id="rel-16"></a>
#### REL-16 — About two weeks of core work is uncommitted, in a public repository
`Confirmed defect (process) · P0 · Low · Phase 0 · n/a`
- **Location:** `prototypes/gpu-tracker` working tree; GitHub `jasam02/PitchIQ` (public fork of `alenmainz/PitchIQ`, no LICENSE file at the root).
- **Evidence:** verified in this audit: 65 modified files (+9,533 / -1,168 lines) and 106 untracked entries; last commit `9cce009` on 2026-11-09. Untracked subsystems include `soccer/camera_fit.py`, `fullmatch/reid/`, the home page, `footage.py`, the V5 coaching code. A stray untracked `matches/20261122-220155-539d6f` (892 KB) sits outside the ignored `runs/`. The repository is public and has no licence file.
- **Impact:** a single disk failure loses the work; no release is reproducible; committing to the public repo would publish proprietary code and the licensing problems; code ownership between the fork and its upstream is undocumented.
- **Recommended fix (the owner's decision):** a private repository (or private remote) with regular commits and tagged releases; off-machine backups; decide IP/ownership and a licence; remove or ignore the stray folder.
- **Dependencies:** none.
- **Acceptance criteria:** clean status at each tag in a private repo; a verified restore from backup; documented ownership.

<a id="rel-17"></a>
#### REL-17 — Storage only grows: no deletion, full video copies, no retention controls
`Missing feature · P1 · Medium · Phase 6 · both`
- **Location:** `server.py:1682-1721`; no delete routes in `server.py` or `fullmatch/routes.py`.
- **Evidence:** every upload is copied into `uploads/` (11 GB on this PC); a match folder is 0.63-0.84 GB (BAR-RMA 835 MB); `runs/` is 9.6 GB including six full analyses of the amateur video (4.1 GB). UIX-23: there is no route or UI to delete or rename a match or a video.
- **Impact:** disks fill; clubs cannot erase recordings of identifiable players (often minors).
- **Recommended fix:** a storage page with sizes and deletion of a match, a video with all derived data, or raw segment results after assembly; option to reference the original file instead of copying; documented retention defaults.
- **Dependencies:** REL-07.
- **Acceptance criteria:** the UI deletes a match or video with all derived data; shown sizes within 5% of `du`.

<a id="rel-18"></a>
#### REL-18 — Video compatibility is untested beyond 1080p H.264 at 25-30 fps
`Suspected issue (with confirmed missing checks) · P1 · High · Phase 1 · both · fixed cameras: yes — this is the target footage`
- **Location:** `server.py:145`; `pipeline.py:39-47,59-72`; `soccer/tracker.py:67-68,119-125`; `fullmatch/worker.py:103-121`; `fullmatch/plan.py:14`; `home.py:69-72`.
- **Evidence:** every upload here is H.264 1920x1080 at 25/25.00008/29.97 fps; nothing checks codec, VFR or browser playability; .avi/.mkv are accepted although the review page needs the browser's `<video>`; `pixel_scale` is 1.0 for every source of >= 720 rows, so the 1080p-tuned pixel constants apply unchanged at 4K; every frame is processed (at the measured 15.2 fps a 90-min 60 fps match would need ~5.9 h of tracking, extrapolated); frame counts come from the container and seeking is by frame index (exactness verified on one file only).
- **Impact:** fixed tactical cameras typically record 4K and/or 50-60 fps; phones record VFR/H.265. Possible failures: unplayable review video, 2D drift against the video, less accurate or slower detection at 4K, hours of extra processing, failed segments.
- **Recommended fix:** probe each file on import (ffprobe-equivalent via OpenCV/PyAV); make an H.264 CFR playback proxy when needed and analyse on the same timeline; resolution-relative constants or a normalized analysis resolution with full-resolution crops for small objects; measure whether decimating 50/60 fps for analysis is accurate enough; refuse bad files with a clear message.
- **Dependencies:** VAL-01 (footage matrix).
- **Acceptance criteria:** every file of a footage matrix either processes with 0 frames of sync error at 20 random checks and accuracy within tolerance, or is refused with an actionable message.

<a id="rel-19"></a>
#### REL-19 — A match must be one video file
`Missing feature · P2 · Medium · Phase 6 · both`
- **Location:** `server.py:150-177`; `fullmatch/manifest.py:238-259` (one `source` per match).
- **Impact:** split recordings (halves, file chapters from cameras that split at 4 GB) must be joined outside the app.
- **Recommended fix:** an ordered file list with offsets, or a verified lossless concatenation at import.
- **Dependencies:** REL-18.
- **Acceptance criteria:** two half files form one match with a continuous timeline, correct halftime and synchronized 2D.

<a id="rel-20"></a>
#### REL-20 — One global open video shared by all tabs
`Suspected issue · P2 · Medium · Phase 6 · n/a`
- **Location:** `server.py:259,277-285,1660-1662,1723-1734`; `home.js:107,132,141`; `tools/demo_gateway.py:3-5`.
- **Evidence:** the server holds one active video; `/video` streams it; `/api/open` replaces it for every client; `switch()` blocks only during a segment run, not during a full match; the page guards this client-side only; the demo gateway's docs say two visitors "would swap each other's video". Not reproduced.
- **Impact:** a second tab silently changes what the first tab's video and analytics requests return.
- **Recommended fix:** make the video/match an explicit parameter of every route (or a session key checked server-side), plus a server-side guard during a match.
- **Dependencies:** none.
- **Acceptance criteria:** an automated two-tab test keeps each tab's data correct for 10 minutes.

<a id="rel-21"></a>
#### REL-21 — Re-processing discards the coach's corrections
`Confirmed defect (by design) · P2 · Medium–High · Phase 6 · both`
- **Location:** `fullmatch/routes.py:703`; `fullmatch/corrections.py:9-16,40-48`.
- **Evidence:** each start creates a new match folder; corrections live in the old folder's assembly; nothing carries them over.
- **Impact:** after an update or settings change all manual work must be redone.
- **Recommended fix:** store corrections at video level against stable anchors (time, pitch position, appearance); re-propose them after re-processing; warn before re-processing.
- **Dependencies:** REL-13.
- **Acceptance criteria:** >= 90% of earlier corrections re-proposed on the test matches.

<a id="rel-22"></a>
#### REL-22 — Disk-full and I/O failures are not monitored
`Suspected issue · P3 · Low · Phase 6 · both`
- **Location:** `fullmatch/routes.py:701-702`; `fullmatch/system.py:104-111,131-136`; `server.py:1694-1721`.
- **Evidence:** free disk is checked only at match start (1.2x the estimate); `unsafe()` checks only RAM/VRAM; uploads have no free-space check and an OSError becomes HTTP 500.
- **Impact:** a full disk fails each segment three times and ends the match with raw errors.
- **Recommended fix:** monitor disk in the scheduler (hold with a message); check upload size against free space.
- **Acceptance criteria:** on a nearly full volume the match holds with a message and resumes after space is freed.

<a id="rel-23"></a>
#### REL-23 — Raw exception errors; no server log file; no diagnostics export
`Missing feature · P2 · Low–Medium · Phase 6 · n/a`
- **Location:** `server.py:1867-1869`; `fullmatch/scheduler.py:285`; `fullmatch/worker.py:196-201`.
- **Evidence:** errors shown as `str(error)`; a failed match tells the user to "see logs/worker-*.log"; the server has no logging setup (12 print calls to the console).
- **Impact:** users cannot act on errors; support has nothing to work from.
- **Recommended fix:** an error catalogue (cause, message, action); a rotating log in the data folder; a "Save diagnostics" bundle without video or personal data.
- **Dependencies:** REL-07.
- **Acceptance criteria:** each fault-injection case yields a plain-language message with an action.

<a id="rel-24"></a>
#### REL-24 — Models loaded without integrity checks, partly via pickle
`Confirmed defect (hygiene) · P3 · Low · Phase 6 · n/a`
- **Location:** `download_model.py:15-19`; `pipeline.py:957-981`; `soccer/ballnet.py:206,220`.
- **Evidence:** only the detector and PARSeq are sha256-checked; BallNet uses `torch.load(weights_only=False)`.
- **Impact:** a corrupted or replaced model loads silently; a pickle load can execute code.
- **Recommended fix:** a checksum manifest for every model; state dicts/safetensors loaded with `weights_only=True`.
- **Dependencies:** REL-06.
- **Acceptance criteria:** a flipped byte in any model is detected.

<a id="rel-25"></a>
#### REL-25 — Full matches cannot be exported except as the (older) coaching PDF
`Missing feature · P2 · Medium · Phase 6 · both` (see COA-10 for the coaching export)
- **Location:** `match.js:1242-1243`; `fullmatch/routes.py:483-504`; `index.html:224,342`.
- **Evidence:** the match player hides the tracking JSON download; segment runs have JSON and timeline CSV downloads; full matches have no CSV/XLSX of metrics, no panel images, no moment clips. ANA-22: `analytics.js`, `teamshape.js`, `possession_stats.js` contain no export, download or print code. UIX-16: on a full match "Timeline CSV" (`index.html:342`) exports only the loaded segment — 4,506 frames from 15.0 to 195.2 s with internal ids "A-P001..." — without saying it is partial. UIX-09: the only PDF path is the broken old report (UIX-08).
- **Impact:** coaches cannot share or archive analytics outside the app.
- **Recommended fix:** per-player metrics CSV with reliability/coverage columns; events CSV; panel images; MP4 clips of moments with overlays.
- **Dependencies:** accuracy work in Phases 2-5.
- **Acceptance criteria:** exported CSVs equal what the page shows for the same range.

<a id="rel-26"></a>
#### REL-26 — Stale and incomplete documentation
`Confirmed defect · P2 · Low · Phase 6 · both`
- **Location:** `README.md:3785,3789-3794,3812-3814,3829,3840-3853,3775,37,49`; `BALL_TRACKING.md:45-46`.
- **Evidence (merges TRK-20, CAL-21):** the README says "There is no jersey-number OCR" (PARSeq exists), substitutions are not recognised (BAR-RMA's state has 3 SUBSTITUTION events, BAL-06), pitch coordinates "need calibration keyframes ... cannot start without one" (BAR-RMA ran with 0 keyframes, `cameraPlaced: true`), "off-screen players are not placed" (the 2D board draws estimates, CAL-11), the ball evaluation is "synthetic" (held-out real results exist); provenance omits `players.pt`, BallNet, PARSeq and the YOLOX teacher; machine paths. The root README describes the older browser workspace, not this app.
- **Impact:** wrong limits and incomplete provenance for customers and reviewers.
- **Recommended fix:** separate developer notes from user documentation; write release docs (recording guide, limits, privacy); generate third-party notices.
- **Dependencies:** REL-01 to REL-03.
- **Acceptance criteria:** every Limits statement verified against the release build; notices complete.

<a id="rel-27"></a>
#### REL-27 — Layers are built lazily after "complete"; one bad sample crashed a report
`Confirmed defect · P2 · Low–Medium · Phase 6 · both`
- **Location:** `fullmatch/intel.py:95-108`; the layer build routes; scratch `overnight/layers_*.log`.
- **Evidence:** first opens build possession v2 in 61-72 s, key moments 10-33 s per team, team shape 1-9 s; identity evidence ~7 min of GPU when missing; on Nov 23 team B's key moments crashed on a [NaN, NaN] ball sample (fixed then), the log shows team B never ready and a driver restart at 04:21:30.
- **Impact:** users wait again after "complete"; one data edge case can take down a report.
- **Recommended fix:** build and verify all layers inside the match job; isolate layer failures; sanitize NaN at the data boundary.
- **Dependencies:** REL-13.
- **Acceptance criteria:** a completed match opens with no build step; injected NaNs produce a report with a note, not an error.

<a id="rel-28"></a>
#### REL-28 — Heavy page payloads
`Suspected issue (parse cost measured) · P2 · Medium · Phase 6 · both`
- **Location:** `match.js:49`; `fullmatch/assemble.py`; `server.py:122` (`debug` defaults to true).
- **Evidence:** one view is 9.6-11.7 MiB compressed, ~102 MiB of JSON; 126-241 ms gunzip + 278-330 ms parse; +163-166 MiB heap; three views kept. In a BAR-RMA view ball candidates are 22.4% and rejected detections 6.0% of the bytes; 'why' debug text 16% of the people fields. The 34 BAR-RMA views total ~355 MB compressed. Both matches ran with `debug: true`. UIX-21 in the browser: each 3-minute segment is 9.7 MB over the wire and 82 MB decoded; seeking into another segment takes 1.1-1.7 s ("Loading match data..."); browser heap peaked at 1,348 MB while scrubbing and settled at 340 MB.
- **Impact:** seeking into a new segment costs ~0.5 s+; the tab can hold ~0.5 GB; laptops and cloud delivery suffer.
- **Recommended fix:** debug fields only on request; a compact typed-array format chunked by time; only drawn fields to the page.
- **Acceptance criteria:** payload >= 40% smaller with pixel-identical overlays on 50 sampled frames.

<a id="rel-29"></a>
#### REL-29 — Stopping a segment run replaces the shown result
`Confirmed defect · P3 · Low · Phase 6 · n/a`
- **Location:** `server.py:1830-1866`; `pipeline.py:1134`.
- **Evidence:** the result folder switches before the run starts; a cancelled run still writes `result.json` and `latest.json`; no run picker.
- **Impact:** stopping a run hides the previous complete result.
- **Recommended fix:** keep showing the last complete run; list earlier runs.
- **Acceptance criteria:** after a stop and reload the previous complete result is shown.

<a id="rel-30"></a>
#### REL-30 — The public demo hosts broadcast and amateur footage
`Confirmed (files), legal impact suspected · P1 (act now) · Low · Phase 0 · n/a`
- **Location:** `C:\Users\some1\Documents\PitchIQ\demo-static\data\pro\clip.mp4` (31.4 MB) and `...\amateur\clip.mp4` (37.5 MB); public at the Netlify demo since Nov 21.
- **Evidence:** a La Liga broadcast clip (BAR-RMA) and the Veo amateur clip are in the published folder.
- **Impact:** copyright and consent exposure, before any marketing launch.
- **Recommended fix:** replace with licensed/consented footage or put the demo behind a login; add a consent step for any customer footage used publicly.
- **Dependencies:** REL-02.
- **Acceptance criteria:** only footage with documented rights is public.

<a id="rel-31"></a>
#### REL-31 — A second launch is not prevented and marks the running match stopped
`Confirmed (mechanism), full double launch not executed · P1 · Low · Phase 6 · n/a`
- **Location:** `server.py:253-256,1930-1949`; `fullmatch/routes.py:118-126`; waitress `server.py:240`, `wasyncore.py:339-348`.
- **Evidence:** scratch `rel/reuse.py`: with SO_REUSEADDR (as waitress sets it) a second listener bound 127.0.0.1:8797 on this PC, while a plain socket failed with 10048. Before `serve()`, startup preloads models and marks every running/assembling manifest 'stopped'. No single-instance lock, no per-match lock.
- **Impact:** requests split between two servers; the running match shows as stopped; resuming it from the second server would put two schedulers on one manifest (corruption risk).
- **Recommended fix:** single-instance lock file; exclusive socket (SO_EXCLUSIVEADDRUSE); a lock per match folder; mark matches interrupted only when their owner process is gone.
- **Dependencies:** REL-07.
- **Acceptance criteria:** a second launch opens the existing instance; two schedulers on one manifest fail safely.

<a id="rel-32"></a>
#### REL-32 — Coarse pause and stop
`Confirmed (measured) · P3 · Medium · Phase 6 · both`
- **Location:** `fullmatch/scheduler.py:17-18,234-247`.
- **Evidence:** pause waits for running segments, which took 633-1,026 s (BAR-RMA) and 1,050-1,659 s (amateur); stop discards partial work.
- **Impact:** a coach who needs the GPU back waits up to ~28 min or loses up to three segments.
- **Recommended fix:** shorter segments or checkpoints inside a segment; show how long until the pause takes effect.
- **Acceptance criteria:** a pause takes effect within an agreed time without losing processed frames.

<a id="rel-34"></a>
#### REL-34 — Not ready for hosted or multi-user use
`Future enhancement · P3 (P0 before any hosted offering) · High · Phase 8 · n/a`
- **Location:** `server.py:259,287-304,1949`; `fullmatch/routes.py`; `tools/demo_gateway.py`.
- **Evidence:** loopback binding with Host/Origin/content-type checks (good for desktop); no authentication or tenancy; global state; heavy work in the 6 waitress request threads; the demo gateway uses HTTP Basic with a plaintext password file and no rate limiting (`demo_gateway.py:48-56`).
- **Impact:** the cloud plan needs a different serving architecture.
- **Recommended fix:** job queue, stateless API, object storage, per-tenant authorization, rate limits, audit logging.
- **Dependencies:** REL-20, REL-28.
- **Acceptance criteria:** security review and penetration test before a hosted launch.

<a id="rel-35"></a>
#### REL-35 — Personal paths committed in the public repository
`Confirmed (hygiene) · P3 · Low · Phase 0 · n/a`
- **Location:** `README.md:37,49`; `tools/annotations/coaching/research/levels5-7.json:938` (HEAD).
- **Evidence:** `git grep` finds the user-folder path in 4 places.
- **Impact:** minor privacy leak.
- **Recommended fix:** placeholders; scrub history if the repo stays public.
- **Acceptance criteria:** `git grep` returns nothing.

### Merged IDs

| Merged ID | Now tracked under |
|---|---|
| CAL-01 | VAL-01 |
| CAL-10 | ANA-03 |
| CAL-12 | BAL-02 |
| CAL-21 | REL-26 |
| TRK-08 | BAL-06 |
| TRK-17 | CAL-09 |
| TRK-20 | REL-26 |
| BAL-11 | REL-13 |
| ANA-12 | BAL-05 |
| ANA-18 | CAL-04 |
| ANA-19 | TRK-11 |
| ANA-22 | REL-25 |
| COA-01 | BAL-07 |
| COA-16 | UIX-03 |
| COA-17 | CVP-06 |
| COA-22 | CVP-06 |
| CVP-01 | BAL-07 |
| CVP-02 | COA-02 |
| CVP-09 | UIX-03 |
| CVP-11 | COA-18 |
| CVP-13 | COA-07 |
| CVP-14 | COA-03 / COA-05 / COA-26 |
| CVP-16 | VAL-03 |
| CVP-17 | UIX-17 |
| CVA-01 | BAL-07 |
| CVA-02 | COA-02 |
| CVA-03 | COA-12 |
| CVA-05 | CVP-03 |
| CVA-06 | CVP-12 |
| CVA-07 | COA-03 |
| CVA-08 | COA-09 |
| CVA-09 | UIX-03 |
| CVA-10 | CVP-06 |
| CVA-11 | COA-18 |
| CVA-12 | BAL-10 |
| CVA-13 | CVP-05 |
| CVA-15 | CVP-12 |
| CVA-16 | CVP-10 |
| CVA-17 | COA-07 |
| UIX-01 | TRK-02 |
| UIX-05 | TRK-11 |
| UIX-06 | ANA-10 |
| UIX-07 | BAL-07 |
| UIX-09 | REL-25 / COA-10 |
| UIX-11 | COA-26 / COA-05 |
| UIX-12 | COA-09 |
| UIX-15 | ANA-02 |
| UIX-16 | REL-25 |
| UIX-20 | TRK-14 |
| UIX-21 | REL-28 |
| UIX-23 | REL-17 |
| REL-33 | CAL-02 |

## 12. Phased Development Roadmap

### 12.1 Principles

- **Foundations first, in data-flow order.** Calibration, then players, then ball and events, then analytics, then coaching. Each layer's errors flow into every layer after it, and the coaching report shows all of them at once.
- **Measure before tuning.** Freeze a fixed-camera evaluation library and a scorer (Phase 0). Run it before and after every change. Never tune on the held-out venues.
- **Hide what is not validated.** Shipping fewer, trustworthy features beats shipping many unproven ones: ratings, distance, turnovers, featured kinds below their precision target.
- **Run a parallel product track.** Licensing, packaging, reliability and UX work (Phase 6) does not wait for accuracy work. It starts with the Phase 0 decisions.
- **No calendar estimates.** Difficulty is given per issue. Durations were not measured and would be guesses.

### 12.2 Quick wins — start now

These are low-difficulty, high-visibility items. Most can ship before the structural work.

| Issue | Change |
|---|---|
| TRK-02 | One label per player per frame (the display depends on time) |
| TRK-06 | Physical reach veto when adopting anonymous tracks |
| BAL-07 | Goal time from the line crossing. One goal-time field for card, text and marker. Markers seek to goal − 10 s. "Build-up not seen" when under 5 s of pre-goal data exists |
| COA-03 / COA-26 | Hide numeric ratings and "Excellent" bands; no rating below a coverage floor |
| CAL-11 | Estimated 2D markers off by default; never drawn inside the visible area |
| UIX-03 | One name formatter, so no `A-P240`, `A-?s0t260` or "Player 117" in coach-facing text |
| UIX-08 | Remove the old v2 report from full matches |
| UIX-10, UIX-14, UIX-24 | Correct goal ends on the team-shape board in the second half; a stoppage message; the true source of the attacking direction |
| UIX-13 | Debug text behind an Advanced switch |
| ANA-04, ANA-05, ANA-08, ANA-09, ANA-11, ANA-15 | Fix denominators; per-player excluded counts; hide the always-failing control; gate averages built on seconds of data; count only confident turnovers; one role per player |
| CVP-04, CVP-06 (part), CVA-18, COA-13 | No "won the ball" for the conceding team in the 5 s before a goal; never show moments that failed the value gate; no suggestions from failed moments; pointer chosen by error subtype |
| REL-04, REL-10, REL-11, REL-12, REL-31 | Drop the GPL ffmpeg dependency; keep-awake and watchdog; record throughput; re-add workers; single-instance lock |
| REL-16, REL-30 | Private repository and a tagged baseline; replace or protect the public demo footage |

### 12.3 Phases

#### Phase 0 — Foundations: decisions, data and safety

**Start immediately.**

- **Goal:** make the work safe, legal and measurable before improving accuracy.
- **Issues, in order:**
  1. REL-16, REL-30
  2. XC-01
  3. REL-01 (the decision), REL-02, REL-03, REL-04
  4. VAL-01, VAL-02, CAL-15, BAL-09, COA-24
  5. REL-15
- **Exit criteria:**
  - A private repository with a tagged baseline.
  - The licensing route decided in writing, with a provenance register per model.
  - The public demo uses only cleared footage.
  - A written camera support matrix.
  - Five or more fixed-camera matches from three or more venues, with measured pitches and documented rights; two or more venues held out.
  - Truth labelled to the protocol in 13.2.
  - A GPU-free scorer that produces a **baseline accuracy report of today's pipeline on fixed-camera footage**.
  - The CPU test suite running in CI.

#### Phase 1 — Fixed-camera input and geometry

- **Goal:** turn a fixed tactical camera into accurate, honest pitch coordinates.
- **Issues, in order:**
  1. REL-18 (probe, playback proxy, frame-rate and resolution handling) and CAL-17
  2. CAL-16 (recording requirements and import check)
  3. CAL-04 (pitch size and format)
  4. CAL-03 (lens model)
  5. CAL-02 (fixed-camera mode, including the fast path)
  6. CAL-20 (automatic solve for one view, with a 4-point fallback)
  7. CAL-13 (calibration preview and accept)
  8. CAL-14 (quality report)
  9. CAL-05, CAL-18 (honest confidence)
  10. CAL-06, CAL-08, CAL-07, CAL-19 (residual faults and regression windows)
  11. CAL-11 (early)
- **Depends on:** VAL-01 and VAL-02; XC-01.
- **Exit criteria (proposed targets in 13.3 A):** on held-out fixed venues:
  - marking error and foot-position error by distance band meet target;
  - drift detection passes the bump test;
  - confidence reliability passes;
  - no invented positions;
  - the user accepts the calibration before processing.

#### Phase 2 — Players: detection, tracking, identity, roles

- **Goal:** every person on the pitch found, on the right team and in the right role, with labels that mean what they say.
- **Issues, in order:**
  1. TRK-02 and TRK-06 (early).
  2. REL-01 implementation: a licensed detector and tracker. Measure small-player recall by distance band, using a size prior from the calibration, tiling of the far band and background-model candidates.
  3. CAL-09 (one scene profile per match).
  4. TRK-07 (track-level stitching, or carried tracker state on fixed cameras).
  5. TRK-11 (line-up).
  6. TRK-04, TRK-03, TRK-05, TRK-15 (kits, keepers, officials, spectators).
  7. TRK-01 (proven players versus positions).
  8. TRK-10, TRK-13, UIX-02, UIX-04, TRK-12, TRK-14 (honest, correctable identity).
  9. TRK-09 (number exclusivity), TRK-16, TRK-19, TRK-18.
- **Depends on:** Phase 1 (pitch coordinates for reach gating and spectator masks); REL-01 decision.
- **Exit criteria:** on held-out fixed venues:
  - detection recall and precision by distance band;
  - IDF1/HOTA on labelled clips;
  - label purity of 95% or more for every label shown as a player;
  - zero duplicate-label frames and zero impossible links;
  - keeper, official and spectator error rates on target.

#### Phase 3 — Ball, events and possession

- **Goal:** a ball path without teleports, a correct live/dead timeline, restarts and goals typed and timed, and possession with known accuracy.
- **Issues, in order:**
  1. BAL-07 (early)
  2. BAL-01, BAL-02 (switching, airborne flag)
  3. BAL-08 (far-side coverage: tiles and background on fixed views)
  4. BAL-05 together with CVP-10 (the live/dead timeline in both directions)
  5. BAL-03, BAL-04 (restarts from where the ball crossed the line and the last touch)
  6. BAL-16, BAL-15, BAL-06, BAL-14, BAL-12
  7. BAL-13 (shots and saves)
  8. BAL-10 (possession: coverage, bias, re-fit on real fixed-camera data)
- **Depends on:** Phase 2 (who touched the ball, team counts).
- **Exit criteria (13.3 E–G):**
  - ball metrics meet target;
  - restart precision and recall at ±3 s;
  - live/dead accuracy;
  - goal-time error of 1.5 s or less on every goal;
  - possession accuracy at a stated coverage, with the share hidden below the coverage floor.

#### Phase 4 — Analytics

- **Goal:** every number shown is correct, consistent across tabs, honest about coverage and useful to a coach.
- **Issues:**
  - ANA-01 (relabel now, real fix after TRK-01)
  - ANA-10 (one shared metrics service for Analytics and Coaching)
  - ANA-03 (one smoothed path; hide distance until validated)
  - ANA-04, ANA-09, ANA-11, ANA-13
  - ANA-02, ANA-06, ANA-07, ANA-17, ANA-20, ANA-21
  - UIX-10, UIX-14, UIX-24
  - ANA-05, ANA-08, ANA-14, ANA-15, ANA-16, ANA-24, ANA-25, ANA-23
- **Depends on:** Phases 2–3; CAL-04.
- **Exit criteria:**
  - every row of the 7.1 verdict table reads "keep" or "gated";
  - cross-tab equality tests pass;
  - Metrica/DFL simulation bench tolerances met;
  - distance shown only if validated against GPS/LPS.

#### Phase 5 — Coaching intelligence

- **Goal:** a report a knowledgeable coach agrees with — event-first, evidence-gated, validated.
- **Early, low cost (can run alongside Phases 0–1):**
  - COA-03 short-term (hide numbers), COA-26
  - UIX-03, UIX-08
  - CVP-04, CVA-18, COA-13
  - CVP-06 (never show gate-failed moments)
  - CVA-14
- **Structural, in order:**
  1. CVP-03 and CVA-04 (outcomes from the tracked ball; one match-level event list)
  2. COA-18 (chances, shots, set pieces)
  3. COA-02 and COA-12 (one goal model, penalties)
  4. CVP-05, CVP-07, CVP-08, CVP-12
  5. COA-06, COA-07, COA-05, COA-08, COA-09, CVP-15 (selection, summaries, training, drills)
  6. COA-04, COA-23 (level, age, format and pitch-size scaling)
  7. COA-14, COA-15 (evidence gates)
  8. COA-19 (coach confirm/reject, player pages)
  9. COA-10, COA-11 (export; one engine)
  10. COA-20, COA-21, COA-25, COA-27
  11. VAL-03 throughout
- **Depends on:** Phases 2–4.
- **Exit criteria (13.3 I):**
  - every featured kind meets the precision target in a blind coach panel on held-out matches;
  - recall against coaches' lists reported;
  - zero contradictions within a report and between the two teams' reports;
  - goal analyses right on every evaluation goal;
  - summaries distinguish winner from loser in a blind test.

#### Phase 6 — Product and release engineering

**A parallel track, starting in Phase 0.**

- **Issues:**
  - **Packaging and environment:** REL-07, REL-05, REL-06, REL-24, REL-08
  - **Versioning and caches:** REL-13, REL-14
  - **Running a match safely:** REL-10, REL-31, REL-12, REL-11, REL-32
  - **Data, storage and errors:** REL-17, REL-21, REL-22, REL-23, REL-27, REL-28, REL-29, REL-19, REL-20
  - **Export:** REL-25
  - **Documentation and repository hygiene:** REL-26, REL-35
  - **Setup, legal and updates:** XC-02 (setup wizard), XC-03 (privacy and legal), XC-04 (updates)
  - **UI:** UIX-13, UIX-17, UIX-18, UIX-19, UIX-22, UIX-25 to UIX-30
- **Exit criteria:**
  - clean-VM install works offline;
  - the upgrade test passes;
  - storage management and deletion work;
  - every fault-injection case gives a plain message;
  - exports equal the screen;
  - the setup wizard takes under 5 minutes in a usability test.

#### Phase 7 — Release validation and hardening

- **Issues:**
  - REL-09 (hardware matrix and published specs);
  - the validation programme of section 13 (footage matrix, soak, fault injection, upgrade, clean install, security, coach usability test, final coach-panel results);
  - the checklist of section 14.
- **Exit criteria:** every item in section 14 passes on the release candidate.

#### Phase 8 — After the first release

- REL-34 (hosted, multi-user), ANA-26 (physical metrics after GPS validation), the 3D part of BAL-02, TRK-18 if not needed earlier.
- Everything in section 15.

### 12.4 Dependency map

```
VAL-01 + VAL-02 (truth + scorer) ───────────────► acceptance of every issue below
XC-01 (support matrix) ─► CAL-02 fixed mode ─► CAL-03 lens, CAL-04 pitch size, CAL-13 preview, CAL-14 report, CAL-16 import check, CAL-20
REL-01/02 (licensing + data rights) ─► new detector/tracker ─► TRK-07 track stitching ─► TRK-01 proven players vs positions
TRK-11 line-up ─► TRK-01, TRK-09 numbers, BAL-06 substitutions, ANA-21 minutes, UIX-03/04 names
TRK-01 ─► ANA-01/02 per-player analytics, TRK-10 halftime, CVP-08 roles, COA-19 player pages
BAL-01/02 ball ─► BAL-03/04 restarts ─► BAL-05 + CVP-10 live/dead ─► BAL-10 possession ─► ANA-11/13, CVP-03 outcomes
BAL-07 goal time ─► COA-02 one goal model, COA-12 penalties, COA-08 training from goals
BAL-13 shots ─► COA-18 chances/set pieces ─► COA-08, COA-25, COA-27
CVP-03 ─► CVP-05 reliability, CVP-06 value, CVP-12 one play one card, CVP-15 training evidence, COA-06/07
VAL-03 coach panel ─► COA-03 ratings, COA-24 thresholds, which coaching kinds ship
REL-07 installer ─► REL-05/06/08/31/17/23, XC-04 updates
```

### 12.5 Main technical risks

| Risk | Mitigation |
|---|---|
| A permissively licensed detector loses small-player recall | Retrain with the existing pseudo-label pipeline plus fixed-camera truth. Accept by distance band. Keep the size prior and far-band tiling |
| Lens and rig variety: fisheye, cylindrical panoramas, wide rectilinear | Camera profiles, per-venue calibration, a guided 4-point fallback, the import check (CAL-16) |
| Shirt numbers unreadable at the far side of a fixed wide view | Line-up plus positional slots as the honest default; player-level analytics only where purity is proven; a published resolution requirement |
| Some coaching kinds never reach precision | Ship fewer kinds; keep the rest "for review" |
| Processing time on mainstream hardware | The fixed-camera fast path (CAL-02); measure frame decimation at 50/60 fps; the cloud plan later |
| Training on customer footage | Consent policy and data cards before any customer data trains a model (REL-02, XC-03) |

---

## 13. Testing and Validation Plan

All thresholds below are **proposed internal targets** for PitchIQ. They are starting points to confirm once the first fixed-camera truth exists, not industry standards. FIFA's EPTS quality programme is a useful reference for *how* to test positional data (a reference system, RMSD), not a source of these numbers.

### 13.1 The evaluation library (VAL-01)

**Footage to record or license.** Collect rights and consent for each recording, and split it into development and held-out venues.

1. Three full matches from a fixed wide camera on a 6–10 m pole or stand at the halfway line, at three venues: natural grass, multi-line turf, and a floodlit evening game. Use 4K where possible.
2. One raw panoramic export, plus the follow-cam version of the same match.
3. A 9v9 and a 7v7 youth match on measured pitches.
4. One low tripod phone recording (1080p, variable frame rate), as a lower-bound case.
5. One session with GPS or local-positioning vests, for distance, speed and position truth.
6. A deliberate camera-bump test.
7. Optionally, SoccerTrack v2: fixed panoramic 4K, full match labels; its data licence is reported as CC BY 4.0, verify it.
8. DFL Sportec open data (tracking and events without video, CC BY 4.0) for analytics and possession benches.

**Per venue:**
- Tape-measure the pitch.
- Survey 10–20 marking points once.
- Note the camera height and position.

### 13.2 Ground truth and labelling protocol (VAL-02)

What to label, per match:

| Truth | What to label | How much |
|---|---|---|
| Positions | Feet of every player, plus marking points | ≥ 200 frames over both halves, near and far sides, crowded and isolated play |
| Identity | Every player's ID, number or name | 10 clips x 60 s at 5 Hz, including halftime and segment-boundary links |
| Roles and teams | Team, keeper, official, spectator per box | ≥ 500 boxes |
| Ball | Position, visible yes/no, airborne yes/no | ≥ 1,000 frames sampled across the match, plus every lofted ball in two 10-min windows |
| Events | Every restart, goal, shot, substitution and stoppage, with times | At least one full half |
| Possession | Team in possession per second (A / B / contested / dead) | ≥ 20 minutes |
| Coaching | See 13.3 I | — |

**Tools.** Reuse the existing labelling tools (`tools/players_eye.py`, `check_pitch_truth.py`, `ballnet_label.py`, `possession_truth.py`). The audit scripts in the evidence folder become the scorer's first metrics.

**Sample sizes.** To estimate a precision of about 50% to ±5 points at 95% confidence you need about 384 judged items per category. For ±10 points you need about 96. Report Wilson confidence intervals and gate on the lower bound.

### 13.3 Per system

**A. Pitch calibration and 2D (Phase 1)**
- **Situations:**
  - start, middle and end of each half;
  - extreme corners and the near touchline;
  - floodlight changes;
  - a bump;
  - halftime;
  - small pitches and multi-line pitches.
- **Expected behaviour:**
  - markings within a few pixels of the paint;
  - feet within target by distance band;
  - honest confidence;
  - drift detected;
  - no invented positions.
- **Metrics and proposed targets:**

| Metric | Proposed target |
|---|---|
| Marking error (fixed cameras) | median ≤ 2 px, p95 ≤ 5 px |
| Foot error, near half | median ≤ 0.5 m, p95 ≤ 1.5 m |
| Foot error, far half | median ≤ 1.0 m, p95 ≤ 2.5 m |
| Share of in-play time with a verified fit | ≥ 98% (fixed) |
| Confidence vs. error | rank correlation ≤ −0.6; HIGH means < 1 m on ≥ 95% of frames |
| Drift | any shift > 2 px detected and recalibrated within 2 s |
| Analytics steps over 10 m/s | < 0.1% |
| Sync | 0 frames of error |

- **Failure cases:** a lens model that does not converge; a pitch size that disagrees with the markings by more than 3%; automatic calibration refused.
- **Regression tests:**
  - this audit's windows: amateur 01:23–01:37, 65:54–66:25 and the segment starts 76:32, 79:26.5, 88:08.5; BAR-RMA 60:06 and 92:40–92:45;
  - a synthetic fixed clip with a known view and lens;
  - a synthetic bump;
  - a 90x55 m synthetic pitch;
  - estimated markers off by default.

**B. Player detection (Phase 2)**
- **Metrics:** recall and precision by distance band (near / mid / far) and by crowding (isolated, duel, box crowd), at the footage's resolution. Report keeper, official and ball-boy confusions.
- **Proposed targets:** recall ≥ 97% near, ≥ 90% far; precision ≥ 97% (no spectator or line false positives on the pitch).
- **Failure cases:** a dry or faded pitch rejected as "audience"; tiny far players; players merged in a crowd; overlays and logos.

**C. Tracking and identity (Phase 2)**
- **Metrics:**
  - HOTA, IDF1 and ID switches per minute on the labelled clips;
  - label purity (share of a label's time that is one human);
  - humans per label and labels per human;
  - duplicate-label frames;
  - impossible links (more than 9 m/s plus 6 m);
  - share of people stitched across segment boundaries;
  - cross-halftime link precision.
- **Proposed targets:**
  - label purity ≥ 95% for any label shown as a player;
  - duplicate-label frames 0;
  - impossible links 0;
  - boundary stitching ≥ 80%.
  - Set HOTA/IDF1 targets after the baseline. Published sport-tracking results are context, not targets.
- **Regression tests:** the invariant replays (`dups.py`, `jumps.py`); the referee windows (BAR-RMA 07:01–09:09, 63:01–64:40, 72:33–73:51); the amateur adoption jumps (67:49.5, 73:06.5).

**D. Teams, keepers, officials and spectators (Phase 2)**

| Metric | Proposed target |
|---|---|
| Team accuracy on ≥ 500 boxes | ≥ 98% |
| Keeper-labelled share of keeper-visible seconds | ≥ 95% |
| Official or spectator labelled as a player for more than 2 s | 0 |

**E. Ball (Phase 3)**

| Metric | Proposed target |
|---|---|
| Ball found within 15 px on visible-ball frames | ≥ 85% |
| "Unknown" share of in-play frames | ≤ 8% |
| Excursions to other objects per 10 minutes of play | ≤ 0.5 |
| Airborne flag on lofted balls | precision ≥ 95%, recall ≥ 90% |
| Longest blind spell, off-pitch share during play | report |

- **Regression tests:** BAR-RMA 70:39.36, 26:51.16, 89:18.00, 92:18.16, 74:26.48; amateur 88:05.75, 65:26.89, 24:05–24:18.

**F. Events and game state (Phase 3)**

| Metric | Proposed target |
|---|---|
| Restart recall / precision, per type, at ±3 s | ≥ 85% / ≥ 90% |
| Unknown restarts | ≤ 10% |
| Goal-time error | ≤ 1.5 s on every goal |
| Live/dead frame accuracy | ≥ 90% |
| Recall of dead spells longer than 5 s | ≥ 85% |
| In-play recall | ≥ 95% |
| Substitutions (±60 s) | precision ≥ 90%, recall ≥ 80% |
| Shots (±2 s) | recall ≥ 80%, precision ≥ 85% |

- **Unit tests:**
  - a ball held overhead at each touchline;
  - a goal kick with 5 teammates in the box;
  - a 6 m far-corner placement error;
  - `_goal_time` walking back over a 2 s gap in the net;
  - an end-of-period goal;
  - goal-kick team attribution.

**G. Possession (Phase 3)**
- **Metrics:** frame accuracy at a stated coverage; change F1 at ±2 s; share per half and per 15 minutes against truth; bias in attacking spells.
- **Proposed targets:**
  - accuracy ≥ 0.93 at coverage ≥ 0.70;
  - change F1 ≥ 0.70;
  - share within ±5 percentage points per half;
  - shares hidden below about 50% coverage.
- **Benches:** DFL Sportec and Metrica with a simulated camera, plus fixed-camera truth.

**H. Analytics (Phase 4)**

| Metric | Proposed tolerance |
|---|---|
| Average position | ± 2 m |
| Width, depth, line | median error ≤ 2 m |
| Distance (GPS) at ≥ 90% coverage | ± 5% |
| Peak speed | ± 0.5 m/s |
| Turnover precision | ≥ 0.85 |
| Formation agreement by phase | against blind coach labels |

- Every metric is also checked across tabs: the same number in Analytics, the 2D tab and Coaching.
- **Regression:** golden analytics JSON for the evaluation matches with tolerances; a nightly simulation bench.

**I. Coaching (Phase 5)** — the coach panel (VAL-03):
1. **Recall truth.** Two qualified coaches per team, working independently, list:
   - the 10–15 moments they would show;
   - the cause of each goal;
   - their top 3 training priorities;
   - a 1–5 grade per category.
2. **Blind precision review.** Two other coaches rate every featured moment, goal key moment and training item:
   - correct / partly / wrong;
   - worth showing or not;
   - right for the level or not.
3. **Agreement.** Measure Cohen's or Fleiss' kappa first. Categories where coaches disagree are not automated as "clear".
4. **Metrics:**
   - precision by moment kind, with Wilson intervals;
   - recall against the coaches' lists (±5 s, same team);
   - goal-time error and goal-cause agreement;
   - rank correlation between ratings and coach grades;
   - share of relevant training items;
   - contradiction rate (target 0);
   - level suitability, judged on one match generated at 3 levels.
5. **Release rule.** Feature a kind only if the lower 80% bound of its held-out precision is ≥ 0.75 (proposal). Hide others or mark them "for review".
6. **Seed set.** This audit's judged items: 48 BAR-RMA and 41 amateur moments, 7 goals and 8 sampled windows.

**J. User interface**
- **Coach usability test.** 6–8 coaches on scripted tasks:
  - set up a fixed-camera match;
  - explain a conceded goal;
  - follow one player;
  - fix an identity;
  - export;
  - name the teams.

  Proposed target: SUS ≥ 75.
- **Scripted regression:**
  - no duplicate labels;
  - no internal ids in coach-facing text;
  - possession and goal times equal across tabs;
  - board ends correct in both halves;
  - corrections round-trip;
  - export equals the screen;
  - no label overlaps on key frames;
  - screenshots at 375, 768 and 1440 px;
  - axe-core with 0 serious issues.
- **Performance budgets** on an 8 GB reference laptop: segment switch < 0.5 s; tab heap < 600 MB.

**K. Reliability and performance** — see REL in section 11 and below:
- **Hardware matrix:**
  - GPUs with 8, 12, 16 and 24 GB, across two generations;
  - 6, 8 and 16 CPU threads;
  - 16 and 32 GB RAM;
  - Windows 10 and 11;
  - the oldest supported driver.

  Record time per 90 minutes and peak memory. Target: no out-of-memory errors and no manual steps.
- **Footage matrix:**
  - 720p, 1080p and 4K;
  - 25, 30, 50 and 60 fps;
  - H.264 and H.265;
  - constant and variable frame rate;
  - MP4, MOV and MKV;
  - 90–130 min files, a truncated file, and split files.

  Each file either processes with 0-frame sync error at 20 random checks, or is refused with a clear message.
- **Soak:** three matches back to back, then 24 h with the page open.
- **Fault injection:**
  - kill the server or a worker at each stage;
  - power-off;
  - disk full;
  - sleep;
  - GPU driver reset;
  - remove the video's drive;
  - go offline;
  - double launch.

  Expect no corruption, a resumable state, a plain message, and no lost corrections.
- **Upgrade test** N → N+1, with nothing disappearing and no stale cache served.
- **Clean install** on a fresh VM.
- **Security:**
  - Host and Origin fuzzing;
  - cross-site POSTs;
  - path traversal;
  - oversized and non-video uploads;
  - two tabs at once.

**L. Licensing.** A licence scan of the installed bundle, plus an inventory sign-off: every component, weight file and constant set marked cleared or replaced.

### 13.4 Regression suite and CI

- **Every commit (CPU, CI):**
  - the unit suite;
  - invariant replays on saved results: duplicates, impossible links, cross-tab equality, no internal ids, goal-time consistency;
  - golden JSON comparisons.
- **Nightly and before a release (GPU):**
  - process the evaluation library;
  - run the scorer;
  - compare against the previous release.

  A regression beyond tolerance blocks the release.

### 13.5 When is a feature reliable enough to sell?

A feature ships un-hidden only when all of these hold:
1. It has a named metric and a written target.
2. It meets the target on **held-out fixed-camera venues** never used for tuning, judged on the lower confidence bound, for every footage type in the support matrix.
3. Its numbers agree everywhere they appear.
4. It shows its coverage and confidence to the user.

Otherwise it is hidden or labelled "beta". Publish the validation table with each release, and re-measure after every model or rule change.

---

## 14. Release Readiness Checklist

Each line is pass/fail on the release candidate. Section 11 holds the full criteria.

**Legal, IP and privacy**
- [ ] Code is in a private repository; the release is tagged from a clean tree; a backup restore is verified (REL-16)
- [ ] The installed bundle has no AGPL/GPL component per a licence scan, or a commercial licence plus written terms from the checkpoint's author are in place (REL-01, REL-04)
- [ ] A data card exists for every shipped model; rights or consent are documented for all training data; legal has signed off (REL-02, REL-03)
- [ ] Third-party notices are complete (REL-26)
- [ ] EULA, privacy notice, retention policy and a club consent template are published (XC-03)
- [ ] Public demos use only cleared footage (REL-30)

**Install and run**
- [ ] The installer works on a clean Windows VM with an NVIDIA GPU and no Python; works offline; stores data outside the install folder; uninstalls cleanly (REL-07)
- [ ] Every model ships and is verified at startup; a missing or corrupted model is reported, never silently replaced (REL-06, REL-24)
- [ ] Finished matches open without CUDA (REL-08)
- [ ] A second launch opens the running instance; two schedulers can never share a manifest (REL-31)
- [ ] A full match completes with the sleep timer on; a hung worker is retried (REL-10)
- [ ] Minimum and recommended hardware are published, backed by the hardware matrix (REL-09)

**Footage and setup**
- [ ] The camera support matrix and recording guide are published; the import check warns below the minimum (XC-01, CAL-16)
- [ ] Every file in the footage matrix processes with 0-frame sync error or is refused with an actionable message (REL-18, CAL-17)
- [ ] The setup wizard (venue, pitch size, calibration preview, teams, kits, line-up, periods) takes under 5 minutes for a first-time coach (XC-02)

**Calibration and 2D**
- [ ] Fixed-camera marking and foot-position errors meet target on held-out venues (CAL-02, CAL-03, CAL-04, CAL-15)
- [ ] The camera-bump test passes (CAL-02)
- [ ] Calibration confidence passes the reliability check (CAL-05, CAL-18)
- [ ] No estimated position is drawn by default (CAL-11)

**Players**
- [ ] Zero duplicate-label frames on the evaluation matches (TRK-02)
- [ ] Every label shown as a player meets the purity target; the rest are shown as positions (TRK-01, ANA-01)
- [ ] Keeper, official and spectator error rates meet target (TRK-03, TRK-04, TRK-05)
- [ ] The line-up input works; names are consistent everywhere; no internal ids reach the user (TRK-11, UIX-03, UIX-04)
- [ ] Identity corrections round-trip and survive re-processing (UIX-02, REL-21)

**Ball, events, possession**
- [ ] Ball metrics meet target, with no object-switch excursions in the regression windows (BAL-01, BAL-08)
- [ ] Goal time is within 1.5 s on every evaluation goal, with one time on every screen (BAL-07)
- [ ] Restart precision and recall and live/dead accuracy meet target (BAL-03, BAL-04, BAL-05, CVP-10)
- [ ] Possession accuracy at a stated coverage; the share is hidden below the floor (BAL-10)

**Analytics**
- [ ] One metrics service, with cross-tab equality tests passing (ANA-10)
- [ ] Distance and speed are hidden, or validated against GPS (ANA-03)
- [ ] Youth formats and the entered pitch size are used everywhere (ANA-06, CAL-04)
- [ ] Every remaining metric meets its tolerance (13.3 H)

**Coaching**
- [ ] Every featured moment kind meets the precision target in the blind coach panel on held-out matches (VAL-03, CVP-03)
- [ ] There is one goal model, and goal analyses are right on every evaluation goal (COA-02, BAL-07, COA-12)
- [ ] No numeric rating appears without calibration; none on low coverage (COA-03, COA-26)
- [ ] Zero contradictions within a report and between the two teams' reports (COA-05, CVP-12)
- [ ] Every training topic rests on verified evidence and has a drill matching age, format and objective (CVP-15, COA-09)
- [ ] The real report exports as PDF/HTML identical to the screen (COA-10)

**User interface**
- [ ] The coach usability test meets target; the scripted UI regression passes; performance budgets are met (13.3 J)
- [ ] No debug text appears in the coach view (UIX-13)

**Reliability and quality gates**
- [ ] Soak, fault-injection, upgrade and clean-install tests pass with no data loss (13.3 K)
- [ ] Storage deletion and retention work (REL-17)
- [ ] The CPU suite and the GPU accuracy gate are green on the release commit (REL-15, VAL-02)

**Documentation and support**
- [ ] User documentation matches behaviour, with every stated limit verified (REL-26)
- [ ] An error catalogue and a diagnostics bundle exist (REL-23)

---

## 15. Future Enhancements

These should not delay the first release.

- **Hosted processing** and multi-user access, including the authentication, tenancy, job-queue and stateless-API work (REL-34), following the cloud plan (portable models, no machine-specific caches).
- **Physical metrics:** distance, speed zones, sprints and peak speed, once validated against GPS (ANA-26).
- **3D ball trajectories** between ground contacts using the known camera, for pass and shot heights (BAL-02).
- **A soccer-specific re-identification model** trained on cleared data, if not already needed for release (TRK-18).
- **Advanced tactical valuation:** pitch control, expected threat or possession value, pressing intensity, line-breaking passes, off-ball scoring opportunity (RES §10–11). Only on validated tracking, and only with coach validation.
- **Offside, fouls and cards** (BAL-13).
- **Multi-camera and panoramic rigs:** stitch several fixed cameras, or ingest raw panoramas directly.
- **Per-player highlight reels** and shareable clips with overlays, plus a parent or player view with club permissions.
- **Season views:** player and team trends across matches, development tracking, opponent scouting.
- **A session planner** with a coach-customisable drill library.
- **Interoperability exports** for video-analysis tools and common tracking and event formats.
- **Near-live processing** at the venue, for halftime feedback.
- **A tablet or mobile viewer** for finished analyses.
- **Multilingual reports.**
- **Learning from coach corrections** to improve the models, with consent and data cards (XC-03).
