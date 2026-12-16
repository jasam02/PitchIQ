"""Goal analysis: how each goal the match state recognised came about, for the team that scored (what it did well) and
for the team that conceded (what went wrong), measured from what the tracking saved. Nothing is re-run.

Inputs: the key-moments MatchData (5 Hz positions, the ball where it was placed), its Engine (team coordinates), every
key-moments episode, the match state's events and timeline (fullmatch/gamestate.py: GOAL events come from the kick-off
that follows a goal, law 10) and the possession v2 record (soccer/possession_v2.py: who had the ball, its changes and
the player on it).

Per goal (analyse()):
    THE END of the attack. The state's goal time is when the ball was last seen in the goal mouth, often seconds after
    it crossed the line (in the net, picked out), so the ball track gives the last STRIKE towards goal before it: the
    ball moving FINAL_MS or faster (MAX_STEP_MS at most: faster is a jump of the track) towards the goal line from in
    front of it, within FINAL_WITHIN_M of it, in the FINAL_LOOK_S before the state's time, that LEFT A PLAYER of the
    scoring team: one within STRIKE_NEAR_M of the ball, seen (ballState 1) at the last sighting STRIKE_SEEN_S or less
    before the fast ball - the strike is that sighting, the ball at the shooter's feet. The goal time is estimated from
    the strike's last fast step. Nothing after the strike is analysed. Without a strike the state's time stands, and
    nothing is measured 'at the strike'; the nearest defender 'when it was struck' only when the kick itself was seen
    (the sighting STRIKE_KICK_S or less before the fast ball). (Before 2026-12-03 the strike was the last fast move of any kind: on the
    amateur match the ball moving about in the net after two goals, so 'struck from close range with nobody near' was
    said of a shot from the edge of the box with a defender alongside, and of one from about 10 m.)
    PENALTIES: the layout of law 14 held PEN_LAYOUT_S or more at the goal the team attacks (one person on the goal line
    inside the goal, one within TAKER_M of the penalty mark, every other placed person, OTHERS_MIN or more, outside the
    penalty area and 9.15 m or more from the mark, PEN_SLACK_M allowed for position error), or the ball still on that
    mark before a restart. The play that won it: the scoring team's last loss of the ball to the other team (possession
    v2) in the FOUL_LOOK_S before, where the whistle ended its possession.
    THE START of any other attack, the latest of: the restart that began it (a stop of the match state ending within
    LOOKBACK_S (60 s), its type from the restart event there; a set piece is the scoring team's own corner, free kick or
    throw-in within SET_PIECE_S; a goal within DIRECT_S of a restart that ended a stop of DIRECT_STOP_S or more came
    straight from it, a penalty or a direct free kick when neither the layout nor the ball tells which), the scoring
    team's last gain of possession (possession v2's change to it, from when the other team lost the ball unless it was
    loose longer than TURNOVER_GAP_S, or the conceding team's possession followed within TURNOVER_GAP_S by the scoring
    team's) and the end of the conceding team's last possession after that gain (how the
    ball was won is then not decoded). None within LOOKBACK_S: the start of the scoring team's possession as possession
    v2 names it, joined over gaps of JOIN_GAP_S or less in which nobody is named (a 'possession' start, back to
    EXTEND_S when that possession runs on unbroken; how the ball was won is not decoded), else a 'sustained' attack from
    LOOKBACK_S before the goal or, with too little placed to tell, a goal whose making was not seen (kind 'unknown':
    the scoring team's last possession before it is named).
    QUALITY: the share of the build-up's samples with both teams placed (MIN_OUTFIELD outfield players or more each) and
    the share with the ball placed; under MIN_QUALITY nothing is measured and the goal says why.
    FACTS: the time from the start to the goal; where the ball was won (thirds and channels in the team's direction);
    how far it moved towards goal; the players possession v2 put on the ball, and the last one; at the strike, the
    players in and around the box (attackers, defenders, the keeper), the nearest outfield defender to the ball and the
    keeper's distance from the goal line; the conceding team's outfield players goal-side of the ball when the attack
    started and RECOVER_S later; the distance of the nearest defender to the ball over the build-up (pressure) and to
    the last player on it (marking); the key-moments episodes inside the build-up (the scoring team's positive ones, the
    conceding team's improvement ones).
    FINDINGS: sentences from those facts, each with the time to watch, its source (tracking, possession estimate, match
    state, key moment) and how sure it is; a fact the data cannot support is left out, never guessed. There is no ball
    height and no pass event: nothing here names a scorer or an assist, and the strike is the ball's last fast move
    towards goal, which a deflection or a shot the tracking lost can hide.
    THE WORDS (here and in goal_story.py) are a coach's (voice.py): players as voice.Ref names them ("Team A's left
    back", "Team A's Player 9", "a Team A player"; never a raw label, never an unconfirmed label's number), the teams as
    'Team A', a distance, a count or a share as what it means for the play ("in midfield on the left", "a few metres
    from the ball", "plenty of players behind the ball"), clock times kept, and a claim worded as sure as its evidence
    (an 'estimated' or 'plausible' reading tentatively, voice.soft). Every number the sentence stands for stays in the
    finding's 'detail' (the technical view).
    THE BREAKDOWN (goal_story.py): the four phases of the attack (build-up, development, decisive moment, finish), the
    players whose movements mattered, the scoring team's two or three most influential positives and the conceding
    team's points to improve (or that it defended reasonably well), annotated key frames and a coaching pointer.
"""
import math

import numpy as np

from . import counter as ct
from . import voice as vc

LOOKBACK_S = 60.0         # the start of the attack (a restart, a gain of the ball, ...) is looked for this far back
EXTEND_S = 120.0          # ... and, while the scoring team's possession runs on unbroken before that, up to this far
JOIN_GAP_S = 3.0          # ... over gaps this short in which possession v2 names nobody (a pass in flight, a duel)
PEN_LOOK_S = 30.0         # a penalty's layout is looked for this long before the goal
SHOT_BEFORE_S = 1.0       # without a strike, the box is counted this long before the goal time
RECOVER_S = 5.0           # goal-side defenders are counted again this long after the attack started
MIN_QUALITY = .5          # a build-up with both teams placed on fewer of its samples is not analysed
MIN_OUTFIELD = 3          # outfield players of a team that must be placed for a sample to count as placed (the camera
                          # shows the play around the ball near a goal, not every outfield player)
PEN_DEPTH, PEN_HALF = 16.5, 20.16
GOAL_HALF = 3.66
BOX_MARGIN = 2.0          # metres around the penalty area that still count as in the box (position noise)
EDGE_M = 2.5              # a place this close to the penalty area's line is 'around the edge' (position error), not in or out
PENALTY_MARK_M = 11.0     # the penalty mark's distance from the goal line ...
PENALTY_NEAR_M = 2.5      # ... a ball this close to it, still, before the restart: a penalty
SET_PIECE_S = 15.0        # a restart this long or less before the goal is the goal's set piece
SET_PIECE_LIVE_S = 1.0    # the pressure on the ball after a set piece is measured from this long after its kick
DIRECT_S = 4.0            # a goal this soon after a restart that followed a long stop (DIRECT_STOP_S) came straight from it:
DIRECT_STOP_S = 20.0      # a penalty or a direct free kick, when neither the layout nor the ball tells which
FINAL_MS = 12.0           # the ball moving this fast or faster towards the goal line ...
FINAL_WITHIN_M = 35.0     # ... from this close to it or closer: a strike towards goal
FINAL_LOOK_S = 6.0        # the strike is looked for this long before the state's goal time
FINAL_AFTER_S = 2.0       # the estimated goal time is at most this long after the strike's last fast step
MAX_STEP_MS = 60.0        # a step faster than this is a jump of the ball track (another object), never the ball struck
STRIKE_NEAR_M = 2.5       # a player of the scoring team this close to the ball when it left them: the shooter ...
STRIKE_SEEN_S = .8        # ... at a sighting of the ball (tracked, not bridged) this long or less before the fast ball
STRIKE_CLOSE_S = .4       # the nearest defender 'when it was struck': the nearest over this long up to the strike ...
STRIKE_KICK_S = .25       # ... measured only when the kick itself was seen: the strike's sighting this close to the fast ball
PEN_LAYOUT_S = 1.0        # the penalty layout held this long or longer (CAN-ISL: its two penalties 5.2 and 1.2 s, any
                          # other moment of the match 0.8 s or less)
TAKER_M = 5.0             # the taker within this of the penalty mark
LINE_M = 2.5              # the keeper within this of the goal line
OTHERS_MIN = 4            # placed people besides the keeper and the taker for a layout to be told
PEN_SLACK_M = 1.5         # position error allowed at the penalty area's edge and at the 9.15 m
PEN_DISTANCE_M = 9.15
FOUL_LOOK_S = 300.0       # the play that won a penalty is looked for this far back
SPOT_LOOK_S = 20.0        # a penalty's ball is followed on the mark this long after the players' layout ended: the kick
                          # is when it leaves the mark (audit COA-12)
FOUL_STOP_MIN_S = 10.0    # the stoppage a penalty's foul caused: a spell of no play this long or longer ...
FOUL_STOP_GAP_S = 20.0    # ... ending no more than this before the players' layout (or around it) ...
FOUL_STOP_MAX_S = 180.0   # ... and reaching back no more than this from it (a low-confidence stoppage row can run over play)
FOUL_NEAR_S = 10.0        # the scoring team's last loss of the ball this long before that stoppage names the foul
FOUL_BLIP_S = 2.0         # 'play' shorter than this inside that stoppage does not end it (PSG v Bayern 15:59.6: 1 s of it in
                          # a 90 s wait for the penalty decision)
QUIET_MIN_S = 6.0         # a 'possible stoppage' of the match state with a spell this long or longer in which the players'
QUIET_SHARE = .6          # median speed (over QUIET_ROLL_S) stayed at QUIET_SHARE of their median in play or lower, and at
QUIET_ROLL_S = 2.0        # STOP_ACT_MS at most, was a dead ball: players standing and walking (Bosnia 98:28-98:50, a corner
                          # set up after a save, read as a regain in the box; amateur 75:38-75:57, a free kick being set up)
LONG_BALL_M = 25.0        # a change of possession across this distance (a long kick, a clearance) was won where the scoring
WIN_SETTLE_S = 6.0        # team first had the ball (possession v2's carrier within this after the change), not where it
                          # was lost (Bosnia 30:30: Qatar's keeper kicking long, read as a win 8 m from goal; won at halfway)
RESTART_NEAR_S = 6.0      # a restart read on the frames this close to a restart of unknown kind names it
STOP_ACT_MS = 1.5         # play had stopped where the players' median speed (outfield, over a second) was this or lower ...
STOP_PLAY_S = 1.0         # ... movement above it for less than this is not play (after the whistle: a jog to the referee,
                          # a ball knocked back; amateur 76:02-76:21, bursts of under half a second)
WHISTLE_WHY = ('free kick', 'penalty kick')   # a stop of the match state with one of these restarts: a whistle stopped play
WHISTLE_EARLY_S = 1.0     # ... and play had stopped this long or more before the match state saw it (stopped_playing): the
                          # time between is no open play for coaching (PSG v Bayern 15:14 foul, its stop at 15:35, two
                          # examples from the wait; 87:12, at 87:30, a pressing win featured from the free kick's set-up)
STOP_BACK_S = 30.0        # ... read this far back at most from the stoppage the match state found (PSG v Bayern: the
                          # state's stop at 15:35, the players stood in the box from 15:15; Canada v Iceland 67:41 / 68:02)
STOP_BALL_S = 2.0         # where the ball was when play stopped: its last sighting this long or less before it ...
STOP_BALL_BEFORE_S = .4   # ... and at least this long before it (the stop is placed to a few samples; after it a 'ball'
                          # can be a spare ball or a marking: PSG v Bayern 15:15) ...
STOP_BALL_OFF_M = 1.0     # ... and this far outside the pitch's lines at most (amateur 76:01: in a goalmouth scramble the
                          # camera could not follow, 'sightings' 6-14 m behind the goal line between real ones in the box)
TURNOVER_GAP_S = 4.0      # the conceding team's possession followed this soon by the scoring team's: the ball changed hands
WIN_LATER_S = 5.0         # the goal review's ball win this long or more after a start that saw no win moves the start
UNMARKED_M = 3.0          # the last player on the ball with no defender this close was free
NO_PRESSURE_M = 5.0       # the nearest defender to the ball this far on average: no pressure
STRIKE_FREE_M = 4.0       # no outfield defender this close to the ball when it was struck: nobody closed it down
KEEPER_OFF_M = 6.0        # the keeper this far or farther off the goal line at the strike is said
FEW_GOAL_SIDE = 5         # this many outfield players or fewer between the ball and goal: the defence was short ...
GOAL_SIDE_FROM_M = 30.0   # ... counted only with the ball this far or more from that goal (near it nobody can be goal-side)
GOAL_SIDE_SEEN = 8        # ... and this many of the team's outfield players in view (the camera does not show everyone)
LAST_SEEN_S = 120.0       # a goal whose making was not seen: the scoring team's last possession this far back is named
# the first words of a counter-attack goal's finding (counter.py), (scoring team, conceding team): a high turnover was
# won high up the pitch, and lost close to the losing team's own goal
COUNTER_LEAD = {'counter_attack': ('Scored from a counter-attack', 'Conceded from a counter-attack'),
                'high_turnover': ('Scored after winning the ball back high up the pitch',
                                  'Conceded after losing the ball close to their own goal')}
RESTART_WORDS = {'KICK_OFF': 'kick-off', 'CORNER_KICK': 'corner', 'GOAL_KICK': 'goal kick', 'THROW_IN': 'throw-in',
                 'FREE_KICK': 'free kick', 'PENALTY_KICK': 'penalty', 'UNKNOWN_RESTART': 'restart'}
STOPS = ('OUT_OF_PLAY', 'RESTART_PREPARATION', 'HALFTIME', 'HYDRATION_BREAK', 'NON_MATCH_FOOTAGE')
NAMED_GAPS = (2, 3, 4)    # possession v2 codes a scoring team's spell may cross (contested, free, unknown): not a stoppage
POSSIBLE_STOP = 5         # possession v2's 'possible stoppage': one this short or shorter inside the scoring team's spell
POSSIBLE_CROSS_S = 3.0    # does not end it, nor count as a gap (BAR-RMA 62:55: a defender sat on the grass at the edge of
                          # the box while play went on; the card said 'had the ball for twelve seconds' of a 30 s spell)
# what a key-moments episode says, in a few words (the report's own moment text says more)
EPISODE_WORDS = {
    'run_in_behind': 'ran in behind the defence', 'created_separation': 'moved away from a marker into space',
    'offered_support': 'offered a supporting option to the ball carrier', 'free_between_lines': 'was free between the lines',
    'press_and_cover': 'pressed the ball with cover behind', 'stepped_up_together': 'the back line stepped up together',
    'stepped_out_covered': 'a defender stepped out with cover', 'rotated_to_cover': 'a team-mate rotated to cover the space',
    'covered_advance': 'a wide player advanced with cover behind', 'recovery_run': 'made a recovery run',
    'gap_attacker': 'a gap in the back line an attacker could use', 'stepped_out_open': 'a defender stepped out and left space behind',
    'dropped_off': 'the back line dropped off', 'carrier_isolated': 'the ball carrier had no support',
    'exposed_channel': 'the wide channel was left exposed', 'unseen_channel': 'the wide channel may have been exposed (partly out of view)',
    'press_no_cover': 'pressed the ball with nobody covering behind', 'double_press_free': 'two players pressed the same opponent and left one free'}
# ... and as a clause of a coach's sentence: {who} the episode's focus player (voice.py's first mention), {team} its team
EPISODE_PROSE = {
    'run_in_behind': '{who} ran in behind the defence', 'created_separation': '{who} moved away from their marker into space',
    'offered_support': '{who} gave the ball carrier a supporting option',
    'free_between_lines': 'an opponent was left free between the lines near {who}',
    'press_and_cover': '{who} pressed the ball with a team-mate covering behind them',
    'stepped_up_together': "{team}'s back line stepped up together",
    'stepped_out_covered': '{who} stepped out of the back line with cover behind them',
    'rotated_to_cover': 'a team-mate covered the space {who} left by going forward',
    'covered_advance': '{who} went forward with the space behind them covered', 'recovery_run': '{who} made a recovery run',
    'gap_attacker': 'an attacker stood in a gap in the back line next to {who}',
    'stepped_out_open': '{who} stepped out of the back line and nobody filled the space behind them',
    'dropped_off': '{who} dropped deeper than the rest of the back line with a runner in front',
    'carrier_isolated': '{who} had the ball with no team-mate offering support',
    'exposed_channel': 'the wide channel behind {who} was left open',
    'unseen_channel': 'the wide channel behind {who} may have been left open (it was partly out of view)',
    'press_no_cover': '{who} pressed the ball with nobody covering behind them',
    'double_press_free': '{who} and a team-mate both pressed the same opponent, leaving another one free'}
EST = "by PitchIQ's estimate of who had the ball"     # the possession estimate in plain words (once a paragraph at most)
THIRD_WORDS = {'own third': 'in their own third', 'middle third': 'in midfield', 'attacking third': 'in the final third'}
CENTRAL_WORDS = {'own third': 'centrally in their own third', 'middle third': 'in central midfield',
                 'attacking third': 'centrally in the final third'}
AT_SPOT = {'close': ' deep in the box', 'box': ' in the box', 'edge': ' around the edge of the box', 'outside': ' outside the box',
           'near': ' near goal', 'long': ' a long way from goal'}
FROM_SPOT = {'close': ' from close range', 'box': ' from inside the box', 'edge': ' from around the edge of the box',
             'outside': ' from outside the box', 'near': ' from near goal', 'long': ' from long range'}


def team_name(names, team):
    """The team in running prose: 'Team A' (no kit colour)."""
    return names.team_name(team) if hasattr(names, 'team_name') else vc.team(team)


def ref(names, data, key, t=None):
    """voice.Ref of a MatchData person index or a label / anonymous track key, through the report's names."""
    if hasattr(names, 'ref'):
        return names.ref(key, t)
    return vc.Players(data).ref(key, t)


class Speaker:
    """voice.Mentions for one paragraph (the first mention of a player in full, later ones short) that never lets two
    players read alike: a second player whose first mention would read like another's ("Team B's central midfielder"
    twice: two players share a role) is "another Team B central midfielder", and a short mention two players would share
    ("the central midfielder", "the same player") is "the other central midfielder" for the second of them."""

    def __init__(self, mentions):
        self.m = mentions
        self.firsts, self.shorts, self.short = {}, {}, {}

    @property
    def seen(self):
        return self.m.seen

    def __call__(self, r, start=False):
        key = r.key if r.key is not None else id(r)
        if key in self.short:
            words = self.short[key]
        else:
            words, short = r.first(), r.again()
            if self.firsts.get(words, key) != key and words.startswith(f"{r.tw}'s "):
                words = f"another {r.tw} {words[len(r.tw)+3:]}"
            self.firsts.setdefault(words, key)
            if self.shorts.get(short, key) != key:
                short = 'the other player' if short == 'the same player' else 'the other ' + short[4:] if short.startswith('the ') else short
            self.shorts.setdefault(short, key)
            self.short[key] = short
            self.m.seen.add(key)                    # the wrapped Mentions stays in step
        return vc.cap(words) if start else words

    def group(self, refs):
        """Players whose first mentions read alike, said together: 'three Team B central midfielders', 'two Team B
        defenders'; each is then 'one of the central midfielders' in the paragraph. None when one was mentioned already."""
        keys = [r.key if r.key is not None else id(r) for r in refs]
        if any(k in self.short for k in keys):
            return None
        r0 = refs[0]
        first = r0.first()
        base = (first[len(r0.tw)+3:] if first.startswith(f"{r0.tw}'s ") else first[2:] if first.startswith('a ') else first)
        role = base[len(r0.tw)+1:] if base.startswith(f'{r0.tw} ') else base
        for k in keys:
            self.short[k] = f'one of the {role}s'
            self.m.seen.add(k)
        return f'{vc.count(len(refs))} {r0.tw} {role}s'


def mentions(names, data, t=None):
    """A Speaker for one paragraph: the first mention of a player in full, later ones short, no two players alike."""
    if hasattr(names, 'mentions'):
        return Speaker(names.mentions(t))
    return Speaker(vc.Mentions(vc.Players(data), t))


def informative(r):
    """Does the first mention say more than 'a Team A player' (a role, a line, a confirmed label, the goalkeeper)?"""
    return r is not None and r.team is not None and r.first() != f'a {r.tw} player'


def join(words):
    """'a', 'a and b', 'a, b and c'."""
    words = [w for w in words if w]
    return words[0] if len(words) == 1 else ', '.join(words[:-1]) + ' and ' + words[-1] if words else ''


def people(m, refs, team):
    """Players in words: the informative ones named (m: a Speaker; players whose names read alike together, 'two Team B
    strikers'), the others counted ('two other Team B players'); one unnamed player alone as 'a Team B player'."""
    refs = list({(r.key if r.key is not None else id(r)): r for r in refs if r is not None}.values())
    named = [r for r in refs if informative(r)]
    rest = len(refs)-len(named)
    groups = {}
    for r in named:
        groups.setdefault(r.first(), []).append(r)
    words = []
    for same in groups.values():
        together = m.group(same) if len(same) > 1 and hasattr(m, 'group') else None
        words.extend([together] if together else [m(r) for r in same])
    if rest == 1 and not named:
        words.append(m(next(r for r in refs if not informative(r))))
    elif rest:
        words.append(f"{vc.count(rest)}{' other' if named else ''} {team} player{'s' if rest != 1 else ''}")
    return join(words)


def secs(s, about=False):
    """A span of time as a coach says it: 'six seconds', 'about 40 seconds', 'about a minute'."""
    s = max(0.0, float(s))
    n = int(round(s))
    if n <= 1:
        return 'about a second' if about else 'a second'
    if n <= 12:
        return f"{'about ' if about else ''}{vc.count(n)} seconds"
    if n < 55:
        return f'about {5*int(round(n/5.0))} seconds'
    if s < 75:
        return 'about a minute'
    if s < 105:
        return 'about a minute and a half'
    return f'about {vc.count(int(round(s/60.0)))} minutes'


def length_words(metres, length):
    """A distance up the pitch as a share of its length: 'more than a third of the length of the pitch'."""
    f = float(metres)/float(length or 105.0)
    return ('most of the length of the pitch' if f >= .7 else 'more than half the length of the pitch' if f >= .55
            else 'about half the length of the pitch' if f >= .45 else 'more than a third of the length of the pitch'
            if f >= .36 else 'about a third of the length of the pitch' if f >= .28 else
            'about a quarter of the length of the pitch' if f >= .23 else 'about a fifth of the length of the pitch'
            if f >= .16 else 'a short way')


def far_words(metres):
    """How far a player took the ball: 'a little', 'some way', 'a good way', 'a long way'."""
    return ('a very long way' if metres >= 40 else 'a long way' if metres >= 25 else 'a good way' if metres >= 15
            else 'some way' if metres >= 8 else 'a little')


def place_words(third, channel):
    """A zone (_zone) in words: 'in midfield on the left', 'in central midfield', 'centrally in the final third'."""
    if channel == 'centre':
        return CENTRAL_WORDS.get(third, 'in the middle of the pitch')
    return f"{THIRD_WORDS.get(third, 'out')} on the {channel}"


def _spot(place):
    """Where a place (_ball_place) is, by Goal._where's geometry: 'close' (in the penalty area, the penalty mark's
    distance or nearer), 'box', 'edge' (within EDGE_M of its line), 'outside' (30 m or nearer), 'long', or None."""
    if not place:
        return None
    m, lat = place.get('fromGoalM'), place.get('lateralM')
    lat = abs(lat) if _num(lat) else (0.0 if place.get('inBox') else None)
    if _num(m) and lat is not None:
        far = math.hypot(m, lat)
        if m <= PEN_DEPTH-EDGE_M and lat <= PEN_HALF-EDGE_M:
            return 'close' if far <= PENALTY_MARK_M else 'box'
        if m <= PEN_DEPTH+EDGE_M and lat <= PEN_HALF+EDGE_M:
            return 'edge'
        return 'outside' if far <= 30.0 else 'long'
    if place.get('inBox'):
        return 'box'
    if _num(m):
        return 'near' if m <= PEN_DEPTH+EDGE_M else 'outside' if m <= 30.0 else 'long'
    return None


FOUL_EARLIER = ' The foul, in the box, may have come a moment earlier.'   # a penalty's stop placed outside the box


def outside(place):
    """Was a place (the ball where an attack that won a penalty stopped) clearly outside the penalty area?"""
    return _spot(place) in ('outside', 'long')


def at_words(place):
    """' deep in the box' / ' in the box' / ' around the edge of the box' / ' outside the box' / '' (Goal._where in words)."""
    return AT_SPOT.get(_spot(place), '')


def from_words(place):
    """' from close range' / ' from inside the box' / ' from around the edge of the box' / ... / ''."""
    return FROM_SPOT.get(_spot(place), '')


def keeper_words(m):
    """The goalkeeper's distance from the goal line in words (a fact, not judged)."""
    return ('on the goal line' if m < 2.0 else 'a little off the goal line' if m < 5.0 else 'off the goal line' if m < 10.0
            else 'well off the goal line')


def share_words(share):
    """A share of a span of time: 'a small part', 'about a quarter', 'about a third', 'under half'."""
    return ('a small part' if share < .15 else 'about a quarter' if share < .3 else 'about a third' if share < .4
            else 'under half' if share < .5 else 'about half' if share < .6 else 'most')


def episode_words(kind, who, team, when, sure):
    """A key-moments episode as the coach's sentence (EPISODE_PROSE), worded as sure as its reading ('clear' plainly,
    'plausible' as what it looks like, 'uncertain' as a possibility); None for a kind without words. No '(see the key
    moment)': the report shows the episode only when it features it, and nothing links the two (BAR-RMA 40:17, all six
    such pointers in five matches led nowhere)."""
    tmpl = EPISODE_PROSE.get(kind)
    if tmpl is None:
        return None
    clause = tmpl.format(who=who or f'a {team} player', team=team)
    if 'may have' in clause:                      # the episode's own words are tentative already
        sure = 'clear'
    return vc.soft(sure, f"{vc.cap(clause)} at {when}.", f"It looks as if {clause} at {when}.",
                   f"It may be that {clause} at {when}.")


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _a(word):
    """'a corner', 'an unknown restart'."""
    return ('an ' if word[:1] in 'aeiou' else 'a ')+word


def _n(k, word):
    """'1 defender', '3 defenders'."""
    return f'{k} {word}' + ('' if k == 1 else 's')


def _zone(depth, lateral, length, width):
    """(third, channel) of team coordinates: 'own third' / 'middle third' / 'attacking third', 'left' / 'centre' / 'right'."""
    third = 'own third' if depth < length/3 else ('middle third' if depth < 2*length/3 else 'attacking third')
    channel = 'centre' if abs(lateral) < width/6 else ('left' if lateral > 0 else 'right')
    return third, channel


def _is_stop(r):
    """A row of the timeline in which the ball was out of play: a stop of the match state, or a quiet spell of a possible
    stoppage (quiet_timeline)."""
    return r.get('state') in STOPS or bool(r.get('quiet'))


def stopped_playing(d, t0):
    """When play had stopped, for a stoppage the match state found starting at t0: walking back from t0 (STOP_BACK_S
    at most) while the players' median speed over a second stayed at STOP_ACT_MS or lower (players standing and
    walking after a foul in the box, while the match state still read play: PSG v Bayern 15:15, its stop at 15:35),
    movement above it for less than STOP_PLAY_S not counting as play (amateur 76:02: the stop read at 76:17 from a
    burst of movement in the wait);
    t0 itself when they were playing right before it, when nobody was placed, or when no play is seen in that time
    (players standing throughout: when play stopped is not seen). The walk starts at the last placed sample at or
    before t0 (a replay can begin at the stop: Canada v Iceland 68:02)."""
    s1 = d.sample_at(t0)
    if d.t[s1] > t0 and s1 > 0:
        s1 -= 1
    s0 = d.sample_at(t0-STOP_BACK_S)
    act = {s: activity(d, s) for s in range(max(0, s0-2), s1+1)}
    while s1 >= s0 and not np.isfinite(act[s1]) and d.t[s1] >= t0-1.0:
        s1 -= 1
    best, burst = t0, None                  # burst: the latest sample of the movement being walked through
    for s in range(s1, s0-1, -1):
        w = [act[k] for k in range(s-2, min(s1, s+2)+1) if k in act and np.isfinite(act[k])]
        if len(w) < 2:
            return t0
        if float(np.median(w)) > STOP_ACT_MS:
            burst = s if burst is None else burst
            if d.t[burst]-d.t[s] >= STOP_PLAY_S-1e-6:
                return best                 # play seen here: it stopped right after
            continue
        burst = None
        best = min(best, float(d.t[s]))
    return t0


def whistle_spans(d, state):
    """[(t, t0)]: for each spell of no play of the match state (its rows that are not IN_PLAY, right after a row of
    play) that a whistle made (a free kick or a penalty kick restarts it, or its FOUL_OR_WHISTLE_STOPPAGE is in it),
    when play had really stopped (stopped_playing), where that was WHISTLE_EARLY_S or more before the spell began."""
    rows = sorted((state or {}).get('timeline') or [], key=lambda r: float(r['t0']))
    calls = [float(e['t']) for e in (state or {}).get('events') or [] if e.get('type') == 'FOUL_OR_WHISTLE_STOPPAGE']
    out, i = [], 1
    while i < len(rows):
        if rows[i].get('state') == 'IN_PLAY' or rows[i-1].get('state') != 'IN_PLAY':
            i += 1
            continue
        j = i
        while j+1 < len(rows) and rows[j+1].get('state') != 'IN_PLAY':
            j += 1
        t0, t1 = float(rows[i]['t0']), float(rows[j]['t1'])
        if any(str(r.get('why') or '') in WHISTLE_WHY for r in rows[i:j+1]) or any(t0-1.0 <= c <= t1 for c in calls):
            t = stopped_playing(d, t0)
            if t <= t0-WHISTLE_EARLY_S:
                out.append((round(t, 2), t0))
        i = j+1
    return out


def stop_late_whistles(d, state):
    """No open play (d.open_play) between the whistle and the stop the match state found (whistle_spans); the spans."""
    spans = whistle_spans(d, state)
    op = getattr(d, 'open_play', None)
    if op is not None:
        for t, t0 in spans:
            op[(d.t >= t) & (d.t < t0)] = False
    return spans


def activity(d, s):
    """The median speed of the outfield players placed at sample s (6 or more), else nan."""
    r = d.rows(s)
    p = d.pid[r]
    ok = (~d.is_keeper[p]) & (d.team_of[p] > 0)
    sp = np.hypot(d.vx[r], d.vy[r])[ok]
    sp = sp[np.isfinite(sp)]
    return float(np.median(sp)) if len(sp) >= 6 else float('nan')


def quiet_timeline(data, timeline):
    """The timeline with each 'possible stoppage' row split where the players stood: a spell of QUIET_MIN_S or more in
    which their median speed over QUIET_ROLL_S stayed at the quiet level (QUIET_SHARE of the match's median in play, at
    most STOP_ACT_MS) becomes a row of its own marked quiet (a dead ball, _is_stop); the rest of the row stays as it was.
    The match state is unsure in those rows; standing players say the ball was dead (corners and free kicks being set
    up, injuries). Rows of other states are kept as they are."""
    rows = list(timeline or [])
    if not rows or not all(hasattr(data, k) for k in ('vx', 'vy', 'rows', 'pid', 'is_keeper', 'team_of', 't')):
        return rows
    try:
        live = []
        for r in rows:
            if r.get('state') == 'IN_PLAY':
                for k in range(data.sample_at(float(r['t0'])), data.sample_at(float(r['t1']))+1, 5):
                    live.append(activity(data, k))
        live = [v for v in live if np.isfinite(v)]
    except (IndexError, KeyError, TypeError, ValueError):
        return rows
    if len(live) < 50:
        return rows
    level = min(STOP_ACT_MS, QUIET_SHARE*float(np.median(live)))
    half = QUIET_ROLL_S/2
    out = []
    for r in rows:
        a, b = float(r['t0']), float(r['t1'])
        if r.get('state') != 'POSSIBLE_STOPPAGE' or b-a < QUIET_MIN_S:
            out.append(r)
            continue
        s0, s1 = data.sample_at(a), data.sample_at(b)
        ks = [k for k in range(s0, s1+1) if a-1e-6 <= float(data.t[k]) <= b+1e-6]
        act = {k: activity(data, k) for k in range(max(0, s0-10), min(len(data.t)-1, s1+10)+1)}
        quiet = []
        for k in ks:
            v = [act[j] for j in act if abs(float(data.t[j])-float(data.t[k])) <= half+1e-6 and np.isfinite(act[j])]
            quiet.append(len(v) >= 3 and float(np.median(v)) <= level)
        spans, i = [], 0
        while i < len(ks):
            if quiet[i]:
                j = i
                while j+1 < len(ks) and quiet[j+1]:
                    j += 1
                t0, t1 = float(data.t[ks[i]]), float(data.t[ks[j]])
                if t1-t0 >= QUIET_MIN_S:
                    spans.append((t0, t1))
                i = j+1
            else:
                i += 1
        if not spans:
            out.append(r)
            continue
        at, pieces = a, []
        for t0, t1 in spans:
            if t0 > at+.05:
                pieces.append(dict(r, t0=round(at, 3), t1=round(t0, 3)))
            pieces.append(dict(r, t0=round(t0, 3), t1=round(t1, 3), quiet=True,
                               why='players standing: the ball looks dead'))
            at = t1
        if b > at+.05:
            pieces.append(dict(r, t0=round(at, 3), t1=round(b, 3)))
        for p in pieces[1:]:
            p['split'] = True              # a piece of the row: no new start of no play (_stop_before)
        out.extend(pieces)
    return out


def _restart_before(timeline, events, t_goal, lookback):
    """(end of the last stop before the goal within lookback, its restart event or None)."""
    best = None
    for r in timeline or []:
        if _is_stop(r) and t_goal-lookback <= float(r['t1']) <= t_goal-.3:
            if best is None or float(r['t1']) > best:
                best = float(r['t1'])
    if best is None:
        return None, None
    ev = [e for e in events or [] if e.get('type') in RESTART_WORDS and e.get('status') != 'removed' and abs(float(e['t'])-best) <= 3.0]
    ev.sort(key=lambda e: abs(float(e['t'])-best))
    return best, (ev[0] if ev else None)


def penalty_layout(data, lo_t, hi_t, goal_x):
    """(setup start, kick) of the last spell between lo_t and hi_t in which the people placed stand as law 14 has them
    for a penalty at the goal at x = goal_x (0 or the pitch length), held PEN_LAYOUT_S or more, or None: one person on
    the goal line inside the goal, one within TAKER_M of the penalty mark, every other placed person (OTHERS_MIN or more)
    outside the penalty area and 9.15 m or more from the mark (PEN_SLACK_M allowed for position error). The kick is when
    the layout breaks. fullmatch/gamestate.py tells the goal's penalty the same way."""
    L, W = float(data.length), float(data.width)
    sign = 1.0 if goal_x > L/2 else -1.0                # towards that goal
    mark_x = goal_x-sign*PENALTY_MARK_M
    spell, best = None, None
    for s in range(max(0, data.sample_at(lo_t)), min(len(data.t)-1, data.sample_at(hi_t))+1):
        ok = False
        r = data.rows(s)
        if data.calibrated[s] and r.stop-r.start >= OTHERS_MIN+2:
            x, y = data.x[r].astype(float), data.y[r].astype(float)
            front = sign*(goal_x-x)                      # metres in front of the goal line (negative behind it)
            lat = y-W/2
            line = (front <= LINE_M) & (np.abs(lat) <= GOAL_HALF+1.0)
            mark = np.hypot(x-mark_x, lat)
            taker = (mark <= TAKER_M) & ~line
            others = ~line & ~taker
            outside = (((front >= PEN_DEPTH-PEN_SLACK_M) | (np.abs(lat) >= PEN_HALF-PEN_SLACK_M))
                       & (mark >= PEN_DISTANCE_M-PEN_SLACK_M))
            ok = line.sum() == 1 and taker.sum() == 1 and others.sum() >= OTHERS_MIN and bool(np.all(outside[others]))
        if ok:
            spell = (spell[0] if spell else float(data.t[s]), float(data.t[s]))
            continue
        if spell and spell[1]-spell[0] >= PEN_LAYOUT_S:
            best = spell
        spell = None
    if spell and spell[1]-spell[0] >= PEN_LAYOUT_S:
        best = spell
    return best


def _possession(rec2):
    """Columns of the possession v2 timeline and its people, or None."""
    if not rec2 or not isinstance(rec2.get('timeline'), dict):
        return None
    tl = rec2['timeline']
    return {k: np.asarray(tl.get(k) or [], float) for k in ('t0', 't1', 'state', 'designation', 'possessor')}, tl.get('people') or []


def _run_person(cols, people, i):
    k = int(cols['possessor'][i])
    p = people[k] if 0 <= k < len(people) else None
    return {'who': p.get('id') if p else None, 'label': p.get('label') if p else None}


class Goal:
    """One goal's analysis (see the module doc). Findings keep person indices of the MatchData; text() words them."""

    def __init__(self, data, engine, eps_all, rec2, event, timeline, events):
        self.data, self.engine = data, engine
        self.event = event
        self.rec2, self.timeline, self.events, self.eps_all = rec2, timeline, events, eps_all
        self.extended = False                       # the start reaches back past LOOKBACK_S (a long possession)
        self.t = float(event['t'])                # the match state's time (the timeline's marker)
        self.team = event.get('team') if event.get('team') in ('A', 'B') else None
        self.conceding = None if self.team is None else ('B' if self.team == 'A' else 'A')
        self.facts, self.notes = {}, []
        self.kind = 'unknown'
        self.start, self.start_kind, self.restart, self.gain, self.foul = None, None, None, None, None
        self.t_strike, self.t_in = None, self.t     # the strike towards goal (ball track) and the estimated goal time
        self.strike_seen = False                      # the kick itself seen (STRIKE_KICK_S)
        self.quality = None
        self.counter = None                         # counter.classify's record when the goal came from a counter-attack
        self.interruptions = []                     # brief spells of the other team inside the counter (seen through)
        if self.team is None:
            self.notes.append('Which team scored is not known, so the goal is not analysed.')
            return
        self._strike()
        self._locate(rec2, timeline, events)
        self._measure(eps_all, rec2)
        self._counter(rec2)

    @property
    def t_end(self):
        """The end of the attack: the strike, else the (estimated) goal time."""
        return self.t_strike if self.t_strike is not None else self.t_in

    # ---------------- the end of the attack
    def _strike(self):
        """The strike towards the goal the team attacks before the state's goal time - the last fast run of the ball
        towards goal that left a player of the scoring team - and the goal time estimated from it (see the module doc).
        Without such a run the goal time is estimated from the ball's last fast run towards goal and no strike is said."""
        d, ctx = self.data, self.engine.ctx[self.team]
        L = float(d.length)
        lo, hi = d.sample_at(self.t-FINAL_LOOK_S), d.sample_at(self.t+.5)
        ss = [s for s in range(lo, hi+1) if np.isfinite(d.ball[s, 0]) and d.calibrated[s] and ctx.dir[s] != 0]
        runs, run = [], None                         # [first sample, (last sample, its depth, speed)]
        for a, b in zip(ss, ss[1:]):
            dt = float(d.t[b]-d.t[a])
            fast = False
            if 0 < dt <= .45:
                da, db = (float(ctx.depth(float(d.ball[s, 0]), s)) for s in (a, b))
                v = (db-da)/dt
                # from in front of the goal line: a ball moving about in the net is no strike
                fast = FINAL_MS <= v <= MAX_STEP_MS and 0.0 < L-da <= FINAL_WITHIN_M
            if fast:
                if run is None:
                    run = [a, None]
                    runs.append(run)
                run[1] = (b, db, v)
            else:
                run = None
        if not runs:
            return

        def goal_time(last):
            b, db, v = last
            tb = float(d.t[b])
            return min(tb+max(0.0, L-db)/v, tb+FINAL_AFTER_S)
        for first, last in reversed(runs):
            s_hit = self._shooter_at(first)
            if s_hit is not None:
                self.t_strike = float(d.t[s_hit])
                self.strike_seen = float(d.t[first])-self.t_strike <= STRIKE_KICK_S
                self.t_in = goal_time(last)
                return
        self.t_in = goal_time(runs[-1][1])

    def _shooter_at(self, first):
        """The strike's sample for a fast run of the ball towards goal that began at sample `first`: the last sighting of
        the ball (tracked and placed) at or before it, STRIKE_SEEN_S or less earlier, with a player of the scoring team
        within STRIKE_NEAR_M of it; None when no such sighting (the ball off nobody seen of the team, or not seen)."""
        d = self.data
        code = 1 if self.team == 'A' else 2
        t_first = float(d.t[first])
        for s in range(first, -1, -1):
            if t_first-float(d.t[s]) > STRIKE_SEEN_S:
                break
            if int(d.ballState[s]) != 1 or not d.calibrated[s] or not np.all(np.isfinite(d.ball[s])):
                continue
            r = d.rows(s)
            mine = d.team_of[d.pid[r]] == code
            if mine.any() and float(np.min(np.hypot(d.x[r][mine]-d.ball[s, 0], d.y[r][mine]-d.ball[s, 1]))) <= STRIKE_NEAR_M:
                return s
        return None

    # ---------------- where the decisive attack began
    def _locate(self, rec2, timeline, events):
        team = self.team
        layout = self._penalty_layout(self.t-PEN_LOOK_S, self.t+3.0)
        if layout is not None:
            setup, kick = layout
            kick = self._kick_off_the_spot(kick)
            self.kind, self.start, self.start_kind = 'penalty', setup, 'restart'
            self.restart = {'t': round(kick, 2), 'type': 'PENALTY_KICK', 'team': team, 'how': 'layout'}
            self.t_strike, self.t_in = None, kick
            self.foul = self._penalty_foul(rec2, timeline, setup)
            return
        end = self.t_end
        self.start, self.start_kind, payload, stop_end, rev, self.extended = self.start_before(end, self.t_in)
        self.gain = payload if self.start_kind == 'turnover' else None
        self.kind = 'open_play'
        if self.start_kind == 'restart':
            rtype = (rev or {}).get('type') or 'UNKNOWN_RESTART'
            rteam = (rev or {}).get('team')
            if self._penalty_spot(stop_end) and self.t_in-stop_end <= 6.0:
                rtype = 'PENALTY_KICK'
            self.restart = {'t': round(stop_end, 2), 'type': rtype, 'team': rteam}
            if rev is None and any(r.get('quiet') and abs(float(r['t1'])-stop_end) < .01 for r in self.timeline or []):
                self.restart['how'] = 'quiet'      # players standing in a stop the match state was unsure of
            if rtype == 'PENALTY_KICK':
                self.kind = 'penalty'
                self.restart['how'] = 'ball'
                self.foul = self._penalty_foul(rec2, timeline, stop_end)
            elif rtype in ('CORNER_KICK', 'FREE_KICK', 'THROW_IN') and self.t_in-stop_end <= SET_PIECE_S and rteam in (team, None):
                self.kind = 'set_piece'        # the opponents' restart followed by a goal is a counter, not a set piece
            elif rtype == 'KICK_OFF':
                self.kind = 'kick_off'
        if self.kind in ('open_play', 'set_piece') and self.restart and self.restart['type'] in ('UNKNOWN_RESTART', 'FREE_KICK'):
            stop = self._stop_length(timeline, self.restart['t'])
            if self.t_in-self.restart['t'] <= DIRECT_S and stop >= DIRECT_STOP_S:
                self.kind = 'direct_set_piece'
                self.restart['stopSeconds'] = round(stop, 1)
                self.foul = self._foul(rec2, self.restart['t'])
        self._through_interruptions(rec2)

    # ---------------- a counter-attack (counter.py)
    def _ball_depth(self, t, within, before=False):
        """The median depth (metres from the scoring team's own goal line, in its attacking direction) of the tracked ball
        within `within` seconds of t (only before it when `before`); None when it was not seen."""
        d, ctx = self.data, self.engine.ctx[self.team]
        lo, hi = d.sample_at(t-within), d.sample_at(t if before else t+within)
        vals = [float(ctx.depth(float(d.ball[s, 0]), s)) for s in range(lo, hi+1)
                if np.isfinite(d.ball[s, 0]) and d.calibrated[s] and ctx.dir[s] != 0]
        return float(np.median(vals)) if vals else None

    def _stopped_between(self, a, b):
        """Did the match state stop play anywhere between a and b?"""
        return any(_is_stop(r) and float(r['t0']) < b and float(r['t1']) > a for r in self.timeline or [])

    def _through_interruptions(self, rec2):
        """An open-play attack that began with a regain: when the conceding team had the ball just before it for no more
        than counter.BRIEF_S, without taking it out of the scoring team's attacking half, and the scoring team had it before
        that (no stoppage between), the attack began at the scoring team's earlier gain: the start moves back to it (its
        possession v2 change), the brief spell kept in self.interruptions. A coach tells a counter whose ball was lost for a
        moment and won straight back as one attack; up to three such spells are seen through."""
        if self.kind != 'open_play' or self.start_kind not in ('turnover', 'loss') or self.start is None:
            return
        p = _possession(rec2)
        if p is None:
            return
        cols, _ = p
        st, t0, t1 = cols['state'], cols['t0'], cols['t1']
        own, other = (0, 1) if self.team == 'A' else (1, 0)
        L = float(self.data.length)
        won = float(self.gain['wonAt']) if self.gain and _num(self.gain.get('wonAt')) else float(self.start)
        for _ in range(3):
            idx = np.flatnonzero((st == other) & (t1 <= won+.2) & (t1 >= won-TURNOVER_GAP_S))
            if not len(idx):
                return
            j = int(idx[-1])
            lo = float(t0[j])
            k = j-1
            while k >= 0 and (int(st[k]) == other or (int(st[k]) in NAMED_GAPS and float(t1[k]-t0[k]) <= JOIN_GAP_S)):
                if int(st[k]) == other:
                    lo = float(t0[k])
                k -= 1
            if won-lo > ct.BRIEF_S or not np.any((st == own) & (t1 <= lo+.2) & (t1 >= lo-TURNOVER_GAP_S)):
                return
            depth = self._ball_depth((lo+won)/2, max(.5, (won-lo)/2))
            if depth is None or depth < L/2:
                return                     # the ball left the scoring team's attacking half: their attack had ended
            earlier = [c for c in (rec2 or {}).get('changes') or [] if c.get('to') == self.team and c.get('supported', True)
                       and _num(c.get('wonAt')) and won-ct.COUNTER_MAX_S-ct.BRIEF_S <= float(c['wonAt']) < lo-.1]
            if not earlier:
                return
            c = max(earlier, key=lambda c: float(c['wonAt']))
            w = float(c['wonAt'])
            if self._stopped_between(w, won):
                return
            self.interruptions.append({'t0': round(lo, 2), 't1': round(won, 2)})
            lost = float(c['lostAt']) if _num(c.get('lostAt')) else w
            self.gain, self.start, self.start_kind = c, (lost if 0 <= w-lost <= TURNOVER_GAP_S else w), 'turnover'
            won = w

    def _conceding_just_before(self, rec2, t):
        """Did possession v2 have the conceding team on the ball in the TURNOVER_GAP_S before t (the ball was won from
        them, not from a restart)?"""
        p = _possession(rec2)
        if p is None:
            return False
        cols, _ = p
        other = 1 if self.team == 'A' else 0
        return bool(np.any((cols['state'] == other) & (cols['t1'] <= t+.2) & (cols['t1'] >= t-TURNOVER_GAP_S)))

    def _counter(self, rec2):
        """Was the goal scored from a counter-attack (counter.classify)? Open play only, from a regain: the turnover
        possession v2 saw (or the end of the conceding team's possession, or the start of the scoring team's with the
        conceding team on the ball just before it). The goal's kind becomes 'counter_attack' (won outside the final
        third) or 'high_turnover' (inside it); facts['counter'] keeps the check either way (the technical details say
        why an attack was not a counter)."""
        if self.kind != 'open_play' or self.start_kind not in ('turnover', 'loss', 'possession') or self.start is None:
            return
        if not self.quality or self.quality.get('placed', 0) < MIN_QUALITY:
            return
        if self.start_kind == 'possession' and not self._conceding_just_before(rec2, float(self.start)):
            return
        won = float(self.gain['wonAt']) if self.start_kind == 'turnover' and self.gain and _num(self.gain.get('wonAt')) \
            else float(self.start)
        end = self.t_end
        z = self.facts.get('startZone') or {}
        depth_won = self._ball_depth(won, 1.0)
        if depth_won is None and _num(z.get('depthM')):
            depth_won = float(z['depthM'])
        depth_end = self._ball_depth(end, 1.5, before=True)
        depths = [self._ball_depth(float(t), ct.STEP_S/2) for t in np.arange(won+ct.STEP_S, end-.25, ct.STEP_S)]
        # how far the attack got: the furthest of the 1 s medians when it is beyond the end's (the shot's place, read
        # robustly: the ball's track can jump in the last second before the goal; Veo match 78:26 had the ball 11 m
        # from goal, then 'back' at 33 m for a second, then in the net, and the end's median said 13 m of progress where
        # the ball had gone 29 m in five seconds); the directness is read up to that point
        seen = [(d, i) for i, d in enumerate(depths) if d is not None]
        if seen:
            far, i_far = max(seen)
            if depth_end is None or far > depth_end:
                depth_end, depths = min(far, float(self.data.length)), depths[:i_far]
        stop_end, rev = _restart_before(self.timeline, self.events, won, ct.SET_PIECE_DEFEND_S)
        rev = rev or {}
        after_sp = rev.get('type') if rev.get('team') == self.conceding and rev.get('type') in ct.SET_PIECES else None
        own_restart = rev.get('team') == self.team and stop_end is not None and won-stop_end <= TURNOVER_GAP_S
        c = ct.classify(won, end, depth_won, depth_end, depths, float(self.data.length), after_sp, own_restart)
        c['wonAt'] = round(won, 2)
        if self.start_kind == 'turnover' and self.gain:
            g = self.gain
            c.update(lostAt=g.get('lostAt'), lostBy=g.get('lostByLabel') or g.get('lostBy'), lostById=g.get('lostBy'),
                     wonBy=g.get('wonByLabel') or g.get('wonBy'), wonById=g.get('wonBy'), confidence=g.get('confidence'))
        if after_sp and stop_end is not None:
            c['setPieceAt'] = round(stop_end, 2)
        if self.interruptions:
            c['interruptions'] = list(self.interruptions)
        self.facts['counter'] = c
        if c['kind']:
            self.kind, self.counter = c['kind'], c

    def start_before(self, end, t_goal=None):
        """(start, start kind, gain record or None, end of the stop before or None, its restart event or None, extended)
        of the scoring team's attack that ended at `end` (see the module doc's THE START); t_goal: the goal (or the end)
        the restart is looked for before. The goal breakdown asks it for the attack that won a penalty."""
        team, rec2 = self.team, self.rec2
        t_goal = end if t_goal is None else t_goal
        stop_end, rev = _restart_before(self.timeline, self.events, t_goal, LOOKBACK_S)
        gain = None
        for c in (rec2 or {}).get('changes') or []:
            if (c.get('to') == team and c.get('supported', True) and _num(c.get('wonAt'))
                    and end-LOOKBACK_S <= float(c['wonAt']) <= end and (gain is None or float(c['wonAt']) > float(gain['wonAt']))):
                gain = c
        cands = []
        if stop_end is not None:
            cands.append((stop_end, 'restart', None))
        if gain is not None:
            # the attack began where the conceding team lost the ball, unless the ball was loose long before it was won
            lost = float(gain['lostAt']) if _num(gain.get('lostAt')) else float(gain['wonAt'])
            won = float(gain['wonAt'])
            settled = self._settled(gain)
            cands.append((settled['wonAt'], 'turnover', settled) if settled else
                         (lost if 0 <= won-lost <= TURNOVER_GAP_S else won, 'turnover', gain))
        run = self._conceding_run(rec2, end-LOOKBACK_S, end+.01)
        if run is not None and (gain is None or run['t1'] > float(gain['wonAt'])):
            nxt = run['next']
            if nxt is not None:
                # the conceding team's possession, then the scoring team's: the ball changed hands there
                implied = {'from': self.conceding, 'to': team, 'lostAt': run['t1'], 'wonAt': nxt['t0'], 'lostBy': run['who'],
                           'lostByLabel': run['label'], 'wonBy': nxt['who'], 'wonByLabel': nxt['label'],
                           'confidence': 'estimated', 'implied': True}
                settled = self._settled(implied)
                cands.append((settled['wonAt'], 'turnover', settled) if settled else (run['t1'], 'turnover', implied))
            else:
                # possession v2 named the conceding team on the ball after the scoring team's last gain: the attack
                # began when it lost control (how and to whom is not decoded)
                cands.append((run['t1'], 'loss', None))
        if cands:
            start, kind, payload = max(cands, key=lambda c: c[0])
            return start, kind, payload, stop_end, rev, False
        spell = self.own_spell(end)
        if spell is not None and spell[0] < end-1.0:
            # the scoring team had the ball from there (possession v2): how it was won is not decoded
            start = max(spell[0], end-EXTEND_S)
            return start, 'possession', None, stop_end, rev, bool(start < end-LOOKBACK_S)
        return max(end-LOOKBACK_S, float(self.data.t[0])), 'sustained', None, stop_end, rev, False

    def _settled(self, gain):
        """The gain moved to where the scoring team first had the ball when the ball travelled LONG_BALL_M or more from
        where it was lost (a long kick, a clearance, a header away): possession v2's first carrier of the scoring team
        within WIN_SETTLE_S after the change, the ball placed there (Bosnia 30:30, Qatar's keeper kicking long from his
        six-yard box: Bosnia won it at the far touchline near halfway at 30:34; 38:37, a clearance collected 24 m out, read
        as won 2 m from goal). A copy of the gain with 'wonAt' there and 'settled', or None (the first carrier near the
        place of the loss, none in time, or nothing placed)."""
        d = self.data
        carrier = getattr(d, 'possCarrier', None)
        if carrier is None or not _num(gain.get('wonAt')):
            return None
        won = float(gain['wonAt'])
        lost = float(gain['lostAt']) if _num(gain.get('lostAt')) else won
        s_lost = self._ball_near(lost, .5)
        if s_lost is None:
            return None
        code = 1 if self.team == 'A' else 2
        for s in range(d.sample_at(won), min(len(d.t)-1, d.sample_at(won+WIN_SETTLE_S))+1):
            c = int(carrier[s])
            if c < 0 or int(d.team_of[c]) != code or not d.calibrated[s] or not np.all(np.isfinite(d.ball[s, :2])):
                continue
            if math.hypot(float(d.ball[s, 0]-d.ball[s_lost, 0]), float(d.ball[s, 1]-d.ball[s_lost, 1])) < LONG_BALL_M:
                return None
            p = d.people[c]
            out = dict(gain, wonAt=round(float(d.t[s]), 2), settled=True)
            if out.get('wonBy') is None:
                out['wonBy'], out['wonByLabel'] = p.get('id'), p.get('display') or None
            return out
        return None

    def own_spell(self, end):
        """(t0, t1) of the scoring team's possession that runs up to `end` (possession v2), its runs joined over gaps of
        JOIN_GAP_S or less in which nobody is named and over possible stoppages of POSSIBLE_CROSS_S or less; any run of the
        other team or a stoppage ends it. None without one."""
        p = _possession(self.rec2)
        if p is None:
            return None
        cols, _ = p
        code = 0 if self.team == 'A' else 1
        st, t0, t1 = cols['state'], cols['t0'], cols['t1']
        idx = np.flatnonzero((t0 <= end) & (t1 > end-JOIN_GAP_S))
        mine = [int(i) for i in idx if int(st[i]) == code]
        if not mine:
            return None
        i = max(mine)
        lo, hi = float(t0[i]), min(float(t1[i]), end)
        j = i-1
        gap = maybe = 0.0
        while j >= 0:
            c = int(st[j])
            if c == code:
                lo, gap, maybe = float(t0[j]), 0.0, 0.0
            elif c in NAMED_GAPS:
                gap += float(t1[j]-t0[j])
                if gap > JOIN_GAP_S:
                    break
            elif c == POSSIBLE_STOP:
                maybe += float(t1[j]-t0[j])
                if maybe > POSSIBLE_CROSS_S:
                    break
            else:
                break
            j -= 1
        return lo, hi

    @staticmethod
    def _stop_length(timeline, t_restart):
        """Seconds of the contiguous spell before t_restart in which play was not seen running (stops, possible stops,
        no positions, footage that is not the match)."""
        rows = sorted((r for r in timeline or [] if float(r['t1']) <= t_restart+.5), key=lambda r: float(r['t0']))
        start = t_restart
        for r in reversed(rows):
            if r.get('state') == 'IN_PLAY':
                break
            start = min(start, float(r['t0']))
        return t_restart-start

    def _conceding_run(self, rec2, lo, hi):
        """The conceding team's last named possession run ending in (lo, hi): {'t1', 'who', 'label', 'next'}, 'next' the
        scoring team's run that began within TURNOVER_GAP_S after it ({'t0', 'who', 'label'}) or None; None without one."""
        p = _possession(rec2)
        if p is None:
            return None
        cols, people = p
        own, other = (0, 1) if self.conceding == 'A' else (1, 0)
        idx = np.flatnonzero((cols['state'] == own) & (cols['t1'] > lo) & (cols['t1'] < hi))
        if not len(idx):
            return None
        i = int(idx[-1])
        out = dict(_run_person(cols, people, i), t1=float(cols['t1'][i]), next=None)
        j = np.flatnonzero((cols['state'] == other) & (cols['t0'] >= out['t1']-.05) & (cols['t0'] <= out['t1']+TURNOVER_GAP_S)
                           & (cols['t0'] < hi))
        if len(j):
            k = int(j[0])
            out['next'] = dict(_run_person(cols, people, k), t0=float(cols['t0'][k]))
        return out

    def _penalty_spot(self, t):
        """Was the ball placed, still, within PENALTY_NEAR_M of the penalty mark of the goal the scoring team attacks in
        the 3 s before t?"""
        d = self.data
        L = float(d.length)
        lo, hi = d.sample_at(t-3.0), d.sample_at(t)
        ss = np.arange(lo, hi+1)
        ss = ss[np.isfinite(d.ball[ss, 0])]
        if len(ss) < 3:
            return False
        ctx = self.engine.ctx[self.team]
        if not np.all(ctx.dir[ss] != 0):
            return False
        dep = ctx.depth(d.ball[ss, 0].astype(float), ss)
        lat = ctx.lateral(d.ball[ss, 1].astype(float), ss)
        near = np.hypot(dep-(L-PENALTY_MARK_M), lat) <= PENALTY_NEAR_M
        return bool(near.mean() >= .6)

    def _penalty_layout(self, lo_t, hi_t):
        """(setup start, kick) of the last penalty layout at the goal the scoring team attacks between lo_t and hi_t
        (penalty_layout), or None."""
        d, ctx = self.data, self.engine.ctx[self.team]
        direction = int(ctx.dir[min(len(d.t)-1, max(0, d.sample_at(self.t)))])
        if direction == 0:
            return None
        return penalty_layout(d, lo_t, hi_t, float(d.length) if direction > 0 else 0.0)

    def _kick_off_the_spot(self, kick):
        """When a penalty's ball left the mark: the last tracked sight of it on the mark (PENALTY_NEAR_M) before it was
        first seen off it, from a second before the players' layout ended (kick) until the match state's goal time or
        SPOT_LOOK_S later; the layout's end when it was not seen on the mark then. The layout ends as soon as one of its
        people is not seen in place: on the amateur match the keeper went unseen on the line at 76:31.9 while the ball
        stayed on the mark until 76:37.5, so the kick was put 7 s early (audit COA-12)."""
        d = self.data
        ctx = self.engine.ctx[self.team]
        lo, hi = d.sample_at(kick-1.0), d.sample_at(min(self.t, kick+SPOT_LOOK_S))
        if hi < lo:
            return kick
        ss = np.arange(lo, hi+1)
        ss = ss[(d.ballState[ss] == 1) & np.isfinite(d.ball[ss, 0]) & (ctx.dir[ss] != 0)]
        if not len(ss):
            return kick
        dep = ctx.depth(d.ball[ss, 0].astype(float), ss)
        lat = ctx.lateral(d.ball[ss, 1].astype(float), ss)
        on = np.hypot(dep-(float(d.length)-PENALTY_MARK_M), lat) <= PENALTY_NEAR_M
        last = None
        for s, o in zip(ss, on):
            if o:
                last = float(d.t[s])
            elif last is not None:
                break                                   # seen off the mark: it was kicked
        return max(kick, last) if last is not None else kick

    def _penalty_foul(self, rec2, timeline, before):
        """The play that won a penalty: when play stopped for it (_stop_before: the start of the last spell of no play of
        FOUL_STOP_MIN_S or more ending at most FOUL_STOP_GAP_S before `before`, the players' layout or the restart; then
        _stopped_playing: earlier when the players had already stopped playing), named by the scoring team's last loss of
        the ball to the conceding team in the FOUL_NEAR_S before that when there is one; without such a stoppage the last
        loss in the FOUL_LOOK_S before `before` (_foul). On the amateur match the last loss came 85 s before play stopped
        for the penalty (74:06 against 75:31.3; audit COA-12). Where the ball was when play stopped is its last sighting
        before the stop (after it, a 'ball' can be a spare ball by the touchline or the penalty mark: PSG v Bayern)."""
        t0 = self._stop_before(timeline, before)
        if t0 is None:
            return self._foul(rec2, before)
        t0 = self._stopped_playing(t0)
        named = self._foul(rec2, t0+.5, look=FOUL_NEAR_S+.5)
        if named is not None:
            return named
        out = {'t': round(t0, 2), 'who': None, 'label': None, 'how': 'stoppage'}
        s = self._ball_before(t0-STOP_BALL_BEFORE_S, STOP_BALL_S)
        if s is None:
            s = self._ball_near(t0, 1.0)
        if s is not None:
            out['ball'] = self._ball_place(s)
        return out

    def _activity(self, s):
        """The median speed of the outfield players placed at sample s (6 or more), else nan."""
        return activity(self.data, s)

    def _stopped_playing(self, t0):
        """When play had stopped before the match state's stoppage at t0 (stopped_playing)."""
        return stopped_playing(self.data, t0)

    def _ball_before(self, t, within):
        """The last calibrated sample with the ball seen (ballState 1) on the pitch (STOP_BALL_OFF_M outside its lines at
        most) at or before t, within `within` seconds, or None."""
        d = self.data
        lo, hx, hy = -STOP_BALL_OFF_M, float(d.length)+STOP_BALL_OFF_M, float(d.width)+STOP_BALL_OFF_M
        for s in range(min(len(d.t)-1, d.sample_at(t)), max(-1, d.sample_at(t-within)-1), -1):
            b = d.ball[s]
            if (d.t[s] <= t+1e-6 and int(d.ballState[s]) == 1 and d.calibrated[s] and np.all(np.isfinite(b))
                    and lo <= b[0] <= hx and lo <= b[1] <= hy):
                return s
        return None

    @staticmethod
    def _stop_before(timeline, t):
        """When the last spell of no play (contiguous timeline rows that are not IN_PLAY) began, among those that began
        before t and ended no more than FOUL_STOP_GAP_S before it, FOUL_STOP_MIN_S long or more; reaching back at most
        FOUL_STOP_MAX_S, to the start of its first row within that (CAN-ISL 69:40: a 'possible stoppage' row from 65:11
        over open play, then replays from 68:02, play stopped at about 67:53); None without one. A short IN_PLAY spell
        while the players line up (amateur 76:18-76:32) ends the spell before it, which still counts; 'play' shorter than
        FOUL_BLIP_S between two rows of no play does not."""
        spells, cur, blip = [], None, None
        for r in sorted(timeline or [], key=lambda r: float(r['t0'])):
            a, b = float(r['t0']), float(r['t1'])
            if a >= t:
                break
            if r.get('state') == 'IN_PLAY':
                if cur is not None:              # play shorter than FOUL_BLIP_S between two rows of no play: not play
                    blip = (blip[0] if blip else a, b)
                    if blip[1]-blip[0] >= FOUL_BLIP_S:
                        cur, blip = None, None
                continue
            if cur is not None and a <= (blip[1] if blip else cur['t1'])+.5:
                cur['t1'] = max(cur['t1'], b)
                if not r.get('split'):         # a piece of a split row (quiet_timeline) starts nothing
                    cur['starts'].append(a)
            else:
                cur = {'t1': b, 'starts': [a]}
                spells.append(cur)
            blip = None
        for sp in reversed(spells):
            if sp['t1'] < t-FOUL_STOP_GAP_S:
                continue
            start = next((a for a in sp['starts'] if a >= t-FOUL_STOP_MAX_S), None)
            if start is not None and sp['t1']-start >= FOUL_STOP_MIN_S:
                return start
        return None

    def _foul(self, rec2, before, look=FOUL_LOOK_S):
        """The play that won the penalty (or the free kick): the scoring team's last loss of the ball to the conceding
        team (possession v2) in the `look` seconds before `before`, and where the ball was then; None without one."""
        best = None
        for c in (rec2 or {}).get('changes') or []:
            if (c.get('from') == self.team and c.get('to') == self.conceding and c.get('supported', True) and _num(c.get('lostAt'))
                    and before-look <= float(c['lostAt']) <= before and (best is None or float(c['lostAt']) > float(best['lostAt']))):
                best = c
        if best is None:
            return None
        t = float(best['lostAt'])
        out = {'t': round(t, 2), 'who': best.get('lostBy'), 'label': best.get('lostByLabel')}
        s = self._ball_near(t, 1.0)
        if s is not None:
            out['ball'] = self._ball_place(s)
        return out

    # ---------------- measurements
    def _rows(self, s, team, outfield=True):
        return self.engine.ctx[self.team].players(s, outfield=outfield, team=team)

    def _measure(self, eps_all, rec2):
        d, team, opp = self.data, self.team, self.conceding
        ctx_a = self.engine.ctx[team]
        L, W = float(d.length), float(d.width)
        end = self.t_end
        s0, s1 = d.sample_at(self.start), d.sample_at(end)
        s1 = max(s0, s1)
        ss = np.arange(s0, s1+1)
        placed = []
        for s in ss:
            na = len(self._rows(s, team)[0])
            nd = len(self._rows(s, opp)[0])
            placed.append(bool(d.calibrated[s]) and na >= MIN_OUTFIELD and nd >= MIN_OUTFIELD)
        placed = np.asarray(placed, bool)
        ball_ok = np.isfinite(d.ball[ss, 0])
        self.quality = {'samples': int(len(ss)), 'placed': round(float(placed.mean()), 2) if len(ss) else 0.0,
                        'ball': round(float(ball_ok.mean()), 2) if len(ss) else 0.0}
        self.facts['seconds'] = round(self.t_in-self.start, 1)
        self.facts['goalTime'] = round(self.t_in, 2)
        if self.foul:
            self.facts['foul'] = self.foul
        if self.t_strike is not None:
            self.facts['strike'] = {'t': round(self.t_strike, 2)}
        if self.kind in ('penalty', 'direct_set_piece'):
            return                         # the attack is the kick: the play that won it is the foul above
        if self.start_kind == 'sustained' and self.quality['placed'] < MIN_QUALITY:
            self.kind = 'unknown'
            last = self._last_seen(rec2)
            if last:
                self.facts['lastSeen'] = last
        if not len(ss) or self.quality['placed'] < MIN_QUALITY:
            placed = self.quality['placed']
            how = ('did not place both teams at any time before this goal' if placed < .02 else
                   f'placed both teams for only {share_words(placed)} of the time before this goal')
            self.notes.append(f"The tracking {how}: too little to analyse the build-up.")
            return
        # where the attack began, and how far the ball travelled towards goal
        sb = self._ball_sample(s0, s0+int(2*5))
        if sb is not None:
            bx, by = (float(v) for v in d.ball[sb])
            depth, lat = float(ctx_a.depth(bx, sb)), float(ctx_a.lateral(by, sb))
            third, channel = _zone(depth, lat, L, W)
            self.facts['startZone'] = {'third': third, 'channel': channel, 'depthM': round(depth, 1), 'lateralM': round(lat, 1),
                                       'fromGoalM': round(L-depth, 1)}
            se = self._ball_sample(max(s0, s1-int(3*5)), s1, last=True)
            if se is not None:
                depth_end = float(ctx_a.depth(float(d.ball[se, 0]), se))
                self.facts['progressionM'] = round(depth_end-depth, 1)
        # the players possession v2 put on the ball
        self._possessors(rec2)
        # the box and the ball when it was struck (else just before the goal)
        sshot = d.sample_at(self.t_strike if self.t_strike is not None else max(self.start, self.t_in-SHOT_BEFORE_S))
        box = self._box(sshot)
        if box:
            self.facts['box'] = box
        if self.t_strike is not None:
            at = self._at_strike(sshot)
            if not self.strike_seen:
                # the ball last seen at the shooter's feet some time before it flew: where it was struck from stands, who
                # was near it when it left them does not (a defender may have closed in meanwhile)
                at.pop('nearestDefenderM', None)
            self.facts['strike'].update(at)
            self.facts['strike']['kickSeen'] = bool(self.strike_seen)
        # goal-side defenders when the attack started and RECOVER_S later
        g0 = self._goal_side(s0)
        g5 = self._goal_side(min(s1, d.sample_at(self.start+RECOVER_S)))
        if g0:
            self.facts['goalSideStart'] = g0
        if g5 and end-self.start > RECOVER_S+1:
            self.facts['goalSideLater'] = g5
        # pressure on the ball over the build-up (after a set piece's kick: nobody may stand near the ball before it)
        dists = []
        live = self.restart['t']+SET_PIECE_LIVE_S if self.kind == 'set_piece' and self.restart else -np.inf
        for s in ss:
            if not np.isfinite(d.ball[s, 0]) or float(d.t[s]) < live:
                continue
            rows, _ = self._rows(s, opp)
            if len(rows):
                dists.append(float(np.min(np.hypot(d.x[rows]-d.ball[s, 0], d.y[rows]-d.ball[s, 1]))))
        if len(dists) >= 5:
            self.facts['pressureM'] = {'median': round(float(np.median(dists)), 1), 'samples': len(dists)}
        # marking of the last player on the ball
        last = self.facts.get('lastOnBall')
        if last and last.get('pid') is not None:
            s = d.sample_at(last['t'])
            me = self._row_of(s, last['pid'])
            if me is not None:
                rows, _ = self._rows(s, opp, outfield=False)
                if len(rows):
                    m = float(np.min(np.hypot(d.x[rows]-d.x[me], d.y[rows]-d.y[me])))
                    last['nearestDefenderM'] = round(m, 1)
        # the key-moments episodes inside the build-up
        lo, hi = self.start-2.0, end+1.0
        for e in eps_all or []:
            if not (lo <= float(e.get('tKey', -1)) <= hi):
                continue
            if e['team'] == team and e.get('category') == 'positive':
                self.facts.setdefault('goodEpisodes', []).append(self._ep(e))
            elif e['team'] == opp and e.get('category') == 'improvement':
                self.facts.setdefault('wrongEpisodes', []).append(self._ep(e))

    def _ep(self, e):
        focus = (e.get('players') or {}).get('focus') or []
        pid = self.data.index_of.get(focus[0]) if focus else None
        return {'id': e.get('id'), 'detector': e.get('detector'), 'kind': e.get('kind'), 't': float(e.get('tKey')),
                'pid': pid, 'reliability': e.get('reliability'), 'interpretation': e.get('interpretation')}

    def _ball_sample(self, lo, hi, last=False):
        rng = range(hi, lo-1, -1) if last else range(lo, hi+1)
        for s in rng:
            if 0 <= s < len(self.data.t) and np.isfinite(self.data.ball[s, 0]) and self.data.calibrated[s]:
                return s
        return None

    def _ball_near(self, t, within):
        """The calibrated sample with the ball placed nearest to t, within `within` seconds, or None."""
        d = self.data
        best = None
        for s in range(max(0, d.sample_at(t-within)), min(len(d.t)-1, d.sample_at(t+within))+1):
            if np.isfinite(d.ball[s, 0]) and d.calibrated[s] and (best is None or abs(d.t[s]-t) < abs(d.t[best]-t)):
                best = s
        return best

    def _ball_place(self, s):
        """Where the ball was at sample s, from the goal the scoring team attacks."""
        d, ctx = self.data, self.engine.ctx[self.team]
        L = float(d.length)
        dep = float(ctx.depth(float(d.ball[s, 0]), s))
        lat = float(ctx.lateral(float(d.ball[s, 1]), s))
        return {'fromGoalM': round(L-dep, 1), 'lateralM': round(lat, 1),
                'inBox': bool(L-dep <= PEN_DEPTH and abs(lat) <= PEN_HALF)}

    def _row_of(self, s, pid):
        r = self.data.rows(s)
        hit = np.flatnonzero(self.data.pid[r] == pid)
        return int(r.start+hit[0]) if len(hit) else None

    def _possessors(self, rec2):
        p = _possession(rec2)
        if p is None:
            return
        cols, people = p
        code = 0 if self.team == 'A' else 1
        sel = (cols['t1'] > self.start) & (cols['t0'] < self.t_end) & (cols['state'] == code) & (cols['possessor'] >= 0)
        order, seen = [], set()
        last = None
        for i in np.flatnonzero(sel):
            person = people[int(cols['possessor'][i])]
            pid = self.data.index_of.get(person['id'])
            if person['id'] not in seen:
                seen.add(person['id'])
                order.append({'id': person['id'], 'label': person.get('label'), 'pid': pid})
            last = {'id': person['id'], 'label': person.get('label'), 'pid': pid, 't': float(min(cols['t1'][i], self.t_end))}
        if order:
            # the team's players the ball was SEEN at the feet of in the build-up (actions.py control spells of two samples
            # or more) that the possession estimate did not name: 'the only player on it' is never said when a team-mate
            # was seen with the ball (amateur 69:25: another player's 20 m run with the ball to the shot)
            try:
                spells = self.engine.actions.controls
            except Exception:   # noqa: BLE001 - a match without positions: the estimate's names stand
                spells = []
            for c in spells:
                if c.team != self.team or len(c.samples) < 2 or c.t1 < self.start or c.t0 > self.t_end:
                    continue
                person = self.data.people[c.pid]
                if person['id'] not in seen:
                    seen.add(person['id'])
                    order.append({'id': person['id'], 'label': person.get('display') or None, 'pid': int(c.pid)})
            self.facts['onBall'] = order
        if last:
            self.facts['lastOnBall'] = last
        if self.gain:
            g = self.gain
            self.facts['gain'] = {'lostAt': g.get('lostAt'), 'wonAt': g.get('wonAt'), 'lostBy': g.get('lostByLabel'),
                                  'lostById': g.get('lostBy'), 'wonBy': g.get('wonByLabel'), 'wonById': g.get('wonBy'),
                                  'confidence': g.get('confidence'), 'implied': bool(g.get('implied')),
                                  'longBall': bool(g.get('settled'))}

    def _box(self, s):
        """Attackers and defenders in and around the penalty area the goal was scored in, at sample s."""
        d = self.data
        if not d.calibrated[s]:
            return None
        ctx_a = self.engine.ctx[self.team]
        L = float(d.length)
        rows_a, _ = self._rows(s, self.team)
        rows_d, _ = self._rows(s, self.conceding, outfield=False)
        if len(rows_a) < 3 or len(rows_d) < 3:
            return None

        def inside(rows):
            dep = ctx_a.depth(d.x[rows], s)
            lat = ctx_a.lateral(d.y[rows], s)
            return int(np.sum((dep >= L-PEN_DEPTH-BOX_MARGIN) & (np.abs(lat) <= PEN_HALF+BOX_MARGIN)))
        return {'attackers': inside(rows_a), 'defenders': inside(rows_d), 't': round(float(d.t[s]), 1)}

    def _at_strike(self, s):
        """The ball's place, the nearest outfield defender to it (the nearest over the STRIKE_CLOSE_S up to the strike:
        one position off by a metre never makes 'nobody closed it down') and the keeper's distance from the goal line at
        the strike (sample s)."""
        d = self.data
        out = {}
        if not (d.calibrated[s] and np.isfinite(d.ball[s, 0])):
            return out
        ctx_a = self.engine.ctx[self.team]
        L = float(d.length)
        out.update(self._ball_place(s))
        rows, _ = self._rows(s, self.conceding)
        if len(rows) >= MIN_OUTFIELD:
            near = [float(np.min(np.hypot(d.x[rows]-d.ball[s, 0], d.y[rows]-d.ball[s, 1])))]
            for k in range(max(0, d.sample_at(float(d.t[s])-STRIKE_CLOSE_S)), s):
                if d.calibrated[k] and np.all(np.isfinite(d.ball[k])):
                    rk, _ = self._rows(k, self.conceding)
                    if len(rk):
                        near.append(float(np.min(np.hypot(d.x[rk]-d.ball[k, 0], d.y[rk]-d.ball[k, 1]))))
            out['nearestDefenderM'] = round(min(near), 1)
        k = self.engine.ctx[self.conceding].keeper(s)
        if k >= 0:
            out['keeperOffLineM'] = round(float(L-ctx_a.depth(float(d.x[k]), s)), 1)
        return out

    def _goal_side(self, s):
        """{goalSide, outfield}: the conceding team's outfield players between the ball and their own goal at sample s."""
        d = self.data
        if not d.calibrated[s] or not np.isfinite(d.ball[s, 0]):
            return None
        ctx_d = self.engine.ctx[self.conceding]
        rows, _ = self._rows(s, self.conceding)
        if len(rows) < MIN_OUTFIELD:
            return None
        ball_depth = float(ctx_d.depth(float(d.ball[s, 0]), s))
        dep = ctx_d.depth(d.x[rows], s)
        return {'goalSide': int(np.sum(dep < ball_depth)), 'outfield': int(len(rows)), 't': round(float(d.t[s]), 1),
                'ballFromGoalM': round(ball_depth, 1)}

    def _last_seen(self, rec2):
        """The scoring team's last named possession in the LAST_SEEN_S before the goal: {'t', 'who', 'label', 'gapS',
        'ball'}, or None."""
        p = _possession(rec2)
        if p is None:
            return None
        cols, people = p
        code = 0 if self.team == 'A' else 1
        idx = np.flatnonzero((cols['state'] == code) & (cols['t1'] > self.t-LAST_SEEN_S) & (cols['t1'] <= self.t))
        if not len(idx):
            return None
        i = int(idx[-1])
        t = float(cols['t1'][i])
        out = dict(_run_person(cols, people, i), t=round(t, 2), gapS=round(self.t_in-t, 1))
        s = self._ball_near(t, 1.0)
        if s is not None:
            out['ball'] = self._ball_place(s)
        return out

    # ---------------- words
    def _who(self, names, person_id, label):
        """A person by label (the older form, for the technical details; the findings name people through _ref)."""
        pid = self.data.index_of.get(person_id) if person_id is not None else None
        if pid is not None:
            return names.person(pid, with_role=False)
        return label or 'a player'

    def _ref(self, names, person_id=None, label=None, t=None):
        """The voice.Ref of a person (a person id, else the record's label), or None."""
        pid = self.data.index_of.get(person_id) if person_id is not None else None
        if pid is not None:
            return ref(names, self.data, int(pid), t)
        return ref(names, self.data, str(label), t) if label else None

    @staticmethod
    def _where(place):
        """' in the penalty area, about 5 m from goal' / ' around the edge of the penalty area, about 16 m from goal' (within
        EDGE_M of its line, where the position error decides) / ' about 25 m from goal' / ''."""
        if not place:
            return ''
        m, lat = place.get('fromGoalM'), place.get('lateralM')
        lat = abs(lat) if _num(lat) else (0.0 if place.get('inBox') else None)
        if _num(m) and lat is not None:
            far = math.hypot(m, lat)                  # from the goal itself, not its line (wide of it, the line is nearer)
            if m <= PEN_DEPTH-EDGE_M and lat <= PEN_HALF-EDGE_M:
                return f" in the penalty area, about {far:.0f} m from goal"
            if m <= PEN_DEPTH+EDGE_M and lat <= PEN_HALF+EDGE_M:
                return f" around the edge of the penalty area, about {far:.0f} m from goal"
            return f" about {far:.0f} m from goal"
        if place.get('inBox'):
            return f" in the penalty area, about {place['fromGoalM']:.0f} m from goal"
        return f" about {place['fromGoalM']:.0f} m from goal"

    def text(self, names, clock):
        """(scored findings, conceded findings): [{'text', 't', 'source', 'sure', 'detail'}]: the coach's sentence (THE
        WORDS in the module doc) and, in 'detail', the numbers it stands for."""
        f, scored, conceded = self.facts, [], []
        tn, on = team_name(names, self.team), team_name(names, self.conceding)
        secs_ = f.get('seconds')
        start_t = self.start
        foul = f.get('foul')
        L = float(self.data.length)
        if self.kind in ('penalty', 'direct_set_piece'):
            if self.kind == 'penalty':
                layout = self.restart.get('how') == 'layout'
                how = ('PitchIQ saw the players line up for the kick' if layout
                       else 'the ball was still on the penalty mark before the kick')
                told = "the players' layout (law 14)" if layout else 'the ball still on the penalty mark'
                scored.append((f'Scored from the penalty spot: {how}.', self.restart['t'], 'tracking', 'fairly sure',
                               f"Penalty told by {told}; kick at {clock(self.restart['t'])}."))
                what = 'a penalty'
            else:
                stop = self.restart.get('stopSeconds')
                scored.append((f'Scored {secs(secs_)} after play restarted following a long stoppage: straight from a penalty or '
                               f'a direct free kick, but the tracking could not place the ball or the players to tell which.',
                               self.restart['t'], 'match state', 'fairly sure',
                               f"Goal {secs_:.0f} s after a restart that ended a stop of "
                               + (f"{stop:.0f} s." if _num(stop) else 'unknown length.')))
                what = 'a penalty or a direct free kick'
            if foul and foul.get('how') == 'stoppage':
                spot = at_words(foul.get('ball'))
                det = f"Play stopped at {clock(foul['t'])}{self._where(foul.get('ball'))} (match state)."
                ball = f' with the ball{spot}' if spot else ''
                scored.append((f"Won {what}: play stopped for it around {clock(foul['t'])}{ball}.", foul['t'], 'match state',
                               'fairly sure', det))
                conceded.append((f"Gave away {what} around {clock(foul['t'])}, when play stopped{ball}. The contact itself "
                                 f"can't be seen on the tracking, so it's worth checking on the video.", foul['t'], 'match state',
                                 'fairly sure', det))
            elif foul:
                r = self._ref(names, foul.get('who'), foul.get('label'), foul['t'])
                spot = at_words(foul.get('ball'))
                det = f"The attack stopped at {clock(foul['t'])}{self._where(foul.get('ball'))} (possession estimate)."
                early = FOUL_EARLIER if self.kind == 'penalty' and outside(foul.get('ball')) else ''

                def on_it():
                    return (f" with {mentions(names, self.data, foul['t'])(r)} on the ball{spot}" if informative(r) else
                            f" with the ball{spot}" if spot else '')
                scored.append((f"Won {what}: {EST}, the attack that earned it stopped around {clock(foul['t'])}{on_it()}.{early}",
                               foul['t'], 'possession estimate', 'estimated', det))
                conceded.append((f"Gave away {what} around {clock(foul['t'])}: {EST}, the attack stopped there{on_it()}.{early} "
                                 f"The contact itself can't be seen on the tracking, so it's worth checking on the video.",
                                 foul['t'], 'possession estimate', 'estimated', det))
            else:
                conceded.append((f'Gave away {what}. The tracking did not show the play that won it, so watch the play before '
                                 f'the stoppage on the video.', self.restart['t'], 'match state', 'fairly sure',
                                 'No loss of the ball by the scoring team found before the stop (possession estimate).'))
            return self._words(scored), self._words(conceded)
        if self.kind == 'unknown':
            last = f.get('lastSeen')
            if last:
                r = self._ref(names, last.get('who'), last.get('label'), last['t'])
                spot = at_words(last.get('ball'))
                det = (f"Last on the ball at {clock(last['t'])}{self._where(last.get('ball'))}, {last['gapS']:.0f} s before the goal "
                       f"(possession estimate).")
                for side in (scored, conceded):
                    who = mentions(names, self.data, last['t'])(r) if informative(r) else None
                    tail = f', with {who} on it{spot}' if who else (f', with the ball{spot}' if spot else '')
                    side.append((f"PitchIQ did not see the play before this goal (the tracking placed too little of it). "
                                 f"{vc.cap(EST)}, {tn} last had it around {clock(last['t'])}, {secs(last['gapS'])} before the "
                                 f"goal{tail}.", last['t'], 'possession estimate', 'estimated', det))
            return self._words(scored), self._words(conceded)
        if self.kind == 'set_piece':
            w = RESTART_WORDS.get(self.restart['type'], 'restart')
            src = 'tracking' if self.restart.get('how') == 'frames' else 'match state'
            det = (f"Goal {secs_:.0f} s after the {w} at {clock(self.restart['t'])}"
                   + (" (seen on the frames: the match state missed the stop)." if src == 'tracking' else '.'))
            scored.append((f'Scored {secs(secs_)} after {_a(w)}.', self.restart['t'], src, 'fairly sure', det))
            conceded.append((f'Conceded {secs(secs_)} after defending {_a(w)}.', self.restart['t'], src, 'fairly sure', det))
        elif self.start_kind == 'turnover' and 'gain' in f:
            z = f.get('startZone')
            g = f['gain']
            where = f" {place_words(z['third'], z['channel'])}" if z else ''
            thirds = {'own third': 'its own third', 'middle third': 'the middle third', 'attacking third': 'the attacking third'}
            zone = f" in {thirds[z['third']]} ({z['channel']}), about {z['fromGoalM']:.0f} m from goal" if z else ''
            c = self.counter
            long_ball = bool(g.get('longBall'))
            if c:
                # a counter-attack (counter.py): the attack named for what it was, the regain and its speed told
                sp = c.get('afterSetPiece')
                after = (f" after defending {on}'s {ct.SET_PIECE_WORDS[sp]}" if sp in ct.SET_PIECE_WORDS else
                         f" after {on}'s long ball or clearance" if long_ball else '')
                lead = COUNTER_LEAD[c['kind']][0]
                pace = f"and scored {secs(secs_, about=True)} later, before {on} could get back into shape" \
                    if c['kind'] == 'counter_attack' else f"and scored {secs(secs_, about=True)} later"
                scored.append((f"{lead}: won the ball{where}{after} {pace}.", start_t, 'possession estimate', 'estimated',
                               f"{vc.cap(ct.WORDS[c['kind']])}: won{zone}; the ball went {c['progressM']:.0f} m towards goal in "
                               f"{c['seconds']:.0f} s"
                               + (f", {c['directness']*100:.0f}% of its movement forward" if _num(c.get('directness')) else '')
                               + (f"; {len(c['interruptions'])} brief spell of {on} on the ball won straight back"
                                  if c.get('interruptions') else '') + ' (possession estimate, ball tracking).'))
            else:
                after = f" after {on}'s long ball or clearance" if long_ball else ''
                scored.append((f'Won the ball{where}{after} and scored {secs(secs_, about=True)} later.', start_t,
                               'possession estimate', 'estimated', f"Won the ball{zone}; the goal {secs_:.0f} s later (possession estimate)."))
            lost_where, lost_zone = '', ''
            if z:
                # the same place in the conceding team's own direction: its third and its left or right
                third, channel = _zone(L-z['depthM'], -z.get('lateralM', 0.0), L, float(self.data.width))
                lost_where = f' {place_words(third, channel)}'
                own = {'own third': 'its own third', 'middle third': 'the middle third', 'attacking third': 'its attacking third'}[third]
                lost_zone = f" in {own} ({channel}), about {z['fromGoalM']:.0f} m from its own goal"
            r = self._ref(names, g.get('lostById'), g.get('lostBy'), g['lostAt'] if _num(g.get('lostAt')) else g.get('wonAt'))
            lost_by = f"; {EST}, {mentions(names, self.data, start_t)(r)} had it last" if informative(r) else ''
            if long_ball:
                lost_by = ' after a long ball or clearance'      # who kicked it is not where it was lost
            if c:
                sp = c.get('afterSetPiece')
                after = f", just after their own {ct.SET_PIECE_WORDS[sp]}" if sp in ct.SET_PIECE_WORDS else ''
                lead = COUNTER_LEAD[c['kind']][1]
                conceded.append((f"{lead}: lost the ball{lost_where}{after}{lost_by}, and {tn} scored "
                                 f"{secs(secs_, about=True)} later.",
                                 g['lostAt'] if _num(g.get('lostAt')) else g['wonAt'], 'possession estimate', 'estimated',
                                 f"Lost the ball{lost_zone}; {tn} scored {c['seconds']:.0f} s after winning it (possession estimate)."))
            elif long_ball:
                conceded.append((f'Lost the ball{lost_where}{lost_by}, {secs(secs_, about=True)} before the goal.',
                                 g['lostAt'] if _num(g.get('lostAt')) else g['wonAt'], 'possession estimate', 'estimated',
                                 f"Lost the ball{lost_zone} {secs_:.0f} s before the goal (possession estimate)."))
            else:
                conceded.append((f'Lost the ball{lost_where} {secs(secs_, about=True)} before the goal{lost_by}.',
                                 g['lostAt'] if _num(g.get('lostAt')) else g['wonAt'], 'possession estimate', 'estimated',
                                 f"Lost the ball{lost_zone} {secs_:.0f} s before the goal (possession estimate)."))
        elif self.start_kind == 'loss':
            det = f"{on}'s last possession ended at {clock(start_t)}, {secs_:.0f} s before the goal (possession estimate)."
            if self.counter:
                scored.append((f"{COUNTER_LEAD[self.counter['kind']][0]}: {tn} scored {secs(secs_, about=True)} "
                               f"after {on} lost control of the ball, {EST}; how {tn} won it is not clear from the tracking.",
                               start_t, 'possession estimate', 'estimated', det))
            else:
                scored.append((f'{tn} scored {secs(secs_, about=True)} after {on} lost control of the ball, {EST}; how {tn} won it is '
                               f'not clear from the tracking.', start_t, 'possession estimate', 'estimated', det))
            conceded.append((f'Lost control of the ball {secs(secs_, about=True)} before the goal: the last time PitchIQ saw {on} '
                             f'with it.', start_t, 'possession estimate', 'estimated', det))
        elif self.start_kind == 'possession':
            longer = ' They had it for longer still: the review starts there.' if self.extended else ''
            det = (f"{tn} in possession for the {secs_:.0f} s before the goal (possession estimate)"
                   + ('; the possession began earlier' if self.extended else '') + '.')
            if self.counter:
                scored.append((f"{COUNTER_LEAD[self.counter['kind']][0]}: won the ball from {on} and scored "
                               f"{secs(secs_, about=True)} later, {EST}; how it was won is not clear from the "
                               f"tracking.", start_t, 'possession estimate', 'estimated', det))
            else:
                scored.append((f'Had the ball for {secs(secs_)} before the goal, {EST}; how {tn} won it is not clear from the '
                               f'tracking.{longer}', start_t, 'possession estimate', 'estimated', det))
            conceded.append((f'{tn} had the ball for {secs(secs_)} before the goal, {EST}.', start_t, 'possession estimate',
                             'estimated', det))
        elif self.start_kind == 'restart' and self.restart:
            w = RESTART_WORDS.get(self.restart['type'], 'restart')
            by = self.restart.get('team')
            src = 'tracking' if self.restart.get('how') in ('frames', 'quiet') else 'match state'
            det = (f"Goal {secs_:.0f} s after the {w} at {clock(self.restart['t'])}"
                   + (" (seen on the frames: the match state missed the stop)." if self.restart.get('how') == 'frames' else
                      " (the players stood still before it: the match state was unsure of the stop)."
                      if self.restart.get('how') == 'quiet' else '.'))
            if by == self.team:
                scored.append((f"The goal came {secs(secs_)} after {tn}'s own {w}.", self.restart['t'], src,
                               'fairly sure', det))
                conceded.append((f'Conceded {secs(secs_)} after an opposition {w}.', self.restart['t'], src,
                                 'fairly sure', det))
            elif by == self.conceding:
                scored.append((f'The goal came {secs(secs_)} after an opposition {w}: {tn} won the ball after it.',
                               self.restart['t'], 'match state', 'fairly sure', det))
                conceded.append((f'Conceded {secs(secs_)} after their own {w}: they lost the ball after the restart.',
                                 self.restart['t'], 'match state', 'fairly sure', det))
            else:
                scored.append((f'The goal came {secs(secs_)} after {_a(w)}.', self.restart['t'], 'match state', 'fairly sure', det))
        if not self.quality or self.quality.get('placed', 0) < MIN_QUALITY:
            return self._words(scored), self._words(conceded)
        if _num(f.get('progressionM')) and f['progressionM'] >= 15:
            scored.append((f"Moved the ball {length_words(f['progressionM'], L)} towards goal in {secs(secs_)}.", start_t,
                           'tracking', 'measured', f"Ball moved {f['progressionM']:.0f} m towards goal in {secs_:.0f} s."))
        if f.get('onBall'):
            on_ball = [p for p in f['onBall'] if p.get('label') or p.get('pid') is not None][:6]
            refs = [r for r in (self._ref(names, p.get('id'), p.get('label'), start_t) for p in on_ball) if r is not None]
            if refs:
                m = mentions(names, self.data, start_t)
                named = [r for r in refs if informative(r)]
                if len(refs) == 1:
                    line = (f"{vc.cap(EST)}, {m(refs[0])} was the only {tn} player on it in the build-up." if named else
                            f"{vc.cap(EST)}, only one {tn} player was on it in the build-up.")
                else:
                    lead = f"{vc.cap(EST)}, {vc.count(len(refs))} {tn} players had it in the build-up"
                    if named and len(named) == len(refs) <= 3:      # every one of them named: no 'among them'
                        line = f"{lead}: {join([m(r) for r in named])}."
                    else:
                        line = lead + (f", among them {join([m(r) for r in named[:3]])}" if named else '') + '.'
                scored.append((line, start_t, 'possession estimate', 'estimated',
                               f"On the ball in the build-up (estimated): {len(refs)} player{'s' if len(refs) != 1 else ''}."))
        box = f.get('box')
        if box and box['attackers'] >= 1 and box['defenders'] >= 1:
            a, dd = box['attackers'], box['defenders']
            when = 'when the ball was struck towards goal' if self.t_strike is not None else 'just before the goal'
            det = (f"{a} {tn} player{'s' if a != 1 else ''} and {dd} defender{'s' if dd != 1 else ''} (keeper included) in and "
                   f"around the box at {clock(box['t'])}.")
            if a >= dd:
                lead = 'Got numbers into the box' if a > dd else 'Matched the defence for numbers in the box'
                scored.append((f"{lead}: {vc.count(a, tn + ' player')} in and around it {when}, against "
                               f"{vc.count(dd, 'defender')}, counting the goalkeeper.", box['t'], 'tracking', 'measured', det))
                lead = 'Outnumbered in the box' if a > dd else 'Only level in numbers in the box'
                conceded.append((f"{lead}: {vc.count(dd, 'defender')}, counting the goalkeeper, against "
                                 f"{vc.count(a, 'attacker')} {when}.", box['t'], 'tracking', 'measured', det))
            else:
                conceded.append((f"Had the numbers in the box: {vc.count(dd, 'defender')}, counting the goalkeeper, against "
                                 f"{vc.count(a, 'attacker')} {when}, so the goal came from what happened at the ball.",
                                 box['t'], 'tracking', 'measured', det))
        st = f.get('strike') or {}
        if _num(st.get('nearestDefenderM')) and st['nearestDefenderM'] >= STRIKE_FREE_M:
            near = vc.near(st['nearestDefenderM'])
            det = f"Nearest {on} outfield player {st['nearestDefenderM']:.0f} m from the ball when it was struck."
            scored.append((vc.soft('estimated', f"Struck towards goal with space: the nearest {on} outfield player was {near} the ball.",
                                   f"Struck towards goal with space: the nearest {on} outfield player appears to have been {near} "
                                   f"the ball."), st['t'], 'tracking', 'estimated', det))
            conceded.append((vc.soft('estimated', f"Nobody closed the ball down: the nearest {on} outfield player was {near} it "
                                                  f"when it was struck towards goal.",
                                     f"Nobody appears to have closed the ball down: the nearest {on} outfield player was {near} "
                                     f"it when it was struck towards goal."), st['t'], 'tracking', 'estimated', det))
        if _num(st.get('keeperOffLineM')) and st['keeperOffLineM'] >= KEEPER_OFF_M:
            off = keeper_words(st['keeperOffLineM'])
            conceded.append((vc.soft('estimated', f"The goalkeeper was {off} when the ball was struck towards goal.",
                                     f"The goalkeeper appears to have been {off} when the ball was struck towards goal."),
                             st['t'], 'tracking', 'estimated',
                             f"Keeper about {st['keeperOffLineM']:.0f} m off the goal line when the ball was struck."))
        last = f.get('lastOnBall')
        if last and _num(last.get('nearestDefenderM')) and last['nearestDefenderM'] >= UNMARKED_M:
            near = vc.near(last['nearestDefenderM'])
            r = self._ref(names, last.get('id'), last.get('label'), last['t'])
            det = (f"Nearest defender {last['nearestDefenderM']:.0f} m from the last {tn} player seen on the ball before the "
                   f"goal (possession estimate).")
            if informative(r):
                who = mentions(names, self.data, last['t'])(r)
                line = vc.soft('estimated', f"{vc.cap(who)} had space when PitchIQ last saw them on the ball before the goal: the "
                                            f"nearest defender was {near} them.",
                               f"{vc.cap(who)} appears to have had space when PitchIQ last saw them on the ball before the goal: "
                               f"the nearest defender was {near} them.")
                obj = f"{who}, the last {tn} player PitchIQ saw on the ball before the goal"
            else:
                line = vc.soft('estimated', f"The last {tn} player PitchIQ saw on the ball before the goal had space: the nearest "
                                            f"defender was {near} them.",
                               f"The last {tn} player PitchIQ saw on the ball before the goal appears to have had space: the "
                               f"nearest defender was {near} them.")
                obj = f"the last {tn} player PitchIQ saw on the ball before the goal"
            scored.append((line, last['t'], 'tracking', 'estimated', det))
            conceded.append((vc.soft('estimated', f"Nobody was close to {obj}: the nearest defender was {near} them.",
                                     f"Nobody appears to have been close to {obj}: the nearest defender was {near} them."),
                             last['t'], 'tracking', 'estimated', det))
        g0, g5 = f.get('goalSideStart'), f.get('goalSideLater')
        if (g0 and g0['goalSide'] <= FEW_GOAL_SIDE and g0['outfield'] >= GOAL_SIDE_SEEN and g0.get('ballFromGoalM', 0) >= GOAL_SIDE_FROM_M
                and self.kind != 'set_piece'):
            n = g0['goalSide']
            lead = (f'No {on} outfield player was' if n == 0 else f'Only one {on} outfield player was' if n == 1 else
                    f'Only {vc.count(n)} {on} outfield players were')
            far = f"in {tn}'s half" if g0['ballFromGoalM'] >= L/2 else 'well away from goal'
            tail, tail_d = '', ''
            if g5 and g5['outfield'] >= GOAL_SIDE_SEEN:
                k5 = g5['goalSide']
                tail = f"; {secs(RECOVER_S)} later there {'was' if k5 == 1 else 'were'} {'none' if k5 == 0 else vc.count(k5)}"
                tail_d = f"; {k5} of {g5['outfield']} {RECOVER_S:.0f} s later"
            conceded.append((f"{lead} between the ball and goal when the attack began, with the ball still {far}{tail}.", g0['t'],
                             'tracking', 'measured',
                             f"{n} of the {g0['outfield']} outfield players in view goal-side when the attack began, the ball "
                             f"{g0['ballFromGoalM']:.0f} m from goal{tail_d}."))
        p = f.get('pressureM')
        if p and p['median'] >= NO_PRESSURE_M:
            conceded.append((f"Little pressure on the ball: through the build-up the nearest {on} player was usually "
                             f"{vc.near(p['median'])} it, not close enough to challenge.", start_t, 'tracking', 'measured',
                             f"Nearest {on} player {p['median']:.0f} m from the ball on a typical moment of the build-up."))
        for group, items, team in ((f.get('goodEpisodes'), scored, tn), (f.get('wrongEpisodes'), conceded, on)):
            for e in group or []:
                r = ref(names, self.data, int(e['pid']), e['t']) if e['pid'] is not None else None
                sure = e.get('interpretation') or 'plausible'
                line = episode_words(e['kind'], mentions(names, self.data, e['t'])(r) if r is not None else None, team,
                                     clock(e['t']), sure)
                if line:
                    items.append((line, e['t'], 'key moment', sure,
                                  f"Key moment at {clock(e['t'])}: {EPISODE_WORDS.get(e['kind'], e['kind'])} ({sure} reading)."))
        return self._words(scored), self._words(conceded)

    @staticmethod
    def _words(items):
        """[{'text', 't', 'source', 'sure', 'detail'}] of (text, t, source, sure[, detail]) tuples."""
        return [{'text': x[0], 't': round(float(x[1]), 2) if _num(x[1]) else None, 'source': x[2], 'sure': x[3],
                 'detail': x[4] if len(x) > 4 else ''} for x in items]

    def record(self, names, clock, band='intermediate', level=None):
        out = self._record(names, clock, band, level)
        if self._from_restart(out.get('review')) or self._from_win(out.get('review')):
            out = self._record(names, clock, band, level)
        return out

    def _from_win(self, rv):
        """The goal review saw on the frames the scoring team win the ball that started the attack (goal_review
        'wonCreation'), WIN_LATER_S or more after a start that saw no win: only the conceding team losing control, or the
        scoring team on the ball (amateur 16:41: 'about 35 seconds after Team A lost control at 16:05; how Team B won it is
        not clear'; on the frames, a tackle at the halfway line at 16:33 and a 45 m run with the ball). The attack starts at
        that win, its gain the frames' and the counter checked again; True when it changed (record() is then made again)."""
        won = (rv or {}).get('wonCreation') or {}
        if (self.team is None or self.kind not in ('open_play', 'counter_attack', 'high_turnover') or self.start is None
                or self.start_kind not in ('loss', 'possession', 'sustained') or won.get('team') != self.team
                or not _num(won.get('t'))):
            return False
        t = float(won['t'])
        if not self.start+WIN_LATER_S <= t < self.t_in:
            return False
        d = self.data

        def label(pid):
            return d.people[d.index_of[pid]].get('display') if pid in d.index_of else None
        self.gain = {'lostAt': t, 'wonAt': t, 'lostBy': won.get('from'), 'lostByLabel': label(won.get('from')),
                     'wonBy': won.get('by'), 'wonByLabel': label(won.get('by')), 'confidence': 'frames', 'implied': False}
        self.kind, self.start, self.start_kind, self.counter, self.extended = 'open_play', t, 'turnover', None, False
        self.interruptions = []
        self.facts, self.notes = {}, []
        self._measure(self.eps_all, self.rec2)
        self._counter(self.rec2)
        return True

    def _from_restart(self, rv):
        """The goal review read on the frames that this goal's attack began with the scoring team's own restart, a corner
        or a free kick (the ball still at its spot, then played) or a throw-in (the ball in the thrower's hands), where
        the match state saw no stop and the goal was told as open play or a counter from a ball won (PSG v Bayern 32:34:
        players walking into the box for a corner were read as play, and the card said 'open play' and 'won the ball'
        20 s before; 85:49, a free kick; 76:58, a throw-in read as Bayern losing the ball, the card said 'counter-attack'):
        the attack starts at that restart (a set piece when the goal came within SET_PIECE_S of it, as in _locate), its
        gain and counter dropped and its build-up measured again from it. True when it changed (record() is then made
        again, the breakdown and the review with it)."""
        made = (rv or {}).get('restartCreation') or {}
        unknown = (self.start_kind == 'restart' and (self.restart or {}).get('type') == 'UNKNOWN_RESTART'
                   and _num(made.get('t')) and abs(float(made['t'])-float(self.restart['t'])) <= RESTART_NEAR_S)
        if (self.team is None or self.kind not in ('open_play', 'counter_attack', 'high_turnover', 'direct_set_piece')
                or (self.kind == 'direct_set_piece' and not unknown)
                or (self.start_kind == 'restart' and not unknown)
                or made.get('team') != self.team or made.get('how') not in ('set_piece', 'throw_in') or not _num(made.get('t'))):
            return False
        t = float(made['t'])
        if not t < self.t_in:
            return False
        rtype = 'THROW_IN' if made['how'] == 'throw_in' else 'CORNER_KICK' if made.get('corner') else 'FREE_KICK'
        self.kind = 'set_piece' if self.t_in-t <= SET_PIECE_S else 'open_play'
        self.restart = {'t': round(t, 2), 'type': rtype, 'team': self.team, 'how': 'frames'}
        self.start, self.start_kind, self.gain, self.counter, self.extended = t, 'restart', None, None, False
        self.foul = None                   # a direct set piece of an unknown restart's foul: not the frames' restart's
        self.interruptions = []
        self.facts, self.notes = {}, []
        self._measure(self.eps_all, self.rec2)
        return True

    def _record(self, names, clock, band='intermediate', level=None):
        scored, conceded = self.text(names, clock)
        lead = max(float(self.data.t[0]), (self.start if self.start is not None else self.t)-3.0)
        out = {'id': f"goal-{self.t:.1f}", 't': round(self.t, 2), 'tEstimated': round(self.t_in, 2), 'team': self.team,
               'conceding': self.conceding, 'confidence': self.event.get('confidence'),
               'timeUncertain': bool(self.event.get('timeUncertain')), 'status': self.event.get('status') or 'detected',
               'kind': self.kind, 'start': None if self.start is None else round(self.start, 2), 'startKind': self.start_kind,
               'extended': self.extended, 'counter': _plain(self.counter) if self.counter else None,
               'restart': self.restart, 'watch': {'t0': round(lead, 2), 't1': round(max(self.t, self.t_in)+2.0, 2)},
               'quality': self.quality, 'facts': _plain(self.facts), 'scored': scored, 'conceded': conceded, 'notes': self.notes}
        if self.team is not None:
            from . import goal_review, goal_story
            story = goal_story.Story(self)
            out['breakdown'] = _plain(story.record(names, clock, band))
            if out['breakdown'].get('watch'):
                out['watch'] = out['breakdown']['watch']
            try:
                # Goal Analysis 2.0: the classified key moments, the replay and both teams' conclusions (goal_review.py)
                out['review'] = _plain(goal_review.review(self, story, names, clock, band, level))
            except Exception as error:   # noqa: BLE001 - the breakdown stands; the review says what failed
                out['review'] = {'version': goal_review.VERSION, 'state': 'error', 'error': f'The goal review could not be built: {error}'}
        return out


def _plain(x):
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items() if k != 'pid'}
    if isinstance(x, list):
        return [_plain(v) for v in x]
    if isinstance(x, (np.floating, np.integer)):
        return x.item()
    if isinstance(x, np.bool_):
        return bool(x)
    return x


def goal_events(state):
    """The match state's GOAL events the coach has not removed, in time order."""
    return sorted((e for e in (state or {}).get('events') or [] if e.get('type') == 'GOAL' and e.get('status') != 'removed'),
                  key=lambda e: float(e['t']))


def signature(state):
    """What the goal analysis depends on of the match state (the report's cache key)."""
    return [(round(float(e['t']), 2), e.get('team'), e.get('status'), bool(e.get('timeUncertain'))) for e in goal_events(state)]


def analyse(data, engine, eps_all, state, rec2):
    """Every goal of the match state analysed: [Goal]."""
    timeline, events = (state or {}).get('timeline') or [], (state or {}).get('events') or []
    goals = goal_events(state)
    if goals:
        timeline = quiet_timeline(data, timeline)
    return [Goal(data, engine, eps_all, rec2, e, timeline, events) for e in goals]


def for_team(goals, team, names, clock, band='intermediate', level=None):
    """The report's goals section for one team: the goals it scored (what it did well) and conceded (what went wrong),
    each with its breakdown (goal_story.py) read for the coaching band."""
    scored, conceded = [], []
    for g in goals:
        r = g.record(names, clock, band, level)
        if g.team == team:
            scored.append({k: v for k, v in r.items() if k != 'conceded'} | {'findings': r['scored']})
        elif g.conceding == team:
            conceded.append({k: v for k, v in r.items() if k != 'scored'} | {'findings': r['conceded']})
    return {'scored': scored, 'conceded': conceded,
            'note': ("Goals come from the match state (a kick-off after a goal, law 10). The build-up is measured from the "
                     "tracking at five samples a second; who had the ball is PitchIQ\u2019s possession estimate. There is no ball "
                     "height and no pass event, so no pass, scorer or assist is named: the player said to be nearest the "
                     "ball when it was struck is only the tracked player nearest it, not a confirmed scorer.")}
