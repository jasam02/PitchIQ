"""Shared helpers of the V5 action detectors (offball, pressing, ballwin, transition): passing lanes, the opponents'
lines, space, what the camera saw, evidence levels and the V5 episode record.

A V5 episode is a V2 episode (detectors/__init__.py) plus what the coaching-value gate (value.py) and the words
(coach_words.py) need:
    v5            True
    dimension     attacking_movement / defensive_action / transition / passing_support / positional_coordination /
                  decision_making (the report's diversity is over these)
    taxonomy      the coaching class shown to the coach ('Intelligent run into space', 'Unsupported pressing', ...)
    action        {'type', 'evidence'}: the observable action (a run, a press, a ball won, a recovery run ...)
    context       {'ball', 'carrierEvidence', 'view'}: what was known around it ('observed' / 'inferred' / 'none')
    consequence   {'type', 'observed', 'strength'}: what the action changed (an option created, the ball won, the
                  attack slowed, space exposed ...); strength 0..1 is ordinal, never a probability
    decision      {'quality', 'execution', 'outcome', 'class'}: decision quality, execution and outcome kept apart
                  (good_success / good_unrewarded / good_failed / poor_success / poor_failed / undetermined)
    evidence      {'level', 'reasons'}: how well the action was SEEN (presence, calibration, view, ball), apart from
                  'interpretation' (how sure the tactical reading is)
    draw          drawing intents in pitch metres (trail, space, lane, ballPath, defLine, area), persons by group index
    facts         what the words name: persons as (group, index) into 'players', clock times, the numbers behind the
                  words (the numbers go to the technical details only)
Persons appear ONLY in 'players' (report._episode_ids turns them into match ids); everything else refers to them by
(group, index), so a cached episode survives a re-indexing.
"""
import math

import numpy as np

from .. import engine as en
from .. import geometry as geo
from . import common as cm

BALL_PASS_MS = 12.0         # a firm ground pass, for judging who could reach its line
REACH_SLACK_S = .25
BLOCK_M = 1.5               # an opponent this close to the line, in front of the passer: the lane is blocked
RECEIVER_CONTEST_M = 2.0    # an opponent this close to the receiver: the reception is contested
LINE_BAND_M = 8.0           # opponents this close in depth to the deepest one are its line
TRAIL_POINTS = 14


def other(team):
    return 'B' if team == 'A' else 'A'


def dist(a, b):
    return math.hypot(a[0]-b[0], a[1]-b[1])


def lane(A, team, s, a, b):
    """'open' / 'contestable' / 'blocked' for a ground pass by `team` from point a to point b at sample s, against the
    opponents seen then (outfield and goalkeeper): blocked when one stands within BLOCK_M of the line in front of the
    passer; contestable when one could reach a point of it before the ball (geometry.time_to_reach against the ball at
    BALL_PASS_MS with REACH_SLACK_S slack) or stands within RECEIVER_CONTEST_M of the receiver."""
    L = dist(a, b)
    if L < 1.0:
        return 'open'
    ux, uy = (b[0]-a[0])/L, (b[1]-a[1])/L
    state = 'open'
    for q, x, y, vx, vy in A.people_at(s, other(team), outfield=False):
        if math.hypot(x-b[0], y-b[1]) <= RECEIVER_CONTEST_M:
            state = 'contestable'
            continue
        along = (x-a[0])*ux+(y-a[1])*uy
        if along < 1.0 or along > L:
            continue
        perp = abs(-(x-a[0])*uy+(y-a[1])*ux)
        if perp <= BLOCK_M:
            return 'blocked'
        px, py = a[0]+ux*along, a[1]+uy*along
        if float(geo.time_to_reach(x, y, vx, vy, px, py)) <= along/BALL_PASS_MS+REACH_SLACK_S:
            state = 'contestable'
    return state


def nearest_opponent(A, team, s, x, y, outfield=False):
    """(pid, distance) of the nearest opponent of `team` to (x, y) at sample s, or (None, inf)."""
    best = (None, math.inf)
    for q, ox, oy, _, _ in A.people_at(s, other(team), outfield=outfield):
        d = math.hypot(ox-x, oy-y)
        if d < best[1]:
            best = (q, d)
    return best


def structure(A, team, s):
    """The opponents' shape as `team` attacks at sample s (team coordinates, outfield opponents in view): the deepest
    one's depth, the back band (within LINE_BAND_M of it) and the rest. None with fewer than three opponents seen."""
    opp = A.people_at(s, other(team))
    if len(opp) < 3:
        return None
    ctx = A.ctx[team]
    rows = [(q, float(ctx.depth(x, s)), float(ctx.lateral(y, s)), x, y) for q, x, y, _, _ in opp]
    deepest = max(r[1] for r in rows)
    back = [r for r in rows if r[1] >= deepest-LINE_BAND_M]
    rest = [r for r in rows if r[1] < deepest-LINE_BAND_M]
    return {'deepest': deepest, 'back': back, 'rest': rest, 'mid': max((r[1] for r in rest), default=None), 'n': len(rows)}


def between_two(st, depth, lateral, gap_min=4.0, gap_max=18.0):
    """The two back-band opponents a player at (depth, lateral) is between (on either side, gap_min..gap_max apart, the
    player level with or beyond the nearer of them), or None."""
    if st is None:
        return None
    left = [r for r in st['back'] if r[2] > lateral]
    right = [r for r in st['back'] if r[2] < lateral]
    if not left or not right:
        return None
    a = min(left, key=lambda r: r[2]-lateral)
    b = min(right, key=lambda r: lateral-r[2])
    gap = a[2]-b[2]
    if gap_min <= gap <= gap_max and depth >= min(a[1], b[1])-1.0:
        return a, b, gap
    return None


def view_disc(data, s, x, y, r=8.0):
    px, py = geo.disc_points(x, y, r)
    return geo.visible_share(data.view[s], px, py, data.length, data.width)


def view_segment(data, s, a, b, step=2.0):
    L = dist(a, b)
    k = max(2, int(L/step)+1)
    px = np.linspace(a[0], b[0], k)
    py = np.linspace(a[1], b[1], k)
    return geo.visible_share(data.view[s], px, py, data.length, data.width)


def presence(A, pids, s0, s1):
    """Share of samples s0..s1 in which every person of pids was seen."""
    n = ok = 0
    for s in range(max(0, s0), min(A.data.samples-1, s1)+1):
        n += 1
        ok += all(A.row(p, s) >= 0 for p in pids)
    return ok/n if n else 0.0


def evidence(A, s, pids, view, ball='observed', span=(10, 5)):
    """('high' / 'medium' / 'low', reasons): how well the action was seen - the people's presence around it (span =
    samples before / after the key), the key frame's calibration, the share of the area in view, the positions'
    uncertainty and what was known of the ball. Identity is not part of it: an unconfirmed player is named without a
    number (voice.py), the action is still seen."""
    d = A.data
    sig = []
    for p in pids:
        i = A.row(p, s)
        if i < 0:
            return 'low', ['person_not_seen_at_key']
        sig.append(float(d.sigma[i]))
    parts = {'presence': en.level_of(presence(A, pids, s-span[0], s+span[1]), .85, .65),
             'calibration': en.level_of(float(d.calibConf[s]), .8, .55),
             'view': en.level_of(view, .9, .75),
             'position': 'high' if (max(sig) if sig else 9) <= 1.0 else 'medium' if max(sig) <= 2.0 else 'low',
             'ball': {'observed': 'high', 'inferred': 'medium'}.get(ball, 'low')}
    level = en.lower(*parts.values())
    return level, [f'{k}_{v}' for k, v in parts.items() if v != 'high']


def identity_reasons(A, s, pids):
    """'identity_medium' / 'identity_low' when a person's identity was not well established (for the words only)."""
    d = A.data
    low = [float(d.idConf[A.row(p, s)]) for p in pids if A.row(p, s) >= 0]
    if not low:
        return []
    level = en.level_of(min(low), .8, .6)
    return [] if level == 'high' else [f'identity_{level}']


def trail(A, pid, s0, s1):
    """The person's observed path s0..s1 in pitch metres, at most TRAIL_POINTS points."""
    smp, x, y, _, _ = A.path(pid, s0, s1)
    if len(smp) < 2:
        return []
    keep = np.unique(np.linspace(0, len(smp)-1, min(TRAIL_POINTS, len(smp))).round().astype(int))
    return [[round(float(x[i]), 2), round(float(y[i]), 2)] for i in keep]


def ball_path(A, s0, s1):
    """The tracked ball's path s0..s1 (live, tracked samples with a pitch position only), pitch metres."""
    out = []
    for s in range(max(0, s0), min(A.data.samples-1, s1)+1):
        b = A.ball(s)
        if b and math.isfinite(b[0]) and math.isfinite(b[1]):
            out.append([round(b[0], 2), round(b[1], 2)])
    if len(out) > TRAIL_POINTS:
        keep = np.unique(np.linspace(0, len(out)-1, TRAIL_POINTS).round().astype(int))
        out = [out[i] for i in keep]
    return out


def window(t_key, t_start, t_end, before=(4.0, 12.0), after=(3.0, 8.0)):
    """(before, after) seconds for the moment player: from a little before the situation began to a little after its
    consequence, within the given bounds."""
    b = float(np.clip(t_key-t_start+2.0, *before))
    a = float(np.clip(t_end-t_key+1.5, *after))
    return round(b, 1), round(a, 1)


def phase(A, team, s):
    """The phase at the key time from the ball first ('ball': a control spell of either team covers it), else the
    possession record ('record', an estimate)."""
    q = A.sequence_at(s)
    if q is not None:
        return {'state': 'own' if q.team == team else 'opp', 'settled': True, 'confidence': 'high', 'source': 'ball'}
    info = cm.phase_info(A.ctx[team], s)
    info['source'] = 'record'
    return info


def danger(depth_to_goal):
    """An ordinal weight for where on the pitch (metres from the goal concerned)."""
    return 1.25 if depth_to_goal <= 30 else 1.1 if depth_to_goal <= 50 else 1.0


def episode(name, kind, team, category, t0, t1, s_key, t_key, before, after, players, roles, measures, *, dimension,
            taxonomy, action, context, consequence, decision, ev_level, ev_reasons, interpretation, draw, facts, zones=None,
            outcome=None, phase_=None, strength=1.0):
    """A V5 episode (see the module doc). `strength` is the detector's own ordinal weight (value.py makes the score)."""
    return {'detector': name, 'kind': kind, 'team': team, 'category': category,
            't0': round(float(t0), 3), 't1': round(float(t1), 3), 'tKey': round(float(t_key), 3), 'sKey': int(s_key),
            'before': before, 'after': after, 'players': players, 'roles': roles, 'measures': measures,
            'zones': zones or {}, 'phase': phase_ or {}, 'outcome': outcome or {}, 'reliability': ev_level,
            'interpretation': interpretation, 'reasons': ev_reasons, 'score': round(float(strength), 3),
            'v5': True, 'dimension': dimension, 'taxonomy': taxonomy, 'action': action, 'context': context,
            'consequence': consequence, 'decision': decision, 'evidence': {'level': ev_level, 'reasons': ev_reasons},
            'draw': draw, 'facts': facts}


def decision(quality, execution, outcome):
    """The decision record: quality 'good' / 'poor' / 'undetermined', execution 'successful' / 'unsuccessful' /
    'not_applicable' / 'unknown', outcome 'rewarded' / 'unrewarded' / 'success' / 'failure' / 'unknown'."""
    if quality == 'good':
        cls = 'good_success' if outcome in ('rewarded', 'success') else 'good_unrewarded' if outcome == 'unrewarded' \
            else 'good_failed' if outcome == 'failure' else 'undetermined'
    elif quality == 'poor':
        cls = 'poor_success' if outcome in ('rewarded', 'success') else 'poor_failed' if outcome == 'failure' else 'undetermined'
    else:
        cls = 'undetermined'
    return {'quality': quality, 'execution': execution, 'outcome': outcome, 'class': cls}
