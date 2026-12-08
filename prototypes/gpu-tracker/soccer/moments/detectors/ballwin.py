"""V5 detector: winning the ball - a pass cut out by stepping into its line, and the ball won from a carrier in a
challenge. Read from the action layer's turnovers (actions.py); a turnover a press led to is the pressing detector's
(press_won), so a win within PRESS_LOOK_S of a press by the same team is left to it.

    interception   POSITIVE  'cut_out' with READ (the winner stood off the ball's line at the release and was on it at the
                             reception: they moved into the passing line); a pass that went straight to an opponent who
                             stood in its way is the passer's error and is not credited as anticipation
    tackle_won     POSITIVE  'challenge' (the ball changed at close range) after the winner closed in on the carrier
                             (APPROACH_M or more in the APPROACH_S before): the ball won from the carrier; the tackle
                             itself is not seen, so the words say 'won the ball from', never 'tackled'
A win is worth showing only when it was a MEANINGFUL win (actions.py, 'what a win of the ball needs'): the team that lost
it had it (HAD_SAMPLES), the ball was seen through the change, and the winning team kept it for KEPT_S (5 s) or more,
the winner keeping it or passing to team-mates who did. A win given back sooner is left out here (transition.py looks at
that: 'lost_again'). (Before 2026-12-03 a new possession of 2 s, one pass or a 10 m carry was enough: by eye on the
amateur match, 'Team A kept the ball afterwards' was false for 2 of 3 interceptions - out for the opponents' throw-in,
the opponents back on the ball within 4 s.) PROGRESS_M within PROGRESS_S says whether the team also took it forward.
Loose balls and changes of possession whose manner is unclear are not reported.
"""
import math
from collections import Counter

from .. import actions as am
from . import v5base as vb

NAME = 'ballwin'
PRESS_LOOK_S = 4.0
APPROACH_M, APPROACH_S = 2.0, 1.5
KEPT_S = am.KEPT_S
PROGRESS_M, PROGRESS_S = 10.0, 6.0
VIEW_R, VIEW_MIN = 10.0, .75
STATS = Counter()


def _pressed_before(A, team, x):
    """Whether a press of `team` (a defender closing within 2.5 m of the carrier from 4.5 m or more) preceded the win."""
    from . import pressing as pr
    for s in range(max(0, A.data.sample_at(x.b.t0-PRESS_LOOK_S)), x.b.s0+1):
        c = A.control_at(s)
        if c is None or c.team == team:
            continue
        for q, *_ in A.people_at(s, team):
            if pr._approach(A, team, c, q):
                return True
    return False


def detect(engine):
    A = engine.actions
    d = A.data
    out = []
    for x in A.transfers:
        if not x.turnover or x.kind not in ('cut_out', 'challenge'):
            continue
        team = x.b.team
        winner = x.b.pid
        if x.kind == 'cut_out' and not x.read:
            STATS['win_rejected_pass_straight_to_them'] += 1
            continue
        if x.kind == 'challenge':
            s_lo = d.sample_at(x.a.t1-APPROACH_S)
            pa, pb = A.near_pos(winner, s_lo), A.near_pos(winner, x.a.s1)
            ca, cb = A.near_pos(x.a.pid, s_lo), A.near_pos(x.a.pid, x.a.s1)
            if not (pa and pb and ca and cb) or math.hypot(pa[0]-ca[0], pa[1]-ca[1])-math.hypot(pb[0]-cb[0], pb[1]-cb[1]) < APPROACH_M:
                STATS['win_rejected_no_approach'] += 1
                continue
        STATS['win_candidates'] += 1
        if _pressed_before(A, team, x):
            STATS['win_left_to_pressing'] += 1
            continue
        if not A.had_ball(x.a):
            STATS['win_rejected_loser_never_had_it'] += 1
            continue
        if not A.seen_between(x):
            STATS['win_rejected_ball_unseen'] += 1
            continue
        if not A.kept_for(x.b, KEPT_S):
            STATS['win_rejected_not_kept'] += 1
            continue
        q = A.seq_of_control[x.b.index]
        b0 = A.ball(x.b.s0)
        kept = True
        progress = 0.0
        if b0:
            d0 = A.depth(team, b0[0], x.b.s0)
            for c in q.controls:
                if c.t0 > x.b.t0+PROGRESS_S:
                    break
                b = A.ball(c.s1)
                if b:
                    progress = max(progress, A.depth(team, b[0], c.s1)-d0)
        s = x.b.s0
        wp = A.pos(winner, s)
        if wp is None:
            continue
        view = vb.view_disc(d, s, wp[0], wp[1], VIEW_R)
        if view < VIEW_MIN:
            STATS['win_rejected_not_in_view'] += 1
            continue
        own_depth = A.depth(team, wp[0], s)
        kind = 'interception' if x.kind == 'cut_out' else 'tackle_won'
        level, reasons = vb.evidence(A, s, [winner, x.a.pid], view, x.evidence)
        reasons = reasons+vb.identity_reasons(A, s, [winner, x.a.pid])
        t_key = float(x.b.t0)
        t_end = min(q.t1, t_key+PROGRESS_S)
        before, after = vb.window(t_key, float(x.a.t1)-2.0, t_end)
        draw = [{'type': 'trail', 'who': ['focus', 0], 'points': vb.trail(A, winner, d.sample_at(x.a.t1-2.0), s)}]
        bp = vb.ball_path(A, x.a.s1, x.b.s0) if kind == 'interception' else []
        if len(bp) >= 2:
            draw.append({'type': 'ballPath', 'points': bp})
        where = 'own_third' if own_depth <= 35 else 'middle' if own_depth <= 70 else 'high'
        consequence = {'type': 'won_ball', 'observed': x.evidence == 'observed', 'strength': .85 if kind == 'interception' else .75,
                       'kept': kept, 'progressM': round(progress, 1), 'where': where}
        facts = {'winner': ['focus', 0], 'loser': ['opponents', 0], 'how': x.kind, 'where': where, 'kept': kept,
                 'progressed': progress >= PROGRESS_M, 'wonAt': t_key, 'releaseAt': float(x.a.t1)}
        measures = {'passM': round(float(x.travel), 1) if kind == 'interception' else None,
                    'offLineM': round(float(x.offLine), 1) if x.offLine is not None else None, 'progressM': round(float(progress), 1),
                    'ownDepthM': round(float(own_depth), 1), 'viewShare': round(float(view), 2)}
        STATS[kind] += 1
        out.append(vb.episode(NAME, kind, team, 'positive', float(x.a.t1), t_end, s, t_key, before, after,
                              {'focus': [winner], 'support': [], 'opponents': [x.a.pid]}, {},
                              {k: v for k, v in measures.items() if v is not None},
                              dimension='defensive_action',
                              taxonomy='Effective interception' if kind == 'interception' else 'Ball won from the carrier',
                              action={'type': kind, 'evidence': x.evidence},
                              context={'ball': x.evidence, 'carrierEvidence': 'observed', 'view': round(view, 2)},
                              consequence=consequence, decision=vb.decision('good', 'successful', 'success'),
                              ev_level=level, ev_reasons=reasons,
                              interpretation='clear' if x.evidence == 'observed' else 'plausible', draw=draw, facts=facts,
                              phase_=vb.phase(A, team, s), outcome={'kept': kept},
                              strength=(.85 if kind == 'interception' else .75)*(1.15 if where == 'own_third' else 1.0)))
    return out
