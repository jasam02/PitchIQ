"""V5 detector: the seconds after the ball changes teams (actions.py turnovers), for the team that lost it and the team
that won it. Only a change both sides of which were seen (actions.Actions.real_turnover): the losing team had the ball,
the winning team then had it, and the ball was seen through the change - a sighting of the ball beside a player is no
'won the ball' and no 'lost the ball'.

AFTER LOSING IT (a turnover the team gave up at t_l; the players who were AHEAD of the ball then, AHEAD_M or more):
    recovery_sprint  POSITIVE     a player who ran back towards their own goal at RECOVER_MS or faster for RECOVER_S,
                                  RECOVER_M or more, within RECOVERY_WINDOW_S, and ended goal-side of the ball (between it
                                  and their goal), when the opponents' attack then did not get within DANGER_M of goal
                                  or the team won the ball back within REGAIN_S: the recovery is the coaching point even
                                  without a tackle. The best such run of each loss; how many others got back is in the facts.
    slow_recovery    IMPROVEMENT  the opponents carried or passed the ball SLOW_PROGRESS_M or more towards goal within
                                  SLOW_WINDOW_S, into the last DANGER_M, while SLOW_N or more players who had been ahead of
                                  the ball, within SLOW_NEAR_M of it, stayed ahead of it moving back at under SLOW_MS on
                                  average (seen for most of it)
AFTER WINNING IT (a turnover the team won at t_w):
    quick_attack     POSITIVE     the team took the ball ATTACK_M or more forward within ATTACK_S, keeping it: a transition
                                  that used the moment; the winner and whoever moved the ball on are named. Checked against
                                  the counter-attack rule (counter.py, the one the goals use) over the COUNTER_MAX_S after
                                  the regain, to the furthest point the team took the ball while keeping it: facts['counter']
                                  ('counter_attack' / 'high_turnover', and the opponents' corner, free kick or throw-in the
                                  regain came from: the match state's restart SET_PIECE_DEFEND_S or less before it,
                                  counter.set_piece_before; never guessed from where play restarted, which a tracking gap
                                  can fake: BAR-RMA 61:20 read as 'after a free kick' that way, and the video shows none)
    lost_again       IMPROVEMENT  a REAL steal given straight back: the team won the ball and lost it again within LOST_S
                                  (5 s: actions.KEPT_S, the time a win needs to count as kept, so a win is either kept
                                  or given back), the player who lost it had it at their feet LOST_HELD_S or more in a
                                  clean spell (actions.Actions.secure: the ball seen moving with them, hardly contested:
                                  time to decide, not a 50/50), the first touch of the win was a real spell too or the
                                  team passed it on, the other team then really had the ball (actions.possessed), and a
                                  team-mate stood free (nobody within FREE_M) with an open lane within FREE_RANGE_M at
                                  the carrier's last touch: a moment to review the first decision after a regain
                                  (interpretation never 'clear'). (Before 2026-12-03: LOST_S 3 s and a 0.8 s spell,
                                  which a cross flying over a player passed: amateur 10:59.)
"""
import math
from collections import Counter

import numpy as np

from .. import actions as am
from .. import counter as ct
from . import v5base as vb

NAME = 'transition'
AHEAD_M = 3.0
RECOVER_MS, RECOVER_S, RECOVER_M = 3.5, .8, 7.0
RECOVERY_WINDOW_S = 6.0
DANGER_M = 30.0
REGAIN_S = 10.0
SLOW_PROGRESS_M, SLOW_WINDOW_S, SLOW_N, SLOW_NEAR_M, SLOW_MS = 20.0, 8.0, 2, 30.0, 2.5
ATTACK_M, ATTACK_S = 20.0, 8.0
LOST_S, LOST_HELD_S = am.KEPT_S, am.HELD_S
FREE_M, FREE_RANGE_M = 5.0, 15.0
VIEW_MIN = .7
SAMPLE_S = .2
STATS = Counter()


def _ball_xy(A, s):
    b = A.ball(s)
    if b:
        return b
    c = A.carrier_at(s)
    if c is None:
        return None
    p = A.near_pos(c.pid, s)
    return (p[0], p[1]) if p else None


def _recovery(A, team, pid, s0, s1):
    """(sa, sb, metres back) of the person's best run back towards their own goal within s0..s1, or None."""
    smp, x, y, vx, vy = A.path(pid, s0, s1)
    if len(smp) < 5:
        return None
    ctx = A.ctx[team]
    dirs = ctx.dir[smp].astype(float)
    back_speed = -vx*dirs                      # metres per second towards the team's own goal (x+ is its attack when dir>0)
    fast = back_speed >= RECOVER_MS
    best, i, n = None, 0, len(smp)
    t = A.data.t
    while i < n:
        if not fast[i]:
            i += 1
            continue
        j = i
        while j+1 < n and smp[j+1]-smp[j] == 1 and fast[j+1]:
            j += 1
        dep0, dep1 = float(ctx.depth(x[i], smp[i])), float(ctx.depth(x[j], smp[j]))
        if t[smp[j]]-t[smp[i]] >= RECOVER_S and dep0-dep1 >= RECOVER_M:
            if best is None or dep0-dep1 > best[2]:
                best = (int(smp[i]), int(smp[j]), dep0-dep1)
        i = j+1
    return best


def _after_loss(A, team, x):
    d = A.data
    ctx = A.ctx[team]
    s_l = x.b.s0
    b = _ball_xy(A, s_l)
    if b is None:
        return []
    bdep = float(ctx.depth(b[0], s_l))
    ahead = [(q, px, py) for q, px, py, _, _ in A.people_at(s_l, team) if float(ctx.depth(px, s_l)) >= bdep+AHEAD_M]
    if not ahead:
        return []
    opp_q = A.seq_of_control[x.b.index]
    s_w = d.sample_at(x.b.t0+RECOVERY_WINDOW_S)
    out = []
    # the opponents' attack: how close it got, and whether the team won the ball back
    closest = math.inf
    for c in opp_q.controls:
        bb = A.ball(c.s1)
        if bb:
            closest = min(closest, float(ctx.depth(bb[0], c.s1)))
    regained = opp_q.endTransfer is not None and opp_q.endTransfer.b.team == team and opp_q.endTransfer.b.t0-x.b.t0 <= REGAIN_S
    runs = []
    for q, px, py in ahead:
        r = _recovery(A, team, q, s_l, s_w)
        if r is None:
            continue
        sa, sb, metres = r
        p = A.pos(q, sb)
        bb = _ball_xy(A, sb)
        if p is None or bb is None:
            continue
        if float(ctx.depth(p[0], sb)) < float(ctx.depth(bb[0], sb)):
            runs.append((metres, q, sa, sb))
    if runs and (regained or closest > DANGER_M):
        STATS['recovery_candidates'] += 1
        metres, q, sa, sb = max(runs)
        p = A.pos(q, sb)
        view = vb.view_disc(d, sb, p[0], p[1], 10.0)
        if view >= VIEW_MIN:
            level, reasons = vb.evidence(A, sb, [q], view, 'observed' if A.ball(sb) else 'inferred')
            reasons = reasons+vb.identity_reasons(A, sb, [q])
            carrier = A.carrier_at(sb)
            opps = [carrier.pid] if (carrier is not None and carrier.team != team) else [x.b.pid]
            t_key = float(d.t[sb])
            t_end = float(opp_q.endTransfer.b.t0) if regained else min(opp_q.t1, t_key+4.0)
            before, after = vb.window(t_key, float(x.b.t0)-1.5, t_end)
            consequence = {'type': 'regained' if regained else 'attack_stopped', 'observed': True,
                           'strength': .85 if regained else .7}
            others = len(runs)-1
            draw = [{'type': 'trail', 'who': ['focus', 0], 'points': vb.trail(A, q, sa, sb)}]
            gx, gy = ctx.own_goal(sb)
            draw.append({'type': 'area', 'polygon': _protected(A, team, sb, p)})
            facts = {'runner': ['focus', 0], 'carrier': ['opponents', 0], 'lostAt': float(x.b.t0), 'others': others,
                     'regained': regained, 'how': x.kind, 'backM': round(metres, 1)}
            STATS['recovery_sprint'] += 1
            out.append(vb.episode(NAME, 'recovery_sprint', team, 'positive', float(x.b.t0), t_end, sb, t_key, before, after,
                                  {'focus': [q], 'support': [], 'opponents': opps}, {},
                                  {'backM': round(metres, 1), 'runS': round(float(d.t[sb]-d.t[sa]), 1), 'othersBack': others,
                                   'closestToGoalM': round(closest, 1) if math.isfinite(closest) else None, 'viewShare': round(view, 2)},
                                  dimension='transition', taxonomy='Strong recovery run',
                                  action={'type': 'recovery_run', 'evidence': 'observed'},
                                  context={'ball': 'observed' if A.ball(sb) else 'inferred', 'carrierEvidence': 'observed',
                                           'view': round(view, 2)},
                                  consequence=consequence, decision=vb.decision('good', 'successful', 'success'),
                                  ev_level=level, ev_reasons=reasons, interpretation='clear' if regained else 'plausible',
                                  draw=draw, facts=facts, phase_=vb.phase(A, team, sb), outcome={'regained': regained},
                                  strength=.8+.1*regained))
    # slow recovery
    b0 = _ball_xy(A, s_l)
    s_end = d.sample_at(x.b.t0+SLOW_WINDOW_S)
    progressed, s_far = 0.0, None
    for c in opp_q.controls:
        if c.t0 > x.b.t0+SLOW_WINDOW_S:
            break
        bb = A.ball(c.s1)
        if bb:
            gain = bdep-float(ctx.depth(bb[0], c.s1))
            if gain > progressed:
                progressed, s_far = gain, c.s1
    if progressed >= SLOW_PROGRESS_M and s_far is not None and float(ctx.depth(A.ball(s_far)[0], s_far)) <= DANGER_M:
        slow = []
        for q, px, py in ahead:
            if math.hypot(px-b0[0], py-b0[1]) > SLOW_NEAR_M:
                continue
            smp, xs, ys, vxs, vys = A.path(q, s_l, s_far)
            if len(smp) < 0.7*(s_far-s_l+1):
                continue
            dirs = ctx.dir[smp].astype(float)
            back = float(np.mean(-vxs*dirs))
            p_end = A.pos(q, s_far)
            bb = A.ball(s_far)
            still_ahead = p_end is not None and bb is not None and float(ctx.depth(p_end[0], s_far)) > float(ctx.depth(bb[0], s_far))+AHEAD_M
            if back < SLOW_MS and still_ahead:
                slow.append((back, q))
        if len(slow) >= SLOW_N:
            STATS['slow_recovery_candidates'] += 1
            slow.sort()
            focus = [q for _, q in slow[:3]]
            bb = A.ball(s_far)
            view = vb.view_disc(d, s_l, b0[0], b0[1], 20.0)
            if view >= VIEW_MIN:
                level, reasons = vb.evidence(A, s_l, focus[:2], view, 'observed')
                reasons = reasons+vb.identity_reasons(A, s_l, focus[:2])
                t_key = float(x.b.t0)+1.0
                s_key = d.sample_at(t_key)
                before, after = vb.window(t_key, float(x.b.t0)-2.0, float(d.t[s_far]))
                draw = [{'type': 'ballPath', 'points': vb.ball_path(A, s_l, s_far)}]
                for k, q in enumerate(focus[:2]):
                    draw.append({'type': 'trail', 'who': ['focus', k], 'points': vb.trail(A, q, s_l, s_far)})
                facts = {'players': [['focus', i] for i in range(len(focus))], 'lostAt': float(x.b.t0),
                         'dangerAt': float(d.t[s_far]), 'how': x.kind, 'count': len(slow)}
                STATS['slow_recovery'] += 1
                out.append(vb.episode(NAME, 'slow_recovery', team, 'improvement', float(x.b.t0), float(d.t[s_far]), s_key,
                                      t_key, before, after, {'focus': focus, 'support': [], 'opponents': [x.b.pid]}, {},
                                      {'progressM': round(progressed, 1), 'seconds': round(float(d.t[s_far])-float(x.b.t0), 1),
                                       'slowPlayers': len(slow), 'viewShare': round(view, 2)},
                                      dimension='transition', taxonomy='Delayed recovery',
                                      action={'type': 'recovery_missing', 'evidence': 'observed'},
                                      context={'ball': 'observed', 'carrierEvidence': 'observed', 'view': round(view, 2)},
                                      consequence={'type': 'opponent_progressed', 'observed': True, 'strength': .8},
                                      decision=vb.decision('poor', 'unknown', 'failure'), ev_level=level, ev_reasons=reasons,
                                      interpretation='plausible', draw=draw, facts=facts, phase_=vb.phase(A, team, s_key),
                                      outcome={'danger': True}, strength=.8))
    return out


def _protected(A, team, s, p):
    """The area a recovering player protected: from them towards their goal, 10 m deep and 12 m wide (pitch metres)."""
    ctx = A.ctx[team]
    dep, lat = float(ctx.depth(p[0], s)), float(ctx.lateral(p[1], s))
    out = []
    for dd, ll in ((dep, lat-6.0), (dep, lat+6.0), (dep-10.0, lat+6.0), (dep-10.0, lat-6.0)):
        x, y = ctx.to_pitch(max(0.0, dd), ll, s)
        out.append([round(float(np.clip(x, 0, A.data.length)), 2), round(float(np.clip(y, 0, A.data.width)), 2)])
    return out


def _counter_check(A, team, x, q, d0):
    """counter.classify for the attack after the regain x: the furthest point the team took the ball within
    counter.COUNTER_MAX_S while keeping it, the ball's depth every counter.STEP_S on the way; None when the ball was not
    seen to go forward."""
    d, ctx = A.data, A.ctx[team]
    far, s_far = 0.0, None
    for c in q.controls:
        if c.t0 > x.b.t0+ct.COUNTER_MAX_S:
            break
        bb = A.ball(c.s1)
        if bb and float(ctx.depth(bb[0], c.s1))-d0 > far:
            far, s_far = float(ctx.depth(bb[0], c.s1))-d0, c.s1
    if s_far is None:
        return None
    t_far = float(d.t[s_far])
    depths = []
    for t in np.arange(float(x.b.t0)+ct.STEP_S, t_far-.25, ct.STEP_S):
        lo, hi = d.sample_at(t-ct.STEP_S/2), d.sample_at(t+ct.STEP_S/2)
        vals = [float(ctx.depth(A.ball(s)[0], s)) for s in range(lo, hi+1) if A.ball(s)]
        depths.append(float(np.median(vals)) if vals else None)
    sp = ct.set_piece_before(getattr(d, 'match_state', None), float(x.b.t0), x.a.team)
    c = ct.classify(float(x.b.t0), t_far, d0, d0+far, depths, float(d.length), sp)
    return {k: c.get(k) for k in ('kind', 'zone', 'fromGoalM', 'seconds', 'progressM', 'directness', 'paceMS', 'afterSetPiece',
                                  'reasons')}


def _after_win(A, team, x):
    d = A.data
    ctx = A.ctx[team]
    q = A.seq_of_control[x.b.index]
    out = []
    b0 = A.ball(x.b.s0)
    if b0 is None:
        return out
    d0 = float(ctx.depth(b0[0], x.b.s0))
    best, s_best, mover = 0.0, None, None
    for c in q.controls:
        if c.t0 > x.b.t0+ATTACK_S:
            break
        bb = A.ball(c.s1)
        if bb and float(ctx.depth(bb[0], c.s1))-d0 > best:
            best, s_best, mover = float(ctx.depth(bb[0], c.s1))-d0, c.s1, c.pid
    if best >= ATTACK_M:
        STATS['quick_attack_candidates'] += 1
        wp = A.pos(x.b.pid, x.b.s0)
        view = vb.view_disc(d, x.b.s0, b0[0], b0[1], 12.0)
        if wp is not None and view >= VIEW_MIN:
            people = [x.b.pid]+([mover] if mover not in (None, x.b.pid) else [])
            level, reasons = vb.evidence(A, x.b.s0, people[:1], view, x.evidence)
            reasons = reasons+vb.identity_reasons(A, x.b.s0, people)
            t_key = float(x.b.t0)
            before, after = vb.window(t_key, float(x.a.t1)-2.0, float(d.t[s_best]))
            draw = [{'type': 'ballPath', 'points': vb.ball_path(A, x.b.s0, s_best)}]
            facts = {'winner': ['focus', 0], 'mover': ['support', 0] if len(people) > 1 else None, 'wonAt': t_key,
                     'until': float(d.t[s_best]), 'how': x.kind, 'passes': sum(1 for tr in q.passes if tr.b.t0 <= float(d.t[s_best])),
                     'where': 'own_third' if d0 <= 35 else 'middle' if d0 <= 70 else 'high'}
            cnt = _counter_check(A, team, x, q, d0)
            facts['counter'] = cnt
            kind_c = (cnt or {}).get('kind')
            if kind_c:
                STATS['quick_attack_'+kind_c] += 1
            STATS['quick_attack'] += 1
            out.append(vb.episode(NAME, 'quick_attack', team, 'positive', t_key, float(d.t[s_best]), x.b.s0, t_key, before,
                                  after, {'focus': [x.b.pid], 'support': people[1:], 'opponents': [x.a.pid]}, {},
                                  {'forwardM': round(best, 1), 'seconds': round(float(d.t[s_best])-t_key, 1),
                                   'passes': facts['passes'], 'viewShare': round(view, 2)},
                                  dimension='transition',
                                  taxonomy={'counter_attack': 'Counter-attack', 'high_turnover': 'High turnover attack'}.get(
                                      kind_c, 'Effective attacking transition'),
                                  action={'type': 'counter_attack', 'evidence': x.evidence},
                                  context={'ball': x.evidence, 'carrierEvidence': 'observed', 'view': round(view, 2)},
                                  consequence={'type': 'progressed', 'observed': True, 'strength': .8},
                                  decision=vb.decision('good', 'successful', 'success'), ev_level=level, ev_reasons=reasons,
                                  interpretation='clear' if x.evidence == 'observed' else 'plausible', draw=draw, facts=facts,
                                  phase_=vb.phase(A, team, x.b.s0), outcome={'forwardM': round(best, 1)}, strength=.8))
    # lost again straight away: a real steal (the player who lost it had it in a clean spell, and the first touch was one
    # too or the team passed it on), then a real loss (the other team had it after)
    end = q.endTransfer
    if end is not None and end.b.team != team and end.b.t0-x.b.t0 <= LOST_S:
        first = q.controls[0]
        last = end.a
        clean = last.team == team and A.secure(last, LOST_HELD_S)
        steal = last is first or A.secure(first, LOST_HELD_S) or any(tr.kind == 'pass' for tr in q.transfers)
        lost = A.possessed(end.b) and A.seen_between(end)
        if not (steal and lost):
            STATS['lost_again_rejected_not_seen'] += int(clean)
        if clean and steal and lost:
            cp = A.pos(last.pid, last.s1)
            free = None
            if cp is not None:
                for m, mx, my, _, _ in A.people_at(last.s1, team):
                    if m == last.pid or math.hypot(mx-cp[0], my-cp[1]) > FREE_RANGE_M:
                        continue
                    _, near = vb.nearest_opponent(A, team, last.s1, mx, my)
                    if near >= FREE_M and vb.lane(A, team, last.s1, (cp[0], cp[1]), (mx, my)) == 'open':
                        free = (m, mx, my)
                        break
            if free is not None:
                view = vb.view_segment(d, last.s1, (cp[0], cp[1]), (free[1], free[2]))
                if view >= .85:
                    level, reasons = vb.evidence(A, last.s1, [last.pid, free[0]], view, 'observed')
                    reasons = reasons+vb.identity_reasons(A, last.s1, [last.pid, free[0]])
                    t_key = float(last.t1)
                    before, after = vb.window(t_key, float(x.b.t0)-1.5, float(end.b.t0))
                    draw = [{'type': 'lane', 'from': [round(cp[0], 2), round(cp[1], 2)], 'to': [round(free[1], 2), round(free[2], 2)],
                             'suggested': True}]
                    depth = float(ctx.depth(cp[0], last.s1))
                    facts = {'carrier': ['focus', 0], 'free': ['support', 0], 'winner': ['opponents', 0], 'wonAt': float(x.b.t0),
                             'lostAt': float(end.b.t0), 'how': end.kind,
                             'where': 'own_third' if depth <= 35 else 'middle' if depth <= 70 else 'high'}
                    STATS['lost_again'] += 1
                    out.append(vb.episode(NAME, 'lost_again', team, 'improvement', float(x.b.t0), float(end.b.t0), last.s1,
                                          t_key, before, after, {'focus': [last.pid], 'support': [free[0]], 'opponents': [end.b.pid]},
                                          {}, {'heldS': round(first.t1-first.t0, 1), 'secondsToLoss': round(float(end.b.t0-x.b.t0), 1),
                                               'viewShare': round(view, 2)},
                                          dimension='decision_making', taxonomy='Unnecessary turnover',
                                          action={'type': 'first_action_after_regain', 'evidence': 'observed'},
                                          context={'ball': 'observed', 'carrierEvidence': 'observed', 'view': round(view, 2)},
                                          consequence={'type': 'lost_again', 'observed': True, 'strength': .7},
                                          decision=vb.decision('poor', 'unsuccessful', 'failure'), ev_level=level,
                                          ev_reasons=reasons, interpretation='plausible', draw=draw, facts=facts,
                                          phase_=vb.phase(A, team, last.s1), outcome={'lost': True}, strength=.7))
    return out


def detect(engine):
    A = engine.actions
    out = []
    for x in A.transfers:
        if not x.turnover:
            continue
        if not A.real_turnover(x):
            STATS['turnover_not_seen'] += 1
            continue
        out.extend(_after_loss(A, x.a.team, x))
        out.extend(_after_win(A, x.b.team, x))
    return out
