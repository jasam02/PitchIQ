"""Corners (law 17), taken and awarded, from several signals: the ball placed still at a corner arc and then kicked
(soccer/events/restarts.py), the ball near a corner point still (soccer/attacking.py's 'ball' signal), a corner
layout (someone at a corner point with a crowd in that penalty area: 'layout'), the match state's CORNER_KICK events
('state'), and a shot that went out off a defender with a corner at that end after it ('shot').

TAKEN. A corner kick is counted with the match state's event, with two different signals, or with the ball placed
still at a corner arc for STILL_STRONG_S or more and then kicked (a throw-in by the flag is placed for less and has
no crowd). Signals within DEDUP_S are one corner. Its kick is the LAST kick of the ball at the arc among them (the
earlier ones were the ball walked to the arc or re-placed: checked by eye on BAR-RMA, where the first kick was a
set-up touch 7-16 s early on 5 of 12 corners) but not a touch more than KICK_SAME_S after the kick of a ball placed
for STILL_STRONG_S or more (the ball in play after the corner); a placed ball's kick when one is within KICK_SAME_S
before it. A kick after which the corner layout (the taker at the flag, the crowd in the box) forms again,
LAYOUT_AFTER_S or more later and before the corner's signals end (DEDUP_S after its first), with no play in between
(the match state not in play for BLIP_S or more), was a set-up touch too (a ball placed and then adjusted; with play
in between it was a corner and the layout is the next one's): the kick is when that layout last began (a broadcast shows the taker and the box
together when the corner is taken). No corner while the match state keeps the ball out of play for NO_RESTART_S or
more after the kick (play did not restart). The team is the one attacking that end in
the half; the side is the attacking team's left or right.
AWARDED. When the ball went out over the goal line: the end of the flight of the team's shot whose ball went out
for this corner (went out at that end, the next restart a corner, no corner of the team there in between); else the
start of the match state's stoppage before the kick (its out-of-play, restart and possible-stoppage spells, in-play
blips under BLIP_S included), at most AWARD_LOOK_S before; else unknown. The state declares a stoppage some seconds
late, so the delay is approximate (BAR-RMA by eye, 10 of 12 corners with a time: median error 7 s, at most 21 s). A QUICK corner is taken
QUICK_MIN_S..QUICK_S after it went out. CONSECUTIVE: the same team's corner at the same end CONSECUTIVE_S or less
before. SHORT (played short, not delivered into the box; whatever came of it): the first person to control the
ball after the kick, SHORT_S or sooner and more than SHORT_MIN_M from the corner point (not the taker), is a
team-mate, with the ball not deep in the penalty area (SHORT_BOX_M or more inside its lines), and the ball was not
seen deep in the penalty area in between; or the outcome below says short. The outcome:
soccer/attacking._corner_outcome (goal, shot, short, kept, cleared, unclear).
"""
import math

import numpy as np

from . import shots as sh

STILL_STRONG_S = 1.5
DEDUP_S = 25.0
KICK_SAME_S = 2.0           # a placed ball's kick this soon before the last ball kick is the same kick, timed better
LAYOUT_AFTER_S = 2.0        # the corner layout forming again this long or more after a kick: a set-up touch
SHORT_S = 5.0               # a corner played short is controlled this soon after the kick ...
SHORT_MIN_M = 3.0           # ... by someone this far or farther from the corner point (nearer: the taker's touch)
SHORT_BOX_M = 2.0           # 'deep in the penalty area': this far or farther inside its lines
NO_RESTART_S = 5.0
BLIP_S = 4.0
AWARD_LOOK_S = 90.0
QUICK_MIN_S = 3.0           # sooner than this after going out is not a real kick (the ball must be placed)
QUICK_S = 12.0
CONSECUTIVE_S = 90.0
CLIP_BEFORE_S, CLIP_AFTER_S = 5.0, 10.0


def candidates(F, data, state_events, still, shots, old_candidates):
    """[{t, src, corner, kick, still_s}] in time order (one per signal, each at its own time: old_candidates is
    soccer/attacking._corner_candidates(..., raw=True)[0])."""
    out = []
    for c in old_candidates:
        out.append({'t': float(c['t']), 'src': c['src'], 'corner': c.get('corner'), 'kick': c.get('kick', False),
                    'team': c.get('team')})
    for sp in still:
        if sp['kind'] == 'corner' and sp.get('kick_t') is not None:
            out.append({'t': float(sp['kick_t']), 'src': 'still', 'corner': sp['corner'], 'kick': True,
                        'still_s': float(sp['t1']-sp['t0'])})
    for s in shots:
        r = s.get('restartOwn')
        if r and r.get('kind') == 'corner' and s.get('outcome') in ('saved', 'blocked'):
            out.append({'t': float(r['t']), 'src': 'shot', 'corner': None, 'kick': False, 'shot_t': float(s['t'])})
    out.sort(key=lambda c: c['t'])
    return out


def group(cands):
    """Signals within DEDUP_S of a group's first are one corner."""
    groups = []
    for c in cands:
        if groups and c['t']-groups[-1]['t0'] <= DEDUP_S:
            groups[-1]['items'].append(c)
            continue
        groups.append({'t0': c['t'], 'items': [c]})
    return groups


def accepted(g):
    srcs = {c['src'] for c in g['items']}
    if 'state' in srcs:
        return True
    if len(srcs - {'shot'}) >= 2:
        return True
    return any(c['src'] == 'still' and c.get('still_s', 0) >= STILL_STRONG_S for c in g['items'])


def kick_of(g, bursts=None, played=None):
    """(the kick's time, the corner point or None, how: 'placed' | 'ball' | 'layout' | the signal) (see the module
    doc). bursts: {corner point: [[t0, t1]]} of the corner layout; played(a, b): whether play was on between a and b
    (in_play_between), None: not known."""
    items = g['items']
    kicks = [c for c in items if c['src'] in ('still', 'ball') and c.get('kick') and c.get('corner') is not None]
    point = next((c['corner'] for c in items if c.get('corner') is not None), None)
    if kicks:
        placed = [c['t'] for c in kicks if c['src'] == 'still' and c.get('still_s', 0.0) >= STILL_STRONG_S]
        if placed:                       # touches seconds after a placed ball's kick: the ball in play after the corner
            kicks = [c for c in kicks if c['t'] <= max(placed)+KICK_SAME_S]
        last = max(kicks, key=lambda c: c['t'])
        point = tuple(last['corner'])
        placed = [c for c in kicks if c['src'] == 'still' and tuple(c['corner']) == point and last['t']-KICK_SAME_S <= c['t'] <= last['t']]
        t, how = (max(c['t'] for c in placed), 'placed') if placed else (last['t'], 'ball')
        later = [b[0] for b in (bursts or {}).get(point, []) if t+LAYOUT_AFTER_S <= b[0] <= g['t0']+DEDUP_S]
        if later and not (played is not None and played(t, later[-1])):
            return float(later[-1]), point, 'layout'
        return t, point, how
    for src in ('state', 'layout', 'shot'):
        xs = [c for c in items if c['src'] == src]
        if xs:
            return xs[0]['t'], point, src
    return items[0]['t'], None, 'first'


def played_short(F, data, engine, t_kick, team, goal_x, point):
    """Whether the corner kicked at t_kick was played short (see the module doc)."""
    from soccer import attacking as sa
    if goal_x is None or point is None:
        return False
    A = engine.actions
    W = float(data.width)

    def deep(x, y):
        return abs(x-goal_x) <= sa.BOX_DEPTH-SHORT_BOX_M and abs(y-W/2) <= sa.BOX_HALF-SHORT_BOX_M
    first = b = None
    for k in A.controls:
        if k.t0 <= t_kick+.2:
            continue
        if k.t0-t_kick > SHORT_S:
            break
        bk = A.ball(k.s0) or A.ball(k.s1)
        if bk is None or math.hypot(bk[0]-point[0], bk[1]-point[1]) <= SHORT_MIN_M:
            continue
        first, b = k, bk
        break
    if first is None or first.team != team or deep(b[0], b[1]):
        return False
    o = F.oi
    return not any(deep(float(F.x[o[q]]), float(F.y[o[q]])) for q in F.seen_between(t_kick, first.t0))


def stoppage_start(S, t, look=AWARD_LOOK_S):
    """The start of the match state's stoppage that a restart at t ends: the first stoppage spell of the run of
    stoppage spells (in-play blips under BLIP_S before t included) that the moment just before t belongs to; None when
    play was on for BLIP_S or more just before t."""
    k = int(np.searchsorted(S.t0, t-.5, 'right'))-1
    first = None
    while k >= 0 and S.t1[k] >= t-look:
        if S.name[k] == 'IN_PLAY':
            if min(float(S.t1[k]), t)-S.t0[k] >= BLIP_S:
                break
        elif S.name[k] in ('HALFTIME', 'HYDRATION_BREAK'):
            break
        else:                                   # out of play, restart, possible stoppage, a replay
            first = k
        k -= 1
    return None if first is None else float(S.t0[first])


def in_play_between(S, a, b):
    """Whether the match state has play on for BLIP_S or more between a and b."""
    k = max(0, int(np.searchsorted(S.t0, a, 'right'))-1)
    while k < len(S.name) and S.t0[k] < b:
        if S.name[k] == 'IN_PLAY' and min(float(S.t1[k]), b)-max(float(S.t0[k]), a) >= BLIP_S:
            return True
        k += 1
    return False


def no_restart(S, t):
    """Whether the match state keeps the ball out of play (out of play, restart preparation) for NO_RESTART_S or more
    after t: play did not restart at t."""
    k = int(np.searchsorted(S.t0, t, 'right'))-1
    return 0 <= k < len(S.name) and S.name[k] in ('OUT_OF_PLAY', 'RESTART_PREPARATION') and S.t1[k]-t >= NO_RESTART_S


def awarded(S, t_kick, goal_x, shots=(), team=None, before=()):
    """{'t', 'source': 'shot' | 'state', 'shot_t'} or None: when the ball went out for the corner kicked at t_kick
    (see the module doc). before: the kick times of the team's earlier corners at that end."""
    best = None
    for r in shots:
        ro, fl = r.get('restartOwn'), r.get('flight') or {}
        if r.get('team') != team or not ro or ro.get('kind') != 'corner' or fl.get('t') is None or not sh.went_out(r):
            continue
        if goal_x is not None and abs(float(r['gx'])-goal_x) > 1.0:
            continue
        tf = float(fl['t'])
        if not 0 < t_kick-tf <= AWARD_LOOK_S or any(tf < b < t_kick for b in before):
            continue
        if best is None or tf > best[0]:
            best = (tf, float(r['t']))
    if best is not None:
        return {'t': round(best[0], 2), 'source': 'shot', 'shot_t': round(best[1], 2)}
    t0 = stoppage_start(S, t_kick)
    if t0 is not None and t_kick-t0 >= QUICK_MIN_S:
        return {'t': round(t0, 2), 'source': 'state', 'shot_t': None}
    return None


def _team_side(F, data, engine, t, point, items):
    """(team, side, goal_x): the team attacking the end of that corner point in the half (else the match state's team),
    and the side as the attacking team's left / right."""
    team, gx = None, None
    if point is not None:
        gx = F.L if point[0] > F.L/2 else 0.0
        team = F.attacker_of(gx, t)
    if team is None:
        team = next((c.get('team') for c in items if c.get('team') in ('A', 'B')), None)
        if team is not None and gx is None:
            gx = F.goal_of(team, t)
    side = None
    if team is not None and point is not None:
        ctx = engine.ctx.get(team)
        s = data.sample_at(t)
        if ctx is not None and ctx.dir[s] != 0:
            side = 'left' if float(ctx.lateral(point[1], s)) > 0 else 'right'
    return team, side, gx


def detect(T, data, engine, state, F, S, still, shots, ball=None):
    """[corner] in time order: {t (the kick), team, side, point, awarded {t, source, shot_t} or None, delay (s from
    out to kick), quick, consecutive, short, outcome, outcomeWhy, src (the signals), conf, window, debug}; and the
    rejected groups ([{t, src, why}]) for the debug output."""
    from soccer import attacking as sa
    ball = ball or sa._Ball(T)
    events = [e for e in S.events]
    old, bursts = sa._corner_candidates(ball, data, events, raw=True)
    cands = candidates(F, data, events, still, shots, old)
    out, rejected = [], []
    tier_shots = [{'t': float(r['t']), 'team': r['team'], 'tier': 'goal' if r.get('outcome') == 'goal' else 'likely'}
                  for r in shots]
    for g in group(cands):
        srcs = sorted({c['src'] for c in g['items']})
        if not accepted(g):
            rejected.append({'t': round(g['t0'], 2), 'src': srcs, 'why': 'one kind of evidence only'})
            continue
        t, point, how = kick_of(g, bursts, played=lambda a, b: in_play_between(S, a, b))
        team, side, gx = _team_side(F, data, engine, t, point, g['items'])
        if team is None:
            rejected.append({'t': round(t, 2), 'src': srcs, 'why': 'the attacking team is not known'})
            continue
        if S.at(t) in ('HALFTIME', 'HYDRATION_BREAK', 'NON_MATCH_FOOTAGE'):
            rejected.append({'t': round(t, 2), 'src': srcs, 'why': 'not match footage (a replay or the break)'})
            continue
        if no_restart(S, t):
            rejected.append({'t': round(t, 2), 'src': srcs, 'why': 'the match state kept the ball out of play after it'})
            continue
        aw = awarded(S, t, gx, shots=shots, team=team, before=[c['t'] for c in out if c['team'] == team and c['goalX'] == gx])
        delay = round(t-aw['t'], 1) if aw else None
        c = {'t': t, 'corner': point}
        oc, why = sa._corner_outcome(ball, data, engine, c, team, tier_shots, events)
        still_s = max([c_.get('still_s', 0.0) for c_ in g['items']] or [0.0])
        conf = .9 if 'state' in srcs else .6+.1*min(3, len(set(srcs)-{'shot'})-1)+(.1 if still_s >= STILL_STRONG_S else 0.0)
        out.append({'t': round(t, 2), 'team': team, 'side': side, 'goalX': gx,
                    'point': None if point is None else [round(point[0], 1), round(point[1], 1)],
                    'awarded': aw, 'delay': delay, 'quick': bool(delay is not None and QUICK_MIN_S <= delay <= QUICK_S),
                    'kickFrom': how,
                    'consecutive': False, 'short': bool(oc == 'short' or played_short(F, data, engine, t, team, gx, point)),
                    'outcome': oc, 'outcomeWhy': why,
                    'src': srcs, 'conf': round(min(.95, conf), 2), 'stillS': round(still_s, 1),
                    'window': {'t0': round(max(0.0, t-CLIP_BEFORE_S), 2), 't1': round(t+CLIP_AFTER_S, 2), 'key': round(t, 2)}})
    for k, c in enumerate(out):
        prev = next((p for p in reversed(out[:k]) if p['team'] == c['team'] and p['goalX'] == c['goalX']), None)
        if prev is not None and c['t']-prev['t'] <= CONSECUTIVE_S:
            c['consecutive'] = True
            c['after'] = prev['t']
    return out, rejected
