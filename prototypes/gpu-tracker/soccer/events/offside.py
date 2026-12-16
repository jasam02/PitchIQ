"""Offsides (IFAB Law 11), read from the positions at the moment a team-mate plays the ball, and counted only when the
match confirms it: play stopped and the defending team restarted with a free kick near the place. A camera's positions
are not VAR's: a margin under MARGIN_M is 'too close to call', and the result is never shown as a ruling.

AT THE PASS (a touch of team X's player, its keeper included, soccer/events/frames.py, the ball moving off at PASS_MS
or more):
  - the second-last opponent: team Y's players placed at that frame (their keeper included) ordered by how near their
    own goal line they are; the second of them. With team Y's keeper not placed, the keeper is taken to be behind the
    others (on or near the line), so the last outfield player placed is the second-last (said in the evidence);
    fewer than KEEPER_MISSING_MIN outfield players of team Y placed in that half: not measurable;
  - an attacker of team X (not the passer) is in an offside position when in the opponents' half, nearer their goal
    line than the ball and than the second-last opponent (level is onside; arms are not measured: positions are the
    players' feet). Beyond by less than MARGIN_M is within the camera's error ('close': too close to measure): kept
    only when the match confirms it (below), never listed as possible. Assistants flag such margins; the restart is
    the evidence of their call;
  - involved (law 11.2): an attacker in an offside position at the pass who is the next person at the ball, or whose
    own track came within PASSER_M of the ball before anyone else's touch (within NEXT_S), playing or touching it;
    or who was within CHALLENGE_M of the ball when an opponent played it next (challenging an opponent for the ball);
    else the attacker in an offside position nearest to where the ball went next (the next touch, or its last place
    within NEXT_S) within INVOLVED_M of it. The next touch is the next with somebody at the ball (within PASSER_M): a
    lofted ball's ground point passes over players while in the air. An unidentified person (track -1) is never
    matched to an attacker.
NO OFFSIDE from a goal kick, a throw-in or a corner kick (law 11.3): a pass right after the ball stood still at such a
place (soccer/events/restarts.py) is skipped.
CONFIRMED (counted) when team Y then took a free kick within RESTART_S within PLACE_M of the offside player's place
at the pass or of where the ball went next (the offence is where the player became involved), at a place inside the
field (law 13: a free kick is taken in the field; FIELD_TOL_M allowed for the camera): the match state's FREE_KICK of team Y, or a ball placed still in the field and kicked, with play stopped
within STOP_S of the pass (the match state's stoppage) or the ball placed STILL_SOON_S or sooner after it (a ball
placed and then adjusted, still spells CHAIN_GAP_S or less and CHAIN_M or less apart, is one dead ball, from its first
spell). Without the restart: 'possible' (listed, not counted) when the margin is CLEAR_POSSIBLE_M or more. A deflection or a deliberate play by an
opponent in between cannot be told from positions: a confirmed offside is still only the referee's call as seen.
"""
import math
import re

import numpy as np

PASS_MS = 5.0
MARGIN_M = 1.0
KEEPER_MISSING_MIN = 2
INVOLVED_M = 6.0
STOP_S = 6.0
RESTART_S = 75.0
PLACE_M = 18.0
FIELD_TOL_M = 1.0               # a restart place this far outside the lines is still taken as in the field (camera error)
RESTART_BEFORE_S = 4.0          # a pass this soon after a still ball at a corner / goal area / touchline: that restart's
STOPS = ('OUT_OF_PLAY', 'POSSIBLE_STOPPAGE', 'RESTART_PREPARATION')


def _fwd(x, goal_x, L):
    """How far towards goal_x a place is (metres from the other goal line)."""
    return x if goal_x > L/2 else L-x


def line_at(F, i, team_code, goal_x):
    """(second-last opponent's forwardness, how it was found) at frame i for the attack of team_code towards goal_x, or
    (None, reason)."""
    x, y, team, gk, raw = F.players(i)
    opp = 1-team_code
    sel = team == opp
    if not sel.any():
        return None, 'no defender placed'
    f = np.array([_fwd(v, goal_x, F.L) for v in x[sel]])
    keep = gk[sel]
    out_f = np.sort(f[~keep])[::-1]
    half = out_f[out_f > F.L/2-10.0]
    if keep.any():
        allf = np.sort(f)[::-1]
        if len(allf) < 2:
            return None, 'one defender placed'
        return float(allf[1]), 'the second-last opponent (keeper placed)'
    if len(half) < KEEPER_MISSING_MIN:
        return None, 'too few defenders placed near their goal'
    return float(out_f[0]), 'the last outfield defender (keeper not placed: taken to be behind)'


def at_pass(F, i, team_code, goal_x, passer_raw=None):
    """The attackers of team_code in an offside position at frame i: [{raw, x, y, margin}] and the line, or ([], why)."""
    line, how = line_at(F, i, team_code, goal_x)
    if line is None:
        return [], how, None
    bx, by = float(F.x[i]), float(F.y[i])
    fb = _fwd(bx, goal_x, F.L) if math.isfinite(bx) else None
    x, y, team, gk, raw = F.players(i)
    out = []
    for k in np.flatnonzero((team == team_code) & ~gk):
        if passer_raw is not None and raw[k] == passer_raw:
            continue
        fa = _fwd(float(x[k]), goal_x, F.L)
        if fa <= F.L/2:
            continue
        margin = fa-max(line, fb if fb is not None else -1e9)
        if fa-line > 0 and (fb is None or fa > fb):
            out.append({'raw': int(raw[k]), 'x': float(x[k]), 'y': float(y[k]), 'margin': float(fa-line), 'aheadOfBall': fb is None or fa > fb,
                        'clear': margin >= MARGIN_M})
    return out, how, line


STILL_SOON_S = 25.0         # a placed ball this soon after the pass confirms without a stoppage in the state
CLEAR_POSSIBLE_M = 2.0      # without the match's confirmation, listed only when this clear
PASSER_M = 1.5
NEXT_S = 4.5                # a long ball can land and be played more than 3 s after it was kicked (BAR-RMA O1: 3.2 s)
CHALLENGE_M = 2.0
DEDUP_S = 10.0
CHAIN_GAP_S = 1.0
CHAIN_M = 4.0
RESTART_KINDS = ('goal_kick', 'throw_in', 'corner')


def _next_place(F, q, t, touch_t):
    """Where the ball went next after the pass at oi-position q: its place at the next touch within NEXT_S, else the last
    place it was seen within NEXT_S."""
    o = F.oi
    for tt in touch_t[(touch_t > t+.15) & (touch_t <= t+NEXT_S)]:
        if not any(p['d'] <= PASSER_M for p in F.near(F.frame(float(tt)))):
            continue                                   # nobody at the ball: a ball in the air passing over players
        b = F.ball_at(float(tt), .1)
        if b is not None:
            return b, float(tt)
    qs = F.seen_between(t+.15, t+NEXT_S)
    if len(qs):
        i = o[qs[-1]]
        return (float(F.x[i]), float(F.y[i])), float(F.t[i])
    return None, None


def _near_offence(x, y, who, place):
    """Whether a free kick's place is within PLACE_M of the attacker's place at the pass or of where the ball went next."""
    d = math.hypot(x-who['x'], y-who['y'])
    if place is not None:
        d = min(d, math.hypot(x-place[0], y-place[1]))
    return d <= PLACE_M


def _in_field(F, x, y):
    """A free kick's place: inside the field, FIELD_TOL_M allowed (law 13: never from behind a line)."""
    return -FIELD_TOL_M <= x <= F.L+FIELD_TOL_M and -FIELD_TOL_M <= y <= F.W+FIELD_TOL_M


def dead_balls(still):
    """The still spells as dead balls: spells CHAIN_GAP_S or less apart in time and CHAIN_M or less in place, the earlier
    not kicked, are one ball placed and then adjusted: from the first spell's start to the last one's kick, at the last
    one's place and kind."""
    out = []
    for sp in sorted(still, key=lambda s: s['t0']):
        d = out[-1] if out else None
        if d is not None and d['kick_t'] is None and sp['t0']-d['t1'] <= CHAIN_GAP_S \
                and math.hypot(sp['x']-d['x'], sp['y']-d['y']) <= CHAIN_M:
            d.update(t1=sp['t1'], x=sp['x'], y=sp['y'], kind=sp['kind'], kick_t=sp.get('kick_t'))
            continue
        out.append({'t0': sp['t0'], 't1': sp['t1'], 'x': sp['x'], 'y': sp['y'], 'kind': sp['kind'], 'kick_t': sp.get('kick_t')})
    return out


def detect(F, S, still, rejected=None):
    """[{t, team, raw, x, y, margin, close, line, how, status: 'confirmed' | 'possible', confirm, passer_raw}] in time order
    (see the module doc). S: soccer.events.shots.State. rejected: a list that gets {t, team, margin, why} for each pass
    with an attacker clearly beyond the line that was not kept (for the debug output)."""
    def reject(t, team, offs, why):
        if rejected is not None:
            rejected.append({'t': round(t, 2), 'team': team, 'margin': round(max(a['margin'] for a in offs), 1), 'why': why})
    o = F.oi
    tq = F.touches()
    if not len(tq):
        return []
    touch_t = F.t[o[tq]]
    stops = ('OUT_OF_PLAY', 'RESTART_PREPARATION', 'POSSIBLE_STOPPAGE')
    dead = dead_balls(still)
    out = []
    for q in tq:
        if not np.isfinite(F.sa[q]) or F.sa[q] < PASS_MS:
            continue
        i = int(o[q])
        t = float(F.t[i])
        if S.at(t) in ('OUT_OF_PLAY', 'HALFTIME', 'HYDRATION_BREAK', 'NON_MATCH_FOOTAGE'):
            continue
        near = []
        for k in range(F.frame(t-.2), F.frame(t+.1)+1):
            near += [p for p in F.near(k) if p['d'] <= PASSER_M and p['team'] in (0, 1)]
        if not near:
            continue
        passer = min(near, key=lambda p: p['d'])
        code = passer['team']
        team = 'A' if code == 0 else 'B'
        gx = F.goal_of(team, t)
        if gx is None:
            continue
        bx, by = float(F.x[i]), float(F.y[i])
        if (gx-bx)*float(F.va[q][0]) <= 0:
            continue                                   # not played forwards
        if any(0 <= t-sp['t1'] <= RESTART_BEFORE_S and sp['kind'] in RESTART_KINDS and math.hypot(sp['x']-bx, sp['y']-by) <= 4.0
               for sp in still):
            continue                                   # law 11.3: no offside straight from these restarts
        offs, how, line = at_pass(F, i, code, gx, passer_raw=passer['raw'])
        # everyone beyond the line: one under MARGIN_M ('close') is kept only when the match confirms it (below)
        if not offs:
            continue
        place, t_next = _next_place(F, q, t, touch_t)
        if place is None:
            reject(t, team, offs, 'the ball was not seen after the pass')
            continue
        # involved: the next person at the ball is a player who was in an offside position at the pass (their track),
        # or the ball went next to within INVOLVED_M of where one stood
        who = None
        k_next = F.frame(t_next)
        at_next = [p for p in F.near(k_next) if p['d'] <= PASSER_M]
        if at_next:
            first = min(at_next, key=lambda p: p['d'])
            who = next((a for a in offs if a['raw'] >= 0 and a['raw'] == first['raw']), None)
        if who is None:                                # an attacker's own track at the ball before anyone else's touch
            by_raw = {a['raw']: a for a in offs if a['raw'] >= 0}
            for k in range(F.frame(t+.15), k_next+1):
                hit = [p for p in F.near(k) if p['d'] <= PASSER_M and p['raw'] in by_raw]
                if hit:
                    who = by_raw[min(hit, key=lambda p: p['d'])['raw']]
                    break
        if who is None and at_next and first['team'] == 1-code:
            # an opponent played it next: an attacker in an offside position challenging for it (law 11.2)
            by_raw = {a['raw']: a for a in offs if a['raw'] >= 0}
            px, py, _, _, praw = F.players(k_next)
            close = [(math.hypot(float(px[j])-place[0], float(py[j])-place[1]), by_raw[int(praw[j])])
                     for j in range(len(praw)) if int(praw[j]) in by_raw]
            close = [c for c in close if c[0] <= CHALLENGE_M]
            if close:
                who = dict(min(close, key=lambda c: c[0])[1], how='challenging an opponent for the ball')
        if who is None:
            who = min(offs, key=lambda a: math.hypot(a['x']-place[0], a['y']-place[1]))
            if math.hypot(who['x']-place[0], who['y']-place[1]) > INVOLVED_M:
                reject(t, team, offs, 'no attacker in an offside position played the ball next')
                continue
        # the match's confirmation: play stopped, then the defending team's free kick near the place
        other = 'B' if team == 'A' else 'A'
        stopped = S.stopped(t, t+STOP_S, names=stops)
        confirm = None
        if True:
            for e in S.events:
                if e.get('type') != 'FREE_KICK' or e.get('team') not in (other, None):
                    continue
                te = float(e['t'])
                if not t < te <= t+RESTART_S:
                    continue
                m = None
                for ln in e.get('evidence') or []:
                    m = re.search(r'\((-?\d+(?:\.\d+)?), (-?\d+(?:\.\d+)?)\) m', str(ln))
                    if m:
                        break
                if m and _in_field(F, float(m.group(1)), float(m.group(2))) and _near_offence(float(m.group(1)), float(m.group(2)), who, place):
                    confirm = {'t': round(te, 2), 'x': float(m.group(1)), 'y': float(m.group(2)), 'source': 'state'}
                    break
            if confirm is None:
                for sp in dead:
                    if not t < sp['t0'] <= t+RESTART_S or sp['kind'] != 'field' or sp['kick_t'] is None:
                        continue
                    if _in_field(F, sp['x'], sp['y']) and _near_offence(sp['x'], sp['y'], who, place) and (stopped or sp['t0']-t <= STILL_SOON_S):
                        confirm = {'t': round(sp['kick_t'], 2), 'x': sp['x'], 'y': sp['y'], 'source': 'ball'}
                        break
        status = 'confirmed' if confirm is not None else 'possible'
        if status == 'possible' and who['margin'] < CLEAR_POSSIBLE_M:
            reject(t, team, [who], f'no stoppage confirmed it and the margin is under {CLEAR_POSSIBLE_M:g} m')
            continue
        out.append({'t': round(t, 2), 'team': team, 'raw': who['raw'], 'x': round(who['x'], 1), 'y': round(who['y'], 1),
                    'margin': round(who['margin'], 1), 'close': who['margin'] < MARGIN_M, 'line': round(line, 1), 'how': how,
                    'status': status, 'confirm': confirm,
                    'passer_raw': passer['raw'], 'involved': who.get('how', 'played the ball or was nearest where it went'),
                    'ball': (round(bx, 1), round(by, 1)), 'next': [round(v, 1) for v in place],
                    'frame': i})
    # one per DEDUP_S per team: the confirmed, else the clearest
    out.sort(key=lambda r: r['t'])
    kept = []
    for r in out:
        prev = next((k for k in reversed(kept) if k['team'] == r['team'] and r['t']-k['t'] <= DEDUP_S), None)
        if prev is None:
            kept.append(r)
            continue
        better = (r['status'] == 'confirmed', r['margin']) > (prev['status'] == 'confirmed', prev['margin'])
        if better:
            kept[kept.index(prev)] = r
    return kept
