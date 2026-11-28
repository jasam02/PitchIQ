# Coaching Intelligence V5: meaningful moments, decisions and consequences

Built 2026-11-16 from the spec "Coaching Intelligence V5: Meaningful Match Moments, Intelligent Player Decisions, and
Actionable Coaching Feedback". The main coaching report's positive and improvement moments now come from ACTIONS with a
CONSEQUENCE, read from the saved ball and player positions. Nothing is tracked again and there is no paid service. Not
committed.

## Why (the audit)

The user's two clips (C:\Users\some1\Videos\Advice.mp4 = Veo 20:40, Advice2.mp4 = Veo 04:12, Team A) were both
`support.offered_support`. That detector fired when all of these held:

- a team-mate moved 3 m or more in 2 s (walking pace) into a straight lane with no opponent within 2.5 m;
- the lane was 6-20 m from a "pressed" carrier (an opponent within 3 m);
- the team had possession by the record's estimate.

A single 5 Hz sample was enough, so the clips show "Seen for 0.0 s / 0.2 s". The interpretation was "clear" by default,
giving a score of .85 x .8 = .68.

On the user's Team A report (level 4, U14) they were the only 2 strengths, with 0 improvements in 110 minutes. The same
two instants were Team B's only 2 strengths ("press with cover"): one routine contact was credited to both teams.

What the audit found in the code:

- **No coaching value in the ranking.** The ranking was base x danger x reliability x interpretation: it rewarded
  confidence in measured geometry, with no coaching-value threshold.
- **Outcomes were ignored.** What happened next (`follow_up`) was recorded but never used.
- **The ball was under-used.** On single-camera amateur footage the possession record names a team for 12.8% of live
  play (settled 3.6%), so most detectors were silent, while the ball itself is tracked for 70.2% of it.
- **Off-ball runs did not count without a pass**, and the run detector needed settled possession, so it found nothing
  on the amateur match.

## Architecture

```
saved MatchData (5 Hz) -> actions.py (ball at feet, passes, turnovers, sequences, pressure)
    -> detectors offball / pressing / ballwin / transition (an action, its context, its consequence, decision vs outcome)
    -> value.py (the coaching-value gate, the score, situations, diversity)
    -> coach_words.py (one coach's paragraph per moment, numbers in the details)
    -> report.py (featured lists, patterns, training; evidence drawings for the page's existing painters)
```

The V2 geometric detectors still run. The goal analysis and the full match analysis read only their episodes, so both
are byte-identical to before (checked on CAN-ISL and Veo at the same level).

### The action layer (`soccer/moments/actions.py`)

**Control.** A tracked ball within FEET_M (1.6 m) of the nearest team player, moving with them (relative speed under
4.5 m/s).

- Measured on both matches: the nearest-player distance peaks at 0.5-1.25 m, and the relative speed at the feet has a
  median of 1.4-1.8 m/s.
- Consecutive samples of one person form a control spell, "observed".
- A single sighting of the ball near the other team, between two spells of one team, is a blip and is removed.

**Transfers** between spells:

| Kind | What it is |
|---|---|
| carry | the same person again |
| pass | two different team-mates, the ball travelling 4 m or more, the receiver seen 4 m or more from the passer at the release (one person on two tracks is never a pass) |
| challenge | the ball won at close range |
| cut_out | an opponent 5 m or more from the passer receives the ball after a flight; READ when they stood off the ball's line at the release and were on it at the reception |
| loose | a loose ball won |
| won / unclear | the rest |

**Sequences.** Possession sequences link spells by team.

**Coverage.** Veo: possession is now known for 53% of live play (12.8% before). Where the record names a team, the two
agree 92% of the time (CAN-ISL 89%). The layer builds in 0.1-0.2 s.

## Moment taxonomy and detection logic

All thresholds are in the module docs.

### Attacking movement (`detectors/offball.py`)

A run is 4 m/s for 1 s or more, covering 6 m or more, while the team has the ball. It is a candidate only if it did at
least one of these against the opponents in view:

- went in behind the deepest opponent, having started level;
- split two back-line opponents 4-18 m apart;
- opened a forward lane from the carrier seen with the ball, with no opponent able to reach the line before a firm pass,
  for 0.6 s or more;
- found space between the lines.

It is rejected as routine, occupied, too far from the ball (35 m) or off camera otherwise, and track jumps are rejected.
Runs back towards the ball count only when the carrier was pressed.

| Kind | Category | Taxonomy |
|---|---|---|
| run_found | positive | "Good pass-and-run combination" / "Intelligent run into space" |
| run_unrewarded | positive | "Positive action without receiving the ball" |
| run_not_found | improvement | "Missed support option" |

`run_not_found` needs all of these:

- the carrier had the ball at their feet with nobody within 3 m;
- the lane was open for 0.8 s or more while the runner was not beyond the line (offside is never judged);
- the lane and the runner were in view;
- the next action went back or sideways, or lost the ball.

Its interpretation is never "clear".

**Support.** A team-mate moved 4 m or more into a new open lane to a pressed carrier who had at most one other open
option.

- `support_found`: the pass went to them (positive).
- `support_unused`: the carrier kept the ball 0.8 s or more and lost it (improvement, plausible only).

### Defensive action (`detectors/pressing.py`, `detectors/ballwin.py`)

**A press** closes from 4.5 m or more to 2.5 m on a carrier seen with the ball, at 2 m/s or more. Proximity without
an approach is not a press, and closing faster than 9 m/s is a track jump. What follows within 4 s decides:

| Kind | Category | What followed |
|---|---|---|
| press_won | positive | the presser, or a team-mate while the presser was still within 4 m, won the ball ("with the pressure on", never "caused"); an unforced loss with nobody within 4 m is credited to nobody |
| press_forced_back | positive | the next pass or carry went 3 m or more back |
| press_delayed | positive | the carrier held it and gained under 2 m while 1 or more team-mates got goal-side |
| press_exposed | improvement | no cover, and the ball went 8 m or more forward past the presser |
| press_overcommit | improvement | two pressers, and the free opponent received the ball |

**Ball winning:**

- `interception`: a read cut-out. A pass played straight to someone who stood in its way is not credited.
- `tackle_won`: a challenge after closing in.

Both need the team to keep the ball (2 s, a pass, or 10 m forward). A win a press led to is left to the pressing
detector.

### Transitions (`detectors/transition.py`)

| Kind | Category | What it is |
|---|---|---|
| recovery_sprint | positive | after a loss, a player ahead of the ball ran 7 m or more back at 3.5 m/s or more and ended goal-side, while the attack was stopped or the ball was won back |
| slow_recovery | improvement | the opponents moved the ball 20 m into the last 30 m while 2 or more players who had been ahead of it stayed ahead, moving back at under 2.5 m/s |
| quick_attack | positive | 20 m or more forward within 8 s of winning the ball |
| lost_again | improvement | lost within 3 s of winning it, after a clean, uncontested spell, with a free team-mate and an open lane |

### Risks the opponents used

The V2 risks pass the gate only when the opponents really used the space: `free_between_lines`, `gap_attacker`,
`dropped_off` and `stepped_out_open` (the opponent received the ball there) and `exposed_channel` (an opponent reached
the space).

### Decision and outcome

Every V5 moment carries a decision record:

- `decision.quality`: good / poor / undetermined;
- `decision.execution`;
- `decision.outcome`;
- `decision.class`: good_success, good_unrewarded, good_failed, poor_success, poor_failed or undetermined.

The words follow it: "The idea was right, even though the pass didn't arrive." / "The press didn't win the ball, but it
did its job."

## The coaching-value gate and ranking (`soccer/moments/value.py`)

**The gate.** A moment is featured only if it passes all of these:

- an action;
- context: the ball seen or inferred, and 75% or more of the area in view;
- a consequence of strength .5 or more;
- words for it;
- a lesson;
- demonstrable: evidence high or medium, reading clear or plausible, and the focus player 24 px or more tall on the
  video;
- distinct from the moments already chosen.

Moments that fail stay as supporting data ("more moments"). The lists are never padded.

**The score** is a stated heuristic, not a validated measure: strength x consequence x evidence x reading x video size x
the level's emphasis (BAND_WEIGHTS: development, intermediate or advanced).

**Selection.**

- One situation per team within 5 s: the same category and a shared person or the same kind.
- A positive and an improvement close together both stay.
- The best are chosen first with KIND_DECAY .6 and DIMENSION_DECAY .85, at most 2 of one kind and 6 per list.

**Patterns and training.**

- A pattern needs 3 or more gate-passing examples, 20 s or more apart.
- Training comes from improvement patterns, then from the most valuable improvements, then from positive patterns to
  build on, using the existing drill library (SKILLS).
- The library has no exercise for off-ball runs; support and width is the nearest.

## Explanations, annotations and playback

**The words** (`coach_words.py`, through `voice.py`):

- What the player did, why it mattered, what happened next and the decision-versus-outcome line read as one paragraph.
- The page shows that paragraph, then "Keep doing." or "To work on.", "How sure." and "In numbers." (coaching.js
  kmDetailRows).
- No raw labels, measurements or unconfirmed numbers appear in the prose.
- Pronouns are they/them.

**Drawings.** These reuse the page's existing painters. The run or recovery path is drawn as an arrow, and the space
attacked or protected as a channel: "space" (green) or "exposed" (amber). The ball's observed path, the defenders' line
and a passing option NOT played (a dashed pass line labelled "option", coaching.js) are drawn too. On the video, each
drawing appears only with a pitch-accurate registration.

**Playback.** The existing controller is used. The window runs from about 2 s before the situation began to about 1.5 s
after its consequence, and the pause is on the decisive moment: the pressure arriving, the option open, the ball won,
the recovery complete.

## Validation

### Tests

`tests/test_coaching_v5.py` has 25 tests on synthetic scenes, including the negative controls:

- one player on two tracks;
- a pass played straight to an opponent;
- a duel next to the passer;
- a one-sample ball blip;
- a run into occupied space;
- a run off camera;
- a pressed carrier never blamed;
- proximity without a press;
- an unforced loss;
- static geometry never featured;
- a weak consequence;
- duplicates;
- at most two of a kind;
- no padding;
- no labels or measurements in the words;
- decision kept apart from outcome.

### Video check

Each sheet shows four frames plus a 2D map of the moment with the attacking direction.

- **Round 1 caught wrong rules, since fixed:**
  - a duel called an interception (Veo 10:35);
  - a scrappy 50/50 called "gave the ball straight back" (Veo 30:38);
  - a track jump called a press (Veo 03:12);
  - an overlap described as "between the lines" (Veo 88:54);
  - a sideways pass called "back" (CAN-ISL 91:19).
- **Final reports:** 15 featured moments checked (Veo team A 9 of 9, CAN-ISL team A 6 of 11):
  - 1 clearly right (the Veo 88:54 overlapping run);
  - 13 consistent with the video but not provable from frames (the tackle, the passer's view or the exact touch cannot
    be seen);
  - 1 questionable (Veo 10:59: a scramble in Team A's box, with the carrier's role "striker" doubtful).
- **Not checked:** 5 CAN-ISL team A moments, and the team B reports beyond a few spot checks.

### Before and after (saved matches, built in memory; nothing written)

| Report | Featured (pos/imp) | Kinds | Featured with a consequence | Passed the gate: off-ball / pressing / recoveries and wins |
|---|---|---|---|---|
| Veo team A, level 4 | 2/0 -> 6/3 | 1 -> 7 | 1 of 2 -> 9 of 9 | 5 / 18 / 3 |
| Veo team B, level 5 | 2/1 -> 6/5 | 2 -> 7 | 0 of 3 -> 11 of 11 | 3 / 30 / 5 |
| CAN-ISL team A, level 5 | 7/6 -> 6/5 | 7 -> 10 | 5 of 13 -> 11 of 11 | 14 / 12 / 8 |

The writing check's generic sentences (titles excluded) are about the same as before.

## Limits

- **Small, unidentified players on amateur video.** On the Veo match 59% of player sightings are unidentified tracks
  and 2% confirmed, so most moments name "a Team A player" or a line. Roles come from positions: Veo 10:59 calls a
  player in their own box Team A's "striker".
- **The 5 Hz positions cannot show** a touch, a tackle, the passer's view or body shape, or offside. The words say so
  where it matters, and missed options and decisions under pressure are never "clear".
- **Pressing wins on scrappy amateur play.** Veo team A has 14 gate-passing "press won" moments: plausible on the frames
  checked, not all checked.
- **Thresholds were tuned on the two matches** that were also checked on video (CAN-ISL and Veo; nothing held out). The
  value score is a heuristic.
- **The drill library** has no off-ball-run or recognition exercise.
- **The live page check was not done**: it would write report caches into runs/. Old cached reports rebuild with V5 on
  the next open (ENGINE_VERSION 2).
