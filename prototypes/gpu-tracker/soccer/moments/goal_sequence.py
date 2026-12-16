"""Goal Analysis V3, the sequence before a goal: the 15-20 seconds of play reconstructed from what the tracking saved
(nothing re-run), the ball actions in it, the movement of the players without the ball and how each defender responded,
connected in time as an event graph and each judged on its own evidence (goal_review.py turns it into the review: key
moments, the replay's pauses and the report).

THE FRAMES (Frames). The goal window is read again at about HZ frames a second from the match's assembled views (the
per-frame boxes, pitch positions and identities the page plays: assembly/views), not from the 5 Hz match data: who has
the ball is decided in the IMAGE, where a calibration error cannot move the ball off a player's feet. A match without
its views falls back to the 5 Hz match data and the pitch alone (said in the audit). A person is a MatchData person
(index) when one exists, else the segment track ('<team>-?s<segment>t<track>', as soccer/moments/data.py names it).

WHO HAS THE BALL (holders). On a frame with the ball TRACKED, a player has it when the ball lies within HOLD_H of his
feet in the image (in his own heights, so a far player and a near one are judged alike) and, when both are placed on
the pitch, within HOLD_PITCH_M there (a far player overlapping the ball in the image is not near it). Two players of the
two teams both at the ball (CONTEST_H apart) make the frame contested; nobody within FREE_H makes the ball free. A
holder's frames closer than SPAN_GAP_S are one SPELL.

BALL ACTIONS (actions), between two spells (P1 then P2) and inside them, each with its evidence TIER:
    observed      the ball seen on OBSERVED_SHARE or more of the action's frames, both players placed
    inferred      the ball seen at both ends of it (P1's last frame and P2's first), not much in between; or a
                  challenge (two players at the ball: the contact itself is never visible)
    ambiguous     only the outcome: the ball changed teams without being seen in between
kinds:
    pass          P1 and P2 of one team, P2 PASS_APART_M or more from P1 when it left him
    interception  P1 and P2 of the two teams, the ball leaving P1 at PLAYED_MS or faster (a played ball) with P2
                  PASS_APART_M or more away: P1's ball taken by P2. Heading for a team-mate of P1 (within AIM_DEG of the
                  line to him) it is an INTERCEPTED PASS; else a played ball won by the other team
    challenge     P1 and P2 of the two teams, P2 within DUEL_M of P1 when the ball changed: P2 won it from P1 (a tackle
                  or a duel; whether it was a foul, a block or a poke is not visible)
    loose         the ball free for LOOSE_S or more between P1 and P2 of the two teams: P2 won a loose ball. What made
                  it loose is said only from what was seen: it LEFT P1 slowly with nobody of the other team near him (the
                  ball got away from him: a heavy touch or a miscontrol, which one is not visible), or it came out of a
                  contested ball (a deflection or a 50/50)
    change        the ball changed teams unseen (ambiguous): 'the ball changed hands', never a cause
    carry         one spell in which the holder moved CARRY_M or more (a dribble or a run with the ball); the
                  defenders he went past (goal-side of him within BEAT_LANE_M at its start, behind him at its end).
                  Faster than HUMAN_MAX_MS start to end, the track jumped: kept the ball, how far not said
    restart       a DEAD BALL (dead_balls): the ball lying still (STILL_MS) for DEAD_BALL_S or more, then played by the
                  player standing at it (TAKER_S): play had stopped for a set piece, also when the match state did not
                  mark it. Taken by the scoring team it starts its play (what stopped play, the wall and the goalkeeper
                  are not visible: never judged); nothing is read around the still ball (a player standing at it is not
                  keeping it), and the play before it is another passage (not paused on)
    shot          the goal's strike (goals.Goal): the holder of the last spell before it when one ended within
                  SHOT_HOLD_S of it (the shooter observed), else the nearest player (named as such)
No pass weight, touch quality, foot contact, body shape or intent is measured, so none is ever said; a pass is never
called an assist.

OFF THE BALL (runs, responses). Runs: a player of the scoring team without the ball gaining RUN_M or more towards goal
within RUN_S at RUN_MS to HUMAN_MAX_MS, measured start to end (the summed frame steps would add the tracking's jitter,
about twice the speed on single-camera footage), one-frame spikes of the track smoothed out and never across a jump of
it (a step longer than a player can run, JUMP_M of noise allowed); beyond the opponents' last outfield player, into
space (nobody within SPACE_M at its end) or in support of the ball (within SUPPORT_M of it). Defensive responses, for
every spell of the scoring team after it won the ball and every carry: each outfield defender in view who could reach
the ball carrier's path in time (his distance at DEF_MS against the carrier's own time to that point, REACH_SLACK_S
slack) is judged; one who could not is never blamed. The FIRST defender is the nearest goal-side one within FIRST_M:
pressed (closed PRESS_CLOSE_M or more, ending within PRESS_M), challenged (within CHALLENGE_M), delayed (stayed
goal-side within DELAY_M while the carrier slowed or turned away), or beaten (goal-side at the start, the carrier past
him by BEATEN_M at the end); the carrier was not pressed only when that defender never came within NOT_PRESSED_M (in
between, too close to call). The SECOND defender covers him: goal-side of him, within COVER_M, on the inside (between
him and the goal's centre). Recovering: a defender caught behind the ball running back at RECOVER_MS or faster; back
goal-side before the shot or not.

THE GRAPH (Sequence). Nodes are the ball actions, the runs and the responses, in time order; each is judged on its own
(CATEGORIES, goal_review.py) and keeps four things apart: what was OBSERVED, the INTERPRETATION the evidence supports,
the CONSEQUENCE (what followed in the sequence) and a coaching ALTERNATIVE where one is supported. Edges say what
followed (time) and, only when the same player or the same possession carries on, what it led to. The phases (how the
chance started, how it developed, the decisive action, the finish) are read from the graph, never invented: a phase
with no supported node is left out.

A COUNTER-ATTACK'S START (counter.py decides what counts as one; goals.Goal.counter). The turnover a counter began with
is told from both sides as the start of the counter: where the ball was lost (in the opponents' half, the team's own
half, close to its own goal), the pressure on the player who lost it (a player of the other team within PRESS_ON_M of
him, or one who closed PRESS_CLOSING_M or more in the PRESS_LOOK_S before and ended within PRESS_NEAR_M), whether it was
lost as it arrived (his spell on the ball RECEIVED_S or shorter), and the losing team's shape at that moment (its
outfield players in view goal-side of the ball; its deepest one's distance from its own goal, HIGH_LINE_M or more:
pushed up). The loss leads the moment (the goal came from it: BAR-RMA 89:29, where the review used to show only 'Ball
won' and 'how isn't clear'), with the pressing that won it as the other side's reading; how the ball was lost (the
touch, the choice, a good tackle) is still never said, and the losing side's classification stays its own action's.
A ball the losing team PLAYED behind a running team-mate before the other team had it (actions: facts['missed'],
passing.behind) is told as the pass that lost it: the passer is the moment's player, the team-mate who never had it its
target (BAR-RMA 89:17: Player 4's pass behind Player 2, who used to be blamed for 0.2 s 'on the ball' as it rolled past
him); a short 'spell' through which the ball kept its course past a player is not his ball (spells: _went_past).

A COUNTER-ATTACK'S TRANSITION (_transition). Coaching material on attacking transitions puts the first pass after the
regain and the forward runs that give it a target first (the FA's transition sessions: the first pass, with fast forward
running by team-mates; immediate runs that stretch the defence before it sets). For a counter's goal, the scoring team's
runs off the ball that began within TRANSITION_S of the regain (TRANSITION_GAIN_M or more towards goal at TRANSITION_MS or
faster, start to end) are read, and the first pass of the counter (within TRANSITION_PASS_S) into one of them while it
was under way is the OUTLET: one moment, 'Quick run in transition', of the run and the pass that found it (a V4
combination of the same pass is told as it, never twice), with how many outfield players broke forward (gaining
TRANSITION_COUNT_M or more in the TRANSITION_COUNT_S after the regain; two tracks of one player counted once). No outlet
(a counter carried by one player, or a first pass to a standing team-mate): no such moment, and the counter's start says
how many broke forward instead (three or more; Veo 78:26: four, the winner carrying it to the shot).
"""
import gzip
import json
import math
from pathlib import Path

import numpy as np

from . import counter as ct
from . import voice as vc

VERSION = '1'
HZ = 15.0                   # frames a second read from the views
HOLD_H = .6                 # the ball this close to a player's feet in the image, in his own heights, is at his feet ...
FEET_RAISE_H = .08          # ... measured from a point this far above the bottom of his box
HOLD_PITCH_M = 3.0          # ... and, when both are placed on the pitch, this close there
CONTEST_H = .15             # a player of the other team this much farther from the ball than the holder: a contest
KEEP_H = .75                # a holder this close to the ball keeps it until another player is CONTEST_H nearer
FREE_H = 1.2                # nobody this close (in heights): the ball is free
SPAN_GAP_S = .5             # one holder's frames this close together are one spell
MIN_SPELL_FRAMES = 2
BRUSH_FRAMES, BRUSH_MS = 3, 8.0     # a 'spell' this short with the ball this fast: the ball went past him (a brush) ...
KICK_FROM_MS = 4.0          # ... unless it came to him slower than this: then he struck it (spells)
PAST_S = .3                 # a 'spell' this short in which the ball kept its course (turned under PAST_TURN_DEG from the
PAST_TURN_DEG = 25.0        # PAST_LOOK_S before it to the PAST_LOOK_S after it, still at PAST_KEEP of its speed) and passed
PAST_KEEP = .5              # the player PAST_REL_MS faster than they moved with it: it went past them too (a brush; BAR-RMA
PAST_REL_MS = 4.0           # 89:17, a ball rolling at 5 m/s behind a player running the other way read as 0.2 s on the ball)
PAST_GAIN = 1.5             # ... never faster after than this times before, PAST_GAIN_MS allowed: a ball that sped up was
PAST_GAIN_MS = 2.0          # struck there (Veo 69:24: 3 m/s before a defender's challenge, 25 m/s after it: the shot)
PAST_LOOK_S = .35
SHADOW_S = 1.0              # a 'spell' this short through which the ball kept its course (as PAST_S), a player of the other
SHADOW_NEAR_S = .3          # team on the ball within SHADOW_NEAR_S before it and SHADOW_AFTER_S after it and beside it during
SHADOW_AFTER_S = .6         # it: he ran alongside that player's ball, it stayed that player's (BAR-RMA 89:26: a defender beside
                            # the runner for 0.6 s read as an interception of the through ball and a challenge won back)
MISS_PLAYED_MS = 4.0        # a ball that left its player this fast was played (judged as a pass: passing.behind)
OBSERVED_SHARE = .6         # the ball seen on this share of an action's frames: observed
PLAYED_MS = 6.0             # a ball leaving a player this fast was played (a pass, a shot, a clearance)
PASS_APART_M = 4.0          # a receiver this far from the passer when the ball left him
AIM_DEG = 20.0              # a played ball heading within this of the line to a team-mate was meant for him
DUEL_M = 2.0                # an opponent this close when the ball changed: a challenge
DUEL_H = .9                 # ... or this close in the image (in heights)
LOOSE_S = .6                # the ball free this long between two teams' spells: a loose ball
SLOW_LEAVE_MS = 5.0         # a ball leaving its holder slower than this (no pass): it got away from him
CONTEST_SPELL_S = .6        # the other team at the ball this briefly ...
CONTEST_BACK_S = 1.0        # ... and the ball back with the first team (or struck by it) this soon: a contest
KEEPER_HELD_S = 1.5         # ... from a goalkeeper: the other team at the ball this briefly, the ball back with the first
KEEPER_BACK_S = 2.0         # team this soon (_contests)
KEEPER_NEAR_S = .5          # ... the other team's spell starting this soon after the keeper's
REACH_H = 1.0               # a player of the scoring team this close to a ball a defender was 'at' (in heights) in the
                            # last STRIKE_REACH_FRAMES of the defender's spell could have struck it: in a crowded box the
                            # nearest feet need not be whose ball it was (Bosnia 99:04: the Bosnia player who hit it first
                            # time 0.8 of a body height from the ball, a Qatar defender beside it for 1.5 s)
STRIKE_REACH_FRAMES = 3
PLAYED_ON_FRAMES = 3        # someone's spell this long after a 'strike' and well before the goal: that ball did not go in
REDIRECT_DEG = 35.0         # after one of the scoring team's spells the ball's heading turned this much ...
REDIRECT_MS = 6.0           # ... at this speed or faster before and after the turn (each read over REDIRECT_LOOK_S) ...
REDIRECT_LOOK_S = .3
REDIRECT_WITHIN_M = 16.0    # ... this close to the goal, heading wide of the goal mouth before the turn and into it after
REDIRECT_REACH_M = 1.5      # ... with a scoring-team player this close to the turn: his finish, the ball before it his
                            # team-mate's pass (Bosnia 39:01: a cut-back across the six-yard box finished by a player the
                            # tracker had lost behind a defender; redirect_spells)
MOUTH_HALF_M = 3.66+1.0     # the goal mouth's half width, with a metre's margin
BOX_DEPTH_M, BOX_HALF_W = 16.5, 20.16   # the penalty area: this deep from the goal line, this wide either side of the middle
CROSS_ZONE_M = 30.0         # a pass from outside the penalty area, this close to the goal line and CROSS_WIDE_M or more from
CROSS_WIDE_M = 18.0         # the middle, to a team-mate in it: a cross (Bosnia 39:00, from the far touchline across the box)
CUTBACK_M = 9.0             # a pass from this close to the goal line, no more than CUTBACK_FWD_M nearer it, to a team-mate in
CUTBACK_FWD_M = 2.0         # the penalty area within CUTBACK_MID_M of the middle and CUTBACK_IN_M or more nearer the middle
CUTBACK_MID_M = 9.0         # than the passer: a cut-back (Bosnia 39:01; BAR-RMA 40:57, pulled back from the corner of the
CUTBACK_IN_M = 4.0          # six-yard box to the penalty spot)
DELIVERY_S = .6             # a cross or a cut-back leaves the passer at PLAYED_MS or faster within this (amateur 76:15: a ball
                            # rolled at 3 m/s through a crowd in the box is neither)
CROSS_GOAL_S = 4.0          # a goal no shooter was seen for, this soon after the scoring team's ball into the box from wide or
                            # from near the goal line: that ball is how the goal came (Bosnia 30:45, an own goal)
GOOD_SPOT_M = 12.0          # a finish from this close to the goal ...
GOOD_SPOT_W = 6.0           # ... and this close to the middle: from the right place
SCRAMBLE_S = 3.0            # the ball this long in the penalty area before the strike (out of it on fewer than 3 sightings
SCRAMBLE_HOLD_S = 2.0       # running), both teams at it, nobody holding it longer than this: a scramble (Bosnia 99:04)
SCRAMBLE_NEAR_H = 1.0       # a defender this close to the ball (in heights) while a player had it in the scramble: around him
CARRY_M = 5.0               # a spell in which the holder moved this far: a carry
KEPT_UNPLACED_S = 2.0       # a spell this long where the pitch was not placed: kept the ball (how far is not measured)
BEAT_LANE_M = 4.0           # a defender goal-side of a carrier within this across the pitch was in his way
BEATEN_M = 1.0              # ... and passed when the carrier ended this much nearer the goal than he
BEAT_PROGRESS_M = 3.0       # ... in a carry that went this far towards goal
STRIKE_MS = 8.0             # the strike: the ball leaving the scoring team's last holder this fast towards goal
STRIKE_WITHIN_M = 35.0      # ... from this close to it
STRIKE_LOOK_S = 3.0         # ... looked for this long before the 5 Hz estimate of the strike
STRIKE_WIDE_M = 6.0         # ... heading for the goal line no farther than this outside a post (a curling or deflected shot
                            # stays inside it; a cross from the wing heads well wide of the far post)
SHOT_HOLD_S = 1.0           # the shooter is the holder of a spell ending this close to the strike
FIRST_TIME_S = .3           # the shooter's own spell no longer than this (one touch) and none before it in FIRST_LOOK_S:
FIRST_LOOK_S = 2.0          # he hit it first time
RUN_M, RUN_S, RUN_MS = 8.0, 3.0, 4.0
HUMAN_MAX_MS = 9.5          # faster than this, start to end, over a run or a carry: the track jumped (a footballer's top
                            # sprint is about 9-10 m/s, and only for a moment), so the distance is not trusted
JUMP_M = 2.0                # a step of a track this much longer than a player can run in its time: a jump of the track
DEAD_BALL_S = 4.0           # the ball lying still this long before a player played it: a dead ball (play had stopped:
                            # a free kick, a corner), also when the match state did not mark the stoppage
STILL_MS = 1.0              # ... still: slower than this (a median of three seen frames, so one jittery frame does not count)
DEAD_GAP_S = 1.5            # ... out of sight no longer than this at a time
DEAD_SEEN = .6              # ... and seen on this share of its frames
TAKER_S = 1.0               # the taker: a player at the ball in its last still second (none: not read as a restart)
DIRECT_S = 1.5              # the strike this soon after the dead ball was played, nobody else having it: scored directly
HANDS_S = .6                # a throw-in: the ball in an outfield player's hands this long or more, on HANDS_FRAMES or more
HANDS_FRAMES = 4            # ... frames (its image in the upper part of his box: no more than HANDS_SIDE_H of his height
HANDS_SIDE_H = .45          # ... to the side of the box's middle, from HANDS_TOP_H above its top to HANDS_UP_H of his
HANDS_TOP_H = .25           # ... height below it: in his hands, at his chest or over his head), the player THROW_LINE_M or
HANDS_UP_H = .45            # ... closer to a touchline (or beyond it) at some frame of it, and the ball next seen
THROW_LINE_M = 2.0          # ... THROW_AFTER_S or sooner after it, played (PLAYED_MS) or THROW_AWAY_M from him (PSG v
THROW_AFTER_S = 2.0         # ... Bayern 76:57: a PSG player walked the ball to the line in his hands, at .00-.34 of his
THROW_AWAY_M = 4.0          # ... height, to .4 m beyond the line; the tracking gave it to the Bayern player beside him, so
                            # the throw-in read as Bayern's ball getting away. Bosnia 25:16, not a throw-in: a bouncing
                            # ball controlled at the hip, .54-.64 of the height, 3-5 m in from the line)
OFF_PITCH_M = .2            # a still 'ball' beyond a touch or goal line by this much, EXCURSION_S or less, reached and left
EXCURSION_S = 15.0          # by jumps of the track (ISLAND_M at over MAX_BALL_MS) with the ball's sightings either side of
EXCURSION_STILL_M = 2.0     # it joining up at a possible speed, moving no more than EXCURSION_STILL_M: a spare ball by the
                            # pitch, not the ball (PSG v Bayern 85:44: 5.5 s on a ball beyond the far touchline while the
                            # free kick was taken; the dead ball and its kick were lost)
SPACE_M = 4.0
SUPPORT_M = 15.0
DEF_MS = 6.5                # a defender's speed when judging whether he could reach the carrier's path in time
REACH_SLACK_S = .3
FIRST_M = 10.0
PRESS_CLOSE_M, PRESS_M = 2.0, 2.5
NOT_PRESSED_M = 4.0         # not pressed: the nearest goal-side defender never closer than this (between PRESS_M and this
                            # the tracking's noise of a metre or so makes it too close to call either way: nothing is said)
CHALLENGE_M = 1.3
DELAY_M = 5.0
COVER_M = 15.0
RECOVER_MS = 4.0
MAX_BALL_MS = 35.0          # faster than this between two frames: a jump of the ball track, not the ball
ISLAND_S = 1.0              # a stretch of ball sightings this short that the track kept so far could only reach faster than
                            # MAX_BALL_MS (ISLAND_M or more away) is another object (a spare ball, a boot): BAR-RMA 89:21,
                            # the track at the far touchline for 0.3 s made a 50 m 'through ball' of a 17 m pass
                            # (Frames._drop_islands, actions.ball_islands)
ISLAND_M = 5.0
KEEPER_GOAL_M = 30.0        # a goalkeeper without a team this close to a goal line keeps that goal (Frames._keeper_team)
CORRIDOR_M = 15.0           # a defender goal-side of a ball carrier within this of his straight line to goal was in his way
DANGER_M = 35.0             # a carry ending this close to goal or closer threatened it (the defending judgements of a carry
                            # farther out are not key moments of the goal: 'nobody goal-side', 'not pressed')
KEPT_PRESS_M = 2.0          # 'kept the ball under pressure': an opponent this close (metres) ...
KEPT_PRESS_S = 1.0          # ... for this long in all of a spell, and his team still had the ball after it (Sequence._n_carry:
                            # Bosnia 98:52, a carrier alone for 3.5 s and then tackled was 'kept under pressure' from the
                            # tackle's 1.5 m at the spell's end)
TIERS = ('observed', 'inferred', 'ambiguous')


def _num(v):
    return isinstance(v, (int, float)) and math.isfinite(float(v))


# ======================================================================================== the frames
class Frames:
    """One goal window's people and ball at about HZ frames a second (see the module doc).

    t (n,), ball_seen (n,), ball (n, 2) metres (NaN when not placed), ball_img (n, 2) pixels (NaN when not seen),
    ball_ms (n,) the ball's speed (m/s, NaN when unknown); people[k]: list of dicts {key, pid, team, role, x, y (metres
    or None), box (x, y, w, h pixels or None), idConf}; size (W, H); source 'views' or 'samples'."""

    def __init__(self, data, folder, t0, t1):
        self.data = data
        self.t0, self.t1 = float(t0), float(t1)
        self.size = tuple(data.meta.get('videoSize') or (1920, 1080))
        self.source = None
        rows = self._from_views(Path(folder)) if folder is not None else None
        if rows:
            self.source = 'views'
        else:
            rows = self._from_samples()
            self.source = 'samples'
        rows.sort(key=lambda r: r[0])
        n = len(rows)
        self.t = np.array([r[0] for r in rows], float)
        self.people = [r[1] for r in rows]
        self.ball = np.full((n, 2), np.nan)
        self.ball_img = np.full((n, 2), np.nan)
        self.ball_ms = np.full(n, np.nan)
        self.ball_seen = np.zeros(n, bool)
        # the camera's footprint on the pitch per frame (metres; None when unknown): what a claim about space can rest on
        self.view = [r[3] if len(r) > 3 else None for r in rows]
        # the frame's pitch registration confidence (1.0 when not known): how far a position can be trusted
        self.calib = np.array([r[4] if len(r) > 4 and r[4] is not None else 1.0 for r in rows], float)
        for k, r in enumerate(rows):
            b = r[2]
            if b is None:
                continue
            self.ball_seen[k] = True
            if b.get('xy') is not None:
                self.ball[k] = b['xy']
            if b.get('img') is not None:
                self.ball_img[k] = b['img']
            if _num(b.get('ms')):
                self.ball_ms[k] = float(b['ms'])
        self.islands = self._drop_islands()
        self._speeds()
        self.tracks = self._tracks()

    # ---- reading
    def _from_views(self, folder):
        d = self.data
        path = folder/'assembly'/'match.json'
        if not path.is_file():
            return None
        try:
            index = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None
        fps = float(d.fps)
        step = max(1, int(round(fps/HZ)))
        out = {}
        for sg in index.get('segments') or []:
            try:
                a, b, seg = int(sg['cut0']), int(sg['cut1']), int(sg['index'])
            except (KeyError, TypeError, ValueError):
                continue
            if b/fps < self.t0-1.0 or a/fps > self.t1+1.0 or not sg.get('view'):
                continue
            vp = folder/'assembly'/sg['view']
            if not vp.is_file():
                return None
            try:
                with gzip.open(vp, 'rt', encoding='utf-8') as h:
                    view = json.load(h)
            except (OSError, ValueError):
                return None
            vid = view.get('video') or {}
            W, H = float(vid.get('width') or self.size[0]), float(vid.get('height') or self.size[1])
            self.size = (W, H)
            for f in view.get('frames') or []:
                k = int(f.get('frame', -1))
                if not (a <= k < b) or k % step or k in out or not (self.t0 <= float(f.get('time', -1)) <= self.t1):
                    continue
                out[k] = (float(f['time']), self._people(f, seg, W, H), self._ball(f, W, H), self._view(f),
                          float(f.get('pitchConfidence') or 0.0) if f.get('calibrated') else 0.0)
            del view
        return list(out.values())

    def _view(self, f):
        """The frame's camera footprint on the pitch in metres (its 'view' polygon, normalized in the views), or None."""
        v = f.get('view')
        if not isinstance(v, list) or len(v) < 3:
            return None
        try:
            return [(float(p[0])*self.data.length, float(p[1])*self.data.width) for p in v]
        except (TypeError, ValueError, IndexError):
            return None

    def _people(self, f, seg, W, H):
        from . import data as md
        d = self.data
        out = []
        for p in f.get('people') or []:
            if p.get('role') not in ('PLAYER', 'GOALKEEPER'):
                continue
            team = p.get('team')
            if team not in ('A', 'B'):
                # a goalkeeper whose kit the views did not read is the keeper of the goal he stands in front of
                team = self._keeper_team(p, float(f.get('time') or 0.0)) if p.get('role') == 'GOALKEEPER' else None
                if team is None:
                    continue
            if p.get('evidence') in md.UNSEEN:
                continue                                    # carried by the tracker, not seen: no position
            pid_name = p.get('id') if p.get('id') is not None else (
                f"{team}-?s{seg}t{p.get('track')}" if p.get('track') is not None else None)
            if pid_name is None:
                continue
            aliases = getattr(d, 'aliases', None) or {}
            if pid_name in (getattr(d, 'excluded_ids', None) or ()) or aliases.get(pid_name) in (getattr(d, 'excluded_ids', None) or ()):
                continue                                    # excluded by the coach (a spectator, a duplicate)
            pid_name = aliases.get(pid_name, pid_name)      # merged into a person (the coach's or the match's people)
            pid = d.index_of.get(pid_name)
            xy = p.get('pitch')
            placed = isinstance(xy, list) and len(xy) == 2 and (p.get('pitchConfidence') or 0) >= md.MIN_PITCH_CONF
            box = p.get('box')
            out.append({'key': pid if pid is not None else pid_name, 'pid': pid, 'team': team, 'role': p['role'],
                        'x': float(xy[0])*d.length if placed else None, 'y': float(xy[1])*d.width if placed else None,
                        'box': (box[0]*W, box[1]*H, box[2]*W, box[3]*H) if isinstance(box, list) and len(box) == 4 else None,
                        'idConf': float(p.get('identityConfidence') or 0.0)})
        return out

    def _keeper_team(self, p, t):
        """The team of a goalkeeper the views left without one: the team defending the goal he stands within KEEPER_GOAL_M
        of (the periods' attacking directions), or None (no direction known, or he is out in the field). Without it his
        ball was nobody's: Bosnia 30:25, a defender's back-pass to his keeper read as a ball that got away to the other
        team."""
        d = self.data
        xy = p.get('pitch')
        if not (isinstance(xy, list) and len(xy) == 2 and _num(xy[0])):
            return None
        x = float(xy[0])*d.length
        if min(x, d.length-x) > KEEPER_GOAL_M:
            return None
        s = d.sample_at(t)
        for team in ('A', 'B'):
            sign = int(d.direction(team, s))
            if sign:
                own_goal_low = sign > 0            # attacking towards x = length: its own goal is at x = 0
                return team if (x < d.length/2) == own_goal_low else _other(team)
        return None

    def _ball(self, f, W, H):
        d = self.data
        b = f.get('ball') or {}
        if b.get('state') != 'TRACKED' or not isinstance(b.get('center'), list):
            return None
        bp = b.get('pitch')
        return {'img': (float(b['center'][0])*W, float(b['center'][1])*H),
                'xy': (float(bp[0])*d.length, float(bp[1])*d.width) if isinstance(bp, list) and len(bp) == 2 else None,
                'ms': b.get('speed')}

    def _from_samples(self):
        """The 5 Hz match data instead (no views): pitch positions only, the ball where it was TRACKED."""
        d = self.data
        out = []
        W, H = self.size
        for s in range(max(0, d.sample_at(self.t0)), min(d.samples-1, d.sample_at(self.t1))+1):
            t = float(d.t[s])
            if not (self.t0 <= t <= self.t1):
                continue
            r = d.rows(s)
            people = []
            for i in range(r.start, r.stop):
                p = d.people[int(d.pid[i])]
                if p.get('team') not in ('A', 'B') or p.get('role') not in ('PLAYER', 'GOALKEEPER'):
                    continue
                bx = d.box[i]
                people.append({'key': int(d.pid[i]), 'pid': int(d.pid[i]), 'team': p['team'], 'role': p.get('role'),
                               'x': float(d.x[i]), 'y': float(d.y[i]),
                               'box': (bx[0]*W, bx[1]*H, bx[2]*W, bx[3]*H) if np.all(np.isfinite(bx)) else None,
                               'idConf': float(d.idConf[i])})
            ball = None
            if d.ballState[s] == 1 and np.all(np.isfinite(d.ball[s])):
                ball = {'img': None, 'xy': (float(d.ball[s][0]), float(d.ball[s][1])), 'ms': None}
            out.append((t, people, ball))
        return out

    # ---- derived
    def _drop_islands(self):
        """Ball sightings the ball cannot have made (ISLAND_S, actions.ball_islands: read in time order, a short stretch the
        track kept so far cannot reach without a jump of ISLAND_M or more at over MAX_BALL_MS is another object): its
        frames are unseen; so are the spikes left after them (actions.ball_spikes: a short excursion to another object
        reached at a possible speed, the jump on the way back). Returns the number of frames dropped."""
        from .actions import ball_islands, ball_spikes
        idx = np.flatnonzero(np.isfinite(self.ball[:, 0]))
        if len(idx) < 2:
            return 0
        isl = ball_islands(self.t[idx], self.ball[idx], ISLAND_S, ISLAND_M, MAX_BALL_MS)
        kept = idx[~isl]
        drop = idx[isl]
        if len(kept) >= 3:
            spikes = ball_spikes(self.t[kept], self.ball[kept], ISLAND_S, ISLAND_M, MAX_BALL_MS)
            drop = np.concatenate([drop, kept[spikes]])
            kept = kept[~spikes]
        if len(kept) >= 3:
            exc = off_pitch_excursions(self.t[kept], self.ball[kept], float(self.data.length), float(self.data.width))
            drop = np.concatenate([drop, kept[exc]])
        self.ball[drop] = np.nan
        self.ball_img[drop] = np.nan
        self.ball_ms[drop] = np.nan
        self.ball_seen[drop] = False
        return int(len(drop))

    def _speeds(self):
        """The ball's speed where the view did not give one: from its placed positions SPEED_GAP_S apart at most."""
        n = len(self.t)
        for k in range(n):
            if np.isfinite(self.ball_ms[k]) or not np.isfinite(self.ball[k, 0]):
                continue
            for j in (k+1, k-1):
                if 0 <= j < n and np.isfinite(self.ball[j, 0]) and 0 < abs(self.t[j]-self.t[k]) <= .3:
                    v = float(np.hypot(*(self.ball[j]-self.ball[k])))/abs(self.t[j]-self.t[k])
                    if v <= MAX_BALL_MS:
                        self.ball_ms[k] = v
                    break

    def _tracks(self):
        """{key: {'team', 'role', 'pid', 'k': frame indices, 'xy': (m, 2) metres (NaN when not placed), 'idConf'}}."""
        tr = {}
        for k, people in enumerate(self.people):
            for p in people:
                e = tr.setdefault(p['key'], {'team': p['team'], 'role': p['role'], 'pid': p['pid'], 'k': [], 'xy': [], 'idConf': []})
                e['k'].append(k)
                e['xy'].append((p['x'], p['y']) if p['x'] is not None else (np.nan, np.nan))
                e['idConf'].append(p['idConf'])
        for e in tr.values():
            e['k'] = np.array(e['k'], int)
            e['xy'] = np.array(e['xy'], float)
            e['idConf'] = float(np.mean(e['idConf'])) if e['idConf'] else 0.0
        return tr

    def at(self, key, k, within_s=.5):
        """(x, y) metres of person `key` at frame k, or the nearest placed frame within within_s; None."""
        e = self.tracks.get(key)
        if e is None or not len(e['k']):
            return None
        j = int(np.searchsorted(e['k'], k))
        best = None
        for c in (j-1, j, j+1):
            if 0 <= c < len(e['k']) and np.isfinite(e['xy'][c, 0]):
                dt = abs(self.t[e['k'][c]]-self.t[k])
                if dt <= within_s and (best is None or dt < best[0]):
                    best = (dt, e['xy'][c])
        if best is None:
            # a wider look when the frame itself is not near a placed one
            ok = np.isfinite(e['xy'][:, 0])
            if ok.any():
                kk = e['k'][ok]
                c = int(np.argmin(np.abs(self.t[kk]-self.t[k])))
                if abs(self.t[kk[c]]-self.t[k]) <= within_s:
                    return tuple(e['xy'][ok][c])
            return None
        return (float(best[1][0]), float(best[1][1]))

    def velocity(self, key, k, half_s=.4):
        """(vx, vy) m/s of person `key` around frame k from his placed positions half_s either side, or None."""
        e = self.tracks.get(key)
        if e is None:
            return None
        ok = np.isfinite(e['xy'][:, 0])
        kk, xy = e['k'][ok], e['xy'][ok]
        if len(kk) < 2:
            return None
        tt = self.t[kk]
        sel = np.abs(tt-self.t[k]) <= half_s
        if sel.sum() < 2 or tt[sel].max()-tt[sel].min() < .2:
            return None
        a, b = np.argmin(np.where(sel, tt, np.inf)), np.argmax(np.where(sel, tt, -np.inf))
        dt = float(tt[b]-tt[a])
        return (float(xy[b, 0]-xy[a, 0])/dt, float(xy[b, 1]-xy[a, 1])/dt)

    def frame_at(self, t):
        return int(np.clip(np.searchsorted(self.t, t), 0, max(0, len(self.t)-1)))


# ======================================================================================== who has the ball
def _feet_distance(box, ball_img):
    """(distance in the player's heights, height px) of the ball from the point just above the bottom of his box."""
    x, y, w, h = box
    if h <= 1:
        return None, None
    fx, fy = x+w/2, y+h-FEET_RAISE_H*h
    return math.hypot((ball_img[0]-fx)/h, (ball_img[1]-fy)/h), h


def holders(F):
    """Per frame: (holder key or None, contested (bool), free (bool), distance of the holder (heights or metres),
    second nearest key of the other team or None). Frames without the ball seen: (None, False, False, None, None).
    A holder keeps the ball through a challenge (KEEP_H) until a player of the other team is clearly nearer it
    (CONTEST_H): a defender alongside an attacker who carries on is a contest, not a change of possession."""
    out = []
    prev, prev_t = None, None
    for k in range(len(F.t)):
        if not F.ball_seen[k]:
            out.append((None, False, False, None, None))
            continue
        rec = _holder_at(F, k)
        key, contested, free, dn, rival = rec
        t = float(F.t[k])
        if prev is not None and t-prev_t <= SPAN_GAP_S and key != prev:
            mine = _distance_of(F, k, prev)
            if mine is not None and mine <= KEEP_H and (dn is None or dn >= mine-CONTEST_H):
                rival = key if key is not None and _team_of(F, k, key) != _team_of(F, k, prev) else rival
                rec = (prev, rival is not None, False, mine, rival)
        out.append(rec)
        if rec[0] is not None:
            prev, prev_t = rec[0], t
    return out


def _team_of(F, k, key):
    return next((p['team'] for p in F.people[k] if p['key'] == key), None)


def _distance_of(F, k, key):
    """The ball's distance from person `key` at frame k (heights in the image, else metres / 1.8), or None."""
    p = next((q for q in F.people[k] if q['key'] == key), None)
    if p is None:
        return None
    if p['box'] is not None and np.all(np.isfinite(F.ball_img[k])):
        return _feet_distance(p['box'], F.ball_img[k])[0]
    if p['x'] is not None and np.all(np.isfinite(F.ball[k])):
        return math.hypot(p['x']-F.ball[k][0], p['y']-F.ball[k][1])/1.8
    return None


def _holder_at(F, k):
    """The frame's holder alone (see holders)."""
    ball_img, ball_xy = F.ball_img[k], F.ball[k]
    near = []
    for p in F.people[k]:
        dn = None
        if p['box'] is not None and np.all(np.isfinite(ball_img)):
            dn, _ = _feet_distance(p['box'], ball_img)
        dm = None
        if p['x'] is not None and np.all(np.isfinite(ball_xy)):
            dm = math.hypot(p['x']-ball_xy[0], p['y']-ball_xy[1])
        if dn is None:
            if dm is None:
                continue
            dn = dm/1.8                                  # no image: metres in heights of a 1.8 m player
        if dm is not None and dm > HOLD_PITCH_M and dn <= FREE_H:
            continue                                     # beside the ball in the image only
        near.append((dn, dm, p))
    near.sort(key=lambda r: r[0])
    if not near or near[0][0] > FREE_H:
        return (None, False, True, None, None)
    dn, dm, p = near[0]
    if dn > HOLD_H:
        return (None, False, False, None, None)
    rival = next((r for r in near[1:] if r[2]['team'] != p['team']), None)
    contested = rival is not None and rival[0] <= HOLD_H and rival[0]-dn <= CONTEST_H
    return (p['key'], contested, False, dn, rival[2]['key'] if rival is not None and rival[0] <= HOLD_H*1.5 else None)


def _ball_velocity(F, t0, t1):
    """The placed ball's velocity (vx, vy) m/s from its first to its last placed sighting in [t0, t1], or None."""
    ks = [k for k in range(F.frame_at(t0), min(len(F.t), F.frame_at(t1)+1)) if t0-1e-6 <= F.t[k] <= t1+1e-6 and np.isfinite(F.ball[k, 0])]
    if len(ks) < 2 or F.t[ks[-1]]-F.t[ks[0]] < .1:
        return None
    dt = float(F.t[ks[-1]]-F.t[ks[0]])
    return (float(F.ball[ks[-1], 0]-F.ball[ks[0], 0])/dt, float(F.ball[ks[-1], 1]-F.ball[ks[0], 1])/dt)


def _kept_course(F, sp):
    """The ball's velocities (before, after) the spell (PAST_LOOK_S each side) when it kept its course through it: its
    heading, and its speed (not stopped, not struck); None when it did not."""
    a = _ball_velocity(F, sp['t0']-PAST_LOOK_S, sp['t0'])
    b = _ball_velocity(F, sp['t1'], sp['t1']+PAST_LOOK_S)
    if a is None or b is None:
        return None
    sa, sb = math.hypot(*a), math.hypot(*b)
    if sa < 2.0 or sb < PAST_KEEP*sa or sb > PAST_GAIN*sa+PAST_GAIN_MS:
        return None
    turn = abs((math.atan2(b[1], b[0])-math.atan2(a[1], a[0])+math.pi) % (2*math.pi)-math.pi)
    if math.degrees(turn) > PAST_TURN_DEG:
        return None
    return a, b


def _shadowed(F, hold, sp, team_of, keepers):
    """The key of the player of the other team whose ball the spell's player only ran alongside (SHADOW_S): on it just
    before the spell and just after it, beside it during it, the ball keeping its course through it; None otherwise."""
    if sp['t1']-sp['t0'] > SHADOW_S or sp.get('keeper') or _kept_course(F, sp) is None:
        return None

    def on_ball(t0, t1):
        k0, k1 = F.frame_at(t0-1e-6), F.frame_at(t1+1e-6)
        return {hold[k][0] for k in range(k0, k1+1) if t0-1e-6 <= F.t[k] <= t1+1e-6 and hold[k][0] is not None}
    before = on_ball(sp['t0']-SHADOW_NEAR_S, sp['t0']-1e-3)-{sp['key']}
    after = on_ball(sp['t1']+1e-3, sp['t1']+SHADOW_AFTER_S)-{sp['key']}
    beside = {hold[k][4] for k in range(sp['k0'], sp['k1']+1) if hold[k][0] == sp['key']}
    rivals = [r for r in before & after & beside
              if r is not None and team_of.get(r) not in (None, sp['team']) and r not in keepers]
    return rivals[0] if len(rivals) == 1 else None


def _went_past(F, sp):
    """Whether the ball went on past the spell's player untouched (PAST_S): it kept its course from before the spell to
    after it (its heading, and its speed: not stopped, not struck) and passed the player faster than they moved with it."""
    v = _kept_course(F, sp)
    if v is None:
        return False
    a, b = v
    pv = F.velocity(sp['key'], (sp['k0']+sp['k1'])//2, half_s=.3)
    if pv is None:
        return False
    return math.hypot((a[0]+b[0])/2-pv[0], (a[1]+b[1])/2-pv[1]) >= PAST_REL_MS


def spells(F, hold):
    """[{key, team, k0, k1, t0, t1, frames, contested}]: one holder's frames closer than SPAN_GAP_S (a holder of the
    other team between them ends it)."""
    team_of, keepers = {}, set()
    for people in F.people:
        for p in people:
            team_of[p['key']] = p['team']
            if p.get('role') == 'GOALKEEPER':
                keepers.add(p['key'])
    out = []
    cur = None
    for k, (key, contested, free, dn, rival) in enumerate(hold):
        if key is None:
            continue
        t = float(F.t[k])
        if cur is not None and cur['key'] == key and t-cur['t1'] <= SPAN_GAP_S:
            cur['k1'], cur['t1'] = k, t
            cur['frames'] += 1
            cur['contested'] += int(contested)
            continue
        if cur is not None and cur['frames'] >= MIN_SPELL_FRAMES:
            out.append(cur)
        cur = {'key': key, 'team': team_of.get(key), 'k0': k, 'k1': k, 't0': t, 't1': t, 'frames': 1, 'contested': int(contested)}
        if key in keepers:
            cur['keeper'] = True
    if cur is not None and cur['frames'] >= MIN_SPELL_FRAMES:
        out.append(cur)
    # a ball going past a player at speed for a frame or two was near him, not his: kept apart as a brush; so is a short
    # 'spell' through which the ball kept its course, passing him faster than he moved with it (_went_past)
    kept = []
    for sp in out:
        ms = F.ball_ms[sp['k0']:sp['k1']+1]
        ms = ms[np.isfinite(ms)]
        if sp['frames'] <= BRUSH_FRAMES and len(ms) and float(np.median(ms)) >= BRUSH_MS:
            # ... unless the ball came to him slowly (at someone's feet): leaving him fast it was struck there, his touch
            # (Bosnia 98:56, a defender's clearance off an attacker's feet read as the ball going past him)
            before = _ball_velocity(F, sp['t0']-PAST_LOOK_S, sp['t0'])
            if before is None or math.hypot(*before) >= KICK_FROM_MS:
                sp['brush'] = True
        elif sp['t1']-sp['t0'] <= PAST_S and _went_past(F, sp):
            sp['brush'] = True
        kept.append(sp)
    out = [sp for sp in kept if not sp.get('brush')]
    F.brushes = [sp for sp in kept if sp.get('brush')]
    # a player who only ran alongside another's ball (_shadowed): the spell is that player's
    for sp in out:
        r = _shadowed(F, hold, sp, team_of, keepers)
        if r is not None:
            sp['shadow'], sp['key'], sp['team'] = sp['key'], r, team_of.get(r)
    # one holder's spells split only by frames of nobody at the ball are one
    merged = []
    for sp in out:
        if merged and merged[-1]['key'] == sp['key'] and sp['t0']-merged[-1]['t1'] <= SPAN_GAP_S*2:
            m = merged[-1]
            m['k1'], m['t1'] = sp['k1'], sp['t1']
            m['frames'] += sp['frames']
            m['contested'] += sp['contested']
        else:
            merged.append(dict(sp))
    return merged


# ======================================================================================== geometry of the window
class Geo:
    """The attacking direction of both teams in the window (the match's periods), in metres."""

    def __init__(self, data, t, scoring=None):
        s = data.sample_at(t)
        self.L, self.W = float(data.length), float(data.width)
        self.sign = {team: int(data.direction(team, s)) for team in ('A', 'B')}
        for team in ('A', 'B'):
            if not self.sign[team]:
                other = _other(team)
                self.sign[team] = -self.sign[other] if self.sign[other] else (1 if team == 'A' else -1)

    def depth(self, team, x):
        """Metres from `team`'s own goal line towards the goal it attacks."""
        return float(x) if self.sign[team] > 0 else self.L-float(x)

    def goal(self, team):
        """The centre of the goal `team` attacks."""
        return (self.L, self.W/2) if self.sign[team] > 0 else (0.0, self.W/2)

    def to_goal(self, team, p):
        g = self.goal(team)
        return math.hypot(g[0]-p[0], g[1]-p[1])

    def third(self, team, x):
        d = self.depth(team, x)
        return 'own third' if d < self.L/3 else ('middle third' if d < 2*self.L/3 else 'attacking third')


def _dist(a, b):
    if a is None or b is None:
        return None
    return math.hypot(a[0]-b[0], a[1]-b[1])


def _step_limit(dt):
    """The longest step of a track a player can make in dt seconds, with JUMP_M for the tracking's noise."""
    return JUMP_M+HUMAN_MAX_MS*abs(dt)


def _jumps(xy, tt):
    """Per step of a track (placed positions xy at times tt): whether it is longer than a player can move in its time."""
    if len(xy) < 2:
        return np.zeros(0, bool)
    steps = np.hypot(np.diff(xy[:, 0]), np.diff(xy[:, 1]))
    return steps > JUMP_M+HUMAN_MAX_MS*np.abs(np.diff(tt))


def off_pitch_excursions(t, xy, L, W):
    """Per placed sighting of the ball (times t, positions xy, in time order): whether it belongs to a still stretch beyond
    a touch or goal line (OFF_PITCH_M) that the track jumped to and back from (ISLAND_M at over MAX_BALL_MS, both ways),
    EXCURSION_S or shorter, with the sightings either side of it within a possible speed of each other: a spare ball by
    the pitch while the ball was out of sight (module constants)."""
    n = len(t)
    out = np.zeros(n, bool)

    def dist(i, j):
        return math.hypot(float(xy[j][0]-xy[i][0]), float(xy[j][1]-xy[i][1]))

    def jump(i, j):
        d = dist(i, j)
        return d >= ISLAND_M and d > MAX_BALL_MS*max(1e-3, float(t[j]-t[i]))

    def off(i):
        x, y = float(xy[i][0]), float(xy[i][1])
        return x < -OFF_PITCH_M or x > L+OFF_PITCH_M or y < -OFF_PITCH_M or y > W+OFF_PITCH_M
    jumps = [i for i in range(n-1) if jump(i, i+1)]
    for a, b in zip(jumps, jumps[1:]):
        s, e = a+1, b                                    # the stretch between two jumps
        if float(t[e]-t[s]) > EXCURSION_S or not all(off(i) for i in range(s, e+1)):
            continue
        if max(dist(s, i) for i in range(s, e+1)) > EXCURSION_STILL_M:
            continue
        if dist(a, b+1) > MAX_BALL_MS*max(1e-3, float(t[b+1]-t[a])):
            continue
        out[s:e+1] = True
    return out


def _in_hands(F, k):
    """(key, team) of the outfield player whose hands the ball is in at frame k (HANDS_SIDE_H, HANDS_TOP_H, HANDS_UP_H:
    its image in the upper part of his box, nearest his box's middle), or None."""
    if not (F.ball_seen[k] and np.all(np.isfinite(F.ball_img[k]))):
        return None
    bx, by = float(F.ball_img[k][0]), float(F.ball_img[k][1])
    best = None
    for p in F.people[k]:
        if p['team'] not in ('A', 'B') or p.get('role') == 'GOALKEEPER' or p['box'] is None:
            continue
        x, y, w, h = p['box']
        if h <= 1:
            continue
        side, up = abs(bx-(x+w/2.0))/h, (by-y)/h
        if side <= HANDS_SIDE_H and -HANDS_TOP_H <= up <= HANDS_UP_H and (best is None or side < best[0]):
            best = (side, p['key'], p['team'])
    return None if best is None else (best[1], best[2])


def throw_ins(F, t0, t1, width):
    """The throw-ins of [t0, t1] (HANDS_S ... THROW_AWAY_M): [{'key', 'team', 'k0', 'k1', 't0', 'tThrow'}], in time
    order; k0..k1 the frames the ball was in the thrower's hands, tThrow when it left them (from the first sighting of the
    ball in flight, as for a set piece's kick)."""
    n = len(F.t)
    hands = [_in_hands(F, k) if t0-2.0 <= F.t[k] <= t1 else None for k in range(n)]
    spans, cur = [], None
    for k in range(n):
        h = hands[k]
        if h is None:
            if cur is not None and F.ball_seen[k] and np.all(np.isfinite(F.ball_img[k])):
                cur['miss'] += 1                               # one frame elsewhere is let pass
                if cur['miss'] > 1:
                    spans.append(cur)
                    cur = None
            continue
        if cur is not None and (h[0] != cur['key'] or F.t[k]-F.t[cur['k1']] > DEAD_GAP_S):
            spans.append(cur)
            cur = None
        if cur is None:
            cur = {'key': h[0], 'team': h[1], 'k0': k, 'k1': k, 'n': 1, 'miss': 0}
        else:
            cur['k1'], cur['n'], cur['miss'] = k, cur['n']+1, 0
    if cur is not None:
        spans.append(cur)
    out = []
    for s in spans:
        k0, k1 = s['k0'], s['k1']
        if s['n'] < HANDS_FRAMES or F.t[k1]-F.t[k0] < HANDS_S:
            continue
        line = False
        for k in range(k0, k1+1):
            pos = F.at(s['key'], k, .3)
            if pos is not None and -2.0 <= pos[1] <= width+2.0 and min(pos[1], width-pos[1]) <= THROW_LINE_M:
                line = True
                break
        if not line:
            continue
        me = F.at(s['key'], k1, .6)
        seen = [k for k in range(k1+1, n) if F.ball_seen[k] and np.isfinite(F.ball[k, 0]) and hands[k] is None
                and F.t[k]-F.t[k1] <= THROW_AFTER_S][:3]
        if not seen or me is None:
            continue
        fast = next((k for k in seen if np.isfinite(F.ball_ms[k]) and PLAYED_MS <= F.ball_ms[k] <= MAX_BALL_MS), None)
        away = next((k for k in seen if _dist(F.ball[k], me) >= THROW_AWAY_M), None)
        if fast is None and away is None:
            continue                                         # put down at his feet: a free kick or a corner, not a throw
        t_throw = float(F.t[k1])
        if fast is not None:
            v = float(F.ball_ms[fast])
            t_throw = max(t_throw, float(F.t[fast])-_dist(F.ball[fast], me)/v)
        out.append({'key': s['key'], 'team': s['team'], 'k0': int(k0), 'k1': int(k1), 't0': float(F.t[k0]),
                    'tThrow': round(t_throw, 2), 'carriedS': round(float(F.t[k1]-F.t[k0]), 1)})
    return out


def dead_balls(F, t0, t1):
    """The spans of [t0, t1] in which the seen ball lay still (STILL_MS) for DEAD_BALL_S or more, seen on DEAD_SEEN of
    its frames and never out of sight longer than DEAD_GAP_S: play had stopped. [{'t0', 't1', 'k0', 'k1', 'seconds'}],
    t1 the last frame it was seen still (it was played just after)."""
    ks = [k for k in range(len(F.t)) if t0 <= F.t[k] <= t1 and F.ball_seen[k] and np.isfinite(F.ball_ms[k])]
    if not ks:
        return []
    ms = np.array([F.ball_ms[k] for k in ks], float)
    med = np.array([np.median(ms[max(0, i-1):i+2]) for i in range(len(ms))])
    spans, cur = [], None
    for i, k in enumerate(ks):
        if cur is not None and F.t[k]-F.t[cur[1]] > DEAD_GAP_S:
            spans.append(cur)
            cur = None
        if med[i] < STILL_MS:
            cur = [k, k, 1] if cur is None else [cur[0], k, cur[2]+1]
        elif cur is not None:
            spans.append(cur)
            cur = None
    if cur is not None:
        spans.append(cur)
    out = []
    for k0, k1, n in spans:
        dur = float(F.t[k1]-F.t[k0])
        if dur >= DEAD_BALL_S and n/max(1, k1-k0+1) >= DEAD_SEEN:
            out.append({'t0': float(F.t[k0]), 't1': float(F.t[k1]), 'k0': int(k0), 'k1': int(k1), 'seconds': round(dur, 1)})
    return out


def _despiked(xy, tt):
    """The track with its one-frame spikes (a position out of reach of both neighbours, which are within reach of each
    other) put back between the neighbours."""
    xy = np.array(xy, float)
    for k in range(1, len(xy)-1):
        if _dist(xy[k], xy[k-1]) > _step_limit(tt[k]-tt[k-1]) and _dist(xy[k], xy[k+1]) > _step_limit(tt[k+1]-tt[k]) \
                and _dist(xy[k-1], xy[k+1]) <= _step_limit(tt[k+1]-tt[k-1]):
            xy[k] = (xy[k-1]+xy[k+1])/2.0
    return xy


def _other(team):
    return 'B' if team == 'A' else 'A'


# ======================================================================================== ball actions
def _leaving_speed(F, k_rel, k_rec):
    hi = min(len(F.t), max(k_rel+1, min(k_rec, k_rel+5))+1)
    ms = F.ball_ms[max(0, k_rel-1):hi]
    ms = ms[np.isfinite(ms)]
    return float(ms.max()) if len(ms) else None


def _seen_share(F, k0, k1):
    gap = range(k0+1, k1)
    if not len(gap):
        return 1.0
    return float(np.mean([F.ball_seen[k] for k in gap]))


def _free_seconds(F, hold, k0, k1):
    out = 0.0
    for k in range(k0+1, k1):
        if hold[k][2]:
            out += float(F.t[min(k+1, len(F.t)-1)]-F.t[k])
    return out


def _tier(seen, dt):
    if seen >= OBSERVED_SHARE and dt <= 3.0:
        return 'observed'
    if dt <= 4.0 and (seen >= .3 or dt <= 1.0):
        return 'inferred'
    return 'ambiguous'


def _aimed_at(F, k_rel, k_rec, passer_key, team):
    """The team-mate of the passer the ball was heading for when it left him (within AIM_DEG of the line to him, the
    nearest such), from the ball's first placed positions after the release; None when it cannot be said."""
    start = F.ball[k_rel] if np.isfinite(F.ball[k_rel, 0]) else None
    nxt = None
    for k in range(k_rel+1, min(k_rec+1, k_rel+6)):
        if np.isfinite(F.ball[k, 0]) and start is not None and _dist(start, F.ball[k]) >= 1.5:
            nxt = F.ball[k]
            break
    if start is None or nxt is None:
        return None
    heading = math.atan2(nxt[1]-start[1], nxt[0]-start[0])
    best = None
    for p in F.people[k_rel]:
        if p['team'] != team or p['key'] == passer_key or p['x'] is None or p['role'] == 'GOALKEEPER':
            continue
        d = _dist(start, (p['x'], p['y']))
        if d is None or d < PASS_APART_M or d > 40.0:
            continue
        ang = abs((math.atan2(p['y']-start[1], p['x']-start[0])-heading+math.pi) % (2*math.pi)-math.pi)
        if math.degrees(ang) <= AIM_DEG and (best is None or d < best[0]):
            best = (d, p['key'])
    return best[1] if best else None


def _missed(F, passer_key, team, k_rel, k_rec):
    """The team-mate a ball played by `passer_key` (frame k_rel) went past BEHIND as they ran before the other team had
    it (frame k_rec): the team-mate the ball came nearest to on its way, judged by passing.behind. {'receiver', 'how':
    'behind', 'behindM', 'closestM', 'runnerMs', 't'} or None (nobody near its path, or the nearest one not passed behind:
    the ball reached them, or they were not running)."""
    from . import passing as ps
    near = {}
    for k in range(k_rel+1, min(k_rec+1, len(F.t))):
        b = F.ball[k]
        if not np.isfinite(b[0]):
            continue
        for p in F.people[k]:
            if p['team'] != team or p['key'] == passer_key or p['role'] == 'GOALKEEPER' or p['x'] is None:
                continue
            near.setdefault(p['key'], []).append(k)
    best = None
    for key, ks in near.items():
        pairs, times = [], []
        for k in ks:
            r = F.at(key, k, .15)
            v = F.velocity(key, k, half_s=.3)
            if r is None or v is None:
                continue
            pairs.append((float(F.ball[k, 0]), float(F.ball[k, 1]), r[0], r[1], v[0], v[1]))
            times.append(float(F.t[k]))
        if not pairs:
            continue
        closest = min(math.hypot(q[0]-q[2], q[1]-q[3]) for q in pairs)
        if best is None or closest < best[0]:
            best = (closest, key, pairs, times)
    if best is None or best[0] > ps.BEHIND_NEAR_M:
        return None
    res = ps.behind(best[2])
    if res is None:
        return None
    return {'receiver': best[1], 'how': 'behind', 'behindM': res['behindM'], 'closestM': res['closestM'],
            'runnerMs': res['runnerMs'], 't': round(best[3][res['i']], 2)}


def _nearest_other(F, k, key, team):
    me = F.at(key, k, .6)
    if me is None:
        return None
    best = None
    for p in F.people[k]:
        if p['team'] == team or p['x'] is None:
            continue
        d = _dist(me, (p['x'], p['y']))
        if best is None or d < best:
            best = d
    return best


def actions(F, sp, hold, geo, strike_t=None, scoring=None, refine=True):
    """The ball actions of the window (see the module doc): [{'kind', 't', 't0', 't1', 'team', 'actor', 'receiver',
    'opponent', 'tier', 'facts'}] in time order. 'team' is the team that played or won the ball."""
    ev = []
    for a, b in zip(sp, sp[1:]):
        k_rel, k_rec = a['k1'], b['k0']
        t_rel, t_rec = float(F.t[k_rel]), float(F.t[k_rec])
        dt = t_rec-t_rel
        seen = _seen_share(F, k_rel, k_rec)
        pa = F.at(a['key'], k_rel, .6)
        pb_rel = F.at(b['key'], k_rel, .6)          # where the receiver / winner stood when the ball left
        apart = _dist(pa, pb_rel)
        leave = _leaving_speed(F, k_rel, k_rec)
        free_s = _free_seconds(F, hold, k_rel, k_rec)
        tier = _tier(seen, dt)
        facts = {'seconds': round(dt, 2), 'ballSeen': round(seen, 2), 'apartM': None if apart is None else round(apart, 1),
                 'leaveMs': None if leave is None else round(leave, 1), 'freeS': round(free_s, 2)}
        if a.get('inferred'):
            # a touch out of sight, its player traced from the ball's flight (attack_moves.flight_spells): never observed
            facts['releaseSeen'] = False
            facts['releaseT'] = round(t_rel, 3)
            if tier == 'observed':
                tier = 'inferred'
        if b.get('inferred'):
            facts['traced'] = True              # the new holder known only from the ball's flight they played next
        # the ball from the release to the reception faster than a ball travels: the track jumped (another object, a
        # missed sighting): no pass, no turnover is read from it
        b_rel, b_rec = F.ball[k_rel], F.ball[k_rec]
        hop = _dist(b_rel, b_rec) if np.all(np.isfinite(b_rel)) and np.all(np.isfinite(b_rec)) else None
        # ... or it jumped on the way (Bosnia 30:32: a false sighting at a defender's feet, then 31 m in a frame to the
        # keeper's long kick coming down at halfway: no pass of his, nothing intercepted)
        jumped = (hop is not None and hop >= ISLAND_M and hop/max(dt, 1e-3) > MAX_BALL_MS) or _ball_jumped(F, k_rel, k_rec)
        if a['team'] == b['team']:
            if a['key'] == b['key']:
                continue
            if jumped:
                ev.append({'kind': 'continued', 't': t_rel, 't0': t_rel, 't1': t_rec, 'team': a['team'], 'actor': a['key'],
                           'receiver': b['key'], 'opponent': None, 'tier': 'ambiguous', 'facts': dict(facts, jumped=True)})
                continue
            if (seen >= .3 or dt <= 1.0) and (apart is None or apart >= PASS_APART_M):
                pb = F.at(b['key'], k_rec, .6)
                travelled = _dist(pa, pb)
                fa = None if pa is None else geo.depth(a['team'], pa[0])
                fb = None if pb is None else geo.depth(a['team'], pb[0])
                ev.append({'kind': 'pass', 't': t_rel, 't0': t_rel, 't1': t_rec, 'team': a['team'], 'actor': a['key'],
                           'receiver': b['key'], 'opponent': None, 'tier': tier,
                           'facts': dict(facts, metres=None if travelled is None else round(travelled, 1),
                                         forwardM=None if fa is None or fb is None else round(fb-fa, 1))})
            else:
                ev.append({'kind': 'continued', 't': t_rel, 't0': t_rel, 't1': t_rec, 'team': a['team'], 'actor': a['key'],
                           'receiver': b['key'], 'opponent': None, 'tier': 'ambiguous', 'facts': facts})
            continue
        # the ball changed teams
        rival = hold[k_rel][4] == b['key'] or (k_rec < len(hold) and hold[k_rec][4] == a['key'])
        close = (apart is not None and apart <= DUEL_M) or rival
        # a played ball that went past a team-mate of the passer (within his reach, at speed) before the other team took it
        past = [br for br in getattr(F, 'brushes', []) if t_rel-.05 <= br['t0'] <= t_rec and br['team'] == a['team']
                and br['key'] != a['key']]
        if jumped:
            kind, tier = 'change', 'ambiguous'
            facts['jumped'] = True
        elif close and dt <= 1.2:
            kind = 'challenge'
            tier = 'inferred' if seen >= .3 or dt <= .6 else 'ambiguous'
        elif leave is not None and leave >= PLAYED_MS and (apart is None or apart > DUEL_M) and seen >= .3:
            kind = 'interception'
            aimed = _aimed_at(F, k_rel, k_rec, a['key'], a['team'])
            if past:
                facts['ranPast'] = past[0]['key']        # the ball reached him and went on: a reception or the pass's pace
                aimed = past[0]['key']
            facts['aimedAt'] = aimed
        elif free_s >= LOOSE_S:
            kind = 'loose'
            ended_contested = any(hold[k][1] for k in range(max(a['k0'], k_rel-3), k_rel+1))
            opp_near = _nearest_other(F, k_rel, a['key'], a['team'])
            if ended_contested:
                facts['how'] = 'contested'
            elif (leave is None or leave < SLOW_LEAVE_MS) and (opp_near is None or opp_near > DUEL_M):
                facts['how'] = 'got_away'
            elif leave is not None and leave >= PLAYED_MS:
                facts['how'] = 'played'
            else:
                facts['how'] = 'unclear'
            facts['opponentNearM'] = None if opp_near is None else round(opp_near, 1)
        elif seen < .3:
            kind, tier = 'change', 'ambiguous'
        else:
            kind = 'won'
        if kind in ('won', 'loose', 'interception') and leave is not None and leave >= MISS_PLAYED_MS and not a.get('inferred'):
            # a ball played past a running team-mate behind them before the other team had it: the pass lost it, not the
            # team-mate who never had it (passing.behind)
            miss = _missed(F, a['key'], a['team'], k_rel, k_rec)
            if miss is not None:
                facts['missed'] = miss
        ev.append({'kind': kind, 't': t_rel if kind in ('interception', 'loose') else t_rec, 't0': t_rel, 't1': t_rec,
                   'team': b['team'], 'actor': b['key'], 'receiver': None, 'opponent': a['key'], 'tier': tier, 'facts': facts})
    for s in sp:
        c = _carry(F, geo, s)
        if c is not None:
            ev.append(c)
    shot = _shot(F, sp, geo, refine_strike(F, sp, geo, scoring, strike_t) if refine else strike_t, scoring)
    if shot is not None:
        shot['facts']['estimate'] = None if strike_t is None else round(float(strike_t), 2)
        ev.append(shot)
    ev.sort(key=lambda e: (e['t'], e['kind'] != 'carry'))
    return _contests(ev, sp)


def _ball_jumped(F, k0, k1):
    """Whether the seen ball moved ISLAND_M or more faster than MAX_BALL_MS between two of its consecutive sightings in
    frames k0..k1: the track went to another object, or the camera's fit moved."""
    prev = None
    for k in range(k0, k1+1):
        if not (F.ball_seen[k] and np.isfinite(F.ball[k, 0])):
            continue
        if prev is not None:
            d = math.hypot(float(F.ball[k, 0]-F.ball[prev, 0]), float(F.ball[k, 1]-F.ball[prev, 1]))
            if d >= ISLAND_M and d > MAX_BALL_MS*max(float(F.t[k]-F.t[prev]), 1e-3):
                return True
        prev = k
    return False


def _contests(ev, sp):
    """A change to the other team whose new spell lasted CONTEST_SPELL_S or less before the ball came back to the first
    team (or was struck by it) within CONTEST_BACK_S: a challenge that did not win the ball (kind 'contest', the
    challenger as actor), never a turnover; the change back is dropped with it."""
    spell_at = {(s['key'], round(s['t0'], 3)): s for s in sp}
    out, drop = [], set()
    for i, e in enumerate(ev):
        if i in drop:
            continue
        if e['kind'] in ('challenge', 'won', 'loose', 'interception', 'change'):
            mine = next((s for s in sp if s['key'] == e['actor'] and abs(s['t0']-e['t1']) < .02), None)
            held, back_s = CONTEST_SPELL_S, CONTEST_BACK_S
            j_mine = next((j for j, s in enumerate(sp) if s is mine), None)
            prev = sp[j_mine-1] if j_mine else None
            if prev is not None and prev.get('keeper') and prev['key'] == e.get('opponent') and mine is not None and \
                    mine['t0']-prev['t1'] <= KEEPER_NEAR_S:
                # a goalkeeper's ball, his again soon after: in his hands the ball is at his chest in the image, and an
                # opponent's feet beside him can be nearer it (or the track takes a spare ball by the post): no turnover
                # (Bosnia 30:29, Qatar's keeper holding the ball with a Bosnia forward jogging past); only at the keeper's
                # ball (straight after his spell): a long kick won 3 s later in midfield is won (PSG v Bayern 22:39)
                held, back_s = KEEPER_HELD_S, KEEPER_BACK_S
            if mine is not None and mine['t1']-mine['t0'] <= held:
                back = next((j for j in range(i+1, len(ev)) if ev[j]['kind'] not in ('carry',) and
                             ev[j]['t'] <= mine['t1']+back_s and
                             ((ev[j]['team'] == e['opponent_team'] if 'opponent_team' in e else ev[j]['team'] != e['team']))), None)
                if back is not None:
                    c = dict(e, kind='contest', tier='inferred' if e['tier'] != 'ambiguous' else 'ambiguous')
                    c['facts'] = dict(e['facts'], heldS=round(mine['t1']-mine['t0'], 2))
                    out.append(c)
                    if ev[back]['kind'] in ('challenge', 'won', 'loose', 'interception', 'change'):
                        drop.add(back)
                    continue
        out.append(e)
    del spell_at
    return out


def _carry(F, geo, s):
    """A spell in which the holder moved CARRY_M or more: where from and to, how far towards goal, the defenders he went
    past and the nearest pressure on him."""
    p0, p1 = F.at(s['key'], s['k0'], .6), F.at(s['key'], s['k1'], .6)
    if p0 is None or p1 is None:
        dur = float(F.t[s['k1']]-F.t[s['k0']])
        if dur < KEPT_UNPLACED_S:
            return None
        # held on the frames (ball at the feet in the image) where the pitch was not placed: how long, not how far
        return {'kind': 'carry', 't': float(F.t[s['k0']]), 't0': float(F.t[s['k0']]), 't1': float(F.t[s['k1']]), 'team': s['team'],
                'actor': s['key'], 'receiver': None, 'opponent': None, 'tier': 'inferred',
                'facts': {'metres': None, 'forwardM': None, 'seconds': round(dur, 2), 'passed': [], 'pressureM': None,
                          'unplaced': True}}
    moved = _dist(p0, p1)
    if moved < CARRY_M:
        return None
    dur = float(F.t[s['k1']]-F.t[s['k0']])
    if moved > HUMAN_MAX_MS*max(dur, .3):
        # faster than a player runs: the track jumped on these frames, so how far is not trusted (how long is)
        if dur < KEPT_UNPLACED_S:
            return None
        return {'kind': 'carry', 't': float(F.t[s['k0']]), 't0': float(F.t[s['k0']]), 't1': float(F.t[s['k1']]), 'team': s['team'],
                'actor': s['key'], 'receiver': None, 'opponent': None, 'tier': 'inferred',
                'facts': {'metres': None, 'forwardM': None, 'seconds': round(dur, 2), 'passed': [], 'pressureM': None,
                          'unplaced': True, 'unsteady': True}}
    team = s['team']
    d0, d1 = geo.depth(team, p0[0]), geo.depth(team, p1[0])
    passed, pressure = [], None
    for q in F.people[s['k0']] if d1-d0 >= BEAT_PROGRESS_M else []:
        if q['team'] == team or q['role'] == 'GOALKEEPER' or q['x'] is None:
            continue
        a1 = F.at(q['key'], s['k1'], .6)
        if a1 is None:
            continue
        ahead0 = geo.depth(team, q['x'])-d0
        lane = abs(q['y']-p0[1])
        # goal-side of him and in his way at the start, behind him at the end, and he (not the defender running away
        # from goal) made most of the difference
        if ahead0 > .5 and lane <= BEAT_LANE_M+abs(p1[1]-p0[1]) and geo.depth(team, a1[0]) < d1-BEATEN_M \
                and d1-d0 >= abs(geo.depth(team, a1[0])-geo.depth(team, q['x'])):
            passed.append(q['key'])
    pressed_s = 0.0               # how long an opponent was tight on him (KEPT_PRESS_M), frame by frame
    for k in range(s['k0'], s['k1']+1):
        d = _nearest_other(F, k, s['key'], team)
        if d is not None and (pressure is None or d < pressure):
            pressure = d
        if d is not None and d <= KEPT_PRESS_M and k < s['k1']:
            pressed_s += float(F.t[k+1]-F.t[k])
    return {'kind': 'carry', 't': float(F.t[s['k0']]), 't0': float(F.t[s['k0']]), 't1': float(F.t[s['k1']]), 'team': team,
            'actor': s['key'], 'receiver': None, 'opponent': None,
            'tier': 'observed' if s['frames']/max(1, s['k1']-s['k0']+1) >= OBSERVED_SHARE else 'inferred',
            'facts': {'metres': round(moved, 1), 'forwardM': round(d1-d0, 1), 'seconds': round(dur, 2),
                      'speedMs': round(moved/max(dur, .2), 1), 'passed': passed,
                      'pressureM': None if pressure is None else round(pressure, 1), 'pressedS': round(pressed_s, 2),
                      'from': [round(p0[0], 1), round(p0[1], 1)], 'to': [round(p1[0], 1), round(p1[1], 1)],
                      'fromThird': geo.third(team, p0[0]), 'toGoalM': round(geo.to_goal(team, p1), 1)}}


def refine_strike(F, sp, geo, scoring, hint):
    """The strike read again on the frames: the first time after one of the scoring team's spells (within SHOT_HOLD_S of
    its end, STRIKE_WITHIN_M of the goal) that the ball moved STRIKE_MS or faster towards the goal it attacks, from
    STRIKE_LOOK_S before the 5 Hz estimate `hint` to just after it; `hint` when none is found. A spell of the scoring
    team after which the ball was out of sight counts from its last two frames too: the ball seen leaving the player
    at its very end (PSG v Bayern 77:13: a cut-back met first time in a crowded box, the ball hidden from the moment it
    left the scorer; the 5 Hz estimate 0.1 s before his touch, so the strike had no striker)."""
    if hint is None or scoring is None:
        return hint
    lo, hi = hint-STRIKE_LOOK_S, hint+.6
    ends = sorted(s['t1'] for s in sp if lo-SHOT_HOLD_S <= s['t1'] <= hi)
    hidden_after = {s['k1'] for s in sp if s['team'] == scoring and lo-SHOT_HOLD_S <= s['t1'] <= hi and s['k1'] > s['k0']
                    and not any(F.ball_seen[q] for q in range(s['k1']+1, min(len(F.t), s['k1']+4)))}
    goal = geo.goal(scoring)
    for k in range(F.frame_at(lo), min(len(F.t)-1, F.frame_at(hi)+1)):
        j = k+1
        if not (np.isfinite(F.ball[k, 0]) and np.isfinite(F.ball[j, 0])):
            continue
        dt = float(F.t[j]-F.t[k])
        if dt <= 0 or dt > .3 or math.hypot(F.ball[k, 0]-goal[0], F.ball[k, 1]-goal[1]) > STRIKE_WITHIN_M:
            continue
        v = (geo.depth(scoring, F.ball[j, 0])-geo.depth(scoring, F.ball[k, 0]))/dt
        if not (STRIKE_MS <= v <= MAX_BALL_MS and (any(0 <= float(F.t[k])-e <= SHOT_HOLD_S for e in ends) or j in hidden_after)):
            continue
        # heading at the goal: a cross moves towards the goal line too (the amateur-style test of a cross from the wing
        # read as the strike 1.2 s before the ball went in off a defender)
        y = _mouth_y(geo, scoring, F.ball[k], ((F.ball[j, 0]-F.ball[k, 0])/dt, (F.ball[j, 1]-F.ball[k, 1])/dt))
        if y is not None and abs(y-geo.W/2) > MOUTH_HALF_M+STRIKE_WIDE_M:
            continue
        return float(F.t[k])
    return hint


def _shot(F, sp, geo, strike_t, scoring):
    """The strike: the scoring team's last spell ending within SHOT_HOLD_S of it is the shooter's (observed when the ball
    was seen leaving him); else the strike alone."""
    if strike_t is None or scoring is None:
        return None
    last = None
    for s in sp:
        if s['t1'] <= strike_t+.1 and strike_t-s['t1'] <= SHOT_HOLD_S:
            last = s
    actor, tier, contested, challenger = None, 'ambiguous', False, None
    k_strike = F.frame_at(strike_t)
    if last is not None and last['team'] == scoring:
        actor = last['key']
        k_seen = max(last['k1'], k_strike)       # the ball seen leaving him (after the strike when it was out of sight)
        seen = any(F.ball_seen[k] for k in range(k_seen, min(len(F.t), k_seen+4)))
        tier = 'observed' if seen else 'inferred'
        if last.get('redirect'):
            # read from the ball's turn into the goal (redirect_spells): never seen as a spell of his
            tier = 'inferred'
            if last['redirect'].get('challenger') is not None:
                contested, challenger = True, last['redirect']['challenger']
    elif last is not None:
        # a defender at the ball just before it: struck by the attacker challenging him (who touched it last is not
        # visible), or off the defender
        k = last['k1']
        rival = None
        for kk in range(last['k0'], last['k1']+1):
            r = _rival_of(F, kk, last['key'], scoring)
            if r is not None:
                rival = r
        if rival is None:
            # an attacker within reach of it as the defender's spell ended (REACH_H): his strike from beside the defender
            rival = _reach_rival(F, last, scoring)
        if rival is not None:
            actor, tier, contested, challenger = rival, 'inferred', True, last['key']
        else:
            challenger = last['key']
    # where he struck it from: his position at the strike (he may have run on with the ball out of sight)
    pos = (F.at(actor, k_strike, .3) or F.at(actor, last['k1'], .6)) if actor is not None else None
    # first time: no spell of his own longer than one touch before the strike (the ball came to him and he hit it)
    first = None
    if actor is not None:
        own = [s for s in sp if s['key'] == actor and strike_t-FIRST_LOOK_S <= s['t1'] <= strike_t+.1]
        first = not own or (len(own) == 1 and own[0] is last and (last.get('inferred') or last['t1']-last['t0'] <= FIRST_TIME_S))
    lateral = None if pos is None else round(abs(pos[1]-geo.W/2), 1)
    return {'kind': 'shot', 't': float(strike_t), 't0': float(strike_t), 't1': float(strike_t), 'team': scoring, 'actor': actor,
            'receiver': None, 'opponent': challenger, 'tier': tier,
            'facts': {'fromGoalM': None if pos is None else round(geo.to_goal(scoring, pos), 1), 'contested': contested,
                      'lastTouchUnclear': last is not None and last['team'] != scoring, 'firstTime': first,
                      'lateralM': lateral, 'redirect': bool(last is not None and last.get('redirect')),
                      'depthM': None if pos is None else round(geo.depth(scoring, pos[0]), 1)}}


def _rival_of(F, k, key, team, reach=KEEP_H):
    """A player of `team` within `reach` (heights) of the ball at frame k while `key` had it, or None."""
    if not F.ball_seen[k]:
        return None
    best = None
    for p in F.people[k]:
        if p['team'] != team or p['key'] == key:
            continue
        dn = _distance_of(F, k, p['key'])
        if dn is not None and dn <= reach and (best is None or dn < best[0]):
            best = (dn, p['key'])
    return best[1] if best else None


def _reach_rival(F, s, team):
    """The player of `team` nearest the ball within REACH_H in the last STRIKE_REACH_FRAMES frames of spell s (another
    team's), or None."""
    best = None
    for k in range(max(s['k0'], s['k1']-STRIKE_REACH_FRAMES+1), s['k1']+1):
        r = _rival_of(F, k, s['key'], team, REACH_H)
        if r is not None:
            dn = _distance_of(F, k, r)
            if best is None or dn < best[0]:
                best = (dn, r)
    return best[1] if best else None


# ======================================================================================== when the ball went in
NEAR_GOAL_M = 7.0           # the struck ball this close to the goal line (either side) ...
NEAR_GOAL_S = 2.5           # ... this soon after the strike (or out of sight)
FAST_AFTER_S = 1.5          # the fast ball this soon after the scoring team's last spell: its strike
IN_NET_S = 2.0              # nobody had the ball for this long after it: it was in the goal (not saved, not played on)
STRIKE_GAP_S = .2           # the ball unseen this long between the shooter's last frame with it and its first fast frame:
                            # the strike is placed in the gap (_strike_in_gap), not at the last frame it was seen
GAP_FIT_S = .4              # ... from the shooter's track only when it fits the ball's flight this well (else someone
                            # else may have struck it out of sight: from where the ball was last seen)
FROM_CHECK_M = 3.0          # a flight first seen this far or farther from a place: whether it came from there is read from
FROM_COS = .5               # ... its heading: within 60 degrees of the line from the place (a lofted ball's image on the
                            # pitch bends its path; one heading back towards the place did not come from it)
CORNER_SPOT_M = 2.0         # a dead ball this close to a corner flag: a corner kick


def _flew_from(F, k, p):
    """Whether the ball seen flying at frame k can have come from the point p in one flight: its heading there (to its
    next sighting, .4 s or less later) within FROM_COS of the line from p. True when it is nearer p than FROM_CHECK_M
    or its heading is not read."""
    if p is None or not np.all(np.isfinite(np.asarray(p, float))) or not np.isfinite(F.ball[k, 0]):
        return True
    dx, dy = float(F.ball[k, 0]-p[0]), float(F.ball[k, 1]-p[1])
    n = math.hypot(dx, dy)
    if n < FROM_CHECK_M:
        return True
    for j in range(k+1, min(len(F.t), k+8)):
        if not (F.ball_seen[j] and np.isfinite(F.ball[j, 0])):
            continue
        dt = float(F.t[j]-F.t[k])
        vx, vy = float(F.ball[j, 0]-F.ball[k, 0]), float(F.ball[j, 1]-F.ball[k, 1])
        m = math.hypot(vx, vy)
        if dt <= 0 or dt > .4 or m < 1e-6:
            return True
        return (dx*vx+dy*vy)/(n*m) >= FROM_COS
    return True


def _kick_through_noise(F, k_last, spot, t_end):
    """The kick of a dead ball last seen still at `spot` (frame k_last) when what was seen after it was not the ball (a
    boot or a head in a crowded box while the ball waited at the corner flag out of sight): the first flight seen after
    k_last and before t_end (two sightings .4 s or less apart and a metre or more, PLAYED_MS to MAX_BALL_MS, the smoothed
    speed PLAYED_MS or more too), nothing seen moving that fast
    before it, that cannot have come from where the ball was seen just before it (_flew_from) but can have come from the
    spot, in the time since k_last: the kick at the time the flight needed from the spot. None otherwise (the sightings
    before it were the ball: a short pass, a ball received; or the first sighting was the flight itself)."""
    ks = [k for k in range(k_last+1, len(F.t)) if F.t[k] <= t_end and F.ball_seen[k] and np.isfinite(F.ball[k, 0])]
    for i in range(1, len(ks)):
        a, b = ks[i-1], ks[i]
        dt = float(F.t[b]-F.t[a])
        if dt <= 0 or dt > .4:
            continue
        v = _dist(F.ball[b], F.ball[a])/dt
        # a flight, not a sighting's jitter: the smoothed speed too, and a metre or more covered
        if not (PLAYED_MS <= v <= MAX_BALL_MS and _dist(F.ball[b], F.ball[a]) >= 1.0 and
                (not np.isfinite(F.ball_ms[a]) or F.ball_ms[a] >= PLAYED_MS)):
            continue
        if i < 2 or _dist(F.ball[a], spot) < FROM_CHECK_M:
            return None
        if _flew_from(F, a, F.ball[ks[i-2]]) or not _flew_from(F, a, spot):
            return None
        t_kick = float(F.t[a])-_dist(F.ball[a], spot)/v
        if t_kick < float(F.t[k_last])-1.0:
            return None
        return max(float(F.t[k_last]), t_kick)
    return None


def _strike_in_gap(F, s, k_fast, t_last):
    """The strike when the ball was not seen between the shooter's last frame with it (t_last, spell s) and the first
    frame it was seen flying (k_fast): the frame at which the time the ball needed, at the speed it was then seen, from
    where the shooter was to where it was seen matches (he may have run on with it out of sight); from where the ball was
    last seen when the shooter is not placed."""
    spd = F.ball_ms[k_fast]
    if not (np.isfinite(spd) and STRIKE_MS <= spd <= MAX_BALL_MS):
        return t_last
    bf = F.ball[k_fast]
    t_fast = float(F.t[k_fast])
    best = None
    for k in range(s['k1'], k_fast):
        p = F.at(s['key'], k, .2)
        if p is None:
            continue
        err = abs(t_fast-math.hypot(bf[0]-p[0], bf[1]-p[1])/spd-float(F.t[k]))
        if best is None or err < best[0]:
            best = (err, float(F.t[k]))
    if best is not None and best[0] <= GAP_FIT_S:
        return best[1]
    b0 = F.ball[s['k1']]
    if np.isfinite(b0[0]):
        return min(t_fast, max(t_last, t_fast-math.hypot(bf[0]-b0[0], bf[1]-b0[1])/spd))
    return t_last


def goal_timing(F, sp, geo, team, t_from, t_to, t_goal=None):
    """The strike of the goal `team` scored, read on the frames, between t_from and t_to (see the module doc): the end
    of one of the scoring team's spells followed within FAST_AFTER_S by the ball moving STRIKE_MS or faster towards the
    goal it attacks (from STRIKE_WITHIN_M or closer), the ball then near the goal line (NEAR_GOAL_M) within NEAR_GOAL_S
    or out of sight, and nobody at the ball for IN_NET_S after it (a save or a ball played on is someone's spell), nor
    for PLAYED_ON_FRAMES or more in the field before a second before the goal's time t_goal (when given: the ball came
    back into play). The last such strike; None when the frames do not show one. The match state's time stays the
    goal's identity."""
    g = geo.goal(team)
    n = len(F.t)
    best = None
    for i, s in enumerate(sp):
        if not (t_from <= s['t1'] <= t_to):
            continue
        # the scoring team's spell, or a defender's brief contest of it (the attacker struck it out of the challenge),
        # or a defender's spell an attacker was within reach of at its end (REACH_H)
        contest = s['team'] != team and s['t1']-s['t0'] <= CONTEST_SPELL_S and i > 0 and sp[i-1]['team'] == team \
            and s['t0']-sp[i-1]['t1'] <= CONTEST_BACK_S
        if s['team'] != team and not contest and _reach_rival(F, s, team) is None:
            continue
        k_fast = None
        for k in range(s['k1']+1, n):          # after it left him (at his feet it moves as fast as he runs)
            if F.t[k]-s['t1'] > FAST_AFTER_S:
                break
            if not np.isfinite(F.ball[k, 0]) or math.hypot(F.ball[k, 0]-g[0], F.ball[k, 1]-g[1]) > STRIKE_WITHIN_M+5:
                continue
            fast = np.isfinite(F.ball_ms[k]) and STRIKE_MS <= F.ball_ms[k] <= MAX_BALL_MS
            for j in range(k+1, min(n, k+5)):
                if np.isfinite(F.ball[j, 0]):
                    dt = float(F.t[j]-F.t[k])
                    v = (geo.depth(team, F.ball[j, 0])-geo.depth(team, F.ball[k, 0]))/dt if dt > 0 else 0.0
                    fast = fast and v > 0 or (STRIKE_MS <= v <= MAX_BALL_MS and dt <= .4)
                    break
            if fast:
                k_fast = k
                break
        if k_fast is None:
            continue
        # struck out of sight, the ball flies on from where it was struck: one seen heading back towards where the spell
        # ended came from somewhere else (PSG v Bayern 32:35: a corner crossing the box was read as struck 1.2 s before
        # from false sightings of the ball at a player's feet in the six-yard box, while it waited at the corner flag)
        if not _flew_from(F, k_fast, F.ball[s['k1']]):
            continue
        near, out_of_sight = False, True
        for k in range(k_fast, n):
            if F.t[k]-F.t[k_fast] > NEAR_GOAL_S:
                break
            if np.isfinite(F.ball[k, 0]):
                out_of_sight = False
                if abs(F.ball[k, 0]-g[0]) <= NEAR_GOAL_M or geo.depth(team, F.ball[k, 0]) >= geo.L:
                    near = True
                    break
        if not (near or out_of_sight):
            continue
        t_strike = float(F.t[s['k1']])
        if F.t[k_fast]-t_strike > STRIKE_GAP_S:
            t_strike = _strike_in_gap(F, s, k_fast, t_strike)
        nxt = next((o for o in sp if o['t0'] > t_strike+.05 and o is not s), None)
        if nxt is not None and nxt['t0']-t_strike < IN_NET_S:
            continue
        if t_goal is not None and any(o['t0'] > t_strike+.05 and o['t0'] < t_goal-1.0 and o['frames'] >= PLAYED_ON_FRAMES and
                                      _in_field(F, geo, team, o) for o in sp):
            # played again in the field well before the goal (Bosnia 98:56: a defender's block went towards his goal,
            # 8 s of scramble in the six-yard box followed before the goal)
            continue
        best = t_strike
    return best


def _heading(F, ks):
    """The ball's velocity (m/s) from the first to the last of seen frames ks; None with fewer than two."""
    if len(ks) < 2:
        return None
    dt = float(F.t[ks[-1]]-F.t[ks[0]])
    if dt <= 0:
        return None
    return (float(F.ball[ks[-1], 0]-F.ball[ks[0], 0])/dt, float(F.ball[ks[-1], 1]-F.ball[ks[0], 1])/dt)


def _mouth_y(geo, team, p, v):
    """Where across the pitch the ball at p moving with velocity v reaches the goal line `team` attacks (y, m), or None
    when it is not moving towards that line."""
    gx = geo.goal(team)[0]
    if v[0] == 0 or (gx-p[0])/v[0] <= 0:
        return None
    return p[1]+v[1]*(gx-p[0])/v[0]


def redirect_spells(F, sp, geo, team, t_from, t_to):
    """The spells with a finish read from the ball's turn (see REDIRECT_DEG): after one of `team`'s spells and before
    anyone else's, the ball heading wide of the goal mouth (a cross, a cut-back) turned REDIRECT_DEG or more into it,
    REDIRECT_WITHIN_M or closer to the goal: the team's player nearest the turn (REDIRECT_REACH_M, not the passer)
    touched it there, out of sight or not held long enough to be a spell. Added as a spell of one frame at the turn,
    {'inferred': True, 'redirect': {'turnDeg', 'challenger', 'reachM'}}; the last such turn only."""
    gx, gy = geo.goal(team)
    found = None
    for i, s in enumerate(sp):
        if s['team'] != team or not (t_from <= s['t1'] <= t_to):
            continue
        k_end = sp[i+1]['k0'] if i+1 < len(sp) else len(F.t)
        seen = [k for k in range(s['k1']+1, min(k_end, len(F.t))) if F.ball_seen[k] and np.isfinite(F.ball[k, 0])
                and F.t[k]-s['t1'] <= 3.0]
        best = None
        for a, b in zip(seen, seen[1:]):
            before = [k for k in seen if F.t[a]-REDIRECT_LOOK_S <= F.t[k] <= F.t[a]]
            after = [k for k in seen if F.t[b] <= F.t[k] <= F.t[b]+REDIRECT_LOOK_S]
            v0, v1 = _heading(F, before), _heading(F, after)
            if v0 is None or v1 is None:
                continue
            s0, s1 = math.hypot(*v0), math.hypot(*v1)
            if not (REDIRECT_MS <= s0 <= MAX_BALL_MS and REDIRECT_MS <= s1 <= MAX_BALL_MS):
                continue
            turn = math.degrees(math.acos(max(-1.0, min(1.0, (v0[0]*v1[0]+v0[1]*v1[1])/(s0*s1)))))
            if turn < REDIRECT_DEG:
                continue
            pa, pb = F.ball[a], F.ball[b]
            # the turn: where the line in meets the line out (between the two sightings when they are near parallel)
            det = v0[0]*(-v1[1])-v0[1]*(-v1[0])
            if abs(det) > 1e-6:
                u = ((pb[0]-pa[0])*(-v1[1])-(pb[1]-pa[1])*(-v1[0]))/det
                turn_at = (float(pa[0]+v0[0]*u), float(pa[1]+v0[1]*u))
                if math.hypot(turn_at[0]-pa[0], turn_at[1]-pa[1]) > math.hypot(pb[0]-pa[0], pb[1]-pa[1])+1.0:
                    turn_at = (float(pa[0]+pb[0])/2, float(pa[1]+pb[1])/2)
            else:
                turn_at = (float(pa[0]+pb[0])/2, float(pa[1]+pb[1])/2)
            if math.hypot(turn_at[0]-gx, turn_at[1]-gy) > REDIRECT_WITHIN_M:
                continue
            y_in, y_out = _mouth_y(geo, team, turn_at, v0), _mouth_y(geo, team, turn_at, v1)
            if (y_in is not None and abs(y_in-gy) <= MOUTH_HALF_M) or y_out is None or abs(y_out-gy) > MOUTH_HALF_M:
                continue                     # a shot already on target (a deflection keeps its shooter), or not into it
            if best is None or turn > best[0]:
                # when the ball reached the turn, at the speed it came in
                t_turn = min(float(F.t[b]), float(F.t[a])+math.hypot(turn_at[0]-pa[0], turn_at[1]-pa[1])/max(s0, 1e-3))
                best = (turn, turn_at, t_turn)
        if best is None:
            continue
        turn, turn_at, t_turn = best
        k_turn = F.frame_at(t_turn)
        mates, rivals = [], []
        for p in F.people[k_turn]:
            if p['key'] == s['key'] or p['team'] not in ('A', 'B'):
                continue
            q = F.at(p['key'], k_turn, .3)
            if q is None:
                continue
            dm = math.hypot(q[0]-turn_at[0], q[1]-turn_at[1])
            if dm <= REDIRECT_REACH_M:
                (mates if p['team'] == team else rivals).append((dm, p['key']))
        if not mates:
            continue
        dm, key = min(mates)
        found = {'key': key, 'team': team, 'k0': k_turn, 'k1': k_turn, 't0': float(F.t[k_turn]), 't1': float(F.t[k_turn]),
                 'frames': 1, 'contested': int(bool(rivals)), 'inferred': True,
                 'redirect': {'turnDeg': round(turn, 0), 'reachM': round(dm, 1), 'passer': s['key'],
                              'challenger': min(rivals)[1] if rivals else None}}
    if found is None:
        return sp
    out = [s for s in sp if not (s['k0'] <= found['k0'] <= s['k1'])]+[found]
    out.sort(key=lambda s: (s['k0'], s['k1']))
    return out


def _in_field(F, geo, team, s):
    """Whether the ball was in the field of play (short of the goal line `team` attacks) during spell s."""
    xs = [F.ball[k, 0] for k in range(s['k0'], s['k1']+1) if np.isfinite(F.ball[k, 0])]
    return bool(xs) and geo.depth(team, float(np.median(xs))) < geo.L-.5


# ======================================================================================== the sequence
TURNOVERS = ('interception', 'challenge', 'loose', 'won', 'change')
AT_STRIKE_S = .1            # a ball the conceding team 'won' that reached them this close to the strike or after it
DECISIVE_S = 5.0            # a pass to the shooter this soon before the strike set the chance up
EXPOSED_M = 20.0            # at the turnover, no defender goal-side of the ball within this: exposed
SHOT_CLOSE_M = 3.0          # the shooter with no defender this close was not closed down
STRIKE_AROUND_S = .12       # ... at the strike: a defender not tracked on the strike's own frame at the nearest frame this
                            # close to it (his track missing on that one frame left the shooter 'not closed down' with a
                            # defender 1.9 m from him: PSG v Bayern 79:38)
PROGRESSIVE_M = 8.0         # a pass or a carry this far towards goal moved the attack on
TIER_WORDS = {'observed': 'observed (the ball and the players seen through the action)',
              'inferred': 'strongly inferred (seen before and after, not all the way)',
              'ambiguous': 'ambiguous (only the outcome is known)'}
PHASE_LABELS = {'initial': 'Before the chance', 'creation': 'How the chance started', 'development': 'How the attack developed',
                'decisive': 'The decisive action', 'finish': 'The finish'}
MOMENT_GAP_S = 2.0          # key moments at least this far apart
COUNTER_NEAR_S = 1.5        # a counter's regain (goals.py, 5 Hz) and the frames' turnover this close are one
PRESS_ON_M = 3.0            # a counter's start: a player of the other team this close to the one who lost the ball: tight ...
PRESS_CLOSING_M = 4.0       # ... or one who closed this much in the PRESS_LOOK_S before the loss ...
PRESS_NEAR_M = 6.0          # ... ending this close: closing in
PRESS_LOOK_S = 2.0
RECEIVED_S = 1.0            # on the ball this long or less before losing it: lost as it arrived
HIGH_LINE_M = 35.0          # the losing team's deepest outfield player this far or more from its own goal: pushed up (a
                            # full-size pitch's metres, scaled by counter.scale)
FEW_BEHIND = 5              # this many or fewer of the losing team's outfield players goal-side of the ball ...
BEHIND_SEEN = 8             # ... of this many in view or more: few behind the ball (goals.FEW_GOAL_SIDE, GOAL_SIDE_SEEN)
MOMENT_GAP_FINISH_S = .6    # ... the finish at least this far from the moment before it (a quick goal keeps its finish; Bosnia
                            # 39:01, a cut-back and the finish 0.7 s apart, both moments)
TRANSITION_S = 1.5          # a counter's transition (_transition): a run off the ball that began this soon after the regain
TRANSITION_GAIN_M = 6.0     # ... gaining this much towards goal ...
TRANSITION_MS = 3.5         # ... at this speed or faster, start to end ...
TRANSITION_MIN_S = 1.5      # ... over this long at least (up to TRANSITION_MAX_S) ...
TRANSITION_MAX_S = 4.5
TRANSITION_PASS_S = 6.0     # ... found by the counter's first pass this soon after the regain: the outlet
TRANSITION_COUNT_S = 5.0    # outfield players gaining TRANSITION_COUNT_M or more this soon after the regain: broke forward
TRANSITION_COUNT_M = 8.0
SAME_PLAYER_M = 2.5         # two tracks this close at both ends of the count: one player
WON_HOW = {'challenge_won': ' in a challenge', 'interception_won': ' with an interception', 'loose_won': ' by getting to a loose ball first',
           'ball_won': ''}
PLURAL = {'a run off the ball': 'runs off the ball', 'a forward pass': 'forward passes', 'a run with the ball': 'runs with the ball',
          'the ball kept': 'the ball kept', 'a run and a pass into it': 'runs and passes into them',
          'a line-breaking pass': 'line-breaking passes'}
CLAUSE = {'pass_not_received': 'a pass not kept', 'pass_intercepted': 'an intercepted pass', 'ball_given_away': 'a ball played to the opponent',
          'interception_won': 'an interception', 'challenge_won': 'a ball won in a challenge', 'challenge_lost': 'a lost challenge',
          'loose_won': 'a loose ball won', 'ball_got_away': 'a touch that got away', 'loose_lost': 'a loose ball',
          'ball_won': 'a ball won', 'possession_lost': 'a lost ball', 'pass_forward': 'a forward pass',
          'pass_decisive': 'the pass that set up the shot', 'carry_forward': 'a run with the ball', 'kept_under_pressure':
          'the ball kept under pressure', 'kept_ball': 'the ball kept at the feet until the shot', 'run': 'a run off the ball',
          'no_goal_side': 'nobody goal-side of the ball carrier', 'beaten_no_cover': 'a defender beaten with no cover',
          'carrier_not_pressed': 'the ball carrier not pressed', 'penalty_won': 'a penalty won',
          'set_piece': 'a set piece', 'throw_in': 'a throw-in', 'combination': 'a run and a pass into it', 'move': 'a run off the ball',
          'line_pass': 'a line-breaking pass', 'run_not_tracked': 'a run not tracked', 'stepped_out': 'a defender stepping out',
          'no_cover': 'no cover behind the line', 'transition': 'a quick run in transition', 'cross': 'a cross into the box',
          'cross_goal': 'a cross into the box', 'scramble': 'the ball kept alive in the box'}
MIN_MOMENT_VALUE = .45      # a moment below this value is not paused on
TIER_W = {'observed': 1.0, 'inferred': .85, 'ambiguous': .4}
PHASE_W = {'creation': 1.0, 'decisive': 1.0, 'development': .8, 'finish': .7, 'initial': .4}
CATEGORY_POLARITY = {'TECHNICAL_EXECUTION_ERROR': 'negative', 'TACTICAL_DECISION_ERROR': 'negative',
                     'TACTICAL_ORGANIZATION_ERROR': 'negative', 'MIXED': 'negative', 'SUCCESSFUL_TECHNICAL_ACTION': 'positive',
                     'SUCCESSFUL_TACTICAL_ACTION': 'positive', 'UNDETERMINED': 'neutral'}
# coaching pointers of the sequence's own kinds, per band (goal_review.POINTERS has the action layer's)
POINTERS = {
    'protect': {'development': 'Use your body to keep the ball away from the defender.',
                'intermediate': 'Shield the ball under pressure until the forward pass is on.',
                'advanced': 'Hold the ball under pressure to draw the press, then release forward as the lane opens.'},
    'carry': {'development': 'If there is space in front of you, run with the ball!',
              'intermediate': 'Attack open space with the ball and commit the defender before you release.',
              'advanced': 'Carry into the space to commit defenders and unbalance the block before the final action.'},
    'run': {'development': 'When a team-mate has the ball, run into the free space.',
            'intermediate': 'Make the run into space as the ball is won: give the carrier an option ahead.',
            'advanced': 'Time the runs off the ball to stretch the line and open the lane for the carrier.'},
    'set_piece': {'development': 'Practise free kicks and corners: a dead ball near the goal is a real chance.',
                  'intermediate': 'Rehearse set pieces: the taker\'s routine, and team-mates ready for the rebound.',
                  'advanced': 'Vary set-piece routines (a direct strike, a dummy run, a short pass) by the wall and the keeper.'},
    'corner': {'development': 'Practise corners: a ball delivered into the box is a real chance.',
               'intermediate': 'Rehearse corner routines: where the delivery goes and who attacks it.',
               'advanced': 'Vary the corner delivery (near post, far post, short) and the runs that attack it.'},
    'cross': {'development': 'Get the ball into the box from wide: crosses and balls pulled back make goals.',
              'intermediate': 'From wide, deliver into the space between the keeper and the defenders, or pull it back from the goal line.',
              'advanced': 'Wide delivery: attack the zone between the six-yard box and the penalty spot; vary early crosses and cut-backs by the line.'},
    'box_presence': {'development': 'Follow the ball into the box: loose balls near the goal make goals.',
                     'intermediate': 'Attack the box with numbers and react first to loose balls in front of goal.',
                     'advanced': 'Box occupation: arrive between the posts in numbers, timed for second balls and cut-backs.'},
    'finish': {'development': 'Shoot when you get the chance!',
               'intermediate': 'Stay composed and strike early when a defender is closing.',
               'advanced': 'Finish early under pressure: pick the corner before the defender recovers.'},
    'recover': {'development': 'When we lose the ball, run back between the ball and our goal.',
                'intermediate': 'On losing the ball, the nearest players recover goal-side first, then press.',
                'advanced': 'Rest defence: keep players goal-side of the ball so a turnover never leaves a free run at goal.'},
    'cover': {'development': 'When a team-mate goes to the ball, stand behind them to help.',
              'intermediate': 'One player pressures the ball, the next covers behind on the inside.',
              'advanced': 'Pressure and cover: the second defender sets the cover angle so a beaten first defender is not decisive.'},
    'press_carrier': {'development': 'Go towards the player with the ball and slow them down.',
                      'intermediate': 'The nearest defender steps out to delay the ball carrier while team-mates recover.',
                      'advanced': 'Engage the carrier early on the outside, show them away from goal, with cover inside.'},
    'close_shooter': {'development': 'Get close to the shooter and block the shot.',
                      'intermediate': 'Close the shooter down early and block the line to goal.',
                      'advanced': 'Close down the shooting lane early; the block is set before the strike.'},
    'rest_defence': {'development': 'Leave some players at the back when we attack.',
                     'intermediate': 'Keep two players behind the ball while attacking, one of them central.',
                     'advanced': 'Rest-defence structure: numbers and positions behind the ball sized to their counter threat.'},
    # Goal Analysis V4 (attack_moves.py): runs, passes into them, and the defending of them
    'run_pass': {'development': 'Run into the open space, and pass to where your team-mate is running.',
                 'intermediate': 'Time the run with the pass: go as the passer is ready to play, and pass into the space ahead of the runner.',
                 'advanced': 'Synchronise release and movement: play the ball as the runner attacks the gap, into the space before the cover gets across.'},
    'through_ball': {'development': 'Pass into the space in front of a team-mate who is running.',
                     'intermediate': "Play the ball into the runner's path, not to their feet, as they go beyond the last defender.",
                     'advanced': 'Through-ball timing: release as the runner starts the move, into the space behind the line.'},
    'third_man': {'development': 'After you pass, keep moving: the next pass can come to you.',
                  'intermediate': 'A quick pass to a team-mate who can find the runner going beyond opens the defence.',
                  'advanced': 'Use the third player: the pass to the link player opens the lane to a runner the defence is not watching.'},
    'overlap': {'development': 'Run around your team-mate who has the ball, so they can pass to you.',
                'intermediate': 'Overlap or underlap the ball carrier to give a forward option and pull the defender.',
                'advanced': 'Time the overlap so the carrier commits the defender first; the pass goes as the runner passes the carrier.'},
    'support_run': {'development': 'Move into space near your team-mate so they can pass to you.',
                    'intermediate': 'Offer a clear passing angle: move to where no defender stands between you and the ball.',
                    'advanced': 'Support angles: keep a lane open to the carrier, at a distance the pass can be played quickly.'},
    'transition_outlet': {'development': 'When we win the ball, run forward into space straight away, so we can pass to you!',
                          'intermediate': 'When the ball is won, break forward at once: the first run gives the ball carrier a '
                                          'forward pass before the defence gets back.',
                          'advanced': "On the regain, the first runs go forward immediately, wide and in behind, so the "
                                      "first pass can go forward before the opponents' rest defence sets."},
    'transition_run': {'development': 'When we win the ball, run forward straight away!',
                       'intermediate': 'Attack the space quickly when the ball is won, before the defence gets back.',
                       'advanced': 'First runs on the turnover: attack the space behind before the opponents set their rest defence.'},
    'drew_run': {'development': 'Running can make space for your team-mates too.',
                 'intermediate': 'Movement off the ball can pull a defender away and open space for a team-mate.',
                 'advanced': 'Use runs that pull defenders out of position to open the lane for a team-mate.'},
    'track_runner': {'development': 'Stay close to the player you are marking when they run.',
                     'intermediate': 'Go with the run: stay goal-side, or pass the runner on to a team-mate behind.',
                     'advanced': 'Track runs off the ball and talk through the hand-over; keep the line together against the run in behind.'},
    'line_step': {'development': 'If a team-mate goes forward to the ball, fill the space behind them.',
                  'intermediate': 'When a defender steps out, the next one drops in behind to cover.',
                  'advanced': 'Step out only with the cover set behind: the line adjusts as one when a defender engages.'},
    # a pass behind a running team-mate (passing.behind: the turnover's pass lost the ball, not its target)
    'pass_in_front': {'development': 'Pass to where your team-mate is running, not to where they are now.',
                      'intermediate': 'Lead the runner: play the pass a step in front of them, into the space they are '
                                      'running into.',
                      'advanced': "Weight and direction for the runner: play into their stride, on the side away from the "
                                  "nearest defender, so they never have to check back."},
    # a counter-attack's start (the module doc): the pressing that won the ball, and keeping it where a loss is costly
    'press_counter': {'development': 'Chase the ball together, and when we win it, go forward fast!',
                      'intermediate': 'Press the receiver as the ball arrives, and attack the space straight away when you win it.',
                      'advanced': "Press on the receiver's first touch; on the regain, the first pass goes forward into the space "
                                  "before the opponents recover their shape."},
    'counter_risk': {'development': 'Look after the ball in the middle of the pitch, and keep some players back when we attack.',
                     'intermediate': 'In midfield, secure the ball under pressure, and keep the players behind the ball close '
                                     'enough to stop a counter.',
                     'advanced': 'Manage counter risk: secure possession in central areas, and set the rest defence (numbers, '
                                 'height, central cover) for the opponents\' runners.'},
    'set_piece_rest': {'development': 'At our corners and free kicks, keep some players back.',
                       'intermediate': 'At your own set pieces, keep players back to stop the counter if the ball is won.',
                       'advanced': "Set-piece rest defence: players held back against the opponents' quickest runners, "
                                   "ready to delay the counter."},
    'secure_near_goal': {'development': 'Near our goal, if in doubt, kick it out!',
                         'intermediate': 'In your own third, play the safe pass or clear it when an opponent is closing.',
                         'advanced': 'Build-up security: under pressure in your own third, choose the safe option, with '
                                     'team-mates ready to support.'},
}


class Sequence:
    """The reconstructed sequence of one goal (see the module doc). Inputs: the match data and engine, the match folder
    (its views), the goals.Goal, the review window (t0, end: source seconds), the stoppages to leave out [(t0, t1)],
    a naming function key -> words and the team words."""

    def __init__(self, data, folder, goal, t0, end, stoppages=(), name=None, team_word=None, frames=None, strike=None,
                 attack=None, clock=None, band='intermediate', ref=None):
        from . import attack_moves as am        # Goal Analysis V4: unseen touches, runs, passes, combinations
        self.d, self.g = data, goal
        self.band = band if band in ('development', 'intermediate', 'advanced') else 'intermediate'
        self.ref = ref                          # key -> voice.Ref (first / later mentions); None: the names alone
        self.attack = attack or {}
        self.clock = clock or (lambda t: f"{int(t//60)}:{int(t % 60):02d}")
        self.team, self.opp = goal.team, goal.conceding
        self.t0, self.end = float(t0), float(end)
        self.stoppages = [(float(a), float(b)) for a, b in stoppages]
        self.name = name or (lambda key: 'a player' if key is None else str(key))
        self.tw = team_word or (lambda team: f'Team {team}')
        covers = frames is not None and frames.t0 <= self.t0+1e-6 and frames.t1 >= self.end-1e-6
        self.F = frames if covers else Frames(data, folder, self.t0-1.0, self.end+1.5)
        self.geo = Geo(data, self.end, self.team)
        self.hold = holders(self.F)
        self.sp = redirect_spells(self.F, am.flight_spells(self.F, spells(self.F, self.hold), self.hold), self.geo, self.team,
                                  self.t0, self.end+2.0)
        hint = (strike if strike is not None else goal.t_strike) if goal.kind != 'penalty' else None
        ev = actions(self.F, self.sp, self.hold, self.geo, strike_t=hint, scoring=self.team, refine=strike is None)
        shot = next((e for e in ev if e['kind'] == 'shot'), None)
        self.t_strike = shot['t'] if shot else float(goal.t_end)
        # the play up to the strike (what came after it is the goal itself: the keeper picking the ball out, the walk back);
        # the ball leaving the shooter at the strike is the shot, never a pass or a turnover
        # a carry under way when the window starts, most of it inside the window, is on the replay too (BAR-RMA 63:09: a
        # 25 m run down the touchline from 0.9 s before it, split before by a 0.3 s jump of the ball track)
        self.ev = [e for e in ev if (self.t0-.05 <= e['t'] or (e['kind'] == 'carry' and e['t1']-self.t0 >= .5*(e['t1']-e['t0'])))
                   and (e['t0'] < self.t_strike-.3 or e is shot) and not self._stopped(e['t'])]
        self.shot = shot if shot in self.ev else None
        # a ball the conceding team 'won' that reached them only at the strike (AT_STRIKE_S) was never theirs before the
        # goal (BAR-RMA 40:57: the cut-back and the finish went past the goalkeeper, read as 'Team B's goalkeeper won the
        # ball' as the goal went in); a win before it stands, even when the strike took the ball straight back off a
        # defender (Bosnia 99:02-99:04, a scramble)
        self.ev = [e for e in self.ev if not (e['kind'] in TURNOVERS[:4] and e['team'] != self.team
                                              and e['t1'] >= self.t_strike-AT_STRIKE_S)]
        self.restart = self._restart()
        self.counter_origin = None                 # the regain a counter-attack started from, when it is not the last change
        self.creation = self._creation()
        self.runs = self._runs()
        self.responses = self._responses()
        self.moves = am.Attack(self) if goal.kind != 'penalty' else None

    # ---------------------------------------------------------------- helpers
    def _stopped(self, t):
        return any(a <= t <= b for a, b in self.stoppages)

    def pos(self, key, t, within=.6):
        return self.F.at(key, self.F.frame_at(t), within)

    def depth(self, team, p):
        return None if p is None else self.geo.depth(team, p[0])

    def _defenders(self, k):
        return [p for p in self.F.people[k] if p['team'] == self.opp and p['role'] != 'GOALKEEPER' and p['x'] is not None]

    def _attackers(self, k):
        return [p for p in self.F.people[k] if p['team'] == self.team and p['role'] != 'GOALKEEPER' and p['x'] is not None]

    def held_by(self, key, t0, t1):
        """The share of [t0, t1] that `key` had the ball."""
        tot = max(1e-6, t1-t0)
        return sum(max(0.0, min(t1, s['t1'])-max(t0, s['t0'])) for s in self.sp if s['key'] == key)/tot

    # ---------------------------------------------------------------- how the chance started
    def _restart(self):
        """The last dead ball before the strike (dead_balls) that the scoring team played: an event 'restart' put into
        self.ev in place of what the frames seemed to show around the still ball (a player standing at a dead ball is not
        keeping it, people walking past it are not winning it). The taker is the player at the ball in its last still
        second; without one (a spare ball lying off the pitch looks still too) it is not read as a restart. None when
        there is no such dead ball or the other team took it."""
        if self.g.kind == 'penalty':
            return None
        spans = [s for s in dead_balls(self.F, self.t0, self.t_strike) if s['t1'] < self.t_strike-.05]
        throws = [w for w in throw_ins(self.F, self.t0, self.t_strike, float(self.geo.W)) if w['tThrow'] < self.t_strike-.3]
        if throws and (not spans or throws[-1]['tThrow'] > spans[-1]['t1']):
            return self._throw_in(throws[-1])
        if not spans:
            return None
        s = spans[-1]
        taker = None
        for k in range(s['k1'], s['k0']-1, -1):
            if self.F.t[s['k1']]-self.F.t[k] > TAKER_S:
                break
            if self.hold[k][0] is not None:
                taker = self.hold[k][0]
                break
        team = _team_of(self.F, s['k1'], taker) if taker is not None else None
        if team is None:
            team = next((sp['team'] for sp in self.sp if sp['key'] == taker), None) if taker is not None else None
        if taker is None or team != self.team:
            return None
        # when the ball was out of sight from its last still frame until it was seen in flight, it was played when that
        # flight left the spot (PSG v Bayern 85:49: next seen 6 s later, 6 m from the spot at 24 m/s)
        F = self.F
        t_kick = s['t1']
        spot, k_last, seen = F.ball[s['k1']], s['k1'], []
        for k in range(s['k1']+1, len(F.t)):
            if not (F.ball_seen[k] and np.isfinite(F.ball[k, 0])):
                continue
            if not seen and _dist(F.ball[k], spot) <= 1.0:
                k_last = k                                   # still seen at the spot
                continue
            seen.append(k)
            if len(seen) == 2:
                break
        flown = False
        if len(seen) == 2 and F.t[seen[0]]-F.t[k_last] > DEAD_GAP_S and F.t[seen[1]]-F.t[seen[0]] <= .4:
            v = _dist(F.ball[seen[1]], F.ball[seen[0]])/max(1e-3, float(F.t[seen[1]]-F.t[seen[0]]))
            if PLAYED_MS <= v <= MAX_BALL_MS:
                t_kick = max(float(F.t[k_last]), float(F.t[seen[0]])-_dist(F.ball[seen[0]], spot)/v)
                flown = True
        if not flown:
            # what was seen after it may not have been the ball: the corner at PSG v Bayern 32:34 waited out of sight
            # at the flag for 5 s while boots in the six-yard box were taken for it (its kick read 5 s early, and the
            # ball 'kept alive in the box' before the corner was taken)
            t_noise = _kick_through_noise(F, k_last, spot, self.t_strike+.5)
            if t_noise is not None:
                t_kick = t_noise
        corner = min(math.hypot(float(spot[0])-cx, float(spot[1])-cy) for cx in (0.0, float(self.geo.L))
                     for cy in (0.0, float(self.geo.W))) <= CORNER_SPOT_M
        others = [sp for sp in self.sp if t_kick+.1 < sp['t0'] < self.t_strike-.05 and sp['key'] != taker]
        direct = self.shot is not None and self.t_strike-t_kick <= DIRECT_S and not others
        keeper = any(p['key'] == taker and p['role'] == 'GOALKEEPER' for p in self.F.people[s['k1']])
        e = {'kind': 'restart', 't': t_kick, 't0': s['t0'], 't1': t_kick, 'team': team, 'actor': taker, 'receiver': None,
             'opponent': None, 'tier': 'inferred',
             'facts': {'stillS': s['seconds'], 'how': 'goalkeeper' if keeper else 'set_piece', 'direct': bool(direct),
                       'corner': bool(corner and not keeper)}}
        # around the dead ball nothing happened: what the frames seemed to show there goes (the strike stays)
        self.ev = [x for x in self.ev if x is self.shot or not (
            s['t0']-.2 <= x['t'] <= t_kick+.2 or
            (x['kind'] == 'carry' and min(x['t1'], s['t1'])-max(x['t0'], s['t0']) > .5*max(.1, x['t1']-x['t0'])))]
        self.ev.append(e)
        self.ev.sort(key=lambda x: x['t'])
        return e

    def _throw_in(self, w):
        """A throw-in (throw_ins) as the last restart before the strike: an event 'restart' ('how': 'throw_in') in place of
        what the frames seemed to show while the ball was in the thrower's hands (a player beside him is not winning it).
        Returned when the scoring team took it; a throw-in of the other team's stays in the events (a turnover after it
        is the creation) and None is returned."""
        t_throw = float(w['tThrow'])
        into_box = self.t_strike-t_throw <= CROSS_GOAL_S and self._delivered_into_box(t_throw, w['key'])
        e = {'kind': 'restart', 't': t_throw, 't0': w['t0'], 't1': t_throw, 'team': w['team'], 'actor': w['key'],
             'receiver': None, 'opponent': None, 'tier': 'inferred',
             'facts': {'how': 'throw_in', 'carriedS': w['carriedS'], 'direct': False, 'intoBox': bool(into_box)}}
        self.ev = [x for x in self.ev if x is self.shot or not (
            w['t0']-.2 <= x['t'] <= t_throw+.2 or
            (x['kind'] == 'carry' and min(x['t1'], t_throw)-max(x['t0'], w['t0']) > .5*max(.1, x['t1']-x['t0'])))]
        self.ev.append(e)
        self.ev.sort(key=lambda x: x['t'])
        return e if w['team'] == self.team else None

    def counter(self):
        """The goal's counter-attack (goals.Goal.counter) unless the play began with the scoring team's own restart, which
        is never a counter (counter.py): the match state missed it (PSG v Bayern 76:57: a throw-in read as a ball lost)."""
        c = self.creation
        if c is not None and c['kind'] == 'restart' and c['team'] == self.team:
            return None
        return getattr(self.g, 'counter', None)

    def _creation(self):
        """The turnover that gave the scoring team the ball it scored with (or its restart of a dead ball): the last
        change to it before the strike with no change back after it; None when it had the ball all through the window
        (or the change is not seen). A goal from a counter-attack (goals.Goal.counter, counter.py) is told from the regain
        that started the counter: when the other team had the ball between it and the last change only briefly
        (counter.BRIEF_S, won straight back: a counter-press), that earlier regain is the creation and the brief spell is
        part of how the attack developed (BAR-RMA 89:29: won in midfield at 89:17, the ball lost for four seconds near
        the box at 89:23 and won back at 89:27; the review used to start at 89:27 and never showed the loss at 89:17)."""
        last = None
        for e in self.ev:
            if e['t'] >= self.t_strike-.05:
                break
            if e['kind'] in TURNOVERS or e['kind'] == 'restart':
                last = e if e['team'] == self.team else None
        c = getattr(self.g, 'counter', None)
        if not c or not _num(c.get('wonAt')) or (last is not None and last['kind'] == 'restart'):
            return last
        won = float(c['wonAt'])
        near = [e for e in self.ev if e['kind'] in TURNOVERS and e['team'] == self.team and abs(e['t']-won) <= COUNTER_NEAR_S
                and e['t'] < self.t_strike-.3 and (last is None or e['t'] < last['t']-.3)]
        if not near:
            return last
        origin = min(near, key=lambda e: abs(e['t']-won))
        if last is not None:
            # every spell of the other team between the origin and the last change was brief
            lost = [e['t'] for e in self.ev if e['kind'] in TURNOVERS and e['team'] == self.opp and origin['t'] < e['t'] < last['t']]
            if lost and last['t']-min(lost) > ct.BRIEF_S+.5:
                return last
        self.counter_origin = origin
        return origin

    def _play_from(self):
        """When the scoring team's play began: its turnover, or the moment its restart was played (players walking into
        position for a set piece are not runs); the window's start when neither is seen."""
        c = self.creation
        if c is None:
            return self.t0
        return c['t1']-1.0 if c['kind'] == 'restart' else c['t0']

    # ---------------------------------------------------------------- runs off the ball
    def _runs(self):
        """The scoring team's runs without the ball from the turnover (else the window's start) to the strike."""
        F, geo, team = self.F, self.geo, self.team
        t_from = self._play_from()
        out = []
        for key, tr in F.tracks.items():
            if tr['team'] != team or tr['role'] == 'GOALKEEPER':
                continue
            ok = np.isfinite(tr['xy'][:, 0])
            kk, xy = tr['k'][ok], tr['xy'][ok]
            tt = F.t[kk]
            sel = (tt >= t_from-.5) & (tt <= self.t_strike)          # runs up to the strike (after it is the goal)
            kk, xy, tt = kk[sel], xy[sel], tt[sel]
            if len(kk) < 4:
                continue
            xy = _despiked(xy, tt)
            jumped = np.concatenate([[0], np.cumsum(_jumps(xy, tt))])
            dep = np.array([geo.depth(team, x) for x in xy[:, 0]])
            best = None
            j = 0
            for i in range(len(kk)):
                while j+1 < len(kk) and tt[j+1]-tt[i] <= RUN_S:
                    j += 1
                if tt[j]-tt[i] < 1.5 or jumped[j]-jumped[i] > 0:
                    continue                                # too short, or the track jumped inside it: not measured
                gain = float(dep[j]-dep[i])
                # start to end: the frame-to-frame steps summed would add the tracking's jitter (about twice the speed
                # on single-camera footage); faster than a player runs is a jump of the track, not a run
                speed = _dist(xy[i], xy[j])/max(1e-6, float(tt[j]-tt[i]))
                if gain >= RUN_M and RUN_MS <= speed <= HUMAN_MAX_MS and (best is None or gain > best[0]):
                    best = (gain, i, j, speed)
            if best is None:
                continue
            gain, i, j, speed = best
            ta, tb = float(tt[i]), float(tt[j])
            if self.held_by(key, ta, tb) > .4:
                continue                                    # with the ball: a carry, not a run
            end = (float(xy[j, 0]), float(xy[j, 1]))
            k_end = int(kk[j])
            defs = self._defenders(k_end)
            last_line = max((geo.depth(team, p['x']) for p in defs), default=None)
            near_def = min((_dist(end, (p['x'], p['y'])) for p in defs), default=None)
            ball = F.ball[k_end] if np.isfinite(F.ball[k_end, 0]) else None
            holder = next((s['key'] for s in self.sp if s['t0'] <= tb <= s['t1'] and s['team'] == team), None)
            hp = F.at(holder, k_end, .6) if holder is not None else (tuple(ball) if ball is not None else None)
            beyond = last_line is not None and geo.depth(team, end[0]) > last_line+.5
            space = near_def is not None and near_def >= SPACE_M
            support = hp is not None and _dist(end, hp) <= SUPPORT_M and geo.depth(team, end[0]) >= geo.depth(team, hp[0])-2.0
            received = any(e['kind'] == 'pass' and e['receiver'] == key and tb-1.0 <= e['t1'] <= tb+3.0 for e in self.ev) \
                or (self.shot is not None and self.shot['actor'] == key)
            if not (beyond or space or support or received):
                continue
            out.append({'key': key, 't0': ta, 't1': tb, 'gainM': round(gain, 1), 'speedMs': round(speed, 1),
                        'beyond': bool(beyond), 'space': bool(space), 'support': bool(support), 'received': bool(received),
                        'nearestDefenderM': None if near_def is None else round(near_def, 1), 'from': [round(float(xy[i, 0]), 1), round(float(xy[i, 1]), 1)],
                        'to': [round(end[0], 1), round(end[1], 1)]})
        out.sort(key=lambda r: (not r['received'], not r['beyond'], not r['space'], -r['gainM']))
        return out[:3]

    # ---------------------------------------------------------------- the defenders' responses
    def _responses(self):
        """Per carry of the scoring team from the turnover on, and at the strike: the first defender, the cover and the
        recovering players (see the module doc). Only defenders in view who could reach the ball carrier's path."""
        out = []
        t_from = self._play_from()
        for e in self.ev:
            if e['kind'] != 'carry' or e['team'] != self.team or e['t'] < t_from-.5 or e['t'] > self.t_strike+.2:
                continue
            if e['facts'].get('unsteady'):
                continue                                   # the carrier's track jumped: where he went is not trusted
            r = self._against(e['actor'], e['t0'], e['t1'], e)
            if r is not None:
                out.append(r)
        r0 = self.restart
        direct = r0 is not None and r0 is self.creation and r0['facts'].get('direct')
        if self.shot is not None and self.shot['actor'] is not None and not direct:   # at a set piece they must stand off
            r = self._at_strike()
            if r is not None:
                out.append(r)
        if self.creation is not None and self.creation['kind'] != 'restart':      # a restart: the defence was set
            r = self._exposed(self.creation)
            if r is not None:
                out.append(r)
        return out

    def _reachable(self, d0, carrier_path, t0):
        """Whether a defender starting at d0 could reach the carrier's path (frames, positions) in time."""
        for k, cp in carrier_path:
            if cp is None:
                continue
            if _dist(d0, cp)/DEF_MS <= float(self.F.t[k])-t0+REACH_SLACK_S:
                return True
        return False

    def _against(self, carrier, t0, t1, carry):
        F, geo, team = self.F, self.geo, self.team
        k0, k1 = F.frame_at(t0), F.frame_at(t1)
        c0, c1 = F.at(carrier, k0, .6), F.at(carrier, k1, .6)
        if c0 is None or c1 is None:
            return None
        path = [(k, F.at(carrier, k, .4)) for k in range(k0, k1+1, 2)]
        cand = []
        for p in self._defenders(k0):
            d0 = (p['x'], p['y'])
            dist0 = _dist(d0, c0)
            goal_side = geo.depth(team, d0[0]) > geo.depth(team, c0[0])+.5
            reach = dist0 <= FIRST_M or self._reachable(d0, path, float(F.t[k0]))
            if not reach:
                continue
            seq = [(k, F.at(p['key'], k, .4), cp) for k, cp in path]
            ds = [_dist(a, b) for _, a, b in seq if a is not None and b is not None]
            if not ds:
                continue
            p1 = F.at(p['key'], k1, .6)
            cand.append({'key': p['key'], 'd0': dist0, 'dmin': min(ds), 'goalSide': goal_side, 'start': d0, 'end': p1,
                         'goalSideEnd': p1 is not None and geo.depth(team, p1[0]) > geo.depth(team, c1[0])+.5})
        if not cand:
            return {'kind': 'unopposed', 'carrier': carrier, 't0': t0, 't1': t1, 'first': None, 'cover': None, 'recovering': [],
                    'facts': {'forwardM': carry['facts'].get('forwardM'), 'metres': carry['facts'].get('metres')}, 'tier': carry['tier']}
        gs = [c for c in cand if c['goalSide'] and c['d0'] <= FIRST_M]
        first = min(gs, key=lambda c: c['d0']) if gs else None
        cover = None
        if first is not None:
            fx = first['start']
            for c in cand:
                if c is first or not c['goalSide']:
                    continue
                behind = geo.depth(team, c['start'][0]) >= geo.depth(team, fx[0])-1.0
                inside = abs(c['start'][1]-geo.W/2) <= abs(fx[1]-geo.W/2)+3.0
                if behind and inside and _dist(c['start'], fx) <= COVER_M:
                    cover = c if cover is None or _dist(c['start'], fx) < _dist(cover['start'], fx) else cover
        recovering = []
        for c in cand:
            if c['goalSide'] or c['end'] is None:
                continue
            back = geo.depth(team, c['end'][0])-geo.depth(team, c['start'][0])
            secs = max(.2, t1-t0)
            if back/secs >= RECOVER_MS*.8 and back >= 4.0:
                recovering.append({'key': c['key'], 'backM': round(back, 1), 'goalSideEnd': c['goalSideEnd']})
        out = {'kind': 'responses', 'carrier': carrier, 't0': t0, 't1': t1, 'tier': carry['tier'],
               'facts': {'forwardM': carry['facts'].get('forwardM'), 'metres': carry['facts'].get('metres'),
                         'passed': list(carry['facts'].get('passed') or []), 'toGoalM': round(geo.to_goal(team, c1), 1)}}
        out['facts'].update(self._between_goal(c0, k0))
        if first is not None:
            beaten = first['key'] in (carry['facts'].get('passed') or [])
            closed = first['d0']-first['dmin']
            out['first'] = {'key': first['key'], 'startM': round(first['d0'], 1), 'nearestM': round(first['dmin'], 1),
                            'closedM': round(closed, 1), 'pressed': first['dmin'] <= PRESS_M and (closed >= PRESS_CLOSE_M or first['d0'] <= PRESS_M),
                            'challenged': first['dmin'] <= CHALLENGE_M, 'beaten': beaten,
                            'stayedGoalSide': bool(first['goalSideEnd']) and not beaten}
        else:
            nearest = min(cand, key=lambda c: c['d0'])
            out['first'] = None
            out['nearest'] = {'key': nearest['key'], 'startM': round(nearest['d0'], 1), 'goalSide': nearest['goalSide']}
        out['cover'] = None if cover is None else {'key': cover['key'], 'toFirstM': round(_dist(cover['start'], first['start']), 1),
                                                   'nearestM': round(cover['dmin'], 1), 'stepped': cover['dmin'] <= PRESS_M}
        out['recovering'] = recovering
        return out

    def _between_goal(self, c0, k):
        """Who of the conceding team stood between a ball carrier at c0 and the goal at frame k: {'goalSideInView': the
        outfield players in view goal-side of him within CORRIDOR_M of the straight line to the goal's centre,
        'goalSideNearestM': the nearest of them (None), 'corridorInView': whether that corridor was in the camera's view
        (a claim that nobody was there needs it: one outside the frame is not known)}."""
        from . import attack_moves as am
        geo, team = self.geo, self.team
        gx, gy = geo.goal(team)
        L = _dist(c0, (gx, gy))
        n, nearest = 0, None
        for p in self._defenders(k):
            q = (p['x'], p['y'])
            if geo.depth(team, q[0]) <= geo.depth(team, c0[0])+.5:
                continue                                   # level with him or behind him: not in his way
            vx, vy = gx-c0[0], gy-c0[1]
            u = 0.0 if L < 1e-6 else ((q[0]-c0[0])*vx+(q[1]-c0[1])*vy)/(L*L)
            off = _dist(q, (c0[0]+u*vx, c0[1]+u*vy))
            if off <= CORRIDOR_M:
                n += 1
                d = _dist(q, c0)
                nearest = d if nearest is None or d < nearest else nearest
        probe = [(c0[0]+(gx-c0[0])*f, c0[1]+(gy-c0[1])*f) for f in (.25, .5, .75)]
        return {'goalSideInView': n, 'goalSideNearestM': None if nearest is None else round(nearest, 1),
                'corridorInView': am.in_view(self.F, k, probe)}

    def _at_strike(self):
        """The shooter at the strike: the nearest defender, and whether one who could have closed him did not."""
        F, team = self.F, self.team
        sh = self.shot
        k = F.frame_at(sh['t'])
        sp_ = F.at(sh['actor'], k, .6)
        if sp_ is None:
            return None
        near = {p['key']: (0.0, _dist(sp_, (p['x'], p['y']))) for p in self._defenders(k)}
        for kk in range(F.frame_at(sh['t']-STRIKE_AROUND_S), F.frame_at(sh['t']+STRIKE_AROUND_S)+1):
            dt = abs(float(F.t[kk]-F.t[k]))
            me = None if kk == k else F.at(sh['actor'], kk, .3)
            if me is None:
                continue
            for p in self._defenders(kk):
                if p['key'] not in near or dt < near[p['key']][0]:
                    near[p['key']] = (dt, _dist(me, (p['x'], p['y'])))
        nearest = min(((key, v[1]) for key, v in near.items()), key=lambda r: r[1], default=(None, None))
        k_lo = F.frame_at(sh['t']-2.0)
        path = [(kk, F.at(sh['actor'], kk, .4)) for kk in range(k_lo, k+1, 2)]
        could = []
        for p in self._defenders(k_lo):
            if self._reachable((p['x'], p['y']), path, float(F.t[k_lo])):
                could.append(p['key'])
        return {'kind': 'strike', 'carrier': sh['actor'], 't0': sh['t'], 't1': sh['t'], 'tier': sh['tier'],
                'facts': {'nearest': nearest[0], 'nearestM': None if nearest[1] is None else round(nearest[1], 1),
                          'couldClose': could, 'contested': bool(sh['facts'].get('contested')),
                          'challenger': sh.get('opponent'), 'fromGoalM': sh['facts'].get('fromGoalM')}}

    def _exposed(self, e):
        """At the turnover: the conceding team's outfield players between the ball and their own goal (in view)."""
        F, geo, team = self.F, self.geo, self.team
        k = F.frame_at(e['t1'])
        b = F.at(e['actor'], k, .6)
        if b is None:
            return None
        defs = self._defenders(k)
        if len(defs) < 2:
            return None
        goal_side = [p for p in defs if geo.depth(team, p['x']) > geo.depth(team, b[0])+.5]
        near = min((_dist(b, (p['x'], p['y'])) for p in goal_side), default=None)
        return {'kind': 'exposure', 'carrier': e['actor'], 't0': e['t1'], 't1': e['t1'], 'tier': 'observed',
                'facts': {'goalSide': len(goal_side), 'inView': len(defs), 'nearestGoalSideM': None if near is None else round(near, 1),
                          'exposed': near is None or near > EXPOSED_M, 'ballToGoalM': round(geo.to_goal(team, b), 1)}}

    # ---------------------------------------------------------------- a counter-attack's start (the module doc)
    def _press_on(self, key, t):
        """The scoring team's outfield players around `key` (the player who lost the ball) at t: {'tight': [(m, key)]
        within PRESS_ON_M, 'closing': [(m, key, m_before)] PRESS_CLOSING_M or more closer than PRESS_LOOK_S before and
        within PRESS_NEAR_M, 'nearM'}, nearest first; None when he is not placed."""
        F = self.F
        k1, k0 = F.frame_at(t), F.frame_at(t-PRESS_LOOK_S)
        me1, me0 = F.at(key, k1, .6), F.at(key, k0, .6)
        if me1 is None:
            return None
        out = {'tight': [], 'closing': [], 'nearM': None}
        for p in self._attackers(k1):
            d1 = _dist(me1, (p['x'], p['y']))
            out['nearM'] = round(d1, 1) if out['nearM'] is None else min(out['nearM'], round(d1, 1))
            d0 = _dist(me0, F.at(p['key'], k0, .6))
            if d1 <= PRESS_ON_M:
                out['tight'].append((round(d1, 1), p['key']))
            elif d1 <= PRESS_NEAR_M and d0 is not None and d0-d1 >= PRESS_CLOSING_M:
                out['closing'].append((round(d1, 1), p['key'], round(d0, 1)))
        out['tight'].sort(key=lambda r: r[0])
        out['closing'].sort(key=lambda r: r[0])
        return out

    def _held_before(self, key, t):
        """How long `key` had had the ball when he lost it at t (his spells joined across gaps of .4 s or less); None when
        no spell of his ends there."""
        mine = sorted((s for s in self.sp if s['key'] == key and s['t0'] <= t+.05), key=lambda s: s['t1'])
        if not mine or abs(mine[-1]['t1']-t) > .3:
            return None
        start = mine[-1]['t0']
        for s in reversed(mine[:-1]):
            if start-s['t1'] > .4:
                break
            start = s['t0']
        return float(t-start)

    def _shape_at(self, t, at):
        """The conceding team's outfield players in view at t: {'inView', 'goalSide' (between `at`, the ball's place, and
        their own goal), 'deepestM' (the deepest one's distance from their own goal)}; None when nobody is in view."""
        geo = self.geo
        defs = self._defenders(self.F.frame_at(t))
        if not defs or at is None:
            return None
        bd = geo.depth(self.team, at[0])
        return {'inView': len(defs), 'goalSide': sum(1 for p in defs if geo.depth(self.team, p['x']) > bd+.5),
                'deepestM': round(min(geo.L-geo.depth(self.team, p['x']) for p in defs), 1)}

    def _counter_start(self):
        """A goal from a counter-attack (goals.Goal.counter, counter.py): the turnover it began with told from both sides
        as the start of the counter (the module doc). Returns whether it was."""
        c, cnt = self.creation, getattr(self.g, 'counter', None)
        if c is None or not cnt or cnt.get('kind') not in ct.KINDS or c['kind'] not in TURNOVERS or c['kind'] == 'change':
            return False
        pair = f"x{c['t']:.2f}"
        sc = next((n for n in self.nodes if n['pair'] == pair and n['side'] == 'scoring'), None)
        co = next((n for n in self.nodes if n['pair'] == pair and n['side'] == 'conceding'), None)
        if sc is None or co is None:
            return False
        geo = self.geo
        winner, loser = c['actor'], c['opponent']
        tw, ow = self.tw(self.team), self.tw(self.opp)
        kind, sp, zone = cnt['kind'], cnt.get('afterSetPiece'), cnt.get('zone')
        sp_word = ct.SET_PIECE_WORDS.get(sp)
        where_c = {'own_half': f"in {tw}'s half", 'opposition_half': 'in their own half', 'high': 'close to their own goal'}.get(zone)
        where_s = {'own_half': 'in their own half', 'opposition_half': f"in {ow}'s half", 'high': f"close to {ow}'s goal"}.get(zone)
        press = self._press_on(loser, c['t0'])
        tight = [k for _, k in press['tight']] if press else []
        closing = [k for _, k, _ in press['closing']] if press else []
        # a ball played behind a running team-mate (_n_missed): the passer lost it with the pass, nobody won it off them
        missed = bool(c['facts'].get('missed'))
        played = c['kind'] == 'interception' or missed
        # pressing is told only where the winner took the ball off the player (a challenge, or a ball won from him with
        # nothing played): a pass cut out or a loose ball picked up was not won by pressing him, whoever stood near
        direct = c['kind'] in ('won', 'challenge') and not missed
        pressed = direct and bool(tight or closing)
        held = self._held_before(loser, c['t0'])
        received = held is not None and held <= RECEIVED_S
        # the losing team's shape: goal-side counts as the goal's own finding has them (when the attack began, goals.py),
        # else the frames' at the loss; the deepest player from the frames
        at = self.F.at(winner, self.F.frame_at(c['t1']), .6)
        if at is None and np.isfinite(self.F.ball[self.F.frame_at(c['t1']), 0]):
            at = tuple(self.F.ball[self.F.frame_at(c['t1'])])
        shape = self._shape_at(c['t1'], at)
        g0 = (getattr(self.g, 'facts', None) or {}).get('goalSideStart')
        behind, seen = (g0['goalSide'], g0['outfield']) if g0 else ((shape['goalSide'], shape['inView']) if shape else (None, 0))
        few = seen >= BEHIND_SEEN and behind is not None and behind <= FEW_BEHIND
        high_line = shape is not None and shape['inView'] >= BEHIND_SEEN and shape['deepestM'] >= HIGH_LINE_M*ct.scale(geo.L)
        record = {'kind': kind, 'zone': zone, 'where': where_c, 'afterSetPiece': sp, 'pressed': pressed, 'tight': tight,
                  'closing': closing, 'heldS': None if held is None else round(held, 2), 'received': received,
                  'behind': behind, 'outfield': seen, 'deepestM': shape and shape['deepestM'], 'highLine': high_line, 'few': few,
                  'missed': missed}

        def was(keys):
            return 'was' if len(keys) == 1 else 'were'
        # the losing side: the loss leads the moment (the goal came from it)
        generic = co['kind'] in ('possession_lost', 'challenge_lost')
        if generic:
            lost = 'lost the ball in a challenge' if co['kind'] == 'challenge_lost' else 'lost the ball'
            base = f"{self._who(loser, start=True)} {lost}" + (f" {where_c}" if where_c else '') + (' as it reached them' if received else '')
            others = [k for k in tight if k != winner]
            if winner in closing:
                how = f"{self.name(winner)} closed in" + (f" while {self._names(others)} {was(others)} already tight on them" if others else '') + ', and won it.'
            elif winner in tight:
                how = f"{self.name(winner)} was tight on them and won it."
            elif pressed:
                who = tight or closing
                how = f"{self._names(who)} {was(who)} {'tight on them' if tight else 'closing in'}, and {self.name(winner)} won it."
            else:
                how = f"{self.name(winner)} won it; how isn't clear from the tracking."
            co['observed'] = f"{base}: {how}"
            co['title'] = ('Lost the ball in a challenge' if co['kind'] == 'challenge_lost' else
                           'Ball lost under pressure' if pressed else
                           {'own_half': "Ball lost in the opponents' half", 'opposition_half': 'Ball lost in their own half',
                            'high': 'Ball lost near their own goal'}.get(zone, 'Ball lost'))
        elif missed and where_c and co['observed']:
            # the pass that lost it (_n_missed) is the moment's own account; where it was lost is the counter's
            co['observed'] = co['observed'].rstrip('.')+f" {where_c}."
        if sp_word:
            why = f"{ow} still had players forward from their {sp_word}, and {tw} countered before they got back."
        elif kind == 'high_turnover':
            why = f"Losing it that close to their own goal gave {tw} a quick chance before {ow} could get organised."
        elif high_line and few:
            why = (f"{ow} had pushed up, with only {vc.count(behind)} of their outfield players behind the ball and space "
                   f"behind the defence, so {tw} could counter straight away.")
        elif high_line:
            why = f"{ow} had pushed up, leaving space behind the defence for {tw} to counter into."
        elif few:
            why = f"Only {vc.count(behind)} of {ow}'s outfield players were behind the ball, so {tw} could counter before the rest got back."
        else:
            why = f"{tw} countered from there, and the counter-attack ended in the goal."
        orig = co['interpretation']
        if orig and co['kind'] != 'possession_lost':
            # the action's own reading stays: after the counter's (a caveat), or first (a judged pass or touch)
            why = f"{why} {orig}" if generic else f"{orig} {why}"
        co['interpretation'] = why
        indiv = None
        if co['alternative']:
            indiv = co['alternative'].rstrip('.')
        elif generic and pressed:
            indiv = ('with an opponent closing as the ball arrives, play it first time or shield it' if received else
                     'under pressure there, protect the ball or release it before the pressure arrives')
        team = ('at your own set pieces, keep players back to stop the counter' if sp_word else
                'close to your own goal, play the safe pass or clear it' if kind == 'high_turnover' else
                'while the team pushes up, keep enough players behind the ball, close enough to delay a counter'
                if high_line or few else None)
        parts = [x for x in (indiv, team) if x]
        if parts:
            alt = '; '.join(parts)
            co['alternative'] = alt[:1].upper()+alt[1:]+'.'
            if not missed:
                # (a pass behind its runner keeps its own pointer: the pass is the coaching point, the team's part is in
                # the alternative)
                co['pointer'] = 'set_piece_rest' if sp_word else 'secure_near_goal' if kind == 'high_turnover' else 'counter_risk'
        co['value'] = max(co['value'], .9)
        co['facts']['counterStart'] = record
        if co['category'] == 'UNDETERMINED':
            # the card names what it was (the turnover the goal came from); the classification stays the action's own
            co['card'] = {'category': 'Ball lost', 'tone': 'caution',
                          'categoryTitle': "The turnover the goal came from; whether the touch, the choice or the tackle "
                                           "decided it can't be seen"}
        elif missed:
            co['card'] = {'category': 'Ball lost', 'tone': 'caution',
                          'categoryTitle': 'The turnover the goal came from: a pass played behind its runner'}
        details = []
        if held is not None:
            details.append(f"On the ball for {held:.1f} s before {'playing it' if played else 'losing it'}.")
        if press and press['nearM'] is not None:
            # (how far the winner closed is the scoring side's number, below)
            details.append(f"Nearest {tw} player {press['nearM']:.1f} m away when "
                           f"{'the ball was played' if played else 'it was lost'}."
                           + ''.join(f" {self._cap(self.name(k))} closed from {d0:.0f} m to {d1:.0f} m in the {PRESS_LOOK_S:.0f} s before."
                                     for d1, k, d0 in press['closing'][:2] if k != winner))
        if behind is not None and seen:
            details.append(f"{behind} of the {seen} {ow} outfield players in view were goal-side of the ball"
                           + (f"; the deepest was {shape['deepestM']:.0f} m from their own goal." if shape else '.'))
        if _num(cnt.get('seconds')) and _num(cnt.get('progressM')):
            details.append(f"The counter: {cnt['progressM']:.0f} m towards goal in {cnt['seconds']:.0f} s "
                           f"({cnt.get('paceMS') or 0:.1f} m/s), won {cnt.get('fromGoalM') or 0:.0f} m from goal.")
        co['details'] = [d for d in (co.get('details') or [])+details if d]
        # the scoring side: the pressing that won it, the start of the counter
        press_s = pressed and (winner in tight or winner in closing)
        if pressed:
            others = [k for k in tight+closing if k != winner]
            if press_s:
                sc['observed'] = (f"{self._who(winner, start=True)} closed {self.name(loser)} down"
                                  + (f", with {self._names(others)} already {'tight on them' if any(k in tight for k in others) else 'closing in'},"
                                     if others else '')
                                  + ' and won the ball' + (f" {where_s}." if where_s else '.'))
            else:
                sc['observed'] = (f"{self._who(winner, start=True)} won the ball" + (f" {where_s}" if where_s else '')
                                  + f" after {self._names(others)} pressed {self.name(loser)}.")
            sc['title'] = 'Pressed and won the ball'
            sc['category'] = 'SUCCESSFUL_TACTICAL_ACTION'
            sc['pointer'] = 'press_counter'
        elif sc['kind'] == 'ball_won' and where_s:
            sc['observed'] = f"{self._who(winner, start=True)} won the ball from {self.name(loser)} {where_s}."
        elif missed and where_s and sc['observed']:
            sc['observed'] = sc['observed'].rstrip('.')+f" {where_s}."
        if sp_word:
            began = f"Winning it from {ow}'s {sp_word}, with their players still forward, started the counter-attack."
        elif kind == 'high_turnover':
            began = f"Winning it that close to {ow}'s goal gave a quick chance before they could get organised."
        elif pressed:
            began = (f"Pressing {'as the ball arrived ' if received else ''}won it back"
                     + (f" with {ow} committed forward" if high_line or few else '') + ', and the counter-attack started from there.')
        else:
            began = 'Winning it there started the counter-attack.'
        # how many broke forward (the transition's own moment says it when there is one, _transition)
        tr = getattr(self, 'transition', None)
        brk = tr['brokeForward'] if tr else self._broke_forward(float(c['t1']))
        record['brokeForward'] = brk
        if tr is None and brk >= 3:
            began += (f" {self._cap(vc.count(brk))} {tw} players broke forward within "
                      f"{vc.count(int(TRANSITION_COUNT_S))} seconds of the win.")
        # the action's own reading (an interception read, a duel won) stays first, unless the pressing replaces it
        sc['interpretation'] = f"{sc['interpretation']} {began}" if sc['interpretation'] and not pressed else began
        sc['value'] = max(sc['value'], .8)
        sc['facts']['counterStart'] = record
        if pressed and winner in closing:
            d1, _, d0 = next(r for r in press['closing'] if r[1] == winner)
            sc['details'] = [d for d in (sc.get('details') or [])+[f"Closed from {d0:.0f} m to {d1:.0f} m in the "
                                                                   f"{PRESS_LOOK_S:.0f} s before winning it."] if d]
        if brk and tr is None:
            sc['details'] = (sc.get('details') or [])+[f"{brk} {tw} outfield players gained {TRANSITION_COUNT_M:.0f} m or "
                                                       f"more towards goal in the {TRANSITION_COUNT_S:.0f} s after the win."]
        return True

    # ---------------------------------------------------------------- a counter-attack's transition (the module doc)
    def _transition_runs(self, t_w):
        """{key: run} of the scoring team's outfield players whose run off the ball began within TRANSITION_S of the regain
        at t_w: the longest of each ({'key', 't0', 't1', 'gainM', 'speedMs', 'from', 'to'}), measured start to end, never
        across a jump of the track, and not a carry (the ball at the runner's feet for most of it)."""
        F, geo, team = self.F, self.geo, self.team
        out = {}
        for key, tr in F.tracks.items():
            if tr['team'] != team or tr['role'] == 'GOALKEEPER':
                continue
            ok = np.isfinite(tr['xy'][:, 0])
            kk, xy = tr['k'][ok], tr['xy'][ok]
            tt = F.t[kk]
            sel = (tt >= t_w-.6) & (tt <= t_w+TRANSITION_S+TRANSITION_MAX_S)
            kk, xy, tt = kk[sel], xy[sel], tt[sel]
            if len(kk) < 4:
                continue
            xy = _despiked(xy, tt)
            jumped = np.concatenate([[0], np.cumsum(_jumps(xy, tt))])
            dep = np.array([geo.depth(team, x) for x in xy[:, 0]])
            # a run off the ball ends when the runner gets the ball (what they did with it after is a carry)
            got = min((s['t0'] for s in self.sp if s['key'] == key and s['t0'] >= t_w-.1), default=None)
            best = None
            for i in range(len(kk)):
                if tt[i] > t_w+TRANSITION_S:
                    break
                for j in range(i+1, len(kk)):
                    dt = float(tt[j]-tt[i])
                    if dt > TRANSITION_MAX_S or (got is not None and tt[j] > got+.2):
                        break
                    if dt < TRANSITION_MIN_S or jumped[j]-jumped[i] > 0:
                        continue
                    gain = float(dep[j]-dep[i])
                    speed = _dist(xy[i], xy[j])/dt
                    if gain >= TRANSITION_GAIN_M and TRANSITION_MS <= speed <= HUMAN_MAX_MS and (best is None or gain > best[0]):
                        best = (gain, i, j, speed)
            if best is None:
                continue
            gain, i, j, speed = best
            if self.held_by(key, float(tt[i]), float(tt[j])) > .4:
                continue
            out[key] = {'key': key, 't0': float(tt[i]), 't1': float(tt[j]), 'gainM': round(gain, 1), 'speedMs': round(speed, 1),
                        'from': (round(float(xy[i, 0]), 2), round(float(xy[i, 1]), 2)),
                        'to': (round(float(xy[j, 0]), 2), round(float(xy[j, 1]), 2))}
        return out

    def _broke_forward(self, t_w):
        """How many of the scoring team's outfield players gained TRANSITION_COUNT_M or more towards goal in the
        TRANSITION_COUNT_S after the regain at t_w (seen from it on, no jump of the track; two tracks of one player, in the
        same place at both ends, counted once)."""
        F, geo, team = self.F, self.geo, self.team
        ends = []
        for key, tr in F.tracks.items():
            if tr['team'] != team or tr['role'] == 'GOALKEEPER':
                continue
            ok = np.isfinite(tr['xy'][:, 0])
            kk, xy = tr['k'][ok], tr['xy'][ok]
            tt = F.t[kk]
            sel = (tt >= t_w-.3) & (tt <= t_w+TRANSITION_COUNT_S)
            if sel.sum() < 4:
                continue
            xy, tt = xy[sel], tt[sel]
            if tt[0] > t_w+.5:
                continue
            xy = _despiked(xy, tt)
            if np.any(_jumps(xy, tt)):
                continue
            dep = np.array([geo.depth(team, x) for x in xy[:, 0]])
            j = int(np.argmax(dep))
            if dep[j]-dep[0] >= TRANSITION_COUNT_M:
                ends.append((tuple(xy[0]), tuple(xy[j])))
        uniq = []
        for a, b in ends:
            if not any(_dist(a, a2) <= SAME_PLAYER_M and _dist(b, b2) <= SAME_PLAYER_M for a2, b2 in uniq):
                uniq.append((a, b))
        return len(uniq)

    def _side_words(self, p):
        """' down the right' / ' down the left' (within the outer 30% of the pitch's width, the scoring team's sides),
        ' through the middle' (the middle 30%), else ''."""
        W = self.geo.W
        y = float(p[1])
        if abs(y-W/2) <= W*.15:
            return ' through the middle'
        if min(y, W-y) <= W*.3:
            near = y > W/2                       # the touchline at y = W: the right of a team attacking towards x = L
            right = near if self.geo.sign[self.team] > 0 else not near
            return ' down the right' if right else ' down the left'
        return ''

    def _transition(self):
        """A counter's transition (the module doc): the first pass of the counter, within TRANSITION_PASS_S of the regain,
        into a run off the ball that began as the ball was won and was under way at the pass. One node, 'Quick run in
        transition' (a V4 combination of that pass becomes it; a lone run of the runner over it goes). Returns {'runner',
        'passer', 'pass', 'run', 'brokeForward', 'node'} or None."""
        c, cnt = self.creation, getattr(self.g, 'counter', None)
        if c is None or c['kind'] not in TURNOVERS or c['kind'] == 'change' or not cnt or cnt.get('kind') not in ct.KINDS:
            return None
        t_w = float(c['t1'])
        runs = self._transition_runs(t_w)
        if not runs:
            return None
        outlet = None
        for e in self.ev:
            if e['kind'] != 'pass' or e['team'] != self.team or e['t0'] < t_w-.1:
                continue
            if e['t0'] > t_w+TRANSITION_PASS_S or e['t0'] >= self.t_strike-.3:
                break
            r = runs.get(e['receiver'])
            fwd = e['facts'].get('forwardM')
            if r is not None and r['t0'] <= e['t0'] and r['t1'] >= e['t0']-1.5 and (fwd is None or fwd >= 0):
                outlet = (e, r)
                break
        if outlet is None or outlet[0] is self._decisive:
            return None                         # (the decisive pass is told as the decisive action)
        e, r = outlet
        R, P = e['receiver'], e['actor']
        brk = self._broke_forward(t_w)
        ow = self.tw(self.opp)
        secs = max(1, int(round(e['t0']-t_w)))
        start = r['t0']-t_w
        obs = (f"As soon as {self.tw(self.team)} won the ball, {self.name(R)} broke forward{self._side_words(r['to'])}, and "
               f"{self.name(P)} found them {vc.count(secs)} second{'s' if secs != 1 else ''} after the win.")
        obs = self._cap(obs)
        why = (f"That run gave the ball carrier a forward option straight away, so the counter could go before {ow} got back "
               f"into shape." + (f" {self._cap(vc.count(brk))} {self.tw(self.team)} players were running forward within "
                                 f"{vc.count(int(TRANSITION_COUNT_S))} seconds of the win." if brk >= 3 else ''))
        f = e['facts']
        details = [f"Run: {r['gainM']:.0f} m towards goal in {r['t1']-r['t0']:.1f} s ({r['speedMs']:.1f} m/s), "
                   + ('already under way as the ball was won.' if start <= .2 else f"starting {start:.1f} s after the ball was won."),
                   f"Pass: {f.get('metres') or 0:.0f} m" + (f", {f['forwardM']:.0f} m towards goal" if _num(f.get('forwardM')) else '')
                   + f", played {e['t0']-t_w:.1f} s after the win and received {e['t1']-t_w:.1f} s after it.",
                   f"Transition: {brk} {self.tw(self.team)} outfield players gained {TRANSITION_COUNT_M:.0f} m or more towards "
                   f"goal in the {TRANSITION_COUNT_S:.0f} s after the win." if brk else None]
        P_at, R_at = self.pos(P, e['t0']), self.pos(R, e['t1'])
        combo = next((n for n in self.nodes if n['kind'] == 'combination' and abs(n['t']-e['t0']) < .05 and R in n['players']), None)
        if combo is not None:
            # the V4 combination of this pass is this moment: told once, as the transition, with its drawing and details
            # (the run and the count before V4's own; its pass line stays V4's)
            combo.update(kind='transition', title='Quick run in transition', observed=obs, interpretation=why, alternative=None,
                         pointer='transition_outlet', value=max(combo['value'], .9))
            if combo.get('attack') is not None:
                combo['attack']['details'] = [d for d in (details[0], details[2]) if d]+list(combo['attack'].get('details') or [])
            combo['details'] = [d for d in (combo.get('details') or [])+details if d]
            combo['facts']['transition'] = {'runner': R, 'passer': P, 'brokeForward': brk, 'run': dict(r)}
            n = combo
        else:
            draw = {'focus': [(R, 'strength'), (P, 'strength')], 'arrowsFrom': [(R, r['t0'])], 'pauseBefore': True,
                    'passLine': (tuple(P_at), tuple(R_at)) if P_at is not None and R_at is not None else None,
                    'runMarks': [m for m in (('run start', r['from']), ('received', tuple(R_at) if R_at is not None else None))
                                 if m[1] is not None]}
            n = self._node(dict(e, facts=dict(f, transition={'runner': R, 'passer': P, 'brokeForward': brk, 'run': dict(r)})),
                           'scoring', 'transition', 'Quick run in transition', 'SUCCESSFUL_TACTICAL_ACTION', obs,
                           interpretation=why, pointer='transition_outlet', value=.9, players=[R, P], t=e['t0'], draw=draw,
                           details=details)
        # the runner's run is told here: a lone run of theirs over the same stretch is not told again
        self.nodes = [m for m in self.nodes if not (m['kind'] == 'move' and m['players'][:1] == [R] and
                                                    m['t0'] < r['t1'] and m['t1'] > r['t0'])]
        return {'runner': R, 'passer': P, 'pass': e, 'run': r, 'brokeForward': brk, 'node': n}

    # ================================================================ the graph: nodes judged one by one
    def build(self):
        """(nodes, edges, phases): every action, run and response as a node (one per side of an action), in time order,
        each judged on its own evidence (see the module doc)."""
        self.nodes = []
        self._decisive = self._decisive_event()
        # a run of the shooter that ends at the strike is told with the finish, not as a moment of its own
        self._shooter_run = next((r for r in self.runs if self.shot is not None and self.shot['actor'] is not None and
                                  r['key'] == self.shot['actor'] and r['t1'] >= self.t_strike-2.0), None)
        for e in self.ev:
            getattr(self, '_n_'+e['kind'], self._n_skip)(e)
        if self.moves is not None:
            # Goal Analysis V4 (attack_moves.py): a run and the pass that found it are one node with the defenders' side of
            # it; the other runs and the line-breaking passes alone; each told once (the pass nodes above skip them)
            for c in self.moves.combos:
                self._n_combination(c)
            for r in self.moves.lone_runs():
                self._n_move(r)
            for p in self.moves.lone_passes():
                self._n_line_pass(p)
        else:
            for r in self.runs:
                if r is not self._shooter_run:
                    self._n_run(r)
        self.transition = self._transition()           # a counter's transition (the module doc): before its start, which
        self._counter_told = self._counter_start()     # ... tells the players who broke forward when there is no moment
        for r in self.responses:
            getattr(self, '_r_'+r['kind'], self._n_skip)(r)
        if self.g.kind == 'penalty':
            self._n_penalty()
        elif self.shot is None or self.shot.get('actor') is None:
            self._n_cross_goal()
        else:
            self._n_scramble()
        if self.creation is None or (self.creation['kind'] == 'change' and
                                     abs(float((self.attack or {}).get('t0') or -1e9)-self.creation['t']) <= 3.0):
            self._n_estimated_start()
        self.nodes.sort(key=lambda n: (n['t'], n['side'] != 'scoring'))
        # the play before the conceding team last won the ball, the scoring team's regain after it not seen, is another
        # passage of play: never a moment, never in the account (PSG v Bayern 22:48: PSG's interception at 22:32 was
        # followed by their keeper's long kick, won by Bayern at 22:39; the goal came from the ball won back after that)
        if self.creation is None:
            lost = [e['t0'] for e in self.ev if e['kind'] in TURNOVERS and e['team'] == self.opp and e['t'] < self.t_strike-.05]
            if lost:
                self.lost_at = max(lost)
                for n in self.nodes:
                    if n['t'] < self.lost_at-.05:
                        n['pausable'] = False
                        n['beforeLoss'] = True
        for i, n in enumerate(self.nodes):
            n['id'] = f'n{i+1}'
            n['phase'] = self._phase(n)
        self.edges = self._edges()
        for n in self.nodes:
            n['consequence'] = self._consequence(n)
        self.phases = self._phases()
        return self.nodes, self.edges, self.phases

    def _n_skip(self, e):
        return None

    def _node(self, e, side, kind, title, category, observed, interpretation=None, alternative=None, pointer=None, value=.5,
              players=(), related=(), t=None, draw=None, pausable=True, pair=None, tier=None, details=None):
        """One node. observed / interpretation / alternative are the coach's words (no measurements: voice.py); the
        numbers behind them go in details, shown with the technical evidence."""
        team = self.team if side == 'scoring' else self.opp
        n = {'kind': kind, 't': float(t if t is not None else e['t']), 't0': float(e.get('t0', e['t'])), 't1': float(e.get('t1', e['t'])),
             'side': side, 'team': team, 'players': [p for p in players if p is not None], 'related': [p for p in related if p is not None],
             'tier': tier or e.get('tier') or 'inferred', 'category': category, 'title': title, 'observed': observed,
             'interpretation': interpretation, 'alternative': alternative, 'pointer': pointer, 'value': float(value),
             'draw': draw or {}, 'pausable': bool(pausable), 'pair': pair, 'source': e.get('kind'), 'facts': dict(e.get('facts') or {}),
             'details': [d for d in (details or []) if d]}
        self.nodes.append(n)
        return n

    def _who(self, key, start=False, func=None):
        """A player as the coach says it (voice.py through the review's naming: func names the part they played, 'one of
        Team B's defenders', when nothing better is known), capitalised at a sentence's start."""
        w = self.ref(key).first(func) if func is not None and self.ref is not None and key is not None else self.name(key)
        return self._cap(w) if start else w

    def _cap(self, s):
        return s[:1].upper()+s[1:] if s else s

    def _known(self, key):
        """Whether the person has a label of their own (not 'a <team> player')."""
        return key is not None and not self.name(key).startswith('a ')

    def _names(self, keys):
        """People in words: the named ones listed, the unnamed ones counted ('2 white players'), never 'a player and a
        player'."""
        from . import voice as vc
        keys = [k for k in keys if k is not None]
        words = [self.name(k) for k in keys if self._known(k)]
        anon = [self.name(k) for k in keys if not self._known(k)]
        if len(anon) == 1:
            words.append(anon[0])
        elif anon:
            same = all(a == anon[0] for a in anon) and anon[0].startswith('a ')
            words.append(f"{vc.count(len(anon))} {anon[0][2:]}s" if same else f"{vc.count(len(anon))} other players")
        if len(words) <= 1:
            return ''.join(words)
        return ', '.join(words[:-1])+' and '+words[-1]

    # ---- the change of possession that started the chance (both sides)
    def _n_missed(self, e):
        """A ball played behind a running team-mate that the scoring team picked up (actions: facts['missed'],
        passing.behind): the pass lost it, so the passer is the one the moment is about, the team-mate who never had it
        is only its target; the pressure on the passer as they played it is said when an opponent was tight on them."""
        w, p = e['actor'], e['opponent']
        f = e['facts']
        m = f['missed']
        r = m['receiver']
        pair = f"x{e['t']:.2f}"
        press = self._press_on(p, e['t0'])
        tight = [k for _, k in press['tight']] if press else []
        recv = self.name(r) if self._known(r) else 'a team-mate'
        passer = self._who(p, start=True) if self._known(p) else f"A {self.tw(self.opp)} player"
        under = f", with {self._names(tight)} tight on them," if tight else ''
        obs_c = f"{passer}{under} played the ball behind {recv} as they ran, and {self.name(w)} picked it up."
        self._node(e, 'conceding', 'pass_behind', 'Pass behind the runner', 'TECHNICAL_EXECUTION_ERROR', obs_c,
                   interpretation="The ball went where the runner had been, not where they were going, so they couldn't take "
                                  "it in their stride and it ran loose.",
                   alternative="Play the pass a step in front of the runner, into the space they are running into.",
                   pointer='pass_in_front', value=.9, players=[p], related=[r, w], pair=pair,
                   draw={'focus': [(p, 'review'), (w, 'strength')], 'support': [r], 'ballPath': e['t0']-.3,
                         'relations': [(p, r, 'support', False)]},
                   details=[f"The ball passed {m['behindM']:.1f} m behind the runner at its closest ({m['closestM']:.1f} m from "
                            f"them), with them moving at {m['runnerMs']:.1f} m/s.",
                            f"The ball left the passer at about {f['leaveMs']:.0f} m/s." if f.get('leaveMs') else None])
        if tight:
            obs_s = (f"{self._cap(self._names(tight))} {'was' if len(tight) == 1 else 'were'} tight on {self.name(p)} as they "
                     f"played it, the pass went behind its runner, and {self.name(w)} picked up the loose ball.")
            self._node(e, 'scoring', 'loose_won', 'Pressed, and the loose ball won', 'SUCCESSFUL_TACTICAL_ACTION', obs_s,
                       interpretation='With the passer under pressure the pass went astray, and the first player to the '
                                      'loose ball had it.',
                       pointer='won_ball', value=.8, players=[w], related=[p]+tight, pair=pair,
                       draw={'focus': [(w, 'strength')], 'opponents': [p]})
        else:
            self._node(e, 'scoring', 'loose_won', 'First to the loose ball', 'SUCCESSFUL_TECHNICAL_ACTION',
                       f"{self._who(w, start=True)} picked up the ball after {self.tw(self.opp)}'s pass went behind its runner.",
                       interpretation='Reacted first when the ball came free.', pointer='won_ball', value=.75, players=[w],
                       related=[p], pair=pair, draw={'focus': [(w, 'strength')], 'opponents': [p]})

    def _n_interception(self, e):
        if e['team'] != self.team:
            return self._n_lost_back(e)
        if e['facts'].get('missed'):
            return self._n_missed(e)
        w, p = e['actor'], e['opponent']
        f = e['facts']
        target, ran_past = f.get('aimedAt'), f.get('ranPast')
        pair = f"x{e['t']:.2f}"
        passer = self._who(p, start=True) if self._known(p) else f"A {self.tw(self.opp)} player"
        if ran_past is not None:
            recv = self.name(ran_past) if self._known(ran_past) else 'the team-mate it was meant for'
            obs_s = f"{self._who(w, start=True)} picked up the ball after a {self.tw(self.opp)} pass ran past its target."
            obs_c = f"{passer}'s pass reached {recv} but ran on, and {self.name(w)} picked it up."
            self._node(e, 'conceding', 'pass_not_received', 'Pass not kept', 'TECHNICAL_EXECUTION_ERROR', obs_c,
                       interpretation="Either the pass was too strong or the first touch missed it. The contact itself "
                                      "can't be seen, so check it on the video.",
                       alternative='A softer pass, or a first touch that kills the ball, keeps possession here.', pointer='execution_soft',
                       value=.95, players=[ran_past, p], related=[w], pair=pair,
                       draw={'focus': [(ran_past, 'review'), (w, 'strength')], 'support': [p], 'ballPath': e['t0']-.4},
                       details=[f"The ball left the passer at about {f['leaveMs']:.0f} m/s and was seen on "
                                f"{round(100*(f.get('ballSeen') or 0))}% of the pass's frames." if f.get('leaveMs') else None])
        elif target is not None:
            lane = self._lane_covered(p, target, w, e['t0'])
            obs_c = f"{passer} tried to find {self.name(target)}, but {self.name(w)} read it and intercepted."
            obs_s = f"{self._who(w, start=True)} read the pass and intercepted it."
            if lane and self._other_options(p, e['t0'], exclude=target):
                cat, interp, alt, ptr = ('TACTICAL_DECISION_ERROR',
                                         'The interceptor was already standing in that passing lane, and other team-mates '
                                         'were free: a riskier choice than it needed to be.',
                                         'Check the lane before passing and pick the open team-mate.', 'decision')
            else:
                cat, interp, alt, ptr = ('UNDETERMINED',
                                         "The pass was cut out; the tracking can't tell whether the choice or the pass itself "
                                         'was the problem.', None, 'lost_unseen')
            self._node(e, 'conceding', 'pass_intercepted', 'Pass intercepted', cat, obs_c, interpretation=interp, alternative=alt,
                       pointer=ptr, value=.9, players=[p], related=[w, target], pair=pair,
                       draw={'focus': [(p, 'review'), (w, 'strength')], 'support': [target], 'ballPath': e['t0']-.2,
                             'relations': [(p, target, 'support', False)]})
        else:
            obs_c = f"{passer}'s ball went straight to {self.name(w)}."
            obs_s = f"{self._who(w, start=True)} took the ball as it came their way."
            self._node(e, 'conceding', 'ball_given_away', 'Ball played to the opponent', 'UNDETERMINED', obs_c,
                       interpretation="No team-mate was in that direction; whether it was a pass, a clearance or a miscued "
                                      "touch can't be told from the tracking.", pointer='lost_unseen', value=.7, players=[p],
                       related=[w], pair=pair, draw={'focus': [(p, 'review'), (w, 'strength')], 'ballPath': e['t0']-.2})
        self._node(e, 'scoring', 'interception_won', 'Interception', 'SUCCESSFUL_TECHNICAL_ACTION', obs_s,
                   interpretation='Read the pass, got into its path and took control of it.',
                   pointer='interception', value=.85, players=[w], related=[p], pair=pair,
                   draw={'focus': [(w, 'strength')], 'opponents': [p], 'ballPath': e['t0']-.2})

    def _n_lost_back(self, e):
        """The scoring team lost the ball during the window (before its own turnover): context for the start."""
        self._node(e, 'conceding', 'won_back', 'Ball won', 'SUCCESSFUL_TECHNICAL_ACTION',
                   f"{self._who(e['actor'], start=True)} won the ball from {self.name(e['opponent'])}.",
                   value=.3, players=[e['actor']], related=[e['opponent']], pausable=False)

    def _n_challenge(self, e):
        if e['team'] != self.team:
            return self._n_lost_back(e)
        w, p = e['actor'], e['opponent']
        pair = f"x{e['t']:.2f}"
        self._node(e, 'scoring', 'challenge_won', 'Ball won in a challenge', 'SUCCESSFUL_TECHNICAL_ACTION',
                   f"{self._who(w, start=True)} won the ball from {self.name(p)} in a challenge.",
                   interpretation='Won the duel and came away with the ball.', pointer='won_ball', value=.8, players=[w],
                   related=[p], pair=pair, draw={'focus': [(w, 'strength')], 'opponents': [p]})
        self._node(e, 'conceding', 'challenge_lost', 'Lost the ball in a challenge', 'UNDETERMINED',
                   f"{self._who(p, start=True)} lost the ball to {self.name(w)} in a challenge.",
                   interpretation="The contact can't be seen, so whether it was a strong tackle or a loose touch isn't clear.",
                   alternative='Protect the ball with your body as the opponent closes in, or release it before the challenge arrives.',
                   pointer='protect', value=.7, players=[p], related=[w], pair=pair,
                   draw={'focus': [(p, 'review'), (w, 'strength')]})

    def _n_loose(self, e):
        if e['team'] != self.team:
            return self._n_lost_back(e)
        if e['facts'].get('missed'):
            return self._n_missed(e)
        w, p = e['actor'], e['opponent']
        f = e['facts']
        pair = f"x{e['t']:.2f}"
        self._node(e, 'scoring', 'loose_won', 'First to the loose ball', 'SUCCESSFUL_TECHNICAL_ACTION',
                   f"{self._who(w, start=True)} got to the loose ball first.", interpretation='Reacted first when the ball came free.',
                   pointer='won_ball', value=.75, players=[w], related=[p], pair=pair, draw={'focus': [(w, 'strength')], 'opponents': [p]})
        how = f.get('how')
        if how == 'got_away':
            near = f.get('opponentNearM')
            self._node(e, 'conceding', 'ball_got_away', 'Ball got away', 'TECHNICAL_EXECUTION_ERROR',
                       f"The ball got away from {self.name(p)} with no opponent close by, and {self.name(w)} took it.",
                       interpretation="The touch left the ball too far away: a heavy touch or a miscontrol (the contact itself "
                                      "can't be seen).", alternative='Keep the ball close when receiving it and moving with it.',
                       pointer='control', value=.85, players=[p], related=[w], pair=pair, tier='inferred',
                       draw={'focus': [(p, 'review'), (w, 'strength')], 'ballPath': e['t0']-.3},
                       details=[f"The nearest opponent was {near:.0f} m away when the ball got away." if near is not None else None])
        else:
            why = {'contested': 'It came loose out of a challenge.', 'played': f"{self._who(p, start=True)} had played it.",
                   'unclear': "How it came loose isn't visible."}.get(how, "How it came loose isn't visible.")
            self._node(e, 'conceding', 'loose_lost', 'Loose ball lost', 'UNDETERMINED',
                       f"The ball came loose and {self.name(w)} got there first. {why}", pointer='lost_unseen', value=.55,
                       players=[p], related=[w], pair=pair, draw={'focus': [(w, 'strength')], 'opponents': [p]})

    def _n_won(self, e):
        if e['team'] != self.team:
            return self._n_lost_back(e)
        if e['facts'].get('missed'):
            return self._n_missed(e)
        w, p = e['actor'], e['opponent']
        pair = f"x{e['t']:.2f}"
        self._node(e, 'scoring', 'ball_won', 'Ball won', 'SUCCESSFUL_TECHNICAL_ACTION',
                   f"{self._who(w, start=True)} won the ball from {self.name(p)}.", pointer='won_ball', value=.65, players=[w],
                   related=[p], pair=pair, draw={'focus': [(w, 'strength')], 'opponents': [p]})
        self._node(e, 'conceding', 'possession_lost', 'Possession lost', 'UNDETERMINED',
                   f"{self._who(p, start=True)} lost the ball to {self.name(w)}; how isn't clear from the tracking.",
                   pointer='lost_unseen', value=.5, players=[p], related=[w], pair=pair, draw={'focus': [(p, 'review')]})

    def _n_change(self, e):
        if e['team'] != self.team:
            return None
        self._node(e, 'scoring', 'change_unseen', 'Ball won (out of sight)', 'UNDETERMINED',
                   f"{self.tw(self.team)} came away with the ball, but the moment it changed hands wasn't visible.",
                   value=.3, players=[e['actor']], related=[e['opponent']], pausable=False, tier='ambiguous')

    # ---- the attack
    # ---- crosses, cut-backs and the box
    def _wing(self, p):
        """' from the right' / ' from the left' of the scoring team (the half of the pitch's width p is in); '' when p is
        not placed or near the middle."""
        if p is None:
            return ''
        W = self.geo.W
        if abs(p[1]-W/2) < 3.0:
            return ''
        near = p[1] > W/2                       # the touchline at y = W: the right of a team attacking towards x = L
        right = near if self.geo.sign[self.team] > 0 else not near
        return ' from the right' if right else ' from the left'

    def _in_box(self, p):
        L, W = self.geo.L, self.geo.W
        # on the pitch side of the goal line (a ball in the net is not in the box)
        return p is not None and L-BOX_DEPTH_M <= self.geo.depth(self.team, p[0]) <= L+.3 and abs(p[1]-W/2) <= BOX_HALF_W

    def _delivered_into_box(self, t_kick, taker):
        """Whether the ball a restart put in play (at t_kick, by taker) went into the penalty area on its own flight: seen in
        the box before anyone else's spell began (with .3 s for the ball reaching his feet), or before the strike."""
        F = self.F
        nxt = min([s['t0'] for s in self.sp if s['t0'] > t_kick+.1 and s['key'] != taker] + [self.t_strike])
        t_end = min(nxt+.3, self.t_strike)
        return any(F.ball_seen[j] and np.isfinite(F.ball[j, 0]) and self._in_box(F.ball[j])
                   for j in range(F.frame_at(t_kick), F.frame_at(t_end)+1))

    def _left_fast(self, t_rel):
        """Whether the ball was seen moving PLAYED_MS or faster within DELIVERY_S after t_rel."""
        F = self.F
        k0 = F.frame_at(t_rel)
        ms = [float(F.ball_ms[k]) for k in range(k0, len(F.t)) if F.t[k]-t_rel <= DELIVERY_S and np.isfinite(F.ball_ms[k])]
        return bool(ms) and max(ms) >= PLAYED_MS

    def _delivery(self, p, q):
        """'cutback' or 'cross' for a ball from p to a team-mate at q in the penalty area (_pass_shape), or None."""
        if p is None or q is None or not self._in_box(q):
            return None
        L, W = self.geo.L, self.geo.W
        dp, dq = self.geo.depth(self.team, p[0]), self.geo.depth(self.team, q[0])
        lp, lq = abs(p[1]-W/2), abs(q[1]-W/2)
        if dp >= L-CUTBACK_M and dq <= dp+CUTBACK_FWD_M and lq <= CUTBACK_MID_M and lq <= lp-CUTBACK_IN_M:
            return 'cutback'
        if not self._in_box(p) and dp >= L-CROSS_ZONE_M and lp >= CROSS_WIDE_M and math.hypot(q[0]-p[0], q[1]-p[1]) >= 10.0:
            return 'cross'
        return None

    def _pass_shape(self, e):
        """'cutback' (from within CUTBACK_M of the goal line, no more than CUTBACK_FWD_M nearer it, to a team-mate in the
        penalty area near the middle and nearer it than the passer), 'cross' (from outside the penalty area, CROSS_WIDE_M or
        more from the middle in the last CROSS_ZONE_M, to a team-mate in it) or None, from where the passer and the receiver
        were placed; either one leaves the passer at pace (_left_fast)."""
        if e.get('receiver') is None:
            return None
        shape = self._delivery(self.pos(e['actor'], e['t0']), self.pos(e['receiver'], e['t1']))
        return shape if shape is not None and self._left_fast(e['t0']) else None

    def _n_cross_goal(self):
        """A goal no shooter was seen for (an own goal, a touch in a crowd at the post): when the scoring team's last ball
        left a player fast from wide (or from near the goal line), CROSS_GOAL_S or less before the goal, and went into the
        penalty area with nobody of the team at it after, that ball is how the goal came; who touched it last is not said
        (Bosnia 30:45: a cross from the left turned in by a defender, a Bosnia forward beside him)."""
        F, geo, team = self.F, self.geo, self.team
        last = next((s for s in reversed(self.sp) if s['team'] == team and s['t1'] <= self.t_strike+.1), None)
        if last is None or self.t_strike-last['t1'] > CROSS_GOAL_S or last['t1'] < self.t0:
            return
        p = F.at(last['key'], last['k1'], .6)
        if p is None or not self._left_fast(last['t1']):
            return
        if any(s['team'] != team and s['t0'] > last['t1'] and s['t0'] < self.t_strike-.05 and s['t1']-s['t0'] > CONTEST_SPELL_S
               for s in self.sp):
            return                                        # the defence had it in between: the goal came from something else
        after = [k for k in range(last['k1']+1, min(len(F.t)-1, F.frame_at(self.t_strike))+1)
                 if F.ball_seen[k] and np.isfinite(F.ball[k, 0])]
        inside = [k for k in after if self._in_box(F.ball[k])]
        if not inside:
            return
        # the word from where the ball went (its last place in the box before the strike, the shot's flight left out): pulled
        # back towards the middle from near the goal line, or crossed in from wide
        before = [k for k in inside if F.t[k] < self.t_strike-.05] or inside
        shape = self._delivery(p, tuple(F.ball[before[-1]]))
        if shape is None:
            return
        a = last['key']
        e = {'t': last['t1'], 't0': last['t1'], 't1': self.t_strike, 'tier': 'inferred', 'kind': shape,
             'facts': {'fromGoalM': round(geo.to_goal(team, p), 1), 'secondsToGoal': round(self.t_strike-last['t1'], 1),
                       'delivery': shape}}
        unclear = "who touched the ball last isn't clear in the tracking"
        if shape == 'cutback':
            title = 'The cut-back that led to the goal'
            obs = f"{self._who(a, start=True)} pulled the ball back from near the goal line into the middle, and the goal came from it ({unclear})."
            interp = 'Pulling it back from the goal line put the ball in front of goal, with the defenders facing their own goal.'
        else:
            title = 'The cross that led to the goal'
            obs = f"{self._who(a, start=True)} crossed{self._wing(p)} into the box, and the goal came from it ({unclear})."
            interp = 'A ball into that area makes defenders deal with it facing their own goal.'
        self._node(e, 'scoring', 'cross_goal', title, 'SUCCESSFUL_TACTICAL_ACTION', obs, interpretation=interp,
                   pointer='cross', value=.75, players=[a], draw={'focus': [(a, 'strength')], 'ballPath': last['t1']-.2},
                   details=[f"{'Pulled back' if shape == 'cutback' else 'Crossed'} from {geo.L-geo.depth(team, p[0]):.0f} m off the "
                            f"goal line{'' if shape == 'cutback' else ', out wide'}; the goal {self.t_strike-last['t1']:.1f} s later."])

    def _n_scramble(self):
        """A goal out of a scramble in the box (SCRAMBLE_S or more of the ball in the penalty area before the strike, both
        teams at it, nobody holding it longer than SCRAMBLE_HOLD_S): the scoring team kept it alive, paused on the last of its
        players other than the shooter to have it there, with the defenders around him (Bosnia 99:02: a Bosnia player kept
        the ball among three defenders in the six-yard box before it fell to the scorer). Who touched it last before the
        shooter is not said: in a crowd the tracking's holder is the nearest feet."""
        if self.shot is None or self.shot.get('actor') is None:
            return
        F, team = self.F, self.team
        k_s = F.frame_at(self.t_strike)
        k_from, outside = None, 0
        # never before a restart was played: the ball was dead (sightings in the box while it waited were not it)
        t_lo = self.t0 if self.restart is None else max(self.t0, float(self.restart['t1']))
        for k in range(k_s, max(0, F.frame_at(t_lo))-1, -1):
            if F.t[k] < t_lo:
                break
            if not (F.ball_seen[k] and np.isfinite(F.ball[k, 0])):
                continue
            if not self._in_box(F.ball[k]):
                outside += 1
                if outside >= 3:
                    break
                continue
            outside = 0
            k_from = k
        if k_from is None or self.t_strike-float(F.t[k_from]) < SCRAMBLE_S:
            return
        t_a = float(F.t[k_from])
        inside = [s for s in self.sp if s['t1'] > t_a and s['t0'] < self.t_strike-.05]
        if any(s['t1']-s['t0'] > SCRAMBLE_HOLD_S for s in inside):
            return
        shooter = self.shot['actor']
        mine = [s for s in inside if s['team'] == team and s['key'] != shooter and not s.get('inferred')]
        # both teams at the ball before it left the last of the scoring team's players to have it: a ball delivered
        # across a crowded box in one go is not a scramble, whoever it ran past (PSG v Bayern 77:13: a cut-back from the
        # right of the box ran past two defenders to the scorer at the far side)
        t_key = mine[-1]['t1'] if mine else self.t_strike
        teams = {s['team'] for s in inside if s['t0'] < t_key-.05} | {
            b['team'] for b in getattr(F, 'brushes', []) if t_a <= b['t0'] < t_key-.05}
        if teams != {'A', 'B'}:
            return
        secs = round(self.t_strike-t_a)
        tw = self.tw(team)
        if mine:
            m = mine[-1]
            around = set()
            for k in range(m['k0'], m['k1']+1):
                for q in F.people[k]:
                    if q['team'] == self.opp:
                        dn = _distance_of(F, k, q['key'])
                        if dn is not None and dn <= SCRAMBLE_NEAR_H:
                            around.add(q['key'])
            key, t = m['key'], m['t1']
            obs = (f"{tw} kept the ball alive in a crowded box: for about {secs} seconds it stayed among players of both teams. "
                   f"{self._who(key, start=True)} held on to it" + (f" among {vc.count(len(around), 'defender')}" if len(around) >= 2 else '')
                   + f", and it then fell to {self._who(shooter)}.")
            players, related = [key], [shooter]
            interp = ('Stayed composed with defenders all around and kept the ball instead of giving it up: the chance came '
                      'from it.' if len(around) >= 2 else 'Kept hold of the ball in a crowded box instead of giving it up: the '
                      'chance came from it.')
        else:
            around, key, t = set(), shooter, t_a+1.0
            obs = (f"{tw} kept the ball alive in a crowded box: for about {secs} seconds it stayed among players of both teams "
                   f"until it fell to {self._who(shooter)}.")
            players, related = [], [shooter]
            interp = 'Kept going for the loose ball in the box instead of letting the defence clear it: the chance came from it.'
        e = {'t': t, 't0': t_a, 't1': self.t_strike, 'tier': 'inferred', 'kind': 'scramble',
             'facts': {'seconds': secs, 'defendersAround': len(around)}}
        self._node(e, 'scoring', 'scramble', 'Kept the ball alive in the box', 'SUCCESSFUL_TECHNICAL_ACTION', obs,
                   interpretation=interp, pointer='box_presence', value=.7, players=players, related=related, t=t,
                   draw={'focus': [(key, 'strength')], 'opponents': sorted(around, key=str)[:3]},
                   details=[f"The ball in the penalty area for {self.t_strike-t_a:.1f} s before the shot, both teams at it."])

    def _n_pass(self, e):
        if e['team'] != self.team or (self.creation is not None and e['t'] < self.creation['t0']):
            return None
        shape = self._pass_shape(e)
        if self.moves is not None and (id(e) in self.moves.combo_events or
                                       (shape != 'cross' and any(p['event'] is e for p in self.moves.lone_passes()))):
            return None                                   # told with its run, or as a line-breaking pass (attack_moves)
        f = e['facts']
        fwd = f.get('forwardM')
        decisive = self._decisive is e
        if not decisive and shape != 'cross' and (fwd is None or fwd < PROGRESSIVE_M):
            return None
        a, r = e['actor'], e['receiver']
        to = self.name(r) if self._known(r) else 'a team-mate'
        kind, pointer, value = 'pass_decisive' if decisive else 'pass_forward', 'line_break', .8 if decisive else .6
        if shape == 'cross':
            # from wide into the penalty area: the ball into the danger area (Bosnia 39:00)
            title = 'The cross that set up the shot' if decisive else 'Cross into the box'
            obs = (f"{self._who(a, start=True)} crossed{self._wing(self.pos(a, e['t0']))} into the box to {to}"
                   + (', who went on to shoot.' if decisive else '.'))
            interp = 'That cross set up the shot.' if decisive else 'Got the ball into the box from wide, where the chance came from.'
            kind, pointer, value = ('pass_decisive' if decisive else 'cross'), 'cross', .8 if decisive else .75
        elif shape == 'cutback' and decisive:
            title = 'Cut-back that set up the shot'
            obs = f"{self._who(a, start=True)} pulled the ball back from near the goal line to {to} in the middle, who went on to shoot."
            interp = 'Pulling it back from the goal line gave a team-mate the ball in front of goal.'
            pointer = 'cross'
        elif decisive:
            title = 'The pass that set up the shot'
            obs = f"{self._who(a, start=True)} found {to}, who went on to shoot."
            interp = 'That pass set up the shot.'
        else:
            title = 'Forward pass'
            obs = f"{self._who(a, start=True)} played the ball forward to {to}."
            interp = 'That pass moved the attack up the pitch quickly.'
        self._node(e, 'scoring', kind, title, 'SUCCESSFUL_TACTICAL_ACTION', obs,
                   interpretation=interp, pointer=pointer, value=value, players=[a], related=[r],
                   draw={'focus': [(a, 'strength')], 'support': [r], 'ballPath': e['t0']-.2, 'relations': [(a, r, 'support', True)]},
                   details=[f"Cross: {f.get('metres') or 0:.0f} m, into the penalty area." if shape == 'cross' else
                            f"Cut-back: {f.get('metres') or 0:.0f} m, from {self.geo.to_goal(self.team, self.pos(a, e['t0'])):.0f} m "
                            f"from goal." if shape == 'cutback' and decisive else
                            f"Pass: {f.get('metres') or 0:.0f} m, {fwd:.0f} m towards goal." if fwd is not None else None])

    def _n_carry(self, e):
        if e['team'] != self.team or (self.creation is not None and e['t1'] < self.creation['t0']):
            return None
        f = e['facts']
        c = e['actor']
        fwd, metres, secs, passed, pr = f.get('forwardM') or 0, f.get('metres') or 0, f.get('seconds') or 0, f.get('passed') or [], f.get('pressureM')
        if f.get('unplaced'):
            last = self._decisive is e
            why = ('the tracking jumped on these frames' if f.get('unsteady') else 'the pitch was not placed on these frames')
            self._node(e, 'scoring', 'kept_ball', 'Kept the ball until the shot' if last else 'Kept the ball',
                       'SUCCESSFUL_TECHNICAL_ACTION',
                       f"{self._who(c, start=True)} kept the ball at their feet" + (' until the shot.' if last else '.'),
                       interpretation='Held on to it and made the moment to strike.' if last else 'Kept possession for the team.',
                       pointer='protect', value=.6 if last else .45, players=[c], t=e['t0']+min(1.0, .5*secs),
                       draw={'focus': [(c, 'strength')]}, tier='inferred',
                       details=[f"Had the ball for {secs:.1f} s; {why}, so how far it went is not measured."])
            return
        if fwd >= PROGRESSIVE_M or passed:
            to_goal = f.get('toGoalM')
            end = (' and into the box' if to_goal is not None and to_goal <= 16.5 else
                   ' to the edge of the box' if to_goal is not None and to_goal <= 25.0 else '')
            past = f", going past {self._names(passed)}," if passed else ''
            obs = f"{self._who(c, start=True)} carried the ball {'a long way towards goal' if fwd >= 20 else 'towards goal'}{past}{end}."
            title = 'Dribbled past a defender' if passed else 'Carried the ball forward'
            interp = ('Ran at the defence and went past the defender: that run created the chance.'
                      if passed else 'Ran with the ball into the open space in front of them, taking the attack forward.')
            self._node(e, 'scoring', 'carry_forward', title, 'SUCCESSFUL_TECHNICAL_ACTION', obs, interpretation=interp,
                       pointer='carry', value=.85 if passed else .7, players=[c], related=list(passed), t=self._carry_pause(e),
                       draw={'focus': [(c, 'strength')], 'opponents': list(passed)[:2], 'arrowsFrom': [(c, e['t0'])]},
                       details=[f"Carry: {metres:.0f} m ({fwd:.0f} m towards goal) in {secs:.1f} s, ending about "
                                f"{f.get('toGoalM', 0):.0f} m from goal."])
        elif pr is not None and secs >= 1.5 and self._kept_after(e) and \
                ((f.get('pressedS') or 0) >= KEPT_PRESS_S or (pr <= 1.5 and self._rode_challenge(e))):
            # an opponent tight on him for a good part of the spell (not only the challenge that ended it), or a challenge
            # he rode just before it (Bosnia 25:35: the defender got to the ball, Player 4 kept it and went on to shoot),
            # and the ball still his team's afterwards
            close = 'right on them' if pr < 1.0 else 'close by'
            self._node(e, 'scoring', 'kept_under_pressure', 'Kept the ball under pressure', 'SUCCESSFUL_TECHNICAL_ACTION',
                       f"{self._who(c, start=True)} held on to the ball with an opponent {close}.",
                       interpretation='Protected the ball until the next action was on.', pointer='protect', value=.6,
                       players=[c], t=e['t0'], draw={'focus': [(c, 'strength')]},
                       details=[f"Kept the ball {secs:.1f} s, an opponent within {KEPT_PRESS_M:.0f} m for {f['pressedS']:.1f} s "
                                f"of it (the nearest {pr:.1f} m away)."])

    def _kept_after(self, e):
        """Whether the carrier's team still had the ball after the spell of carry e: the strike came from him, or the
        next spell is the team's."""
        if self.shot is not None and self.shot.get('actor') == e['actor'] and -.3 <= self.t_strike-e['t1'] <= SHOT_HOLD_S+.5:
            return True
        nxt = next((s for s in self.sp if s['t0'] > e['t1']+.05), None)
        return nxt is not None and nxt['team'] == e['team'] and nxt['t0'] < self.t_strike+.3

    def _rode_challenge(self, e):
        """Whether an opponent's challenge on the carrier of carry e (a contest: the other team at the ball briefly, the
        ball back with him) came just before or during it."""
        return any(x['kind'] == 'contest' and x['team'] != e['team'] and x.get('opponent') == e['actor'] and
                   e['t0']-1.0 <= x['t'] <= e['t1'] for x in self.ev)

    def _n_contest(self, e):
        if e['team'] == self.team:
            return None
        d, a = e['actor'], e['opponent']
        self._node(e, 'conceding', 'challenge_not_won', 'Challenge did not win the ball', 'UNDETERMINED',
                   f"{self._who(d, start=True)} got to the ball as {self.name(a)} went on, but didn't win it.",
                   interpretation="The defender got there, but the attacker kept going; the contact itself can't be seen.",
                   value=.45, players=[d], related=[a], pausable=False)

    def _n_shot(self, e):
        s = e['actor']
        f = e['facts']
        dist = f.get('fromGoalM')
        where = vc.shot_range(dist)
        wh = f" {where}" if where else ''
        shot_detail = f"Shot from about {dist:.0f} m." if dist is not None else None
        if s is None:
            obs = f"{self.tw(self.team)} scored{wh}; the shooter isn't identified in the tracking."
            self._node(e, 'scoring', 'finish', 'The finish', 'UNDETERMINED', obs, value=.4, pausable=False, tier='ambiguous',
                       details=[shot_detail])
            return
        run = self._shooter_run
        lead = f" made {vc.run(run['gainM'])} towards goal and" if run is not None else ''
        r = self.restart
        if r is not None and r is self.creation and r['facts'].get('direct') and r['facts'].get('how') == 'set_piece':
            self._node(e, 'scoring', 'finish', 'Scored from the set piece', 'SUCCESSFUL_TECHNICAL_ACTION',
                       f"{self._who(s, start=True)} scored directly from the set piece{wh}: nobody else touched the ball between "
                       f"the kick and the goal.", interpretation='Scored straight from the set piece, with no second touch needed.', pointer='set_piece',
                       value=.7, players=[s], draw={'focus': [(s, 'strength')], 'ballPath': e['t']-.2}, details=[shot_detail])
            return
        near_detail = None
        first = ' first time' if f.get('firstTime') else ''
        if f.get('contested'):
            obs = f"{self._who(s, start=True)}{lead} scored{first}{wh} while {self._who(e.get('opponent'), func='defender')} was challenging."
            interp = 'Kept their composure and finished while a defender was closing them down.'
        else:
            at = next((r['facts'] for r in self.responses if r['kind'] == 'strike'), {})
            if at.get('nearestM') is not None and at['nearestM'] <= SHOT_CLOSE_M and at.get('nearest') is not None:
                obs = f"{self._who(s, start=True)}{lead} scored{first}{wh} with {self._who(at['nearest'], func='defender')} {vc.near(at['nearestM'])} them."
                interp = 'Got the shot away with a defender close by.'
                near_detail = f"Nearest defender at the strike {at['nearestM']:.1f} m."
            else:
                obs = f"{self._who(s, start=True)}{lead} scored{first}{wh}."
                interp = (f"Arrived at speed and finished it{wh}." if run is not None else f"Stayed composed and finished it{wh}.")
        # from the right place: close to the goal and near the middle (Bosnia 99:04, 39:01: first time from in front of goal)
        spot = f.get('fromGoalM') is not None and f['fromGoalM'] <= GOOD_SPOT_M and f.get('lateralM') is not None and \
            f['lateralM'] <= GOOD_SPOT_W
        spot_detail = None
        if spot:
            interp = ('Was in the right place, in front of goal, and hit it first time before the defence could block it.'
                      if first else 'Got into the right place, in front of goal, to finish.')
            spot_detail = (f"From {f['fromGoalM']:.0f} m out, "
                           + ('straight in front of goal' if f['lateralM'] < 2.0 else f"{f['lateralM']:.0f} m off the middle of the goal")
                           + (', first time.' if first else '.'))
            shot_detail = None
        self._node(e, 'scoring', 'finish', 'The finish', 'SUCCESSFUL_TECHNICAL_ACTION', obs, interpretation=interp,
                   pointer='finish' if not spot else 'box_presence', value=.65 if spot else .6, players=[s], related=[e.get('opponent')],
                   draw={'focus': [(s, 'strength')], 'opponents': [e.get('opponent')] if e.get('opponent') is not None else [],
                         'ballPath': e['t']-.2},
                   details=[shot_detail, spot_detail, near_detail,
                            f"Run before the shot: {run['gainM']:.0f} m towards goal." if run is not None else None])

    def _n_estimated_start(self):
        """The frames did not show the change of possession: the possession estimate's start of the attack, said as an
        estimate (never a pause, never a cause of its own)."""
        a = self.attack
        if a.get('kind') not in ('turnover', 'loss') or not _num(a.get('t0')) or not (self.t0-1.0 <= float(a['t0']) <= self.t_strike):
            return
        t = float(a['t0'])
        gain = a.get('gain') or {}
        won, lost = self.d.index_of.get(gain.get('wonBy')), self.d.index_of.get(gain.get('lostBy'))
        e = {'t': t, 't0': t, 't1': t, 'tier': 'ambiguous', 'facts': {'source': 'possession estimate'}}
        pair = f"e{t:.2f}"
        who_won = f", most likely through {self.name(won)}" if won is not None and self._known(won) else ''
        who_lost = f"; {self.name(lost)} probably had it last" if lost is not None and self._known(lost) else ''
        self._node(e, 'scoring', 'won_estimate', 'Ball won (estimate)', 'UNDETERMINED',
                   f"{self.tw(self.team)} won the ball around {self.clock(t)}{who_won}. That comes from PitchIQ's estimate of "
                   f"who had the ball: the moment itself wasn't visible.",
                   value=.3, players=[won], related=[lost], pausable=False, pair=pair, tier='ambiguous')
        self._node(e, 'conceding', 'lost_estimate', 'Ball lost (estimate)', 'UNDETERMINED',
                   f"{self.tw(self.opp)} lost the ball around {self.clock(t)}{who_lost}; how isn't visible in the tracking.",
                   value=.3, players=[lost], related=[won], pausable=False, pair=pair, tier='ambiguous')

    def _n_restart(self, e):
        """The scoring team's restart of a dead ball (Sequence._restart): the start of its play. What stopped play (a foul,
        the ball going out) is not visible, and neither the wall nor the goalkeeper is measured: no judgement of either."""
        if e['team'] != self.team:
            return None
        f = e['facts']
        k = e['actor']
        pair = f"r{e['t']:.2f}"
        if f.get('how') == 'throw_in':
            # a throw-in starts the play; told as a moment only when it went into the box and the goal came from it
            if f.get('intoBox'):
                self._node(e, 'scoring', 'throw_in', 'Long throw into the box', 'UNDETERMINED',
                           f"{self._who(k, start=True)} threw the ball into the box, and the goal came from it.",
                           interpretation='A long throw into the box works like a set piece: the goal came from it.',
                           pointer='set_piece', value=.6, players=[k], pair=pair, tier='inferred',
                           draw={'focus': [(k, 'strength')]})
            else:
                self._node(e, 'scoring', 'throw_in', 'Throw-in', 'UNDETERMINED',
                           f"{self._who(k, start=True)} took a throw-in.", value=.3, players=[k], pair=pair, pausable=False,
                           tier='inferred', details=[f"The ball in the thrower's hands for {f['carriedS']:.1f} s before the throw."])
            return
        still = f"The ball was still for {f['stillS']:.0f} s before it was played."
        if f.get('how') == 'goalkeeper':
            self._node(e, 'scoring', 'keeper_restart', 'Goalkeeper restart', 'UNDETERMINED',
                       f"{self._who(k, start=True)} held the ball and then restarted play.",
                       value=.4, players=[k], pair=pair, pausable=False, tier='inferred', details=[still])
            return
        # delivered into the box, the goal soon after (not scored directly): how the goal came (PSG v Bayern 85:49)
        into_box = not f.get('direct') and self.t_strike-e['t1'] <= CROSS_GOAL_S and self._delivered_into_box(e['t1'], k)
        f['intoBox'] = bool(into_box)
        # paused on the set-up (the ball still, the players in place), before the kick that the finish shows
        if f.get('corner'):
            # the ball at a corner flag: a corner kick (what won it is outside the play the review shows)
            self._node(e, 'scoring', 'set_piece', 'Corner', 'UNDETERMINED',
                       (f"{self._who(k, start=True)} took a corner"
                        + (" and put it into the box, where the goal came from it." if into_box else '.')),
                       interpretation=('A corner delivered into the box: the goal came from it, not from open play.' if into_box
                                       else 'The goal came from a corner, not from open play.'), pointer='corner', value=.6,
                       players=[k], pair=pair, tier='inferred', draw={'focus': [(k, 'strength')]}, t=max(e['t0'], e['t1']-2.0),
                       details=[still])
            self._node(e, 'conceding', 'set_piece_against', 'Corner against', 'UNDETERMINED',
                       f"{self.tw(self.opp)} defended a corner, and the goal came from it; the marking in the box isn't "
                       f"measured.", value=.4, pair=pair, pausable=False, tier='inferred')
            return
        self._node(e, 'scoring', 'set_piece', 'Set piece', 'UNDETERMINED',
                   (f"Play had stopped and the ball was still before {self.name(k)} took the set piece"
                    + (" and played it into the box, where the goal came from it" if into_box else '')
                    + "; what stopped play (a foul or the ball going out) isn't visible."),
                   interpretation=('A set piece delivered into the box: the goal came from it, not from open play.' if into_box
                                   else 'The goal came from a set piece, not from open play.'), pointer='set_piece', value=.6,
                   players=[k], pair=pair, tier='inferred', draw={'focus': [(k, 'strength')]}, t=max(e['t0'], e['t1']-2.0),
                   details=[still])
        self._node(e, 'conceding', 'set_piece_against', 'Set piece against', 'UNDETERMINED',
                   f"{self.tw(self.opp)} defended a set piece; how it was given away isn't visible, and the wall and the "
                   f"goalkeeper aren't measured.", value=.4, pair=pair, pausable=False, tier='inferred')

    def _n_penalty(self):
        """A penalty: the play that won it ends at the foul (not visible: who fouled whom is never said)."""
        t = self.end
        e = {'t': t, 't0': t, 't1': t, 'tier': 'inferred', 'facts': {}}
        last = next((s for s in reversed(self.sp) if s['team'] == self.team and s['t1'] <= t+.5), None)
        who = last['key'] if last is not None and t-last['t1'] <= 2.0 else None
        pair = f"p{t:.2f}"
        self._node(e, 'scoring', 'penalty_won', 'Penalty won', 'SUCCESSFUL_TACTICAL_ACTION',
                   (f"{self._who(who, start=True)} had the ball when play stopped for the penalty." if who is not None else
                    f"Play stopped for a penalty as {self.tw(self.team)} attacked the box."),
                   interpretation='Getting into the box with the ball forced the foul.', pointer='carry', value=.8,
                   players=[who], pair=pair, draw={'focus': [(who, 'strength')]} if who is not None else {})
        self._node(e, 'conceding', 'penalty_conceded', 'Penalty conceded', 'UNDETERMINED',
                   "A penalty was given; the contact itself can't be seen in the tracking, so review it on the video.",
                   alternative='In the box, stay on your feet and show the attacker away from goal.', value=.6,
                   related=[who], pair=pair)

    def _n_run(self, r):
        k = r['key']
        kinds = [w for w, on in (('beyond the last defender', r['beyond']), ('into space', r['space']),
                                 ('in support of the ball', r['support'])) if on]
        title = ('Run beyond the defence' if r['beyond'] else 'Run into space' if r['space'] else 'Supporting run')
        pace = vc.pace(r['speedMs'])
        obs = f"{self._who(k, start=True)} made {vc.run(r['gainM'])} towards goal" + (f" {pace}" if pace else '') + \
              (f", {' and '.join(kinds)}" if kinds else '') + '.'
        interp = ('Gave the ball carrier an option and stretched the defence.' if not r['received'] else
                  'The movement was rewarded: the ball came to the runner.')
        self._node({'t': r['t0'], 't0': r['t0'], 't1': r['t1'], 'tier': 'observed', 'facts': r}, 'scoring', 'run', title,
                   'SUCCESSFUL_TACTICAL_ACTION', obs, interpretation=interp, pointer='run', value=.55+.15*r['received']+.1*r['beyond'],
                   players=[k], t=r['t1'], draw={'focus': [(k, 'strength')], 'arrowsFrom': [(k, r['t0'])]},
                   pausable=bool(r['received']),          # a run the ball never came to: not a moment of the goal (_n_move)
                   details=[f"Run: {r['gainM']:.0f} m towards goal at {r['speedMs']:.1f} m/s."])

    # ---- Goal Analysis V4: attacking movement (attack_moves.py)
    def _n_combination(self, c):
        """A run and the pass that found it, one node paused at the release, with the defenders' side of it."""
        from . import attack_moves as am
        p, r = c['pass'], c['run']
        tx = am.combination_texts(self, c)
        tier = p['tier'] if p['tier'] in TIERS else 'inferred'
        sp = c['space'] or {}
        d = c['defending'] or {}
        opp = [x for x in ((d.get('marker') or {}).get('key'), (d.get('cover') or {}).get('key'), (d.get('stepped') or {}).get('key'),
                           (d.get('narrowed') or {}).get('key')) if x is not None]
        at_rel = p['receiverAtRelease']
        draw = {'focus': [(r['key'], 'strength'), (p['passer'], 'strength')], 'opponents': list(dict.fromkeys(opp))[:3],
                'arrowsFrom': [(r['key'], r['t0'])], 'space': sp.get('polygon') if c['quality']['spaceClaim'] else None,
                'passLine': (tuple(p['from']), tuple(p['to'])), 'defLine': list(p['lineKeys'])[:5],
                'runMarks': [m for m in (('run start', tuple(r['from'])), ('at the pass', tuple(at_rel) if at_rel else None),
                                         ('received', tuple(p['to']))) if m[1] is not None], 'pauseBefore': True}
        facts = {'combination': c['key'], 'timing': c['timing'], 'passKind': p['kind'], 'delivery': p['delivery'], 'runKinds': list(r['kinds']),
                 'space': sp.get('kind'), 'spaceInView': sp.get('inView'), 'laneOpen': p['laneOpen'], 'beyondLine': p['beyondLine'],
                 'separationM': p['separationM'], 'bypassed': len(p['bypassed']), 'releaseSeen': p['releaseSeen'],
                 'thirdMan': bool(c['thirdMan']), 'evidence': c['evidence'], 'quality': c['quality']}
        e = {'t': p['tRel'], 't0': r['t0'], 't1': p['tRec'], 'tier': tier, 'kind': 'combination', 'facts': facts}
        n = self._node(e, 'scoring', 'combination', tx['title'], 'SUCCESSFUL_TACTICAL_ACTION', tx['observed'], interpretation=tx['why'],
                       alternative=tx['better'], pointer=tx['pointer'], value=.9 if c['quality']['good'] else .7,
                       players=[r['key'], p['passer']], t=p['tRel'], draw=draw, pair=c['key'], tier=tier)
        n['attack'] = {'details': am.combination_details(self, c), 'evidence': c['evidence'], 'heading': 'Positive attacking action'}
        dt = am.defending_texts(self, c)
        if dt is not None:
            self._node(dict(e, kind=dt['kind'], facts={'combination': c['key'], 'defending': d}), 'conceding', dt['kind'], dt['title'],
                       dt['category'], dt['observed'], interpretation=dt['interpretation'], alternative=dt['alternative'],
                       pointer=dt['pointer'], value=.6 if CATEGORY_POLARITY.get(dt['category']) == 'negative' else .45,
                       players=dt['players'], related=[r['key']], t=p['tRel'], draw={'opponents': dt['players']}, pair=c['key'], tier=tier)

    def _n_move(self, r):
        """A run no pass found: praised for what it did (a good run can go unrewarded), and paused only when it changed
        the play (it drew a defender whose space a team-mate then used, or the runner got the ball straight after): a run
        that neither got the ball nor moved a defender did not lead to the goal (Bosnia 25:22, a full back's run between
        two defenders that the ball never went near; 38:44, a run before two passes back)."""
        from . import attack_moves as am
        tx = am.move_texts(self, r)
        f = r['facts']
        got = any(s['key'] == r['key'] and r['t1']-.1 <= s['t0'] <= r['t1']+1.5 for s in self.sp)
        effect = 'drew' in r['kinds'] or got
        opp = list(f.get('between') or [])+[x for x in (f.get('marker'), f.get('drew')) if x is not None]
        t = f.get('betweenT') or r['t1']
        draw = {'focus': [(r['key'], 'strength')], 'opponents': list(dict.fromkeys(opp))[:3], 'arrowsFrom': [(r['key'], r['t0'])],
                'runMarks': [('run start', tuple(r['from'])), ('run end', tuple(r['to']))]}
        e = {'t': t, 't0': r['t0'], 't1': r['t1'], 'tier': 'observed', 'facts': {'runKinds': list(r['kinds']), 'metres': r['metres'],
                                                                            'speedMs': r['speedMs'], 'topMs': r['topMs'],
                                                                            'markerStartM': f.get('markerStartM'),
                                                                            'markerEndM': f.get('markerEndM')}}
        n = self._node(e, 'scoring', 'move', tx['title'], 'SUCCESSFUL_TACTICAL_ACTION', tx['observed'], interpretation=tx['why'],
                       pointer=tx['pointer'], value=am.run_value(r) if effect else min(am.run_value(r), .4), players=[r['key']],
                       t=t, draw=draw, pausable=effect)
        n['attack'] = {'details': am.move_details(self, r), 'heading': 'Positive attacking action'}

    def _n_line_pass(self, p):
        """A through ball or a line-breaking pass with no run linked to it, paused at the release (a cross is told as a
        cross: _n_pass)."""
        from . import attack_moves as am
        if p.get('event') is not None and self._pass_shape(p['event']) == 'cross':
            return
        tx = am.line_pass_texts(self, p)
        draw = {'focus': [(p['passer'], 'strength'), (p['receiver'], 'strength')], 'opponents': list(p['bypassed'])[:3],
                'passLine': (tuple(p['from']), tuple(p['to'])), 'defLine': list(p['lineKeys'])[:5], 'pauseBefore': True}
        e = {'t': p['tRel'], 't0': p['tRel'], 't1': p['tRec'], 'tier': p['tier'] if p['tier'] in TIERS else 'inferred',
             'facts': {'passKind': p['kind'], 'bypassed': len(p['bypassed']), 'laneOpen': p['laneOpen'], 'beyondLine': p['beyondLine'],
                       'separationM': p['separationM'], 'releaseSeen': p['releaseSeen']}}
        n = self._node(e, 'scoring', 'line_pass', tx['title'], 'SUCCESSFUL_TACTICAL_ACTION', tx['observed'], interpretation=tx['why'],
                       pointer=tx['pointer'], value=.75 if p['kind'] in ('through', 'line_break') else .65, players=[p['passer']],
                       related=[p['receiver']], t=p['tRel'], draw=draw)
        n['attack'] = {'details': am.line_pass_details(self, p), 'heading': 'Positive attacking action'}

    # ---- the defenders
    def _r_responses(self, r):
        c = r['carrier']
        f = r['facts']
        fwd = f.get('forwardM') or 0
        first, cover = r.get('first'), r.get('cover')
        e = {'t': r['t0'], 't0': r['t0'], 't1': r['t1'], 'tier': r['tier'], 'facts': f}
        if first is None:
            rec = r.get('recovering') or []
            if fwd < PROGRESSIVE_M:
                return
            # said only when it was so (nobody of theirs in the corridor to goal, that corridor in view) and it mattered (the
            # carry ended within DANGER_M of goal): Bosnia 38:54, 'nobody goal-side' of a midfielder near halfway with
            # five defenders between him and the goal
            if f.get('goalSideInView') or f.get('corridorInView') is False or (f.get('toGoalM') or 0) > DANGER_M:
                return
            back = [x for x in rec if x['goalSideEnd']]
            nearest = r.get('nearest') or {}
            chase = ''
            if rec:
                chase = (f"; {vc.count(len(rec), 'defender')} chased back" +
                         (f" and {vc.count(len(back))} got goal-side again" if back else ', but none got back goal-side in time'))
            obs = (f"When {self.name(c)} set off with the ball, nobody from {self.tw(self.opp)} was between them and the goal"
                   f"{chase}.")
            self._node(e, 'conceding', 'no_goal_side', 'Nobody goal-side of the ball carrier', 'TACTICAL_ORGANIZATION_ERROR', obs,
                       interpretation='The ball carrier had a clear run at goal: with nobody in the way, the defence could only chase.',
                       alternative='Keep someone goal-side of the ball (or get back to that line first) so the carrier can be '
                                   'slowed down while team-mates recover.', pointer='recover', value=.8,
                       players=[x['key'] for x in rec[:2]], related=[c], t=self._carry_pause(r),
                       draw={'focus': [(c, 'strength')], 'opponents': [x['key'] for x in rec[:2]],
                             'arrowsFrom': [(x['key'], r['t0']) for x in rec[:2]]},
                       details=[f"No defender goal-side within {FIRST_M:.0f} m" +
                                (f"; the nearest was {nearest.get('startM', 0):.0f} m away and not goal-side" if nearest.get('key') is not None else '') +
                                f"; {len(rec)} chased back, {len(back)} got goal-side."])
            return
        fd = first['key']
        if first['beaten']:
            if cover is None:
                self._node(e, 'conceding', 'beaten_no_cover', 'Beaten with no cover behind', 'TACTICAL_ORGANIZATION_ERROR',
                           f"{self._who(fd, start=True)} was the last defender between {self.name(c)} and goal, got beaten, and "
                           f"nobody was covering behind.",
                           interpretation='One dribble beat the defence because the second defender was missing.',
                           alternative='The nearest team-mate drops in behind the defender who engages, so being beaten once '
                                       'does not open the way to goal.', pointer='cover', value=.9, players=[fd],
                           related=[c], t=self._carry_pause(r), draw={'focus': [(fd, 'review'), (c, 'strength')]})
            else:
                self._node(e, 'conceding', 'beaten_covered', 'Beaten one-on-one', 'UNDETERMINED',
                           f"{self._who(fd, start=True)} faced {self.name(c)} and was beaten, with {self.name(cover['key'])} "
                           f"covering behind.",
                           interpretation="The cover was there: credit the attacker's dribble.", value=.5, players=[fd],
                           related=[c, cover['key']], t=self._carry_pause(r), pausable=False)
            return
        if first['pressed'] and first['stayedGoalSide']:
            self._node(e, 'conceding', 'pressed_carrier', 'Pressed the ball carrier', 'SUCCESSFUL_TACTICAL_ACTION',
                       f"{self._who(fd, start=True)} closed {self.name(c)} down and stayed goal-side.",
                       interpretation='Good first-defender work: pressure while staying between the ball and goal.',
                       pointer='press_carrier', value=.5, players=[fd], related=[c], t=self._carry_pause(r), pausable=False,
                       details=[f"Closed to {first['nearestM']:.0f} m."])
            return
        if fwd >= 10.0 and first['nearestM'] > NOT_PRESSED_M:
            self._node(e, 'conceding', 'carrier_not_pressed', 'Ball carrier not pressed', 'TACTICAL_ORGANIZATION_ERROR',
                       f"{self._who(c, start=True)} carried the ball forward and the nearest defender goal-side, "
                       f"{self.name(fd)}, never got close.",
                       interpretation='Without pressure the carrier could keep running at the defence.',
                       alternative='The nearest defender steps out to slow the carrier down while team-mates recover, with a '
                                   'second player covering behind.', pointer='press_carrier', value=.75, players=[fd], related=[c],
                       t=self._carry_pause(r), pausable=(f.get('toGoalM') or 0) <= DANGER_M,
                       draw={'focus': [(fd, 'review'), (c, 'strength')], 'relations': [(fd, c, 'opponent', False)]},
                       details=[f"Carried {fwd:.0f} m towards goal; the nearest goal-side defender came no closer than "
                                f"{first['nearestM']:.0f} m."])

    def _r_strike(self, r):
        f = r['facts']
        s = r['carrier']
        could = [k for k in f.get('couldClose') or [] if k != f.get('challenger')]
        if f.get('contested') or f.get('nearestM') is None or f['nearestM'] <= SHOT_CLOSE_M or not could:
            return
        e = {'t': r['t0'], 't0': r['t0'], 't1': r['t1'], 'tier': 'inferred', 'facts': f}
        self._node(e, 'conceding', 'shot_not_closed', 'Shooter not closed down', 'TACTICAL_ORGANIZATION_ERROR',
                   f"Nobody was close to {self.name(s)} at the shot, and {self._names(could[:2])} had time to get closer in the "
                   f"two seconds before.",
                   interpretation='The shooter had time and space to pick the finish.',
                   alternative='Close the shooter down early and block the line to goal.', pointer='close_shooter', value=.7,
                   players=could[:2], related=[s], draw={'focus': [(s, 'strength')], 'opponents': could[:2]},
                   details=[f"Nearest defender at the shot {f['nearestM']:.0f} m."])

    def _r_exposure(self, r):
        f = r['facts']
        if not f.get('exposed') or getattr(self, '_counter_told', False):
            return                       # a counter's start says the shape behind the ball itself (_counter_start)
        e = {'t': r['t0'], 't0': r['t0'], 't1': r['t1'], 'tier': 'observed', 'facts': f}
        self._node(e, 'conceding', 'caught_short', 'Caught short when the ball was lost', 'TACTICAL_ORGANIZATION_ERROR',
                   f"When the ball was lost, none of {self.tw(self.opp)}'s players in view were goal-side near the ball.",
                   interpretation='The team was not balanced behind the ball when possession changed.',
                   alternative='Keep two players behind the ball while attacking, one of them central.', pointer='rest_defence',
                   value=.7, related=[r['carrier']], draw={'focus': [(r['carrier'], 'strength')]},
                   details=[f"{f['goalSide']} of the {f['inView']} players in view were goal-side; none within {EXPOSED_M:.0f} m of the ball."])

    # ---- helpers of the judgements
    def _carry_pause(self, e):
        """Where a carry is paused on: early enough to see the defenders around the carrier, late enough that the run has
        begun (its path is drawn up to there)."""
        return float(e['t0'])+min(1.5, .4*max(0.0, float(e['t1'])-float(e['t0'])))

    def _lane_covered(self, passer, target, interceptor, t):
        a, b, w = self.pos(passer, t), self.pos(target, t), self.pos(interceptor, t)
        if a is None or b is None or w is None:
            return False
        ax, ay, bx, by = a[0], a[1], b[0], b[1]
        L2 = (bx-ax)**2+(by-ay)**2
        if L2 < 1e-6:
            return False
        u = max(0.0, min(1.0, ((w[0]-ax)*(bx-ax)+(w[1]-ay)*(by-ay))/L2))
        return math.hypot(w[0]-(ax+u*(bx-ax)), w[1]-(ay+u*(by-ay))) <= 2.5

    def _other_options(self, passer, t, exclude=None):
        """Team-mates of the passer 5-25 m away with no opponent within 2.5 m of the line to them at the release."""
        k = self.F.frame_at(t)
        a = self.pos(passer, t)
        if a is None:
            return False
        team = next((p['team'] for p in self.F.people[k] if p['key'] == passer), None)
        opps = [(p['x'], p['y']) for p in self.F.people[k] if p['team'] != team and p['x'] is not None]
        for p in self.F.people[k]:
            if p['team'] != team or p['key'] in (passer, exclude) or p['x'] is None:
                continue
            d = _dist(a, (p['x'], p['y']))
            if not 5.0 <= d <= 25.0:
                continue
            free = True
            for o in opps:
                L2 = d*d
                u = max(0.0, min(1.0, ((o[0]-a[0])*(p['x']-a[0])+(o[1]-a[1])*(p['y']-a[1]))/L2))
                if math.hypot(o[0]-(a[0]+u*(p['x']-a[0])), o[1]-(a[1]+u*(p['y']-a[1]))) <= 2.5:
                    free = False
                    break
            if free:
                return True
        return False

    # ---- phases, edges, consequences
    def _decisive_event(self):
        """The action that made the chance: the pass to the shooter in the DECISIVE_S before the strike, else the shooter's
        carry ending close to the strike, else the last carry or pass of the scoring team before it."""
        if self.shot is None:
            return None
        s = self.shot['actor']
        best = None
        for e in self.ev:
            if e['t'] > self.t_strike or e['team'] != self.team:
                continue
            if e['kind'] == 'pass' and e['receiver'] == s and self.t_strike-e['t1'] <= DECISIVE_S:
                best = e
            elif e['kind'] == 'carry' and e['actor'] == s and self.t_strike-e['t1'] <= 2.5 and \
                    ((e['facts'].get('forwardM') or 0) >= PROGRESSIVE_M or e['facts'].get('passed') or
                     (e['facts'].get('unplaced') and self.t_strike-e['t1'] <= 1.0)):
                best = e if best is None or best['kind'] != 'pass' else best
        return best

    def _phase(self, n):
        if n['kind'] == 'finish' or n['kind'] in ('shot_not_closed', 'cross_goal'):
            return 'finish'
        if n['kind'] == 'scramble':
            return 'decisive' if self._decisive is None else 'development'
        c = self.creation
        d = self._decisive
        if c is not None and n['t'] < c['t0']-.05:
            return 'initial'
        # both sides of the turnover (a pair of one ball action: never a V4 combination, whose release can be the very moment
        # an unseen change is dated at)
        if c is not None and (abs(n['t']-c['t']) <= .3 and ((n['pair'] is not None and n['source'] in TURNOVERS) or
                                                           n['kind'] == 'change_unseen') or
                              (c['kind'] == 'restart' and n['source'] == 'restart')):
            return 'creation'
        if d is not None and d['t0']-.3 <= n['t'] <= d['t1']+.3 and n['kind'] in ('carry_forward', 'pass_decisive', 'beaten_no_cover',
                                                                                   'no_goal_side', 'carrier_not_pressed', 'beaten_covered',
                                                                                   'kept_ball', 'combination', 'line_pass', 'run_tracked',
                                                                                   'run_not_tracked', 'stepped_out', 'no_cover',
                                                                                   'run_outpaced'):
            return 'decisive'
        if n['kind'] in ('caught_short', 'won_estimate', 'lost_estimate'):
            return 'creation'
        return 'development'

    def _clause(self, n):
        """A node as a clause of the overview ('a through ball', 'the cut-back that set up the shot')."""
        if n['kind'] == 'line_pass':
            return {'through': 'a through ball', 'between_lines': 'a pass between the lines'}.get(n['facts'].get('passKind'),
                                                                                                 'a line-breaking pass')
        if n['kind'] == 'pass_decisive' and n['title'].startswith('Cut-back'):
            return 'the cut-back that set up the shot'
        if n['kind'] == 'pass_decisive' and n['title'].startswith('The cross'):
            return 'the cross that set up the shot'
        if n['kind'] == 'cross_goal' and n['facts'].get('delivery') == 'cutback':
            return 'a ball pulled back from near the goal line'
        return CLAUSE.get(n['kind'], n['title'].lower())

    def phase_label(self, key):
        """A phase's label; a goal from a counter-attack starts 'How the counter-attack started'."""
        c = self.counter()
        if key == 'creation' and c and c.get('kind') in ct.KINDS:
            return 'How the counter-attack started' if c['kind'] == 'counter_attack' else 'How the ball was won back'
        return PHASE_LABELS.get(key, key)

    def _phases(self):
        out = []
        for key in ('initial', 'creation', 'development', 'decisive', 'finish'):
            label = self.phase_label(key)
            ns = [n for n in self.nodes if n['phase'] == key]
            if not ns:
                continue
            out.append({'key': key, 'label': label, 't0': round(min(n['t0'] for n in ns), 2), 't1': round(max(n['t1'] for n in ns), 2),
                        'nodes': [n['id'] for n in ns]})
        return out

    def _edges(self):
        """('then') between consecutive nodes of the scoring team's possession; ('led to') when the same player carries on
        or the next action is by the player who won or received the ball; ('response') from a defender's node to the
        attacking action it answered."""
        out = []
        att = [n for n in self.nodes if n['side'] == 'scoring']
        for a, b in zip(att, att[1:]):
            kind = 'led_to' if (a['players'] and b['players'] and a['players'][0] == b['players'][0]) or \
                (a['related'] and b['players'] and b['players'][0] in a['related'] and a['kind'].startswith('pass')) else 'then'
            out.append({'from': a['id'], 'to': b['id'], 'kind': kind})
        for d in (n for n in self.nodes if n['side'] == 'conceding'):
            if d['pair'] is not None:
                twin = next((n for n in att if n['pair'] == d['pair']), None)
                if twin is not None:
                    out.append({'from': d['id'], 'to': twin['id'], 'kind': 'same_action'})
                continue
            target = min(att, key=lambda n: abs(n['t']-d['t']), default=None)
            if target is not None and abs(target['t']-d['t']) <= 1.0:
                out.append({'from': d['id'], 'to': target['id'], 'kind': 'response'})
        return out

    def _consequence(self, n):
        later = [m for m in self.nodes if m['t'] > n['t']+.2 and m['side'] == 'scoring' and m['pausable']]
        t_goal = self.t_strike
        tail = f"{self.tw(self.team)} scored {max(0.0, t_goal-n['t']):.0f} s later." if n['kind'] != 'finish' else None
        if not later or n['kind'] == 'finish':
            return tail
        nxt = later[0]
        who = f" by {self.name(nxt['players'][0])}" if nxt['players'] else ''
        return f"What followed: {nxt['title'].lower()}{who}. " + (tail or '')

    # ================================================================ key moments: distinct, both sides, the whole sequence
    def moments(self, limit=4):
        """The key moments (see the module doc): groups of nodes (the two sides of one action, or a defender's response
        and the attacking action it answered at the same time) scored by phase, evidence and coaching value; the creation
        and the decisive action first when their evidence holds, then the best improvement for the conceding team and
        the best positive of the scoring team not already in, then the rest by value; MOMENT_GAP_S apart, no kind twice."""
        groups = []
        used = set()
        # the play before a dead ball the scoring team restarted is another passage of play (a stoppage between): not paused on
        # (nor is the play before the conceding team last won the ball: build)
        cut = self.creation['t0']-.05 if self.creation is not None and self.creation['kind'] == 'restart' else None
        pausable = [n for n in self.nodes if n['pausable'] and (cut is None or n['t'] >= cut)]
        for n in pausable:
            if n['id'] in used:
                continue
            members = [n]+[m for m in pausable if m is not n and m['id'] not in used and
                           ((n['pair'] is not None and m['pair'] == n['pair']) or
                            (m['side'] != n['side'] and abs(m['t']-n['t']) <= .35))]
            for m in members:
                used.add(m['id'])
            primary = max(members, key=lambda m: m['value'])
            value = max(m['value'] for m in members)*TIER_W[min((m['tier'] for m in members), key=TIERS.index)] * \
                PHASE_W.get(primary['phase'], .6)
            groups.append({'members': members, 'primary': primary, 'value': value, 't': primary['t'], 'phase': primary['phase']})
        chosen = []

        def take(g):
            if g is None or g in chosen or len(chosen) >= limit:
                return
            if any(abs(g['t']-c['t']) < (MOMENT_GAP_FINISH_S if 'finish' in (g['phase'], c['phase']) else MOMENT_GAP_S)
                   for c in chosen):
                return
            if any(c['primary']['kind'] == g['primary']['kind'] for c in chosen):
                return
            if min((m['tier'] for m in g['members']), key=TIERS.index) == 'ambiguous' and g['phase'] != 'finish':
                return
            chosen.append(g)
        by = sorted(groups, key=lambda g: -g['value'])
        take(next((g for g in by if g['phase'] == 'creation'), None))
        # a counter's transition (_transition): how the counter got going, straight after how it started
        take(next((g for g in by if any(m['kind'] == 'transition' for m in g['members'])), None))
        take(next((g for g in by if g['phase'] == 'decisive'), None))
        take(next((g for g in by if any(m['kind'] in ('finish', 'cross_goal') and m['tier'] != 'ambiguous' and m['category'] != 'UNDETERMINED'
                                         for m in g['members'])), None))
        take(next((g for g in by if any(m['side'] == 'conceding' and CATEGORY_POLARITY.get(m['category']) == 'negative'
                                         for m in g['members'])), None))
        take(next((g for g in by if any(m['side'] == 'scoring' and CATEGORY_POLARITY.get(m['category']) == 'positive'
                                         for m in g['members'])), None))
        for g in by:
            if g['value'] >= MIN_MOMENT_VALUE:
                take(g)
        # the finish, when there is room and something about it was seen (the shooter at least)
        fin = next((g for g in by if any(m['kind'] in ('finish', 'cross_goal') and m['tier'] != 'ambiguous' for m in g['members'])), None)
        take(fin)
        chosen.sort(key=lambda g: g['t'])
        return chosen

    # ================================================================ the report's sections
    def sections(self, chosen, band='intermediate', pointers=None, clock=None):
        """The goal report (see the module doc): overview, how the chance started, how it developed, the decisive action,
        what the scoring team did well, what the conceding team could improve, coaching pointers. Each section reads
        different nodes or a different side of them (the observation in the narrative, the interpretation in the lists),
        so no sentence repeats."""
        tw = self.tw
        nodes = self.nodes
        by_phase = {p: [n for n in nodes if n['phase'] == p] for p in ('initial', 'creation', 'development', 'decisive', 'finish')}

        def first(ns, side=None, pausable=True):
            return next((n for n in ns if (side is None or n['side'] == side) and (n['pausable'] or not pausable)), None)

        crea_s, crea_c = first(by_phase['creation'], 'scoring'), first(by_phase['creation'], 'conceding')
        seen_change = [n for n in by_phase['creation'] if n['kind'] not in ('won_estimate', 'lost_estimate')]
        crea_any = crea_s or first(seen_change, 'scoring', pausable=False)
        deci = first(by_phase['decisive'], 'scoring') or first(by_phase['decisive'])
        deci_c = first(by_phase['decisive'], 'conceding')
        fin = first(by_phase['finish'], 'scoring', pausable=False)
        ck = clock or (lambda t: f"{int(t//60)}:{int(t % 60):02d}")
        # the overview: the chain in a few sentences, by the nodes' clauses (the sections and the moments carry the detail)
        est_c = next((n for n in by_phase['creation'] if n['kind'] == 'lost_estimate'), None)
        est_s = next((n for n in by_phase['creation'] if n['kind'] == 'won_estimate'), None)
        cnt = self.counter()
        if cnt and cnt.get('kind') in ct.KINDS:
            # a counter-attack (counter.py) is named first: what the attack was, then how it started
            out = [f"{tw(self.team)} scored from {ct.describe(cnt, tw(self.team), tw(self.opp))} at {ck(self.t_strike)}, "
                   f"{max(1, round(cnt['seconds'])):.0f} seconds after winning the ball."]
        else:
            out = [f"{tw(self.team)} scored at {ck(self.t_strike)}."]
        cs = (crea_c or {}).get('facts', {}).get('counterStart') if crea_c is not None else None
        thr = next((n for n in by_phase['creation'] if n['kind'] == 'throw_in' and n['side'] == 'scoring'), None)
        if crea_s is not None and crea_s['kind'] == 'set_piece':
            if self.restart is not None and self.restart['facts'].get('corner'):
                out.append(f"It came from a corner taken at {ck(crea_s['t1'])}.")
            else:
                out.append(f"It came from a set piece taken at {ck(crea_s['t1'])}; what stopped play isn't visible.")
        elif thr is not None:
            out.append(f"It came from a throw-in taken at {ck(thr['t'])}.")
        elif cs:
            # a counter's start (_counter_start): the loss it came from, where and how
            out.append(f"It started at {ck(crea_c['t'])}, when {tw(self.opp)} lost the ball"
                       + (f" {cs['where']}" if cs.get('where') else '')
                       + (' with a pass behind its runner' if cs.get('missed') else ' under pressure' if cs.get('pressed') else '')
                       + (f" after their {ct.SET_PIECE_WORDS[cs['afterSetPiece']]}" if cs.get('afterSetPiece') in ct.SET_PIECE_WORDS else '')
                       + '.')
        elif crea_c is not None and CATEGORY_POLARITY.get(crea_c['category']) == 'negative':
            out.append(f"It started at {ck(crea_c['t'])}, when {tw(self.opp)} lost the ball: "
                       f"{self._clause(crea_c)}.")
        elif crea_any is not None and crea_any['kind'] == 'change_unseen' and est_c is None:
            out.append(f"It started when {tw(self.team)} won the ball around {ck(crea_any['t'])}, though the moment itself "
                       f"wasn't visible.")
        elif crea_any is not None and crea_any['kind'] in WON_HOW:
            out.append(f"It started at {ck(crea_any['t'])}, when {tw(self.team)} won the ball{WON_HOW[crea_any['kind']]}.")
        elif est_c is not None:
            out.append(f"It started when {tw(self.opp)} lost the ball around {ck(est_c['t'])}, by PitchIQ's estimate; the "
                       f"moment itself wasn't visible.")
        else:
            # a stoppage in the replay with nothing seen after it but the scoring team's attack: it began at the restart
            # (Bosnia 99:04, a short corner after a long wait the match state was unsure of)
            back = max((float(b) for a, b in self.stoppages if float(b) <= self.t_strike-.3), default=None)
            out.append(f"It started when play restarted around {ck(back)}; which restart it was isn't clear from the tracking."
                       if back is not None else f"{tw(self.team)} already had the ball when the replay begins.")
        tr = getattr(self, 'transition', None)
        if cs and tr:
            # a counter's transition (_transition): how it got going, in one sentence
            out.append(f"{self._cap(self.name(tr['runner']))} broke forward at once and {self.name(tr['passer'])} found them"
                       + (f", with {vc.count(tr['brokeForward'])} {tw(self.team)} players running forward within "
                          f"{vc.count(int(TRANSITION_COUNT_S))} seconds of the win" if tr['brokeForward'] >= 3 else '') + '.')
        elif cs and (cs.get('brokeForward') or 0) >= 3:
            out.append(f"{self._cap(vc.count(cs['brokeForward']))} {tw(self.team)} players broke forward within "
                       f"{vc.count(int(TRANSITION_COUNT_S))} seconds of the win.")
        dev_top = sorted((n for n in by_phase['development'] if n['pausable'] and n['side'] == 'scoring' and n['tier'] != 'ambiguous'
                          and not (cs and tr and n is tr['node'])),           # (the transition has its sentence above)
                         key=lambda n: -n['value'])[:3]
        if dev_top:
            by_clause = {}
            for n in sorted(dev_top, key=lambda n: n['t']):
                by_clause.setdefault(self._clause(n), []).append(ck(n['t']))
            parts = [f"{c} ({ts[0]})" if len(ts) == 1 else f"{PLURAL.get(c, c+' (more than once)')} ({', '.join(dict.fromkeys(ts))})"
                     for c, ts in by_clause.items()]
            out.append('The attack went on with ' + (', '.join(parts[:-1])+' and '+parts[-1] if len(parts) > 1 else parts[0]) + '.')
        if deci is not None:
            extra = f", with {self._clause(deci_c)}" if deci_c is not None and deci_c is not deci else ''
            dc = self._clause(deci)
            if dev_top and dc in by_clause and dc.startswith('a '):
                dc = 'another '+dc[2:]          # BAR-RMA 63:09: 'a run and a pass into it' in both sentences
            out.append(f"It was decided by {dc} ({ck(deci['t'])}){extra}.")
        if fin is not None and fin['kind'] == 'cross_goal':
            out.append(f"The goal came from {self._clause(fin)} ({ck(fin['t'])}).")
        elif fin is not None and fin['category'] != 'UNDETERMINED' and fin['facts'].get('contested'):
            out.append('The shot was taken under a challenge.')
        overview = ' '.join(out)
        # how it started: the turnover's two sides as seen; when the change itself was out of sight, one account of it
        # (the possession estimate's when there is one: who last had the ball), never the same change twice
        estimates = [n['observed'] for n in (est_c, est_s) if n is not None]
        narrated = set()
        if crea_s is not None or crea_c is not None:
            told = [n for n in (crea_c, crea_s) if n is not None]
            started = [f"{n['observed']} {n['interpretation'] or ''}".strip() for n in told]
            narrated |= {n['id'] for n in told}
        elif self.creation is not None:
            started = estimates or ([crea_any['observed']] if crea_any is not None else []) or \
                [f"{tw(self.team)} won the ball at {ck(self.creation['t'])}."]
        else:
            started = estimates or [f"{tw(self.team)} had the ball from the start of the reviewed window; how it was won is before it."]
        dev = []
        for n in sorted((n for n in by_phase['development'] if n['pausable'] and n['tier'] != 'ambiguous'),
                        key=lambda n: (n['side'] != 'scoring', -n['value'])):       # the attack told from the attack
            # one account per action: its two sides (or a defender's answer to it at the same moment) are one event
            if any((n['pair'] is not None and m['pair'] == n['pair']) or (m['side'] != n['side'] and abs(m['t']-n['t']) <= .35)
                   for m in dev):
                continue
            dev.append(n)
        developed = [n['observed'] for n in dev[:4]]
        developed.sort(key=lambda s: next((n['t'] for n in dev if n['observed'] == s), 0.0))
        deci_ns = [n for n in by_phase['decisive'] if n['pausable']]
        decisive = [f"{n['observed']} {n['interpretation'] or ''}".strip() for n in deci_ns]
        narrated |= {n['id'] for n in deci_ns}
        # the two lists judge the attack that led to the goal (from its turnover on: an exchange before it that was won
        # straight back is not part of it); a node the narrative above already tells is named, not told again
        attack = [n for n in nodes if n['phase'] != 'initial' and n['tier'] != 'ambiguous']
        well = sorted((n for n in attack if n['side'] == 'scoring' and CATEGORY_POLARITY.get(n['category']) == 'positive'),
                      key=lambda n: -n['value'])
        improve = sorted((n for n in attack if n['side'] == 'conceding' and
                          (CATEGORY_POLARITY.get(n['category']) == 'negative' or (n['category'] == 'UNDETERMINED' and n['alternative']))),
                         key=lambda n: -n['value'])
        well_txt = []
        for n in well[:4]:
            who = f" ({self.name(n['players'][0])})" if n['players'] else ''
            well_txt.append(f"{n['title']}{who} at {ck(n['t'])}: described above." if n['id'] in narrated else
                            f"{n['title']}{who}: {n['interpretation'] or n['observed']}")
        improve_txt = []
        for n in improve[:4]:
            told = n['id'] in narrated
            text = f"{n['title']} ({ck(n['t'])})"
            if not told:
                text += f": {n['interpretation'] or n['observed']}"
            if n['alternative']:
                text += (' Better: ' if not told else ': ')+n['alternative']
            elif told:
                text += ': described above.'
            improve_txt.append(text)
        if not improve_txt:
            unclear = next((n for n in attack if n['side'] == 'conceding' and n['category'] == 'UNDETERMINED'), None)
            if unclear is not None and unclear['kind'] == 'set_piece_against' and self.restart is not None and \
                    self.restart['facts'].get('corner'):
                improve_txt = ['How the corner was conceded is outside the replay, and the marking in the box is not measured: '
                               'check it on the video.']
            elif unclear is not None and unclear['kind'] == 'set_piece_against':
                improve_txt = ['How the set piece was given away is not visible, and the wall and the goalkeeper are not '
                               'measured: check them on the video.']
            elif unclear is not None:
                improve_txt = [f"No mistake by the conceding team could be confirmed from the tracking. {unclear['title']} at "
                               f"{ck(unclear['t'])}: not clear enough to judge, so check it on the video."]
            else:
                improve_txt = ['No clear mistake by the conceding team was measured in this sequence: credit the attack.']

        def unique(xs):
            kept = []
            for x in xs:
                if x not in kept:
                    kept.append(x)
            return kept
        started, developed, decisive, well_txt, improve_txt = (unique(started), unique(developed), unique(decisive),
                                                                unique(well_txt), unique(improve_txt))
        out_pointers = []
        seen = set()
        table = pointers or {}
        for n in [g['primary'] for g in chosen]+well[:2]+improve[:2]:
            k = n.get('pointer')
            if not k or (n['side'], k) in seen or k not in table:
                continue
            seen.add((n['side'], k))
            text = table[k].get(band) or table[k].get('intermediate')
            if text and sum(1 for x in out_pointers if x['side'] == n['side']) < 2:
                out_pointers.append({'side': n['side'], 'team': n['team'], 'text': text, 'kind': k})
        return {'overview': overview, 'howStarted': started, 'howDeveloped': developed, 'decisive': decisive,
                'scoringWell': well_txt, 'concedingImprove': improve_txt, 'pointers': out_pointers,
                'attacking': self._attacking_sections(ck)}

    def _attacking_sections(self, ck):
        """Goal Analysis V4's report sections (attack_moves.py): the attacking findings under the heading that fits each
        best (a combination under one heading only, its run and pass together), each with its measured details (timing,
        space, defending, evidence: sentences the other sections do not say); a heading with nothing is left out."""
        if self.moves is None:
            return []
        heads = {'Attacking combinations': [], 'Attacking movement': [], 'Supporting movements': [], 'Space creation': [],
                 'Defensive-line penetration': []}
        for n in self.nodes:
            if 'attack' not in n:
                continue
            kinds = set(n['facts'].get('runKinds') or [])
            if n['kind'] == 'combination':
                head = 'Attacking combinations'
            elif n['kind'] == 'line_pass':
                head = 'Defensive-line penetration'
            elif 'drew' in kinds:
                head = 'Space creation'
            elif kinds & {'support', 'option', 'overlap', 'underlap'} and not kinds & {'behind', 'between'}:
                head = 'Supporting movements'
            else:
                head = 'Attacking movement'
            heads[head].append({'title': n['title'], 'clock': ck(n['t']), 't': round(n['t'], 3), 'node': n['id'],
                                'players': [self.name(k) for k in n['players'] if k is not None], 'lines': list(n['attack']['details'])})
        return [{'heading': h, 'items': items} for h, items in heads.items() if items]


def audit(seq):
    """What the sequence engine reads and how sure each kind is (the review's audit table)."""
    counts = {}
    for e in seq.ev:
        counts[e['kind']] = counts.get(e['kind'], 0)+1
    kinds = {}
    for n in seq.nodes:
        kinds[n['kind']] = kinds.get(n['kind'], 0)+1
    rows = [('pass', counts.get('pass', 0), 'measured', 'the ball seen going from one player to a team-mate (image: ball at the feet)'),
            ('interception', counts.get('interception', 0), 'measured', 'a played ball taken by the other team; ran past its target when it reached a team-mate first'),
            ('challenge', counts.get('challenge', 0), 'partly', 'the ball changing between two opponents within 2 m: the contact is not visible'),
            ('contest', counts.get('contest', 0), 'partly', 'a defender at the ball for a moment while the attacker carried on'),
            ('loose ball', counts.get('loose', 0), 'measured', 'the ball free (nobody near it) between two teams; how it came loose only from what was seen'),
            ('change out of sight', counts.get('change', 0), 'not visible', 'the ball changed teams unseen: never given a cause'),
            ('carry / dribble', counts.get('carry', 0), 'measured', 'one player with the ball at the feet moving 5 m or more; defenders gone past'),
            ('shot', counts.get('shot', 0), 'partly', 'the fast ball towards goal after the scoring team had it; the shooter when seen'),
            ('set piece (dead ball)', counts.get('restart', 0), 'partly',
             'the ball still for 4 s or more, then played by the player at it: play had stopped (why, the wall and the keeper are not seen)'),
            ('runs off the ball', len(seq.runs), 'measured',
             '8 m or more towards goal within 3 s at 4 to 9.5 m/s start to end (never across a jump of the track), beyond the line, into space or in support'),
            ('first defender / cover', sum(1 for r in seq.responses if r['kind'] == 'responses'), 'measured',
             'per carry: the nearest goal-side defender who could reach the carrier, the one covering behind, the ones recovering')]
    mv = getattr(seq, 'moves', None)
    if mv is not None:
        flights = getattr(seq.F, 'flights', None) or []
        rows += [('touch traced from the ball\'s flight', sum(1 for s in seq.sp if s.get('inferred')), 'inferred',
                  'the ball out of sight at a touch, then seen in flight (3+ frames, 6 m/s or faster, straight) to a player: traced back '
                  'to the one team-mate it passed within 2 m (none with an opponent there or two team-mates fitting)'),
                 ('releases timed from the flight', len(flights), 'inferred', 'the moment the traced ball passed the passer'),
                 ('attacking runs (typed)', len(mv.runs), 'measured',
                  'in behind, between two defenders, diagonal, separation, a passing option or support, overlap / underlap, transition, '
                  'drawing a defender: each from the positions at the time; a run that did none of these is not named'),
                 ('run + pass combinations', len(mv.combos), 'measured',
                  "the pass's receiver running at the release; timing (in stride, run early, behind the runner, to feet), the space "
                  'between or behind the defenders in view, the lane, the marker and the cover'),
                 ('line-breaking passes and through balls', sum(1 for p in mv.passes if p['kind'] in ('through', 'line_break', 'between_lines')),
                  'measured', 'two or more defenders goal-side of the ball at the release and behind it at the reception; a through ball '
                  'is played into the runner\'s path and received beyond the line'),
                 ('offside, intent (a decoy)', None, 'not measured', 'never judged from these positions')]
    rows.append(('first touch, pass weight, foot contact, intent', None, 'not measured', 'needs the contact itself: never said'))
    return [{'action': a, 'detected': d, 'status': s, 'how': h} for a, d, s, h in rows]
