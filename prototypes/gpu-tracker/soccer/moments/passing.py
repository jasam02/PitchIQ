"""Passes into a run: where a pass to a running team-mate should go, and how the pass that was played compared with it
(Dec 2, the 'good run, no pass' clip, BAR-RMA 27:30: the moment drew its suggested pass to the runner's feet, a ball
the defender running with him would have cut out, while the midfielder had rightly played the through ball into the
space ahead of the runner, just a touch too hard, and the moment said the pass never came).

WHERE THE PASS SHOULD GO (best_target). A team-mate running at speed is passed to AHEAD of them: a ball played to where
they are now arrives behind them, and a ball to the feet of a player running past a defender is the one the defender
steps across. For the passer at P and the runner at R moving with velocity V at sample s (speed capped at RUN_CAP_MS;
under MIN_RUN_MS they are not running and only their feet count), the candidates are where the runner got to tau
later, tau in LEADS_S (the tracking: looking ahead at the run as it went, which curves towards goal where his velocity
at s would not), else the point R + V*tau his line was taking him to. A candidate is PLAYABLE when
  - it lies on the pitch, EDGE_M or more inside the lines;
  - the pass can be weighted to arrive as the runner does: the ball's average pace |PT|/tau between BALL_MIN_MS (a
    slower ball is one anyone can step in front of) and BALL_MAX_MS (a driven pass), else the nearer of the two, with
    the ball arriving no more than LATE_S after the runner or EARLY_S before him;
  - nobody can cut it out: no opponent within BLOCK_M of the line in front of the passer, none able to reach a point
    of it before the ball at that pace (geometry.time_to_reach, REACH_SLACK_S allowed: v5base.lane's rule);
  - the runner gets there first: every opponent, the goalkeeper included, needs WIN_MARGIN_S longer than the runner
    (or the ball, when it arrives later).
The best target is the playable candidate furthest towards the goal attacked (the smaller lead on a tie: a shorter pass
is the easier one). Its kind is 'space' when it is SPACE_LEAD_M or more ahead of the runner (a pass into the space ahead
of them, a through ball), else 'feet'. A pass to where the runner is now is judged with v5base.lane's rule ('feet' then
names the opponent who could cut it out). None when no candidate is playable: no pass to this run is suggested.

THE PASS THAT WAS PLAYED (attempt). The ball after the release (the passer's last sample on it) until the next player
on it, against the runner's path:
  aim     'space'  the ball went through a point the runner reached LATER (PATH_M or closer), while it was ahead of him:
                   into his path ahead of him
          'feet'   it came within PATH_M of him at the same moment
          None     neither: not a pass into this run
  outcome 'overhit'  a struck pass (BALL_MIN_MS or faster at some point) into the space, the runner chasing it within
                     TOUCH_M of it but never within REACH_M, the ball still ahead of him
                     when last seen in its flight (sightings UNSEEN_S or less apart), and then the other team got it
                     beyond him, or after it had been out of sight for longer (where they got it is then not known:
                     BAR-RMA 27:30, the keeper coming out 2.6 s after the last sighting): a touch too hard (checked on
                     video at 27:30 and 77:57). A ball that stayed further ahead, or rolled at a jog's pace (Veo 84:24:
                     5-6 m/s, 6 m from the runner at best), is not called too hard: the tracking cannot say it was his
          'cut_out'  the other team took it, seen, with the runner within CONTEST_M of the ball (they stepped across
                     him: BAR-RMA 97:50, a 50/50 the tracking had as a ball past him), or before it reached his path
          'unclear'  otherwise (BAR-RMA 46:23: a ball past a standing runner's feet that a defender picked up 2 s later)
          'behind'   the ball came within the runner's reach but behind him as he ran (behind, below), and the other
                     team then had it: the pass went where he had been, not where he was going (aim 'behind')
  None when nobody was on the ball after it (a goal, the ball out of play or a foul look alike in the tracking: BAR-RMA
  89:26 was the pass the goal came from), when the ball went dead or a goal was scored before the other team had it
  (their touch was the restart: 40:57), when the ball never came within OVERHIT_MAX_M of him, or when another
  team-mate of his was nearer it than he was (the pass was for someone else). The runner 'chases' it at CHASE_MS.
Ball height is not tracked, so a chipped ball and a ground pass look alike: the words say 'too hard', never 'too
high'; nothing about the passer's view or the runner's timing is said.

A PASS BEHIND THE RUNNER (behind; Dec 2, the 'questions' clip, BAR-RMA 89:17: Barcelona's Player 4 pushed the ball
behind Player 2, who was running the other way, and Real's Player 9 picked it up; the goal analysis had blamed Player 2,
who never had it). The ball and a team-mate at the same moments through the pass: at the ball's closest to them, within
BEHIND_NEAR_M (theirs to take), with them running at RUNNER_MS or faster, the ball BEHIND_M or more behind them along
their run. The ball went where they had been, not where they were going: the pass is the error, not the receiver (who
could not take it in their stride). Used by the goal analysis for the turnover a goal came from (goal_sequence) and by
attempt below (outcome 'behind').
"""
import math

import numpy as np

from . import geometry as geo

LEADS_S = tuple(round(.4+.2*i, 1) for i in range(9))       # 0.4 .. 2.0 s ahead of the runner: a ball the runner takes in
                                                            # stride (further on is the goalkeeper's ball, out of view as often)
RUN_CAP_MS = 8.5
MIN_RUN_MS = 2.0
EDGE_M = 1.0
BALL_MIN_MS, BALL_MAX_MS = 8.0, 18.0
BALL_PASS_MS = 12.0         # a firm pass to a standing player (v5base.BALL_PASS_MS)
LATE_S, EARLY_S = .4, .6
BLOCK_M = 1.5
REACH_SLACK_S = .25
RECEIVER_CONTEST_M = 2.0
WIN_MARGIN_S = .3
SPACE_LEAD_M = 3.0
STEP_M = 1.0                # the pass's line is checked every metre
PATH_M = 3.0
REACH_M = 1.5
TOUCH_M = 5.0
FLIGHT_MAX_S = 6.0
CHASE_MS = 4.0              # the runner moving this fast towards the ball's side: chasing it (offball.RUN_MS)
CONTEST_M = 3.0             # the runner this close when the other team took it (seen): they beat him to it, it did not run past
GOAL_AFTER_S = 3.0          # a goal of the match state this soon after the other team's touch: the touch was the restart
OVERHIT_MAX_M = 8.0         # a ball that stayed further ahead of the runner than this was never his to reach
UNSEEN_S = 1.0              # the ball out of sight this long: its flight is no longer followed
RUNNER_MS = 2.5             # a team-mate moving this fast was running ...
BEHIND_M = .5               # ... and a ball this far or more behind them along their run, at its closest to them ...
BEHIND_NEAR_M = 2.5         # ... and within this of them (theirs to take): played behind them


def _other(team):
    return 'B' if team == 'A' else 'A'


def behind(pairs):
    """Whether a ball went past a running team-mate behind them (the module doc): pairs [(bx, by, rx, ry, rvx, rvy)], the
    ball and the team-mate at the same moments through the pass (pitch metres; their velocity in m/s). {'behindM' (how
    far behind them along their run), 'closestM', 'runnerMs', 'i' (the pair at the ball's closest)} or None."""
    best = None
    for i, (bx, by, rx, ry, _, _) in enumerate(pairs):
        dist = math.hypot(bx-rx, by-ry)
        if best is None or dist < best[0]:
            best = (dist, i)
    if best is None or best[0] > BEHIND_NEAR_M:
        return None
    dist, i = best
    bx, by, rx, ry, vx, vy = pairs[i]
    speed = math.hypot(vx, vy)
    if speed < RUNNER_MS:
        return None
    along = ((bx-rx)*vx+(by-ry)*vy)/speed
    if along > -BEHIND_M:
        return None
    return {'behindM': round(-along, 1), 'closestM': round(dist, 1), 'runnerMs': round(speed, 1), 'i': i}


def _line_threat(A, team, s, a, b, pace, end_m=0.0):
    """(state, pid) of a pass by `team` from a to b at `pace` m/s at sample s: 'blocked' (an opponent within BLOCK_M of
    the line in front of the passer), 'contestable' (one could reach a point of it before the ball, REACH_SLACK_S
    allowed; the last end_m metres are left to the target's own check) or 'open', with the opponent nearest the line
    that made it so."""
    L = math.hypot(b[0]-a[0], b[1]-a[1])
    if L < 1.0:
        return 'open', None
    ux, uy = (b[0]-a[0])/L, (b[1]-a[1])/L
    state, who, best = 'open', None, None
    for q, x, y, vx, vy in A.people_at(s, _other(team), outfield=False):
        along = (x-a[0])*ux+(y-a[1])*uy
        perp = abs(-(x-a[0])*uy+(y-a[1])*ux)
        if 1.0 <= along <= L and perp <= BLOCK_M:
            return 'blocked', q
        steps = np.arange(STEP_M, max(STEP_M, L-end_m)+1e-9, STEP_M)
        if not len(steps):
            continue
        px, py = a[0]+ux*steps, a[1]+uy*steps
        reach = geo.time_to_reach(x, y, vx, vy, px, py)
        if np.any(reach <= steps/pace+REACH_SLACK_S):
            if best is None or perp < best:
                state, who, best = 'contestable', q, perp
    return state, who


def feet_lane(A, team, s, passer, runner):
    """(state, pid) of a pass to where the runner is now (v5base.lane's rule: a firm pass at BALL_PASS_MS, an opponent
    within RECEIVER_CONTEST_M of the runner contesting it), with the opponent who could cut it out; None when either
    is not placed."""
    P, R = A.near_pos(passer, s), A.near_pos(runner, s)
    if P is None or R is None:
        return None
    state, who = _line_threat(A, team, s, P, R, BALL_PASS_MS)
    if state == 'open':
        for q, x, y, _, _ in A.people_at(s, _other(team), outfield=False):
            if math.hypot(x-R[0], y-R[1]) <= RECEIVER_CONTEST_M:
                return 'contestable', q
    return state, who


def best_target(A, team, s, passer, runner):
    """The best place for a pass from `passer` to the running `runner` at sample s (see the module doc): {'x', 'y',
    'lead' (s ahead of the runner), 'aheadM', 'pace', 'arrive' (s), 'marginS', 'progressM' (towards goal beyond the
    runner), 'kind' ('space' / 'feet'), 'seen' (the target is where he got to, not an extrapolation), 'feet' (the
    state of a pass to where he is now), 'feetBy' (the opponent who could cut that one out)}, or None when no
    candidate is playable."""
    d = A.data
    P, R = A.near_pos(passer, s), A.near_pos(runner, s)
    if P is None or R is None:
        return None
    L, W = float(d.length), float(d.width)
    vx, vy = R[2], R[3]
    speed = math.hypot(vx, vy)
    if speed > RUN_CAP_MS:
        vx, vy, speed = vx*RUN_CAP_MS/speed, vy*RUN_CAP_MS/speed, RUN_CAP_MS
    feet, feet_by = feet_lane(A, team, s, passer, runner)
    opps = A.people_at(s, _other(team), outfield=False)
    leads = LEADS_S if speed >= MIN_RUN_MS else (0.0,)
    best = None
    d_r = float(A.depth(team, R[0], s))
    t_s = float(d.t[s])
    for tau in leads:
        # where the runner got to tau later (the tracking: the run as it went, curving towards goal), else where his
        # line was taking him
        k = d.sample_at(t_s+tau) if tau > 0 else s
        p = A.pos(runner, k) if tau > 0 and abs(float(d.t[k])-t_s-tau) <= .11 else None
        seen = p is not None
        tx, ty = (p[0], p[1]) if seen else (R[0]+vx*tau, R[1]+vy*tau)
        if not (EDGE_M <= tx <= L-EDGE_M and EDGE_M <= ty <= W-EDGE_M):
            continue
        dist = math.hypot(tx-P[0], ty-P[1])
        if dist < 2.0:
            continue
        # the pace: weighted to arrive with the runner, else (the line contested at that pace) as hard as it may be
        # played and still arrive no more than EARLY_S before him
        paces = [min(BALL_MAX_MS, max(BALL_MIN_MS, dist/tau))] if tau > 0 else [BALL_PASS_MS]
        if tau > 0:
            paces.append(min(BALL_MAX_MS, dist/max(.2, tau-EARLY_S)))
        ok = None
        for pace in paces:
            arrive = dist/pace
            if tau > 0 and (arrive > tau+LATE_S or arrive < tau-EARLY_S-1e-6):
                continue
            meet = max(arrive, tau)
            state, _ = _line_threat(A, team, s, P, (tx, ty), pace, end_m=1.5)
            if state != 'open':
                continue
            margin = min((float(geo.time_to_reach(x, y, ovx, ovy, tx, ty)) for _, x, y, ovx, ovy in opps), default=math.inf)-meet
            if margin >= WIN_MARGIN_S:
                ok = (pace, arrive, margin)
                break
        if ok is None:
            continue
        pace, arrive, margin = ok
        dep = float(A.depth(team, tx, s))
        ahead = math.hypot(tx-R[0], ty-R[1])
        cand = {'x': round(tx, 2), 'y': round(ty, 2), 'lead': tau, 'aheadM': round(ahead, 1), 'pace': round(pace, 1),
                'arrive': round(arrive, 2), 'marginS': round(margin, 2) if math.isfinite(margin) else None,
                'progressM': round(dep-d_r, 1), 'kind': 'space' if ahead >= SPACE_LEAD_M else 'feet', 'seen': seen}
        if best is None or dep > best[0]+.5:
            best = (dep, cand)
    if best is None:
        return None
    out = best[1]
    out.update(feet=feet, feetBy=feet_by)
    return out


def _goal_between(data, t0, t1):
    """Whether the match state (report.py puts it on the data) has a goal between t0 and t1."""
    for e in (getattr(data, 'match_state', None) or {}).get('events') or []:
        try:
            if e.get('type') == 'GOAL' and e.get('status') != 'removed' and t0 <= float(e['t']) <= t1:
                return True
        except (KeyError, TypeError, ValueError):
            continue
    return False


def attempt(A, team, c, runner):
    """The pass `c`'s player (a control spell of `team`) played at its end against the run of `runner` (see the module
    doc): {'aim', 'outcome', 'touch', 'gapM', 'by' (the opponent who got it, or None), 'release' (s), 'sRelease',
    'sLast' (the last sample the ball was seen in its flight), 'unseenS' (how long it was out of sight before the
    other team had it), 'ballMs' (its speed when nearest the runner)}, or None when the ball did not go into the run
    (or the runner got it)."""
    d = A.data
    nxt = A.after.get(c.index)
    if nxt is None or nxt.b.pid == runner or not nxt.turnover:
        # received (run_found), passed to someone else, or nobody on it after (a goal, the ball out of play, a foul: the
        # tracking cannot tell them apart; BAR-RMA 89:26 was the pass the goal was scored from)
        return None
    s_rel = int(c.s1)
    if A._dead_between(s_rel, int(nxt.b.s0)) or _goal_between(d, float(d.t[s_rel]), float(nxt.b.t0)+GOAL_AFTER_S):
        # the ball went dead (out of play, a foul) or into the net before the other team had it: their next touch is a
        # restart or the goal itself, not a ball they got to first (BAR-RMA 40:57: the pass before the 40:58 goal)
        return None
    s_end = min(int(nxt.b.s0)-1, s_rel+int(round(FLIGHT_MAX_S/.2)), d.samples-1)
    # the flight: the ball's sightings from the release until it was out of sight for UNSEEN_S (where it went after
    # that is not known: a sighting later is the next player already on it)
    ball = []
    for s in range(s_rel+1, s_end+1):
        b = A.ball(s)
        if b is None:
            continue
        if ball and float(d.t[s]-d.t[ball[-1][0]]) > UNSEEN_S:
            break
        ball.append((s, b))
    if len(ball) < 3:
        return None
    run = {}
    for s in range(s_rel, min(d.samples-1, ball[-1][0]+int(round(FLIGHT_MAX_S/.2)))+1):
        p = A.pos(runner, s)
        if p is not None:
            run[s] = p
    if len(run) < 3:
        return None

    def ahead_of(b, r):
        sp = math.hypot(r[2], r[3])
        return sp >= CHASE_MS and ((b[0]-r[0])*r[2]+(b[1]-r[1])*r[3])/sp > REACH_M
    aim, gap, closest, reached = None, math.inf, None, False
    for s, b in ball:
        r = run.get(s)
        if r is None:
            continue
        dist = math.hypot(b[0]-r[0], b[1]-r[1])
        if dist <= REACH_M:
            reached = True
        if ahead_of(b, r):
            if dist < gap:
                gap, closest = dist, s
            # into his path ahead of him: a point he reached later, the ball there first
            if aim is None and any(math.hypot(b[0]-q[0], b[1]-q[1]) <= PATH_M for k, q in run.items() if k > s):
                aim = 'space'
        elif dist <= PATH_M and aim is None:
            aim = 'feet'
    # behind the runner (behind): within his reach but behind him along his run, and the other team then had it; the pass
    # was his when no other team-mate (the passer aside) was nearer the ball there
    paired = [s for s, _ in ball if s in run]
    bh = behind([(dict(ball)[s][0], dict(ball)[s][1], run[s][0], run[s][1], run[s][2], run[s][3]) for s in paired])
    if bh is not None:
        s_b = paired[bh['i']]
        b_b = dict(ball)[s_b]
        if not any(q not in (runner, c.pid) and math.hypot(b_b[0]-x, b_b[1]-y) < bh['closestM']
                   for q, x, y, _, _ in A.people_at(s_b, team)):
            s_last = ball[-1][0]
            bms = A.ball_speed(s_b)
            return {'aim': 'behind', 'outcome': 'behind', 'touch': False, 'gapM': bh['closestM'], 'behindM': bh['behindM'],
                    'runnerMs': bh['runnerMs'], 'by': nxt.b.pid, 'release': round(float(d.t[s_rel]), 2), 'sRelease': s_rel,
                    'sLast': int(s_last), 'unseenS': round(float(d.t[nxt.b.s0]-d.t[s_last]), 1),
                    'ballMs': None if bms is None else round(bms, 1)}
    if aim is None or reached:
        return None
    if aim == 'space' and gap > OVERHIT_MAX_M:
        return None                                     # never within his reach: a long ball into space, not his pass
    # the pass was his: no other outfield team-mate (the passer aside) nearer the ball when it was nearest him
    s_n = closest if closest is not None else next((s for s, b in ball if s in run), None)
    if s_n is not None:
        b_n = dict(ball)[s_n]
        r_n = run[s_n]
        mine = math.hypot(b_n[0]-r_n[0], b_n[1]-r_n[1])
        for q, x, y, _, _ in A.people_at(s_n, team):
            if q not in (runner, c.pid) and math.hypot(b_n[0]-x, b_n[1]-y) < mine:
                return None
    s_last, b_last = ball[-1]
    seen_r = [k for k in run if k <= s_last]
    r_last = run[max(seen_r)] if seen_r else None
    ahead_last = r_last is not None and ahead_of(b_last, r_last)
    by, beyond = nxt.b.pid, None
    unseen = float(d.t[nxt.b.s0]-d.t[s_last])
    o = A.near_pos(nxt.b.pid, nxt.b.s0)
    r_o = A.near_pos(runner, int(nxt.b.s0))
    if o is not None and r_last is not None:
        sp = math.hypot(r_last[2], r_last[3]) or 1.0
        beyond = ((o[0]-r_last[0])*r_last[2]+(o[1]-r_last[1])*r_last[3])/sp > REACH_M
    # the runner right at the ball (else at the player) when the other team took it, seen: they stepped across him
    # (BAR-RMA 97:50, a 50/50 the tracking had as a ball past him), it did not run past him
    took = A.ball(int(nxt.b.s0)) or ((o[0], o[1]) if o is not None else None)
    contested = (unseen <= UNSEEN_S and r_o is not None and took is not None
                 and math.hypot(took[0]-r_o[0], took[1]-r_o[1]) <= CONTEST_M)
    struck = max((A.ball_speed(k) or 0.0) for k, _ in ball) >= BALL_MIN_MS
    if aim == 'space' and ahead_last and not contested and (beyond or unseen > UNSEEN_S) and gap <= TOUCH_M and struck:
        # still ahead of the runner chasing it when last seen, he never got it, and the other team had it beyond him
        # (or after it had been out of sight): it ran on past him
        outcome = 'overhit'
    elif contested or (aim == 'space' and beyond is False and unseen <= UNSEEN_S):
        outcome = 'cut_out'
    else:
        outcome = 'unclear'                 # a ball by his feet that rolled on to them later: a touch, a deflection?
    bms = A.ball_speed(closest) if closest is not None else None
    return {'aim': aim, 'outcome': outcome, 'touch': bool(outcome == 'overhit' and gap <= TOUCH_M),
            'gapM': round(gap, 1) if math.isfinite(gap) else None, 'by': by, 'release': round(float(d.t[s_rel]), 2),
            'sRelease': s_rel, 'sLast': int(s_last), 'unseenS': None if unseen is None else round(unseen, 1),
            'ballMs': None if bms is None else round(bms, 1)}
