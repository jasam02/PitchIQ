# Coaching report writing: the coaching voice

Built 2026-11-16 from the spec "Improve Coaching Report Writing, Readability, and Player References". The key-moments
coaching report of a full match (soccer/moments: key moments, goal breakdowns and reviews, the full match analysis, the
summary, the patterns and the training lines) now reads like a coach reviewing the video. The tracking, the measurements
and the ratings are unchanged; only the words and where the numbers are shown changed. Not committed.

## Where the robotic wording and the raw labels came from

- Raw labels in sentences. `soccer/moments/language.py` `Names.person()` wrote the match label straight into the text
  ("red B-07? (striker)", "centre-back A-09?"). Key moments, patterns, goal breakdowns and the full match analysis used
  it; `goal_review._v3_name()` did the same for the goal replay ("White A-09?").
- Measurements in the narrative.
  - `language.moment_text` put metres into the key moments at levels 4-7 ("22 m apart ... the ball 26 m away").
  - `goal_story.py` put distances and counts into the goal phases ("about 65 m from goal", "10 outfield players
    goal-side").
  - `goal_sequence.py` and `attack_moves.py` did it in the replay ("ran 20 m towards goal at 5 m/s").
  - `performance.py` built its rating lines from counts ("167 of 180 judged situations went well (93%)", "54 situations
    met the rule: ...").
- Robotic phrasing.
  - Rule language from the rating code: "met the rule", "eligible", "weighted".
  - Evidence jargon in the main text: "possession estimate", "observed", "uncertain reading".
  - One fixed template per event kind, so every report repeated the same sentence shapes.

## The voice module: `soccer/moments/voice.py`

One place every generator writes through.

### Players (Players, Ref, Mentions)

A player is named, in this order:

| Case | Example |
|---|---|
| The goalkeeper | "Team A's goalkeeper" |
| A role the positions support with high confidence (roles.py) | "Team A's left back" |
| A confirmed roster label | "Team A's Player 9" |
| A line the positions suggest (medium confidence) | "a Team A defender" |
| Anyone else | "a Team A player" |

How the names behave:

- **Later mentions are shorter:** "the left back", "Player 9", or the part the player played ("the runner", "the
  passer", "the defender").
- **Two unnamed team-mates stay apart.** A second unnamed team-mate in the same paragraph becomes "a team-mate" (or
  "another Team B defender"), never a second "a Team A player".
- **The part played never overrides the positions.** A situational word that is also a line ("defender", "attacker")
  names a player only when the positions don't suggest a different line (`Ref.fits`). A midfielder closing down a shot
  stays "a Team A midfielder", never "one of Team A's defenders".
- **Pronouns are they / them.** Tracking never knows a player's pronouns.
- **Unconfirmed numbers stay out of the prose.** A label with "?" is not confirmed, so its number is never shown in a
  sentence.
- **Chips are honest about uncertainty.** The page's player chips read "Team A &middot; Player 9 (unconfirmed)".
- **Labels never become shirt numbers.** The number is PitchIQ's roster label.
- **Raw ids stay technical.** The raw label and internal id stay in the chip's tooltip and the technical details
  (`Ref.tech`).

### Measurements in words

`near`, `gap`, `run`, `pace`, `shot_range`, `often`, `count` and `minutes` turn numbers into words: "right next to",
"a long run", "from the edge of the box", "most of the time", "two defenders", "about 44 minutes". Clock times (mm:ss)
stay, so the moment can be found on the video. Every number is still in the report, in a technical field the page shows
in small print, "In numbers":

| Section | Technical field |
|---|---|
| Key moments | `details` |
| Goal replay moments | node `details`, in the popup's expanded view |
| Goal breakdown phases, items and findings | `detail` |
| Full match analysis | `whyDetail`, `examples[].detail`, `overview.detail`; the statistics chips and the rubric are unchanged |

### How sure

`soft(level, strong, likely, possible)` words a claim by its evidence:

- **Observed or high:** stated plainly.
- **Inferred or medium:** stated with care.
- **Ambiguous or low:** a possibility.

For example, "may have been left unmarked" for an uncertain reading, or "From the little we could see, ..." for a
low-confidence rating.

### Checks

`audit(texts)` flags sentences with a raw label, a measurement, a robotic phrase, or nothing specific to the match (no
player, place, time or football action).

- Evidence caveats ("can't be seen on the tracking") are deliberate and not flagged.
- `report_check(report)` runs it over every narrative field of a report.
- `report.build` stores the result as `writingCheck`; each goal review has its own.

## What each generator says now

### Key moments (`language.py`)

What happened, why it mattered and what to learn, as one flowing account:

- Openings vary by moment.
- The three levels change the vocabulary (advanced: "rest defence", "line height"), never the facts.
- The reliability line is plain words: "Everyone involved was clearly visible on the video."

### Goal replay and report (`goal_sequence.py`, `attack_moves.py`, `goal_review.py`)

- **Popups are short.** One sentence of what happened, one of why it worked or mattered.
- **The players line is readable:** "Players: Team A &middot; Player 9 (unconfirmed)".
- **Numbers sit in the expanded detail.**
- **A pass whose touch was traced rather than seen says so briefly:** "(the pass itself was partly out of sight)".

### Goal breakdown (`goal_story.py`, `goals.py`)

- **The phases read like a coach explaining the sequence.**
- **The possession estimate is said once, in words:** "by PitchIQ's estimate of who had the ball".
- **A penalty's contact is never described.**
- **A `Speaker` keeps two similar players apart:** "another Team B central midfielder".

### Full match analysis (`performance.py`)

Each category answers four questions:

1. What the team generally did well.
2. Where problems appeared, with example times.
3. How consistently, in words.
4. One practical thing to improve.

Low-confidence ratings sound tentative. A category with too little data says so plainly. The overview names the
strongest and weakest areas without scores in the sentence.

### Summary, patterns and training (`report.py` text parts)

Counts are in words ("four times in the match, twice in the first half").

## Before and after (saved reports, level 5)

**Key moment, CAN-ISL 33:54**
- Before: "At 33:54, centre-back A-09? and right centre-back A-10? were 22 m apart, and red B-07? (striker) stood
  unmarked in that gap, with the ball 26 m away."
- After: "At 33:54, Team A's right centre-back and one of their defenders were far apart, and one of Team B's attackers
  stood unmarked in the gap between them, with the ball within reach of a longer pass." The finding is worded as
  uncertain: "... may have been left unmarked ...".

**Full match analysis, rating line**
- Before: "Inconsistent: 33 of 56 judged situations went well (59%)."
- After: "Team B moved together as a unit more often than not, but crowded around the ball some of the time."

**Goal breakdown, CAN-ISL 69:40**
- Before: "From 67:19 to 67:37: the ball moved about 33 m towards goal down the left; it switched from the left to the
  right; 10 Team A (white) outfield players were goal-side at 67:28."
- After: "Between 67:19 and 67:37, Team B moved the ball a long way forward down the left and then switched the play to
  the right. Team A had plenty of players behind the ball at 67:28."

**Goal replay pause, CAN-ISL 21:13**
- Before: "White A-09? started an 18 m run at 21:09; white A-05? (the touch itself out of sight: read from the ball's
  flight) passed to white A-09? at 21:13 while the run was under way, and white A-09? received it in the gap between red
  B-10? and red B-02? 0.6 s later."
- After: "A Team A player was already running forward when a team-mate won the ball and played it straight into the run
  (the pass itself was partly out of sight). The runner took it in the gap between two defenders."

**Summary**
- Before: "Team A (white): 96 minutes reviewed. Best: pressure with cover; the back line stepping up as a unit. To work
  on: opponents free between defence and midfield."
- After: "Across the match, what Team A (white) did best was pressing the ball with a team-mate covering behind and
  stepping up together as a back line. The main thing to work on: opponents left free between the midfield and the
  defence (four times in the match)."

### The writing check over each whole report (the same check on both)

| Report | Raw labels | Measurements | Robotic | Generic | Words |
|---|---|---|---|---|---|
| CAN-ISL team A | 136 -> 0 | 174 -> 0 | 25 -> 0 | 128 -> 10 | 8,640 -> 9,023 |
| Veo team B | 41 -> 0 | 97 -> 0 | 21 -> 0 | 70 -> 5 | 3,955 -> 4,105 |

## Tests

- `tests/test_voice.py`: references, mentions, measurement words, confidence wording and the checks.
- Every generator's tests run `voice.audit` over its prose: 0 labels, 0 measurements, 0 robotic.
  - Key moments at levels 1, 5 and 7, both teams.
  - Goal breakdowns in 5 scenes plus a penalty.
  - The full match analysis at levels 2, 5 and 7 on both matches.
  - The goal replay at three levels.
- The page tests now expect the readable chips.
- Full suite on 2026-11-16: 2,857 tests OK (6 skipped). After the `Ref.fits` guard, the 28 coaching-related modules
  were run again: 982 OK (2 skipped). Both saved reports were rebuilt with identical prose.

## Limits

- **Scope.** The segment-level coaching report (soccer/coaching, the v1/v2 report of a single run) and the goal
  review's older action-layer fallback (matches without per-frame views) were not rewritten.
- **The old loose-ball claim stays in the breakdown.** The goal breakdown for Veo 69:24 still carries the action-layer
  claim that Team A's players were "right next to a loose ball" (from proximity). The V3 review's video-checked reading
  is a pass that wasn't kept. The wording was changed, not the claim.
- **Uncertain identities give vague names.** Most players in these matches have unconfirmed identities, so the prose
  often says "a Team A player" or "the runner". The role names (roles.py) appear only where the positions give a
  confident role, and they are an inference from positions, not a confirmed position.
- **The writing check is a heuristic.** "Generic" means no player, place, time or football action word. It does not
  judge whether a sentence is good coaching.
- **Old cached reports keep the old wording** until they are rebuilt. The report cache key hashes the module code, so
  they rebuild automatically.
