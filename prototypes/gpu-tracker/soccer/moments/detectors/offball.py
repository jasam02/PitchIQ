"""V5 detector: attacking movement off the ball - runs (found by a pass or not), support for a pressed team-mate, space
found between the opponents' lines, and the forward options a run opened that were not used.

Read from the action layer (soccer/moments/actions.py: who had the ball, seen at their feet, and the passes) and the
players' positions; judged only on what the movement achieved against the opponents seen at the time, never against a
formation, and never on whether the ball arrived.

RUNS. While the team has the ball (from 1 s before a possession sequence to 1 s after it), a player without it who moves
at RUN_MS or faster for RUN_MIN_S, covering RUN_MIN_M. A run is a coaching candidate only for what it did:
    behind        ended deeper than the opponents' deepest outfield player seen, having started level or in front
    between       went level with and beyond two back-line opponents GAP_MIN_M..GAP_MAX_M apart, between them
    between lines ended between the opponents' midfield and their back line, both seen, the two units BAND_GAP_M or
                  more apart, nobody within SPACE_M
    option        opened a forward passing lane from the team-mate who had the ball (seen at their feet): no opponent
                  could reach the line before a firm pass (v5base.lane), PROGRESSIVE_M or more ahead, OPEN_MIN_S or more
    space         ended with nobody within SPACE_M, SEPARATION_M or more further from the nearest opponent than at its
                  start
    overlap       from behind the ball carrier to ahead of them on the touchline side (underlap: the inside)
    transition    started within TRANSITION_S of the team winning the ball
and is REJECTED as routine when it did none of the first four (a forward sprint is not by itself good movement), ran
into occupied space (CROWD_N team-mates within CROWD_M at its end, or an opponent within INTO_DEFENDER_M), ended more
than RELEVANT_M from the ball, or its end was not in view (VIEW_MIN of the area around it).

    run_found       POSITIVE      a good run and a pass to the runner (observed or inferred, see actions.py)
    run_unrewarded  POSITIVE      a good run the ball never came to: the run is still the coaching point. When the ball WAS
                                  played into the run and did not reach the runner (passing.attempt: into the space
                                  ahead of him and too hard, or cut out), the moment is the run and that pass: facts
                                  ['pass'] (BAR-RMA 27:30: the through ball a touch too hard, which the moment used to
                                  call 'the pass did not come'), keyed at the release
    run_not_found   IMPROVEMENT   a good run whose option was clearly there and not used: the team-mate on the ball had
                                  it at their feet, nobody within UNPRESSED_M, the lane open for MISSED_OPEN_S or more
                                  while the runner was not beyond the deepest opponent (offside is never judged, so a
                                  runner already past the line is never 'available'), the lane and the runner in view,
                                  and the next action went backwards or sideways to someone else, or lost the ball. The
                                  words say the option looked on, never that the pass would have worked.
The suggested pass of a run (the dashed 'option' lane) goes where passing.best_target puts it: ahead of a running
team-mate when that is where he gets the ball first and nobody can cut it out (a through ball into the space), to his
feet only when that is the best; no suggestion when no such pass was on at the moment (the feet lane alone when it
was open). facts['option'] keeps it: its kind, how far ahead, and who could have cut out a pass to the feet.
SUPPORT. A team-mate under pressure (an opponent within PRESSED_M) whose team-mate moved SUPPORT_MOVE_M or more in the
SUPPORT_LOOK_S before into an open lane SUPPORT_MIN_M..SUPPORT_MAX_M away that was not open before, while the carrier
had at most one other open option (the movement created the option), ahead of the carrier or free of opponents within
SAFE_M (a safe outlet):
    support_found   POSITIVE      the pass went to that player
    support_unused  IMPROVEMENT   the carrier kept the ball at least SUPPORT_TIME_S after the option opened and then lost
                                  it: a moment to review decisions under pressure (interpretation never 'clear': the
                                  carrier's view and body shape are not seen). Only a sure loss with the option unused
                                  (_unused_doubt): the loss observed, the opponents keeping the tracked ball for
                                  LOSS_HOLD_S, the free team-mate never on the ball from the press until TOUCH_BACK_S
                                  after the loss, and not the team-mate who had just passed to the carrier (nor
                                  anyone within PASSER_NEAR_M of them as the pass left)
BETWEEN THE LINES (between_lines): a player who moved into the space between the opponents' units (as above) with an
open lane from the team-mate on the ball, outside any run already reported for them; positive whether or not the ball
came (the coaching point is finding the space).
"""
import math
from collections import Counter

import numpy as np

from .. import passing as ps
from . import v5base as vb

NAME = 'offball'
RUN_MS, RUN_MIN_S, RUN_MIN_M = 4.0, 1.0, 6.0
HUMAN_MAX_MS = 14.0         # a step faster than this between two samples (2.8 m in 0.2 s) is a track jump (position noise at 5 Hz reaches 10 m/s)
BEHIND_M, LEVEL_M = .5, 2.0
FORWARD_MIN_M = 3.0
GAP_MIN_M, GAP_MAX_M = 4.0, 18.0
BAND_GAP_M = 8.0
SPACE_M, SEPARATION_M = 3.5, 2.5
RELEVANT_M = 35.0
CROWD_M, CROWD_N = 5.0, 2
INTO_DEFENDER_M = 1.5
PROGRESSIVE_M = 5.0
OPTION_MIN_M, OPTION_MAX_M = 6.0, 35.0
OPEN_MIN_S, MISSED_OPEN_S = .6, .8
UNPRESSED_M = 3.0
RECEIVE_S = 3.0
NEXT_S = 3.0
TRANSITION_S = 3.0
VIEW_R, VIEW_MIN, LANE_VIEW_MIN = 8.0, .75, .9
PRESSED_M = 2.5
SUPPORT_LOOK_S, SUPPORT_MOVE_M, SUPPORT_SPEED_MS = 2.0, 4.0, 2.0
SUPPORT_MIN_M, SUPPORT_MAX_M = 6.0, 20.0
SAFE_M = 5.0
SUPPORT_TIME_S = .8
BETWEEN_MOVE_M = 4.0
SAMPLE_S = .2
# support_unused is a sure 'lost it with a team-mate free' only (audit CVA-04: 0 of 5 checked were right - in three the
# 'free' team-mate got the ball, in two they had just passed to the carrier):
LOSS_HOLD_S = 1.5          # the opponents kept the tracked ball this long after winning it ...
KEPT_NEAR_M = 1.5          # ... one of them the nearest person to it and this close ...
KEPT_MIN_SEEN = 3          # ... on two thirds of its tracked samples, at least this many of them
TOUCH_BACK_S = 3.0         # the free team-mate on the ball (TOUCH_NEAR_M) from the press until this long after the loss
TOUCH_NEAR_M = 2.0         # ... the tracked ball this close to them (amateur B 35:20.8: passed to the 'free' player, 1.7 m by
                           #     the positions; a free player this close to the ball is contesting it, not free)
PASSER_NEAR_M = 3.0        # the free team-mate this close to the previous passer as the pass left: that passer
# an unrewarded run's consequence is the lane it opened: the geometry alone (behind, between two defenders, between the
# lines) is no measured consequence and stays under the gate (audit COA-06: 78 of BAR-RMA's 106 unrewarded runs never
# had the lane open, and their words said 'a good attacking option')
UNMEASURED_STRENGTH = .4
THROUGH_M = 6.0            # a suggested pass this far ahead of the runner is tagged a through ball (passing.best_target)
RECEPTION_FREE_M = 3.0     # a runner found by a pass took it 'in space' only with no opponent this close (audit CVP-07)

STATS = Counter()          # candidates and why they were rejected (the report's before/after counts read it)


def _windows(A, team):
    """[(s0, s1)] stretches in which `team` had the ball (from 1 s before a sequence's first control to 1 s after its
    last), merged."""
    out = []
    for q in A.sequences:
        if q.team != team or (q.t1-q.t0 < .6 and not q.passes):
            continue
        s0, s1 = A.data.sample_at(q.t0-1.0), A.data.sample_at(q.t1+1.0)
        if out and s0 <= out[-1][1]:
            out[-1][1] = max(out[-1][1], s1)
        else:
            out.append([s0, s1])
    return out


def _runs(A, pid, s0, s1):
    """[(sa, sb)] runs of person pid inside samples s0..s1 (RUN_MS for RUN_MIN_S, RUN_MIN_M start to end; one slower
    sample inside a run is bridged)."""
    smp, x, y, vx, vy = A.path(pid, s0, s1)
    if len(smp) < 5:
        return []
    t = A.data.t
    fast = np.hypot(vx, vy) >= RUN_MS
    out, i, n = [], 0, len(smp)
    while i < n:
        if not fast[i]:
            i += 1
            continue
        j = i
        while j+1 < n and smp[j+1]-smp[j] == 1 and (fast[j+1] or (j+2 < n and smp[j+2]-smp[j+1] == 1 and fast[j+2])):
            j += 1
        if t[smp[j]]-t[smp[i]] >= RUN_MIN_S and math.hypot(x[j]-x[i], y[j]-y[i]) >= RUN_MIN_M:
            steps = np.hypot(np.diff(x[i:j+1]), np.diff(y[i:j+1]))/np.maximum(np.diff(t[smp[i:j+1]]), 1e-3)
            if steps.size and float(steps.max()) > HUMAN_MAX_MS:
                STATS['run_rejected_track_jump'] += 1     # a jump of the track, not a sprint
            else:
                out.append((int(smp[i]), int(smp[j])))
        i = j+1
    return out


def _team_people(A, team, s0, s1):
    pids = set()
    for s in range(s0, s1+1, 2):
        for q, *_ in A.people_at(s, team):
            pids.add(q)
    return pids


def _longest(flags):
    """(start, length) of the longest run of True in a list of booleans (index into the list), or (None, 0)."""
    best, cur, start = (None, 0), 0, None
    for i, f in enumerate(flags):
        if f:
            cur += 1
            if cur == 1:
                start = i
            if cur > best[1]:
                best = (start, cur)
        else:
            cur = 0
    return best


def _next_action(A, team, c):
    """What the carrier's control spell c led to: ('pass', transfer) / ('turnover', transfer) / ('none', None)."""
    x = A.after.get(c.index)
    if x is None:
        return 'none', None
    if x.turnover:
        return 'turnover', x
    return ('pass', x) if x.kind == 'pass' else ('other', x)


def _evaluate_run(A, team, pid, sa, sb, found_by):
    """Everything a run did (see the module doc), or None when it was not an off-ball run."""
    d = A.data
    ctx = A.ctx[team]
    for s in range(sa, max(sa, sb-1)):
        c = A.control_at(s)
        if c is not None and c.pid == pid:
            return None                                     # the runner had the ball: a carry, not an off-ball run
    pa, pb = A.pos(pid, sa), A.pos(pid, sb)
    if pa is None or pb is None:
        return None
    da, db = float(ctx.depth(pa[0], sa)), float(ctx.depth(pb[0], sb))
    la, lb = float(ctx.lateral(pa[1], sa)), float(ctx.lateral(pb[1], sb))
    st_a, st_b = vb.structure(A, team, sa), vb.structure(A, team, sb)
    s_end = min(d.samples-1, sb+3)
    behind_k, between_k, open_k, onside_open_k, rows = [], [], [], [], []
    for s in range(sa, s_end+1):
        p = A.pos(pid, s)
        if p is None:
            behind_k.append(False)
            between_k.append(None)
            open_k.append(False)
            onside_open_k.append(False)
            rows.append(None)
            continue
        dep, lat = float(ctx.depth(p[0], s)), float(ctx.lateral(p[1], s))
        st = vb.structure(A, team, s)
        behind_k.append(st is not None and dep > st['deepest']+BEHIND_M)
        between_k.append(vb.between_two(st, dep, lat, GAP_MIN_M, GAP_MAX_M))
        c = A.control_at(s)
        ok = False
        lane = None
        if c is not None and c.team == team and c.pid != pid:
            cp = A.pos(c.pid, s)
            if cp is not None:
                cd = float(ctx.depth(cp[0], s))
                dist = math.hypot(p[0]-cp[0], p[1]-cp[1])
                if dep-cd >= PROGRESSIVE_M and OPTION_MIN_M <= dist <= OPTION_MAX_M:
                    lane = vb.lane(A, team, s, (cp[0], cp[1]), (p[0], p[1]))
                    ok = lane == 'open'
        open_k.append(ok)
        onside_open_k.append(ok and (st is None or dep <= st['deepest']+1.0))
        rows.append({'s': s, 'carrier': c.pid if (c is not None and c.team == team and c.pid != pid) else None,
                     'lane': lane, 'dep': dep, 'lat': lat})
    forward_ok = db-da >= FORWARD_MIN_M              # 'behind' and 'between' are things a forward run does
    behind = forward_ok and any(behind_k) and st_a is not None and da <= st_a['deepest']+LEVEL_M and st_a['n'] >= 4
    betw = next((b for b in between_k if b), None) if forward_ok else None
    mark_start = next((sa+i for i, (bh, bt) in enumerate(zip(behind_k, between_k)) if (bh and behind) or bt), None)
    o_start, o_len = _longest(open_k)
    m_start, m_len = _longest(onside_open_k)
    open_s, onside_s = o_len*SAMPLE_S, m_len*SAMPLE_S
    _, near_a = vb.nearest_opponent(A, team, sa, pa[0], pa[1])
    _, near_b = vb.nearest_opponent(A, team, sb, pb[0], pb[1])
    mates_close = sum(1 for q, x, y, _, _ in A.people_at(sb, team) if q != pid and math.hypot(x-pb[0], y-pb[1]) <= CROWD_M)
    between_lines = (st_b is not None and st_b['mid'] is not None and len(st_b['back']) >= 2 and len(st_b['rest']) >= 2
                     and st_b['deepest']-st_b['mid'] >= BAND_GAP_M and st_b['mid']+2.0 <= db <= st_b['deepest']-2.0
                     and near_b >= SPACE_M)
    space = near_b >= SPACE_M and near_b-near_a >= SEPARATION_M
    carrier_a = A.carrier_at(sa)
    overlap = None
    if carrier_a is not None and carrier_a.team == team and carrier_a.pid != pid:
        ca, cb = A.near_pos(carrier_a.pid, sa), A.near_pos(carrier_a.pid, sb)
        if ca is not None and cb is not None:
            cda, cdb = float(ctx.depth(ca[0], sa)), float(ctx.depth(cb[0], sb))
            if da < cda-1.0 and db > cdb+2.0:
                overlap = 'overlap' if abs(lb) > abs(float(ctx.lateral(cb[1], sb))) else 'underlap'
    q = A.sequence_at(sb) or A.sequence_at(sa)
    transition = q is not None and q.team == team and q.start is not None and d.t[sa] <= q.t0+TRANSITION_S
    ball_ref = A.ball(sb)
    if ball_ref is None:
        cb_ = A.carrier_at(sb)
        if cb_ is not None:
            pp = A.near_pos(cb_.pid, sb)
            ball_ref = (pp[0], pp[1]) if pp else None
    far = ball_ref is None or math.hypot(pb[0]-ball_ref[0], pb[1]-ball_ref[1]) > RELEVANT_M
    view = vb.view_disc(d, sb, pb[0], pb[1], VIEW_R)
    return {'sa': sa, 'sb': sb, 'da': da, 'db': db, 'la': la, 'lb': lb, 'forward': db-da,
            'length': math.hypot(pb[0]-pa[0], pb[1]-pa[1]), 'seconds': float(d.t[sb]-d.t[sa]),
            'behind': behind, 'between': betw, 'betweenLines': between_lines, 'space': space, 'overlap': overlap,
            'transition': transition, 'openS': open_s, 'openStart': (sa+o_start) if o_start is not None else None,
            'onsideOpenS': onside_s, 'onsideStart': (sa+m_start) if m_start is not None else None, 'rows': rows,
            'markStart': mark_start,
            'nearA': near_a, 'nearB': near_b, 'crowded': mates_close >= CROWD_N, 'intoDefender': near_b <= INTO_DEFENDER_M,
            'far': far, 'view': view, 'found': found_by, 'stA': st_a, 'stB': st_b, 'seq': q}


def _pass_into_run(A, team, pid, r):
    """(control, passing.attempt) of a pass a team-mate played into this run that never reached the runner: a spell of
    the team ending from just before the run to just after it, then the ball into the runner's path (or to his feet)
    and the other team on it, too hard or cut out; None."""
    seen = set()
    for s in range(max(0, r['sa']-2), min(A.data.samples-1, r['sb']+3)+1):
        c = A.control_at(s)
        if c is None or c.team != team or c.pid == pid or c.index in seen:
            continue
        seen.add(c.index)
        if not r['sa']-2 <= c.s1 <= r['sb']+3:
            continue
        att = ps.attempt(A, team, c, pid)
        if att is not None and att['outcome'] in ('overhit', 'cut_out', 'behind'):
            return c, att
    return None


def _found_by(A, pid, ta, tb):
    for x in A.transfers:
        if x.kind == 'pass' and x.b.pid == pid and ta-.5 <= x.b.t0 <= tb+RECEIVE_S:
            return x
    return None


def _space_polygon(A, team, s, r):
    """The space the run attacked, pitch metres: between the two defenders it split (to 10 m beyond them), or the area
    beyond the deepest opponent around the runner."""
    ctx = A.ctx[team]
    if r['between']:
        a, b, _ = r['between']
        far = max(a[1], b[1])+10.0
        pts = [(a[1], a[2]), (b[1], b[2]), (far, b[2]), (far, a[2])]
    elif r['behind'] and r['stB'] is not None:
        line = r['stB']['deepest']
        pts = [(line, r['lb']-6.0), (line, r['lb']+6.0), (line+12.0, r['lb']+6.0), (line+12.0, r['lb']-6.0)]
    else:
        return None
    out = []
    for dep, lat in pts:
        x, y = ctx.to_pitch(min(dep, A.data.length), lat, s)
        out.append([round(float(np.clip(x, 0, A.data.length)), 2), round(float(np.clip(y, 0, A.data.width)), 2)])
    return out


def _def_line(A, team, s, st):
    if st is None or len(st['back']) < 2:
        return None
    return [[round(r[3], 2), round(r[4], 2)] for r in sorted(st['back'], key=lambda r: r[2])]


def _run_episode(A, team, pid, r):
    d = A.data
    found = r['found']
    if r['far']:
        STATS['run_rejected_far_from_ball'] += 1
        return None
    if r['crowded'] or r['intoDefender']:
        STATS['run_rejected_occupied_space'] += 1
        return None
    if r['view'] < VIEW_MIN:
        STATS['run_rejected_not_in_view'] += 1
        return None
    option = r['openS'] >= OPEN_MIN_S
    good = r['behind'] or bool(r['between']) or option or (r['betweenLines'] and r['space'])
    if not good:
        STATS['run_rejected_routine'] += 1
        return None
    if r['forward'] < FORWARD_MIN_M:
        # a movement back or across is an option for a team-mate under pressure, not a run into space
        k = r['openStart']
        c = A.control_at(k) if k is not None else None
        pr = A.pressure(c.pid, k) if c is not None else None
        if not option or pr is None or pr[1] > UNPRESSED_M:
            STATS['run_rejected_not_forward'] += 1
            return None
    sa, sb = r['sa'], r['sb']
    carrier_pid = None
    into = _pass_into_run(A, team, pid, r) if found is None else None
    if found is not None:
        kind, category = 'run_found', 'positive'
        s_key = int(np.clip(found.a.s1, sa, sb+15))
        carrier_pid = found.a.pid
    elif into is not None:
        # the ball was played into the run and did not reach him: the run and that pass, at the release
        kind, category = 'run_unrewarded', 'positive'
        s_key = int(into[1]['sRelease'])
        carrier_pid = into[0].pid
    else:
        missed = None
        if r['onsideOpenS'] >= MISSED_OPEN_S and r['onsideStart'] is not None:
            k = r['onsideStart']+int(round(r['onsideOpenS']/SAMPLE_S))//2
            c = A.control_at(k)
            row = r['rows'][k-sa] if 0 <= k-sa < len(r['rows']) else None
            if c is not None and c.team == team and row is not None:
                pr = A.pressure(c.pid, k)
                cp = A.pos(c.pid, k)
                pp = A.pos(pid, k)
                lane_view = vb.view_segment(d, k, (cp[0], cp[1]), (pp[0], pp[1])) if cp and pp else 0.0
                nxt, x = _next_action(A, team, c)
                way = None
                if nxt == 'pass' and x.b.pid != pid:
                    b0, b1 = d.ball[x.a.s1], d.ball[x.b.s0]
                    gain = A.depth(team, float(b1[0]), x.b.s0)-A.depth(team, float(b0[0]), x.a.s1)
                    way = 'back' if gain <= -3.0 else 'sideways' if gain < 3.0 else None
                elif nxt == 'turnover':
                    way = 'lost'
                if (pr is None or pr[1] > UNPRESSED_M) and lane_view >= LANE_VIEW_MIN and way:
                    missed = (k, c, way, x)
        if missed is not None:
            kind, category = 'run_not_found', 'improvement'
            s_key, c, nxt, x = missed
            carrier_pid = c.pid
        else:
            kind, category = 'run_unrewarded', 'positive'
            k0 = r['openStart'] if r['openStart'] is not None else r['markStart'] if r['markStart'] is not None else sb
            s_key = int(min(sb, k0+2))
            c = A.carrier_at(s_key)
            carrier_pid = c.pid if (c is not None and c.team == team and c.pid != pid) else None
    t_key = float(d.t[s_key])
    defenders = []
    if r['between']:
        defenders = [r['between'][0][0], r['between'][1][0]]
    else:
        q, _ = vb.nearest_opponent(A, team, sb, *A.pos(pid, sb)[:2], outfield=True)
        if q is not None:
            defenders = [q]
    # where the pass to the runner should go at the key moment (passing.best_target), and the pass played into the run
    best = ps.best_target(A, team, s_key, carrier_pid, pid) if carrier_pid is not None and found is None else None
    att = into[1] if into is not None else None
    for extra in ((best or {}).get('feetBy'), (att or {}).get('by')):
        if extra is not None and extra not in defenders:
            defenders.append(extra)
    players = {'focus': [pid], 'support': [carrier_pid] if carrier_pid is not None else [], 'opponents': defenders}
    people = [pid]+([carrier_pid] if carrier_pid is not None else [])
    ctrl = A.control_at(s_key)
    ball_ev = 'observed' if (ctrl is not None and ctrl.pid == carrier_pid) or (found is not None and found.evidence == 'observed') \
        else 'inferred' if carrier_pid is not None else ('observed' if A.ball(s_key) else 'none')
    level, reasons = vb.evidence(A, s_key, people, r['view'], ball_ev)
    reasons = reasons+vb.identity_reasons(A, s_key, people)
    feats = [f for f in ('behind', 'betweenLines', 'space', 'transition') if r[f]]
    if r['between']:
        feats.append('between')
    if option:
        feats.append('option')
    if r['overlap']:
        feats.append(r['overlap'])
    if kind == 'run_found':
        interp = 'clear' if found.evidence == 'observed' else 'plausible'
        consequence = {'type': 'received', 'observed': found.evidence == 'observed', 'strength': .9}
        dec = vb.decision('good', 'successful', 'rewarded')
        taxonomy = 'Good pass-and-run combination' if option else 'Intelligent run into space'
    elif kind == 'run_unrewarded' and att is not None:
        # the run, and the pass played into it that did not reach the runner (passing.attempt)
        # (a pass behind the runner: passing to them was not the problem, where the ball went was: no decision judged)
        right = None if best is None or att['outcome'] == 'behind' else att['aim'] == best['kind']
        interp = 'clear' if r['view'] >= .9 and att['outcome'] in ('overhit', 'behind') else 'plausible'
        consequence = {'type': {'overhit': 'pass_overhit', 'behind': 'pass_behind'}.get(att['outcome'], 'pass_cut_out'),
                       'observed': True, 'strength': .8}
        dec = vb.decision('good', 'not_applicable', 'unrewarded')
        dec['passDecision'] = 'good' if right else 'questionable' if right is False else 'undetermined'
        dec['passExecution'] = att['outcome']
        taxonomy = ('Run and through ball, a touch too hard' if att['outcome'] == 'overhit' and att['touch'] and att['aim'] == 'space'
                    else 'Run and through ball, overhit' if att['outcome'] == 'overhit'
                    else 'Run, the pass played behind them' if att['outcome'] == 'behind' else 'Run, the pass into it cut out')
    elif kind == 'run_unrewarded':
        interp = 'clear' if (option and r['view'] >= .9) else 'plausible'
        consequence = {'type': 'option_created' if option else 'behind_line' if r['behind'] else 'split_defenders'
                       if r['between'] else 'space_found', 'observed': option, 'strength': .75 if option else UNMEASURED_STRENGTH}
        dec = vb.decision('good', 'not_applicable', 'unrewarded')
        taxonomy = 'Positive action without receiving the ball'
    else:
        interp = 'plausible'
        consequence = {'type': 'option_missed', 'observed': True, 'strength': .8}
        dec = vb.decision('good', 'not_applicable', 'unrewarded')
        dec['passDecision'] = 'questionable'
        taxonomy = 'Missed support option'
    strength = .55+.15*r['behind']+.12*bool(r['between'])+.12*option+.08*r['betweenLines']+.05*r['space']+.05*r['transition'] \
        + .05*bool(r['overlap'])
    t0 = float(d.t[sa])
    t_end = float(found.b.t0) if found is not None else float(d.t[max(sb, att['sLast'])]) if att is not None else float(d.t[sb])
    before, after = vb.window(t_key, t0, t_end+1.0)
    draw = [{'type': 'trail', 'who': ['focus', 0], 'points': vb.trail(A, pid, max(0, sa-2), sb)}]
    poly = _space_polygon(A, team, s_key, r)
    if poly:
        draw.append({'type': 'space', 'polygon': poly})
    line = _def_line(A, team, s_key, vb.structure(A, team, s_key))
    if line:
        draw.append({'type': 'defLine', 'points': line})
    if found is not None:
        bp = vb.ball_path(A, found.a.s1, found.b.s0)
        if len(bp) >= 2:
            draw.append({'type': 'ballPath', 'points': bp})
    elif carrier_pid is not None and kind in ('run_not_found', 'run_unrewarded') and (option or att is not None):
        # the suggested pass: where passing.best_target puts it (ahead of the runner: a through ball), else the lane to
        # his feet when that was open; never to the feet past a defender who could cut it out
        cp = A.near_pos(carrier_pid, s_key)
        to, label = None, 'option'
        if best is not None:
            # the tag on the dashed line: a through ball well ahead of him, a pass into the space just ahead, else the option
            to = (best['x'], best['y'])
            label = 'through ball' if best['aheadM'] >= THROUGH_M else 'pass into space' if best['kind'] == 'space' else 'option'
        elif att is None:
            pp = A.near_pos(pid, s_key)
            if pp is not None and ps.feet_lane(A, team, s_key, carrier_pid, pid)[0] == 'open':
                to = (pp[0], pp[1])
        if cp and to:
            draw.append({'type': 'lane', 'from': [round(cp[0], 2), round(cp[1], 2)], 'to': [round(to[0], 2), round(to[1], 2)],
                         'suggested': True, 'label': label})
        if att is not None:
            bp = vb.ball_path(A, att['sRelease'], att['sLast'])
            if len(bp) >= 2:
                draw.append({'type': 'ballPath', 'points': bp})
    side = r['overlap']
    direction = 'forward' if r['forward'] >= FORWARD_MIN_M else 'back' if r['forward'] <= -FORWARD_MIN_M else 'across'
    facts = {'runner': ['focus', 0], 'carrier': ['support', 0] if carrier_pid is not None else None,
             'defenders': [['opponents', i] for i in range(len(defenders))], 'features': feats, 'overlap': side,
             'direction': direction,
             'runStart': t0, 'runEnd': float(d.t[sb]), 'reception': float(found.b.t0) if found is not None else None,
             'release': float(found.a.t1) if found is not None else None,
             'next': None}
    if kind == 'run_not_found':
        facts['next'] = missed[2]                     # 'back' / 'sideways' / 'lost'
    if best is not None:
        fb = best.get('feetBy')
        facts['option'] = {'kind': best['kind'], 'aheadM': best['aheadM'], 'leadS': best['lead'], 'feet': best['feet'],
                           'x': best['x'], 'y': best['y']}
        facts['feetBy'] = ['opponents', defenders.index(fb)] if fb in defenders and best['feet'] != 'open' else None
    if att is not None:
        facts['pass'] = {'aim': att['aim'], 'outcome': att['outcome'], 'touch': att['touch'], 'gapM': att['gapM'],
                         'right': right, 'release': att['release'], 'unseenS': att['unseenS'],
                         'behindM': att.get('behindM')}
        facts['by'] = ['opponents', defenders.index(att['by'])] if att['by'] in defenders else None
        facts['release'] = att['release']
    if found is not None:
        # nobody within RECEPTION_FREE_M at the reception, that disc in view: the words may say 'in space' (audit CVP-07)
        k = int(found.b.s0)
        pp = A.near_pos(pid, k)
        if pp is not None:
            _, near_rec = vb.nearest_opponent(A, team, k, pp[0], pp[1])
            facts['freeAtReception'] = bool(near_rec >= RECEPTION_FREE_M and
                                            vb.view_disc(d, k, pp[0], pp[1], RECEPTION_FREE_M) >= LANE_VIEW_MIN)
    measures = {'runM': round(r['length'], 1), 'forwardM': round(r['forward'], 1), 'runS': round(r['seconds'], 1),
                'openS': round(r['openS'], 1), 'separationM': round(r['nearB']-r['nearA'], 1),
                'nearestEndM': round(r['nearB'], 1), 'viewShare': round(r['view'], 2)}
    if r['between']:
        measures['gapM'] = round(r['between'][2], 1)
    if att is not None and att['outcome'] == 'behind' and att.get('behindM') is not None:
        measures['passBehindM'] = att['behindM']              # how far behind the runner, along the run, at its nearest
    elif att is not None and att['gapM'] is not None:
        measures['passAheadM'] = att['gapM']                  # how far ahead of the runner the ball stayed, at its nearest
    if best is not None:
        measures['optionAheadM'] = best['aheadM']
    STATS[kind+('_pass_'+att['outcome'] if att is not None else '')] += 1
    return vb.episode(NAME, kind, team, category, t0, t_end, s_key, t_key, before, after, players,
                      {}, measures, dimension='attacking_movement', taxonomy=taxonomy,
                      action={'type': 'run', 'evidence': 'observed'},
                      context={'ball': ball_ev, 'carrierEvidence': ball_ev if carrier_pid is not None else 'none',
                               'view': round(r['view'], 2)},
                      consequence=consequence, decision=dec, ev_level=level, ev_reasons=reasons, interpretation=interp,
                      draw=draw, facts=facts, phase_=vb.phase(A, team, s_key),
                      outcome={'received': found is not None, 'pass': att['outcome'] if att is not None else None},
                      strength=strength)


def _unused_doubt(A, team, c, q, tr, s):
    """Why a support_unused candidate - the carrier's control c pressed at sample s, the free team-mate q, the transfer
    tr that lost the ball - is not a sure loss with the option unused, or None (see the module doc)."""
    if tr.evidence != 'observed':
        return 'loss_not_observed'
    prev = A.before.get(c.index)
    for _ in range(5):                              # back over the carrier's own earlier spells (carries) to the pass in
        if prev is None or prev.kind != 'carry':
            break
        prev = A.before.get(prev.a.index)
    if prev is not None and prev.kind in ('pass', 'unclear') and prev.a.team == team:
        # the player who just passed, or someone standing with them as the pass left (one person on two tracks: amateur
        # A 10:43, 1.2-2.2 m apart): a return pass, not an option made by moving
        if prev.a.pid == q:
            return 'previous_passer'
        pp, qp = A.near_pos(prev.a.pid, prev.a.s1), A.near_pos(q, prev.a.s1)
        if pp is not None and qp is not None and math.hypot(pp[0]-qp[0], pp[1]-qp[1]) <= PASSER_NEAR_M:
            return 'previous_passer'
    d = A.data
    t_lost = float(tr.b.t0)
    last = min(d.samples-1, d.sample_at(t_lost+TOUCH_BACK_S))
    for k in range(s, last+1):
        b, p = A.ball(k), A.pos(q, k)
        if b is not None and p is not None and math.hypot(b[0]-p[0], b[1]-p[1]) <= TOUCH_NEAR_M:
            return 'teammate_on_the_ball'           # the option was used after all (the spells missed it), or won back by them
    seen = kept = 0
    for k in range(d.sample_at(t_lost), min(d.samples-1, d.sample_at(t_lost+LOSS_HOLD_S))+1):
        b = A.ball(k)
        if b is None:
            continue
        seen += 1
        near = min(((math.hypot(x-b[0], y-b[1]), A.team_of(pid)) for pid, x, y, _, _ in A.people_at(k, None, outfield=False)),
                   default=None, key=lambda n: n[0])
        if near is not None and near[0] <= KEPT_NEAR_M and near[1] is not None and near[1] != team:
            kept += 1
    if seen < KEPT_MIN_SEEN or 3*kept < 2*seen:
        return 'loss_not_kept'                      # the opponents were not seen keeping it: a duel or a loose ball
    return None


def _support(A, team):
    """support_found / support_unused (see the module doc)."""
    d = A.data
    out = []
    look = int(round(SUPPORT_LOOK_S/SAMPLE_S))
    seen = set()
    for c in A.controls:
        if c.team != team or c.t1-c.t0 < .4:
            continue
        for s in c.samples:
            pr = A.pressure(c.pid, s)
            if pr is None or pr[1] > PRESSED_M:
                continue
            cp = A.pos(c.pid, s)
            if cp is None or s-look < 0:
                continue
            ctx = A.ctx[team]
            cd = float(ctx.depth(cp[0], s))
            options = []
            for q, x, y, vx, vy in A.people_at(s, team):
                if q == c.pid:
                    continue
                dist = math.hypot(x-cp[0], y-cp[1])
                if not (SUPPORT_MIN_M <= dist <= 25.0):
                    continue
                if vb.lane(A, team, s, (cp[0], cp[1]), (x, y)) == 'open':
                    options.append((q, x, y, dist))
            for q, x, y, dist in options:
                if dist > SUPPORT_MAX_M or (c.index, q) in seen:
                    continue
                before = A.pos(q, s-look)
                cb = A.pos(c.pid, s-look)
                if before is None or cb is None:
                    continue
                moved = math.hypot(x-before[0], y-before[1])
                if moved < SUPPORT_MOVE_M or moved/SUPPORT_LOOK_S < SUPPORT_SPEED_MS:
                    continue
                was = vb.lane(A, team, s-look, (cb[0], cb[1]), (before[0], before[1]))
                was_dist = math.hypot(before[0]-cb[0], before[1]-cb[1])
                if was == 'open' and SUPPORT_MIN_M <= was_dist <= SUPPORT_MAX_M:
                    continue                                    # already an option: the movement did not create it
                if len(options)-1 > 1:
                    STATS['support_rejected_other_options'] += 1
                    continue
                qd = float(ctx.depth(x, s))
                _, free = vb.nearest_opponent(A, team, s, x, y)
                progressive = qd-cd >= 3.0
                if not progressive and free < SAFE_M:
                    STATS['support_rejected_not_useful'] += 1
                    continue
                seen.add((c.index, q))
                nxt, tr = _next_action(A, team, c)
                if nxt == 'pass' and tr.b.pid == q:
                    kind, category = 'support_found', 'positive'
                elif nxt == 'turnover' and c.t1-float(d.t[s]) >= SUPPORT_TIME_S:
                    why = _unused_doubt(A, team, c, q, tr, s)
                    if why:
                        STATS[f'support_unused_rejected_{why}'] += 1
                        continue
                    kind, category = 'support_unused', 'improvement'
                else:
                    STATS['support_rejected_no_consequence'] += 1
                    continue
                view = vb.view_segment(d, s, (cp[0], cp[1]), (x, y))
                if view < VIEW_MIN:
                    STATS['support_rejected_not_in_view'] += 1
                    continue
                players = {'focus': [q], 'support': [c.pid], 'opponents': [pr[0]]}
                level, reasons = vb.evidence(A, s, [q, c.pid], view, 'observed')
                reasons = reasons+vb.identity_reasons(A, s, [q, c.pid])
                t_key = float(d.t[s])
                t_end = float(tr.b.t0) if tr is not None else c.t1
                before_s, after_s = vb.window(t_key, t_key-SUPPORT_LOOK_S, t_end)
                draw = [{'type': 'trail', 'who': ['focus', 0], 'points': vb.trail(A, q, s-look, s)},
                        {'type': 'lane', 'from': [round(cp[0], 2), round(cp[1], 2)], 'to': [round(x, 2), round(y, 2)],
                         'suggested': kind == 'support_unused'}]
                if kind == 'support_found':
                    bp = vb.ball_path(A, tr.a.s1, tr.b.s0)
                    if len(bp) >= 2:
                        draw.append({'type': 'ballPath', 'points': bp})
                    consequence = {'type': 'kept_ball', 'observed': tr.evidence == 'observed', 'strength': .7}
                    dec = vb.decision('good', 'successful', 'rewarded')
                    interp = 'clear' if tr.evidence == 'observed' else 'plausible'
                    taxonomy = 'Effective support movement'
                else:
                    consequence = {'type': 'ball_lost_with_support', 'observed': True, 'strength': .65}
                    dec = vb.decision('poor', 'unknown', 'failure')
                    dec['supportMovement'] = 'good'
                    interp = 'plausible'
                    taxonomy = 'Questionable decision under pressure'
                facts = {'supporter': ['focus', 0], 'carrier': ['support', 0], 'presser': ['opponents', 0],
                         'progressive': progressive, 'pressedAt': t_key, 'lostAt': float(tr.b.t0) if (tr and tr.turnover) else None}
                measures = {'movedM': round(moved, 1), 'distanceM': round(dist, 1), 'pressM': round(pr[1], 1),
                            'otherOptions': len(options)-1, 'viewShare': round(view, 2)}
                STATS[kind] += 1
                out.append(vb.episode(NAME, kind, team, category, t_key-SUPPORT_LOOK_S, t_end, s, t_key, before_s, after_s,
                                      players, {}, measures, dimension='passing_support', taxonomy=taxonomy,
                                      action={'type': 'support_movement', 'evidence': 'observed'},
                                      context={'ball': 'observed', 'carrierEvidence': 'observed', 'view': round(view, 2)},
                                      consequence=consequence, decision=dec, ev_level=level, ev_reasons=reasons,
                                      interpretation=interp, draw=draw, facts=facts, phase_=vb.phase(A, team, s),
                                      outcome={'used': kind == 'support_found'},
                                      strength=.75 if kind == 'support_found' else .7))
    return out


def detect(engine):
    A = engine.actions
    out = []
    for team in 'AB':
        for s0, s1 in _windows(A, team):
            for pid in _team_people(A, team, s0, s1):
                if A.data.is_keeper[pid]:
                    continue
                for sa, sb in _runs(A, pid, s0, s1):
                    STATS['run_candidates'] += 1
                    found = _found_by(A, pid, float(A.data.t[sa]), float(A.data.t[sb]))
                    r = _evaluate_run(A, team, pid, sa, sb, found)
                    if r is None:
                        STATS['run_rejected_carry'] += 1
                        continue
                    ep = _run_episode(A, team, pid, r)
                    if ep:
                        out.append(ep)
        out.extend(_support(A, team))
    return out
