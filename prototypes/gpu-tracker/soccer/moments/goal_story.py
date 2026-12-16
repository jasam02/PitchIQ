"""Goal breakdown: how one goal developed, phase by phase, from what the tracking saved (goal analysis version 2).

Built on goals.Goal (the goal's time and team, the strike, the start of the attack, a penalty's layout and the play that
won it), the key-moments MatchData and Engine (5 Hz positions and velocities in each team's attacking direction), the
possession v2 record (who had the ball) and the key-moments episodes. Nothing is re-run and nothing is invented: an
event the data cannot show (a pass, a cross, a foul's contact, a scorer's name) is never stated as one.

THE SEQUENCE. Open play: from the goal's start (goals.Goal.start_before: a restart, a gain of the ball, the end of the
other team's possession or the start of the scoring team's own possession, up to EXTEND_S back) to the strike (the
ball's last fast move towards goal), and the finish from the strike to the ball crossing the line. A penalty: the
attack that won it (its own start, the same search, up to the moment the attack stopped: the 'foul', which is when the
scoring team's possession ended, not a seen contact), the stoppage after it (never play), and the finish from the
players setting out for the kick to the goal. Nothing after the goal (celebrations) is part of any phase.

THE PHASES (each with its span, a key frame to pause on and what was measured there):
    BUILD-UP        from the start until the attack moved forward: the ball PROGRESS_M beyond where the attack began
                    or into the opponents' half, never shorter than BUILDUP_MIN_S
    DEVELOPMENT     from there to the decisive moment
    DECISIVE        the last moment the conceding team's cover was beaten before the strike (its outfield players
                    goal-side of the ball falling from 2 or more to 1 or fewer, a 0.6 s median), else the ball entering
                    the penalty area, else the last 3 s; DECISIVE_MIN_S .. DECISIVE_MAX_S long
    FINISH          the strike (or the kick) to the goal
When the ball (or a named carrier) was placed on too little of the attack, the phases are split by time and say so.

PLAYERS: the players possession v2 put on the ball (and how far the ball moved while each had it), runs (a scoring
player not on the ball moving towards goal at RUN_SPEED or faster for RUN_MIN_S, RUN_M or more; where it ended: beyond
the opponents' last outfield player, ahead of the ball, how close the nearest opponent was, whether the runner was the
next on the ball), the conceding players who were goal-side when the decisive phase began and behind the ball at the
strike, the nearest defender at the key frames, the player nearest the ball when it was struck (by label only).

WHAT WENT WELL (the scoring team) and WHAT COULD HAVE BEEN BETTER (the conceding team): candidates from the measurements
above, the goal's own facts and the key-moments episodes inside the attack, each with an influence (how much it shaped
this goal, a fixed ordinal per kind, not a probability), its source and how sure it is; the TOP strongest at or above
MIN_INFLUENCE are shown. When nothing the conceding team did stands out and its defence was in place at the decisive
moment (ORGANISED_GOAL_SIDE goal-side, or the ball closed down at the strike), the breakdown says that an organised
defence was beaten instead of forcing a criticism. A keeper's position is a fact, never judged.

ANNOTATIONS: one evidence record per phase (overlay.record: the 2D diagram and, when the frame's calibration holds, the
video overlay), the observed paths solid; no suggested position is drawn here (a related key moment carries one).

WORDS (goals.py THE WORDS): each phase's 'text' and each item's 'text' read like a coach telling the play: who (voice.Ref:
"Team B's left back", "a Team B player"; a paragraph's later mentions short), where ("in midfield on the left", "down the
left", "in the box"), what a distance or a count means ("plenty of players behind the ball", "a few metres from the
ball", "a long run"), the clock times, and an estimate worded tentatively ('estimated' / 'plausible' items, voice.soft),
never a raw label, metre, speed or share. The numbers behind every sentence are kept in the phase's and the item's
'detail' (and each player's 'detail' in the players list) for the technical view.
"""
import math

import numpy as np

from . import goals as gl
from . import context as cx
from . import geometry as geo
from . import overlay as ov
from . import voice as vc

VERSION = 1
BUILDUP_MIN_S = 1.0
PROGRESS_M = 15.0
DECISIVE_LOOK_S = 10.0
DECISIVE_MIN_S, DECISIVE_MAX_S = 1.5, 6.0
BOX_DEPTH, BOX_HALF, BOX_MARGIN_M = 16.5, 20.16, 1.0
BALL_SHARE = .4           # the ball (or a named carrier) placed on less of the attack: the phases are split by time
RUN_SPEED, RUN_MIN_S, RUN_M = 4.5, 1.0, 12.0
NEAR_M = 20.0             # players this close to the ball count as 'around the ball'
BALL_OFF_M = 2.0          # a ball placed farther than this outside the pitch is no ball for the phases (a ball boy's ball, a
                          # false sighting behind the goal: amateur 75:58, 'none behind the ball' from one 5 m beyond the line)
NUMBERS_MIN = 3           # ... counted on at least this many samples of the decisive phase with the ball seen
OPTION_MIN_M, OPTION_MAX_M, LANE_M = 5.0, 25.0, 2.5
FAST_S = 12.0             # a goal this soon after the ball was won: a quick transition
DIRECT_M, DIRECT_S = 30.0, 10.0
CARRY_M = 15.0
BEATEN_M = 15.0           # a defender this close to the ball when the decisive phase began can be 'beaten'
SHORT_S = 6.0             # an attack shorter than this is split by proportion (with the play's own moments as key frames)
SWITCH_M = 30.0           # the ball crossing this much of the pitch's width in the development: a switch of play
PRESS_M = 5.0             # the nearest defender to the ball this far on a typical moment: little pressure
STRIKE_FREE_M = 4.0
TRACK_M = 3.5             # a run that ended with no opponent this close was not tracked
REST_MAX, REST_SEEN, REST_FROM_M = 3, 8, 30.0
ON_IT_SHARE = .6          # one player named on the ball through a phase 'was on it' only when the estimate had them on it
                          # for this share of the phase or more; else they were one of those on it (Bosnia 98:54-98:58:
                          # 'Player 7 was on it', several players touching it on the video)
FEW_SEEN = 6              # a small count of defenders behind the ball (3 or fewer) is said only with this many of them in
                          # view: with fewer the count says more about the tracking than the defence (amateur 75:58: 'only
                          # two of those in view behind the ball', 5 placed, the box packed on the video)
RECOVER_S = 5.0
FOUL_SCRAMBLE_S = 2.0     # a penalty known only by when play stopped: its attack's start is looked for this long before the
                          # stop (the ball is loose around the foul: PSG v Bayern 15:14, a 'ball win' after the contact)
ORGANISED_GOAL_SIDE, ORGANISED_PRESS_M = 4, 3.0
WIDTH_M, WIDTH_SEEN, WIDTH_MIN_S = 40.0, 8, 10.0
SUSTAINED_S, SUSTAINED_SHARE = 20.0, .6
MIN_INFLUENCE, TOP = .45, 3
TOP_IMPROVEMENTS = 4      # the conceding team's points shown (its loose balls and position come on top of the rest)
LOOSE_BEFORE_S = 6.0      # a loose ball is looked for this long before an attack that began with a turnover ...
LOOSE_AFTER_S = 8.0       # ... and up to the scoring team's first possession, at most this long into the attack
CONTACT_M = 1.5           # a player this close to the tracked ball had a chance to play it ...
SUPPORT_M, SUPPORT_AROUND = 3.0, 2   # ... when another tracked sample within this many samples has him this close too
LEVEL_M = 2.5             # a run ending with a defender this close is level with the line (the position error), not beyond it
FREE_M, LOOSE_AROUND_S = 2.5, 1.0   # ... when within this long of it nobody placed was this close to the ball (it was loose)
CAUGHT_FROM_M = 30.0      # the ball won this far or farther from the conceding team's goal ...
CAUGHT_MAX = 1            # ... with this many of its outfield players or fewer between the ball and its goal: caught high
CORRIDOR_HALF_M = 25.0    # the corridor between the ball and the goal: this many metres to either side of the ball
CORRIDOR_SEEN = .75       # ... judged only when the camera showed this share of it (from the penalty area to the ball)
CHASE_S, CHASE_SPEED = 5.0, 5.0   # a conceding player running back towards his goal this fast within this long: the chase
SURE_WEIGHT = {'measured': 1.0, 'estimated': .85, 'fairly sure': .9, 'clear': .9, 'plausible': .75, 'uncertain': .5}
PHASE_TITLES = {'buildup': 'Build-up', 'development': 'Development', 'decisive': 'Decisive moment', 'finish': 'Finish'}
QUICK_MS = 4.5            # the ball going forward this fast or faster over a phase (10 m or more): 'quickly'
WAY = {'centre': 'through the middle', 'left': 'down the left', 'right': 'down the right'}
SIDE = {'centre': 'in the middle', 'left': 'on the left', 'right': 'on the right'}

# The full-match category each kind of finding is evidence for (performance.py lists the goals under it).
CATEGORY = {'quick_transition': 'transitions', 'direct_progression': 'ball_control', 'carry': 'attacking_support',
            'run_beyond': 'attacking_support', 'numbers': 'attacking_support', 'space_strike': 'attacking_support',
            'support_options': 'attacking_support', 'sustained': 'ball_control', 'width': 'team_shape',
            'penalty_won': 'attacking_support', 'rest_defence': 'team_balance', 'slow_recovery': 'transitions',
            'no_pressure': 'pressing_cover', 'cover_beaten': 'defensive_organisation', 'untracked_run': 'defensive_organisation',
            'strike_not_closed': 'pressing_cover', 'outnumbered': 'defensive_organisation',
            'penalty_conceded': 'defensive_organisation', 'organised_beaten': 'defensive_organisation',
            'loose_ball_lost': 'transitions', 'caught_high': 'team_balance', 'won_loose_ball': 'transitions'}
EPISODE_CATEGORY = {'wide_cover': 'team_balance', 'pressure': 'pressing_cover', 'recovery': 'transitions', 'runs': 'attacking_support',
                    'support': 'attacking_support', 'back_line': 'defensive_organisation', 'between_lines': 'defensive_organisation'}
INFLUENCE = {'quick_transition': .9, 'penalty_won': .8, 'run_beyond': .75, 'direct_progression': .7, 'carry': .65,
             'numbers': .6, 'sustained': .6, 'episode': .6, 'space_strike': .5, 'support_options': .5, 'width': .4,
             'rest_defence': .8, 'cover_beaten': .7, 'untracked_run': .7, 'penalty_conceded': .7, 'slow_recovery': .65,
             'no_pressure': .6, 'organised_beaten': .55, 'strike_not_closed': .5, 'outnumbered': .5,
             'loose_ball_lost': .85, 'caught_high': .8, 'won_loose_ball': .8}
# A coaching pointer per kind and band (development / intermediate / advanced), and the key-moment kind whose skills
# choose its drill from the drill library (report._drill).
POINTERS = {
    'rest_defence': ('slow_reorganisation', {'development': 'When your team attacks, someone stays back.',
                                             'intermediate': 'Keep two players behind the ball while attacking, one of them central.',
                                             'advanced': 'Rest defence: numbers and a central screen behind the ball before committing players forward.'}),
    'slow_recovery': ('slow_reorganisation', {'development': 'When you lose the ball, run back towards your own goal.',
                                              'intermediate': 'First reaction to losing the ball: get goal-side; the nearest player slows the attack down.',
                                              'advanced': 'Recovery runs on the inside line to goal while the nearest player delays the counter.'}),
    'no_pressure': ('press_no_cover', {'development': 'Go to the ball; a team-mate helps behind you.',
                                       'intermediate': 'Pressure the ball carrier early, with a second player covering.',
                                       'advanced': 'Close the ball down before it can be played forward, with cover behind the presser.'}),
    'cover_beaten': ('gap_attacker', {'development': 'Defenders stay close enough to help each other.',
                                      'intermediate': 'Back line: keep the distances; the far-side defender tucks in behind.',
                                      'advanced': 'The line moves together and covers the space behind the defender who engages.'}),
    'untracked_run': ('free_between_lines', {'development': 'Watch the runner, not only the ball.',
                                             'intermediate': 'Follow or pass on runners into your zone, and talk.',
                                             'advanced': 'Track runs from midfield: the line passes runners on, the midfield screens.'}),
    'strike_not_closed': ('press_no_cover', {'development': 'Get in the way of the shot.',
                                             'intermediate': 'The nearest defender closes the shooter down; the others cover the rebound.',
                                             'advanced': 'Block the shooting lane early while the line protects the box.'}),
    'outnumbered': ('slow_reorganisation', {'development': 'Get back to help your team-mates near the goal.',
                                            'intermediate': 'Recovering players get back inside to even the numbers.',
                                            'advanced': 'Defend the box with numbers: the far-side midfielder recovers into it.'}),
    'penalty_conceded': ('stepped_out_open', {'development': 'In your own box, stay on your feet.',
                                              'intermediate': 'In the box: stay on your feet and show the attacker away from goal.',
                                              'advanced': 'Box defending: body position and patience, no lunging challenge.'}),
    'organised_beaten': ('stepped_up_together', {'development': 'Keep helping each other: sometimes the other team just scores a good goal.',
                                                 'intermediate': 'The shape was right: keep it, and keep closing the shooter down.',
                                                 'advanced': 'Structure held: review the last action (body shape, block) rather than the organisation.'}),
    'loose_ball_lost': ('press_no_cover', {'development': 'Be first to the loose ball; if you cannot keep it, kick it away from our goal.',
                                            'intermediate': 'Attack loose balls: get there first, and if you cannot control it, clear it out of danger.',
                                            'advanced': 'Second balls: the nearest player commits to win it, the next one covers; if it cannot be controlled, play it out of danger.'}),
    'caught_high': ('slow_reorganisation', {'development': 'When we attack, someone stays back between the ball and our goal.',
                                            'intermediate': 'Keep a player goal-side of the ball when we attack; do not all push past the ball.',
                                            'advanced': 'Rest defence: keep players goal-side of the ball who can still win the race if it is lost.'}),
    'won_loose_ball': ('run_in_behind', {'development': 'Chase loose balls: be first!',
                                         'intermediate': 'React first to loose balls and go forward with them.',
                                         'advanced': 'Win the second ball and attack the space at once.'}),
    'quick_transition': ('run_in_behind', {'development': 'When you win the ball, go forward quickly.',
                                           'intermediate': 'Win it and look forward first: attack before they get back.',
                                           'advanced': 'Transition: the first action forward into the space before the defence recovers.'}),
    'run_beyond': ('run_in_behind', {'development': 'Run into space when a team-mate has the ball.',
                                     'intermediate': 'Time runs beyond the last defender as the ball carrier looks up.',
                                     'advanced': 'Runs beyond the line, timed with the carrier, to stretch the back line.'}),
    'carry': ('offered_support', {'development': 'Run with the ball into space.',
                                  'intermediate': 'Carry the ball forward when space opens in front of you.',
                                  'advanced': 'Carry into space to commit defenders, with support arriving.'}),
    'direct_progression': ('run_in_behind', {'development': 'Go forward when you can.',
                                             'intermediate': 'Move the ball forward quickly when the space is there.',
                                             'advanced': 'Progress the ball through or past the lines when the opportunity appears.'}),
    'numbers': ('offered_support', {'development': 'Get close to help the player with the ball.',
                                    'intermediate': 'Arrive around the ball in numbers near the box.',
                                    'advanced': 'Overloads near the ball in the final third.'}),
    'support_options': ('offered_support', {'development': 'Give the player with the ball someone to pass to.',
                                            'intermediate': 'Offer open angles around the ball carrier.',
                                            'advanced': 'Support angles at different distances around the ball.'}),
    'sustained': ('offered_support', {'development': 'Keep the ball together.',
                                      'intermediate': 'Keep possession patiently until the space opens.',
                                      'advanced': 'Circulate under control and attack when the block shifts.'}),
    'width': ('offered_support', {'development': 'Spread out: wide and deep.',
                                  'intermediate': 'Keep the width to stretch the defence.',
                                  'advanced': 'Hold the width to open central and half-space channels.'}),
    'space_strike': ('run_in_behind', {'development': 'Shoot when you have space.',
                                       'intermediate': 'Find the pocket of space before the finish.',
                                       'advanced': 'Create the half-yard before the strike.'}),
    'penalty_won': ('run_in_behind', {'development': 'Be brave: run at defenders in the box.',
                                      'intermediate': 'Drive into the box when it opens.',
                                      'advanced': 'Attack the box at speed: defenders must commit.'}),
}


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _n(k, word):
    return f'{k} {word}' + ('' if k == 1 else 's')


def _goal_side(depths, laterals, ball_depth, ball_lateral, length):
    """Which players (their depths and laterals in the attacking team's frame) are goal-side of the ball: deeper than it;
    near the goal line (BOX_DEPTH) also nearer the goal than it, since depth alone has nobody behind a ball on the line
    by the corner flag (amateur 75:58: 'none of the outfield players behind the ball' with it on the goal line)."""
    side = np.asarray(depths) > ball_depth
    if ball_depth >= length-BOX_DEPTH:
        side = side | (np.hypot(length-np.asarray(depths), np.asarray(laterals)) < math.hypot(length-ball_depth, ball_lateral))
    return side


def _back(n):
    """Outfield players behind the ball (goal-side), counted in words: 'no outfield player', 'only two players'."""
    n = int(n)
    return ('no outfield player' if n == 0 else 'only one outfield player' if n == 1 else f'only {vc.count(n)} players'
            if n <= 3 else f'{vc.count(n)} players')


def _countable(gs, seen):
    """Whether a count of defenders behind the ball (gs of `seen` in view) is worth saying (FEW_SEEN)."""
    return np.isfinite(gs) and seen >= 3 and (gs > 3 or seen >= FEW_SEEN)


def _behind(team, gs, seen, still=False):
    """A team's outfield players between the ball and its goal at a moment, as a coach says it: 'Team A had plenty of
    players behind the ball'; with fewer than REST_SEEN of them in view a small count is said as of those in view; still:
    the same count as the moment said before."""
    gs, seen = int(gs), int(seen)
    s = 'still ' if still else ''
    if gs <= 3 and seen < REST_SEEN:
        return (f'{s}none of the {team} outfield players in view was behind the ball' if gs == 0 else
                f"{s}only {vc.count(gs)} of the {team} outfield players in view {'was' if gs == 1 else 'were'} behind the ball")
    if gs >= 7:
        return f'{team} {s}had plenty of players behind the ball'
    return f'{team} {s}had {_back(gs)} behind the ball'


def _down(t):
    """t to 0.01 s, never later (a phase never starts after its own key frame)."""
    return math.floor(float(t)*100+1e-6)/100


def _up(t):
    return math.ceil(float(t)*100-1e-6)/100


def _median_filter(v, k=3):
    """A running median over k samples (NaN-aware: NaN where the window is all NaN)."""
    out = np.full(len(v), np.nan)
    h = k//2
    for i in range(len(v)):
        w = v[max(0, i-h):i+h+1]
        w = w[np.isfinite(w)]
        if len(w):
            out[i] = float(np.median(w))
    return out


class Story:
    """The breakdown of one goals.Goal (see the module doc). Measurements keep MatchData person indices; record()
    words them."""

    def __init__(self, goal):
        self.g, self.d, self.e = goal, goal.data, goal.engine
        self.team, self.opp = goal.team, goal.conceding
        self.ctx = self.e.ctx[self.team] if self.team else None
        self.L, self.W = float(self.d.length), float(self.d.width)
        self.notes, self.phases, self.cands = [], [], []
        self.attack, self.finish, self.gap = None, None, None
        self.timing, self.series = None, None
        self.carriers, self.runs, self.beaten = [], [], []
        self.striker, self.taker = None, None
        self.facts = {}
        if self.team is None:
            return
        self._sequence()
        if self.attack:
            self._measure()
            self._phases()
            self._players()
        self._finish_facts()
        self._candidates()

    # ------------------------------------------------------------ the sequence
    def _sequence(self):
        g = self.g
        if g.kind in ('penalty', 'direct_set_piece'):
            kick = float(g.restart['t']) if g.restart and _num(g.restart.get('t')) else g.t_in
            setup = float(g.start) if g.kind == 'penalty' and g.start is not None else kick
            self.finish = {'t0': min(setup, kick), 't1': g.t_in, 'kick': kick}
            foul = g.foul
            if foul and _num(foul.get('t')):
                end = float(foul['t'])
                start, kind, payload, stop_end, rev, ext = g.start_before(
                    end-FOUL_SCRAMBLE_S if foul.get('how') == 'stoppage' else end, t_goal=end)
                self.attack = {'t0': start, 'tE': end, 'kind': kind, 'gain': payload if kind == 'turnover' else None,
                               'restart': self._restart_word(stop_end, rev) if kind == 'restart' else None, 'extended': ext, 'end': 'foul'}
                self.gap = {'t0': round(end, 2), 't1': round(self.finish['t0'], 2), 'seconds': round(self.finish['t0']-end, 1)}
            else:
                self.notes.append("PitchIQ could not place the attack that won the penalty: its estimate of who had the ball does "
                                  "not show when that attack stopped.")
            return
        if g.kind == 'unknown' or g.start is None:
            self.notes.append('The making of this goal was not seen well enough to break it down.')
            return
        end = g.t_end
        self.attack = {'t0': float(g.start), 'tE': float(end), 'kind': g.start_kind, 'gain': g.gain,
                       'restart': g.restart, 'extended': g.extended, 'end': 'strike' if g.t_strike is not None else 'goal'}
        self.finish = {'t0': float(g.t_strike) if g.t_strike is not None else max(float(g.start), g.t_in-1.0), 't1': g.t_in}

    @staticmethod
    def _restart_word(stop_end, rev):
        if stop_end is None:
            return None
        return {'t': round(float(stop_end), 2), 'type': (rev or {}).get('type') or 'UNKNOWN_RESTART', 'team': (rev or {}).get('team')}

    # ------------------------------------------------------------ per-sample series over the attack
    def _ball(self, s):
        """(x, y, source) of the ball at s: placed (tracked or bridged), else the carrier possession v2 named; else None."""
        d = self.d
        b = d.ball[s]
        if np.all(np.isfinite(b)) and -BALL_OFF_M <= b[0] <= d.length+BALL_OFF_M and -BALL_OFF_M <= b[1] <= d.width+BALL_OFF_M:
            return float(b[0]), float(b[1]), 'ball'
        c = int(d.possCarrier[s])
        if c >= 0:
            from .detectors import common as cm
            p = cm.where(d, s, c)
            if p:
                return p[0], p[1], 'carrier'
        return None

    def _tracked_near(self, s, before, after):
        """The sample nearest s, from `before` samples before it to `after` after, with the ball tracked; else None."""
        d = self.d
        for k in sorted(range(max(0, s-before), min(d.samples-1, s+after)+1), key=lambda k: abs(k-s)):
            if d.ballState[k] == 1 and np.all(np.isfinite(d.ball[k])):
                return k
        return None

    def _measure(self):
        d, ctx = self.d, self.ctx
        a = self.attack
        s0, sE = d.sample_at(a['t0']), max(d.sample_at(a['t0']), d.sample_at(a['tE']))
        ss = np.arange(s0, sE+1)
        n = len(ss)
        cols = {k: np.full(n, np.nan) for k in ('t', 'dep', 'lat', 'gs', 'ndef', 'near', 'att', 'deff', 'maxdef')}
        src = np.zeros(n, np.int8)
        for k, s in enumerate(ss):
            s = int(s)
            cols['t'][k] = float(d.t[s])
            ball = self._ball(s) if d.calibrated[s] and ctx.dir[s] != 0 else None
            if ball is None:
                continue
            bx, by, kind = ball
            src[k] = 1 if kind == 'ball' else 2
            bd = float(ctx.depth(bx, s))
            cols['dep'][k], cols['lat'][k] = bd, float(ctx.lateral(by, s))
            rows_d, _ = ctx.players(s, outfield=True, team=self.opp)
            rows_dk, _ = ctx.players(s, outfield=False, team=self.opp)
            rows_a, _ = ctx.players(s, outfield=True, team=self.team)
            cols['ndef'][k] = len(rows_d)
            if len(rows_d):
                dd = ctx.depth(d.x[rows_d], s)
                cols['gs'][k] = float(np.sum(_goal_side(dd, ctx.lateral(d.y[rows_d], s), bd, cols['lat'][k], self.L)))
                cols['maxdef'][k] = float(np.max(dd))
                cols['near'][k] = float(np.min(np.hypot(d.x[rows_d]-bx, d.y[rows_d]-by)))
            cols['att'][k] = float(np.sum(np.hypot(d.x[rows_a]-bx, d.y[rows_a]-by) <= NEAR_M)) if len(rows_a) else 0.0
            cols['deff'][k] = float(np.sum(np.hypot(d.x[rows_dk]-bx, d.y[rows_dk]-by) <= NEAR_M)) if len(rows_dk) else 0.0
        cols['src'] = src
        cols['s'] = ss
        self.series = cols
        known = src > 0
        self.facts['ballShare'] = round(float(known.mean()), 2) if n else 0.0
        self.facts['seconds'] = round(a['tE']-a['t0'], 1)

    def _seen(self, t0, t1):
        """Indices into the series of the samples from t0 to t1 with the ball seen there: tracked by the camera and not an
        island of its track (actions.ball_islands), every count measured."""
        c, d = self.series, self.d
        isl = self.e.actions.islands
        out = []
        for k in np.flatnonzero((c['t'] >= t0-1e-6) & (c['t'] <= t1+1e-6) & (c['src'] == 1)):
            s = int(c['s'][k])
            if d.ballState[s] == 1 and not isl[s] and np.isfinite(c['att'][k]) and np.isfinite(c['deff'][k]):
                out.append(int(k))
        return np.array(out, int)

    def _at(self, t):
        """Index into the series of the sample nearest t."""
        return int(np.clip(np.searchsorted(self.series['t'], t-1e-6), 0, len(self.series['t'])-1))

    # ------------------------------------------------------------ the phases
    def _phases(self):
        a, c = self.attack, self.series
        t0, tE = a['t0'], a['tE']
        t = c['t']
        dep = c['dep']
        known = c['src'] > 0
        span = tE-t0
        if not len(t) or known.mean() < BALL_SHARE or span < 1.0:
            self.timing = 'time'
            t_dev = t0+max(min(BUILDUP_MIN_S, span/3), .25*span)
            t_dec = max(t_dev, tE-min(3.0, span/3))
            self.notes.append('The ball (or the player on it) was tracked for too little of this attack to time its phases from '
                              'the play, so they are split by time.')
            self._set_phases(t0, t_dev, t_dec, tE, None, None)
            return
        self.timing = 'play'
        first = int(np.flatnonzero(known)[0])
        d0 = float(dep[first])
        # development: the ball PROGRESS_M beyond where the attack began, or into the opponents' half
        dev = np.flatnonzero(known & ((dep >= d0+PROGRESS_M) | ((dep >= self.L/2) & (d0 < self.L/2))))
        t_dev = float(t[dev[0]]) if len(dev) else t0+max(BUILDUP_MIN_S, .25*span)
        t_dev = max(t_dev, t0+min(BUILDUP_MIN_S, span/2))
        # decisive: the cover beaten (goal-side outfield players falling from 2+ to 1 or fewer), else the box entered
        gs = _median_filter(np.where(c['ndef'] >= 3, c['gs'], np.nan), 3)
        look = t >= tE-DECISIVE_LOOK_S
        t_break = None
        for i in range(1, len(t)):
            if look[i] and np.isfinite(gs[i]) and np.isfinite(gs[i-1]) and gs[i-1] >= 2 and gs[i] <= 1:
                t_break = float(t[i])
        inside = known & (dep >= self.L-BOX_DEPTH-BOX_MARGIN_M) & (np.abs(c['lat']) <= BOX_HALF+BOX_MARGIN_M)
        box = np.flatnonzero(inside & look)
        t_box = float(t[box[0]]) if len(box) else None
        cands = [x for x in (None if t_break is None else t_break-.6, None if t_box is None else t_box-1.0) if x is not None]
        t_dec = min(cands) if cands else tE-3.0
        t_dec = float(np.clip(t_dec, tE-DECISIVE_MAX_S, tE-DECISIVE_MIN_S))
        if span < SHORT_S:
            # a short attack: a build-up of a fifth (half a second at least), the decisive moment the last half (one to
            # DECISIVE_MAX_S seconds), the development between them when there is room for one
            t_dev = t0+max(.5, .2*span)
            t_dec = max(t_dev, tE-min(DECISIVE_MAX_S, max(1.0, .5*span)))
            if t_break is not None and t_dev < t_break-.3 < t_dec:
                t_dec = t_break-.3                  # the decisive phase holds the moment the cover was beaten
        t_dec = max(t_dec, t0+min(.5, span/4))
        t_dev = float(np.clip(t_dev, t0+min(.5, span/4), t_dec))
        self.facts['coverBeatenAt'] = None if t_break is None else round(t_break, 2)
        self.facts['boxAt'] = None if t_box is None else round(t_box, 2)
        self._set_phases(t0, t_dev, t_dec, tE, t_break, t_box)

    def _set_phases(self, t0, t_dev, t_dec, tE, t_break, t_box):
        g, a = self.g, self.attack
        gain = a.get('gain') or {}
        key_b = float(gain['wonAt']) if _num(gain.get('wonAt')) and t0 <= float(gain['wonAt']) <= t_dev else min(t_dev, t0+.6)
        key_d = self._key_development(t_dev, t_dec)
        key_x = t_break if t_break is not None and t_dec <= t_break <= tE-.3 else (
            t_box if t_box is not None and t_dec <= t_box <= tE-.3 else (t_dec+tE)/2)
        out = [('buildup', t0, t_dev, key_b)]
        if t_dec-t_dev >= .4:
            out.append(('development', t_dev, t_dec, key_d))
        out.append(('decisive', t_dec, tE, key_x))
        self.phases = [{'key': k, 't0': float(a0), 't1': float(a1), 'tKey': float(min(max(kk, a0), a1))} for k, a0, a1, kk in out]

    def _key_development(self, t_dev, t_dec):
        """The development's key frame: its middle, moved to the nearest sample with the ball placed."""
        c = self.series
        mid = (t_dev+t_dec)/2
        idx = np.flatnonzero((c['t'] >= t_dev) & (c['t'] <= t_dec) & (c['src'] > 0))
        if not len(idx):
            return mid
        return float(c['t'][idx[np.argmin(np.abs(c['t'][idx]-mid))]])

    # ------------------------------------------------------------ the players
    def _held(self, person_id, t0, t1):
        """Seconds possession v2 had this person on the ball for the scoring team between t0 and t1."""
        p = gl._possession(self.g.rec2)
        if p is None:
            return 0.0
        cols, people = p
        code = 0 if self.team == 'A' else 1
        sel = (cols['t1'] > t0) & (cols['t0'] < t1) & (cols['state'] == code) & (cols['possessor'] >= 0)
        return float(sum(min(t1, float(cols['t1'][i]))-max(t0, float(cols['t0'][i])) for i in np.flatnonzero(sel)
                         if people[int(cols['possessor'][i])]['id'] == person_id))

    def _players(self):
        d, ctx, a = self.d, self.ctx, self.attack
        t0, tE = a['t0'], a['tE']
        p = gl._possession(self.g.rec2)
        code = 0 if self.team == 'A' else 1
        if p is not None:
            cols, people = p
            sel = (cols['t1'] > t0) & (cols['t0'] < tE) & (cols['state'] == code) & (cols['possessor'] >= 0)
            by = {}
            for i in np.flatnonzero(sel):
                person = people[int(cols['possessor'][i])]
                lo, hi = max(t0, float(cols['t0'][i])), min(tE, float(cols['t1'][i]))
                rec = by.setdefault(person['id'], {'id': person['id'], 'label': person.get('label'), 'pid': d.index_of.get(person['id']),
                                                   't': lo, 'tLast': hi, 'seconds': 0.0, 'progressM': 0.0})
                rec['seconds'] += hi-lo
                rec['tLast'] = max(rec['tLast'], hi)
                i0, i1 = self._at(lo), self._at(hi)
                dd = self.series['dep'][i0:i1+1]
                dd = dd[np.isfinite(dd)]
                if len(dd) >= 2:
                    rec['progressM'] += float(dd[-1]-dd[0])
            self.carriers = sorted(by.values(), key=lambda r: r['t'])
        # runs: scoring players off the ball moving towards goal
        ss = self.series['s']
        tracks = {}
        for k, s in enumerate(ss):
            s = int(s)
            if not d.calibrated[s] or ctx.dir[s] == 0:
                continue
            rows, pids = ctx.players(s, outfield=True, team=self.team)
            carrier = int(d.possCarrier[s])
            for i, pid in zip(rows, pids):
                vx = float(d.vx[i])
                if not math.isfinite(vx):
                    continue
                tracks.setdefault(int(pid), []).append((k, float(d.t[s]), float(ctx.depth(float(d.x[i]), s)), float(ctx.dir[s])*vx,
                                                        int(pid) == carrier, float(d.x[i]), float(d.y[i])))
        for pid, tr in tracks.items():
            spell = []
            for item in tr+[None]:
                if item is not None and item[3] >= RUN_SPEED and (not spell or item[0]-spell[-1][0] <= 2):
                    spell.append(item)
                    continue
                if spell and spell[-1][1]-spell[0][1] >= RUN_MIN_S:
                    gain = spell[-1][2]-spell[0][2]
                    on_ball = sum(1 for x in spell if x[4])/len(spell)
                    if gain >= RUN_M and on_ball <= .5:
                        self.runs.append(self._run(pid, spell, gain))
                spell = [item] if item is not None and item[3] >= RUN_SPEED else []
        self.runs.sort(key=lambda r: -r['metres'])
        # the conceding players beaten in the decisive phase: goal-side when it began, behind the ball at its end
        dec = next((ph for ph in self.phases if ph['key'] == 'decisive'), None)
        if dec is not None:
            # against the TRACKED ball (a bridged one is no evidence of who is behind it; at the end, before the strike)
            sa, sb = d.sample_at(dec['t0']), d.sample_at(dec['t1'])
            ka, kb = self._tracked_near(sa, 2, 2), self._tracked_near(sb, 2, 0)
            ba = (float(d.ball[ka][0]), float(d.ball[ka][1])) if ka is not None else None
            bb = (float(d.ball[kb][0]), float(d.ball[kb][1])) if kb is not None else None
            if ba and bb and d.calibrated[sa] and d.calibrated[sb]:
                rows_a, pids_a = ctx.players(sa, outfield=True, team=self.opp)
                da = ctx.depth(d.x[rows_a], sa)
                ball_a = float(ctx.depth(ba[0], sa))
                dist_a = np.hypot(d.x[rows_a]-ba[0], d.y[rows_a]-ba[1])
                near = dist_a <= BEATEN_M
                before = {int(p) for p, x, nr in zip(pids_a, da, near) if x > ball_a and nr}
                first = {int(p): float(r) for p, r in zip(pids_a, dist_a)}
                rows_b, pids_b = ctx.players(sb, outfield=True, team=self.opp)
                db = ctx.depth(d.x[rows_b], sb)
                ball_b = float(ctx.depth(bb[0], sb))
                behind = {int(p) for p, x in zip(pids_b, db) if x <= ball_b}
                self.beaten = sorted(before & behind, key=lambda p: first[p])    # the nearest to the ball first

    def _run(self, pid, spell, gain):
        d, ctx = self.d, self.ctx
        k_end = spell[-1][0]
        s = int(self.series['s'][k_end])
        x, y = spell[-1][5], spell[-1][6]
        rows, _ = ctx.players(s, outfield=False, team=self.opp)
        nearest = float(np.min(np.hypot(d.x[rows]-x, d.y[rows]-y))) if len(rows) else None
        maxdef = self.series['maxdef'][k_end]
        dep_ball = self.series['dep'][k_end]
        beyond = bool(np.isfinite(maxdef) and spell[-1][2] >= maxdef-1.0)
        ahead = bool(np.isfinite(dep_ball) and spell[-1][2] > dep_ball+2.0)
        t_end = spell[-1][1]
        nxt = any(c['pid'] == pid and t_end-1.0 <= c['t'] <= t_end+3.0 for c in self.carriers)
        speed = float(np.median([it[3] for it in spell]))
        return {'pid': pid, 't0': spell[0][1], 't1': t_end, 's0': int(self.series['s'][spell[0][0]]), 'metres': round(gain, 1),
                'speed': round(speed, 1), 'beyond': beyond, 'ahead': ahead, 'nearestM': None if nearest is None else round(nearest, 1),
                'next': bool(nxt)}

    def _finish_facts(self):
        """The player nearest the ball when it was struck (or the taker at the penalty mark), by label only."""
        d, g = self.d, self.g
        if self.finish is None or self.ctx is None:
            return
        t_strike = self.finish['kick'] if 'kick' in self.finish else (g.t_strike if g.t_strike is not None else None)
        if t_strike is None:
            return
        s = d.sample_at(t_strike)
        b = d.ball[s]
        if g.kind == 'penalty' and 'kick' in self.finish:
            s = max(0, d.sample_at(t_strike-.4))       # the taker at the mark just before the kick
            direction = int(self.ctx.dir[s])
            if direction == 0:
                return
            goal_x = self.L if direction > 0 else 0.0
            mark = (goal_x-direction*gl.PENALTY_MARK_M, self.W/2)
            rows, pids = self.ctx.players(s, outfield=True, team=self.team)
            if len(rows):
                dist = np.hypot(d.x[rows]-mark[0], d.y[rows]-mark[1])
                k = int(np.argmin(dist))
                if dist[k] <= gl.TAKER_M:
                    self.taker = {'pid': int(pids[k]), 't': round(float(d.t[s]), 2), 'distM': round(float(dist[k]), 1)}
            return
        if not (np.all(np.isfinite(b)) and d.calibrated[s]):
            return
        rows, pids = self.ctx.players(s, outfield=False, team=self.team)
        if len(rows):
            dist = np.hypot(d.x[rows]-b[0], d.y[rows]-b[1])
            order = np.argsort(dist)
            k = int(order[0])
            second = float(dist[order[1]]) if len(order) > 1 else 99.0
            if dist[k] <= 2.5 and second-dist[k] >= 1.5:
                self.striker = {'pid': int(pids[k]), 't': round(float(d.t[s]), 2), 'distM': round(float(dist[k]), 1)}

    # ------------------------------------------------------------ what went well / what could be better
    def _add(self, side, kind, t, phase, source, sure, params, players=(), influence=None, category=None):
        self.cands.append({'side': side, 'type': kind, 't': None if t is None else round(float(t), 2), 'phase': phase,
                           'source': source, 'sure': sure, 'params': params, 'players': [int(p) for p in players if p is not None],
                           'influence': INFLUENCE.get(kind, .5) if influence is None else influence,
                           'category': category or CATEGORY.get(kind)})

    def _phase_of(self, t):
        for ph in self.phases:
            if t is not None and ph['t0']-.05 <= t <= ph['t1']+.05:
                return ph['key']
        return 'finish' if self.finish and t is not None and t >= self.finish['t0']-.05 else None

    def _candidates(self):
        g, f = self.g, self.g.facts
        a = self.attack
        if g.kind == 'penalty' and g.foul:
            foul = g.foul
            self._add('scored', 'penalty_won', foul['t'], 'decisive', 'possession estimate', 'estimated',
                      {'who': foul.get('who'), 'label': foul.get('label'), 'ball': foul.get('ball')})
            self._add('conceded', 'penalty_conceded', foul['t'], 'decisive', 'possession estimate', 'estimated',
                      {'who': foul.get('who'), 'label': foul.get('label'), 'ball': foul.get('ball')})
        if not a or self.series is None:
            self._select()
            return
        c = self.series
        t0, tE = a['t0'], a['tE']
        secs = (g.t_in if a['end'] != 'foul' else tE)-t0
        quick = a['kind'] in ('turnover', 'loss') and a['end'] != 'foul'
        # goal-side when the attack began and RECOVER_S later (this attack's own count; the goal's facts for open play)
        g0 = self._goal_side(t0)
        g5 = self._goal_side(min(tE, t0+RECOVER_S))
        gstrike = self._goal_side(tE)
        if quick and secs <= FAST_S:
            self._add('scored', 'quick_transition', t0, 'buildup', 'possession estimate', 'estimated',
                      {'seconds': round(secs, 1), 'g0': g0, 'gEnd': gstrike})
        # the loose ball before the attack, and the conceding team caught too far forward when it was won
        self._loose_ball()
        self._caught_high()
        # how far the ball went, and how fast
        known = np.flatnonzero(c['src'] > 0)
        if len(known) >= 2:
            prog = float(c['dep'][known[-1]]-c['dep'][known[0]])
            dur = float(c['t'][known[-1]]-c['t'][known[0]])
            self.facts['progressionM'] = round(prog, 1)
            if prog >= DIRECT_M and 0 < dur <= DIRECT_S:
                self._add('scored', 'direct_progression', c['t'][known[0]], 'development', 'tracking', 'measured',
                          {'metres': round(prog), 'seconds': round(dur, 1)}, category='transitions' if quick else None)
        for car in self.carriers:
            if car['progressM'] >= CARRY_M and car['pid'] is not None:
                self._add('scored', 'carry', car['t'], self._phase_of(car['t']), 'possession estimate', 'estimated',
                          {'metres': round(car['progressM']), 'pid': car['pid']}, [car['pid']], category='transitions' if quick else None)
                break
        own = self._own_seconds(t0, tE)
        if tE-t0 >= SUSTAINED_S and own >= SUSTAINED_SHARE*(tE-t0):
            third = float(np.mean(c['dep'][np.isfinite(c['dep'])] >= 2*self.L/3)) if np.isfinite(c['dep']).any() else 0.0
            self._add('scored', 'sustained', t0, 'development', 'possession estimate', 'estimated',
                      {'seconds': round(own), 'span': round(tE-t0), 'carriers': len(self.carriers), 'thirdShare': round(third, 2),
                       'penalty': a['end'] == 'foul'})
        # runs beyond the last defender or ahead of the ball
        for r in self.runs:
            if r['beyond'] or r['ahead']:
                self._add('scored', 'run_beyond', r['t0'], self._phase_of(r['t1']), 'tracking', 'measured', dict(r), [r['pid']])
                if r['nearestM'] is not None and r['nearestM'] > TRACK_M:
                    self._add('conceded', 'untracked_run', r['t1'], self._phase_of(r['t1']), 'tracking', 'measured', dict(r), [r['pid']])
                break
        # numbers around the ball in the decisive phase: the middle count over the samples the ball was seen in it (tracked,
        # not an island of the track), the attackers' count rounded down and the defenders' up. One frame's count claims
        # too much where the tracking loses people: amateur 78:26, 'one defender against two attackers' at the goal line
        # while three defenders and the keeper stood in the box unplaced; over the phase, around the dribbler, they were there
        dec = next((ph for ph in self.phases if ph['key'] == 'decisive'), None)
        if dec is not None:
            k = self._at(dec['tKey'])
            sel = self._seen(dec['t0'], dec['t1'])
            if len(sel) >= NUMBERS_MIN:
                att = int(np.percentile(c['att'][sel], 50, method='lower'))
                dfn = int(np.percentile(c['deff'][sel], 50, method='higher'))
                # a tie is no finding: the tracking places defenders in a crowded goalmouth least (amateur 78:26, '3 v 3'
                # around the ball with three defenders, keeper included, against two attackers on the video)
                if att >= 2 and att > dfn and float(np.median(c['ndef'][sel])) >= 3:
                    self._add('scored', 'numbers', dec['tKey'], 'decisive', 'tracking', 'measured', {'att': att, 'def': dfn})
                    self._add('conceded', 'outnumbered', dec['tKey'], 'decisive', 'tracking', 'measured', {'att': att, 'def': dfn})
            gdec = c['gs'][k]
            if self.beaten and self.facts.get('coverBeatenAt') is not None:
                self._add('conceded', 'cover_beaten', self.facts['coverBeatenAt'], 'decisive', 'tracking', 'measured',
                          {'beaten': self.beaten, 'left': None if not np.isfinite(gdec) else int(gdec)}, self.beaten)
            self.facts['goalSideDecisive'] = None if not np.isfinite(gdec) else int(gdec)
        # support around the carrier in the development
        dev = next((ph for ph in self.phases if ph['key'] == 'development'), None)
        if dev is not None:
            opts = self._options(dev['tKey'])
            if opts is not None and len(opts[1]) >= 2:
                self._add('scored', 'support_options', dev['tKey'], 'development', 'tracking', 'estimated',
                          {'carrier': opts[0], 'options': opts[1]}, [opts[0]]+opts[1])
            w = self._width(dev['tKey'])
            if w is not None and w >= WIDTH_M and secs >= WIDTH_MIN_S:
                self._add('scored', 'width', dev['tKey'], 'development', 'tracking', 'measured', {'metres': round(w)})
            # pressure on the ball while the attack developed
            lo, hi = self._at(dev['t0']), self._at(dev['t1'])
            near = c['near'][lo:hi+1]
            near = near[np.isfinite(near)]
            if len(near) >= 5:
                med = float(np.median(near))
                self.facts['pressureM'] = round(med, 1)
                if med >= PRESS_M:
                    self._add('conceded', 'no_pressure', dev['t0'], 'development', 'tracking', 'measured', {'metres': round(med)})
        # rest defence and recovery (open play after a turnover)
        if quick and g0 and g0['outfield'] >= REST_SEEN and g0['ballFromGoalM'] >= REST_FROM_M and g0['goalSide'] <= REST_MAX:
            self._add('conceded', 'rest_defence', t0, 'buildup', 'tracking', 'measured', dict(g0))
            if g5 and g5['outfield'] >= REST_SEEN and g5['goalSide'] <= g0['goalSide'] and tE-t0 > RECOVER_S+1:
                k0, k5 = self._at(t0), self._at(t0+RECOVER_S)
                adv = c['dep'][k5]-c['dep'][k0] if np.isfinite(c['dep'][k5]) and np.isfinite(c['dep'][k0]) else None
                if adv is not None and adv >= 10:
                    self._add('conceded', 'slow_recovery', t0+RECOVER_S, self._phase_of(t0+RECOVER_S), 'tracking', 'measured',
                              {'g5': g5['goalSide'], 'seen': g5['outfield'], 'metres': round(adv)})
        # the strike
        st = f.get('strike') or {}
        if a['end'] == 'strike' and _num(st.get('nearestDefenderM')):
            self.facts['strikeNearestM'] = st['nearestDefenderM']
            if st['nearestDefenderM'] >= STRIKE_FREE_M:
                self._add('scored', 'space_strike', st['t'], 'finish', 'tracking', 'estimated', {'metres': st['nearestDefenderM']})
                self._add('conceded', 'strike_not_closed', st['t'], 'finish', 'tracking', 'estimated', {'metres': st['nearestDefenderM']})
        # the key-moments episodes inside the attack
        for e in self.g.eps_all or []:
            te = float(e.get('tKey', -1))
            if not (t0-1.0 <= te <= tE+.5) or e.get('reliability') == 'low':
                continue
            side = 'scored' if (e['team'] == self.team and e.get('category') == 'positive') else (
                'conceded' if (e['team'] == self.opp and e.get('category') == 'improvement') else None)
            if side is None or e.get('kind') not in gl.EPISODE_WORDS:
                continue
            focus = (e.get('players') or {}).get('focus') or []
            pid = self.d.index_of.get(focus[0]) if focus else None
            weight = {'high': 1.0, 'medium': .85}.get(e.get('reliability'), .7)
            self._add(side, 'episode', te, self._phase_of(te), 'key moment', e.get('interpretation') or 'plausible',
                      {'kind': e['kind'], 'id': e.get('id'), 'pid': pid}, [pid], influence=INFLUENCE['episode']*weight,
                      category=EPISODE_CATEGORY.get(e.get('detector')))
        # an organised defence beaten: nothing the conceding team did stands out
        if a['end'] != 'foul' and not any(x['side'] == 'conceded' and x['influence'] >= .55 for x in self.cands):
            gd = self.facts.get('goalSideDecisive')
            closed = _num(self.facts.get('strikeNearestM')) and self.facts['strikeNearestM'] <= ORGANISED_PRESS_M
            if (gd is not None and gd >= ORGANISED_GOAL_SIDE) or closed:
                self._add('conceded', 'organised_beaten', dec['tKey'] if dec else tE, 'decisive', 'tracking', 'measured',
                          {'goalSide': gd, 'strikeM': self.facts.get('strikeNearestM')})
        self._select()

    def _own_seconds(self, t0, t1):
        """Seconds of [t0, t1] in which possession v2 named the scoring team on the ball."""
        p = gl._possession(self.g.rec2)
        if p is None:
            return 0.0
        cols, _ = p
        code = 0 if self.team == 'A' else 1
        lo, hi = np.maximum(cols['t0'], t0), np.minimum(cols['t1'], t1)
        return float(np.sum(np.where((cols['state'] == code) & (hi > lo), hi-lo, 0.0)))

    def strike_place(self):
        """Where the ball was struck from: the ball at the strike's sample (the last sighting at the shooter's feet,
        goals.Goal._strike), else at the sample before it (within 0.45 s), from the goal the scoring team attacks; None
        without either."""
        d, g = self.d, self.g
        if g.t_strike is None:
            return None
        s1 = d.sample_at(g.t_strike)
        for s in (s1, s1-1):
            if 0 <= s < d.samples and np.all(np.isfinite(d.ball[s])) and d.calibrated[s] and g.t_strike-float(d.t[s]) <= .45:
                return g._ball_place(s)
        return None

    def _first_mine(self, start):
        """Start of the scoring team's first possession v2 run that ends after `start`, or None."""
        p = gl._possession(self.g.rec2)
        if p is None:
            return None
        cols, _ = p
        code = 0 if self.team == 'A' else 1
        idx = np.flatnonzero((cols['state'] == code) & (cols['t1'] > start))
        return float(max(start, cols['t0'][idx[0]])) if len(idx) else None

    def _observed_control(self, t, team):
        """Did possession v2 observe `team` in control of the ball at time t (a run of it, designation observed)?"""
        p = gl._possession(self.g.rec2)
        if p is None:
            return False
        cols, _ = p
        i = int(np.searchsorted(cols['t0'], t, side='right'))-1
        if i < 0 or t >= cols['t1'][i]:
            return False
        return int(cols['state'][i]) == (0 if team == 'A' else 1) and int(cols['designation'][i]) == 1

    def _loose_ball(self):
        """The conceding players who came within CONTACT_M of the loose ball before the scoring team had it (see the
        patch doc): candidates 'loose_ball_lost' and 'won_loose_ball'."""
        a, d = self.attack, self.d
        if gl._possession(self.g.rec2) is None:
            return
        turnover = a['kind'] in ('turnover', 'loss')
        start = a['t0']-LOOSE_BEFORE_S if turnover else a['t0']
        gain = a.get('gain') or {}
        if turnover:
            # the scoring team had it when the change says it won it, unless possession v2 named it late (the start stands)
            won_at = float(gain['wonAt']) if _num(gain.get('wonAt')) else a['t0']
            t_won = won_at if 0 <= won_at-a['t0'] <= 2.0 else a['t0']
            end = t_won+.5
        else:
            mine = self._first_mine(start)
            if mine is None or mine > a['tE']:
                return
            t_won = mine
            end = min(a['t0']+LOOSE_AFTER_S, mine+.5)
        ctx, dead = self.ctx, self.e.ctx[self.opp].phase
        s_lo, s_hi = max(0, d.sample_at(start)), min(d.samples-1, d.sample_at(end))
        free = {}
        for s in range(max(0, s_lo-int(5*LOOSE_AROUND_S)), min(d.samples-1, s_hi+int(5*LOOSE_AROUND_S))+1):
            if d.ballState[s] == 1 and d.calibrated[s] and dead[s] != cx.DEAD:
                r = d.rows(s)
                if r.stop > r.start:
                    b = d.ball[s]
                    free[s] = bool(np.min(np.hypot(d.x[r]-b[0], d.y[r]-b[1])) >= FREE_M)
        loser = d.index_of.get(gain.get('lostBy')) if gain.get('lostBy') else None   # 'last had it': the loss, said already
        contacts = {}
        for s in range(s_lo, s_hi+1):
            t = float(d.t[s])
            if s not in free or self._observed_control(t, self.opp):
                continue
            around = range(s-int(5*LOOSE_AROUND_S), s+int(5*LOOSE_AROUND_S)+1)
            if not any(free.get(k) for k in around):
                continue                              # nobody let the ball run free around here: not a loose ball
            b = d.ball[s]
            rows, pids = ctx.players(s, outfield=True, team=self.opp)
            if not len(rows):
                continue
            dist = np.hypot(d.x[rows]-b[0], d.y[rows]-b[1])
            for k in np.flatnonzero(dist <= CONTACT_M):
                pid = int(pids[k])
                if pid == loser or not self._contact_supported(s, pid):
                    continue                          # (one detection beside him, the ball elsewhere either side: no contact)
                if pid not in contacts or dist[k] < contacts[pid][0]:
                    contacts[pid] = (float(dist[k]), t)
        if not contacts:
            return
        order = sorted(contacts.items(), key=lambda kv: kv[1][1])
        last_t = order[-1][1][1]
        won = d.index_of.get(gain.get('wonBy')) if gain.get('wonBy') else None
        params = {'contacts': [{'pid': pid, 'distM': round(dm, 1), 't': round(tt, 2)} for pid, (dm, tt) in order],
                  'wonAt': round(t_won, 2), 'winner': won}
        self.facts['looseBall'] = {'contacts': len(order), 'wonAt': round(t_won, 2)}
        self._add('conceded', 'loose_ball_lost', last_t, self._phase_of(last_t) or 'buildup', 'tracking', 'measured', params,
                  [pid for pid, _ in order])
        self._add('scored', 'won_loose_ball', t_won, 'buildup', 'possession estimate', 'estimated', params, [won] if won is not None else [])

    def _contact_supported(self, s, pid):
        """Is a contact at sample s backed by another tracked ball sample within SUPPORT_AROUND samples with the player
        within SUPPORT_M of it?"""
        from .detectors import common as cm
        d, n = self.d, 0
        for k in range(max(0, s-SUPPORT_AROUND), min(d.samples-1, s+SUPPORT_AROUND)+1):
            if d.ballState[k] != 1:
                continue
            q = cm.where(d, k, pid)
            if q and math.hypot(q[0]-float(d.ball[k][0]), q[1]-float(d.ball[k][1])) <= SUPPORT_M:
                n += 1
        return n >= 2

    def _caught_high(self):
        """When the scoring team won the ball far from the conceding team's goal, how many of that team's outfield players
        were between the ball and the goal, judged only while the camera showed that corridor; the chase back."""
        a, d = self.attack, self.d
        if a['kind'] in ('turnover', 'loss'):
            t_won = a['t0']                           # possession v2 names the team late: the attack's start is the moment
        else:
            mine = self._first_mine(a['t0'])
            t_won = mine if mine is not None and mine <= a['tE'] else a['t0']
        ctx_o = self.e.ctx[self.opp]
        got = None
        for s in range(d.sample_at(t_won), min(d.samples-1, d.sample_at(t_won+2.0))+1):
            ball = self._ball(s)
            if ball is None or not d.calibrated[s] or ctx_o.dir[s] == 0:
                continue
            bd, bl = float(ctx_o.depth(ball[0], s)), float(ctx_o.lateral(ball[1], s))
            if bd < CAUGHT_FROM_M:
                return
            poly = geo.rect_in_team(ctx_o, s, gl.PEN_DEPTH, bd, bl-CORRIDOR_HALF_M, bl+CORRIDOR_HALF_M)
            px, py = geo.polygon_points(poly, step=3.0)
            if not len(px) or geo.visible_share(d.view[s], px, py, d.length, d.width) < CORRIDOR_SEEN:
                continue
            rows, pids = ctx_o.players(s)
            dep = ctx_o.depth(d.x[rows], s) if len(rows) else np.zeros(0)
            got = (s, int(np.sum(dep < bd)), bd)
            break
        if got is None or got[1] > CAUGHT_MAX:
            return
        s0, count, bd = got
        # the chase: the conceding outfield players who ran back towards their goal at CHASE_SPEED or faster within CHASE_S,
        # 25 m or less from the ball when first seen; the one who got closest to the ball is named
        chase = {}
        for s in range(s0, min(d.samples-1, d.sample_at(float(d.t[s0])+CHASE_S))+1):
            ball = self._ball(s)
            if ball is None:
                continue
            rows, pids = ctx_o.players(s)
            for i, pid in zip(rows, pids):
                back = -float(ctx_o.dir[s])*float(np.nan_to_num(d.vx[i]))      # towards his own goal
                dist = math.hypot(float(d.x[i])-ball[0], float(d.y[i])-ball[1])
                rec = chase.setdefault(int(pid), {'pid': int(pid), 'speed': 0.0, 'closest': dist, 'from': dist})
                rec['speed'] = max(rec['speed'], back)
                rec['closest'] = min(rec['closest'], dist)
        runners = [r for r in chase.values() if r['speed'] >= CHASE_SPEED and r['from'] <= 25.0]
        best = min(runners, key=lambda r: r['closest']) if runners else None
        params = {'count': count, 'ballFromGoalM': round(bd, 1), 't': round(float(d.t[s0]), 2), 'wonAt': round(t_won, 2)}
        if best:
            params.update(chaser=best['pid'], speed=round(best['speed'], 1), closest=round(best['closest'], 1),
                          fromM=round(best['from'], 1))
        self.facts['caughtHigh'] = {'goalSide': count, 'ballFromGoalM': round(bd, 1)}
        self._add('conceded', 'caught_high', float(d.t[s0]), self._phase_of(float(d.t[s0])) or 'buildup', 'tracking', 'measured',
                  params, [best['pid']] if best else [])

    def _goal_side(self, t):
        """{goalSide, outfield, ballFromGoalM, t}: the conceding outfield players between the ball and their goal at t."""
        d = self.d
        s = d.sample_at(t)
        ball = self._ball(s)
        if ball is None or not d.calibrated[s]:
            return None
        ctx_d = self.e.ctx[self.opp]
        rows, _ = ctx_d.players(s)
        if len(rows) < 3 or ctx_d.dir[s] == 0:
            return None
        bd = float(ctx_d.depth(ball[0], s))
        # in the conceding team's own frame: deeper means nearer its own goal line (depth 0); _goal_side from the far end
        side = _goal_side(self.L-ctx_d.depth(d.x[rows], s), ctx_d.lateral(d.y[rows], s), self.L-bd,
                          float(ctx_d.lateral(ball[1], s)), self.L)
        return {'goalSide': int(np.sum(side)), 'outfield': int(len(rows)), 'ballFromGoalM': round(bd, 1),
                't': round(float(d.t[s]), 2)}

    def _options(self, t):
        """(carrier index, [open options]) at t: the scoring team's carrier (possession v2) and team-mates OPTION_MIN_M ..
        OPTION_MAX_M away with no opponent within LANE_M of the straight line to them."""
        from . import geometry as geo
        d, ctx = self.d, self.ctx
        s = d.sample_at(t)
        c = int(d.possCarrier[s])
        if c < 0 or d.team_of[c] != (1 if self.team == 'A' else 2):
            return None
        from .detectors import common as cm
        p = cm.where(d, s, c)
        if not p:
            return None
        rows, pids = ctx.players(s, outfield=True, team=self.team)
        orows, _ = ctx.players(s, outfield=False, team=self.opp)
        ox, oy = d.x[orows], d.y[orows]
        out = []
        for i, pid in zip(rows, pids):
            if int(pid) == c:
                continue
            dist = math.hypot(float(d.x[i])-p[0], float(d.y[i])-p[1])
            if OPTION_MIN_M <= dist <= OPTION_MAX_M and not geo.lane_blocked(ox, oy, p[0], p[1], float(d.x[i]), float(d.y[i]), width=LANE_M):
                out.append(int(pid))
        return c, out

    def _width(self, t):
        d, ctx = self.d, self.ctx
        s = d.sample_at(t)
        rows, _ = ctx.players(s, outfield=True, team=self.team)
        if len(rows) < WIDTH_SEEN or not d.calibrated[s]:
            return None
        lat = ctx.lateral(d.y[rows], s)
        return float(np.max(lat)-np.min(lat))

    def _select(self):
        def strength(x):
            return x['influence']*SURE_WEIGHT.get(x['sure'], .8)
        out = {}
        for side in ('scored', 'conceded'):
            items = sorted((x for x in self.cands if x['side'] == side and x['influence'] >= MIN_INFLUENCE), key=lambda x: -strength(x))
            seen, picked = set(), []
            for x in items:
                key = (x['type'], x['params'].get('kind'))
                if key in seen:
                    continue
                seen.add(key)
                picked.append(x)
                if len(picked) >= (TOP_IMPROVEMENTS if side == 'conceded' else TOP):
                    break
            out[side] = picked
        self.picked = out

    # ------------------------------------------------------------ words
    # The coach's words (goals.py THE WORDS): each phase and each item a few sentences that tell the play (players by
    # voice.Ref, a paragraph's later mentions short, teams as 'Team A', a distance or a count as what it means, clock times
    # kept, an estimate worded tentatively and said once a paragraph at most), and a 'detail' with the numbers behind them.
    def _who(self, names, pid=None, person_id=None, label=None):
        """A person by label (the older form, for the technical details; the prose names people through _ref)."""
        if pid is None and person_id is not None:
            pid = self.d.index_of.get(person_id)
        if pid is not None:
            return names.person(int(pid), with_role=False)
        return label or 'a player'

    def _ref(self, names, pid=None, person_id=None, label=None, t=None):
        """The voice.Ref of a person (a MatchData index, a person id or a label), or None."""
        if pid is None and person_id is not None:
            pid = self.d.index_of.get(person_id)
        if pid is not None:
            return gl.ref(names, self.d, int(pid), t)
        return gl.ref(names, self.d, str(label), t) if label else None

    def _text(self, x, names, clock):
        """A candidate in the coach's words (goal_review reads it as the moment's 'observed')."""
        return self._item_words(x, names, clock)[0]

    def _item_words(self, x, names, clock):
        """(text, detail) of a candidate (what went well / what could have been better)."""
        p, k, t, sure = x['params'], x['type'], x['t'], x.get('sure')
        tn, on = gl.team_name(names, self.team), gl.team_name(names, self.opp)
        m = gl.mentions(names, self.d, t)
        if k == 'quick_transition':
            g0, ge = p.get('g0'), p.get('gEnd')
            text = vc.soft(sure, f"{tn} went forward as soon as they won the ball and scored {gl.secs(p['seconds'])} later, "
                                 f"before {on} could get back",
                           f"{vc.cap(gl.EST)}, {tn} went forward as soon as they won it and scored "
                           f"{gl.secs(p['seconds'], about=True)} later, before {on} could get back")
            det = f"Scored {p['seconds']:.0f} s after winning the ball (possession estimate)"
            if g0 and g0.get('outfield', 0) >= REST_SEEN:
                text += f": when it was won, {on} had {_back(g0['goalSide'])} behind the ball"
                det += f"; {g0['goalSide']} of {g0['outfield']} {on} outfield players in view goal-side when it was won"
                if ge and ge.get('outfield', 0) >= 3:
                    text += f", and {'none' if ge['goalSide'] == 0 else vc.count(ge['goalSide'])} by the time it was struck"
                    det += f", {ge['goalSide']} when the ball was struck"
            return text + '.', det + '.'
        if k == 'direct_progression':
            return (f"{tn} went forward directly: the ball travelled {gl.length_words(p['metres'], self.L)} towards goal in "
                    f"{gl.secs(p['seconds'])}.", f"The ball travelled about {p['metres']} m towards goal in {p['seconds']:.0f} s.")
        if k == 'carry':
            who, far = m(self._ref(names, pid=p['pid'], t=t)), gl.far_words(p['metres'])
            text = vc.soft(sure, f"{vc.cap(who)} carried the ball {far} forward.", f"{vc.cap(gl.EST)}, {who} carried it {far} forward.",
                           f"{vc.cap(who)} may have carried the ball {far} forward.")
            return text, f"Carried the ball about {p['metres']} m forward (possession estimate: who was on the ball)."
        if k == 'sustained':
            what = 'the penalty' if p.get('penalty') else 'the goal'
            often = vc.often(p['seconds']/max(1.0, float(p['span'])))
            third = (f", with the ball in the final third {vc.often(p['thirdShare'])}" if p.get('thirdShare', 0) >= .3 else '')
            text = vc.soft(sure, f"{tn} kept the ball: they had it {often} in the build-up to {what}{third}.",
                           f"{tn} kept the ball: {gl.EST}, they had it {often} in the build-up to {what}{third}.")
            det = (f"Had the ball about {p['seconds']} of the {p['span']} s before {what} (possession estimate)"
                   + (f"; the ball in the attacking third {round(100*p['thirdShare'])}% of the time" if p.get('thirdShare', 0) >= .3 else '')
                   + '.')
            return text, det
        if k == 'run_beyond':
            r = self._ref(names, pid=p['pid'], t=p.get('t0', t))
            level = p['beyond'] and _num(p.get('nearestM')) and p['nearestM'] < LEVEL_M
            where = (f"level with {on}'s last defender" if level else f"beyond {on}'s last defender" if p['beyond']
                     else 'ahead of the ball')
            pace = vc.pace(p.get('speed'))
            text = (f"{m(r, start=True)} made {vc.run(p['metres'])} towards goal{' ' + pace if pace else ''}, ending {where}"
                    + (f", and was the next player on the ball ({gl.EST})" if p['next'] else '') + '.')
            where_d = (f"level with the last outfield defender (one within {max(1.0, p['nearestM']):.0f} m)" if level else
                       'beyond the last outfield defender' if p['beyond'] else 'ahead of the ball')
            return text, (f"Run of about {p['metres']:.0f} m towards goal at {p['speed']:.0f} m/s, ending {where_d}"
                          + ('; the next player on the ball' if p['next'] else '') + '.')
        if k == 'untracked_run':
            r = self._ref(names, pid=p['pid'], t=p.get('t1', t))
            return (f"{m(r, start=True)} made a run that {on} did not track: when it ended, the nearest {on} player was "
                    f"{vc.near(p['nearestM'])} them.", f"When the run ended no {on} player was within {p['nearestM']:.0f} m.")
        if k in ('numbers', 'outnumbered'):
            att, dfn = p['att'], p['def']
            det = (f"{att} {tn} player{'s' if att != 1 else ''} within {NEAR_M:.0f} m of the ball at the decisive moment, against "
                   f"{dfn} defender{'s' if dfn != 1 else ''} (keeper included).")
            if k == 'numbers':
                lead = (f"{tn} got more players around the ball than {on} at the decisive moment" if att > dfn else
                        f"{tn} matched {on}'s numbers around the ball at the decisive moment")
                return f"{lead}: {vc.count(att, 'attacker')} near it against {vc.count(dfn, 'defender')}, counting the goalkeeper.", det
            lead = (f"{on} had fewer players around the ball than {tn} at the decisive moment" if att > dfn else
                    f"{on} could only match {tn}'s numbers around the ball at the decisive moment")
            return f"{lead}: {vc.count(dfn, 'defender')}, counting the goalkeeper, against {vc.count(att, 'attacker')}.", det
        if k == 'cover_beaten':
            refs = [self._ref(names, pid=i, t=t) for i in p['beaten'][:3]]
            who = gl.people(m, refs, on)
            text = f"{on}'s cover was beaten at {clock(t)}"
            if who:
                text += f": {who} {'was' if len(p['beaten'][:3]) == 1 else 'were'} between the ball and goal, and the ball got past them"
            left = p.get('left')
            if left is not None and left <= 1:
                text += f", leaving {_back(left)} behind it"
            det = (f"Cover broke down at {clock(t)}: {len(p['beaten'])} player{'s' if len(p['beaten']) != 1 else ''} goal-side, "
                   f"then behind the ball" + (f"; {left} left goal-side" if left is not None else '') + '.')
            return text + '.', det
        if k == 'support_options':
            carrier, n = m(self._ref(names, pid=p['carrier'], t=t)), len(p['options'])
            mates = f"{vc.count(n, 'team-mate')} within range, each with a clear line from the ball"
            text = vc.soft(sure, f"{tn} supported the ball well: {carrier} had {mates}.",
                           f"{tn} supported the ball well: {gl.EST}, {carrier} had {mates}.")
            return text, (f"{n} open option{'s' if n != 1 else ''} {OPTION_MIN_M:.0f}-{OPTION_MAX_M:.0f} m from the carrier "
                          f"(a straight line clear of opponents, not a pass).")
        if k == 'width':
            share = p['metres']/max(1.0, self.W)
            words = 'almost the full width' if share >= .85 else 'most of the width' if share >= .58 else 'much of the width'
            return (f"{tn} kept the width while the attack developed, with players spread across {words} of the pitch.",
                    f"The team spread about {p['metres']} m across the pitch while the attack developed.")
        if k == 'no_pressure':
            return (f"{on} let the attack develop without much pressure on the ball: their nearest player was usually "
                    f"{vc.near(p['metres'])} it, not close enough to challenge.",
                    f"Nearest {on} player {p['metres']} m from the ball on a typical moment of the development.")
        if k == 'rest_defence':
            n = p['goalSide']
            back = ('no outfield player was' if n == 0 else 'only one outfield player was' if n == 1 else
                    f'only {vc.count(n)} outfield players were')
            far = f"in {tn}'s half" if p['ballFromGoalM'] >= self.L/2 else 'well away from their goal'
            return (f"{on} had few players back when they lost the ball: {back} behind it, with the ball still {far}.",
                    f"{n} of {p['outfield']} outfield players in view goal-side when the ball was lost, {p['ballFromGoalM']:.0f} m "
                    f"from goal.")
        if k == 'slow_recovery':
            far = 'a long way forward' if p['metres'] >= 25 else 'further forward'
            return (f"{on} did not recover in time: {gl.secs(RECOVER_S)} after losing the ball they still had {_back(p['g5'])} "
                    f"behind it, while the ball had moved {far}.",
                    f"Still {p['g5']} of {p['seen']} goal-side {RECOVER_S:.0f} s later, as the ball travelled {p['metres']} m.")
        if k in ('space_strike', 'strike_not_closed'):
            near = vc.near(p['metres'])
            det = f"No {on} outfield player within {p['metres']:.0f} m of the ball when it was struck."
            if k == 'space_strike':
                return vc.soft(sure, f"The finish came with space: the nearest {on} outfield player was {near} the ball when it "
                                     f"was struck.",
                               f"There appears to have been space for the finish: the nearest {on} outfield player was {near} "
                               f"the ball when it was struck."), det
            return vc.soft(sure, f"Nobody closed the strike down: the nearest {on} outfield player was {near} the ball when it "
                                 f"was struck.",
                           f"The strike does not appear to have been closed down: the nearest {on} outfield player was {near} "
                           f"the ball when it was struck."), det
        if k in ('penalty_won', 'penalty_conceded'):
            r = self._ref(names, person_id=p.get('who'), label=p.get('label'), t=t)
            spot = gl.at_words(p.get('ball'))
            on_it = (f" with {m(r)} on the ball{spot}" if gl.informative(r) else f" with the ball{spot}" if spot else '')
            early = gl.FOUL_EARLIER if gl.outside(p.get('ball')) else ''
            det = f"The attack stopped at {clock(t)}{gl.Goal._where(p.get('ball'))} (possession estimate)."
            if k == 'penalty_won':
                return (vc.soft(sure, f"{tn}'s attack won a penalty: it stopped at {clock(t)}{on_it}.",
                                f"{tn}'s attack won a penalty: {gl.EST}, it stopped around {clock(t)}{on_it}.") + early), det
            return (vc.soft(sure, f"{on} gave away a penalty at {clock(t)}, when {tn}'s attack stopped{on_it}.",
                            f"{on} gave away a penalty around {clock(t)}: {gl.EST}, {tn}'s attack stopped there{on_it}.")
                    + f"{early} Watch the challenge on the video: the contact itself can't be seen on the tracking."), det
        if k == 'organised_beaten':
            gs_, sm = p.get('goalSide'), p.get('strikeM')
            behind = gs_ is not None and gs_ >= ORGANISED_GOAL_SIDE
            closed = _num(sm) and sm <= ORGANISED_PRESS_M
            parts = ([f"{vc.count(gs_, 'player')} behind the ball at the decisive moment"] if behind else []) + \
                ([f"a player {vc.near(sm)} the ball when it was struck"] if closed else [])
            lead = (f"{on}'s defence was in place and still got beaten" if behind else f"{on} closed the ball down at the strike")
            det = '; '.join(([f"{gs_} outfield players goal-side at the decisive moment"] if gs_ is not None else [])
                            + ([f"the ball closed down to {sm:.0f} m at the strike"] if _num(sm) else [])) + '.'
            return (f"{lead}: they had {gl.join(parts)}. The tracking shows no clear defensive mistake, so the credit goes to "
                    f"{tn}'s attack."), det
        if k == 'loose_ball_lost':
            cs = p['contacts']
            refs = [self._ref(names, pid=c['pid'], t=c['t']) for c in cs]
            who = gl.people(m, refs, on)
            near = vc.near(min(c['distM'] for c in cs))
            if len(cs) == 1:
                text = (f"{vc.cap(who)} was {near} a loose ball at {clock(cs[0]['t'])} but did not keep it or clear it, and "
                        f"{tn} came away with it by {clock(p['wonAt'])}.")
            else:
                text = (f"{vc.cap(who)} were {near} a loose ball between {clock(cs[0]['t'])} and {clock(cs[-1]['t'])}, but "
                        f"{'neither of them' if len(cs) == 2 else 'none of them'} kept it or cleared it, and {tn} came away "
                        f"with it by {clock(p['wonAt'])}.")
            det = ('; '.join(f"{c['distM']:.0f} m from the loose ball at {clock(c['t'])}" for c in cs)
                   + f"; {tn} had it by {clock(p['wonAt'])} (possession estimate).")
            return text, det
        if k == 'won_loose_ball':
            cs = p['contacts']
            rw = self._ref(names, pid=p['winner'], t=p['wonAt']) if p.get('winner') is not None else None
            winner = m(rw) if gl.informative(rw) else tn                 # mentioned in the text's order: the winner first
            others = gl.people(m, [self._ref(names, pid=c['pid'], t=c['t']) for c in cs], on)
            line = (f"won the loose ball around {clock(p['wonAt'])}, even though {others} had got "
                    f"{vc.near(min(c['distM'] for c in cs))} it first.")
            text = vc.soft(sure, f"{vc.cap(winner)} {line}", f"{vc.cap(gl.EST)}, {winner} {line}")
            return text, (f"Came away with it at {clock(p['wonAt'])} (possession estimate), after {len(cs)} {on} "
                          f"player{'s' if len(cs) != 1 else ''} within {CONTACT_M:.1f} m of it.")
        if k == 'caught_high':
            won_at = p.get('wonAt', p['t'])
            when = 'just after' if abs(p['t']-won_at) >= .5 else 'when'
            half = f"in {on}'s half" if p['ballFromGoalM'] < self.L/2 else f"in {tn}'s half"
            nobody = 'no' if p['count'] == 0 else 'only one'
            text = (f"{on} got caught too far forward: {when} {tn} won the ball {half} around {clock(won_at)}, {nobody} {on} "
                    f"outfield player was between the ball and their own goal (as far as the camera showed), so "
                    + ('the way to goal was open.' if p['count'] == 0 else 'there was little cover in the way.'))
            det = (f"{p['count']} {on} outfield players between the ball and the goal at {clock(p['t'])}, the ball "
                   f"{p['ballFromGoalM']:.0f} m from goal (won at {clock(won_at)})")
            if p.get('chaser') is not None:
                rc = self._ref(names, pid=p['chaser'], t=p['t'])
                pace = vc.pace(p.get('speed'))
                ran = f"{m(rc, start=True)} chased back{' ' + pace if pace else ''}"
                text += (f" {ran} but could not get close enough to challenge." if p['closest'] > 3.0 else
                         f" {ran} and got back {vc.near(p['closest'])} the ball.")
                det += (f"; a chaser ran back at up to {p['speed']:.0f} m/s from {p['fromM']:.0f} m and got no closer than "
                        f"{p['closest']:.0f} m")
            return text, det + '.'
        if k == 'episode':
            r = self._ref(names, pid=p['pid'], t=t) if p.get('pid') is not None else None
            team = tn if x['side'] == 'scored' else on
            words = gl.EPISODE_WORDS.get(p['kind'], p['kind'])
            text = gl.episode_words(p['kind'], m(r) if r is not None else None, team, clock(t), sure)
            return (text or f"{team}: {words} at {clock(t)}.",
                    f"Key moment at {clock(t)}: {words} ({sure} reading).")
        return k, ''

    def _phase_text(self, ph, names, clock):
        """What happened in the phase, in the coach's words (never an event the data cannot show)."""
        return self._phase_words(ph, names, clock)[0]

    def _phase_words(self, ph, names, clock):
        """(text, detail) of a phase: the coach's sentences and the measurements behind them."""
        tn, on = gl.team_name(names, self.team), gl.team_name(names, self.opp)
        m = gl.mentions(names, self.d, ph['tKey'])
        if ph['key'] == 'buildup':
            return self._buildup_words(ph, names, clock, m, tn, on)
        if ph['key'] == 'development':
            return self._development_words(ph, names, clock, m, tn, on)
        if ph['key'] == 'decisive':
            return self._decisive_words(ph, names, clock, m, tn, on)
        return '', ''

    def _buildup_words(self, ph, names, clock, m, tn, on):
        a = self.attack
        gain = a.get('gain')
        loose = next((x for x in self.cands if x['type'] == 'loose_ball_lost'), None)

        def loose_tail():
            """(the loose ball before the gain in words, its numbers), mentioned after the gain (the text's order)."""
            if not loose:
                return '', ''
            cs = loose['params']['contacts']
            who = gl.people(m, [self._ref(names, pid=c['pid'], t=c['t']) for c in cs], on)
            return (f" Just before, {who} had been {vc.near(min(c['distM'] for c in cs))} the loose ball without keeping it.",
                    f" {len(cs)} {on} player{'s' if len(cs) != 1 else ''} within {CONTACT_M:.1f} m of the loose ball before it.")
        if a['kind'] == 'turnover' and gain:
            lost = self._ref(names, person_id=gain.get('lostBy'), label=gain.get('lostByLabel'), t=ph['tKey'])
            if lost is not None and self._away_from_ball(gain.get('lostBy'), ph['tKey']):
                lost = None                          # the possession estimate's loser was not at the ball: not named
            won = self._ref(names, person_id=gain.get('wonBy'), label=gain.get('wonByLabel'), t=ph['tKey'])
            lost = lost if gl.informative(lost) else None
            won = won if gl.informative(won) else None
            text = f"{tn} won the ball{self._zone_words(ph['tKey'])} around {clock(ph['tKey'])}"
            if lost and won:
                text += f"; {gl.EST}, {m(lost)} had it last and {m(won)} came away with it"
            elif won:
                text += f"; {gl.EST}, {m(won)} came away with it"
            elif lost:
                text += f"; {gl.EST}, {m(lost)} had it last"
            tail, tail_d = loose_tail()
            return text + '.' + tail, f"Won the ball{self._zone(ph['tKey'])} at {clock(ph['tKey'])} (possession estimate)." + tail_d
        if a['kind'] == 'loss':
            return (f"The attack began when {on} lost control of the ball around {clock(a['t0'])}; how {tn} won it is not clear "
                    f"from the tracking.", f"{on}'s last possession ended at {clock(a['t0'])} (possession estimate).")
        if a['kind'] == 'restart' and a.get('restart'):
            rs = a['restart']
            if rs.get('type') in (None, 'UNKNOWN_RESTART'):
                return (f"The attack began after a break in play that ended around {clock(rs['t'])}; PitchIQ could not tell "
                        f"which restart it was.", f"Stoppage ended at {clock(rs['t'])} (the match state's estimate).")
            w = gl.RESTART_WORDS.get(rs.get('type'), 'restart')
            by = rs.get('team')
            det = f"Restart ({w}) at {clock(rs['t'])}."
            if by == self.team:
                return f"The attack began with a {tn} {w} at {clock(rs['t'])}.", det
            if by == self.opp:
                return f"The attack began with a {on} {w} at {clock(rs['t'])}, and {tn} won the ball after it.", det
            return f"The attack began with {gl._a(w)} at {clock(rs['t'])}.", det
        if a['kind'] == 'possession':
            longer = ' They had it for longer than this review shows.' if a.get('extended') else ''
            return (f"{tn} had the ball from around {clock(a['t0'])}, {gl.EST}; how they won it is not clear from the "
                    f"tracking.{longer}", f"In possession from {clock(a['t0'])} (possession estimate)"
                    + ('; the possession began earlier' if a.get('extended') else '') + '.')
        return (f"PitchIQ did not see how this attack started; the review picks it up at {clock(a['t0'])}.",
                f"Review starts at {clock(a['t0'])}.")

    def _development_words(self, ph, names, clock, m, tn, on):
        c = self.series
        i0, i1 = self._at(ph['t0']), self._at(ph['t1'])
        dd = c['dep'][i0:i1+1]
        ok = np.isfinite(dd)
        span = ph['t1']-ph['t0']
        lead = f"Between {clock(ph['t0'])} and {clock(ph['t1'])}, " if span >= 3.0 and clock(ph['t0']) != clock(ph['t1']) else ''
        sents, det = [], []
        if ok.sum() >= 2:
            prog = float(dd[ok][-1]-dd[ok][0])
            lat = c['lat'][i0:i1+1][ok]
            channel = 'centre' if abs(float(np.median(lat))) < self.W/6 else ('left' if float(np.median(lat)) > 0 else 'right')
            quick = ' quickly' if prog >= 10 and span > 0 and prog/span >= QUICK_MS else ''
            then = '' if lead else ' then'
            if prog >= 25:
                move = f"{tn}{then} moved the ball a long way forward{quick} {WAY[channel]}"
            elif prog >= 3:
                move = f"{tn}{then} moved the ball forward{quick} {WAY[channel]}"
            elif prog > -3:
                move = f"the play stayed {SIDE[channel]} without {tn} gaining ground"
            else:
                move = f"the ball went backwards {SIDE[channel]}"
            det.append(f"the ball moved about {abs(prog):.0f} m {'towards goal' if prog >= -.5 else 'back'} down the {channel}")
            if len(lat) >= 6 and float(np.max(lat)-np.min(lat)) >= SWITCH_M:
                early, late = float(np.median(lat[:len(lat)//2])), float(np.median(lat[-max(2, len(lat)*3//10):]))
                if early*late < 0 and min(abs(early), abs(late)) >= 8.0:
                    e_side, l_side = ('left' if early > 0 else 'right'), ('left' if late > 0 else 'right')
                    move += (f" and then switched the play to the {l_side}" if prog >= 3 and channel == e_side else
                             f", and the play was switched from the {e_side} to the {l_side}")
                    det.append(f"it switched from the {e_side} to the {l_side}")
            sents.append(vc.cap(lead+move) + '.')
            lead = ''
        on_ball = [x for x in self.carriers if x['tLast'] > ph['t0'] and x['t'] < ph['t1'] and x['pid'] is not None]
        if on_ball:
            refs = [self._ref(names, pid=x['pid'], t=x['t']) for x in on_ball]
            named = [r for r in refs if gl.informative(r)]
            if len(refs) >= 2 and len(named) == len(refs) and len(refs) <= 3:
                sents.append(vc.cap(f"{lead}{gl.EST}, {gl.people(m, refs, tn)} had it in turn."))
            elif len(refs) >= 2:
                sents.append(vc.cap(f"{lead}{gl.EST}, {vc.count(len(refs))} different {tn} players had it in turn"
                                    + (f", among them {gl.people(m, named[:2], tn)}" if named else '') + '.'))
            elif named:
                x = on_ball[0]
                held = self._held(x['id'], ph['t0'], ph['t1'])
                alone = ph['t1'] > ph['t0'] and held >= ON_IT_SHARE*(ph['t1']-ph['t0'])
                sents.append(vc.cap(f"{lead}{gl.EST}, {m(named[0])} {'was on it' if alone else 'was one of those on it'}."))
            det.append(f"on the ball (estimated): {len(on_ball)} player{'s' if len(on_ball) != 1 else ''}")
        runs = [r for r in self.runs if r['t0'] < ph['t1'] and r['t1'] > ph['t0']]
        if runs:
            r = runs[0]
            pace = vc.pace(r['speed'])
            sents.append(f"{m(self._ref(names, pid=r['pid'], t=r['t0']), start=True)} made {vc.run(r['metres'])} forward off the "
                         f"ball{' ' + pace if pace else ''}.")
            det.append(f"a run of about {r['metres']:.0f} m forward off the ball at {r['speed']:.0f} m/s")
        k_ = self._at(ph['tKey'])
        if _countable(c['gs'][k_], c['ndef'][k_]):
            sents.append(vc.cap(f"{_behind(on, c['gs'][k_], c['ndef'][k_])} at {clock(ph['tKey'])}."))
            det.append(f"{int(c['gs'][k_])} {on} outfield players goal-side at {clock(ph['tKey'])} ({int(c['ndef'][k_])} in view)")
        if not sents:
            return (f"From {clock(ph['t0'])} to {clock(ph['t1'])} the attack moved on, but PitchIQ placed too little of it to say "
                    f"more.", '')
        return ' '.join(sents), (vc.cap('; '.join(det)) + '.') if det else ''

    def _decisive_words(self, ph, names, clock, m, tn, on):
        a, c = self.attack, self.series
        events, sents, det = [], [], []
        cb, bx = self.facts.get('coverBeatenAt'), self.facts.get('boxAt')
        beaten = []
        if cb is not None and ph['t0'] <= cb <= ph['t1']:
            events.append((cb, f"{on}'s cover was beaten at {clock(cb)}"))
            beaten = [self._ref(names, pid=i, t=cb) for i in self.beaten[:3]]
            det.append(f"cover beaten at {clock(cb)}" + (f" ({len(self.beaten)} goal-side player{'s' if len(self.beaten) != 1 else ''} "
                                                         f"then behind the ball)" if self.beaten else ''))
        if bx is not None and ph['t0'] <= bx <= ph['t1']:
            events.append((bx, f"the ball reached the box at {clock(bx)}"))
            det.append(f"the ball in the penalty area at {clock(bx)}")
        events.sort(key=lambda e: e[0])
        k_ = self._at(ph['tKey'])
        near = float(c['near'][k_]) if np.isfinite(c['near'][k_]) else None
        close = f"the nearest {on} outfield player was {vc.near(near)} the ball" if near is not None else None
        gs_, nd = c['gs'][k_], c['ndef'][k_]
        back = None
        if _countable(gs_, nd) and cb is None:
            # the same count the development said: 'still'
            dev = next((p for p in self.phases if p['key'] == 'development'), None)
            k_dev = self._at(dev['tKey']) if dev is not None else None
            still = (k_dev is not None and _countable(c['gs'][k_dev], c['ndef'][k_dev])
                     and int(c['gs'][k_dev]) == int(gs_))
            back = _behind(on, gs_, nd, still) + (f", and {close}" if close else '')
            det.append(f"{int(gs_)} {on} outfield players goal-side at {clock(ph['tKey'])} ({int(nd)} in view)")
        if events:
            s = gl.join([e[1] for e in events])
            if close and not back:
                s += f", with the nearest {on} outfield player {vc.near(near)} the ball"
            told = [vc.cap(s) + '.']
            if beaten:
                who = gl.people(m, beaten, on)
                told.append(vc.cap(f"{who} {'was' if len(beaten) == 1 else 'were'} left on the wrong side of the ball."))
            if back and ph['tKey'] < events[0][0]-.5:          # the count first, then what happened after it
                sents.extend([f"By {clock(ph['tKey'])}, {back}."]+told)
            elif back:
                when = 'By then' if clock(events[-1][0]) == clock(ph['tKey']) else f"By {clock(ph['tKey'])}"
                sents.extend(told+[f"{when}, {back}."])
            else:
                sents.extend(told)
        elif back:
            sents.append(f"By {clock(ph['tKey'])}, {back}.")
        elif close:
            sents.append(f"At {clock(ph['tKey'])} {close}.")
        if near is not None:
            det.append(f"the nearest {on} outfield player {near:.0f} m from the ball at {clock(ph['tKey'])}")
        if a['end'] == 'foul':
            sents.append(f"The attack stopped around {clock(a['tE'])} and the penalty was given. The contact itself can't be "
                         f"seen on the tracking, so it's worth checking on the video.")
            det.append(f"the attack stopped at {clock(a['tE'])} (possession estimate)")
        if not sents:
            return f"PitchIQ saw too little of the play from {clock(ph['t0'])} to the strike to describe it.", ''
        return ' '.join(sents), (vc.cap('; '.join(det)) + '.') if det else ''

    def _finish_text(self, names, clock):
        return self._finish_words(names, clock)[0]

    def _finish_words(self, names, clock):
        """(text, detail) of the finish: the strike (or the kick) and the goal."""
        g, f = self.g, self.g.facts
        tn, on = gl.team_name(names, self.team), gl.team_name(names, self.opp)
        if self.finish is None:
            return '', ''
        if 'kick' in self.finish:
            kick, t1 = self.finish['kick'], self.finish['t1']
            went = ' went in' + ('' if clock(t1) == clock(kick) else f' at {clock(t1)}')
            det = f"The kick at {clock(kick)}; in the goal at {clock(t1)}."
            if g.kind != 'penalty':
                return f"The kick at {clock(kick)}{went}.", det
            m = gl.mentions(names, self.d, kick)
            r = self._ref(names, pid=self.taker['pid'], t=self.taker['t']) if self.taker else None
            taker = f", with {m(r)} at the penalty mark" if gl.informative(r) else ''
            return (f"The players lined up for the penalty at {clock(self.finish['t0'])}{taker}, and the kick at {clock(kick)}"
                    f"{went}.", f"The players set out for the penalty at {clock(self.finish['t0'])}; " + det[:1].lower() + det[1:])
        st = f.get('strike') or {}
        if g.t_strike is None:
            return (f"The ball went in at about {clock(g.t_in)}; PitchIQ did not track the strike itself.",
                    f"In the goal at about {clock(g.t_in)} (the strike was not tracked).")
        m = gl.mentions(names, self.d, g.t_strike)
        sp = self.strike_place() or (st if 'fromGoalM' in st else None)
        sents = [f"The ball was struck towards goal{gl.from_words(sp)} at {clock(g.t_strike)}"]
        det = [f"Struck towards goal{gl.Goal._where(sp) if sp else ''} at {clock(g.t_strike)}"]
        if self.striker:
            r = self._ref(names, pid=self.striker['pid'], t=self.striker['t'])
            if gl.informative(r):
                sents[0] += f"; {m(r)} was the player nearest to it"
            det.append('the player nearest the ball identified by label, not a confirmed scorer')
        sents[0] += '.'
        later = []
        if _num(st.get('nearestDefenderM')):
            later.append(f"the nearest {on} outfield player was {vc.near(st['nearestDefenderM'])} the ball")
            det.append(f"the nearest {on} outfield player {st['nearestDefenderM']:.0f} m away")
        if _num(st.get('keeperOffLineM')):
            later.append(f"{on}'s goalkeeper was {gl.keeper_words(st['keeperOffLineM'])}")
            det.append(f"the keeper about {st['keeperOffLineM']:.0f} m off the line (a fact, not judged)")
        if later:
            sents.append(vc.cap(gl.join(later)) + '.')
        sents.append(f"It went in at about {clock(g.t_in)}.")
        det.append(f"in the goal at about {clock(g.t_in)}")
        return ' '.join(sents), '; '.join(det) + '.'

    def _zone(self, t):
        """' in the middle third (left), about 65 m from goal' (the technical details' form), or ''."""
        k = self._at(t)
        c = self.series
        if not np.isfinite(c['dep'][k]):
            return ''
        third, channel = gl._zone(float(c['dep'][k]), float(c['lat'][k]), self.L, self.W)
        third = {'own third': 'in its own third', 'middle third': 'in the middle third', 'attacking third': 'in the attacking third'}[third]
        return f" {third} ({channel}), about {self.L-float(c['dep'][k]):.0f} m from goal"

    def _zone_words(self, t):
        """' in midfield on the left', ' in central midfield', ... (the coach's words), or ''."""
        k = self._at(t)
        c = self.series
        if not np.isfinite(c['dep'][k]):
            return ''
        return ' ' + gl.place_words(*gl._zone(float(c['dep'][k]), float(c['lat'][k]), self.L, self.W))

    # ------------------------------------------------------------ annotations
    def _evidence(self, ph, names, clock, caption):
        d, a = self.d, self.attack
        k = ph['key']
        s = d.sample_at(ph['tKey'])
        carrier = int(d.possCarrier[s]) if int(d.possCarrier[s]) >= 0 and d.team_of[int(d.possCarrier[s])] == (1 if self.team == 'A' else 2) else None
        spec = {'focus': [], 'support': [], 'opponents': [], 'relations': [], 'arrows': [], 'ballPath': d.sample_at(ph['t0'])}
        nearest = self._nearest_opp(s)
        if k == 'buildup':
            gain = a.get('gain') or {}
            won = d.index_of.get(gain.get('wonBy')) if gain.get('wonBy') else carrier
            lost = d.index_of.get(gain.get('lostBy')) if gain.get('lostBy') else None
            ball = self._ball(s)
            if lost is not None and ball is not None:
                from .detectors import common as cm
                q = cm.where(d, s, lost)
                if not q or math.hypot(q[0]-ball[0], q[1]-ball[1]) > 3.5:
                    lost = None                      # the possession estimate's loser is not at the ball here: not ringed
            if won is None:                          # nobody named: the scoring player nearest the ball (or the contest)
                won = self._nearest_mine(s, 5.0, around=None if ball else gain.get('lostBy'))
            if won is not None:
                spec['focus'].append((won, 'strength'))
            loose = next((x for x in self.cands if x['type'] == 'loose_ball_lost'), None)
            if loose:                                # the last conceding player who had a chance to play the loose ball
                spec['focus'].append((loose['params']['contacts'][-1]['pid'], 'review'))
            if lost is None:
                lost = nearest
            if lost is not None:
                spec['opponents'].append(lost)
                if won is not None:
                    spec['relations'].append((won, lost, 'opponent', True))
        elif k in ('development', 'decisive'):
            if carrier is not None:
                spec['focus'].append((carrier, 'strength'))
                spec['arrows'].append((carrier, d.sample_at(ph['t0'])))
            runs = [r for r in self.runs if r['t0'] < ph['t1'] and r['t1'] > ph['t0'] and r['pid'] != carrier]
            for r in runs[:2]:
                spec['support'].append(r['pid'])
                spec['arrows'].append((r['pid'], max(d.sample_at(ph['t0']), r['s0'])))
            if k == 'decisive' and self.beaten:
                spec['focus'].append((self.beaten[0], 'review'))
                spec['opponents'].extend(self.beaten[1:3])
            elif nearest is not None:
                spec['opponents'].append(nearest)
            if carrier is not None and nearest is not None:
                spec['relations'].append((carrier, nearest, 'opponent', k != 'decisive'))
        window = (ph['t0']-1.0, ph['t1']+.5, ph['tKey'])
        return ov.record(d, self.team, s, spec, caption, f"ev-{self.g.t:.1f}-{k}", window)

    def _finish_evidence(self, names, clock, caption):
        d, g = self.d, self.g
        t_key = self.finish['kick'] if 'kick' in self.finish else (g.t_strike if g.t_strike is not None else g.t_in)
        s = d.sample_at(t_key)
        if 'kick' not in self.finish and g.t_strike is not None and s > 0 and g.t_strike-float(d.t[s-1]) <= .45:
            s -= 1                                   # the ball at the striker's feet, before its first fast step
        spec = {'focus': [], 'support': [], 'opponents': [], 'relations': [], 'arrows': [], 'ballPath': None}
        who = self.taker or self.striker
        if who:
            spec['focus'].append((who['pid'], 'strength'))
        nearest = self._nearest_opp(s)
        if nearest is not None:
            spec['opponents'].append(nearest)
        k = self.e.ctx[self.opp].keeper(s)
        if k >= 0:
            spec['opponents'].append(int(d.pid[k]))
        if who and nearest is not None:
            spec['relations'].append((who['pid'], nearest, 'opponent', True))
        window = (self.finish['t0']-1.0, self.finish['t1']+1.0, t_key)
        return ov.record(d, self.team, s, spec, caption, f"ev-{g.t:.1f}-finish", window)

    def _away_from_ball(self, person_id, t, within=3.5):
        """Was the person (an id) seen farther than `within` metres from the placed ball at t? False when either is unknown."""
        from .detectors import common as cm
        d = self.d
        i = d.index_of.get(person_id) if person_id is not None else None
        s = d.sample_at(t)
        ball = self._ball(s)
        q = cm.where(d, s, i) if i is not None else None
        return bool(q and ball and math.hypot(q[0]-ball[0], q[1]-ball[1]) > within)

    def _nearest_mine(self, s, within, around=None):
        """The scoring team's outfield player nearest the ball at s (or, without the ball, nearest the person `around`, an
        id), when within `within` metres; else None."""
        d = self.d
        ball = self._ball(s)
        if ball is None and around is not None and d.index_of.get(around) is not None:
            from .detectors import common as cm
            q = cm.where(d, s, d.index_of[around])
            ball = (q[0], q[1], 'person') if q else None
        if ball is None:
            return None
        rows, pids = self.ctx.players(s, outfield=True, team=self.team)
        if not len(rows):
            return None
        dist = np.hypot(d.x[rows]-ball[0], d.y[rows]-ball[1])
        k = int(np.argmin(dist))
        return int(pids[k]) if dist[k] <= within else None

    def _nearest_opp(self, s):
        d = self.d
        ball = self._ball(s)
        if ball is None:
            return None
        rows, pids = self.ctx.players(s, outfield=True, team=self.opp)
        if not len(rows):
            return None
        return int(pids[int(np.argmin(np.hypot(d.x[rows]-ball[0], d.y[rows]-ball[1])))])

    # ------------------------------------------------------------ the record
    def confidence(self):
        reasons = []
        q = self.g.quality or {}
        level = 2
        if self.attack is None:
            return {'level': 'low', 'reasons': ['attack_not_located']}
        if (q.get('placed') or 0) < .7:
            level -= 1
            reasons.append('players_partly_placed')
        if self.facts.get('ballShare', 0) < .6:
            level -= 1
            reasons.append('ball_partly_placed')
        if self.attack['kind'] in ('sustained', 'possession') or self.attack.get('extended'):
            level -= 1
            reasons.append('start_estimated')
        if self.timing == 'time':
            reasons.append('phases_by_time')
            level = min(level, 0)
        return {'level': ('low', 'medium', 'high')[max(0, min(2, level))], 'reasons': reasons}

    def record(self, names, clock, band):
        if self.team is None:
            return {'version': VERSION, 'phases': [], 'positives': [], 'improvements': [], 'notes': self.notes}
        g = self.g
        phases = []
        for ph in self.phases:
            text, detail = self._phase_words(ph, names, clock)
            caption = f"{PHASE_TITLES[ph['key']]} \u00b7 {clock(ph['tKey'])}"
            ev = self._evidence(ph, names, clock, caption)
            key = float(ev['time'])                       # the key frame shown (the nearest sample to the phase's key time)
            phases.append({'key': ph['key'], 'title': PHASE_TITLES[ph['key']], 't0': _down(min(ph['t0'], key)),
                           't1': _up(max(ph['t1'], key)), 'tKey': round(key, 3), 'text': text, 'detail': detail,
                           'players': ev['players'], 'evidence': ev})
        if self.finish:
            t_key = self.finish['kick'] if 'kick' in self.finish else (g.t_strike if g.t_strike is not None else g.t_in)
            caption = f"Finish \u00b7 {clock(t_key)}"
            ev = self._finish_evidence(names, clock, caption)
            key = float(ev['time'])
            text, detail = self._finish_words(names, clock)
            phases.append({'key': 'finish', 'title': PHASE_TITLES['finish'], 't0': _down(min(self.finish['t0'], key)),
                           't1': _up(max(self.finish['t1'], key)), 'tKey': round(key, 3), 'text': text, 'detail': detail,
                           'players': ev['players'], 'evidence': ev})

        def item(x):
            text, detail = self._item_words(x, names, clock)
            return {'type': x['type'], 'text': text, 'detail': detail, 't': x['t'], 'phase': x['phase'], 'source': x['source'],
                    'sure': x['sure'], 'category': x['category'], 'influence': round(x['influence'], 2),
                    'players': [self.d.people[p]['id'] for p in x['players'] if 0 <= p < len(self.d.people)],
                    'moment': x['params'].get('id') if x['type'] == 'episode' else None}
        picked = getattr(self, 'picked', {'scored': [], 'conceded': []})
        positives = [item(x) for x in picked['scored']]
        improvements = [item(x) for x in picked['conceded']]
        pointers = {}
        for side, items in (('scoring', picked['scored']), ('conceding', picked['conceded'])):
            top = next((x for x in items if x['type'] in POINTERS or x['type'] == 'episode'), None)
            if top is None:
                continue
            if top['type'] == 'episode':
                from . import language as lg
                kind = top['params']['kind']
                text = lg.POINTERS.get(kind, {}).get(band)
            else:
                kind, texts = POINTERS[top['type']]
                text = texts.get(band)
            if text:
                pointers[side] = {'from': top['type'], 'kind': kind, 'text': text}
        players = []
        for cr in self.carriers:
            if cr['pid'] is not None:
                moved = f" and moved it {gl.far_words(cr['progressM'])} forward" if cr['progressM'] >= 5 else ''
                players.append({'id': cr['id'], 'team': self.team, 'role': 'on the ball', 't': round(cr['t'], 2),
                                'what': f"had the ball for {gl.secs(cr['seconds'])}{moved} (PitchIQ's estimate)",
                                'detail': f"on the ball about {cr['seconds']:.0f} s" + (f", the ball {cr['progressM']:.0f} m further forward" if cr['progressM'] >= 5 else '')})
        for r in self.runs[:3]:
            pace = vc.pace(r['speed'])
            players.append({'id': self.d.people[r['pid']]['id'], 'team': self.team, 'role': 'run', 't': round(r['t0'], 2),
                            'what': f"made {vc.run(r['metres'])} towards goal{' ' + pace if pace else ''}"
                                    + (", ending beyond the opponents' last defender" if r['beyond'] else (', ending ahead of the ball' if r['ahead'] else '')),
                            'detail': f"ran about {r['metres']:.0f} m towards goal at {r['speed']:.0f} m/s"
                                      + (' beyond the last outfield defender' if r['beyond'] else (' ahead of the ball' if r['ahead'] else ''))})
        for p in self.beaten[:4]:
            players.append({'id': self.d.people[p]['id'], 'team': self.opp, 'role': 'beaten', 't': self.facts.get('coverBeatenAt'),
                            'what': 'between the ball and goal when the decisive phase began; the ball had got past them by its end'})
        if self.striker or self.taker:
            w = self.striker or self.taker
            players.append({'id': self.d.people[w['pid']]['id'], 'team': self.team, 'role': 'struck' if self.striker else 'at the mark',
                            't': w['t'], 'what': 'the player nearest the ball when it was struck (not confirmed as the scorer)'
                            if self.striker else 'the player at the penalty mark before the kick'})
        a = self.attack
        seq = None
        if a:
            seq = {'t0': round(a['t0'], 2), 't1': round(a['tE'], 2), 'goal': round(g.t_in, 2), 'startKind': a['kind'],
                   'extended': bool(a.get('extended')), 'end': a['end'], 'seconds': round(a['tE']-a['t0'], 1),
                   'startCertain': a['kind'] in ('turnover', 'restart')}
        watch = None
        if a:
            watch = {'t0': round(max(float(self.d.t[0]), a['t0']-2.0), 2), 't1': round((a['tE'] if a['end'] == 'foul' else g.t_in)+2.0, 2)}
        elif self.finish:
            watch = {'t0': round(max(float(self.d.t[0]), self.finish['t0']-3.0), 2), 't1': round(self.finish['t1']+2.0, 2)}
        out = {'version': VERSION, 'sequence': seq, 'timing': self.timing, 'phases': phases,
               'gap': self.gap, 'players': players, 'positives': positives, 'improvements': improvements,
               'defendedWell': any(x['type'] == 'organised_beaten' for x in picked['conceded']),
               'pointers': pointers, 'confidence': self.confidence(), 'facts': {k: v for k, v in self.facts.items() if v is not None},
               'notes': self.notes, 'watch': watch}
        if self.finish and 'kick' in self.finish:
            out['kickWatch'] = {'t0': round(self.finish['t0']-1.0, 2), 't1': round(self.finish['t1']+2.0, 2)}
        out['evidenceFor'] = sorted({x['category'] for x in picked['scored']+picked['conceded'] if x['category']})
        return out


def breakdown(goal, names, clock, band='intermediate'):
    """The breakdown record of one goals.Goal (see the module doc)."""
    return Story(goal).record(names, clock, band)
