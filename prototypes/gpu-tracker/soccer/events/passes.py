"""Passes that made chances: each shot's SERVICE (the pass it came from: a key pass, or an assist when the shot scored),
and the match's IMPORTANT PASSES. Read from the action layer (soccer/moments/actions.py: control spells at players'
feet and the transfers between them at 5 Hz), never from the video again.

SERVICE (Opta's definitions). A key pass is the final pass to a team-mate who then shoots without scoring; the pass
before a goal is an assist. The service of a shot by team X struck at ts:
  - the shot's control spell: the spell of team X covering the strike or ending at most CTRL_S before it (the shooter
    on the ball). The pass that led to it (the transfer into that spell) is the service when it is a pass between two
    different team-mates (actions 'pass') ending at most SERVICE_S before the strike with the ball kept in between;
  - a first-time shot (nobody of team X on the ball in the CTRL_S before the strike): the last spell of a team-mate of
    the shooter ending at most FIRST_TIME_S before the strike, with nobody of the other team on the ball since, the
    ball travelling PASS_MIN_M or more from it to the shot's place; when that last spell was the shooter's own, the
    pass into it;
  - a hand-over the action layer left 'unclear' (two team-mates' tracks, the flight or their separation not seen)
    counts as the pass when the ball travelled PASS_MIN_M or more (its evidence 'inferred');
  - nothing else: a shot after a dribble from the team's own regain, a rebound, a set piece taken straight at goal.
An ASSIST needs a goal and none of the exclusions of the usual definitions: no assist for an own goal, a penalty, a
goal straight from a free kick or a corner, the rebound of a save, a post or a block (another shot of the team between
the pass and the goal's strike), or after the other team had the ball in between. There is no time limit beyond the
possession itself (the pass is the last one, however long the scorer then carried the ball), except that a pass whose
reception the tracking did not see cannot be one.

IMPORTANT PASSES. Every completed pass of a team in its attacking half (the reception at least half the length from its
own goal), scored by what it did, each part from 0 to 1 and the weights saying how much it counts (a ranking, not a
probability; the parts are shown beside it):
    chance     .40   the xG of the shot it led to (the same possession, SHOT_AFTER_S), else the location xG of the
                     reception place (what a shot from there is worth), over CHANCE_FULL
    bypassed   .25   opponents (outfield) who were between the ball and their goal at the release and not at the
                     reception, over BYPASS_FULL
    broke_line .15   1 when the receiver was beyond the opponents' last outfield line (or in the penalty area) at the
                     reception and the passer was not
    space      .10   the nearest opponent's distance to the receiver at the reception, over SPACE_FULL metres
    progress   .10   metres gained towards the goal, over PROGRESS_FULL
The top passes of each team are listed (TOP_N), each with its time, passer, receiver, start and end, what it led to and
a sentence saying why it ranks.
"""
import math

import numpy as np

from soccer import xg as xgm

CTRL_S = .6
SERVICE_S = 6.0
FIRST_TIME_S = 4.0
PASS_MIN_M = 4.0
SHOT_AFTER_S = 12.0
TOP_N = 6
WEIGHTS = {'chance': .40, 'bypassed': .25, 'broke_line': .15, 'space': .10, 'progress': .10}
CHANCE_FULL = .30
BYPASS_FULL = 4.0
SPACE_FULL = 6.0
PROGRESS_FULL = 30.0
BOX_DEPTH, BOX_HALF = 16.5, 20.16
MIN_IMPORTANCE = .25        # a pass scored lower than this is not listed as important


def _ball(A, data, s):
    b = A.ball(s)
    if b is None:
        v = data.ball[s]
        if np.all(np.isfinite(v)):
            b = (float(v[0]), float(v[1]))
    return b


def control_near(A, team, s, slack):
    """The control spell of `team` covering sample s or ending at most `slack` samples before it, or None."""
    c = A.carrier_at(s, slack=slack)
    if c is not None and c.team == team:
        return c
    best = None
    for k in A.controls:
        if k.t0 > float(A.data.t[s]):
            break
        if k.team == team and k.s1 <= s and s-k.s1 <= slack:
            best = k
    return best


def _last_control_before(A, t, max_gap):
    best = None
    for k in A.controls:
        if k.t1 > t:
            break
        if t-k.t1 <= max_gap:
            best = k
    return best


def service(A, data, shot, shooter_pid=None):
    """(transfer-like dict or None, reason) of the pass that set up a shot (see the module doc)."""
    team, ts = shot['team'], float(shot['t'])
    s = data.sample_at(ts)
    dt = float(np.median(np.diff(data.t))) if data.samples > 1 else .2
    slack = max(1, int(round(CTRL_S/dt)))
    c = control_near(A, team, s, slack)
    if c is not None and (shooter_pid is None or c.pid == shooter_pid or abs(c.t1-ts) <= CTRL_S):
        tr = A.before.get(c.index)
        if tr is None:
            return None, 'no pass into the shooter was seen'
        if tr.turnover or tr.a.team != team:
            return None, 'the shooter won the ball from the other team'
        if tr.kind == 'unclear' and tr.a.pid != tr.b.pid and tr.travel >= PASS_MIN_M:
            pass                                       # two team-mates, the ball travelled: a pass the layer could not confirm
        elif tr.kind != 'pass':
            return None, f'the ball came to the shooter by a {tr.kind}' if tr.kind != 'carry' else 'the shooter carried the ball'
        if ts-tr.b.t0 > SERVICE_S and tr.b.t0 < ts:
            # the pass is still the last one: no time limit inside the possession (Opta), only a reception seen
            pass
        a, b = _ball(A, data, tr.a.s1), _ball(A, data, tr.b.s0)
        return {'passer': tr.a.pid, 'receiver': tr.b.pid, 't': tr.a.t1, 'tReceive': tr.b.t0, 'start': a, 'end': b,
                'kind': 'pass', 'evidence': 'inferred' if tr.kind == 'unclear' else tr.evidence, 'firstTime': False}, 'pass'
    # a first-time shot: the last team-mate's spell before the strike
    k = _last_control_before(A, ts, FIRST_TIME_S)
    if k is None or k.team != team:
        return None, 'nobody of the team was seen on the ball just before the shot'
    if shooter_pid is not None and k.pid == shooter_pid:
        # the shooter's own spell just before the strike: the pass into it, if one
        tr = A.before.get(k.index)
        if tr is None or tr.turnover or tr.a.team != team or tr.a.pid == tr.b.pid:
            return None, 'the shooter had the ball before: no pass into it was seen'
        if not (tr.kind == 'pass' or (tr.kind == 'unclear' and tr.travel >= PASS_MIN_M)):
            return None, f'the ball came to the shooter by a {tr.kind}'
        a, b = _ball(A, data, tr.a.s1), _ball(A, data, tr.b.s0)
        return {'passer': tr.a.pid, 'receiver': tr.b.pid, 't': tr.a.t1, 'tReceive': tr.b.t0, 'start': a, 'end': b,
                'kind': 'pass', 'evidence': 'inferred' if tr.kind == 'unclear' else tr.evidence, 'firstTime': False}, 'pass'
    a = _ball(A, data, k.s1)
    place = (shot.get('x'), shot.get('y'))
    if a is None or place[0] is None or math.hypot(place[0]-a[0], place[1]-a[1]) < PASS_MIN_M:
        return None, 'the ball did not travel from a team-mate to the shooter'
    return {'passer': k.pid, 'receiver': shooter_pid, 't': k.t1, 'tReceive': ts, 'start': a, 'end': (place[0], place[1]),
            'kind': 'pass', 'evidence': 'inferred', 'firstTime': True}, 'first-time'


def opponents(A, data, team, s):
    other = 'B' if team == 'A' else 'A'
    return A.people_at(s, other, outfield=True)


def _depth(engine, team, x, s):
    ctx = engine.ctx.get(team)
    if ctx is None or ctx.dir[s] == 0:
        return None
    return float(ctx.depth(x, s))


def pass_parts(A, data, engine, team, s0, s1, start, end, receiver_pid, chance):
    """The importance parts of a pass released at sample s0 from `start` and received at s1 at `end` (see the module
    doc): {chance, bypassed, broke_line, space, progress} raw values and the weighted score."""
    L = float(data.length)
    d0, d1 = _depth(engine, team, start[0], s0), _depth(engine, team, end[0], s1)
    if d0 is None or d1 is None:
        return None
    opp0 = opponents(A, data, team, s0)
    opp1 = opponents(A, data, team, s1)
    goal_side0 = {p for p, x, y, _, _ in opp0 if (_depth(engine, team, x, s0) or 0) > d0}
    goal_side1 = {p for p, x, y, _, _ in opp1 if (_depth(engine, team, x, s1) or 0) > d1}
    seen1 = {p for p, *_ in opp1}
    bypassed = len([p for p in goal_side0 if p in seen1 and p not in goal_side1])
    last0 = max([_depth(engine, team, x, s0) or 0 for _, x, _, _, _ in opp0], default=None)
    last1 = max([_depth(engine, team, x, s1) or 0 for _, x, _, _, _ in opp1], default=None)
    ctx = engine.ctx.get(team)
    lat1 = float(ctx.lateral(end[1], s1)) if ctx is not None else 0.0
    in_box = d1 >= L-BOX_DEPTH and abs(lat1) <= BOX_HALF
    broke = bool((last1 is not None and d1 > last1 and not (last0 is not None and d0 > last0)) or in_box)
    space = None
    if receiver_pid is not None:
        rp = A.near_pos(receiver_pid, s1)
        if rp is not None and opp1:
            space = min(math.hypot(x-rp[0], y-rp[1]) for _, x, y, _, _ in opp1)
    progress = d1-d0
    parts = {'chance': chance, 'bypassed': bypassed, 'brokeLine': broke, 'space': space, 'progress': progress, 'inBox': bool(in_box)}
    score = (WEIGHTS['chance']*min(1.0, (chance or 0.0)/CHANCE_FULL) + WEIGHTS['bypassed']*min(1.0, bypassed/BYPASS_FULL)
             + WEIGHTS['broke_line']*(1.0 if broke else 0.0) + WEIGHTS['space']*min(1.0, (space or 0.0)/SPACE_FULL)
             + WEIGHTS['progress']*max(0.0, min(1.0, progress/PROGRESS_FULL)))
    return parts, score


def location_xg(x, y, goal_x, width, model=None):
    dist, angle = xgm.geometry(x, y, goal_x, width)
    p = xgm.predict({'dist': dist, 'angle': angle, 'head': None, 'cross': None, 'direct_fk': 0, 'counter': None},
                    model=model, place=(x, y, goal_x, width))
    return p['xg'] if p else None


def why(parts, led_to):
    bits = []
    if led_to:
        bits.append(led_to)
    if parts['bypassed']:
        bits.append(f"took {parts['bypassed']} {'opponent' if parts['bypassed'] == 1 else 'opponents'} out of the game")
    if parts['brokeLine']:
        bits.append('found a team-mate in the penalty area' if parts['inBox'] else 'got in behind the last line')
    if parts['space'] is not None and parts['space'] >= 4.0:
        bits.append(f"the receiver had {parts['space']:.0f} m of space")
    if parts['progress'] >= 15:
        bits.append(f"{parts['progress']:.0f} m towards goal")
    text = '; '.join(bits)
    return (text[:1].upper()+text[1:]+'.') if text else ''


CROSS_WIDE_M = BOX_HALF       # a cross: played from wider than the penalty area ...
FINAL_THIRD = 2/3             # ... in the final third, into the penalty area
CUTBACK_LINE_M = 8.0          # a cut-back: from this close to the goal line, played back away from it
THROUGH_MIN_M = 5.0
REBOUND_GAP_S = .3


def pass_type(start, end, goal_x, L, W, broke):
    """'cross' | 'cutback' | 'through_ball' | 'pass' of a pass from start to end towards the goal on goal_x."""
    if start is None or end is None:
        return 'pass'
    d0, d1 = abs(goal_x-start[0]), abs(goal_x-end[0])
    in_box_end = d1 <= BOX_DEPTH and abs(end[1]-W/2) <= BOX_HALF
    if d0 <= L*(1-FINAL_THIRD) and abs(start[1]-W/2) > CROSS_WIDE_M and in_box_end:
        return 'cross'
    if d0 <= CUTBACK_LINE_M and d1 > d0+2.0 and in_box_end:
        return 'cutback'
    if broke and d0-d1 >= THROUGH_MIN_M:
        return 'through_ball'
    return 'pass'


def _person(F, data, pid):
    if pid is None or pid < 0 or pid >= len(data.people):
        return None
    p = data.people[pid]
    return {'pid': int(pid), 'id': p.get('id'), 'label': p.get('display') or None, 'team': p.get('team')}


def shot_services(A, data, engine, F, shots, chances, rebound_from=None):
    """One entry per shot (the order of `shots`): {'t', 'team', 'kind': 'assist' | 'key_pass' | None, 'pass'
    (passer, receiver, t, tReceive, start, end, type, firstTime, evidence) or None, 'why'} (see the module doc).
    rebound_from: the shots that make a later one a rebound (default `shots` themselves; for the possible shots, the
    counted ones, so a possible shot's pass does not hang on another unconfirmed strike)."""
    L, W = float(data.length), float(data.width)
    out = []
    for r, c in zip(shots, chances):
        att = (r.get('kicker') or {}).get('att') or {}
        pid = att.get('pid')
        pid = int(pid) if pid is not None and int(pid) >= 0 else None
        entry = {'t': round(float(r['t']), 2), 'team': r['team'], 'kind': None, 'pass': None, 'why': ''}
        if c and c.get('how') == 'penalty':
            entry['why'] = 'a penalty: no pass sets one up'
            out.append(entry)
            continue
        if c and c.get('how') == 'free_kick':
            entry['why'] = 'a shot straight from a free kick'
            out.append(entry)
            continue
        svc, why = service(A, data, r, shooter_pid=pid)
        if svc is None:
            entry['why'] = why
            out.append(entry)
            continue
        if svc.get('passer') is not None and svc['passer'] == pid:
            entry['why'] = 'the shooter had the ball before: no pass'
            out.append(entry)
            continue
        pool = shots if rebound_from is None else rebound_from
        prev = [q for q in pool if q is not r and q['team'] == r['team'] and float(svc['t'])-.2 <= float(q['t']) < float(r['t'])-REBOUND_GAP_S]
        if prev:
            entry['why'] = f"a rebound: the team shot at {float(prev[-1]['t']):.1f} s after the pass"
            out.append(entry)
            continue
        gx = float(r['gx'])
        s0, s1 = data.sample_at(float(svc['t'])), data.sample_at(float(svc['tReceive']))
        parts = pass_parts(A, data, engine, r['team'], s0, s1, svc['start'] or (r['x'], r['y']), svc['end'] or (r['x'], r['y']),
                           svc.get('receiver'), c.get('xg') if c else None)
        broke = bool(parts and parts[0]['brokeLine'])
        kind = 'assist' if r.get('outcome') == 'goal' else 'key_pass'
        entry.update(kind=kind, why='the last pass before the goal' if kind == 'assist' else 'the last pass before the shot')
        entry['pass'] = {'passer': _person(F, data, svc.get('passer')), 'receiver': _person(F, data, svc.get('receiver') if svc.get('receiver') is not None else pid),
                         't': round(float(svc['t']), 2), 'tReceive': round(float(svc['tReceive']), 2),
                         'start': None if svc['start'] is None else [round(v, 1) for v in svc['start']],
                         'end': None if svc['end'] is None else [round(v, 1) for v in svc['end']],
                         'type': pass_type(svc['start'], svc['end'], gx, L, W, broke), 'firstTime': svc['firstTime'],
                         'evidence': svc['evidence']}
        out.append(entry)
    return out


def important(A, data, engine, F, shots, chances, top_n=TOP_N):
    """{'A': [...], 'B': [...]}: each team's TOP_N completed passes in its attacking half by importance (see the module
    doc), each {t, tReceive, team, passer, receiver, start, end, type, score, parts, ledTo, why}."""
    L, W = float(data.length), float(data.width)
    shot_at = [(float(r['t']), r['team'], (c or {}).get('xg'), r.get('outcome')) for r, c in zip(shots, chances)]
    cands = {'A': [], 'B': []}
    for tr in A.transfers:
        if tr.kind != 'pass' or tr.turnover or tr.a.team != tr.b.team or tr.a.team not in ('A', 'B') or tr.a.pid == tr.b.pid:
            continue
        team = tr.a.team
        s0, s1 = tr.a.s1, tr.b.s0
        start, end = _ball(A, data, s0), _ball(A, data, s1)
        if start is None or end is None:
            continue
        d1 = _depth(engine, team, end[0], s1)
        if d1 is None or d1 < L/2:
            continue
        t1 = float(tr.b.t0)
        gx = F.goal_of(team, t1)
        if gx is None:
            continue
        led = [x for x in shot_at if x[1] == team and t1-.5 <= x[0] <= t1+SHOT_AFTER_S]
        seq_b = A.seq_of_control.get(tr.b.index)
        if led and seq_b is not None:
            # the shot must come in the same possession: no other team's control between the reception and the shot
            led = [x for x in led if all(k.team == team for k in A.controls if t1 <= k.t0 <= x[0])]
        chance_v = max((x[2] or 0.0) for x in led) if led else location_xg(end[0], end[1], gx, W)
        parts = pass_parts(A, data, engine, team, s0, s1, start, end, tr.b.pid, chance_v)
        if parts is None:
            continue
        parts, score = parts
        led_to = None
        if led:
            x = max(led, key=lambda x: x[2] or 0.0)
            led_to = 'led to a goal' if x[3] == 'goal' else f"led to a shot ({x[2]:.2f} xG)" if x[2] is not None else 'led to a shot'
        cands[team].append({'t': round(float(tr.a.t1), 2), 'tReceive': round(t1, 2), 'team': team,
                            'passer': _person(F, data, tr.a.pid), 'receiver': _person(F, data, tr.b.pid),
                            'start': [round(v, 1) for v in start], 'end': [round(v, 1) for v in end],
                            'type': pass_type(start, end, gx, L, W, parts['brokeLine']), 'score': round(score, 3),
                            'parts': {k: (round(v, 2) if isinstance(v, float) else v) for k, v in parts.items()},
                            'ledTo': led_to, 'why': why(parts, led_to)})
    out = {}
    for team, xs in cands.items():
        xs = sorted((x for x in xs if x['score'] >= MIN_IMPORTANCE), key=lambda x: -x['score'])
        out[team] = sorted(xs[:top_n], key=lambda x: x['t'])
        for k, x in enumerate(sorted(out[team], key=lambda x: -x['score'])):
            x['rank'] = k+1
    return out
