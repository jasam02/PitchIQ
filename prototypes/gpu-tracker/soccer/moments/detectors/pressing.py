"""V5 detector: pressing, judged by what it did.

A PRESS is a defender closing down an opponent who had the ball at their feet (actions.py control spell): from
APPROACH_FROM_M or farther to within PRESS_M inside APPROACH_S, closing at CLOSING_MS or faster on average. Standing
near the carrier is not a press (the defender must close the distance), and nothing is credited to a press that the
ball did not answer. What followed, within CONSEQUENCE_S of the pressure arriving:

    press_won          POSITIVE     the ball changed to the pressing team (by the presser, or by a team-mate while the
                                    presser was still within STILL_M of the carrier at the carrier's last touch: one
                                    coordinated action); a loss with no presser within UNFORCED_M in the UNFORCED_S
                                    before it was an unforced error and is never credited. Only a MEANINGFUL win
                                    (actions.py, 'what a win of the ball needs'): the ball seen through the change and
                                    the pressing team keeping it KEPT_S (5 s) or more; a win given back sooner is no
                                    'won the ball back' (amateur 2026-12-03 by eye: 3 of 4 such moments were a sighting
                                    or two of the ball beside the presser's team-mate, the carrier's team keeping it)
    press_forced_back  POSITIVE     the carrier's next pass or carry went BACK_M or more towards their own goal: the press
                                    stopped the ball going forward without winning it
    press_delayed      POSITIVE     the carrier kept the ball DELAY_MIN_S or more after the pressure arrived and gained under
                                    DELAY_PROGRESS_M towards goal in DELAY_S, while the pressing team got DELAY_RECOVERED or
                                    more players back goal-side of the ball: time bought for team-mates
    press_exposed      IMPROVEMENT  nobody covered behind the presser (no team-mate goal-side of the carrier within
                                    COVER_MIN_M..COVER_MAX_M inside COVER_ANGLE of the way to goal) and the ball then went
                                    BYPASS_M or more forward past the presser, the opponents keeping it, within BYPASS_S
    press_overcommit   IMPROVEMENT  two defenders within SECOND_M of the carrier while an opponent stood free (nobody
                                    within FREE_M) with an open lane, and the ball went to that free player and on
                                    forward BYPASS_M or more
A press with cover that was bypassed is not judged (the cover took over); one that changed nothing is routine. The
words never say the press CAUSED a turnover the positions cannot show: 'the pressure was on when ...'.
"""
import math
from collections import Counter

import numpy as np

from .. import actions as am
from . import v5base as vb

NAME = 'pressing'
APPROACH_FROM_M, PRESS_M, APPROACH_S, CLOSING_MS = 4.5, 2.5, 2.5, 2.0
MAX_CLOSING_MS = 9.0       # two players closing faster than this together: a track jump (geometry.VMAX is 7 m/s each)
LOOK_BACK_S = 2.0          # the approach may start while the ball is still travelling to the carrier
COVER_MIN_M, COVER_MAX_M, COVER_ANGLE = 4.0, 15.0, 50.0
SECOND_M = 3.0
CONSEQUENCE_S = 4.0
STILL_M = 4.0
UNFORCED_M, UNFORCED_S = 4.0, 1.5
BACK_M = 3.0
DELAY_S, DELAY_MIN_S, DELAY_PROGRESS_M, DELAY_RECOVERED = 3.0, 1.2, 2.0, 1
BYPASS_M, BYPASS_S = 8.0, 3.5
FREE_M, FREE_RANGE_M = 6.0, 20.0
VIEW_R, VIEW_MIN = 12.0, .75
SAMPLE_S = .2

STATS = Counter()


def _carrier_xy(A, c, s):
    p = A.near_pos(c.pid, s, within=1)
    return (p[0], p[1]) if p else None


def _approach(A, team, c, pid):
    """(s_a, s_p, closing m/s) of the first press of `pid` on control spell c, or None."""
    d = A.data
    s_lo = max(0, d.sample_at(c.t0-LOOK_BACK_S))
    look = int(round(APPROACH_S/SAMPLE_S))
    dist = {}
    for s in range(s_lo, c.s1+1):
        p = A.pos(pid, s)
        cx = _carrier_xy(A, c, s)
        if p and cx:
            dist[s] = math.hypot(p[0]-cx[0], p[1]-cx[1])
    for s in range(c.s0, c.s1+1):
        if s not in dist or dist[s] > PRESS_M:
            continue
        far = [k for k in range(max(s_lo, s-look), s) if k in dist and dist[k] >= APPROACH_FROM_M]
        if not far:
            return None                       # already close when the ball came: proximity, not a press
        k = far[-1]
        closing = (dist[k]-dist[s])/max(SAMPLE_S, float(d.t[s]-d.t[k]))
        if closing > MAX_CLOSING_MS:
            STATS['press_rejected_track_jump'] += 1      # faster than anyone runs: a jump of a track, not a press
            return None
        return (k, s, closing) if closing >= CLOSING_MS else None
    return None


def _goal_side_count(A, team, s, ball_depth):
    ctx = A.ctx[team]
    return sum(1 for q, x, y, _, _ in A.people_at(s, team) if float(ctx.depth(x, s)) < ball_depth-1.0)


def _cover(A, team, s, carrier, presser):
    """A team-mate of the presser goal-side of the carrier within the cover cone (pid) or None."""
    ctx = A.ctx[team]
    gx, gy = ctx.own_goal(s)
    vx, vy = gx-carrier[0], gy-carrier[1]
    pp = A.pos(presser, s)
    pd = float(ctx.depth(pp[0], s)) if pp else math.inf
    best = None
    for q, x, y, _, _ in A.people_at(s, team):
        if q == presser:
            continue
        dist = math.hypot(x-carrier[0], y-carrier[1])
        if not (COVER_MIN_M <= dist <= COVER_MAX_M):
            continue
        ang = vb_angle(x-carrier[0], y-carrier[1], vx, vy)
        if ang <= COVER_ANGLE and float(ctx.depth(x, s)) < pd:
            if best is None or dist < best[1]:
                best = (q, dist)
    return best[0] if best else None


def vb_angle(ux, uy, vx, vy):
    nu, nv = math.hypot(ux, uy), math.hypot(vx, vy)
    if nu == 0 or nv == 0:
        return 180.0
    return math.degrees(math.acos(max(-1.0, min(1.0, (ux*vx+uy*vy)/(nu*nv)))))


def _ball_depth(A, team, s):
    """The ball's depth in `team`'s coordinates at sample s: the tracked ball, else the carrier's position."""
    b = A.ball(s)
    if b is None:
        c = A.carrier_at(s)
        p = A.near_pos(c.pid, s) if c is not None else None
        b = (p[0], p[1]) if p else None
    return float(A.ctx[team].depth(b[0], s)) if b else None


def _consequence(A, team, c, presser, s_a, s_p):
    """(kind, details) of what followed the press (see the module doc), or (None, reason)."""
    d = A.data
    opp = vb.other(team)
    t_p = float(d.t[s_p])
    q = A.seq_of_control[c.index]
    carrier = _carrier_xy(A, c, s_p)
    cover = _cover(A, team, s_p, carrier, presser) if carrier else None
    second = [x for x, px, py, _, _ in A.people_at(s_p, team) if x != presser and carrier
              and math.hypot(px-carrier[0], py-carrier[1]) <= SECOND_M]
    # the ball won
    end = q.endTransfer
    if end is not None and end.b.team == team and t_p-.5 <= end.b.t0 <= t_p+CONSEQUENCE_S:
        last = end.a
        near = False
        for s in range(max(0, d.sample_at(last.t1-UNFORCED_S)), last.s1+1):
            cp = _carrier_xy(A, last, s)
            if cp is None:
                continue
            for x, px, py, _, _ in A.people_at(s, team):
                if math.hypot(px-cp[0], py-cp[1]) <= UNFORCED_M:
                    near = True
                    break
            if near:
                break
        if not near:
            return None, 'unforced_error'
        pp, cp = A.near_pos(presser, last.s1), _carrier_xy(A, last, last.s1)
        still = pp is not None and cp is not None and math.hypot(pp[0]-cp[0], pp[1]-cp[1]) <= STILL_M
        if end.b.pid != presser and not still:
            return None, 'turnover_not_linked'
        if not A.seen_between(end):
            return None, 'won_unseen'
        if not A.kept_for(end.b, am.KEPT_S):
            return None, 'won_not_kept'
        return 'press_won', {'transfer': end, 'cover': cover, 'second': second, 'byPresser': end.b.pid == presser}
    # the next thing the carrier did with the ball
    nxt = A.after.get(c.index)
    b0 = _ball_depth(A, opp, c.s1)
    if nxt is not None and not nxt.turnover and nxt.b.t0 <= t_p+CONSEQUENCE_S and b0 is not None:
        b1 = _ball_depth(A, opp, nxt.b.s0)
        if b1 is not None and b1-b0 <= -BACK_M:
            return 'press_forced_back', {'transfer': nxt, 'cover': cover, 'second': second, 'backM': b0-b1}
    # bypassed: the ball on forward past the presser, the opponents keeping it
    s_by = d.sample_at(t_p+BYPASS_S)
    start = _ball_depth(A, opp, s_p)
    ctx_t = A.ctx[team]
    if start is not None:
        for s in range(s_p+1, min(d.samples-1, s_by)+1):
            if A.sequence_at(s) is not q:
                continue
            bd = _ball_depth(A, opp, s)
            pp = A.pos(presser, s)
            bt = _ball_depth(A, team, s)
            if bd is None or pp is None or bt is None:
                continue
            if bd-start >= BYPASS_M and bt < float(ctx_t.depth(pp[0], s))-3.0:
                if len(second) >= 1:
                    free = _free_receiver(A, team, c, s_p, carrier)
                    if free is not None:
                        return 'press_overcommit', {'free': free, 'second': second, 'cover': cover, 'bypassAt': s,
                                                    'forwardM': bd-start}
                if cover is None:
                    return 'press_exposed', {'bypassAt': s, 'forwardM': bd-start, 'second': second}
                return None, 'bypassed_with_cover'
    # delayed
    hold = c.t1-t_p
    if hold >= DELAY_MIN_S and start is not None:
        s_d = min(c.s1, d.sample_at(t_p+DELAY_S))
        end_depth = _ball_depth(A, opp, s_d)
        bt0, bt1 = _ball_depth(A, team, s_p), _ball_depth(A, team, s_d)
        if end_depth is not None and bt0 is not None and bt1 is not None and end_depth-start < DELAY_PROGRESS_M:
            gained = _goal_side_count(A, team, s_d, bt1)-_goal_side_count(A, team, s_p, bt0)
            if gained >= DELAY_RECOVERED:
                return 'press_delayed', {'cover': cover, 'second': second, 'heldS': hold, 'gained': gained, 'until': s_d}
    return None, 'no_consequence'


def _free_receiver(A, team, c, s, carrier):
    """The free opponent the carrier then passed to (pid) when two defenders pressed (see press_overcommit), or None."""
    nxt = A.after.get(c.index)
    if nxt is None or nxt.turnover or nxt.kind != 'pass':
        return None
    r = A.pos(nxt.b.pid, s)
    if r is None or math.hypot(r[0]-carrier[0], r[1]-carrier[1]) > FREE_RANGE_M:
        return None
    _, near = vb.nearest_opponent(A, vb.other(team), s, r[0], r[1])
    if near < FREE_M:
        return None
    if vb.lane(A, vb.other(team), s, carrier, (r[0], r[1])) != 'open':
        return None
    return nxt.b.pid


def _episode(A, team, c, presser, s_a, s_p, closing, kind, info):
    d = A.data
    t_p = float(d.t[s_p])
    carrier = c.pid
    cover = info.get('cover')
    support = []
    tr = info.get('transfer')
    if kind == 'press_won' and not info['byPresser']:
        support.append(tr.b.pid)
    if cover is not None and cover not in support:
        support.append(cover)
    for x in info.get('second') or []:
        if x not in support and kind != 'press_exposed':
            support.append(x)
    opponents = [carrier]
    if kind == 'press_overcommit':
        opponents.append(info['free'])
    support = support[:3]
    players = {'focus': [presser], 'support': support, 'opponents': opponents}
    cp = _carrier_xy(A, c, s_p)
    view = vb.view_disc(d, s_p, cp[0], cp[1], VIEW_R) if cp else 0.0
    if view < VIEW_MIN:
        STATS['press_rejected_not_in_view'] += 1
        return None
    level, reasons = vb.evidence(A, s_p, [presser, carrier], view, 'observed')
    reasons = reasons+vb.identity_reasons(A, s_p, [presser, carrier])
    if kind == 'press_won':
        t_end = float(tr.b.t0)
        interp = 'clear' if tr.evidence == 'observed' and (t_end-t_p) <= 2.5 else 'plausible'
        coordinated = not info['byPresser'] or bool(cover) or bool(info.get('second'))
        taxonomy = 'Successful coordinated press' if coordinated else 'Won the ball back with pressure'
        consequence = {'type': 'won_ball', 'observed': tr.evidence == 'observed', 'strength': 1.0, 'how': tr.kind,
                       'byPresser': info['byPresser']}
        dec = vb.decision('good', 'successful', 'success')
        category, dimension, strength = 'positive', 'defensive_action', 1.0
    elif kind == 'press_forced_back':
        t_end = float(tr.b.t0)
        interp = 'plausible'
        taxonomy = 'Good pressure without recovery'
        consequence = {'type': 'forced_back', 'observed': tr.evidence == 'observed', 'strength': .7}
        dec = vb.decision('good', 'successful', 'unrewarded')
        category, dimension, strength = 'positive', 'defensive_action', .75
    elif kind == 'press_delayed':
        t_end = float(d.t[info['until']])
        interp = 'plausible'
        taxonomy = 'Good defensive delay'
        consequence = {'type': 'delayed', 'observed': True, 'strength': .6, 'gained': info['gained']}
        dec = vb.decision('good', 'successful', 'unrewarded')
        category, dimension, strength = 'positive', 'defensive_action', .65
    elif kind == 'press_exposed':
        t_end = float(d.t[info['bypassAt']])
        interp = 'clear' if view >= .9 else 'plausible'
        taxonomy = 'Unsupported pressing'
        consequence = {'type': 'space_exposed', 'observed': True, 'strength': .85}
        dec = vb.decision('poor', 'unsuccessful', 'failure')
        category, dimension, strength = 'improvement', 'defensive_action', .85
    else:
        t_end = float(d.t[info['bypassAt']])
        interp = 'plausible'
        taxonomy = 'Two players pressing one attacker'
        consequence = {'type': 'free_player_found', 'observed': True, 'strength': .8}
        dec = vb.decision('poor', 'unsuccessful', 'failure')
        category, dimension, strength = 'improvement', 'positional_coordination', .8
    t_a = float(d.t[s_a])
    before, after = vb.window(t_p, t_a, t_end)
    draw = [{'type': 'trail', 'who': ['focus', 0], 'points': vb.trail(A, presser, s_a, s_p)}]
    bp = vb.ball_path(A, s_p, d.sample_at(t_end))
    if len(bp) >= 2:
        draw.append({'type': 'ballPath', 'points': bp})
    if kind == 'press_exposed':
        pa = A.pos(presser, s_a)
        if pa is not None:
            ctx = A.ctx[team]
            dep, lat = float(ctx.depth(pa[0], s_a)), float(ctx.lateral(pa[1], s_a))
            poly = []
            for dd, ll in ((dep, lat-7.0), (dep, lat+7.0), (dep-14.0, lat+7.0), (dep-14.0, lat-7.0)):
                x, y = ctx.to_pitch(max(0.0, dd), ll, s_a)
                poly.append([round(float(np.clip(x, 0, d.length)), 2), round(float(np.clip(y, 0, d.width)), 2)])
            draw.append({'type': 'space', 'polygon': poly, 'exposed': True})
    facts = {'presser': ['focus', 0], 'carrier': ['opponents', 0],
             'cover': ['support', support.index(cover)] if cover in support else None,
             'winner': (['focus', 0] if info.get('byPresser') else ['support', 0]) if kind == 'press_won' else None,
             'how': tr.kind if (kind == 'press_won' and tr) else None, 'read': bool(tr.read) if (kind == 'press_won' and tr) else None,
             'second': [['support', support.index(x)] for x in (info.get('second') or []) if x in support],
             'free': ['opponents', 1] if kind == 'press_overcommit' else None,
             'pressAt': t_p, 'approachFrom': t_a, 'endAt': t_end}
    measures = {'closingMs': round(closing, 1), 'approachS': round(t_p-t_a, 1), 'consequenceS': round(t_end-t_p, 1),
                'viewShare': round(view, 2)}
    if kind == 'press_forced_back':
        measures['backM'] = round(info['backM'], 1)
    if kind in ('press_exposed', 'press_overcommit'):
        measures['forwardM'] = round(info['forwardM'], 1)
    STATS[kind] += 1
    return vb.episode(NAME, kind, team, category, t_a, t_end, s_p, t_p, before, after, players, {}, measures,
                      dimension=dimension, taxonomy=taxonomy, action={'type': 'press', 'evidence': 'observed'},
                      context={'ball': 'observed', 'carrierEvidence': 'observed', 'view': round(view, 2)},
                      consequence=consequence, decision=dec, ev_level=level, ev_reasons=reasons, interpretation=interp,
                      draw=draw, facts=facts, phase_=vb.phase(A, team, s_p),
                      outcome={'wonBack': kind == 'press_won'}, strength=strength)


def detect(engine):
    A = engine.actions
    d = A.data
    out = []
    for team in 'AB':
        opp = vb.other(team)
        done = set()
        for c in A.controls:
            if c.team != opp or len(c.samples) < 2:
                continue
            cp = _carrier_xy(A, c, c.s0)
            if cp is None:
                continue
            near = [q for q, x, y, _, _ in A.people_at(c.s0, team) if math.hypot(x-cp[0], y-cp[1]) <= 15.0]
            q = A.seq_of_control[c.index]
            for pid in near:
                if (q.index, pid) in done:
                    continue
                ap = _approach(A, team, c, pid)
                if ap is None:
                    continue
                STATS['press_candidates'] += 1
                s_a, s_p, closing = ap
                kind, info = _consequence(A, team, c, pid, s_a, s_p)
                done.add((q.index, pid))
                if kind is None:
                    STATS[f'press_rejected_{info}'] += 1
                    continue
                ep = _episode(A, team, c, pid, s_a, s_p, closing, kind, info)
                if ep:
                    out.append(ep)
    return out
