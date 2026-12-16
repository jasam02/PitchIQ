"""Goal Analysis 2.0, the goal review: the 15-20 seconds before a goal, the ball actions in them, each important action
classified as a technical or tactical error or success, the two to four key moments a coach would pause the video on,
what to draw at each, and a short conclusion for both teams. Deterministic: every sentence is built from a measured
fact of the tracking, the possession estimate or the match state; no language model is asked anything.

THE WINDOW. WINDOW_S (20 s, a setting between 15 and 20) before the end of the goal's play (the strike for open play,
the foul for a penalty, the GOAL event's time when no strike was placed) to AFTER_S after the ball crossed the line;
source-video seconds throughout (the assembled match's clock, the one the page plays, so segments, overlaps and the
halftime are already in it). The match state's rows (fullmatch/gamestate.py) label it: halftime, footage that is not
the match (a replay) and the stoppage of an earlier goal are trimmed off its start; any other stoppage the state is
sure of is kept and labelled 'ball out of play' (its actions are not read); a POSSIBLE_STOPPAGE (the state was unsure)
is kept, read and labelled. The goal-producing sequence is the breakdown's (goal_story.py: from the turnover or the
restart that started the attack); the window before it is context. A penalty has two parts: the play that won it and
the kick.

THE ACTIONS (goal_actions.py): passes, back-passes, line-breaking passes, through balls, balls played in from wide,
interceptions, recoveries, duels, carries, clearances and the shot, each with how sure it is; only medium or better
make a key moment. Read only on the window's live play.

THE CLASSIFICATION (CATEGORIES), one per candidate moment, from the measured facts only:
    TECHNICAL_EXECUTION_ERROR    a player in a position to make the action did not execute it: reached the loose ball
                                 and neither kept nor cleared it; a pass heading for a team-mate taken short of him with
                                 the ball slow when it was taken (it had lost its pace); a pass that ran past him (the
                                 tracked ball within OVERHIT_NEAR_M of him, never at his feet) and was taken OVERHIT_M
                                 or more beyond him; the ball running away from him after he received it (tracked
                                 throughout, nobody else at it)
    TACTICAL_DECISION_ERROR      a pass into a covered lane (the interceptor stood within 2.5 m of the line to the
                                 team-mate at the release) while other open options existed and he was not under close
                                 pressure; a defender stepping out and leaving space (key moment 'stepped_out_open')
    TACTICAL_ORGANIZATION_ERROR  coordination between players: caught too far forward (nobody goal-side when the ball was
                                 lost), few players behind the ball, the cover bypassed, a run not tracked, the shooter
                                 not closed down, pressing without cover (key moments)
    SUCCESSFUL_TECHNICAL_ACTION  won a loose ball or a duel, recovered the ball, carried it forward, a finish from space,
                                 an interception, a ball played into the box from wide
    SUCCESSFUL_TACTICAL_ACTION   a line-breaking pass or a through ball (the ball seen going past the opponents to the
                                 receiver), a run beyond the last line, a penalty won
    MIXED                        a decision error and an execution error of the same action (both rules hold), or a
                                 technical and a tactical error of the same player within DISTINCT_S: both explained
    UNDETERMINED                 the ball changed teams but the action is not visible (no ball between the players, or
                                 the evidence fits more than one reading): 'possession changed, execution or decision
                                 uncertain'; a penalty's foul (the contact is not visible)
Every candidate keeps its observed facts, the supported interpretation, a possible alternative and the outcome apart.

CAUSALITY: each candidate is a CAUSE CANDIDATE (how the sequence started: the ball lost or won), a CONTRIBUTING FACTOR
(what let it develop), the DECISIVE ACTION (what opened the way to goal) or the FINAL OUTCOME (the finish). Up to three
factors: primary (the best cause candidate, else the decisive action; it need not be a mistake), secondary (the
decisive action), final (the finish).

THE KEY MOMENTS: candidates of both sides at the same event (a loose ball lost and won, a pass intercepted, a cover
beaten by a run) are one moment with two readings; a technical and a tactical error of one player close together are one
MIXED moment. Score = role x evidence confidence x visibility (the people placed, the frame calibrated, the ball seen) x
usefulness (an undetermined reading counts less) x influence. The best cause and the best decisive action come first,
then the rest by score, never within DISTINCT_S of a chosen one nor the same kind of point twice, KEY_MAX at most, none
under MIN_SCORE: fewer when the evidence supports fewer. Team-wide facts with no single moment (a quick transition, the
width, little pressure) go to the summaries, never a pause. The finish is a pause only when something about it was
measured (space to strike, nobody closing the shooter); a penalty kick never is.

THE REPLAY: the window's parts (a penalty's two), each key moment's pause time (the sample shown, a real frame), its
lead-in, and the auto-pause default; the page's moment player plays it on the shared clock (index.html, coaching.js).

CORRECTIONS (coach review): kept apart in assembly/coaching/goal_reviews.json (confirm, mark incorrect, reclassify,
retime, correct the players, remove, add, edit the text, approve), merged into the review when it is served
(with_corrections), never written into the generated review, so a regenerated report keeps them.

WHAT IS NOT CLAIMED: no pass weight, foot contact, body orientation, first-touch quality or intent is measured; a pass
is never named as an assist; the player who struck the ball is the tracked player nearest it, by label. The data model's
fields follow the spec's names in camelCase (goal_id -> goalId, key_moments -> keyMoments, ...).
"""
import json
import math
import os
import re
import threading
import time
from pathlib import Path

import numpy as np

from . import goal_actions as ga
from . import goal_sequence as gq
from . import overlay as ov
from .detectors import common as cm

VERSION = '3'               # 3: Goal Analysis V4, attacking movement (attack_moves.py); 2: V3, the whole sequence
                            # (goal_sequence.py); '1' was the action layer alone
WINDOW_S = 20.0
WINDOW_RANGE = (15.0, 20.0)
AFTER_S = 1.5
KICK_LEAD_S = 3.0
KEY_MAX = 4
BALL_IN_AFTER_S = 1.0      # the ball in the goal this long after a strike read on the frames (goal_sequence.goal_timing)
DISTINCT_S = 1.5
PAIR_S = 1.2               # the two sides of one event are this close in time
PAIR_LONG_S = 2.5          # ... or this close for a known pair (a loose ball touched, then won)
CAUSE_AROUND_S = 2.0       # an action this close to the sequence's start is its cause candidate
WON_VETO_S = 5.0              # a ball won by the conceding team this soon before the goal is not listed: the goal says the
                              # win did not stand (audit CVP-04)
MIN_SCORE = .3
FINISH_SCORE = .2          # the finish or a scoring-team positive is added under MIN_SCORE when there is room
BREAKDOWN_S = 2.5          # two errors of one player this close are one breakdown (one moment)
SLOW_BALL = 6.0            # m/s: a ball taken this slow had lost its pace
RUN_TO_BALL = 3.0          # m/s: an interceptor moving this fast at the release was already going for it
CLOSE_PRESSURE_M = 3.0     # a passer with an opponent this close had little time: no decision is judged
MISCONTROL_SEEN = .6
OVERHIT_M, OVERHIT_NEAR_M = 5.0, 4.0
CONTEST_M = 2.0            # an opponent this close at a loose-ball contact made it a 50/50 ...
CONTEST_AFTER_S = .8       # ... or within this long after it (the challenge arriving)
NAME_BALL_M = 2.5          # a penalty's player is named only with the tracked ball this close to him when play stopped
CROWDED_BOX = 5            # this many defenders in their own penalty area: no 'cover broke down' there
PRESS_KINDS = ('press_no_cover', 'press_and_cover', 'double_press_free')
PRESS_CLOSE_M = 1.0        # a presser got this much closer to the tracked ball over the last second ...
RETREAT_M = 1.0            # ... and did not move this far towards his own goal (backing off is delaying, not pressing)
EXPOSED_HALF_M = 10.0      # the drawn exposed space behind the ball: this far either side of it

CATEGORIES = {
    'TECHNICAL_EXECUTION_ERROR': {'label': 'Technical error', 'title': 'Technical execution error', 'polarity': 'negative', 'tone': 'error'},
    'TACTICAL_DECISION_ERROR': {'label': 'Decision to review', 'title': 'Tactical decision error', 'polarity': 'negative', 'tone': 'error'},
    'TACTICAL_ORGANIZATION_ERROR': {'label': 'Tactical error', 'title': 'Tactical organisation error', 'polarity': 'negative', 'tone': 'caution'},
    'SUCCESSFUL_TECHNICAL_ACTION': {'label': 'Good technical action', 'title': 'Successful technical action', 'polarity': 'positive', 'tone': 'good'},
    'SUCCESSFUL_TACTICAL_ACTION': {'label': 'Good tactical action', 'title': 'Successful tactical action', 'polarity': 'positive', 'tone': 'good'},
    'MIXED': {'label': 'Technical and tactical', 'title': 'Mixed technical and tactical', 'polarity': 'negative', 'tone': 'error'},
    'UNDETERMINED': {'label': 'Not enough evidence', 'title': 'Undetermined / insufficient evidence', 'polarity': 'neutral', 'tone': 'neutral'},
}
TECHNICAL = ('TECHNICAL_EXECUTION_ERROR', 'SUCCESSFUL_TECHNICAL_ACTION')
TACTICAL = ('TACTICAL_DECISION_ERROR', 'TACTICAL_ORGANIZATION_ERROR', 'SUCCESSFUL_TACTICAL_ACTION')
ROLES = {'cause': 'Cause candidate', 'contributing': 'Contributing factor', 'decisive': 'Decisive action', 'outcome': 'Final outcome'}
ROLE_W = {'cause': 1.0, 'decisive': .95, 'contributing': .75, 'outcome': .65}
CONF_W = {'high': 1.0, 'medium': .8, 'low': .45}
SURE_CONF = {'measured': 'high', 'clear': 'high', 'fairly sure': 'medium', 'estimated': 'medium', 'plausible': 'medium',
             'uncertain': 'low'}

# goal_story's candidates: (classification, role, short title, a pause of its own)
STORY = {
    'loose_ball_lost': ('TECHNICAL_EXECUTION_ERROR', 'cause', 'Loose ball not won', True),
    'won_loose_ball': ('SUCCESSFUL_TECHNICAL_ACTION', 'cause', 'Won the loose ball', True),
    'caught_high': ('TACTICAL_ORGANIZATION_ERROR', 'contributing', 'Caught too far forward', True),
    'rest_defence': ('TACTICAL_ORGANIZATION_ERROR', 'contributing', 'Few players behind the ball', True),
    'slow_recovery': ('TACTICAL_ORGANIZATION_ERROR', 'contributing', 'Recovery runs too late', False),
    'cover_beaten': ('TACTICAL_ORGANIZATION_ERROR', 'decisive', 'Cover broke down', True),
    'untracked_run': ('TACTICAL_ORGANIZATION_ERROR', 'decisive', 'Run not tracked', True),
    'no_pressure': ('TACTICAL_ORGANIZATION_ERROR', 'contributing', 'Little pressure on the ball', False),
    'strike_not_closed': ('TACTICAL_ORGANIZATION_ERROR', 'outcome', 'Shot not closed down', True),
    'outnumbered': ('TACTICAL_ORGANIZATION_ERROR', 'contributing', 'Outnumbered near the ball', False),
    'penalty_conceded': ('UNDETERMINED', 'decisive', 'Penalty conceded', True),
    'quick_transition': ('SUCCESSFUL_TACTICAL_ACTION', 'contributing', 'Quick transition', False),
    'direct_progression': ('SUCCESSFUL_TACTICAL_ACTION', 'contributing', 'Direct progression', False),
    'run_beyond': ('SUCCESSFUL_TACTICAL_ACTION', 'decisive', 'Run beyond the line', True),
    'carry': ('SUCCESSFUL_TECHNICAL_ACTION', 'contributing', 'Ball carried forward', True),
    'numbers': ('SUCCESSFUL_TACTICAL_ACTION', 'contributing', 'Numbers around the ball', False),
    'support_options': ('SUCCESSFUL_TACTICAL_ACTION', 'contributing', 'Support around the ball', False),
    'sustained': ('SUCCESSFUL_TACTICAL_ACTION', 'contributing', 'Patient possession', False),
    'width': ('SUCCESSFUL_TACTICAL_ACTION', 'contributing', 'Width in the attack', False),
    'space_strike': ('SUCCESSFUL_TECHNICAL_ACTION', 'outcome', 'Finish from space', True),
    'penalty_won': ('SUCCESSFUL_TACTICAL_ACTION', 'decisive', 'Penalty won', True),
}
# the key-moments episodes a breakdown keeps (goals.EPISODE_WORDS): their classification
EPISODE_CATEGORY = {'press_no_cover': 'TACTICAL_ORGANIZATION_ERROR', 'double_press_free': 'TACTICAL_ORGANIZATION_ERROR',
                    'gap_attacker': 'TACTICAL_ORGANIZATION_ERROR', 'exposed_channel': 'TACTICAL_ORGANIZATION_ERROR',
                    'dropped_off': 'TACTICAL_ORGANIZATION_ERROR', 'carrier_isolated': 'TACTICAL_ORGANIZATION_ERROR',
                    'stepped_out_open': 'TACTICAL_DECISION_ERROR', 'unseen_channel': 'UNDETERMINED',
                    'run_in_behind': 'SUCCESSFUL_TACTICAL_ACTION', 'created_separation': 'SUCCESSFUL_TACTICAL_ACTION',
                    'offered_support': 'SUCCESSFUL_TACTICAL_ACTION', 'free_between_lines': 'SUCCESSFUL_TACTICAL_ACTION',
                    'press_and_cover': 'SUCCESSFUL_TACTICAL_ACTION', 'stepped_up_together': 'SUCCESSFUL_TACTICAL_ACTION',
                    'stepped_out_covered': 'SUCCESSFUL_TACTICAL_ACTION', 'rotated_to_cover': 'SUCCESSFUL_TACTICAL_ACTION',
                    'covered_advance': 'SUCCESSFUL_TACTICAL_ACTION', 'recovery_run': 'SUCCESSFUL_TACTICAL_ACTION'}
INFLUENCE = {'through_ball': .85, 'line_break': .75, 'interception': .85, 'recovery': .7, 'duel': .7, 'played_in': .65,
             'possession_lost': .6}
# the coaching pointers of the action-layer kinds, per band (goal_story.POINTERS has the breakdown's)
POINTERS = {
    'line_break': {'development': 'Look forward first: pass into the space behind the defenders.',
                   'intermediate': 'Look for the pass between the lines as a team-mate moves into the gap.',
                   'advanced': 'Time the line-breaking pass with the movement: play it as the lane opens.'},
    'through_ball': {'development': 'Pass into the space in front of the runner.',
                     'intermediate': 'Play the ball into the runner\u2019s path, not to their feet, as they go beyond the last defender.',
                     'advanced': 'Through-ball timing: release as the runner starts, weighted into the space behind the line.'},
    'played_in': {'development': 'Get the ball into the box when team-mates arrive.',
                  'intermediate': 'Deliver into the box early when runners are arriving.',
                  'advanced': 'Deliver from wide into the zones runners attack (near post, penalty spot, back post).'},
    'won_ball': {'development': 'Keep chasing: win the ball back!',
                 'intermediate': 'Press the loose ball and attack straight after winning it.',
                 'advanced': 'Counter-press: win it back near where it was lost and attack the space at once.'},
    'interception': {'development': 'Watch the passer: step in front of your opponent to win the ball.',
                     'intermediate': 'Read the pass early and step in front of the receiver.',
                     'advanced': 'Anticipate from the passer\u2019s cues and intercept on the front side of the receiver.'},
    'execution': {'development': 'Pass firmly to your team-mate\u2019s feet.',
                  'intermediate': 'Practise the weight and accuracy of passes when an opponent is closing.',
                  'advanced': 'Weight and disguise under pressure: the pass must beat the opponent\u2019s closing speed.'},
    # a pass that ran past its target: the weight and the first touch, never 'pass firmly' beside 'a softer pass' (COA-13)
    'execution_soft': {'development': 'Pass so your team-mate can stop the ball, and cushion your first touch.',
                       'intermediate': 'Weight the pass for the receiver, and cushion the first touch so the ball stays close.',
                       'advanced': 'Pace and first touch together: a pass the receiver can kill under pressure, and a touch that does.'},
    'decision': {'development': 'Look before you pass: is someone in the way?',
                 'intermediate': 'Before passing, check where the opponents are and pick the open team-mate.',
                 'advanced': 'Scan before receiving: avoid the lane an opponent covers when a safer option is open.'},
    'control': {'development': 'Keep the ball close when you receive it.',
                'intermediate': 'First touch away from pressure, into space you can use.',
                'advanced': 'Receive on the back foot, oriented away from pressure; protect the ball with the body.'},
    'lost_unseen': {'development': 'Watch the video together: how was the ball lost?',
                    'intermediate': 'Review on video how the ball was lost here: the tracking cannot see the action.',
                    'advanced': 'Review the loss on video (body shape, the choice, the touch): the tracking cannot tell them apart.'},
}
CORRECTIONS_FILE = 'goal_reviews.json'
CORRECTION_ACTIONS = ('confirm', 'incorrect', 'reclassify', 'retime', 'players', 'remove', 'add', 'text', 'approve', 'reset')
_LOCK = threading.Lock()


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def clamp_window(seconds):
    """The pre-goal window in seconds, within WINDOW_RANGE (WINDOW_S when not a number)."""
    return float(min(WINDOW_RANGE[1], max(WINDOW_RANGE[0], float(seconds)))) if _num(seconds) else WINDOW_S


UNNAMED = re.compile(r'^(?:[ABU]-P[0-9]+|[AB]-[?].*)$')   # an internal person id or an anonymous track's key


def _readable_label(label):
    """A player label as a coach may read it: an internal id ('B-P169') or an anonymous key ('A-?s19t489') is 'an
    unidentified Team B player' (audit UIX-03)."""
    lab = str(label or '')
    if UNNAMED.match(lab):
        return f"an unidentified Team {lab[0]} player" if lab[0] in 'AB' else 'an unidentified player'
    return lab


def _identity_words(x):
    lab = _readable_label(x.get('label'))
    return lab if lab.startswith('an unidentified') else f"{lab} {x.get('identity')}"


class Review:
    """The review of one goals.Goal from its breakdown (a goal_story.Story); see the module doc."""

    def __init__(self, goal, story, names, clock, band='intermediate', level=None, window_s=WINDOW_S):
        self.g, self.st = goal, story
        self.d, self.e = goal.data, goal.engine
        self.names, self.clock, self.band, self.level = names, clock, band, level
        self.window_s = clamp_window(window_s)
        self.team, self.opp = goal.team, goal.conceding
        self.notes = []
        self.cands = []
        self.actions = None
        self.parts, self.window, self.stoppages = [], None, []
        self.seq = None
        self.v3, self.v3_error, self.strike_v3 = None, None, None
        if self.team is None:
            return
        self._window()
        self._sequence()                 # Goal Analysis V3 (goal_sequence.py): the whole sequence, judged node by node
        if self.v3 is None:              # no views of the match (or it failed): the action layer, as in version 1
            self._read_actions()
            self._from_story()
            self._from_actions()
            self._lost_unseen()
            self._finish()

    # ------------------------------------------------------------ the window
    def _end_of_play(self):
        g = self.g
        if g.kind == 'penalty' and g.foul and _num(g.foul.get('t')):
            return float(g.foul['t']), 'foul'
        if self.strike_v3 is not None:
            return float(self.strike_v3), 'strike'
        if g.t_strike is not None:
            return float(g.t_strike), 'strike'
        return float(g.t_in), 'goal'

    def _window(self):
        g, d = self.g, self.d
        self.stoppages = []
        end, end_kind = self._end_of_play()
        t_first = float(d.t[0])
        start = max(t_first, end-self.window_s)
        seq = (self.st.attack or {})
        seq_t0 = float(seq['t0']) if _num(seq.get('t0')) else None
        trimmed = None
        rows = []
        for r in self.g.timeline or []:
            if not (_num(r.get('t0')) and _num(r.get('t1'))) or r['t1'] <= start or r['t0'] >= end:
                continue
            rows.append(r)
        for r in rows:
            st = r.get('state')
            why = str(r.get('why') or '')
            unrelated = st in ('HALFTIME', 'HYDRATION_BREAK', 'NON_MATCH_FOOTAGE') or (st == 'OUT_OF_PLAY' and 'goal' in why)
            if unrelated and r['t1'] < end and (seq_t0 is None or r['t1'] <= seq_t0+.5) and r['t1'] > start:
                start = float(r['t1'])
                trimmed = {'at': round(start, 2), 'state': st, 'why': why or st.lower()}
        if g.kind == 'penalty':
            ball_in = float(g.t_in)
            kick = float(self.st.finish['kick']) if self.st.finish and _num(self.st.finish.get('kick')) else ball_in
            end_all = ball_in+AFTER_S
            self.window = {'t0': round(start, 2), 't1': round(end+AFTER_S, 2), 'end': round(end, 2), 'endKind': end_kind,
                           'kick': {'t0': round(max(end+AFTER_S, kick-KICK_LEAD_S), 2), 't1': round(end_all, 2), 'kick': round(kick, 2)}}
        else:
            self.window = {'t0': round(start, 2), 't1': round(self.ball_in()+AFTER_S, 2), 'end': round(end, 2), 'endKind': end_kind,
                           'kick': None}
        self.window['seconds'] = round(self.window['end']-self.window['t0'], 1)
        self.window['trimmed'] = trimmed
        # stoppages and the state's doubts inside the window: labelled
        dead = np.zeros(d.samples, bool)
        for r in rows:
            st = r.get('state')
            a, b = max(float(r['t0']), start), min(float(r['t1']), end)
            if b <= a:
                continue
            if st in ('OUT_OF_PLAY', 'RESTART_PREPARATION', 'HALFTIME', 'HYDRATION_BREAK', 'NON_MATCH_FOOTAGE') or r.get('quiet'):
                # a quiet spell of a possible stoppage (goals.quiet_timeline: players standing) is a dead ball too
                self.stoppages.append({'t0': round(a, 2), 't1': round(b, 2), 'kind': 'stoppage', 'state': st,
                                       'confidence': r.get('confidence'), 'why': r.get('why') or ''}
                                      | ({'quiet': True} if r.get('quiet') else {}))
                dead[(d.t >= a-1e-6) & (d.t <= b+1e-6)] = True
            elif st in ('POSSIBLE_STOPPAGE', 'UNKNOWN'):
                self.stoppages.append({'t0': round(a, 2), 't1': round(b, 2), 'kind': 'possible', 'state': st,
                                       'confidence': r.get('confidence'), 'why': r.get('why') or ''})
        self.dead = dead
        if seq_t0 is not None:
            self.seq = {'t0': round(seq_t0, 2), 't1': round(float(seq.get('tE', end)), 2), 'kind': seq.get('kind'),
                        'inWindow': seq_t0 >= start-.05, 'startsBefore': seq_t0 < start-.05}
        self._parts()

    def _parts(self):
        w, out = self.window, []
        t0, end = w['t0'], w['end']
        cuts = sorted({t0, end} | {x for s in self.stoppages for x in (s['t0'], s['t1']) if t0 < x < end}
                      | ({self.seq['t0']} if self.seq and t0 < self.seq['t0'] < end else set()))
        for a, b in zip(cuts, cuts[1:]):
            if b-a < .05:
                continue
            mid = (a+b)/2
            stop = next((s for s in self.stoppages if s['t0'] <= mid <= s['t1']), None)
            if stop and stop['kind'] == 'stoppage':
                kind, label = 'stoppage', ('Ball out of play (players standing; the match state was unsure)' if stop.get('quiet')
                                           else 'Ball out of play (the match state)')
            elif self.seq and mid >= self.seq['t0']:
                kind, label = 'sequence', 'The attack that led to the goal' if self.g.kind != 'penalty' else 'The attack that won the penalty'
            else:
                kind, label = 'context', ('Before the attack' if not (self.seq and self.seq.get('setPiece'))
                                          else f"Before the {self.seq['setPiece']} was taken")
            if stop and stop['kind'] == 'possible':
                label += ' (the match state was unsure whether the ball was in play)'
            if out and out[-1]['kind'] == kind and out[-1]['label'] == label and abs(out[-1]['t1']-a) < .05:
                out[-1]['t1'] = round(b, 2)
            else:
                out.append({'t0': round(a, 2), 't1': round(b, 2), 'kind': kind, 'label': label})
        out.append({'t0': round(end, 2), 't1': w['t1'], 'kind': 'aftermath' if self.g.kind != 'penalty' else 'foul',
                    'label': 'The goal' if self.g.kind != 'penalty' else 'The foul'})
        if w.get('kick'):
            out.append({'t0': w['kick']['t0'], 't1': w['kick']['t1'], 'kind': 'kick', 'label': 'The penalty kick'})
        self.parts = out

    def in_sequence(self, t):
        return bool(self.seq is not None and t >= self.seq['t0']-CAUSE_AROUND_S)

    def ball_in(self):
        """When the ball went in: the goal's estimate, or BALL_IN_AFTER_S after the strike read on the frames when that
        is earlier (the estimate can sit in the celebration)."""
        t_in = float(self.g.t_in)
        if self.strike_v3 is not None:
            t_in = min(t_in, float(self.strike_v3)+BALL_IN_AFTER_S) if t_in >= self.strike_v3 else float(self.strike_v3)+BALL_IN_AFTER_S
        return t_in

    # ------------------------------------------------------------ Goal Analysis V3 (goal_sequence.py)
    def _sequence(self):
        """The sequence engine over the window: the goal's strike read again on the frames first (the window is placed
        on it), then the whole sequence reconstructed and judged. Leaves self.v3 None (the action layer is used) when
        the match has no views or the engine fails (said in the notes)."""
        folder = getattr(self.d, 'folder', None)
        if folder is None:
            return
        g = self.g
        try:
            F = gq.Frames(self.d, folder, float(g.t)-32.0, float(g.t)+2.5)
            if F.source != 'views':
                self.v3_error = 'the match has no per-frame views'
                return
            if g.kind != 'penalty':
                geo = gq.Geo(self.d, float(g.t), self.team)
                sp = gq.redirect_spells(F, gq.spells(F, gq.holders(F)), geo, self.team, float(g.t)-30.0, float(g.t)+2.0)
                st = gq.goal_timing(F, sp, geo, self.team, float(g.t)-30.0, float(g.t)+2.0, t_goal=float(g.t))
                if st is not None:
                    moved = abs(st-self.window['end']) > .3
                    self.strike_v3 = st
                    if moved:
                        self._window()
            w = self.window
            seq = gq.Sequence(self.d, folder, g, w['t0'], w['end'],
                              stoppages=[(s['t0'], s['t1']) for s in self.stoppages if s['kind'] == 'stoppage'],
                              name=self._v3_name, team_word=self._tw, frames=F, strike=self.strike_v3,
                              attack=self.st.attack, clock=self.clock, band=self.band, ref=self._v3_ref)
            seq.build()
            self.v3 = seq
            self._set_piece_start(seq)
        except Exception as error:   # noqa: BLE001 - the action layer stands in; the notes say why
            self.v3, self.v3_error = None, f'{type(error).__name__}: {error}'

    def _set_piece_start(self, seq):
        """When the goal came from the scoring team's set piece (the sequence's restart is its creation), its attack began
        at the kick: what came before it is the set-up (the match state can miss the stop before a set piece: PSG v
        Bayern 32:34, a corner taken after 36 s of players walking into the box was read as play, and the replay called
        the walk 'the attack that led to the goal')."""
        r = seq.restart
        how = (r.get('facts') or {}).get('how') if r is not None else None
        if r is None or r is not seq.creation or r.get('team') != self.team or how not in ('set_piece', 'throw_in'):
            return
        t_kick = float(r['t1'])
        if not (self.window['t0'] < t_kick < self.window['end']):
            return
        if self.seq is not None and t_kick <= self.seq['t0']+.5:
            if self.seq.get('kind') == 'restart' and abs(t_kick-self.seq['t0']) <= .5 and (self.g.restart or {}).get('how') == 'frames':
                # the breakdown already starts at this restart (goals.py took it from these frames): named so
                self.seq['kind'] = 'set_piece'
                self.seq['setPiece'] = 'throw-in' if how == 'throw_in' else 'corner' if r['facts'].get('corner') else 'set piece'
                self._parts()
            return
        if how != 'set_piece':
            return
        self.seq = {'t0': round(t_kick, 2), 't1': round(float(self.window['end']), 2), 'kind': 'set_piece',
                    'inWindow': True, 'startsBefore': False,
                    'setPiece': 'corner' if r['facts'].get('corner') else 'set piece'}
        self._parts()

    def _v3_name(self, key):
        """A person of the sequence in words (voice.py): "Team A's left back" when the positions give a confident role,
        "Team A's Player 3" for a confirmed label, "a Team A defender" / "a Team A player" otherwise; an unconfirmed
        label's number is never shown in the prose (it stays in the technical details and the player chips)."""
        if key is None:
            return 'a player'
        return self._v3_ref(key).first()

    def _v3_ref(self, key):
        """The voice.Ref of a sequence person (a MatchData index or an anonymous track key), its role around the goal."""
        if hasattr(self.names, 'ref'):
            if isinstance(key, (int, np.integer)) and 0 <= int(key) < len(self.d.people):
                return self.names.ref(int(key), float(self.g.t))
            return self.names.ref(str(key))
        from . import voice as vc
        return vc.Ref(str(key)[:1] if key is not None else None)

    # ------------------------------------------------------------ the actions
    def _read_actions(self):
        w = self.window
        strike = self.g.t_strike if self.g.kind != 'penalty' else None
        self.actions = ga.window(self.d, self.e, w['t0'], w['end']+.5, strike=strike, dead=self.dead)

    def action_records(self):
        out = []
        for e in self.actions.events:
            f = {k: v for k, v in e['facts'].items() if k not in ('openOptions',)}
            f['openOptions'] = len(e['facts'].get('openOptions') or [])
            if 'target' in f and f['target'] is not None:
                f['target'] = self._pid(f['target'])
            if 'lostBy' in f and f['lostBy'] is not None:
                f['lostBy'] = self._pid(f['lostBy'])
            if 'shooter' in f:
                f['shooter'] = self._pid(f['shooter']) if f['shooter'] is not None else None
            out.append({'type': e['type'], 't': e['t'], 'clock': self.clock(e['t']), 'team': e['team'],
                        'actor': self._pid(e['actor']), 'receiver': self._pid(e['receiver']),
                        'opponents': [self._pid(p) for p in e['opponents']], 'confidence': e['confidence'],
                        'inSequence': self.in_sequence(e['t']), 'facts': f})
        return out

    def audit(self):
        counts = {}
        for e in self.actions.events:
            counts[e['type']] = counts.get(e['type'], 0)+1
        rows = [('pass', 'pass', 'measured', 'two team-mates, the tracked ball travelling between them, nobody else at it'),
                ('back_pass', 'back_pass', 'measured', 'a pass towards the own goal (5 m or more) or to the own keeper'),
                ('through_ball', 'through_ball', 'measured', 'past two or more opponents, received beyond the last one by a running team-mate'),
                ('line_break', 'line_break', 'measured', 'a pass past two or more opponents near its path'),
                ('cross', 'played_in', 'partly', 'played into the box from wide: no ball height, so a cross and a low cut-back are not told apart'),
                ('shot', 'shot', 'partly', "the strike (the ball's last fast move towards goal); no shot type, the shooter by label"),
                ('interception', 'interception', 'measured', 'a played ball taken by an opponent; why (execution, decision, anticipation) only when the facts say'),
                ('tackle', 'duel', 'partly', 'the ball changing between two opponents within 2 m: the contact is not visible'),
                ('clearance', 'clearance', 'measured', 'from the own third, 20 m or more away at speed, to nobody of the team'),
                ('first_touch', None, 'not measured', 'needs the ball contact itself: only a ball running away after a reception is seen'),
                ('recovery', 'recovery', 'measured', 'a loose ball (nobody within 2.5 m for 0.6 s or more) taken by the other team'),
                ('goal', None, 'measured', "the match state's GOAL event (a kick-off after it)")]
        return [{'action': name, 'detected': (counts.get(key, 0) if key else (1 if name == 'goal' else None)), 'status': status,
                 'how': how} for name, key, status, how in rows]

    # ------------------------------------------------------------ helpers
    def _pid(self, i):
        return self.d.people[int(i)]['id'] if i is not None and 0 <= int(i) < len(self.d.people) else None

    def _label(self, i):
        if i is None or not (0 <= int(i) < len(self.d.people)):
            return None
        p = self.d.people[int(i)]
        return p.get('display') or p['id']

    def _who(self, i):
        return self.names.person(int(i), with_role=False) if i is not None and i >= 0 else 'a player'

    def _tw(self, team):
        """The team in running prose: 'Team A' (the kit colour is on the page's team chips)."""
        return self.names.team_name(team) if hasattr(self.names, 'team_name') else self.names.team_word(team)

    def _visibility(self, t, players):
        d = self.d
        s = d.sample_at(t)
        if not (0 <= s < d.samples):
            return .3
        placed = [1.0 if cm.where(d, s, p) else 0.0 for p in players if p is not None] or [1.0]
        lo, hi = max(0, s-3), min(d.samples-1, s+3)
        ball = bool(np.any(d.ballState[lo:hi+1] == 1))
        cal = bool(d.calibrated[s]) and float(d.calibConf[s]) >= .5
        return round((.5+.5*float(np.mean(placed)))*(1.0 if cal else .6)*(1.0 if ball else .85), 3)

    def _cand(self, **kw):
        c = {'source': 'breakdown', 'type': None, 'side': None, 't': None, 'players': [], 'related': [], 'category': None,
             'role': None, 'title': None, 'pausable': True, 'evidence': 'medium', 'interp': 'plausible', 'influence': .5,
             'observed': '', 'components': [], 'alternative': None, 'pointerKey': None, 'spec': None, 'facts': {},
             'provenance': None, 'tKey': None}
        c.update(kw)
        if c['tKey'] is None:
            c['tKey'] = c['t']
        if self._won_just_before(c):
            return c                       # not listed (WON_VETO_S)
        self.cands.append(c)
        return c

    def _won_just_before(self, c):
        """A ball 'won' by the conceding team in the WON_VETO_S before the goal went in: the goal says the win did not
        stand (BAR-RMA 40:57: 'Team B's goalkeeper won the ball', 1.5 s before Real Madrid scored; audit CVP-04)."""
        if c.get('side') != 'conceding' or c.get('t') is None:
            return False
        key = c.get('pointerKey') or (None, None)
        won = 'won' in str(c.get('type') or '') or (isinstance(key, (list, tuple)) and len(key) > 1 and key[1] in ('won_ball', 'interception'))
        try:
            gap = float(self.g.t_in)-float(c['t'])
        except (TypeError, ValueError, AttributeError):
            return False
        return won and 0.0 <= gap <= WON_VETO_S

    def _phase_of(self, t):
        for ph in self.st.phases:
            if ph['t0']-.05 <= t <= ph['t1']+.05:
                return ph['key']
        if self.st.finish and t >= self.st.finish['t0']-.05:
            return 'finish'
        return None

    # ------------------------------------------------------------ candidates from the breakdown (goal_story)
    def _from_story(self):
        st, d = self.st, self.d
        for x in st.cands:
            k = x['type']
            if k == 'organised_beaten':
                self.notes.append('organised_beaten')
                continue
            if k == 'episode':
                kind = x['params'].get('kind')
                cat = EPISODE_CATEGORY.get(kind, 'UNDETERMINED')
                role = 'decisive' if x.get('phase') == 'decisive' else 'contributing'
                title = gl_words(kind)
                pausable = True
            elif k in STORY:
                cat, role, title, pausable = STORY[k]
            else:
                continue
            if x.get('t') is None:
                continue
            side = 'scoring' if x['side'] == 'scored' else 'conceding'
            p = x['params']
            t = float(x['t'])
            players, related = list(x['players']), []
            spec = None
            team = self.team if side == 'scoring' else self.opp
            comps_k, interp_k = [], None
            if k == 'loose_ball_lost':
                contacts = p.get('contacts') or []
                last = contacts[-1] if contacts else None
                t = float(last['t']) if last else t
                players = [last['pid']] if last else []
                related = [c['pid'] for c in contacts[:-1]]+([p['winner']] if p.get('winner') is not None else [])
                spec = {'focus': [(players[0], 'review')] if players else [], 'opponents': [p['winner']] if p.get('winner') is not None else [],
                        'ballPath': d.sample_at(t-1.5), 'relations': []}
                near = None
                if players:
                    for j in range(0, int(round(CONTEST_AFTER_S/.2))+1):
                        dj = self._opponent_m(players[0], t+.2*j, self.opp)
                        if dj is not None and (near is None or dj < near):
                            near = dj
                if near is not None and near <= CONTEST_M:
                    cat, title, interp_k = 'UNDETERMINED', 'Loose ball lost in a challenge', 'uncertain'
                    related = [c['pid'] for c in contacts[:-1]]             # not the possession estimate's (late) winner
                    spec['opponents'] = []
                    comps_k = [{'kind': 'unknown', 'text': f"An opponent was within {max(1.0, near):.0f} m of him by then: a contested ball "
                                                          f"(the timing, the strength or the touch are not measured)."}]
                    won_at = self.clock(p['wonAt']) if _num(p.get('wonAt')) else None
                    p = dict(p, observedOverride=(f"Loose ball lost in a challenge: {self._who(players[0])} was within about a metre of "
                                                  f"the loose ball at {self.clock(t)} with an opponent on him, and did not win it; "
                                                  f"{self._tw(self.team)} came away with it" + (f" by {won_at} (possession estimate)." if won_at else '.')))
            elif k == 'won_loose_ball':
                t = float(p.get('wonAt') or t)
                contacts = p.get('contacts') or []
                if not contacts or t-float(contacts[-1]['t']) > PAIR_LONG_S:
                    continue                          # the win named long after the loose ball (possession v2's lag): not this event
                players = [p['winner']] if p.get('winner') is not None else []
                related = [c['pid'] for c in p.get('contacts') or []]
                spec = {'focus': [(players[0], 'strength')] if players else [], 'opponents': related[-2:],
                        'ballPath': d.sample_at(t-1.5)}
            elif k == 'caught_high':
                t = float(p.get('t', t))
                players = [p['chaser']] if p.get('chaser') is not None else []
                spec = {'focus': [(players[0], 'review')] if players else [],
                        'arrows': [(players[0], d.sample_at(float(p.get('wonAt', t))))] if players else [],
                        'channel': self._exposed(t, self.opp)}
            elif k == 'rest_defence':
                spec = {'channel': self._exposed(t, self.opp)}
            elif k == 'cover_beaten':
                if self._in_box(t, self.opp) >= CROWDED_BOX:
                    continue                          # a crowded penalty area: defenders behind the ball are not a cover broken
                beaten = list(p.get('beaten') or [])
                players, related = beaten[:1], beaten[1:3]
                spec = {'focus': [(players[0], 'review')] if players else [], 'opponents': related,
                        'ballPath': d.sample_at(t-2.0)}
            elif k == 'untracked_run':
                players = [p['pid']] if p.get('pid') is not None else players
                spec = {'focus': [(players[0], 'strength')] if players else [],
                        'arrows': [(players[0], d.sample_at(t-2.0))] if players else []}
            elif k == 'run_beyond':
                players = [p['pid']]
                if p.get('beyond') and _num(p.get('nearestM')) and p['nearestM'] < 2.5:
                    title, interp_k = 'Forward run', 'level'
                dec = next((ph for ph in st.phases if ph['key'] == 'decisive'), None)
                t_run1 = float(p.get('t1', t))
                t = float(dec['tKey']) if dec and float(p.get('t0', t)) <= dec['tKey'] <= t_run1 else (float(p.get('t0', t))+t_run1)/2
                spec = {'focus': [(p['pid'], 'strength')], 'arrows': [(p['pid'], int(p.get('s0', d.sample_at(t-2.0))))]}
            elif k == 'carry':
                if not self._carry_supported(p['pid'], t, max(1.5, float(p.get('metres') or 10)/5.0)):
                    continue                          # the carrier is the possession estimate's: the tracked ball was not with him
                spec = {'focus': [(p['pid'], 'strength')], 'arrows': [(p['pid'], d.sample_at(t))]}
                t = t+min(2.0, max(.6, .4*float(p.get('metres', 10))/6.0))      # into the carry: the run is visible
            elif k in ('space_strike', 'strike_not_closed'):
                s_t = d.sample_at(t)
                if not any(d.ballState[j] == 1 for j in (s_t, max(0, s_t-1))):
                    continue                          # the ball at the strike is a bridged path: no distance to it is claimed
                who = st.striker
                players = [who['pid']] if who and side == 'scoring' else []
                related = [who['pid']] if who and side == 'conceding' else []
                s_k = d.sample_at(t)
                near = st._nearest_opp(s_k)
                keeper = self.e.ctx[self.opp].keeper(s_k)
                opp = [near] if near is not None else []
                if keeper >= 0:
                    opp.append(int(d.pid[keeper]))
                spec = {'focus': [(who['pid'], 'strength')] if who else [], 'opponents': opp,
                        'relations': [(who['pid'], near, 'opponent', True)] if who and near is not None else [],
                        'ballPath': d.sample_at(t-1.0)}
            elif k in ('penalty_won', 'penalty_conceded'):
                who = d.index_of.get(p.get('who')) if p.get('who') else None
                if who is not None and not self._ball_near(who, t, NAME_BALL_M):
                    s_t = d.sample_at(t)
                    seen = any(d.ballState[j] == 1 for j in range(max(0, s_t-3), min(d.samples-1, s_t+3)+1))
                    why = ('the tracked ball was not at the player the possession estimate names' if seen else
                           'the ball was not tracked there')
                    who = None                        # the ball was not tracked at him when play stopped: not named
                    where = __import__('soccer.moments.goals', fromlist=['Goal']).Goal._where(p.get('ball')) if seen else ''
                    observed_k = (f"Won a penalty: the attack stopped at {self.clock(t)}{where}; who had the ball or was fouled is not "
                                  f"identified ({why})." if side == 'scoring' else
                                  f"Gave away a penalty: the attack stopped at {self.clock(t)}{where}; who had the ball or was fouled is "
                                  f"not identified ({why}). Watch the challenge on the video.")
                    p = dict(p, observedOverride=observed_k)
                comps_k = [{'kind': 'unknown', 'text': 'PitchIQ places where play stopped; the foul itself can come up to 2 s earlier, '
                                                       'and the contact is not visible in the tracking.'}]
                if side == 'scoring':
                    players = [who] if who is not None else []
                else:
                    related = [who] if who is not None else []
                spec = {'focus': [(who, 'strength')] if who is not None else [], 'ballPath': d.sample_at(t-3.0)}
            elif k == 'episode':
                players = [p['pid']] if p.get('pid') is not None else players
                if p.get('kind') in PRESS_KINDS and (not players or not self._closing(players[0], t, team)):
                    continue                          # no closing on a tracked ball: a delay, not a press (goal 4's A-10?)
                tone = 'strength' if CATEGORIES[cat]['polarity'] == 'positive' else 'review'
                spec = {'focus': [(players[0], tone)] if players else []}
            elif k in ('quick_transition', 'direct_progression', 'no_pressure', 'slow_recovery', 'numbers', 'support_options',
                       'sustained', 'width', 'outnumbered'):
                spec = None
            ev = SURE_CONF.get(x.get('sure'), 'medium')
            interp = interp_k if interp_k in ('uncertain',) else ('supported' if ev == 'high' else 'plausible')
            observed = p.get('observedOverride') or st._text(x, self.names, self.clock)
            self._cand(source='breakdown', type=k, side=side, t=t, players=[int(i) for i in players if i is not None],
                       related=[int(i) for i in related if i is not None], category=cat, role=role, title=title,
                       pausable=pausable, evidence=ev, interp=interp, components=comps_k, level=interp_k == 'level',
                       influence=float(x.get('influence') or .5), observed=observed,
                       pointerKey=('story', k if k != 'episode' else p.get('kind')), spec=spec, team=team,
                       facts={kk: vv for kk, vv in p.items() if kk not in ('contacts', 'beaten', 'g0', 'gEnd', 'observedOverride')
                              and not isinstance(vv, (list, dict))},
                       provenance={'detector': f'goal_story.{k}', 'source': x.get('source'), 'sure': x.get('sure')})

    def _opponent_m(self, pid, t, team):
        """Metres from person pid (of `team`) to the nearest opponent at t, or None."""
        d = self.d
        s = d.sample_at(t)
        q = cm.where(d, s, pid)
        if not q:
            return None
        orows, _ = self.e.ctx[team].opponents(s, outfield=False)
        return float(np.min(np.hypot(d.x[orows]-q[0], d.y[orows]-q[1]))) if len(orows) else None

    def _ball_near(self, pid, t, within, around=3):
        """Was the TRACKED ball within `within` metres of person pid on a sample within `around` samples of t?"""
        d = self.d
        s = d.sample_at(t)
        for k in range(max(0, s-around), min(d.samples-1, s+around)+1):
            if d.ballState[k] != 1:
                continue
            q = cm.where(d, k, pid)
            if q and math.hypot(q[0]-float(d.ball[k][0]), q[1]-float(d.ball[k][1])) <= within:
                return True
        return False

    def _carry_supported(self, pid, t0, seconds):
        """Was the TRACKED ball within 2.5 m of person pid on three samples or more of [t0, t0+seconds], spread over half
        of it or more (a carry is a sustained claim: one touch at its start is not it)?"""
        d = self.d
        hits = []
        for k in range(max(0, d.sample_at(t0)), min(d.samples-1, d.sample_at(t0+seconds))+1):
            if d.ballState[k] != 1:
                continue
            b = d.ball[k]
            q = cm.where(d, k, pid)
            mine = math.hypot(q[0]-float(b[0]), q[1]-float(b[1])) if q else 99.0
            if mine <= 2.5:
                hits.append(float(d.t[k]))
                continue
            r = d.rows(k)
            others = [math.hypot(float(d.x[i])-float(b[0]), float(d.y[i])-float(b[1])) for i in range(r.start, r.stop)
                      if int(d.pid[i]) != pid and d.team_of[int(d.pid[i])] > 0]
            if others and min(others) <= ga.HOLD_M:
                return False                          # somebody else had the ball during it: not one player's carry
        return len(hits) >= 3 and hits[-1]-hits[0] >= .5*seconds

    def _closing(self, pid, t, team):
        """Did person pid (of `team`) press the ball in the second before t: closer to the TRACKED ball by PRESS_CLOSE_M
        or more, or not backing off towards his own goal by RETREAT_M or more? Unknown without a tracked ball: False."""
        d = self.d
        s1 = d.sample_at(t)
        k1 = next((k for k in (s1, s1-1, s1+1) if 0 <= k < d.samples and d.ballState[k] == 1), None)
        k0 = next((k for k in (s1-5, s1-4, s1-6) if 0 <= k < d.samples and d.ballState[k] == 1), None)
        if k0 is None or k1 is None:
            return False
        q0, q1 = cm.where(d, k0, pid), cm.where(d, k1, pid)
        if not (q0 and q1):
            return False
        b0, b1 = d.ball[k0], d.ball[k1]
        closer = math.hypot(q0[0]-b0[0], q0[1]-b0[1])-math.hypot(q1[0]-b1[0], q1[1]-b1[1])
        ctx = self.e.ctx[team]
        back = float(ctx.depth(q0[0], k0))-float(ctx.depth(q1[0], k1))
        return closer >= PRESS_CLOSE_M or back < RETREAT_M

    def _ball_away(self, pid, t, beyond=3.5, around=3):
        """Did a SUPPORTED tracked ball sample (another tracked one within two samples) within `around` samples of t put
        the ball more than `beyond` metres from person pid? (An isolated detection is no evidence.)"""
        d = self.d
        s = d.sample_at(t)
        for k in range(max(0, s-around), min(d.samples-1, s+around)+1):
            if d.ballState[k] != 1 or not any(d.ballState[j] == 1 for j in range(max(0, k-2), min(d.samples-1, k+2)+1) if j != k):
                continue
            q = cm.where(d, k, pid)
            if q and math.hypot(q[0]-float(d.ball[k][0]), q[1]-float(d.ball[k][1])) > beyond:
                return True
        return False

    def _in_box(self, t, team):
        """How many of `team`'s outfield players were inside their own penalty area at t."""
        d = self.d
        s = d.sample_at(t)
        ctx = self.e.ctx[team]
        if ctx.dir[s] == 0:
            return 0
        rows, _ = ctx.players(s, outfield=True, team=team)
        if not len(rows):
            return 0
        dep = ctx.depth(d.x[rows], s)
        lat = ctx.lateral(d.y[rows], s)
        return int(np.sum((dep <= 16.5) & (np.abs(lat) <= 20.16)))

    def _exposed(self, t, team):
        """The space between the ball and the goal `team` defends at t (pitch metres): the drawn exposed space, or None."""
        d = self.d
        s = d.sample_at(t)
        b = d.ball[s]
        if not np.all(np.isfinite(b)):
            c = int(d.possCarrier[s])
            q = cm.where(d, s, c) if c >= 0 else None
            if not q:
                return None
            b = (q[0], q[1])
        ctx = self.e.ctx[team]
        if ctx.dir[s] == 0:
            return None
        gx = 0.0 if ctx.dir[s] > 0 else float(d.length)      # the goal line `team` defends
        bx, by = float(b[0]), float(b[1])
        y0, y1 = max(0.0, by-EXPOSED_HALF_M), min(float(d.width), by+EXPOSED_HALF_M)
        x_far = gx+(bx-gx)*.15                              # stop short of the goal line: the space in front of it
        return [(bx, y0), (bx, y1), (x_far, y1), (x_far, y0)]

    # ------------------------------------------------------------ candidates from the ball actions (goal_actions)
    def _from_actions(self):
        d = self.d
        for e in self.actions.events:
            if e['confidence'] not in ('high', 'medium') or not self.in_sequence(e['t']) or e['t'] > self.window['end']+.5:
                continue
            k, f = e['type'], e['facts']
            phase = self._phase_of(e['t'])
            late = e['t'] >= self.window['end']-4.0
            prov = {'detector': f'goal_actions.{k}', 'source': 'tracked ball and players', 'confidence': e['confidence']}
            if k in ('through_ball', 'line_break') and e['team'] == self.team:
                a, r = e['actor'], e['receiver']
                n = int(f.get('bypassed') or len(e['opponents']))
                seen = float(f.get('ballSeen') or 0)
                if seen < .5:
                    continue                          # not seen enough of its way to say it went past the line (a deflection?)
                through = k == 'through_ball' and seen >= .5
                kind = 'through_ball' if through else 'line_break'
                title = 'Through ball' if through else 'Pass between the lines'
                observed = (f"{self._who(a)} passed to {self._who(r)} past {n} {self._tw(self.opp)} players near the ball's path"
                            + (", into his run beyond the last outfield defender" if through else '')
                            + f" ({f.get('metres', 0):.0f} m; the ball seen on {round(100*seen)}% of its way).")
                comps = [{'kind': 'tactical', 'text': f"The pass went past {n} opponents to a team-mate further forward."},
                         {'kind': 'technical', 'text': 'It reached him: the ball was tracked arriving at the receiver.'}]
                spec = {'focus': [(a, 'strength'), (r, 'strength')], 'opponents': e['opponents'][:3],
                        'relations': [(a, r, 'support', True)], 'arrows': [(r, d.sample_at(e['t']-2.0))]}
                self._cand(source='actions', type=kind, side='scoring', team=self.team, t=e['t'], players=[a, r],
                           related=list(e['opponents'][:3]), category='SUCCESSFUL_TACTICAL_ACTION',
                           role='decisive' if phase == 'decisive' or late else 'contributing', title=title,
                           evidence=e['confidence'], interp='supported' if e['confidence'] == 'high' else 'plausible',
                           influence=INFLUENCE[kind], observed=observed, components=comps,
                           alternative=None if seen >= .5 else 'The ball was not seen on much of its way: the pass is placed from where it left and arrived.',
                           pointerKey=('action', kind), spec=spec, facts=self._facts(f), provenance=prov)
            elif k == 'played_in' and e['team'] == self.team:
                a, r = e['actor'], e['receiver']
                observed = f"{self._who(a)} played the ball into the box from wide to {self._who(r)} ({f.get('metres', 0):.0f} m)."
                self._cand(source='actions', type=k, side='scoring', team=self.team, t=e['t'], players=[a, r],
                           category='SUCCESSFUL_TECHNICAL_ACTION', role='decisive' if late else 'contributing',
                           title='Ball played into the box', evidence=e['confidence'], interp='plausible',
                           influence=INFLUENCE[k], observed=observed,
                           alternative='There is no ball height: a cross and a low cut-back are not told apart.',
                           pointerKey=('action', k), spec={'focus': [(a, 'strength'), (r, 'strength')],
                                                           'relations': [(a, r, 'support', True)]},
                           facts=self._facts(f), provenance=prov)
            elif k == 'interception':
                self._interception(e, phase, prov)
            elif k in ('recovery', 'duel'):
                self._won_back(e, phase, prov)

    def _facts(self, f):
        return {k: v for k, v in f.items() if k != 'openOptions' and not isinstance(v, (list, dict))}

    def _interception(self, e, phase, prov):
        """A pass taken by an opponent: the interceptor's success, and the passer's reading (see the classification)."""
        d, f = self.d, e['facts']
        a, r = e['actor'], e['receiver']
        t_taken = float(e['t'])+float(f.get('seconds') or 0)
        back = bool(f.get('back'))
        what = 'back-pass' if back else 'pass'
        conceding_lost = e['team'] == self.opp
        tgt = f.get('target') if f.get('target') is not None else None
        short = bool(f.get('short')) and tgt is not None
        slow = _num(f.get('arrivalSpeed')) and f['arrivalSpeed'] <= SLOW_BALL
        lane = f.get('interceptorInLane') is True
        others = int(f.get('otherOptions') or 0)
        pressed = _num(f.get('pressureM')) and f['pressureM'] < CLOSE_PRESSURE_M
        early = _num(f.get('interceptorSpeed')) and f['interceptorSpeed'] >= RUN_TO_BALL
        strong = e['confidence'] == 'high' and float(f.get('ballSeen') or 0) >= .5
        ambiguous = bool(f.get('ambiguous'))
        toward = self._who(tgt) if tgt is not None and not ambiguous else 'the team-mates in its line'
        overhit = (tgt is not None and not ambiguous and not short and strong and _num(f.get('targetM')) and _num(f.get('takenAtM'))
                   and f['takenAtM'] >= f['targetM']+OVERHIT_M and _num(f.get('targetClosestM'))
                   and ga.HOLD_M < f['targetClosestM'] <= OVERHIT_NEAR_M)
        execution = (short and slow and strong) or overhit
        decision = lane and others >= 1 and not pressed and e['confidence'] in ('high', 'medium')
        comps, alt = [], None
        if execution and decision:
            cat, title = 'MIXED', f'Risky {what}, also short'
            comps = [{'kind': 'tactical', 'text': f"The lane towards {toward} was covered at the release while {others} other team-mate{'s were' if others != 1 else ' was'} open."},
                     {'kind': 'technical', 'text': f"The ball was taken {f['takenAtM']:.0f} m out, short of the {f['targetM']:.0f} m to {toward}, slowed to about {f['arrivalSpeed']:.0f} m/s."}]
            ptr = 'decision'
        elif overhit:
            cat, title = 'TECHNICAL_EXECUTION_ERROR', f'{what.capitalize()} ran past its target'
            comps = [{'kind': 'technical', 'text': f"Heading for {self._who(tgt)}, the ball passed {f['targetClosestM']:.0f} m from him and was taken {f['takenAtM']-f['targetM']:.0f} m beyond him."}]
            alt = 'The receiver may have stopped or checked his run; the ball contact itself is not visible.'
            ptr = 'execution_soft'
        elif execution:
            cat, title = 'TECHNICAL_EXECUTION_ERROR', f'{what.capitalize()} did not reach its target'
            comps = [{'kind': 'technical', 'text': f"Heading for {toward}, the ball was taken {f['takenAtM']:.0f} m out, short of the {f['targetM']:.0f} m to {'him' if not ambiguous else 'them'}, slowed to about {f['arrivalSpeed']:.0f} m/s."}]
            alt = 'The receiver may also have checked his run; the ball contact itself is not visible.'
            ptr = 'execution'
        elif decision:
            cat, title = 'TACTICAL_DECISION_ERROR', f'{what.capitalize()} into a covered lane'
            comps = [{'kind': 'tactical', 'text': f"{self._who(r)} stood in the lane towards {toward} when the ball was played, and {others} other team-mate{'s were' if others != 1 else ' was'} open."}]
            alt = 'Options are straight lines clear of opponents at the release: not a pass that was surely on.'
            ptr = 'decision'
        else:
            cat = 'UNDETERMINED'
            title = f'Intercepted {what}: execution or decision uncertain'
            reasons = []
            if early:
                reasons.append(f"{self._who(r)} was already moving at {f['interceptorSpeed']:.0f} m/s when it was played (he may have read it)")
            if tgt is None:
                reasons.append('no team-mate stood in the line of the ball, so its target is unknown')
            if pressed:
                reasons.append(f"an opponent was within {f['pressureM']:.0f} m of the passer")
            if not strong:
                reasons.append('the ball was not seen well enough on its way')
            comps = [{'kind': 'unknown', 'text': ('Why is not measured: ' + '; '.join(reasons) + '.') if reasons else 'Why is not measured.'}]
            ptr = 'lost_unseen'
        if conceding_lost:
            named = tgt is not None and not ambiguous and (short or lane or overhit)   # the intended receiver only when the facts name him
            observed = (f"{self._who(a)}'s {what} was intercepted by {self._who(r)} after {f.get('metres', 0):.0f} m"
                        + (f"; it was heading for {self._who(tgt)}" if named else '') + '.')
            spec = {'focus': [(a, 'review'), (r, 'strength')],
                    'relations': [(a, tgt, 'support', False)] if named else [],
                    'ballPath': d.sample_at(e['t'])}
            role = 'cause' if self._near_start(e['t']) else ('decisive' if phase == 'decisive' else 'contributing')
            self._cand(source='actions', type='interception', side='conceding', team=self.opp, t=t_taken, tKey=t_taken,
                       players=[a], related=[r]+([tgt] if tgt is not None else []), category=cat, role=role, title=title,
                       evidence=e['confidence'], interp='supported' if cat != 'UNDETERMINED' and strong else ('plausible' if cat != 'UNDETERMINED' else 'uncertain'),
                       influence=INFLUENCE['interception'], observed=observed, components=comps, alternative=alt,
                       pointerKey=('action', ptr), spec=spec, facts=self._facts(f), provenance=prov)
            self._cand(source='actions', type='interception_won', side='scoring', team=self.team, t=t_taken, players=[r],
                       related=[a], category='SUCCESSFUL_TECHNICAL_ACTION', role=role, title='Interception',
                       evidence=e['confidence'], interp='supported' if strong else 'plausible',
                       influence=INFLUENCE['interception']*.9,
                       observed=f"{self._who(r)} intercepted {self._who(a)}'s {what}" + (' moving onto it early' if early else '') + '.',
                       pointerKey=('action', 'interception'), spec=spec, facts=self._facts(f), provenance=prov)
        elif e['team'] == self.team and self.in_sequence(e['t']):
            # the conceding team won the ball during the attack (and still conceded): its good action, acknowledged
            self._cand(source='actions', type='interception_won', side='conceding', team=self.opp, t=t_taken, players=[r],
                       related=[a], category='SUCCESSFUL_TECHNICAL_ACTION', role='contributing', title='Interception',
                       evidence=e['confidence'], interp='plausible', influence=.4,
                       observed=f"{self._who(r)} intercepted {self._who(a)}'s {what}, but {self._tw(self.team)} still scored.",
                       pointerKey=('action', 'interception'),
                       spec={'focus': [(r, 'strength')], 'ballPath': d.sample_at(e['t'])}, facts=self._facts(f), provenance=prov)

    def _near_start(self, t):
        return bool(self.seq is not None and abs(t-self.seq['t0']) <= CAUSE_AROUND_S+1.0)

    def _won_back(self, e, phase, prov):
        """A recovery or a duel: the winner's success; the loser's reading only when the ball was seen running away."""
        d, f = self.d, e['facts']
        win, lost = e['actor'], f.get('lostBy')
        if e['team'] == self.team:
            side, team = 'scoring', self.team
        elif e['team'] == self.opp:
            side, team = 'conceding', self.opp
        else:
            return
        what = 'won the ball in a duel with' if e['type'] == 'duel' else 'recovered the loose ball after'
        tail = ' (the contact is not visible)' if e['type'] == 'duel' else ''
        role = 'cause' if side == 'scoring' and self._near_start(e['t']) else 'contributing'
        spec = {'focus': [(win, 'strength')], 'opponents': [lost] if lost is not None else [], 'ballPath': d.sample_at(e['t']-1.5)}
        self._cand(source='actions', type='won_' + e['type'], side=side, team=team, t=e['t'], players=[win],
                   related=[lost] if lost is not None else [], category='SUCCESSFUL_TECHNICAL_ACTION', role=role,
                   title='Duel won' if e['type'] == 'duel' else 'Ball recovered', evidence=e['confidence'],
                   interp='plausible', influence=INFLUENCE[e['type']]*(1.0 if side == 'scoring' else .55),
                   observed=(f"{self._who(win)} {what} {self._who(lost)}{tail}." if lost is not None else
                             f"{self._who(win)} {'won the ball in a duel' if e['type'] == 'duel' else 'recovered a loose ball'}{tail}."),
                   pointerKey=('action', 'won_ball'), spec=spec, facts=self._facts(f), provenance=prov)
        if side != 'scoring' or lost is None:
            return
        seen = float(f.get('ballSeen') or 0)
        if e['type'] == 'recovery' and seen >= MISCONTROL_SEEN and e['confidence'] == 'high':
            cat, title, ptr = 'TECHNICAL_EXECUTION_ERROR', 'Ball got away', 'control'
            observed = (f"The ball ran {f.get('metres', 0):.0f} m away from {self._who(lost)} with nobody of either team at it, and "
                        f"{self._who(win)} took it.")
            comps = [{'kind': 'technical', 'text': 'Lost control of the ball: it ran loose from him with nobody else touching it.'}]
            interp, alt = 'plausible', 'A deliberate pass into space that nobody reached would look the same in the tracking.'
        else:
            cat, title, ptr = 'UNDETERMINED', 'Ball lost: execution or decision uncertain', 'lost_unseen'
            observed = (f"{self._who(lost)} lost the ball to {self._who(win)}"
                        + (' in a duel (the contact is not visible).' if e['type'] == 'duel' else '.'))
            comps = [{'kind': 'unknown', 'text': 'How it was lost (the touch, the choice, the duel) is not measured.'}]
            interp, alt = 'uncertain', None
        self._cand(source='actions', type='lost_' + e['type'], side='conceding', team=self.opp, t=e['t'], players=[lost],
                   related=[win], category=cat, role='cause' if self._near_start(e['t']) else 'contributing', title=title,
                   evidence=e['confidence'], interp=interp, influence=INFLUENCE[e['type']], observed=observed, components=comps,
                   alternative=alt, pointerKey=('action', ptr),
                   spec={'focus': [(lost, 'review'), (win, 'strength')], 'ballPath': d.sample_at(e['t']-1.5)},
                   facts=self._facts(f), provenance=prov)

    def _lost_unseen(self):
        """A sequence started by a turnover with no action seen at its start: the loss, UNDETERMINED (never an error)."""
        a = self.st.attack or {}
        if a.get('kind') != 'turnover' or self.seq is None:
            return
        t0 = self.seq['t0']
        if any(c['role'] == 'cause' and abs(c['t']-t0) <= CAUSE_AROUND_S+1.0 for c in self.cands):
            return
        gain = a.get('gain') or {}
        lost = self.d.index_of.get(gain.get('lostBy')) if gain.get('lostBy') else None
        t = float(gain['lostAt']) if _num(gain.get('lostAt')) else t0
        if lost is not None and self._ball_away(lost, t):
            lost = None                              # the tracked ball was away from the possession estimate's loser: not named
        who = self._who(lost) if lost is not None else self._tw(self.opp)
        self._cand(source='possession', type='possession_lost', side='conceding', team=self.opp, t=t,
                   players=[lost] if lost is not None else [], category='UNDETERMINED', role='cause',
                   title='Possession lost: the action is not visible', evidence='low', interp='uncertain',
                   influence=INFLUENCE['possession_lost'],
                   observed=(f"{who} lost the ball at {self.clock(t)} (possession estimate: who had it); the tracking does not see how."
                             if lost is not None else f"{who} lost the ball at {self.clock(t)}; the tracking does not see how."),
                   components=[{'kind': 'unknown', 'text': 'No ball action was seen at the change of possession.'}],
                   pointerKey=('action', 'lost_unseen'),
                   spec={'focus': [(lost, 'review')] if lost is not None else [], 'ballPath': self.d.sample_at(t-1.5)},
                   provenance={'detector': 'possession v2 change', 'source': 'possession estimate'})

    def _finish(self):
        """The finish is the outcome: a candidate only through what was measured of it (space_strike/strike_not_closed)."""
        return None

    # ------------------------------------------------------------ grouping, scoring, selection
    def _score(self, c):
        vis = self._visibility(c['t'], c['players'] or c['related'])
        use = .55 if c['category'] == 'UNDETERMINED' else 1.0
        c['visibility'] = vis
        c['score'] = round(ROLE_W[c['role']]*CONF_W.get(c['evidence'], .6)*vis*use*float(c['influence']), 4)
        return c['score']

    def groups(self):
        """Candidates merged into moments (see THE KEY MOMENTS): [{'members', 'primary', 'other', 'others', 'mixedWith',
        'also', 'score', 't', 'role', 'pausable'}]."""
        for c in self.cands:
            self._score(c)
        groups = []
        for c in sorted(self.cands, key=lambda c: (c['t'], -c['score'])):
            home = next((gr for gr in groups if any(_together(c, m) for m in gr['members'])), None)
            if home is None:
                groups.append({'members': [c]})
            else:
                home['members'].append(c)
        for gr in groups:
            ms = gr['members']
            role = max((m['role'] for m in ms), key=lambda r: ROLE_W[r])
            pos = [m for m in ms if m['side'] == 'scoring' and _pol(m) == 'positive']
            neg = [m for m in ms if m['side'] == 'conceding' and _pol(m) != 'positive']
            if role == 'decisive' and pos:
                p = max(pos, key=lambda m: m['score'])      # the action that made the chance leads, not the nearest defender
            elif role == 'cause' and neg:
                p = max(neg, key=lambda m: m['score'])      # the initial problem leads; the other side's win is its reading
            else:
                p = max(ms, key=lambda m: m['score'])
            same = [m for m in ms if m is not p and m['side'] == p['side']]
            mixed = next((m for m in same if _pol(m) == _pol(p) == 'negative'
                          and {_kind(m['category']), _kind(p['category'])} == {'technical', 'tactical'}), None)
            also = [m for m in same if m is not mixed and 'positive' not in (_pol(m), _pol(p)) and m['type'] != p['type']]
            others = sorted((m for m in ms if m['side'] != p['side']), key=lambda m: -m['score'])
            scores = sorted((m['score'] for m in ms), reverse=True)
            gr.update(primary=p, mixedWith=mixed, also=also[:1], others=others, other=others[0] if others else None,
                      role=role, t=p['t'], pausable=any(m['pausable'] for m in ms),
                      score=round(scores[0]+(.1*scores[1] if len(scores) > 1 else 0), 4))
        return groups

    def select(self, groups):
        pool = [gr for gr in groups if gr['pausable'] and gr['t'] >= self.window['t0']-.05 and gr['t'] <= self.window['end']+.6]
        picked = []

        def ok(gr):
            if gr in picked or any(abs(gr['t']-x['t']) < DISTINCT_S for x in picked):
                return False
            key = (gr['primary']['type'], gr['primary']['side'])
            return not any((x['primary']['type'], x['primary']['side']) == key for x in picked)
        strong = [gr for gr in pool if gr['score'] >= MIN_SCORE]
        for role in ('cause', 'decisive'):
            best = max((gr for gr in strong if gr['role'] == role and ok(gr)), key=lambda gr: gr['score'], default=None)
            if best is not None:
                picked.append(best)
        for gr in sorted(strong, key=lambda gr: -gr['score']):
            if len(picked) >= KEY_MAX-1:
                break                                   # the last place: a scoring positive or the finish, below
            if ok(gr):
                picked.append(gr)
        # the replay shows what the scoring team did well: its best positive when no chosen moment leads with one
        if len(picked) < KEY_MAX and not any(gr['primary']['side'] == 'scoring' and _pol(gr['primary']) == 'positive' for gr in picked):
            best = max((gr for gr in pool if gr['score'] >= FINISH_SCORE and gr['primary']['side'] == 'scoring'
                        and _pol(gr['primary']) == 'positive' and ok(gr)), key=lambda gr: gr['score'], default=None)
            if best is not None:
                picked.append(best)
        # the finish, when something about it was measured and there is room
        if len(picked) < KEY_MAX:
            fin = max((gr for gr in pool if gr['role'] == 'outcome' and gr['score'] >= FINISH_SCORE and ok(gr)),
                      key=lambda gr: gr['score'], default=None)
            if fin is not None:
                picked.append(fin)
        for gr in sorted(strong, key=lambda gr: -gr['score']):
            if len(picked) >= KEY_MAX:
                break
            if ok(gr):
                picked.append(gr)
        return sorted(picked, key=lambda gr: gr['t'])

    # ------------------------------------------------------------ words
    def _pointer(self, c):
        kind, key = c['pointerKey'] or (None, None)
        if kind == 'story':
            from . import goal_story as gst
            if key in gst.POINTERS:
                return gst.POINTERS[key][1].get(self.band)
            from . import language as lg
            return lg.POINTERS.get(key, {}).get(self.band)
        return POINTERS.get(key, {}).get(self.band)

    def _why(self, gr):
        p = gr['primary']
        goal_t = float(self.g.t_in)
        dt = max(0.0, goal_t-p['t'])
        tw, ow = self._tw(self.team), self._tw(self.opp)
        when = f"{dt:.0f} s before the goal" if dt >= 1.0 else 'at the finish'
        pen = self.g.kind == 'penalty'
        if pen and p['t'] <= self.window['end']+.5:
            dt = max(0.0, self.window['end']-p['t'])
            when = f"{dt:.0f} s before the foul that gave the penalty" if dt >= 1.0 else 'as the penalty was given'
        role = gr['role']
        if role == 'cause':
            if p['side'] == 'scoring':
                return f"It started the attack: {tw} had the ball from here, {when}."
            return f"{tw} came away with the ball from it and went on to score, {when}."
        if role == 'decisive':
            if p['side'] == 'scoring':
                return f"It opened the way to goal, {when}."
            return f"It let the attack through, {when}."
        if role == 'outcome':
            return 'It finished the move.' if p['side'] == 'scoring' else 'The last chance to stop the goal.'
        if p['side'] == 'scoring':
            return f"It moved the attack on, {when}."
        return f"It left {ow} exposed while the attack developed, {when}."

    def _players(self, c):
        out = []
        for i, role in [(i, 'primary') for i in c['players']]+[(i, 'related') for i in c['related']]:
            if i is None or not (0 <= int(i) < len(self.d.people)):
                continue
            pid = self._pid(i)
            if any(x['id'] == pid for x in out):
                continue
            out.append({'id': pid, 'label': self._label(i), 'team': self.d.people[int(i)].get('team'), 'role': role})
        return out

    def _interpretation(self, c):
        k, band = c['type'], self.band
        ow = self._tw(self.opp)
        if k == 'loose_ball_lost' and c['category'] == 'UNDETERMINED':
            return {'development': 'He was challenged for the loose ball and did not win it.',
                    'intermediate': 'A contested loose ball: he was challenged for it and the other team came away with it.',
                    'advanced': 'A lost 50/50 on the second ball: whether it could have been won (timing, body, touch) is not measured.'}[band]
        if k == 'loose_ball_lost':
            return {'development': 'He reached the loose ball first, but it got away from him.',
                    'intermediate': 'He was close enough to win or clear the loose ball and did not: an execution problem (the touch, the clearance or the duel).',
                    'advanced': 'Second-ball execution: the nearest player reached it but neither secured nor cleared it, so the counter started from a ball that could have been won.'}[band]
        if k == 'won_loose_ball':
            return {'development': 'They got to the loose ball first.', 'intermediate': 'They reacted first to the loose ball and kept it.',
                    'advanced': 'The second ball was won and secured before the defence could reset.'}[band]
        if k in ('caught_high', 'rest_defence'):
            return {'development': f'Nobody from {ow} stayed back between the ball and the goal.',
                    'intermediate': f'{ow} had players past the ball: when it was lost there was nobody goal-side to slow the attack down.',
                    'advanced': 'Rest defence: no cover goal-side of the ball at the loss, so the counter ran into open space.'}[band]
        if k == 'cover_beaten':
            return {'development': 'The defenders ended up behind the ball.',
                    'intermediate': 'The defenders who were goal-side ended up behind the ball: the line was bypassed.',
                    'advanced': 'The last line was bypassed: the cover behind the engaging defender was not there in time.'}[band]
        if k == 'untracked_run':
            return {'development': 'Nobody followed the runner.', 'intermediate': 'A runner was not followed into the space.',
                    'advanced': 'The run was not passed on: neither the line nor the midfield picked it up.'}[band]
        if k == 'strike_not_closed':
            return {'development': 'Nobody got close to the shooter.', 'intermediate': 'Nobody closed the shooter down.',
                    'advanced': 'No pressure on the ball at the strike: the shooting lane stayed open.'}[band]
        if k == 'run_beyond' and c.get('level'):
            return {'development': 'He ran forward with the attack.',
                    'intermediate': 'His forward run took him level with the last defender as the attack went forward.',
                    'advanced': 'A forward run to the last line with the attack, not yet in behind it.'}[band]
        if k == 'run_beyond':
            return {'development': 'He ran into the space behind the defenders.',
                    'intermediate': 'His run went beyond the last defender and gave the attack a target in behind.',
                    'advanced': 'A run beyond the line, timed with the ball, stretched the back line.'}[band]
        if k == 'carry':
            return {'development': 'He ran forward with the ball into space.',
                    'intermediate': 'He carried the ball into the space in front of him and moved the attack up the pitch.',
                    'advanced': 'Carrying into space committed defenders and gained ground before passing.'}[band]
        if k == 'space_strike':
            return {'development': 'He had space to shoot.', 'intermediate': 'The shot came from space: nobody was close enough to block it.',
                    'advanced': 'The finish came from a pocket of space created before the strike.'}[band]
        if k in ('penalty_won', 'penalty_conceded'):
            return {'development': 'The attack got into the box and a foul gave a penalty.',
                    'intermediate': 'The attack reached the box and the foul there gave a penalty.',
                    'advanced': 'Box entry under pressure: the defending side conceded a foul inside the area.'}[band]
        if k in ('through_ball', 'line_break'):
            return {'development': 'A forward pass went past the defenders to a team-mate.',
                    'intermediate': 'A forward pass beat the defenders near its path and found a team-mate further up.',
                    'advanced': 'Line-breaking pass: opponents bypassed between the release and the reception.'}[band]
        if c['category'] == 'UNDETERMINED':
            return 'The tracking shows what happened, not why: watch the video at this moment.'
        return None

    def _alternative(self, c):
        if c['alternative']:
            return c['alternative']
        return {'loose_ball_lost': 'The opponent may have been stronger or quicker in the duel: the contact itself is not visible in the tracking.',
                'caught_high': 'Pushing players forward can be a deliberate risk while attacking; the problem is the cover behind it, not the attacking intent.',
                'rest_defence': 'Pushing players forward can be a deliberate risk while attacking; what is measured is the cover when the ball was lost.',
                'cover_beaten': 'A well-timed pass or run can beat a reasonable shape: watch whether the line was set or caught moving.',
                'untracked_run': 'The runner may have started on a blind side; the tracking does not show who was meant to pick him up.',
                'strike_not_closed': 'The defenders may have been covering other attackers: closing the shooter can open a pass.',
                'penalty_conceded': 'The tracking cannot see the contact: whether the challenge was mistimed or unnecessary needs the video.',
                'penalty_won': 'The contact is not visible in the tracking.',
                'space_strike': 'The quality of the strike (height, placement, power) is not measured.',
                'carry': 'Who was on the ball comes from the possession estimate.',
                'won_loose_ball': 'Who won it comes from the possession estimate when no player was named.'}.get(c['type'])

    def _context(self, c):
        ph = self._phase_of(c['t'])
        words = {'buildup': 'the start of the attack', 'development': 'the attack developing', 'decisive': 'the decisive phase',
                 'finish': 'the finish'}
        stop = next((s for s in self.stoppages if s['t0'] <= c['t'] <= s['t1']), None)
        out = f"During {words[ph]}." if ph in words else ('Before the attack that led to the goal.' if not self.in_sequence(c['t']) else '')
        if stop and stop['kind'] == 'possible':
            out += ' The match state was unsure whether the ball was in play here.'
        return out.strip()

    def _moment(self, k, gr):
        d, p = self.d, gr['primary']
        cat = p['category']
        mixed = gr['mixedWith']
        comps = list(p['components'])
        if mixed is not None:
            cat = 'MIXED'
            comps = comps+[{'kind': _kind(mixed['category']), 'text': mixed['observed']}]
        for x in gr.get('also') or []:
            comps = comps+[{'kind': 'also', 'text': x['observed']}]
        title = p['title'] if mixed is None else f"{p['title']} + {mixed['title'].lower()}"
        t = float(p['tKey'] if p['tKey'] is not None else p['t'])
        s = int(np.clip(d.sample_at(t), 0, d.samples-1))
        spec = dict(p['spec'] or {})
        for key in ('focus', 'support', 'opponents', 'relations', 'arrows'):
            spec.setdefault(key, [])
        spec.setdefault('ballPath', None)
        spec['focus'] = [(i, tone) for i, tone in spec['focus'] if i is not None]
        info = CATEGORIES[cat]
        caption = f"{info['label']} \u00b7 {p['title']} \u00b7 {self.clock(t)}"
        rid = f"gr-{self.g.t:.1f}-{k+1}"
        ev = ov.record(d, p.get('team') or self.team, s, spec, caption, rid, (t-2.0, t+1.0, t))
        _semantics(ev, cat, info)
        players = self._players(p)
        if gr['other'] is not None:
            for x in self._players(gr['other']):
                if not any(y['id'] == x['id'] for y in players):
                    players.append(dict(x, role='related'))
        other = None
        if gr['other'] is not None:
            o = gr['other']
            oi = CATEGORIES[o['category']]
            other = {'side': o['side'], 'team': o['team'], 'classification': o['category'], 'label': oi['label'],
                     'title': o['title'], 'text': o['observed'], 'polarity': oi['polarity']}
        interp = self._interpretation(p)
        alt = self._alternative(p)
        why = self._why(gr)
        pointer = self._pointer(p)
        outcome = (f"{self._tw(self.team)} scored {max(0.0, float(self.g.t_in)-t):.0f} s later."
                   if self.g.kind != 'penalty' else f"{self._tw(self.team)} were given the penalty and scored from it.")
        detail = [{'label': 'Observed', 'text': p['observed']}]
        if interp:
            detail.append({'label': 'Interpretation', 'text': interp})
        for cpt in comps:
            detail.append({'label': {'technical': 'Technical', 'tactical': 'Tactical', 'unknown': 'Not measured',
                                     'also': 'In the same breakdown'}[cpt['kind']], 'text': cpt['text']})
        for o in gr.get('others') or []:
            detail.append({'label': ('The scoring team' if o['side'] == 'scoring' else 'The conceding team')
                           + f" ({CATEGORIES[o['category']]['label'].lower()})", 'text': o['observed']})
        if alt:
            detail.append({'label': 'Possible alternative', 'text': alt})
        detail.append({'label': 'Outcome', 'text': outcome})
        detail.append({'label': 'Evidence', 'text': f"{p['evidence']} confidence ({p['provenance'].get('detector') if p['provenance'] else 'tracking'}); "
                                                   f"interpretation {p['interp']}; on screen {round(100*p.get('visibility', 0))}%."})
        popup = {'category': info['label'], 'categoryTitle': info['title'], 'tone': info['tone'], 'title': title,
                 'time': self.clock(t), 'players': [x['label'] for x in players if x['role'] == 'primary'] or [self._tw(p['team'] or self.team)],
                 'what': p['observed'], 'why': why, 'pointer': pointer, 'other': other['text'] if other else None}
        return {'id': rid, 'index': k, 'source': p['source'], 't': round(float(ev['time']), 3), 'frame': ev['frame'], 'seek': ev['seek'],
                'clock': self.clock(t), 'type': p['type'], 'classification': cat, 'categoryLabel': info['label'],
                'title': title, 'side': p['side'], 'team': p.get('team'), 'polarity': info['polarity'], 'role': gr['role'],
                'roleLabel': ROLES[gr['role']], 'primaryPlayers': [x['id'] for x in players if x['role'] == 'primary'],
                'relatedPlayers': [x['id'] for x in players if x['role'] == 'related'], 'players': players,
                'observed': p['observed'], 'context': self._context(p), 'interpretation': interp, 'alternative': alt,
                'components': comps, 'popup': popup, 'expanded': detail, 'pointer': pointer, 'other': other,
                'annotation': ev, 'evidenceConfidence': p['evidence'], 'interpretationConfidence': p['interp'] if cat != 'UNDETERMINED' else 'uncertain',
                'provenance': dict(p['provenance'] or {}, facts=p['facts']), 'score': gr['score'], 'visibility': p.get('visibility'),
                'inSequence': self.in_sequence(t)}

    # ------------------------------------------------------------ findings and summaries
    def _finding(self, c, moment_id=None):
        return {'type': c['type'], 'classification': c['category'], 'label': CATEGORIES[c['category']]['label'], 'side': c['side'],
                'team': c.get('team'), 'role': c['role'], 't': round(c['t'], 2), 'clock': self.clock(c['t']), 'title': c['title'],
                'text': c['observed'], 'players': [self._pid(i) for i in c['players'] if i is not None],
                'confidence': c['evidence'], 'moment': moment_id, 'pointer': self._pointer(c)}

    # ------------------------------------------------------------ the V3 review record
    ROLE_OF_PHASE = {'creation': 'cause', 'decisive': 'decisive', 'finish': 'outcome', 'development': 'contributing',
                     'initial': 'contributing'}
    TIER_CONF = {'observed': 'high', 'inferred': 'medium', 'ambiguous': 'low'}

    def _v3_spec(self, nodes, s):
        """The overlay spec (overlay.record) of a moment's nodes: people as MatchData indices (an anonymous track that is
        not a MatchData person is not drawn), paths and the ball from their sample."""
        d = self.d
        spec = {'focus': [], 'support': [], 'opponents': [], 'relations': [], 'arrows': [], 'ballPath': None}

        def idx(k):
            return int(k) if isinstance(k, (int, np.integer)) and 0 <= int(k) < len(d.people) else None
        for n in nodes:
            dr = n.get('draw') or {}
            for k, tone in dr.get('focus') or []:
                i = idx(k)
                if i is not None and all(i != j for j, _ in spec['focus']):
                    spec['focus'].append((i, tone))
            for key in ('support', 'opponents'):
                for k in dr.get(key) or []:
                    i = idx(k)
                    if i is not None and i not in spec[key] and all(i != j for j, _ in spec['focus']):
                        spec[key].append(i)
            for a, b, kind, ok in dr.get('relations') or []:
                if idx(a) is not None and idx(b) is not None:
                    spec['relations'].append((idx(a), idx(b), kind, ok))
            for k, t_from in dr.get('arrowsFrom') or []:
                i = idx(k)
                if i is not None:
                    spec['arrows'].append((i, d.sample_at(float(t_from))))
            if dr.get('ballPath') is not None and spec['ballPath'] is None:
                spec['ballPath'] = d.sample_at(float(dr['ballPath']))
            # Goal Analysis V4 (attack_moves.py): the space attacked, the pass's line, the back line, the run's marks
            if dr.get('space') and not spec.get('channel'):
                spec['channel'] = [tuple(map(float, q)) for q in dr['space']]
                spec['channelSemantic'] = 'space'
            if dr.get('passLine') and not spec.get('passLine'):
                spec['passLine'] = tuple(tuple(map(float, q)) for q in dr['passLine'])
            if dr.get('defLine') and not spec.get('defLine'):
                spec['defLine'] = [idx(k) for k in dr['defLine'] if idx(k) is not None]
            if dr.get('runMarks') and not spec.get('runMarks'):
                spec['runMarks'] = [(str(lab), tuple(map(float, q))) for lab, q in dr['runMarks'] if q is not None]
                spec['videoArrows'] = True      # the run's observed path over the video as well (at 'world' only)
        spec['focus'] = spec['focus'][:2]
        return spec

    def _v3_players(self, nodes):
        out = []
        for n in nodes:
            for k, role in [(k, 'primary') for k in n['players']]+[(k, 'related') for k in n['related']]:
                if not (isinstance(k, (int, np.integer)) and 0 <= int(k) < len(self.d.people)):
                    continue
                pid = self._pid(k)
                if any(x['id'] == pid for x in out):
                    continue
                p = self.d.people[int(k)]
                label = self._label(k) or pid
                ident = 'anonymous' if label.endswith('-?') else ('uncertain' if '?' in label else 'confirmed')
                out.append({'id': pid, 'label': label, 'team': p.get('team'), 'role': role, 'identity': ident,
                            'name': self._v3_ref(int(k)).chip()})        # the readable chip: 'Team A - Player 3 (unconfirmed)'
        return out

    def _v3_state_at(self, t):
        for r in self.g.timeline or []:
            if _num(r.get('t0')) and _num(r.get('t1')) and r['t0'] <= t <= r['t1']:
                return {'state': r.get('state'), 'confidence': r.get('confidence')}
        return {'state': None, 'confidence': None}

    def _v3_moment(self, k, grp):
        d = self.d
        p = grp['primary']
        other_n = next((m for m in grp['members'] if m is not p and m['side'] != p['side']), None)
        cat = p['category']
        info = CATEGORIES[cat]
        t = float(p['t'])
        s = int(np.clip(d.sample_at(t), 0, d.samples-1))
        if (p.get('draw') or {}).get('pauseBefore') and s > 0 and float(d.t[s]) > t+1e-6:
            s -= 1                      # a pass's moment: the frame at or just before the release, never after the ball has gone
        spec = self._v3_spec(grp['members'], s)
        caption = f"{info['label']} \u00b7 {p['title']} \u00b7 {self.clock(t)}"
        rid = f"gr-{self.g.t:.1f}-{k+1}"
        ev = ov.record(d, p['team'] or self.team, s, spec, caption, rid, (t-2.0, t+1.0, t))
        _semantics(ev, cat, info)
        players = self._v3_players([p]+([other_n] if other_n else []))
        if other_n is not None:
            for x in players:
                if x['role'] == 'primary' and x['id'] not in [self._pid(i) for i in p['players'] if isinstance(i, (int, np.integer))]:
                    x['role'] = 'related'
        other = None
        if other_n is not None:
            oi = CATEGORIES[other_n['category']]
            other = {'side': other_n['side'], 'team': other_n['team'], 'classification': other_n['category'], 'label': oi['label'],
                     'title': other_n['title'], 'text': other_n['observed'], 'polarity': oi['polarity'],
                     'interpretation': other_n['interpretation'], 'alternative': other_n['alternative']}
        tier = min((m['tier'] for m in grp['members']), key=gq.TIERS.index)
        why = p['interpretation'] or (other_n['interpretation'] if other_n else None)
        better = p['alternative'] or (other_n['alternative'] if other_n else None)
        ptr_key = p.get('pointer') or (other_n.get('pointer') if other_n else None)
        pointer = self._v3_pointer(ptr_key)
        detail = [{'label': 'Observed', 'text': p['observed']}]
        if p['interpretation']:
            detail.append({'label': 'Interpretation', 'text': p['interpretation']})
        if other_n is not None:
            detail.append({'label': ('The scoring team' if other_n['side'] == 'scoring' else 'The conceding team')
                           + f" ({CATEGORIES[other_n['category']]['label'].lower()})",
                           'text': ' '.join(x for x in (other_n['observed'], other_n['interpretation']) if x)})
        if better:
            detail.append({'label': 'Coaching alternative', 'text': better})
        if p.get('consequence'):
            detail.append({'label': 'Consequence', 'text': p['consequence']})
        atk = p.get('attack') or {}
        for line in atk.get('details') or []:          # Goal Analysis V4: timing, space, defending, evidence per part
            head, _, rest = line.partition(': ')
            detail.append({'label': head if rest else 'Measured', 'text': rest or line})
        if not atk.get('details'):
            for line in (p.get('details') or [])+((other_n or {}).get('details') or []):   # the numbers behind the words
                detail.append({'label': 'In numbers', 'text': line})
        vis = self._visibility(t, [i for i in p['players'] if isinstance(i, (int, np.integer))])
        detail.append({'label': 'Evidence', 'text': f"{gq.TIER_WORDS[tier]}; on screen {round(100*vis)}%; identities: "
                                                    + (', '.join(_identity_words(x) for x in players) or 'none named')
                                                    + '. Generated automatically from the tracking; not reviewed on video yet.'})
        popup = {'category': info['label'], 'categoryTitle': info['title'], 'tone': info['tone'], 'title': p['title'],
                 'time': self.clock(t), 'players': [x.get('name') or _readable_label(x['label']) for x in players if x['role'] == 'primary'] or [self._tw(p['team'])],
                 'what': p['observed'], 'why': why, 'better': better, 'pointer': pointer, 'other': other['text'] if other else None}
        if atk.get('heading') and p['side'] == 'scoring':
            # Goal Analysis V4's popup: POSITIVE ATTACKING ACTION, what happened, why it worked, the coaching pointer
            popup.update(category=atk['heading'], whyLabel='Why it worked.')
            if atk.get('evidence'):
                popup['evidence'] = atk['evidence']
        if isinstance(p.get('card'), dict):
            # what the moment was when its classification can't say it (goal_sequence._counter_start: 'Ball lost', the
            # turnover a counter-attack came from); the classification itself stays
            popup.update({k: v for k, v in p['card'].items() if k in ('category', 'categoryTitle', 'tone')})
        role = self.ROLE_OF_PHASE.get(p['phase'], 'contributing')
        audit = {'timestamp': round(t, 3), 'clock': self.clock(t), 'players': players, 'observed': p['observed'],
                 'interpretation': p['interpretation'], 'consequence': p.get('consequence'), 'alternative': better,
                 'ballAction': tier, 'identity': [x['identity'] for x in players], 'gameState': self._v3_state_at(t),
                 'camera': {'onScreen': vis, 'calibrated': bool(d.calibrated[s]) and float(d.calibConf[s]) >= .5,
                            'frames': self.v3.F.source}, 'videoReviewed': False}
        return {'id': rid, 'index': k, 'source': 'sequence', 't': round(float(ev['time']), 3), 'frame': ev['frame'], 'seek': ev['seek'],
                'clock': self.clock(t), 'type': p['kind'], 'classification': cat, 'categoryLabel': info['label'],
                'title': p['title'], 'side': p['side'], 'team': p['team'], 'polarity': info['polarity'], 'role': role,
                'roleLabel': ROLES[role], 'phase': p['phase'], 'phaseLabel': self.v3.phase_label(p['phase']),
                'primaryPlayers': [x['id'] for x in players if x['role'] == 'primary'],
                'relatedPlayers': [x['id'] for x in players if x['role'] == 'related'], 'players': players,
                'observed': p['observed'], 'context': None, 'interpretation': p['interpretation'], 'consequence': p.get('consequence'),
                'alternative': better, 'components': [], 'popup': popup, 'expanded': detail, 'pointer': pointer, 'other': other,
                'annotation': ev, 'evidenceConfidence': self.TIER_CONF[tier], 'tier': tier,
                'interpretationConfidence': self.TIER_CONF[tier] if cat != 'UNDETERMINED' else 'uncertain',
                'provenance': {'detector': 'goal_sequence', 'nodes': [m['id'] for m in grp['members']], 'facts': p['facts']},
                'score': round(float(grp['value']), 3), 'visibility': vis, 'inSequence': True, 'evidence': audit}

    def _v3_pointer(self, key):
        if not key:
            return None
        table = gq.POINTERS.get(key) or POINTERS.get(key)
        if not table:
            return None
        return table.get(self.band) or table.get('intermediate')

    def _v3_finding(self, n, moment_id=None):
        return {'type': n['kind'], 'classification': n['category'], 'label': CATEGORIES[n['category']]['label'], 'side': n['side'],
                'team': n['team'], 'role': self.ROLE_OF_PHASE.get(n['phase'], 'contributing'), 't': round(n['t'], 2),
                'clock': self.clock(n['t']), 'title': n['title'], 'text': n['observed'],
                'players': [self._pid(i) for i in n['players'] if isinstance(i, (int, np.integer))],
                'confidence': self.TIER_CONF[n['tier']], 'tier': n['tier'], 'moment': moment_id, 'pointer': self._v3_pointer(n.get('pointer')),
                'phase': n['phase']}

    def _v3_actions(self):
        out = []
        for e in self.v3.ev:
            f = {k: (self._pid(v) if k in ('aimedAt', 'ranPast') and isinstance(v, (int, np.integer)) else v) for k, v in e['facts'].items()
                 if k not in ('passed',)}
            if 'passed' in e['facts']:
                f['passed'] = [self._pid(x) for x in e['facts']['passed'] if isinstance(x, (int, np.integer))]
            if isinstance(e['facts'].get('missed'), dict):
                # the team-mate a pass went behind (goal_sequence._missed): an id, as the other people here
                mr = e['facts']['missed'].get('receiver')
                f['missed'] = dict(e['facts']['missed'], receiver=self._pid(mr) if isinstance(mr, (int, np.integer)) else None)
            out.append({'type': e['kind'], 't': round(e['t'], 3), 'clock': self.clock(e['t']), 'team': e['team'],
                        'actor': self._pid(e['actor']) if isinstance(e['actor'], (int, np.integer)) else None,
                        'receiver': self._pid(e['receiver']) if isinstance(e['receiver'], (int, np.integer)) else None,
                        'opponents': [self._pid(e['opponent'])] if isinstance(e['opponent'], (int, np.integer)) else [],
                        'confidence': self.TIER_CONF[e['tier']], 'tier': e['tier'], 'inSequence': True, 'facts': f})
        return out

    def _record_v3(self):
        seq = self.v3
        chosen = seq.moments(KEY_MAX)
        moments = [self._v3_moment(k, g) for k, g in enumerate(chosen)]
        member_ids = {}
        for g, m in zip(chosen, moments):
            for n in g['members']:
                member_ids[n['id']] = m['id']
        positive, improvement, technical, tactical = [], [], [], []
        for n in seq.nodes:
            if n['tier'] == 'ambiguous' and n['kind'] != 'finish':
                continue
            f = self._v3_finding(n, member_ids.get(n['id']))
            pol = CATEGORIES[n['category']]['polarity']
            if pol == 'positive':
                positive.append(f)
            elif pol == 'negative' or (n['side'] == 'conceding' and n['category'] == 'UNDETERMINED'):
                improvement.append(f)
            if n['category'] in TECHNICAL:
                technical.append(f)
            if n['category'] in TACTICAL:
                tactical.append(f)
        sections = seq.sections(chosen, self.band, dict(POINTERS, **gq.POINTERS), clock=self.clock)
        by_phase = {g['phase']: g for g in chosen}

        def word(g):
            if g is None:
                return None
            m = moments[chosen.index(g)]
            return {'title': m['title'], 'classification': m['classification'], 'side': m['side'], 't': m['t'], 'clock': m['clock'],
                    'moment': m['id']}
        fin = next((n for n in seq.nodes if n['kind'] == 'finish' and n['pausable']), None) or \
            next((n for n in seq.nodes if n['kind'] in ('finish', 'cross_goal')), None)
        factors = {'primary': word(by_phase.get('creation')), 'secondary': word(by_phase.get('decisive')),
                   'final': {'title': fin['title'] if fin else 'The finish', 'classification': fin['category'] if fin else None,
                             'side': 'scoring', 't': round(seq.t_strike, 2), 'clock': self.clock(seq.t_strike),
                             'moment': member_ids.get(fin['id']) if fin else None}}
        counts = {}
        for m in moments:
            counts[m['classification']] = counts.get(m['classification'], 0)+1
        cls = ', '.join(f"{CATEGORIES[k]['label'].lower()} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1]))
        summary = {'developed': sections['overview'], 'scoring': ' '.join(sections['scoringWell']),
                   'conceding': ' '.join(sections['concedingImprove']),
                   'classification': f"Key moments: {cls}." if cls else 'No key moment had enough evidence to pause on.',
                   'pointers': sections['pointers'], 'scoringTeam': self._tw(self.team), 'concedingTeam': self._tw(self.opp),
                   'sections': sections}
        w = self.window
        replay = {'start': w['t0'], 'end': w['t1'], 'autoPause': True, 'leadS': 2.0,
                  'segments': [{'t0': w['t0'], 't1': w['t1'], 'label': self._attack_label(seq)}]
                  + ([{'t0': w['kick']['t0'], 't1': w['kick']['t1'], 'label': 'The penalty kick'}] if w.get('kick') else []),
                  'pauses': [{'id': m['id'], 't': m['t'], 'seek': m['seek'], 'frame': m['frame']} for m in moments],
                  'goal': round(self.ball_in(), 2)}
        graph = {'nodes': [{'id': n['id'], 't': round(n['t'], 3), 'clock': self.clock(n['t']), 'kind': n['kind'], 'side': n['side'],
                            'team': n['team'], 'title': n['title'], 'category': n['category'], 'tier': n['tier'], 'phase': n['phase'],
                            'players': [self._pid(i) for i in n['players'] if isinstance(i, (int, np.integer))],
                            'observed': n['observed'], 'interpretation': n['interpretation'], 'consequence': n.get('consequence'),
                            'alternative': n['alternative'], 'moment': member_ids.get(n['id'])} for n in seq.nodes],
                 'edges': seq.edges, 'phases': seq.phases}
        notes = self._notes(moments)
        if self.strike_v3 is not None and abs(self.strike_v3-float(self.g.t_strike if self.g.t_strike is not None else self.g.t_in)) > .3:
            notes.insert(0, f"The shot was placed on the frames at {self.clock(self.strike_v3)} (the earlier estimate said "
                            f"{self.clock(self.g.t_strike if self.g.t_strike is not None else self.g.t_in)}).")
        if seq.creation is None and self.g.kind != 'penalty':
            notes.append('The change of possession that started the attack is not in the reviewed window (or not visible).')
        r = seq.restart
        made = None
        if r is not None and r is seq.creation:
            marked = any(s['t0'] <= r['t1'] and s['t1'] >= r['t0'] for s in self.stoppages)
            if r.get('team') == self.team and r['facts'].get('how') in ('set_piece', 'throw_in'):
                # the scoring team's own restart started the attack (goals.Goal._from_restart takes it when the match
                # state missed it)
                made = {'how': r['facts']['how'], 't': round(float(r['t']), 2), 'team': r['team'],
                        'corner': bool(r['facts'].get('corner')), 'marked': bool(marked)}
            if r['facts'].get('how') == 'throw_in':
                # a throw-in read on the frames (goal_sequence.throw_ins): the ball carried in the thrower's hands
                notes.insert(0, f"The goal came from a throw-in read on the frames: the ball was in the thrower's hands for "
                                f"{r['facts']['carriedS']:.1f} s before the throw at {self.clock(r['t'])}"
                                + ('.' if marked else '; the match state had not marked this stoppage.'))
            else:
                notes.insert(0, f"The goal came from a dead ball read on the frames: the ball lay still for {r['facts']['stillS']:.0f} s "
                                f"before it was played at {self.clock(r['t'])}"
                                + ('.' if marked else '; the match state had not marked this stoppage.'))
        c, won = seq.creation, None
        if (c is not None and c is not r and c.get('team') == self.team and c['kind'] in ('interception', 'challenge', 'loose', 'won')
                and not (c.get('facts') or {}).get('missed')):
            # the scoring team's ball win seen on the frames started the attack (goals.Goal._from_win takes it when the
            # card did not see how the ball was won)
            pid = lambda i: self._pid(i) if isinstance(i, (int, np.integer)) else None   # noqa: E731
            won = {'how': c['kind'], 't': round(float(c['t']), 2), 'team': c['team'], 'by': pid(c.get('actor')),
                   'from': pid(c.get('opponent'))}
        return {'version': VERSION, 'engine': f"goal_sequence {gq.VERSION}", 'state': 'ready', 'goalId': f"goal-{self.g.t:.1f}",
                'sourceGoalTimestamp': round(self.g.t, 2), 'ballInEstimate': round(self.ball_in(), 2), 'kind': self.g.kind,
                'scoringTeam': self.team, 'concedingTeam': self.opp, 'reviewStart': w['t0'], 'reviewEnd': w['t1'], 'window': w,
                'windowSeconds': self.window_s, 'coachingLevel': {'band': self.band, 'level': self.level}, 'parts': self.parts,
                'stoppages': self.stoppages, 'sequence': self.seq, 'restartCreation': made, 'wonCreation': won, 'keyMoments': moments, 'technicalFindings': technical,
                'tacticalFindings': tactical, 'positiveFindings': positive, 'improvementFindings': improvement, 'factors': factors,
                'summary': summary, 'replayConfiguration': replay, 'reviewStatus': 'system', 'actions': self._v3_actions(),
                'audit': gq.audit(seq), 'candidates': len(seq.nodes), 'sequenceGraph': graph, 'notes': notes,
                'writingCheck': self._writing(moments, sections)}

    def _attack_label(self, seq=None):
        """The replay's segment: 'The counter-attack' for a goal from one (counter.py), unless the frames show the play began
        with the scoring team's own restart (goal_sequence.Sequence.counter: PSG v Bayern 76:57, a throw-in the match state
        read as a ball lost), 'The play that won the penalty'."""
        if self.g.kind == 'penalty':
            return 'The play that won the penalty'
        kind = self.g.kind
        if seq is not None and kind in ('counter_attack', 'high_turnover') and seq.counter() is None:
            kind = None
        return {'counter_attack': 'The counter-attack', 'high_turnover': 'The ball won back and the attack'}.get(kind, 'The attack')

    def _writing(self, moments, sections):
        """voice.audit over what the coach reads (the popups and the sections): sentences carrying a raw label, a measurement, a
        robotic phrase or nothing specific to this goal, for the technical details and the tests."""
        from . import voice as vc
        prose = [m['popup'].get(k) for m in moments for k in ('what', 'why', 'better', 'other') if m['popup'].get(k)]
        prose += [sections.get('overview') or '']+[x for k in ('howStarted', 'howDeveloped', 'decisive', 'scoringWell', 'concedingImprove')
                                                   for x in sections.get(k) or []]
        found = vc.audit(prose)
        return {'checked': len(prose), 'counts': {k: len(v) for k, v in found.items()}, 'flags': {k: v[:8] for k, v in found.items() if v}}

    def record(self):
        if self.team is None:
            return {'version': VERSION, 'state': 'unavailable', 'notes': ['Which team scored is not known: no review.']}
        if self.v3 is not None:
            return self._record_v3()
        groups = self.groups()
        chosen = self.select(groups)
        moments = [self._moment(k, gr) for k, gr in enumerate(chosen)]
        member_ids = {}
        for gr, m in zip(chosen, moments):
            for x in gr['members']:
                member_ids[id(x)] = m['id']
        # findings: one per group (a mixed or two-sided moment counts once per side)
        positive, improvement, technical, tactical = [], [], [], []
        for gr in sorted(groups, key=lambda gr: gr['t']):
            if gr['t'] < self.window['t0']-.05:
                continue                                  # before the reviewed window: not this review's finding
            for c in gr['members']:
                if c is not gr['primary'] and c is not gr['other']:
                    continue
                f = self._finding(c, member_ids.get(id(c)))
                if gr['mixedWith'] is not None and c is gr['primary']:
                    f['classification'], f['label'] = 'MIXED', CATEGORIES['MIXED']['label']
                pol = CATEGORIES[f['classification']]['polarity']
                if pol == 'positive':
                    positive.append(f)
                elif pol == 'negative' or (c['side'] == 'conceding' and c['category'] == 'UNDETERMINED'):
                    improvement.append(f)
                if f['classification'] in TECHNICAL or f['classification'] == 'MIXED':
                    technical.append(f)
                if f['classification'] in TACTICAL or f['classification'] == 'MIXED':
                    tactical.append(f)
        factors = self._factors(chosen, moments, groups)
        w = self.window
        replay = {'start': w['t0'], 'end': w['t1'], 'autoPause': True, 'leadS': 2.0,
                  'segments': [{'t0': w['t0'], 't1': w['t1'], 'label': self._attack_label()}]
                  + ([{'t0': w['kick']['t0'], 't1': w['kick']['t1'], 'label': 'The penalty kick'}] if w.get('kick') else []),
                  'pauses': [{'id': m['id'], 't': m['t'], 'seek': m['seek'], 'frame': m['frame']} for m in moments],
                  'goal': round(float(self.g.t_in), 2)}
        summary = self._summary(moments, positive, improvement, factors)
        out = {'version': VERSION, 'state': 'ready', 'goalId': f"goal-{self.g.t:.1f}", 'sourceGoalTimestamp': round(self.g.t, 2),
               'ballInEstimate': round(float(self.g.t_in), 2), 'kind': self.g.kind, 'scoringTeam': self.team, 'concedingTeam': self.opp,
               'reviewStart': w['t0'], 'reviewEnd': w['t1'], 'window': w, 'windowSeconds': self.window_s,
               'coachingLevel': {'band': self.band, 'level': self.level}, 'parts': self.parts, 'stoppages': self.stoppages,
               'sequence': self.seq, 'keyMoments': moments, 'technicalFindings': technical, 'tacticalFindings': tactical,
               'positiveFindings': positive, 'improvementFindings': improvement, 'factors': factors, 'summary': summary,
               'replayConfiguration': replay, 'reviewStatus': 'system', 'actions': self.action_records(), 'audit': self.audit(),
               'candidates': len(self.cands), 'notes': self._notes(moments)}
        if self.v3_error:
            out['notes'].insert(0, f"The full-sequence analysis did not run ({self.v3_error}); these moments come from the "
                                   f"simpler ball-action layer.")
        return out

    def _factors(self, chosen, moments, groups):
        by = {id(gr): m for gr, m in zip(chosen, moments)}

        def word(gr):
            p = gr['primary']
            m = by.get(id(gr))
            return {'title': m['title'] if m else p['title'], 'classification': m['classification'] if m else p['category'],
                    'side': p['side'], 't': round(p['t'], 2), 'clock': self.clock(p['t']), 'moment': m['id'] if m else None}
        inside = [gr for gr in groups if gr['t'] >= self.window['t0']-.05]      # factors of the reviewed window only
        cause = max((gr for gr in inside if gr['role'] == 'cause'), key=lambda gr: gr['score'], default=None)
        dec = max((gr for gr in inside if gr['role'] == 'decisive' and gr is not cause), key=lambda gr: gr['score'], default=None)
        fin = max((gr for gr in inside if gr['role'] == 'outcome'), key=lambda gr: gr['score'], default=None)
        primary = cause or dec
        secondary = dec if cause is not None else None
        out = {'primary': word(primary) if primary else None, 'secondary': word(secondary) if secondary else None}
        if fin is not None:
            out['final'] = word(fin)
        elif self.g.kind == 'penalty':
            out['final'] = {'title': 'Penalty scored', 'classification': None, 'side': 'scoring', 't': round(float(self.g.t_in), 2),
                            'clock': self.clock(self.g.t_in), 'moment': None}
        else:
            who = self.st.striker
            out['final'] = {'title': 'The finish' + (f" by {self._label(who['pid'])} (the nearest tracked player)" if who else ''),
                            'classification': None, 'side': 'scoring', 't': round(float(self.g.t_strike or self.g.t_in), 2),
                            'clock': self.clock(self.g.t_strike or self.g.t_in), 'moment': None}
        return out

    def _summary(self, moments, positive, improvement, factors):
        tw, ow = self._tw(self.team), self._tw(self.opp)
        chain = [f"{m['clock']} {m['title'].lower()}" for m in moments]
        start = ''
        if self.seq:
            if self.seq.get('kind') == 'restart':
                start = f"Play restarted (the match state: {self.clock(self.seq['t0'])})"
            elif self.seq.get('kind') == 'set_piece':
                start = f"{tw} took a {self.seq.get('setPiece') or 'set piece'} at {self.clock(self.seq['t0'])}"
            else:
                start = f"{tw} {'won the ball' if self.seq.get('kind') == 'turnover' else 'had the ball'} at {self.clock(self.seq['t0'])}"
        end = ('scored the penalty' if self.g.kind == 'penalty' else 'scored') + f" at {self.clock(self.g.t_in)}"
        developed = '; '.join(x for x in [start] + chain if x) + f"; {tw} {end}."
        pos = [f for f in positive if f['side'] == 'scoring']
        imp = [f for f in improvement if f['side'] == 'conceding']
        conc_pos = [f for f in positive if f['side'] == 'conceding']
        well = ' '.join(f"{f['title']} ({f['clock']})." for f in pos[:3]) or 'Nothing the scoring team did stood out in the tracking beyond the goal itself.'
        errors = [f for f in imp if CATEGORIES[f['classification']]['polarity'] == 'negative']
        if errors:
            could = ' '.join(f"{f['title']} ({f['clock']}, {f['label'].lower()})." for f in errors[:3])
        elif 'organised_beaten' in self.notes or not imp:
            could = 'No clear defensive error was measured: the shape held and the attack beat it. Credit the attack.'
        else:
            could = ' '.join(f"{f['title']} ({f['clock']})." for f in imp[:2]) + ' Why is not measured: review it on the video.'
        if conc_pos:
            could += ' ' + ' '.join(f"Good: {f['title'].lower()} ({f['clock']})." for f in conc_pos[:1])
        counts = {}
        for m in moments:
            counts[m['classification']] = counts.get(m['classification'], 0)+1
        cls = ', '.join(f"{CATEGORIES[k]['label'].lower()} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1]))
        pointers = []
        for side, items in (('scoring', pos), ('conceding', errors or imp)):
            ptr = next((f['pointer'] for f in items if f.get('pointer')), None)
            if ptr:
                pointers.append({'side': side, 'team': self.team if side == 'scoring' else self.opp, 'text': ptr})
        return {'developed': developed, 'scoring': well, 'conceding': could,
                'classification': (f"Key moments: {cls}." if cls else 'No key moment had enough evidence to pause on.'),
                'pointers': pointers, 'scoringTeam': tw, 'concedingTeam': ow}

    def _notes(self, moments):
        out = []
        if self.window.get('trimmed'):
            tr = self.window['trimmed']
            out.append(f"The window starts at {self.clock(tr['at'])}: before it, {tr['why'] or 'unrelated footage'} (trimmed).")
        for s in self.stoppages:
            if s['kind'] == 'stoppage':
                out.append(f"{self.clock(s['t0'])}-{self.clock(s['t1'])}: ball out of play by the match state ({s['why'] or 'stoppage'}); its actions are not read.")
            else:
                out.append(f"{self.clock(s['t0'])}-{self.clock(s['t1'])}: the match state was unsure whether the ball was in play ({s['why'] or 'possible stoppage'}); read and labelled.")
        if self.seq and self.seq['startsBefore']:
            out.append(f"The attack began at {self.clock(self.seq['t0'])}, before the window: only its last {self.window_s:.0f} s are reviewed.")
        if len(moments) < 2:
            out.append('Fewer than two key moments had enough evidence to pause on.' if moments else 'No key moment had enough evidence to pause on.')
        out.append('No pass weight, foot contact, body orientation or intent is measured; a pass is never named as an assist.')
        return out


def gl_words(kind):
    from . import goals as gl
    w = gl.EPISODE_WORDS.get(kind, kind.replace('_', ' '))
    return w[:1].upper()+w[1:]


def _kind(cat):
    if cat in TECHNICAL:
        return 'technical'
    if cat in TACTICAL:
        return 'tactical'
    return 'other'


PAIRS = {frozenset(p) for p in (('loose_ball_lost', 'won_loose_ball'), ('interception', 'interception_won'),
                                 ('lost_recovery', 'won_recovery'), ('lost_duel', 'won_duel'), ('penalty_won', 'penalty_conceded'),
                                 ('space_strike', 'strike_not_closed'), ('cover_beaten', 'run_beyond'), ('cover_beaten', 'through_ball'),
                                 ('cover_beaten', 'line_break'), ('untracked_run', 'run_beyond'), ('possession_lost', 'won_loose_ball'),
                                 ('possession_lost', 'won_recovery'), ('possession_lost', 'won_duel'), ('possession_lost', 'interception_won'),
                                 ('loose_ball_lost', 'won_recovery'), ('loose_ball_lost', 'won_duel'))}


def _pair(a, b):
    return frozenset((a, b)) in PAIRS


def _pol(c):
    return CATEGORIES[c['category']]['polarity']


def _together(c, m):
    """Are two candidates one moment: the two sides of one event (close in time, sharing a player, a known pair, or
    both the decisive action), one player's breakdown (two errors of his close together), or the same point twice?"""
    dt = abs(c['t']-m['t'])
    if c['side'] != m['side']:
        shared = bool(set(c['players']+c['related']) & set(m['players']+m['related']))
        return ((dt <= PAIR_S+1e-6 and (shared or c['role'] == m['role'] == 'decisive'))
                or (dt <= PAIR_LONG_S+1e-6 and _pair(c['type'], m['type'])))
    if c['type'] == m['type']:
        return dt <= DISTINCT_S+1e-6
    return (bool(set(c['players']) & set(m['players'])) and dt <= BREAKDOWN_S+1e-6 and 'positive' not in (_pol(c), _pol(m))
            and 'negative' in (_pol(c), _pol(m)))


def _semantics(ev, cat, info):
    """The colour language on the drawn elements (the page maps them): 'good' (green/teal) or 'error' (amber/red) on the
    focus rings by their tone, 'observed' (solid) on runs and the ball's path, 'lane' on a passing line, 'exposed'
    (translucent amber) on a drawn space, 'suggested' (dashed) on a suggestion; and the legend of what is drawn."""
    kinds = []
    bad = 'caution' if info['tone'] in ('caution', 'neutral') else 'error'
    for layer in (ev['diagram']['elements'], ev['videoOverlay']['elements']):
        for el in layer:
            t = el.get('type')
            if t == 'focus':
                el['semantic'] = 'good' if el.get('tone') == 'strength' else bad
            elif t in ('arrow', 'ballPath'):
                el['semantic'] = 'observed'
            elif t == 'relation':
                el['semantic'] = 'lane' if el.get('kind') == 'support' else 'pressure'
            elif t == 'channel':
                el['semantic'] = 'space' if el.get('semantic') == 'space' else 'exposed'   # V4: the space a run attacked
            elif t in ('passLine', 'runMark'):
                el['semantic'] = 'lane' if t == 'passLine' else 'observed'
            elif t == 'defLine':
                el['semantic'] = 'line'
            elif t in ('suggestedZone', 'moveArrow'):
                el['semantic'] = 'suggested'
            else:
                continue
            if el['semantic'] not in kinds:
                kinds.append(el['semantic'])
    for x in (ev.get('follow') or {}).get('focus') or []:       # the rings followed through the moment, the same meaning
        x['semantic'] = 'good' if x.get('tone') == 'strength' else bad
    ev['legend'] = legend(kinds, info['tone'])
    ev['category'] = {'classification': cat, 'label': info['label'], 'tone': info['tone']}


LEGEND = {'good': 'good action (green-teal ring)', 'error': 'error to review (red ring)', 'observed': 'what happened (solid line)',
          'lane': 'passing line', 'pressure': 'nearest opponent', 'exposed': 'exposed space (amber area)',
          'suggested': 'coaching illustration (dashed)', 'space': 'space the run attacked (translucent area)',
          'line': 'defensive line at the pass (thin line)'}
CAUTION_WORDS = {'caution': 'error to review (amber ring)', 'neutral': 'involved, not classified (amber ring)'}


def legend(kinds, tone):
    """The legend of what a moment's annotation draws, worded for the moment's tone."""
    return [{'kind': k, 'label': CAUTION_WORDS.get(tone, CAUTION_WORDS['caution']) if k == 'caution' else LEGEND[k]}
            for k in kinds]


def review(goal, story, names, clock, band='intermediate', level=None, window_s=WINDOW_S):
    """The review record of one goals.Goal and its goal_story.Story (see the module doc)."""
    return Review(goal, story, names, clock, band, level, window_s).record()


# ---------------------------------------------------------------- coach corrections
def corrections_path(folder):
    return Path(folder)/'assembly'/'coaching'/CORRECTIONS_FILE


def load_corrections(folder):
    path = corrections_path(folder)
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if isinstance(data, dict) and isinstance(data.get('goals'), dict):
            return data
    except (OSError, ValueError):
        pass
    return {'version': 1, 'goals': {}}


_GOAL_ID = re.compile(r'^goal-\d{1,5}(\.\d)?$')
_MOMENT_ID = re.compile(r'^(gr-\d{1,5}(\.\d)?-\d{1,2}|manual-\d{1,4})$')
_PERSON = re.compile(r'^[A-Za-z0-9_\-?]{1,32}$')


def _text_field(v, n):
    if not isinstance(v, str):
        raise ValueError('text fields must be strings')
    v = v.strip()
    if not v or len(v) > n:
        raise ValueError(f'a text field must have 1 to {n} characters')
    return v


def apply_correction(store, body):
    """The store with one coach correction applied (validated; raises ValueError): body {goalId, momentId?, action, ...}:
    confirm / incorrect / remove / approve / reset (a moment, or approve the whole review without momentId), reclassify
    {classification}, retime {t}, players {players: [person id]}, text {title?, text}, add {t, classification, title,
    text, side, players?}."""
    if not isinstance(body, dict):
        raise ValueError('a correction is a JSON object')
    gid, action = body.get('goalId'), body.get('action')
    if not isinstance(gid, str) or not _GOAL_ID.match(gid):
        raise ValueError('goalId must be a goal id such as goal-507.9')
    if action not in CORRECTION_ACTIONS:
        raise ValueError(f"action must be one of {', '.join(CORRECTION_ACTIONS)}")
    goal = store['goals'].setdefault(gid, {'moments': {}, 'added': [], 'approved': False})
    now = time.strftime('%Y-%m-%dT%H:%M:%S')
    if action == 'approve' and not body.get('momentId'):
        goal['approved'], goal['approvedAt'] = True, now
        return store
    if action == 'add':
        t = body.get('t')
        if not _num(t) or t < 0:
            raise ValueError('t must be a time in seconds')
        cat = body.get('classification')
        if cat not in CATEGORIES:
            raise ValueError('classification must be one of ' + ', '.join(CATEGORIES))
        side = body.get('side')
        if side not in ('scoring', 'conceding'):
            raise ValueError('side must be scoring or conceding')
        players = body.get('players') or []
        if not (isinstance(players, list) and len(players) <= 4 and all(isinstance(p, str) and _PERSON.match(p) for p in players)):
            raise ValueError('players must be up to four person ids')
        n = 1+max([int(m['id'].split('-')[1]) for m in goal['added']] or [0])
        goal['added'].append({'id': f'manual-{n}', 't': round(float(t), 3), 'classification': cat, 'side': side,
                              'title': _text_field(body.get('title'), 80), 'text': _text_field(body.get('text'), 600),
                              'players': players, 'created': now})
        return store
    mid = body.get('momentId')
    if not isinstance(mid, str) or not _MOMENT_ID.match(mid):
        raise ValueError('momentId must be a key moment id')
    if mid.startswith('manual-') and action in ('remove', 'reset'):
        goal['added'] = [m for m in goal['added'] if m['id'] != mid]
        if not goal['moments'] and not goal['added'] and not goal.get('approved'):
            store['goals'].pop(gid, None)
        return store
    m = goal['moments'].setdefault(mid, {})
    if action == 'reset':
        goal['moments'].pop(mid, None)
        if not goal['moments'] and not goal['added'] and not goal.get('approved'):
            store['goals'].pop(gid, None)
        return store
    if action in ('confirm', 'incorrect', 'remove', 'approve'):
        m['status'] = {'confirm': 'confirmed', 'incorrect': 'incorrect', 'remove': 'removed', 'approve': 'approved'}[action]
        if action == 'incorrect' and body.get('note') is not None:
            m['note'] = _text_field(body.get('note'), 600)
    elif action == 'reclassify':
        if body.get('classification') not in CATEGORIES:
            raise ValueError('classification must be one of ' + ', '.join(CATEGORIES))
        m['classification'] = body['classification']
    elif action == 'retime':
        if not _num(body.get('t')) or body['t'] < 0:
            raise ValueError('t must be a time in seconds')
        m['t'] = round(float(body['t']), 3)
    elif action == 'players':
        players = body.get('players')
        if not (isinstance(players, list) and len(players) <= 4 and all(isinstance(p, str) and _PERSON.match(p) for p in players)):
            raise ValueError('players must be up to four person ids')
        m['players'] = players
    elif action == 'text':
        if body.get('title') is not None:
            m['title'] = _text_field(body.get('title'), 80)
        m['text'] = _text_field(body.get('text'), 600)
    m['updated'] = now
    return store


def save_corrections(folder, store):
    path = corrections_path(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(store, indent=1, sort_keys=True), encoding='utf-8')
    os.replace(tmp, path)


def correct(folder, body):
    """Apply one correction to the match's stored corrections and save them: the store."""
    with _LOCK:
        store = load_corrections(folder)
        apply_correction(store, body)
        save_corrections(folder, store)
        return store


def merge(rv, goal_store):
    """The review with the coach's corrections for its goal laid over it (the generated values kept under 'system'):
    removed moments stay listed with removed True, added moments come in with source 'coach'."""
    if not isinstance(rv, dict) or rv.get('state') != 'ready':
        return rv
    out = dict(rv)
    corr = goal_store or {}
    edits = corr.get('moments') or {}
    moments = []
    for m in rv.get('keyMoments') or []:
        e = edits.get(m['id'])
        if not e:
            moments.append(dict(m, review={'status': 'system'}))
            continue
        m2 = dict(m)
        system = {}
        if e.get('classification') in CATEGORIES:
            system['classification'] = m['classification']
            info = CATEGORIES[e['classification']]
            m2.update(classification=e['classification'], categoryLabel=info['label'], polarity=info['polarity'],
                      popup=dict(m['popup'], category=info['label'], categoryTitle=info['title'], tone=info['tone']))
            if isinstance(m.get('annotation'), dict):
                m2['annotation'] = _recoloured(m['annotation'], e['classification'])
        if _num(e.get('t')):
            system['t'], system['seek'], system['frame'] = m['t'], m.get('seek'), m.get('frame')
            m2['t'], m2['seek'], m2['frame'] = e['t'], e['t'], None     # the coach's time: the page seeks there
            m2['annotationStale'] = True                                # the drawing is of the generated frame
        if isinstance(e.get('players'), list):
            system['primaryPlayers'] = m['primaryPlayers']
            labels = {x['id']: x.get('label') or x['id'] for x in m.get('players') or []}
            m2['primaryPlayers'] = e['players']
            m2['popup'] = dict(m2['popup'], players=[labels.get(p, p) for p in e['players']])
        if e.get('text'):
            system['observed'] = m['observed']
            m2['observed'] = e['text']
            m2['popup'] = dict(m2['popup'], what=e['text'], title=e.get('title') or m2['popup']['title'])
            if e.get('title'):
                system['title'] = m['title']
                m2['title'] = e['title']
        m2['review'] = {'status': e.get('status') or 'edited', 'note': e.get('note'), 'updated': e.get('updated')}
        m2['removed'] = e.get('status') in ('removed', 'incorrect')
        if system:
            m2['system'] = system
        moments.append(m2)
    for a in corr.get('added') or []:
        info = CATEGORIES.get(a['classification'], CATEGORIES['UNDETERMINED'])
        from . import language as lg
        moments.append({'id': a['id'], 'source': 'coach', 't': a['t'], 'seek': a['t'], 'frame': None, 'clock': lg.clock(a['t']),
                        'outsideReplay': not in_replay(rv, a['t']), 'type': 'manual', 'classification': a['classification'],
                        'categoryLabel': info['label'], 'title': a['title'], 'side': a['side'], 'polarity': info['polarity'],
                        'primaryPlayers': a.get('players') or [], 'relatedPlayers': [], 'observed': a['text'],
                        'popup': {'category': info['label'], 'categoryTitle': info['title'], 'tone': info['tone'], 'title': a['title'],
                                  'players': a.get('players') or [], 'what': a['text'], 'why': None, 'pointer': None},
                        'review': {'status': 'added', 'updated': a.get('created')}, 'removed': False, 'annotation': None})
    moments.sort(key=lambda m: m['t'])
    out['keyMoments'] = moments
    live = [m for m in moments if not m.get('removed') and not m.get('outsideReplay')]
    out['replayConfiguration'] = dict(rv['replayConfiguration'], pauses=[{'id': m['id'], 't': m['t'], 'seek': m.get('seek'),
                                                                          'frame': m.get('frame')} for m in live])
    touched = bool(edits) or bool(corr.get('added'))
    out['reviewStatus'] = 'approved' if corr.get('approved') else ('reviewed' if touched else 'system')
    return out


def _recoloured(ann, cat):
    """A moment's annotation drawn for another classification (a coach's): ring semantics, legend and category."""
    import copy
    info = CATEGORIES[cat]
    out = copy.deepcopy(ann)                          # never the generated record itself
    _semantics(out, cat, info)
    return out


def in_replay(rv, t):
    """Is t inside one of the review's replay segments (a second of slack)?"""
    segs = ((rv or {}).get('replayConfiguration') or {}).get('segments') or []
    return any(s['t0']-1.0 <= t <= s['t1']+1.0 for s in segs)


def check_add(rv, body):
    """Refuse a coach-added moment outside the review's replay (raises ValueError)."""
    if isinstance(body, dict) and body.get('action') == 'add' and _num(body.get('t')) and rv and not in_replay(rv, body['t']):
        segs = rv['replayConfiguration']['segments']
        raise ValueError('an added moment must be inside the replay: ' + ', '.join(f"{s['t0']:.1f}-{s['t1']:.1f} s" for s in segs))


def with_corrections(report, folder):
    """A key-moments report with every goal review's corrections merged (the stored report itself is not changed)."""
    if not isinstance(report, dict) or not isinstance(report.get('goals'), dict):
        return report
    store = load_corrections(folder)
    if not store['goals']:
        return report
    out = dict(report)
    goals = dict(report['goals'])
    for group in ('scored', 'conceded'):
        items = []
        for g in goals.get(group) or []:
            if isinstance(g, dict) and isinstance(g.get('review'), dict):
                g = dict(g, review=merge(g['review'], store['goals'].get(g.get('id'))))
            items.append(g)
        goals[group] = items
    out['goals'] = goals
    return out
