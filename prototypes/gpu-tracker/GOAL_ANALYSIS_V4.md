# Goal Analysis V4: attacking runs, pass timing, space and combinations

Built 2026-11-15 on top of Goal Analysis V3 (GOAL_ANALYSIS_V3.md), from the spec "Goal Analysis V4: Intelligent
Attacking Runs, Pass Timing, Space Recognition, and Coordinated Goal Creation" and the clip goodrun.mp4 (the page's
replay of CAN-ISL goal 2, 21:15: it paused only on "The finish"). Nothing was re-run: everything is read from the saved
match views, as V3 does. Not committed.

## What changed

Files:

- `soccer/moments/attack_moves.py` (new): touches out of sight traced from the ball's flight, runs and their kinds, the
  pass measurements, space at the release, combinations, timing, defending, and the words at three coaching bands.
- `soccer/moments/goal_sequence.py`: the traced passers join the spells; per-frame camera footprint and registration
  confidence; V4 nodes (`combination`, `move`, `line_pass` and the defenders' side of a combination); report sections
  `attacking`; new pointers; audit rows. A pass or run a combination tells is not told again.
- `soccer/moments/goal_review.py`: VERSION 3; the coaching band reaches the sequence; the overlay spec carries the
  space, the pass line, the back line and the run's marks; a pass's moment is drawn at or before the release frame; the
  popup reads POSITIVE ATTACKING ACTION / What happened / Why it worked / Coaching pointer, with the measured details and
  the evidence per part in the expanded view; a gendered pointer ("his feet ... he goes") made neutral.
- `soccer/moments/overlay.py`: new elements `passLine`, `defLine`, `runMark`, a `channel` with semantic `space`, and the
  run's trail over the video (opt-in: other records are unchanged).
- `soccer/moments/report.py`: the review's pointers get the drill library's exercise where one exists (or say none).
- `coaching.js`: the new elements drawn by tier; "Why it worked."; the attacking sections at the end of the replay; the
  drill under each pointer.
- `tests/test_attack_moves.py` (new, 30 tests).

## How it reads a goal

**Touches out of sight.** When the ball comes out of an unseen stretch in flight (3+ frames, 6 m/s or faster, straight
within 1.2 m) and ends at a player's feet, its flight is traced back at its own speed for up to 1.2 s. The passer is the
one team-mate it passes within 2 m of, and the release is that moment; both are `inferred`, never observed. No passer
is named when:

- an opponent was within 0.75 m as near to that point;
- a second team-mate fits as well;
- the receiver is the best fit.

**Runs.** A run is every stretch a player of the scoring team ran without the ball: 4 m/s or faster over 1 s windows,
1.2 s and 6 m or more, never across a jump of the track, ending when the runner gets the ball. A run is named for what
it did, judged from when the team had the ball:

- **in behind**: ended deeper than the deepest outfield defender;
- **between**: level with two defenders 4-18 m apart, both goal-side of the ball, then beyond both;
- **diagonal**: 25-70 degrees off the attacking direction (a descriptor only, never a reason on its own);
- **separation**: the nearest defender went with the run and still lost 3 m or more;
- **option or support**: a lane to the ball carrier with no defender within 2 m (3 m on a frame registered under 0.8);
- **overlap or underlap**: from behind the ball carrier to 2 m ahead, outside or inside them;
- **transition**: started within 2 s of the ball being won, accelerating from under 3 m/s to 5 m/s;
- **drew a defender**: a defender followed the runner 4 m or more, and a team-mate then had the ball within 6 m of where
  that defender had been.

A run named on its own must end within 30 m of the ball, or its runner must get the ball. "Decoy" and "offside" are
never said.

**Passes.** Measured at the release and the reception:

- how the ball arrived: into the path (2 m or more ahead of a moving receiver), to feet, or behind the runner;
- the lane: whether a defender could reach the ball's line in time at 6.5 m/s, leaving out the first 2 m and the last
  1.5 m;
- the defenders gone past;
- whether it was received behind the line, and the separation at reception;
- momentum: the receiver going 5 m/s or faster towards goal, the nearest defender 2 m/s slower that way.

A pass is called:

- a **through ball** when it went into the path and was received behind the line;
- **line-breaking** when it went past 2 or more defenders, one of the back line;
- **between the lines** when it went past 2 or more defenders, none of the back line;
- otherwise a forward pass.

**Combinations.** A combination is a pass whose receiver was running at the release (or had stopped at most 2 s
before). Timing:

- **in stride**: the receiver at 3.5 m/s or faster at the release and keeping 60% of that speed;
- **run early**: the runner stood 0.8 s or more before the pass;
- **behind the runner**;
- **to feet**.

A combination is *good* only in stride with an advantage measured at the reception, never because the goal followed. A
**third-man run** needs two passes, the runner already running at the first. **Already running when the ball was won**
is said only when the run began before the opponents' last sight of the ball.

**Space.** The gap between the two neighbouring back-line defenders the runner's way crossed, or the area behind the
line, built from their positions at the release. If any of it is outside the camera's footprint, it is neither drawn
nor claimed ("beyond the defenders in view").

**Defending.** The marker (the nearest defender at the run's start, within 5 m) is judged by how the run ended:

- **tracked**: within 3 m at the reception;
- **lost**: did not go with the run;
- **outpaced**: went with it and was beaten for pace, which is not blamed;
- **went to the ball**: not judged.

Around the reception:

- the cover: a defender goal-side within 15 m;
- a defender who stepped out 3 m and whose space was used;
- a defender who narrowed the lane.

A tracked run with cover or a narrowed lane is "Reasonable defending, beaten by the pass": credited, not a mistake.

**Pause and drawing.** The combination is one moment, at the frame at or just before the release: decisive when the
pass found the shooter. It draws:

- rings on the passer and the runner;
- the run's observed trail;
- marks for the run's start, where the runner was at the pass, and the reception;
- the pass line;
- the back line;
- the space;
- the marker and the cover.

Tiers:

- **world** (registration 0.8 or more): everything is drawn on the video.
- **pinned**: the rings and the back line only.
- **2D board**: always the full drawing.

**Levels.** One evidence set, three wordings:

- **development**: no numbers ("the ball went in front of A2, who could keep running onto it");
- **intermediate**;
- **advanced**: speeds, "broke the back line".

There are new coaching pointers for runs and passes, third-man runs, overlaps, support runs, transition runs, runs
that drew a defender, tracking runs and stepping out. The drill library only has exercises for support and width
(levels 1-3) and for defending runs. A through ball, a third-man run or a run's timing gets "The drill library has no
exercise for this yet."

## Results on the seven saved goals

Same windows as V3, checked against the source video. The before/after table is in the tests section below.

**CAN-ISL 21:15 (the clip).** Video, crops at 0.2 s: A-45 (match label A-05?) wins the ball off B-32 at about 21:12.8
while the ball is not tracked (21:11.0-21:13.2). The ball is seen in flight from 21:13.4 and at A-36's (A-09?) feet at
21:13.9. A-36 had been running towards the box between B-34 and B-25 since before the ball was won.

V4 reads it as:

- the touch traced to A-05? at 21:13.108 (the flight passed 1.4 m from their feet);
- A-09?'s 18 m run started at 21:09.8;
- the pass 9 m (8 m forward, a defender 2 m from the passer), received 0.6 s later in the 12 m gap between B-10? and
  B-02?, A-09? going 6 m/s at the release and 7 m/s at the reception;
- "Counter-attacking run and pass", paused at 21:12.99;
- why it worked: "A-09? was already running forward when A-05? won the ball, so the pass could go at once and A-09? took
  it on the run".

The overlay (world tier) was drawn on the real frame and matches the video: the passer at the duel, the runner left of
it, the reception ahead in the gap.

**Rejected on video during development.** These looked like findings in the tracking and were wrong on video; each
became a rule:

| Finding | Why it was wrong on video | Rule it became |
|---|---|---|
| CAN-ISL 08:20 and 08:24: two "runs between defenders" | Passed between red players while red was still attacking near white's box, and ended about 50 m from the shot | Judge runs only from possession; the pair must be goal-side of the ball; within 30 m of the ball |
| Veo 69:14: "run between defenders" (B-02?) | The blue players were chasing back, not a set line; at the pause a blue player stood between B-02? and the carrier, and the "open lane" claim came from the run's end | The goal-side pair rule; pause where the option was measured |
| Veo 69:20: "supporting run, nobody in the way" | A blue player was near that line, and positions on this frame are only rough (registration under 0.8) | 3 m lane margin on frames registered under 0.8 |
| CAN-ISL 21:15: the separation credit | The defender had left the runner to go to the ball carrier | Separation only when the defender went with the run |

**The other six goals keep their V3 moments.** In five open-play attacks only 4 passes of the scoring team are visible
at all, and the ball is untracked for most of CAN-ISL 08:27's counter-attack. V4 finds nothing more it can support
there; it adds no claim rather than guess.

## Tests

- `tests/test_attack_moves.py`, 30 tests: the spec's 20 scenarios on hand-made frames, plus:
  - the clip's case (a touch traced from the flight; inferred, said so);
  - an opponent at the traced touch (no passer named);
  - the wider lane on a weakly registered frame;
  - no gendered words, decoy or offside;
  - three bands with different words for the same evidence;
  - the attacking sections not repeating any other section;
  - drills only where the library has one;
  - the page drawing the new elements by tier (world, pinned, 2D).
- Related modules: test_goal_sequence, test_attack_moves, test_goal_review, test_goal_review_panel,
  test_goal_analysis_panel and test_coaching_panel, 307 tests OK.
- Real goals: both matches run with the no-write audit harness. The key moments of the changed goal are rendered on the
  source frames and checked by eye; the false positives above were found that way.

| Goal | Moments V3 -> V4 | V4 attacking findings | Passes seen, traced |
|---|---|---|---|
| CAN-ISL 08:27 | 2 -> 2 (same) | none | 0, 0 |
| CAN-ISL 21:15 | 1 -> 2 | run and pass at 21:13 | 3, 1 |
| CAN-ISL 69:40 (penalty) | 2 -> 2 (same) | (V4 off) | 3, 0 |
| CAN-ISL 78:04 (penalty) | 3 -> 3 (same) | (V4 off) | 2, 0 |
| Veo 16:41 | 2 -> 2 (same) | none | 0, 0 |
| Veo 69:24 | 4 -> 4 (same) | none | 1, 0 |
| Veo 76:37 (free kick) | 2 -> 2 (same) | none | 0, 0 |

Repeated sentences: 0 in every goal.

## Not done, and limits

- **Second ball pass.** A focused ball pass over a goal window (BallNet on the 20 s, cached) was considered and not run.
  The limit here is the ball not being tracked during the attacks: CAN-ISL was tracked before BallNet existed. That is
  the next measurement: ball seen near releases, before and after, on the CAN-ISL windows.
- **Penalties.** V4 is off for penalties: the play that won them is told by V3.
- **Set pieces.** Movement at corners and free kicks is not read: there were no runs or passes in the one set-piece goal.
- **Crosses** are not a separate kind; they are passes into the box judged like any other pass.
- **Not measured:** pass weight, first touch, body shape, scanning or intent. A deliberate decoy is never claimed.
- **Positions on Veo footage** are only rough. Lane and space claims are stricter there, and few survive.
- **Generality.** One combination on real data: the method is built general and tested on 20 hand-made scenarios, but
  validated on one real combination. Professional footage with tracked passes is needed before trusting the run kinds
  beyond this.
- **Live page.** The page was not opened live: it would write new review caches into `runs/`. The drawing is tested in
  node.

## Needs better ball or action recognition

- Ball tracking through tackles and quick passes: most releases near these goals were out of sight.
- Contact detection, to time releases exactly and to tell a deflection from a pass.
- Identity through crowds: the runner's track broke on Veo, and an anonymous receiver cannot carry a run.
- The camera's footprint on every frame: it is missing on some amateur frames, and then nothing can be confirmed in view.
