# Goal Analysis V3: the whole sequence before a goal

V3 replaces the single-event goal explanation with a reconstruction of the play before each confirmed goal. It covers how
the chance started, every ball action that can be seen, the runs off the ball, how each defender in reach responded, the
decisive action and the finish. Each item is judged on its own evidence, connected as an event graph, and turned into 2-4
distinct key moments, a two-sided report and replay pauses with overlays. Nothing is re-run: it reads the match's saved
per-frame views.

## Files

| File | What changed |
|---|---|
| `soccer/moments/goal_sequence.py` (new) | the engine: frames, who has the ball, actions, strike timing, dead balls, runs, defender responses, graph, moments, report sections |
| `soccer/moments/goal_review.py` | `VERSION` 2: uses V3 when the match has views, else the V2 action layer (a note says why); the V3 record (moments, findings, sections, graph, audit) |
| `soccer/moments/report.py` | the match folder is handed to the data (V3 reads the views) |
| `soccer/moments/data.py` | the identity corrections' aliases and exclusions are kept on the data (V3 maps view ids through them) |
| `coaching.js` | moment meta shows the phase; a "What could be better." row; the end card lists the new sections |
| `tests/test_goal_sequence.py` (new) | 27 tests on hand-made frames |
| `tests/test_goal_review_panel.py` | two section headings |

The report and episode caches are keyed by a hash of `soccer/moments/*.py`, so V3 replaces cached V2 reviews by itself.

## How the sequence is reconstructed

1. **Frames.** The window is read at about 15 frames a second from `assembly/views`. Without views it falls back to the
   5 Hz match data.
2. **Who has the ball** is decided in the image, not on the pitch. A player has the ball when it lies within 0.6 of their
   own height from their feet, with a 3 m pitch check. Hysteresis keeps the holder through a challenge. A fast ball past
   a player for 1-3 frames is a *brush*, not a spell of possession.
3. **Actions** between and inside spells, each with an evidence tier:
   - **observed:** the ball seen through the action.
   - **inferred:** the ball seen before and after.
   - **ambiguous:** only the outcome is known, and the action is never judged.

   | Action | When |
   |---|---|
   | pass | same team, the receiver 3 m or more away |
   | interception | the ball played at speed, then taken by the other team. If it ran past the team-mate it was aimed at, it is a *pass not kept* |
   | challenge | the change happened within 2 m |
   | contest | a defender at the ball for a moment while the attacker carried on |
   | loose ball | the ball free for a while. It *got away* only when it left the player slowly with no opponent near |
   | change | the ball changed teams out of sight |
   | carry | the holder moved 5 m or more; records the defenders gone past |
   | restart | a dead ball (see below) |
   | shot | the strike |
4. **The strike** is read on the frames. It is the end of the scoring team's last spell (or a contest), followed by the
   ball fast towards goal, near the line or out of sight, and nobody on the ball for 2 s. When the ball was unseen
   between the shooter's last frame and its first fast frame, the strike is placed where the shooter was when the ball,
   at its next-seen speed, would have left them.
5. **Dead balls.** The ball still (under 1 m/s) for 4 s or more, then played by the player standing at it, means play
   had stopped for a set piece. This holds even when the match state did not mark the stoppage. Nothing is read around
   the still ball, and the play before it is another passage of play.
6. **Creation** is the last turnover (or restart) that gave the scoring team the ball with no change back. When it is
   not visible, the possession estimate's start is told once, as an estimate.
7. **Runs and responses** start from the creation (from the kick of a restart), then the graph, phases, moments and
   sections are built.

## Positive attacking actions

| Action | When it counts |
|---|---|
| Ball won | interception, challenge, loose ball or plain win |
| Forward pass | 8 m or more towards goal |
| Pass that set up the shot | the pass to the shooter in the last 5 s |
| Carried the ball forward | carry of 8 m or more towards goal |
| Dribbled past a defender | the defender was goal-side and in the lane at the start, behind at the end, and the carrier made the difference |
| Kept the ball under pressure | an opponent within 1.5 m for 1.5 s or more |
| Runs off the ball | 8 m or more towards goal within 3 s at 4 m/s or more, and beyond the last defender, into space or in support |
| The finish | with the run that led to it, and a defender close by when one was within 3 m |
| Set piece / scored from the set piece | a dead ball taken by the scoring team |

Runs are measured start to end. Summing the frame steps doubled the speeds on Veo footage ("14 m/s" was really 6.2).
Spikes in a track are smoothed, a track that jumps is never a run, and anything faster than 9.5 m/s is not quoted.

## Individual defenders

For each carry of the scoring team, every outfield defender in view who could reach the carrier's path in time is
judged. One who could not is never blamed.

| Role | Outcomes |
|---|---|
| First defender (nearest goal-side, within 10 m) | pressed, challenged, delayed or beaten |
| Second defender | covering inside and goal-side of the first, or missing |
| Recovering players | caught behind the ball, running back at 4 m/s or more; back goal-side before the shot or not |

Findings:
- **Nobody goal-side of the ball carrier.**
- **Beaten with no cover behind.**
- **Beaten one-on-one with cover:** credit the attacker; no blame.
- **Ball carrier not pressed:** only when the nearest goal-side defender never came within 4 m. Between 2.5 and 4 m it
  is too close to call with a metre of tracking noise, and nothing is said.
- **Shooter not closed down:** never at a set piece, where defenders must stand off.

## Technical vs tactical

| Category | Evidence required |
|---|---|
| Technical error | the ball must have been seen doing it: a pass that ran past its receiver (*pass not kept*, observed), or a ball that got away from a player with no opponent near. Pass weight, first touch and foot contact are never measured, so a pass not kept is called "either the pass or the reception" |
| Tactical error | positions over time: nobody goal-side, beaten with no cover, not pressed, shooter not closed down |
| Not enough evidence | a challenge lost (the contact is not visible), a change out of sight, a penalty conceded (the foul is not visible), a set piece (what stopped play is not visible) |

## Duplicate prevention

- Both sides of one action are one event and one moment.
- A defender's response at the same moment as the attacking action it answered is grouped with it.
- "How it developed" tells each action once, from the attack's side.
- The lists name a node that the narrative above already told ("described above") instead of repeating it. The
  improvement list adds the coaching alternative instead.
- An unseen change of possession is told once: the estimate's account, or the frames', never both.
- An exchange won straight back before the creation is context, not a finding.
- Every list is de-duplicated, and pointers are kept to one per side per kind, at most 2 per side.

## Key-moment selection

Nodes are grouped as above. Each group scores its best node value x evidence weight (observed 1, inferred 0.85,
ambiguous 0.4) x phase weight. Groups are taken in this order:

1. creation
2. decisive action
3. finish
4. the best conceding-team improvement
5. the best scoring-team positive
6. the rest above 0.45

Moments must be at least 2 s apart (0.8 s next to the finish), with no kind twice and no ambiguous moment except the
finish. They are capped at 4 and shown in time order. Before a restart, nothing is paused on.

## Replay annotations and pauses

`replayConfiguration.pauses` holds one pause per key moment, at the moment's frame. The existing ANALYZE GOAL replay
starts 2 s before each one and pauses there (auto-pause can be turned off).

The popup shows:
- what was observed
- why (the interpretation)
- what could be better (the coaching alternative)
- the pointer for the coaching level
- the other side's view of the same action

The expanded view adds the evidence: tier, how much was on screen, identities, and "not reviewed on video".

The overlay comes from `overlay.record`. It draws the focus player, support, opponents, relations, run arrows and the
ball path. When the pitch is placed it is drawn in world coordinates, otherwise pinned to boxes, otherwise as image
text only.

## Before and after on the real goals

Two saved matches: the Veo amateur match `20261114-043617-f7d431` and CAN-ISL `20261101-035319-ba987c`. "Before" is V2
on the same code base, read the same way (nothing written).

| Goal | Key moments, V2 -> V3 | Actions read | Players in it | Positives | Per-defender findings | Strike vs video, V2 / V3 |
|---|---|---|---|---|---|---|
| Veo 16:41 | 1 -> 2 | 2 -> 11 | 1 -> 6 | 1 -> 5 | 0 -> 0 | +6.51 s / +0.03 s |
| Veo 69:24 | 1 -> 4 | 2 -> 11 | 1 -> 9 | 1 -> 8 | 0 -> 1 | +1.33 s / -0.11 s |
| Veo 76:37 (free kick) | 0 -> 2 | 0 -> 4 | 0 -> 2 | 0 -> 2 | 0 -> 0 | none / +0.24 s |
| CAN-ISL 08:27 | 1 -> 2 | 1 -> 2 | 0 -> 3 | 2 -> 5 | 2 team-level -> 1 | +0.09 s / +0.05 s |
| CAN-ISL 21:15 | 2 -> 1 | 2 -> 8 | 1 -> 4 | 2 -> 3 | 1 team-level -> 0 | -0.06 s / -0.02 s |
| CAN-ISL 69:40 (pen.) | 1 -> 2 | 0 -> 6 | 0 -> 4 | 1 -> 4 | 0 -> 0 | no shot timing (the review ends at the foul) |
| CAN-ISL 78:04 (pen.) | 2 -> 3 | 1 -> 5 | 1 -> 4 | 2 -> 7 | 0 -> 0 | no shot timing (the review ends at the foul) |

Unsupported technical labels went from 1 to 0. V2's only one was "Loose ball not won" at Veo 69:08, rated high
confidence from proximity alone. V3's only technical label is the same event, read as an observed *pass not kept*: the
ball was seen running past the receiver.

V2 told that one event in six places: the development line, both team summaries, the classification, two pointers and
the only moment. V3 tells each event once per section and refers back. No exact sentence repeats in either version.

### Veo 69:24 (the TacticalError clip)

- **V2:** one moment. "Loose ball not won: opponent A-? (1 m from it at 69:04) and opponent A-? ... got within about a
  metre of the loose ball but did not keep it."
- **V3:** four moments, all checked on the video.
  - Pass not kept (69:08): a Team A pass reached A-03? but ran on, and B-02? took it. Either the pass or the reception;
    the contact is not visible.
  - Forward pass (69:12).
  - Dribbled past a defender (69:19): 27 m (24 m towards goal) in 5.1 s, past a Team A player, with nobody goal-side
    within 10 m. Four chased back and one got goal-side again.
  - The finish under a challenge (69:24).

### Veo 76:37

- **V2:** nothing.
- **First V3 pass:** "won in a challenge, kept the ball 5.3 s until the shot". This was wrong.
- **The video:** a direct free kick, with the wall set from about 76:29 and the kick at about 76:37.3.
- **V3 now:** "Set piece (the ball still for 10 s; what stopped play is not visible)" and "Scored directly from the set
  piece". It does not judge the wall or the keeper.

## Tests performed

- `tests/test_goal_sequence.py`: 27 tests on hand-made frames, all pass. They cover:
  - holding through a challenge
  - pass, interception, a pass running past its target
  - challenge vs loose ball, a ball that got away, a change out of sight, a contest
  - a dribble beating a goal-side defender but not a sideways one
  - strike timing, a saved shot, a strike out of sight
  - jittery runs, tracks that jump, a one-frame spike, a carry faster than a player runs
  - the whole chain read, distinct moments that keep the finish, both sides as one moment
  - no repeated sentence, no invented identity and no gendered pronoun, no technical label without the ball seen
  - an exchange before the turnover not judged, an unseen change told once
  - a free kick read as a set piece, a slow dribble not a dead ball
- The full suite on the final code (see the session report for the count).
- Video checks against the source videos:
  - Every strike time above.
  - Every key moment of Veo 16:41, 69:24 and 76:37 and of CAN-ISL 08:27 and 21:15, rendered with its overlay on its
    frame.
  - CAN-ISL 78:04's "ball carrier not pressed" was about 3 m on the frame and is now left unsaid.
  - The two penalties' run and carry moments look right on their single frames. The 67:22 run may be during a
    throw-in: the match state was unsure the ball was in play there.

## Known limitations

- **Ball visibility.** The ball is tracked on roughly half to three quarters of the frames near goals. Turnovers often
  happen out of sight and are then only "ambiguous" or the possession estimate (both CAN-ISL open-play goals).
- **Not measured, so never claimed:** pass weight, first touch, foot contact, body shape, scanning, intent, fouls.
- **Goalkeepers are not judged** (the onrushing keeper at CAN-ISL 08:27, the keeper and wall at the free kick).
- **Veo distances are rough.** Far-side pitch positions are noisy: "about 16 m" at Veo 16:41 was nearer 18-20 m on
  video.
- **Set pieces.** A set piece needs at least 4 s of a still, seen ball and a taker at it. Its type (free kick or corner)
  and cause are not named.
- **Untracked goals.** Goals the match state misses (Veo's fourth, about 78:29) get no review.
- **Not held out.** Built and checked on these seven goals of two matches. The thresholds are physical or margin
  choices, not fitted, but no unseen match has been tested.

## Future improvements that need better ball-action recognition or tracking

- **Ball-contact detection** (who touched it, when): to tell a heavy touch from a pass too strong, a tackle from a foul,
  and a deflection from a pass.
- **Ball tracking through occlusions and in the air,** where most turnovers and strikes happen.
- **Goalkeeper actions** (rushing out, dives, distribution): to judge shot-stopping.
- **Body orientation:** scanning and an open body shape for decision quality.
- **Set-piece type and stoppage reason:** wall and corner detection, the referee's signal.
- **More confirmed identities:** fewer '?' labels.
