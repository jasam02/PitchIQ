# Player Identity V2: one person per real player across a full match

Started 2026-11-18 from the spec "PitchIQ - Full-Match Player Identity V2: Global Re-ID, Jersey Recognition, Roster
Constraints, and Accurate Player Analytics". This file is the assessment written before any code changed, followed by
what was built and measured. Nothing in it is a claim that was not measured; numbers come from the user's saved
matches, read only (no match folder was written, nothing was re-tracked).

Matches used:
- **CAN-ISL**, a tactical-wide broadcast at 1080p (`runs/3a043f106ecf56c2/matches/20261101-035319-ba987c`, 33 segments).
- **Veo**, an amateur single-camera match at 1080p (`runs/5333c76af787e77b/matches/20261114-043617-f7d431`, 30 segments).

## Part 1: assessment (before coding)

### 1. Why one match produces hundreds of labels

The identity of a player is built in four layers. Each layer stops at a point the next one does not repair.

| Layer | CAN-ISL | Veo |
|---|---|---|
| Local tracks (BoT-SORT, all segments) | 11,875 | 33,832 |
| Segment identities (one run's `A-07`) | 803 | 775 |
| Player sightings that got an identity in their run | 77.1% | 32.2% |
| Stitched fragments (identities joined over the segment overlaps) | 395 | 714 |
| Fragments that begin 3 s or less after a segment start | 273 | 548 |
| People shown (fullmatch/persons.py) | 322 | 608 |
| People joined automatically | 3 (keepers) | 2 (keepers) |
| People shown as a sure slot / an estimate `A-04?` / unplaced `A-?` | 20 / 274 / 26 | 20 / 378 / 208 |

The causes, each measured:

1. **Every 180 s segment starts its identities from nothing.** The three workers run in parallel and share no ids. A
   segment yields 16-26 player identities on CAN-ISL.
2. **The overlap stitch only works when both runs had named the player in the 6 s they share.** On CAN-ISL, 407
   identities were stitched and 253 were not. In 200 of those 253, the previous run had a box on the same person in
   the shared frames, but its local track was anonymous: the run's re-identification had deferred the decision. An
   example from the events: "best A-04 .42, also A-05 .42", the player missing 70-100 s. The run ended before it
   decided. 42 more were refused by the vote thresholds; 7 overlapped an official, and 4 had no box at all.
3. **Nothing joins fragments across a gap automatically.** This was a deliberate choice on Oct 31: links scored .95 or
   more were right only 54-74% of the time. persons.py lays a team's fragments into ten time-ordered places (a
   min-cost flow) and shows every later holder of a place as an estimate (`A-04?`). People stay one per fragment.
4. **The appearance model cannot tell teammates apart.** It is a generic OSNet x0.25 on CPU with 6 gallery samples per
   identity. See point 3 below.
5. **On amateur footage, most sightings never get an identity at all.** Only 32% do on Veo; the rest are anonymous
   tracks. In the coaching data they appear as `A-?s<segment>t<track>`.

Not every high number is a different person. 32 CAN-ISL fragments are excluded:
- 27 are a box on a broadcast graphic;
- 3 are officials or staff;
- 2 are people beyond the lines.

Veo has 99 such fragments, mostly people off the pitch. Identity switches inside visible tracking and false merges
cannot be counted without labels. The proxies are:
- 154 (CAN-ISL) and 61 (Veo) local tracks that carried more than one identity in their run;
- 2 stitched chains that join a keeper and a player.

### 2. The current identity architecture

| Concept | Where it is made | Kept how long |
|---|---|---|
| Local track id | soccer/local.py (BoT-SORT) inside a run | until an occlusion, an exit or a cut |
| Segment identity `A-07` | soccer/identity.py (IdentityManager): promotion, deferred re-ID with margins, galleries of 6 | one run (180 s) |
| Fragment `A-57` (match chain) | fullmatch/identities.py: overlap IoU >= .5, mutual best, >= 8 frames | the match |
| Person `A-P007` | fullmatch/persons.py resolve(): fragments joined only by keepers' goal side or by the coach | the match |
| Slot `01`-`10`, `GK` | persons.solve_places (10 time-ordered paths per team), number_places | display only |
| Display `A-04` / `A-04?` / `A-?` | persons.resolve, corrected_index | display only |

Other facts:
- There is no jersey number anywhere.
- Lost players are MISSING or OFF_SCREEN identities within a run, then simply absent from the fragment's samples.
- Officials are NON_TARGET in the run and never become identities. At match level, persons.flag_non_players drops
  overlays, people off the pitch and people not in the kit.
- Substitutions are only candidates (persons LOOK_SUB, gamestate).
- Analytics (fullmatch/analytics.MatchSamples, soccer/analytics.py) group samples by fragment and map them to people
  through `intel.aliases_of`. A join therefore changes heatmaps, trails and coaching with no other code change.
- Trails already break across unseen gaps longer than 1 s and across jumps, and the page calls the distance "Distance
  observed".

### 3. The appearance model and how good it is

Truth comes from the chains the overlap stitched: segment k's identity and segment k+1's are the same person. Against
them, each test compares a player's crops with all same-team identities of a later segment. Only crops at least G
seconds from the boundary are used.

| Test (CAN-ISL) | current: 6 saved samples | current OSNet on all crops | adapted model |
|---|---|---|---|
| next segment, G = 60 s: top-1 of ~9 (chance 11%) | 24.8% | 44.4% | 56.3% |
| next segment, G = 60 s: AUC | .607 | .698 | .872 |
| two segments later, G = 60 s: top-1 / AUC | - | 28.5% / .630 | 44.9% / .797 |
| three segments later, G = 60 s: top-1 / AUC | - | 25.3% / .611 | 33.7% / .709 |

Kit-colour histograms score an AUC of .52-.56: no use between teammates.

The **adapted model** is a small CNN trained on the match itself, from scratch and with no labels:
- crops of one segment identity are positives;
- people seen in the same frame are negatives, which are certainly different people.

It is trained on 93,387 clean crops, cut from one 131 s pass over the video, in 95-150 s on the RTX 5080. It was
designed on CAN-ISL and run unchanged on Veo (21-52 test anchors there):

| Veo test | OSNet AUC | adapted AUC |
|---|---|---|
| next segment, at the boundary | .791 | .929 |
| next segment, 60 s | .734 | .886 |
| next segment, 90 s | .778 | .916 |

Averaging a person's whole history is worse than the most recent fragment (top-1 35% against 43% on CAN-ISL), because
appearance drifts over a match.

### 4. Segment stitching

The stitching is described under point 1. Its accepted pairs are reliable: two of about 400 joined a keeper and a
player, and the 'mixed' rule already holds those apart. The loss is coverage, not accuracy.

### 5. Player crops and shirt numbers available

| Player box height (px) | p50 | p90 | p99 | Long fragments with >= 3 clean crops of 70 px / 100 px / 140 px |
|---|---|---|---|---|
| CAN-ISL (1080p) | 40 | 57 | 74 | 29% / 0% / 0% |
| Veo (1080p) | 61 | 98 | 174 | 76% / 35% / 20% |
| BAR-RMA (1080p, light runs) | 51 | 66 | 84 | - |
| BAR-FEY (720p, light runs) | 39 | 56 | 65 | - |

By eye, on contact sheets of the largest crops:
- **Veo:** numbers are clear (52, 15, 24, 33, 14, 12 ...).
- **CAN-ISL:** a few are clear (5, 7, 13, 17) on the 82-129 px crops, which are the largest 0.5% of sightings.

Shirt numbers can therefore be strong evidence on amateur footage and occasional evidence on tactical-wide broadcasts.

### 6. The research, compared

The full review, with sources and licences, is in [PLAYER_IDENTITY_RESEARCH.md](PLAYER_IDENTITY_RESEARCH.md). In
it, [V] marks a fact checked against a source, [I] an inference and [U] what is unverified.

| Resource | What it does over time | Usable here | Licence |
|---|---|---|---|
| SoccerNet Game State Reconstruction (Somers et al. 2024), sn-gamestate / TrackLab / PRTReID | identity = role + team side + jersey; GS-HOTA metric; 30 s clips; per-tracklet jersey vote with no threshold | the identity model and the metric; not the code | GPL-3.0 (sn-gamestate), MIT (TrackLab), Hippocratic 3.0 (PRTReID); SoccerNet data under an NDA |
| From Broadcast to Minimap (Golovkin et al. 2025, the 2024 winner) | splits tracklets by jersey or team change; merges the same jersey + team when not overlapping and feasible; then re-ID | the order of the tiers and the constraints | no code |
| SportsSUSHI (Koshkina et al. 2025) | a hierarchical GNN over tracklets with re-ID, field-position, jersey and team edges; field position gave the largest gain | ideas only (position, jersey edges) | code not released; windows of about 41 s |
| Jersey numbers: sn-jersey, Koshkina & Elder 2024, PARSeq | per tracklet: drop outlier frames, a legibility gate, torso crop, PARSeq, thresholded weighted vote with "unknown"; 87.5% per tracklet on SoccerNet | the voting with abstention; PARSeq as a base | pipeline CC BY-NC 3.0 (research only); PARSeq Apache-2.0 (weights 95 MB / 24 MB) |
| BoxMOT | BoT-SORT, StrongSORT, OSNet, GTA tracklet post-processing | nothing as a dependency | AGPL-3.0 (GTA's own code, gta-link, is MIT) |
| GIF (Wojtulewicz et al. 2026) | assigns tracklets to a global-ID gallery by linear assignment and majority vote; about 5 min spans | the roster-slot assignment idea | no licence, partly released; no reject option |

None of them reports identity accuracy over 90 minutes: every SoccerNet task is a 30 s clip. The only public full-match
set with persistent ids found is SoccerTrack v2 (10 amateur matches, CC BY 4.0, about 257 GB), which was not
downloaded. Generic re-ID matched SoccerNet players right about 33% of the time at a 12 s gap, and 62% after soccer
fine-tuning (SportsSUSHI's table), which is in line with point 3.

Techniques adapted:
1. **Split before merge.** A fragment whose readings show two numbers, or whose team flips, is cut first. This follows
   Golovkin and GTA.
2. **Tiers with hard cannot-links,** checked over the whole merged cluster after every merge:
   - first, the same confident number on the same team;
   - then short gaps with appearance and position;
   - long-gap appearance only where held-out precision allows it.
3. **Thresholds calibrated inside each match** (the ReMOTS idea): two fragments seen in one frame are certainly
   different people, so their similarities give the false-merge rate of a threshold with no labels.
4. **Roster places with a reject option,** after GIF and Maglo 2022. This is the existing min-cost flow, with
   'unplaced' as the reject option.
5. **Field position as a feature,** after SportsSUSHI. It is already in the places' role, place and reach features.
6. **Per-match label-free re-ID adaptation** (Maglo 2023 reports a small gain). Here it measured a large one:
   AUC .70 -> .87 at 60 s gaps.

Licensing found on the way:
- **The app is already AGPL-3.0 through Ultralytics** (YOLO and its BoT-SORT). Closed commercial use needs
  Ultralytics' enterprise licence.
- The training data of the shipped `osnet-x025.onnx` is not recorded. If it came from the common model zoos, it was
  trained on research-only data.

### 7. The proposed association

The link evidence was measured with known answers. The bench (scratch `identity/exp/link_bench.py`) does this:
1. Cut every stitched chain at each of its boundaries and hide G seconds around the cut.
2. Fit the link model on one half of the match.
3. Run the places on the other half.

| CAN-ISL, test half 0 / 1 | current link model | + adapted appearance |
|---|---|---|
| overlap hidden: pair AUC | .835 / .779 | .905 / .841 |
| overlap hidden: places' links right | 72% / 65% | 74% / 66% |
| overlap hidden: links with flow confidence >= .9 and a log-odds lead >= 3 | - | 88/89, 58/58 |
| 60 s hidden: pair AUC | .732 / .675 | .876 / .806 |
| 60 s hidden: places' links right | 39% / 30% | 55% / 40% |
| 60 s hidden: links passing the same rule | - | 0 / 0 |

So:
- **Short gaps** can be joined automatically with very high precision.
- **Gaps of a minute or more** on a tactical-wide broadcast cannot, from appearance and places alone. For 256
  boundary-born CAN-ISL fragments, the nearest same-team fragment that ended before them ended 6 s or less earlier
  for 58, 6-30 s for 55, 30-120 s for 137, and more for 6.

The resolver is staged:
1. Segment overlaps: adopt the anonymous boxes the overlap proves (the 200 cases above).
2. Short gaps: automatic joins under a rule validated on held-out halves.
3. The whole match: the ten places per team (the existing min-cost flow) on the new link scores, as estimates.
4. Shirt numbers: confirmed numbers join and forbid at any gap.
5. Conflicts: co-presence, time overlap, two confirmed numbers.
6. Review: the user decides what remains, ranked by what it unlocks.

A join is committed only when nothing forbids it at the level of the whole person, which stops transitive errors:
- the two people were never seen together and never overlap in time;
- they are on the same team;
- a keeper is not joined to an outfield player;
- their confirmed numbers do not differ;
- no manual "different player" separates them.

### 8. Data model

- **Local track:** unchanged.
- **Tracklet:** the resolver's node, a fragment (a stitched chain). It stays split where 'mixed' applies.
- **Person:** a stable id (the earliest fragment's number, as now), its tracklets, and a state:
  - CONFIRMED: by the user;
  - HIGH: an automatic join under the validated rule;
  - PROVISIONAL: a place estimate;
  - UNRESOLVED;
  - CONFLICTED.
- **Jersey number:** separate from the id, with evidence (readings with time, crop quality, confidence) and a state:
  CONFIRMED, POSSIBLE or UNKNOWN.
- **Slot and display:** as today.
- **Versions:** resolver version, appearance model version, jersey model version and input fingerprints, stored in
  `assembly/identity/`.

### 9. Shirt-number recognition

| Option | Accuracy known | Licence | Needs |
|---|---|---|---|
| Koshkina & Elder pipeline (PARSeq fine-tuned on SoccerNet + ViTPose torso crops) | 87.5% per tracklet on SoccerNet broadcast crops | CC BY-NC 3.0, SoccerNet-trained: research only | a download |
| PARSeq as released | 80.5% zero-shot on SoccerNet inside that pipeline | Apache-2.0 | a 24-95 MB download (the user's permission) |
| A small two-digit reader trained on the user's own crops (the 2024 winner used a 32x32 two-head classifier) | to be measured | the user's own | labels read by eye from the user's matches; no download |

Chosen first: **the own reader.** The reasons:
- it is licence-clean and needs no download;
- the Veo crops carry clear numbers;
- labels read by eye are needed anyway to measure any reader.

PARSeq stays an option to compare, if the user agrees to the download. No source states a minimum legible crop size,
so the read rate is measured against the player's height in pixels.

### 10-11. Roster and substitutions

- The ten places per team stay the roster constraint (10 outfield plus a keeper active at once).
- A team with fewer active players (a red card) simply leaves places empty: nothing fills them.
- A place passing to someone with a different confirmed number, or clearly unlike the previous holder, is a
  substitution candidate.
- The incoming player is always a new person. The user confirms the substitution.

### 12. Manual review

The existing roster drawer gains a review list:
- side-by-side crops of the person and of the candidate fragment, with timestamps, team and number evidence;
- SAME (must-link), DIFFERENT (cannot-link) and NOT SURE;
- ordered by the observed time a decision would join, times how uncertain it is.

Decisions are corrections (assembly/corrections.json, reversible). The resolver never overrides them; it reports a
conflict instead.

### 13. Analytics

No new mechanism is needed, because analytics already read people through aliases. Per person, the panel adds:
- coverage: observed seconds, number of fragments, identity state;
- "observed distance" (trails already break across gaps longer than 1 s).

### 14. Expected overhead per match

Measured on the bench:
- crop pass about 2 min;
- adapted model 2-3 min on the GPU;
- linking seconds.

Shirt numbers depend on the model.

### 15. Risk of wrong joins

- A wrong join corrupts two players' analytics. The automatic rule is chosen on one half and judged on the other.
- Joins are reversible.
- Everything the rule does not prove stays an estimate shown with '?'.

## Part 2: what was built and what it measured

### Files

| File | What it is |
|---|---|
| `fullmatch/reid/crops.py` | the players' boxes of every segment sampled once a second; clean crops (isolated, not cut by the frame edge, tall enough) and per fragment up to 6 reference images, all from one sequential pass over the video |
| `fullmatch/reid/model.py` | the match's own appearance model: a small CNN trained on the match without labels (positives: one identity at different times; negatives: people in the same frame) |
| `fullmatch/reid/__init__.py` | the identity evidence: head / tail / whole galleries per fragment, the match's certain-different scale, the cache (`assembly/identity/`), the reference strips |
| `fullmatch/reid/jersey.py` | shirt numbers: readings to occasions to a fragment's or person's number (confirmed, possible, conflicted, unknown), hand-overs; reader-agnostic |
| `fullmatch/persons.py` (VERSION 3) | the link model stacked with the match's own appearance (LINK_V3); automatic joins (JOIN_*); shirt-number cannot-links and joins; the 'different' correction; joins checked against the whole person; conflicts listed |
| `fullmatch/review.py` | the ranked "Same player?" questions |
| `fullmatch/intel.py` | the match build makes or reuses the evidence before the people |
| `fullmatch/corrections.py` | two new corrections: 'different' (a cannot-link) and 'unsure' (skip) |
| `fullmatch/routes.py` | `GET /api/match/identity/review`, `GET /api/match/identity/thumb`; identity details in the analytics' player entries |
| `match.js`, `index.html` | the "Same player?" section of the roster review: the two players' reference strips, Same / Different / Not sure |
| `analytics.js` | the player panel's Identity and Shirt number rows |
| `tools/identity_bench.py` | evidence, links (the cut-chain bench, two folds), fit (the shipped weights) |
| `tests/test_identity_v2.py` | 24 tests: evidence helpers, number consensus, joins, constraints, review, corrections, routes |

### The four identities, as they are now

- **Local track:** the run's BoT-SORT id, unchanged.
- **Fragment:** a stitched chain of segment identities, the resolver's node.
- **Person:** fragments joined by:
  - the automatic rule (sub-second junctions);
  - the same confirmed shirt number;
  - a keeper's goal;
  - you.
  Its state is confirmed (by you), sure (a slot's first holder or joined to it automatically), an estimate, or
  unresolved.
- **Shirt number:** the person's own field, never its id. It is confirmed only by the consensus rule.
- **Slot:** the place it holds (`A-04`, `A-04?` for an estimate, `A-?`).

Analytics, trails and coaching follow the people through the alias map, as before.

### Measurements (known answers, read only)

**Appearance.** Measured before any code and summarised in Part 1, point 3.

**Linking: cut chains with known answers.** The link model is fitted on one half and judged on the other, on
CAN-ISL:

| | link model alone | + the match's own appearance |
|---|---|---|
| pair AUC, ~0.2 s gap (half 0 / half 1) | .835 / .779 | .905 / .841 |
| pair AUC, 60 s gap | .732 / .675 | .872 / .796 |
| places' continuations found, 60 s gap | 67/158, 57/175 | 110/158, 85/175 |

The automatic rule is a flow confidence of at least .8, a lead of at least 2.5 log-odds and a gap of at most 1 s:
- CAN-ISL: 117 of 118 joins right;
- Veo: 13 of 13;
- none wrong where the true continuation had been hidden.
At gaps of 2-6 s the few links that pass were 75-100% right, and at 10 s and more about half; such gaps never join
automatically.

**The user's matches as they are, before and after** (in memory, nothing written):

| | CAN-ISL before | CAN-ISL after | Veo before | Veo after |
|---|---|---|---|---|
| people | 322 | 317 | 608 | 608 |
| joined automatically | 3 (keepers) | 8 (keepers + 5 sub-second joins) | 2 | 2 |
| observed time in people of 2+ fragments | 5.3% | 8.7% | 0.7% | 0.7% |
| estimates `A-04?` / unplaced `A-?` | 274 / 26 | 271 / 24 | 378 / 208 | 435 / 151 |

Two evidence builds of CAN-ISL from scratch gave the same 5 joins, the same 272 place links and the same scale.

**Runtime and memory** (CAN-ISL, 96 minutes, RTX 5080):
- the evidence: 286 s in total (32 s reading the segments, 95 s the video pass, 144 s training, 14 s embedding);
- peak RAM 3.1 GB, peak GPU memory 3.0 GB allocated (3.9 GB reserved), most of it from embedding 1,024 crops at a
  time (the batch is now 256; not measured again);
- the people with the evidence: 2.8 s.
The cache is 31 MB of evidence plus 2.5 MB of reference images per match.

**Real junctions, judged by shirt numbers read by eye.** The scratch tools `jersey/make_sheets.py`, `EYE_BRIEF.md`
and `eval_truth.py` did this:
- Fragments with large crops were drawn as sheets: up to 8 crops each, at least 3 s apart, at source resolution.
  - Veo: 152 fragments, crops of at least 90 px.
  - CAN-ISL: 112 fragments, crops of at least 66 px.
- Four readers working only from the images read every crop on its own: a number, unsure, none, or another player.
- A fragment's number is the one read clearly. Two fragments of one team with the same number are one player; with
  different numbers, two.

| Veo: 92 fragments with a number, 203 same-player pairs among them | before | after |
|---|---|---|
| pairs one person | 0 | 0 (no automatic join qualified) |
| the places' estimated continuations between two labelled fragments, right | 17 of 24 | 19 of 28 |
| the review's top 30 questions with both sides labelled: the same player | - | 7 of 9 |
| **with the eye-read numbers given as confirmed** (a perfect reader of these crops; an upper bound) | - | 51 number joins: 101 pairs one person, 0 wrong; people 608 -> 557; 27% of the observed time in people of 2+ fragments (0.7% before) |

Of the 203 same-player pairs, the perfect reader still leaves some apart. 22 have a fragment without usable pitch
positions; 9 overlap in time and 1 was seen together, which means a misread or a fragment that follows two
players; 6 have an appearance against the join. Every one of these is refused rather than forced.

On CAN-ISL the numbers are rarely legible: players have a median height of 40 px. 7 of the 10 sheets were read
(the last 3 were stopped, since they could not change this); their 23 labelled fragments give only 6 same-player
pairs:
- before: no join, and the 1 estimated continuation between labelled fragments was wrong;
- after: the 1 automatic join between labelled fragments is the B-31 / B-37 junction described below, and the
  estimate was again wrong;
- with the eye-read numbers given as confirmed: 4 number joins, all 4 right; people 322 -> 314.
The sample is far too small to measure on.

What the reading itself showed:
- **Fragments are often not one player.** In 17% (Veo) and 22% (CAN-ISL) of the labelled fragments, at least one crop
  shows a different player: 6.5% and 7.1% of the crops.
- **The match's own appearance only weakly flags them.** A fragment's most unlike crop, or its best split in time,
  separates them with AUC .65-.76 (scratch `split_exp.py`), so nothing is split automatically.
- **One CAN-ISL automatic join links fragments whose numbers disagree:** #20 read at 19:40 in B-31, #7 at 31:09 in
  B-37. The frames around the 0.04 s junction (23:51.96 to 23:52.00) show the same player carrying on, so the join is
  right where it was made. One of the two stitched fragments had already changed player somewhere else.
- **Numbers must be compared within a team.** Number 15 is worn by a player of each team on the Veo match, and the
  blue team has both 32 and 52.

**The page, checked live.** This ran on a copy of the CAN-ISL match in a scratch git worktree with its own server on
port 8767. The user's match folder was not touched.
- The match build made the evidence from the video, with progress shown ("Reading the players from the video",
  "Learning what this match's players look like"), then the people and the state: 5 automatic joins, 0 conflicts.
- "Same player?" showed 6 questions with both players' reference strips (12 of 12 images loaded).
- Each answer behaved as intended:
  - Not sure: stored as 'unsure' and the question left the list;
  - Same player: the two fragments became one person, 'joined by you', 40 min observed;
  - Different player: stored as 'different'; the places were solved again and the state rebuilt.
- The Analytics panel showed the joined player as "Identity: 2 fragments, joined by you · confirmed by you". Of their
  40 min observed, 30.0 min had pitch positions trusted enough to count.
- Found and fixed on the way:
  - the page's `rv-meta` rule had laid the cards out in three narrow columns;
  - the confirmation repeated the same slot label twice.

**Tests.**
- `tests/test_identity_v2.py`: 24 new tests, all passing.
- The whole suite: 2,912 tests OK (6 skipped), 750 s.
- The existing people tests still pass unchanged. Their one sentence saying nothing joins automatically was reworded
  to say "without identity evidence, across a real gap".

### What is not done, and why

- **Shirt numbers have no reader.**
  - A small reader trained on synthetic numbers (local fonts) plus by-eye labels read 1 of 39 numbered test crops:
    synthetic shirts are too unlike real ones.
  - The research's licence-clean option is PARSeq (Apache-2.0, 24 MB tiny or 95 MB base weights from its GitHub
    release, plus the `timm` package). It needs the user's permission to download. The training data of its weights
    is not stated.
  - Everything after the reader is built and tested: occasions, consensus, cannot-links, joins and conflicts.
- **Adopting the anonymous tails at the segment overlaps is not built.** The audit found 200 of 253 CAN-ISL boundary
  misses there. It would change the assembly and need a re-assembly of saved matches. The adopted tracks mostly
  begin 6-120 s before the boundary, so they would add sightings rather than joins.
- **Long gaps on a tactical-wide broadcast are not joined automatically.** Players there are 40 px tall, and no
  measured evidence reached the precision target. They stay estimates for the review.
- **Substitutions** are as before: candidates, confirmed by the user. A substitute is always a new person.
- **Identity metrics such as IDF1 / HOTA** need box-level identity truth over a full match, which does not exist for
  these matches. SoccerTrack v2 (CC BY 4.0) has it but was not downloaded.

## Part 3 (2026-11-21): shirt numbers read by PARSeq, one player per place, no '?' labels

The request: "Get the reIDing as best as you can to fix the ? problem and the multiple IDs", with the PARSeq download
allowed. The user's matches were read only; every number below is from them, in memory or in scratch copies.

### The shirt-number reader

- **What was downloaded:** the PARSeq code at commit 1902db0 of github.com/baudm/parseq (Apache-2.0) and its released
  weights `parseq-bb5792a6.pt` (95,392,675 bytes; the SHA-256 starts with the bb5792a6 of its name). The weights go in
  `models/` (fetched again with the size and hash checked when missing). `timm` was installed to run the original
  code once; the app does not need it.
- **`fullmatch/reid/parseq.py`** is the model for inference only, with the encoder written in plain PyTorch under timm's
  parameter names. On 326 images (PARSeq's demo images, Veo torso crops, noise) it gave the same readings as the
  original code, the encoder output and the logits identical (largest difference 0.0).
- **The crop decides it.** Measured on the crops read by eye (807 Veo, 506 CAN-ISL; per crop, a reading of 0.9 or more):

| Crop of the person box | Veo numbered crops right / wrong | Veo crops without a number given one |
|---|---|---|
| whole torso | 2 / 1 | 13 of 349 |
| wide torso (the earlier reader's crop) | 1 / 7 | 5 |
| upper back, x .20-.80, y .18-.42 | 78 / 4 | 0 |

  The finer grid was chosen on Veo sheets 1-7 and judged on sheets 8-13 and CAN-ISL. Two back crops must read the same
  number; with that rule, 26 right and 0 wrong on the held-out Veo sheets, 9 and 0 on CAN-ISL.
- **Per fragment** (`reid/jersey.py`, unchanged: two confident looks at least 4 s apart):
  - Veo: 41 fragments confirmed. Of the 92 read by eye, 31 are right and none wrong; 38 are 'possible' and 8
    'conflicted'.
  - CAN-ISL: 4 confirmed, the 2 labelled ones right.
- **What the conflicts are.** Most are a fragment that follows two players in turn (for example 32 until 655 s, then
  14 from 690 s): the tracker switched players inside it. A few are partial reads, such as a "2" on a player in 24.
  A conflicted fragment is never joined by its number.
- **In the app** (`reid/numbers.py`): after the identity evidence, one pass over the video reads the boxes at least
  64 px tall. On the Veo match it took 101.5 s for 10,843 crops; the result is stored as `assembly/identity/numbers-*.npz`.
- **The joins it makes:**
  - Veo: 23 joins by shirt number; the 15 between fragments read by eye are all right. People 608 -> 585 before the
    place joins below.
  - CAN-ISL: 1 join. Players there are about 40 px tall.

### One player per place

`persons.resolve` now joins a place's holders into one player along its links (ESTIMATE_JOINS), except where something
proves another player:
- you said so (split, different, a confirmed substitution);
- they would be seen twice at once;
- their confirmed shirt numbers differ;
- one went off and the other came on by the halfway line within 2 minutes (law 3).

Other changes:
- Every holder shows its place plainly ('A-04'). A link that was joined only as an estimate is marked 'estimate' and
  is a question in the review: Same player confirms it, Different player splits it.
- Short fragments no place took get the place that is free over their whole time and fits best (FILL_FREE).
- The same confirmed number is a strong link while the places are solved (NUMBER_LINK), so the number's player keeps
  one place.
- The places follow the match's team size: the run setting maxPerTeam less the keeper, so 9 a side keeps 8 places.

| | Veo before | Veo after | CAN-ISL before | CAN-ISL after |
|---|---|---|---|---|
| people | 585 | 177 | 316 | 49 |
| labels shared by two or more people | 20 | 4 | 20 | 0 |
| labelled pairs (by eye) in one person: same player / different | 27 / 0 | 49 / 131 | 0 / 1 | 0 / 12 |

**The cost, said plainly.** A label is the player in that place of the team, not a proven person. The places' links
were right 55-74% of the time on CAN-ISL at the gaps measured. On the Veo match a label covers several real players
over the match, and a real player is shown under 1-6 labels, as before: the places did not change, only how they are
shown. Shirt numbers are the only evidence measured to join across long gaps without mistakes.

### The tracks a run never named

On the Veo match 60% of the player sightings are anonymous tracks: the run's re-identification deferred them. They were
shown 'A-?' and belonged to nobody. Each one of at least 2 s on the pitch now takes the place that is free over its
whole time and fits best (ANON_ADOPT, the same rule as FILL_FREE). The page shows it as that place's player: the box
label, and the 2D board (its stabilized columns merged into the player's).

| Veo match | before | after |
|---|---|---|
| anonymous tracks of 2 s or more | 2,755 | 2,381 given a place |
| player sightings shown with a player's label | 36% | 90% |

CAN-ISL's match data has no anonymous tracks: only single-camera matches collect them. Its unnamed boxes (23% of the
sightings) show no number.

### No '?' anywhere

- A person no place could take shows no number (display ''): the box keeps its team colour without a tag. On Veo,
  137 of the 149 such people have no pitch position at all.
- The 2D board's unidentified people are hollow rings, without the '?' glyph.
- A Segment run's identities beyond its slots show no number (`soccer/labels.py`; the slots follow maxPerTeam too).
- The analytics list has one entry per player, the label alone (the internal id is the tooltip). Where a place really
  had two players they are listed with when each was seen ('A-02 · 00:15–02:57').

### Checked live

This ran on a scratch copy of the app (its own server and copies of the matches, the videos hard-linked; the user's
folders were not touched). Opening the Veo match:
- the app read the shirt numbers (101.5 s) and rebuilt the people: 178 people, 0 labels with '?', 2,381 anonymous
  tracks placed;
- at 25:00, 16 of the 24 boxes carry a player label (before: 6, and 13 showed '?'). The other 8 are 3 very short
  anonymous tracks and 5 candidates. No label is shown twice;
- the 2D board shows the same 16;
- team A's analytics list has 17 entries: A-01 to A-10 and GK-A, with four places listed twice or three times by
  their spans.

### Not done

- A fragment that follows two players is not split at the hand-over its numbers show. That needs time-dependent
  aliases in the views and the analytics.
- The 'possible' numbers (74% right on the labelled Veo fragments) are not used.
- Substitutions without your confirmation or the halftime-line pattern stay inside the place's player.
